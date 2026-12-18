"""Tracing: one Langfuse trace per turn, spans for calls outside LangChain, optional tracing,
trace ids in the chats. A fake Langfuse client records everything; nothing is sent."""

import logging
import uuid
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path

import pytest
from langchain_core.callbacks import BaseCallbackHandler
from test_finalize import FakeFormatModel, formatted
from test_memory import FakeProfileModel
from test_orchestrator import FakeReplyModel, FakeUnderstandModel, understood

from tastyai.agents.orchestrator.graph import TurnResult
from tastyai.agents.orchestrator.session import open_chat
from tastyai.chat import run_chat
from tastyai.memory.profile import ProfileUpdate
from tastyai.observability import LangfuseTracer, NoTracer, make_tracer
from tastyai.tools.image import GeneratedImage, make_dish_image
from tastyai.web import ChatTabs

from conftest import ScriptedChatModel, search_call, submit_call

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


# ---------------------------------------------------------------- fake Langfuse


class FakeObservation:
    def __init__(self, client: "FakeLangfuse", trace_id: str, parent, **kwargs) -> None:
        self.client, self.trace_id, self.parent = client, trace_id, parent
        self.name = kwargs.pop("name")
        self.kwargs = kwargs
        self.updates: dict = {}
        self.attributes: dict = {}

    def update(self, **kwargs) -> None:
        self.updates.update(kwargs)

    def get(self, key: str):
        return self.updates.get(key, self.kwargs.get(key))


class FakeLangfuse:
    """Records observations as a tree by trace id, like the OTel context would nest them."""

    def __init__(self, fail_on: str | None = None) -> None:
        self.observations: list[FakeObservation] = []
        self.scores: list[dict] = []
        self.stack: list[FakeObservation] = []
        self.fail_on = fail_on
        self.flushed = 0

    @contextmanager
    def start_as_current_observation(self, **kwargs):
        if self.fail_on == kwargs.get("name"):
            raise ConnectionError("langfuse is down")
        context = kwargs.pop("trace_context", None) or {}
        parent = self.stack[-1] if self.stack and not context else None
        trace_id = context.get("trace_id") or (parent.trace_id if parent else uuid.uuid4().hex)
        observation = FakeObservation(self, trace_id, parent, **kwargs)
        self.observations.append(observation)
        self.stack.append(observation)
        try:
            yield observation
        finally:
            self.stack.pop()

    @contextmanager
    def propagate_attributes(self, **kwargs):
        self.stack[-1].attributes.update(kwargs)
        yield

    def create_score(self, **kwargs) -> None:
        self.scores.append(kwargs)

    def get_trace_url(self, *, trace_id: str | None = None) -> str:
        return f"http://langfuse.test/trace/{trace_id}"

    def auth_check(self) -> bool:
        return True

    def flush(self) -> None:
        self.flushed += 1

    # helpers for the tests
    def traces(self) -> list[FakeObservation]:
        return [o for o in self.observations if o.parent is None and o.name == "chat turn"]

    def named(self, name: str) -> list[FakeObservation]:
        return [o for o in self.observations if o.name == name]


class RecordingHandler(BaseCallbackHandler):
    """Stands in for the Langfuse LangChain callback: records what it was told about."""

    def __init__(self, client: FakeLangfuse) -> None:
        self.trace_id = client.stack[-1].trace_id if client.stack else None
        self.tools: list[str] = []
        self.llm_calls = 0

    def on_tool_start(self, serialized, input_str, **kwargs) -> None:
        self.tools.append((serialized or {}).get("name") or kwargs.get("name", "?"))

    def on_chat_model_start(self, serialized, messages, **kwargs) -> None:
        self.llm_calls += 1


@pytest.fixture
def langfuse() -> FakeLangfuse:
    return FakeLangfuse()


@pytest.fixture
def tracer(langfuse: FakeLangfuse) -> LangfuseTracer:
    handlers: list[RecordingHandler] = []

    def factory() -> RecordingHandler:
        handlers.append(RecordingHandler(langfuse))
        return handlers[-1]

    tracer = LangfuseTracer(
        langfuse, propagate=langfuse.propagate_attributes, handler_factory=factory
    )
    tracer.handlers = handlers  # for the tests
    return tracer


class PricedImage:
    """An image generator that reports usage and cost, like the OpenRouter one."""

    def __init__(self) -> None:
        self.calls = 0

    async def __call__(self, prompt: str) -> GeneratedImage:
        self.calls += 1
        return GeneratedImage(
            data=b"\x89PNG fake", input_tokens=55, output_tokens=1510, cost=0.0453
        )


ITALIAN = [search_call("chicken cacciatore caprese"), submit_call([(101, "a"), (103, "b")])]
LOW_ITALIAN = understood("search", cuisine="italian", carb_level="low")


def chat(opener, tracer, tmp_path: Path, script, search=(), image=None, profile=None, **kwargs):
    return open_chat(
        opener=opener,
        understand_model=FakeUnderstandModel(script),
        reply_model=FakeReplyModel(),
        search_model=ScriptedChatModel(script=list(search)),
        format_model=FakeFormatModel(*[formatted(3, 2, lang="es")] * 2),
        image_generator=image or PricedImage(),
        images_dir=tmp_path / "images",
        profile_model=profile,
        tracer=tracer,
        **kwargs,
    )


# ---------------------------------------- Requirement: Trace every turn


async def test_turn_traced(opener, tracer, langfuse, tmp_path) -> None:
    async with chat(opener, tracer, tmp_path, [LOW_ITALIAN], ITALIAN, user="Ana") as bot:
        turn = await bot.send_turn("busco una cena italiana baja en carbohidratos")

    [trace] = langfuse.traces()
    assert trace.attributes["session_id"] == bot.thread_id
    assert trace.attributes["user_id"] == "ana"
    assert trace.attributes["tags"] == ["es"]
    assert turn.trace_id == trace.trace_id
    assert trace.get("input") == "busco una cena italiana baja en carbohidratos"
    assert trace.get("output") == turn.reply
    [handler] = tracer.handlers  # the Langfuse callback, created inside the turn's trace
    assert handler.trace_id == trace.trace_id
    assert "search_recipes" in handler.tools  # the search agent's tool calls are inside
    assert handler.llm_calls == 2  # the search agent's model calls (the other fakes aren't
    # LangChain models, so they fire no callbacks)


async def test_whole_chat_in_one_session(opener, tracer, langfuse, tmp_path) -> None:
    script = [LOW_ITALIAN] + [understood("other")] * 4
    async with chat(opener, tracer, tmp_path, script, ITALIAN) as bot:
        for text in ["busco una cena italiana", "hola", "gracias", "¿qué tal?", "vale"]:
            await bot.send_turn(text)

    traces = langfuse.traces()
    assert len(traces) == 5 and len({t.trace_id for t in traces}) == 5
    assert {t.attributes["session_id"] for t in traces} == {bot.thread_id}


async def test_forget_is_a_traced_turn_too(opener, tracer, langfuse, tmp_path) -> None:
    async with chat(opener, tracer, tmp_path, []) as bot:
        turn = await bot.send_turn("/forget")
    assert len(langfuse.traces()) == 1 and turn.trace_id


# ---------------------------------------- Requirement: Calls outside LangChain


async def test_image_cost_visible(opener, tracer, langfuse, tmp_path) -> None:
    script = [LOW_ITALIAN, understood("choose", [1])]
    async with chat(opener, tracer, tmp_path, script, ITALIAN) as bot:
        await bot.send_turn("busco una cena italiana baja en carbohidratos")
        turn = await bot.send_turn("me quedo con el primero")

    [image] = langfuse.named("image")
    assert image.trace_id == turn.trace_id  # inside the turn's trace
    assert image.kwargs["as_type"] == "generation"
    assert image.get("cost_details") == {"total": pytest.approx(0.0453)}
    assert image.get("usage_details") == {"input": 55, "output": 1510}
    assert image.get("metadata")["cached"] is False
    assert turn.recipe.image_cost == pytest.approx(0.0453) and not turn.recipe.image_cached


async def test_cached_image(opener, tracer, langfuse, tmp_path) -> None:
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "101.png").write_bytes(b"\x89PNG saved")
    image = PricedImage()
    script = [LOW_ITALIAN, understood("choose", [1])]
    async with chat(opener, tracer, tmp_path, script, ITALIAN, image=image) as bot:
        await bot.send_turn("busco una cena italiana baja en carbohidratos")
        turn = await bot.send_turn("me quedo con el primero")

    [span] = langfuse.named("image")
    assert span.get("metadata")["cached"] is True
    assert not span.get("cost_details") and image.calls == 0
    assert turn.recipe.image_cached and turn.recipe.image_cost is None


async def test_image_result_carries_usage(tmp_path) -> None:
    result = await make_dish_image({"id": 7, "title": "Soup", "ner": []}, PricedImage(), tmp_path)
    assert (result.cost, result.input_tokens, result.output_tokens) == (0.0453, 55, 1510)
    assert result.path.read_bytes() == b"\x89PNG fake"

    async def plain(prompt: str) -> bytes:  # generators may still return bare bytes
        return b"png"

    result = await make_dish_image({"id": 8, "title": "Stew", "ner": []}, plain, tmp_path)
    assert result.path.read_bytes() == b"png" and result.cost is None


async def test_profile_update_in_the_last_turns_trace(opener, tracer, langfuse, tmp_path) -> None:
    profile = FakeProfileModel(ProfileUpdate(diet="vegetarian"))
    files = {"profiles_path": tmp_path / "p.sqlite", "profile": profile}
    async with chat(opener, tracer, tmp_path, [understood("other")] * 2, **files) as bot:
        await bot.send_turn("hola")
        last = await bot.send_turn("soy vegetariano")

    [span] = langfuse.named("profile update")
    assert span.trace_id == last.trace_id
    assert span.get("output") == {"diet": "vegetarian"}


# ---------------------------------------- Requirement: Tracing is optional


def test_no_keys(caplog) -> None:
    with caplog.at_level(logging.WARNING):
        tracer = make_tracer(env={})
    assert isinstance(tracer, NoTracer) and not tracer.enabled
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1 and "LANGFUSE_PUBLIC_KEY" in warnings[0].getMessage()


def test_unreachable(caplog) -> None:
    class Down(FakeLangfuse):
        def auth_check(self) -> bool:
            raise ConnectionError("connection refused")

    env = {"LANGFUSE_PUBLIC_KEY": "pk", "LANGFUSE_SECRET_KEY": "sk", "LANGFUSE_HOST": "http://x"}
    with caplog.at_level(logging.WARNING):
        tracer = make_tracer(env=env, client_factory=lambda **kwargs: Down())
    assert isinstance(tracer, NoTracer)
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1


def test_host_from_either_variable() -> None:
    seen: list[dict] = []

    def factory(**kwargs):
        seen.append(kwargs)
        return FakeLangfuse()

    keys = {"LANGFUSE_PUBLIC_KEY": "pk", "LANGFUSE_SECRET_KEY": "sk"}
    assert make_tracer(env=keys | {"LANGFUSE_HOST": "http://a"}, client_factory=factory).enabled
    make_tracer(env=keys | {"LANGFUSE_BASE_URL": "http://b"}, client_factory=factory)
    assert [s["host"] for s in seen] == ["http://a", "http://b"]


async def test_chat_works_without_tracing(opener, tmp_path) -> None:
    async with chat(opener, NoTracer(), tmp_path, [LOW_ITALIAN], ITALIAN) as bot:
        turn = await bot.send_turn("busco una cena italiana baja en carbohidratos")
    assert turn.reply and turn.trace_id is None and turn.trace_url is None


async def test_a_tracing_failure_never_reaches_the_user(opener, tmp_path) -> None:
    broken = FakeLangfuse(fail_on="chat turn")
    tracer = LangfuseTracer(broken, propagate=broken.propagate_attributes,
                            handler_factory=lambda: RecordingHandler(broken))  # fmt: skip
    async with chat(opener, tracer, tmp_path, [LOW_ITALIAN], ITALIAN) as bot:
        turn = await bot.send_turn("busco una cena italiana baja en carbohidratos")
    assert turn.reply and turn.trace_id is None


# ---------------------------------------- Requirement: Trace id in the chat


async def test_terminal_prints_the_trace_id() -> None:
    class Bot:
        thread_id, user = "t1", "guest"

        async def send_turn(self, text, callbacks=None):
            return TurnResult("hola", trace_id="abc123", trace_url="http://lf/abc123")

    @asynccontextmanager
    async def open_bot():
        yield Bot()

    said = iter(["hola", "exit"])
    out: list[str] = []
    await run_chat(open_bot, lambda prompt: next(said), out.append)
    assert any("trace abc123" in line for line in out)


async def test_trace_link() -> None:
    class Bot:
        async def send_turn(self, text, callbacks=None):
            return TurnResult("hola", trace_id="abc123", trace_url="http://lf/trace/abc123")

    @asynccontextmanager
    async def open_bot(user: str = "guest"):
        yield Bot()

    tabs = ChatTabs(open_bot)
    history, _ = await tabs.respond("hola", [], "tab-1")
    await tabs.close_all()
    assert len(history) == 2  # the link is under the reply, not a message of its own
    assert history[1]["content"].startswith("hola\n\n<sub>")
    assert "http://lf/trace/abc123" in history[1]["content"]


async def test_no_link_without_tracing() -> None:
    class Bot:
        async def send_turn(self, text, callbacks=None):
            return TurnResult("hola")

    @asynccontextmanager
    async def open_bot(user: str = "guest"):
        yield Bot()

    tabs = ChatTabs(open_bot)
    history, _ = await tabs.respond("hola", [], "tab-1")
    await tabs.close_all()
    assert history[1]["content"] == "hola"


def test_scores_go_to_the_trace(tracer, langfuse) -> None:
    tracer.score("t1", "constraints", 1.0, comment="ok")
    tracer.flush()
    assert langfuse.scores == [
        {"trace_id": "t1", "name": "constraints", "value": 1.0, "comment": "ok"}
    ]
    assert langfuse.flushed == 1
    assert tracer.trace_url("t1") == "http://langfuse.test/trace/t1"


def test_model_prices_registered_once() -> None:
    from types import SimpleNamespace

    from tastyai.observability import ensure_model_prices

    created: list[dict] = []
    existing = [SimpleNamespace(model_name="gpt-4o-mini", match_pattern="(?i)^(gpt-4o-mini)$")]

    class Models:
        def list(self, page=1, limit=100):
            data = existing + [SimpleNamespace(**c, prices=_prices(c)) for c in created]
            return SimpleNamespace(data=data, meta=SimpleNamespace(total_pages=1))

        def create(self, **kwargs):
            created.append(kwargs)

    client = SimpleNamespace(api=SimpleNamespace(models=Models()))
    ensure_model_prices(client, {"gpt-4o-mini": (0.15, 0.60, 0.075)})
    ensure_model_prices(client, {"gpt-4o-mini": (0.15, 0.60, 0.075)})  # already there

    [model] = created
    assert model["model_name"] == "openai/gpt-4o-mini" and model["unit"] == "TOKENS"
    [tier] = model["pricing_tiers"]
    assert tier.is_default
    assert tier.prices["input"] == pytest.approx(0.15e-6)
    assert tier.prices["output"] == pytest.approx(0.60e-6)
    assert tier.prices["input_cache_read"] == pytest.approx(0.075e-6)
    import re

    assert re.match(model["match_pattern"], "openai/gpt-4o-mini")


def _prices(created: dict) -> dict:
    from types import SimpleNamespace

    [tier] = created["pricing_tiers"]
    return {k: SimpleNamespace(price=v) for k, v in tier.prices.items()}


def test_model_price_without_cache_reads_is_replaced() -> None:
    """A price added before cached input had its own price: cached tokens were free in
    Langfuse, so its costs didn't match the chat API's."""
    from types import SimpleNamespace

    from tastyai.observability import ensure_model_prices

    old = SimpleNamespace(id="m1", model_name="openai/gpt-4o-mini",
                          prices={"input": SimpleNamespace(price=0.15e-6),
                                  "output": SimpleNamespace(price=0.6e-6)})  # fmt: skip
    calls: list = []

    class Models:
        def list(self, page=1, limit=100):
            return SimpleNamespace(data=[old], meta=SimpleNamespace(total_pages=1))

        def delete(self, id):
            calls.append(("delete", id))

        def create(self, **kwargs):
            calls.append(("create", kwargs["model_name"]))

    ensure_model_prices(SimpleNamespace(api=SimpleNamespace(models=Models())),
                        {"gpt-4o-mini": (0.15, 0.60, 0.075)})  # fmt: skip
    assert calls == [("delete", "m1"), ("create", "openai/gpt-4o-mini")]


def test_cached_input_costs_less() -> None:
    from tastyai.observability import turn_cost

    usage = {"openai/gpt-4o-mini": {"input_tokens": 1_000_000, "output_tokens": 0,
                                    "input_token_details": {"cache_read": 400_000}}}  # fmt: skip
    assert turn_cost(usage) == pytest.approx(0.6 * 0.15 + 0.4 * 0.075)

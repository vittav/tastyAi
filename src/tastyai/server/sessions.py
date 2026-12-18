"""One orchestrator session per thread, each in its own task.

A session holds an MCP connection (a stdio subprocess) that must be opened and closed in the
same task, so every thread gets a worker task that opens the session, runs that thread's turns
one at a time, and closes it (saving the user's profile) after 30 idle minutes.
"""

import asyncio
import contextlib
import contextvars
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Any

from langchain_core.callbacks import UsageMetadataCallbackHandler

from tastyai.agents.orchestrator.language import DEFAULT_LANGUAGE, SURE, detect_language
from tastyai.memory.store import normalize_user
from tastyai.observability import turn_cost
from tastyai.server.models import (
    ChatResponse,
    ComparisonOut,
    MessageOut,
    Metrics,
    OptionOut,
    RecipeCard,
    ThreadOut,
    Tokens,
)
from tastyai.tools.image import IMAGES_DIR

log = logging.getLogger("tastyai.server")

IDLE_SECONDS = 30 * 60
REAP_EVERY_SECONDS = 60

OpenSession = Callable[[str, str], AbstractAsyncContextManager[Any]]  # (user, thread_id)
ReadState = Callable[[str], Awaitable[dict[str, Any] | None]]
ReadRecipes = Callable[[list[int]], Awaitable[dict[int, dict[str, Any]]]]

SORRY = {
    "en": "Sorry, something went wrong on my side. Could you try again?",
    "es": "Lo siento, algo falló de mi lado. ¿Puedes intentarlo de nuevo?",
    "pt": "Desculpe, algo deu errado do meu lado. Pode tentar de novo?",
    "fr": "Désolé, quelque chose n'a pas marché de mon côté. Pouvez-vous réessayer ?",
    "it": "Scusa, qualcosa è andato storto da parte mia. Puoi riprovare?",
    "de": "Entschuldige, bei mir ist etwas schiefgelaufen. Kannst du es noch einmal versuchen?",
}


class ThreadOwnedByAnother(Exception):
    """The thread is open for another user."""


class _Worker:
    """The task that owns one thread's session."""

    def __init__(self, user: str, thread_id: str, open_session: OpenSession) -> None:
        self.user, self.thread_id = user, thread_id
        self.queue: asyncio.Queue = asyncio.Queue()
        self.last_used = time.monotonic()
        self.busy = 0
        # A fresh context: the request that opens the thread is inside FastAPI's
        # OpenTelemetry span, and every turn of the thread would join that request's trace.
        self.task = asyncio.create_task(
            self._run(open_session), name=f"thread {thread_id}", context=contextvars.Context()
        )

    async def _run(self, open_session: OpenSession) -> None:
        error: BaseException | None = None
        try:
            async with open_session(self.user, self.thread_id) as session:
                while (job := await self.queue.get()) is not None:
                    fn, future = job
                    try:
                        result = await fn(session)
                    except Exception as failure:  # noqa: BLE001 - handed to the caller
                        if not future.done():
                            future.set_exception(failure)
                    else:
                        if not future.done():
                            future.set_result(result)
        except Exception as failure:  # noqa: BLE001 - opening or closing the session failed
            error = failure
            log.warning("session %s failed: %s", self.thread_id, failure)
        finally:
            while not self.queue.empty():  # nobody waits forever on a closed session
                job = self.queue.get_nowait()
                if job is not None and not job[1].done():
                    job[1].set_exception(error or RuntimeError("the session was closed"))

    async def call(self, fn: Callable[[Any], Awaitable[Any]]) -> Any:
        if self.task.done():
            raise RuntimeError("the session was closed")
        future = asyncio.get_running_loop().create_future()
        self.busy += 1
        self.last_used = time.monotonic()
        await self.queue.put((fn, future))
        try:
            return await future
        finally:
            self.busy -= 1
            self.last_used = time.monotonic()

    async def close(self) -> None:
        if not self.task.done():
            await self.queue.put(None)
        with contextlib.suppress(Exception):
            await self.task


def _language(message: str, state: dict[str, Any] | None) -> str:
    """For an error reply: the message's language if it's clear, else the chat's."""
    code, probability = detect_language(message)
    if code and probability >= SURE and len(message.split()) >= 4:
        return code
    return (state or {}).get("language") or code or DEFAULT_LANGUAGE


def _options(options: list[Any], recipes: dict[int, dict[str, Any]]) -> list[OptionOut]:
    return [
        OptionOut(
            id=o.id,
            title=o.title,
            total_time_min=o.total_time_min,
            carb_level=o.carb_level,
            carbs_g=(recipes.get(o.id) or {}).get("carbs_g"),
            diet_tags=o.diet_tags,
            used_ingredients=o.used_ingredients,
            missing_ingredients=o.missing_ingredients,
            reason=o.reason,
        )
        for o in options
    ]


def _card(recipe: Any, info: dict[str, Any] | None, with_image: bool) -> RecipeCard:
    info = info or {}
    has_image = with_image and bool(recipe.image_path) and Path(recipe.image_path).exists()
    return RecipeCard(
        **recipe.model_dump(include=set(RecipeCard.model_fields) - {"image_url"}),
        carb_level=info.get("carb_level"),
        carbs_g=info.get("carbs_g"),
        diet_tags=info.get("diet_tags") or [],
        image_url=f"/api/images/{recipe.id}" if has_image else None,
    )


def _comparison(comparison: dict[str, Any] | None) -> ComparisonOut | None:
    if comparison is None:
        return None
    return ComparisonOut.model_validate(
        {"recipes": comparison.get("recipes", []), "ingredients": comparison.get("ingredients")}
    )


class SessionManager:
    """Live sessions by thread id; reads, profiles and images for the API."""

    def __init__(
        self,
        open_session: OpenSession,
        profiles: Any = None,
        images_dir: Path = IMAGES_DIR,
        read_state: ReadState | None = None,
        read_recipes: ReadRecipes | None = None,
        idle_seconds: float = IDLE_SECONDS,
        on_close: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self.open_session = open_session
        self.profiles = profiles
        self.images_dir = Path(images_dir)
        self.read_state = read_state
        self.read_recipes = read_recipes
        self.idle_seconds = idle_seconds
        self.on_close = on_close
        self.workers: dict[str, _Worker] = {}
        self._reaper: asyncio.Task | None = None

    # ------------------------------------------------------------ lifecycle

    async def start(self) -> None:
        self._reaper = asyncio.create_task(self._reap(), name="idle sessions")

    async def _reap(self) -> None:
        while True:
            await asyncio.sleep(REAP_EVERY_SECONDS)
            await self.close_idle()

    async def close_idle(self, now: float | None = None) -> None:
        """Close the sessions idle for longer than the limit (their profile is saved)."""
        now = time.monotonic() if now is None else now
        idle = [
            thread
            for thread, w in self.workers.items()
            if w.busy == 0 and now - w.last_used > self.idle_seconds
        ]
        for thread in idle:
            await self.workers.pop(thread).close()

    async def close_all(self) -> None:
        if self._reaper is not None:
            self._reaper.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._reaper
        while self.workers:
            _, worker = self.workers.popitem()
            await worker.close()
        if self.on_close is not None:
            await self.on_close()

    def live(self) -> list[str]:
        return [t for t, w in self.workers.items() if not w.task.done()]

    def _worker(self, user: str, thread_id: str) -> _Worker:
        worker = self.workers.get(thread_id)
        if worker is not None and worker.task.done():
            worker = None  # it failed or was closed: open it again
        if worker is not None and worker.user != user:
            raise ThreadOwnedByAnother(thread_id)
        if worker is None:
            worker = _Worker(user, thread_id, self.open_session)
            self.workers[thread_id] = worker
        return worker

    # ------------------------------------------------------------ turns

    async def turn(self, user: str, thread_id: str | None, message: str) -> ChatResponse:
        user = normalize_user(user)
        thread_id = thread_id or uuid.uuid4().hex[:12]
        worker = self._worker(user, thread_id)
        started = time.perf_counter()
        usage = UsageMetadataCallbackHandler()

        async def run(session: Any) -> ChatResponse:
            result = await session.send_turn(message, callbacks=[usage])
            state = await session.state()
            return await self._response(session, thread_id, state, result, usage, started)

        try:
            return await worker.call(run)
        except Exception as error:  # noqa: BLE001 - a failed turn is a reply, never a 500
            log.exception("turn failed on thread %s", thread_id)
            state = None
            with contextlib.suppress(Exception):
                state = await worker.call(lambda session: session.state())
            language = _language(message, state)
            return ChatResponse(
                thread_id=thread_id,
                language=language,
                reply=SORRY.get(language, SORRY["en"]),
                metrics=self._metrics(None, state, usage, started, error=error),
            )

    def _metrics(
        self,
        result: Any,
        state: dict[str, Any] | None,
        usage: UsageMetadataCallbackHandler,
        started: float,
        error: BaseException | None = None,
    ) -> Metrics:
        totals = Tokens()
        for counts in usage.usage_metadata.values():
            totals.input += counts.get("input_tokens", 0)
            totals.output += counts.get("output_tokens", 0)
            totals.total += counts.get("total_tokens", 0)
        cost = turn_cost(usage.usage_metadata)
        recipe = getattr(result, "recipe", None)
        if recipe is not None and recipe.image_cost:
            cost += recipe.image_cost  # a new image (none when cached)
        understanding = (state or {}).get("understanding")
        return Metrics(
            intent=understanding.intent if understanding is not None and result else None,
            latency_ms=round((time.perf_counter() - started) * 1000),
            tokens=totals,
            cost_usd=cost,
            trace_id=getattr(result, "trace_id", None),
            trace_url=getattr(result, "trace_url", None),
            error=f"{type(error).__name__}: {error}" if error is not None else None,
        )

    async def _response(
        self,
        session: Any,
        thread_id: str,
        state: dict[str, Any],
        result: Any,
        usage: UsageMetadataCallbackHandler,
        started: float,
    ) -> ChatResponse:
        ids = [o.id for o in result.options or []]
        ids += [r.id for r in (result.recipe, result.details) if r is not None]
        recipes = await session.recipes(ids) if ids else {}
        return ChatResponse(
            thread_id=thread_id,
            language=state.get("language") or DEFAULT_LANGUAGE,
            reply=result.text if result.text is not None else result.reply,
            options=_options(result.options, recipes) if result.options is not None else None,
            comparison=_comparison(result.comparison),
            details=_card(result.details, recipes.get(result.details.id), with_image=False)
            if result.details is not None
            else None,
            recipe=_card(result.recipe, recipes.get(result.recipe.id), with_image=True)
            if result.recipe is not None
            else None,
            remembered=getattr(session, "remembered", None),
            metrics=self._metrics(result, state, usage, started),
        )

    # ------------------------------------------------------------ threads, profiles, images

    async def thread(self, thread_id: str) -> ThreadOut | None:
        """The thread's messages and its latest options, comparison and recipe."""
        worker = self.workers.get(thread_id)
        if worker is not None and not worker.task.done():

            async def read(session: Any) -> tuple[dict[str, Any], dict[int, dict[str, Any]]]:
                state = await session.state()
                return state, await session.recipes(self._ids(state))

            state, recipes = await worker.call(read)
        else:
            state = await self.read_state(thread_id) if self.read_state is not None else None
            if not state or not state.get("messages"):
                return None
            ids = self._ids(state)
            recipes = await self.read_recipes(ids) if self.read_recipes and ids else {}
        recipe = state.get("latest_recipe")
        return ThreadOut(
            thread_id=thread_id,
            language=state.get("language") or DEFAULT_LANGUAGE,
            messages=[
                MessageOut(role="user" if m.type == "human" else "assistant", text=str(m.content))
                for m in state.get("messages", [])
                if m.type in ("human", "ai")
            ],
            options=_options(state.get("last_options", []), recipes),
            comparison=_comparison(state.get("latest_comparison")),
            recipe=_card(recipe, recipes.get(recipe.id), with_image=True) if recipe else None,
        )

    @staticmethod
    def _ids(state: dict[str, Any]) -> list[int]:
        ids = [o.id for o in state.get("last_options", [])]
        if state.get("latest_recipe") is not None:
            ids.append(state["latest_recipe"].id)
        return ids

    async def profile(self, user: str) -> Any:
        return await self.profiles.get(normalize_user(user)) if self.profiles else None

    async def forget(self, user: str) -> None:
        """Delete the profile; live chats of this user won't save what was said before."""
        user = normalize_user(user)
        if self.profiles is not None:
            await self.profiles.delete(user)
        for worker in list(self.workers.values()):
            if worker.user == user and not worker.task.done():
                with contextlib.suppress(Exception):
                    await worker.call(lambda session: session.drop_unsaved())

    def image_path(self, recipe_id: int) -> Path | None:
        path = self.images_dir / f"{recipe_id}.png"
        return path if path.is_file() else None


# ---------------------------------------------------------------- the real thing


def default_manager(
    checkpoints_path: Path | None = None,
    profiles_path: Path | None = None,
    images_dir: Path = IMAGES_DIR,
) -> SessionManager:
    """Sessions on the real models, MCP server and Qdrant, saved in data/ like the terminal
    chat."""
    from tastyai.agents.nutrition import CACHE_PATH, NutritionCache
    from tastyai.agents.orchestrator.graph import CHECKPOINT_TYPES, Deps, Orchestrator
    from tastyai.agents.orchestrator.session import open_chat
    from tastyai.memory.store import (
        CHECKPOINTS_PATH,
        PROFILES_PATH,
        open_checkpointer,
        open_profile_store,
    )
    from tastyai.observability import get_tracer

    checkpoints_path = checkpoints_path or CHECKPOINTS_PATH
    profiles_path = profiles_path or PROFILES_PATH
    nutrition = NutritionCache(CACHE_PATH)
    tracer = get_tracer()

    def open_session(user: str, thread_id: str) -> AbstractAsyncContextManager[Any]:
        return open_chat(
            user=user,
            thread_id=thread_id,
            checkpoints_path=checkpoints_path,
            profiles_path=profiles_path,
            images_dir=images_dir,
            tracer=tracer,
            nutrition_cache=nutrition,
        )

    async def read_state(thread_id: str) -> dict[str, Any] | None:
        """A closed thread straight from the checkpoints: no session, no MCP server."""
        async with open_checkpointer(checkpoints_path, CHECKPOINT_TYPES) as saver:
            bot = Orchestrator(Deps(None, None, None, None), checkpointer=saver)
            return await bot.state(thread_id)

    async def read_recipes(ids: list[int]) -> dict[int, dict[str, Any]]:
        from tastyai.agents.orchestrator.session import call_tool
        from tastyai.agents.search_agent import open_mcp_tools

        async with open_mcp_tools() as tools:
            found = {}
            for recipe_id in ids:
                recipe = await call_tool(tools["get_recipe"], {"id": recipe_id})
                if isinstance(recipe, dict) and "error" not in recipe:
                    found[recipe_id] = recipe
            return found

    class Profiles:
        async def get(self, user: str) -> Any:
            async with open_profile_store(profiles_path) as store:
                return await store.get(user)

        async def delete(self, user: str) -> None:
            async with open_profile_store(profiles_path) as store:
                await store.delete(user)

    return SessionManager(
        open_session,
        profiles=Profiles(),
        images_dir=images_dir,
        read_state=read_state,
        read_recipes=read_recipes,
    )

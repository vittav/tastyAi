"""Langfuse tracing: one trace per chat turn (session = thread id, user = name, tag = language),
the LangChain callback inside it, and spans for the calls outside LangChain (image, profile
update). Tracing is optional: without keys, or if Langfuse is down, everything still works.
"""

import logging
import os
from collections.abc import Callable, Iterator, Mapping
from contextlib import ExitStack, contextmanager
from functools import cache
from typing import Any, Protocol

log = logging.getLogger("tastyai.observability")

# USD per million tokens (input, output) for the chat models we use through OpenRouter. The eval
# suite estimates costs from it, and Langfuse gets the same prices for OpenRouter's model names
# ("openai/gpt-4o-mini"), which its built-in list doesn't match.
# Cached input (OpenAI's prompt caching) has its own, lower price: (input, output, cache read).
PRICES = {"gpt-4o-mini": (0.15, 0.60, 0.075)}
DEFAULT_PRICE = PRICES["gpt-4o-mini"]


def turn_cost(usage_metadata: Mapping[str, Mapping[str, Any]]) -> float:
    """USD for the LLM calls recorded by a UsageMetadataCallbackHandler (same prices as the
    ones Langfuse gets)."""
    total = 0.0
    for model, usage in usage_metadata.items():
        price = next((p for name, p in PRICES.items() if name in model), DEFAULT_PRICE)
        cached = (usage.get("input_token_details") or {}).get("cache_read", 0) or 0
        total += (usage.get("input_tokens", 0) - cached) * price[0] / 1e6
        total += cached * price[2] / 1e6
        total += usage.get("output_tokens", 0) * price[1] / 1e6
    return total


class Span(Protocol):
    trace_id: str | None
    callbacks: list

    def update(self, **kwargs: Any) -> None: ...


class Tracer(Protocol):
    enabled: bool

    def turn(self, *, session_id: str, user_id: str, tags: list[str], input: str) -> Any: ...

    def span(self, name: str, **kwargs: Any) -> Any: ...

    def score(self, trace_id: str | None, name: str, value: float, comment: str | None = None
              ) -> None: ...  # fmt: skip

    def trace_url(self, trace_id: str | None) -> str | None: ...

    def flush(self) -> None: ...


class _NoSpan:
    trace_id: str | None = None
    callbacks: list = []

    def update(self, **kwargs: Any) -> None:
        pass


class NoTracer:
    """Tracing off: every call does nothing."""

    enabled = False

    @contextmanager
    def turn(self, **kwargs: Any) -> Iterator[_NoSpan]:
        yield _NoSpan()

    @contextmanager
    def span(self, name: str, **kwargs: Any) -> Iterator[_NoSpan]:
        yield _NoSpan()

    def score(self, trace_id, name, value, comment=None) -> None:
        pass

    def trace_url(self, trace_id) -> str | None:
        return None

    def flush(self) -> None:
        pass


class _LangfuseSpan:
    def __init__(self, observation: Any, callbacks: list) -> None:
        self.observation = observation
        self.trace_id: str | None = observation.trace_id
        self.callbacks = callbacks

    def update(self, **kwargs: Any) -> None:
        try:
            self.observation.update(**{k: v for k, v in kwargs.items() if v is not None})
        except Exception as error:  # noqa: BLE001 - tracing never breaks the chat
            log.debug("langfuse update failed: %s", error)


class LangfuseTracer:
    """Wraps a Langfuse client. `propagate` and `handler_factory` can be swapped in tests."""

    enabled = True

    def __init__(
        self,
        client: Any,
        propagate: Callable[..., Any] | None = None,
        handler_factory: Callable[[], Any] | None = None,
    ) -> None:
        self.client = client
        if propagate is None:
            from langfuse import propagate_attributes as propagate
        if handler_factory is None:
            from langfuse.langchain import CallbackHandler as handler_factory
        self.propagate, self.handler_factory = propagate, handler_factory

    @contextmanager
    def _observe(self, name: str, attributes: Mapping[str, Any] | None, **kwargs: Any):
        """The observation (and its trace attributes). If Langfuse fails, a span that does
        nothing; errors raised by the traced code itself pass through untouched."""
        stack = ExitStack()
        try:
            observation = stack.enter_context(
                self.client.start_as_current_observation(name=name, **kwargs)
            )
            if attributes:
                stack.enter_context(self.propagate(**attributes))
            span: Any = _LangfuseSpan(observation, [self.handler_factory()])
        except Exception as error:  # noqa: BLE001 - tracing never breaks the chat
            log.debug("tracing skipped for %s: %s", name, error)
            _close(stack, None, None, None)
            span = _NoSpan()
        try:
            yield span
        except BaseException as error:
            _close(stack, type(error), error, error.__traceback__)
            raise
        else:
            _close(stack, None, None, None)

    @contextmanager
    def turn(self, *, session_id: str, user_id: str, tags: list[str], input: str):
        attributes = {"session_id": session_id, "user_id": user_id, "tags": tags}
        with self._observe("chat turn", attributes, as_type="span", input=input) as span:
            yield span

    @contextmanager
    def span(
        self,
        name: str,
        *,
        trace_id: str | None = None,
        session_id: str | None = None,
        user_id: str | None = None,
        as_type: str = "span",
        **kwargs: Any,
    ):
        """Inside the current trace, or the given one. With neither, a new trace."""
        attributes = None
        if trace_id:
            kwargs["trace_context"] = {"trace_id": trace_id}
        elif session_id or user_id:
            attributes = {"session_id": session_id, "user_id": user_id}
        with self._observe(name, attributes, as_type=as_type, **kwargs) as span:
            yield span

    def score(self, trace_id, name, value, comment=None) -> None:
        if not trace_id:
            return
        try:
            self.client.create_score(trace_id=trace_id, name=name, value=value, comment=comment)
        except Exception as error:  # noqa: BLE001
            log.debug("langfuse score failed: %s", error)

    def trace_url(self, trace_id) -> str | None:
        if not trace_id:
            return None
        try:
            return self.client.get_trace_url(trace_id=trace_id)
        except Exception:  # noqa: BLE001
            return None

    def flush(self) -> None:
        try:
            self.client.flush()
        except Exception as error:  # noqa: BLE001
            log.debug("langfuse flush failed: %s", error)


def _close(stack: ExitStack, *exc: Any) -> None:
    try:
        stack.__exit__(*exc)
    except Exception as error:  # noqa: BLE001
        log.debug("langfuse close failed: %s", error)


def make_tracer(
    env: Mapping[str, str] | None = None, client_factory: Callable[..., Any] | None = None
) -> Tracer:
    """A Langfuse tracer if the keys are set and Langfuse answers; otherwise NoTracer and one
    warning."""
    env = os.environ if env is None else env
    public, secret = env.get("LANGFUSE_PUBLIC_KEY"), env.get("LANGFUSE_SECRET_KEY")
    if not public or not secret:
        log.warning("LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY not set: tracing is off")
        return NoTracer()
    host = env.get("LANGFUSE_HOST") or env.get("LANGFUSE_BASE_URL") or "http://localhost:3000"
    if client_factory is None:
        from langfuse import Langfuse as client_factory
    try:
        client = client_factory(public_key=public, secret_key=secret, host=host, timeout=5)
        if not client.auth_check():
            raise ConnectionError("authentication failed")
    except Exception as error:  # noqa: BLE001
        log.warning("Langfuse at %s can't be reached (%s): tracing is off", host, error)
        return NoTracer()
    try:
        ensure_model_prices(client)
    except Exception as error:  # noqa: BLE001 - traces still work, without LLM costs
        log.debug("couldn't add model prices to Langfuse: %s", error)
    return LangfuseTracer(client)


def ensure_model_prices(
    client: Any, prices: Mapping[str, tuple[float, float, float]] = PRICES
) -> None:
    """Adds an "openai/<model>" price to the Langfuse project when there's none yet, and
    replaces one added before cached input had its own price."""
    from langfuse.api.commons.types.pricing_tier_input import PricingTierInput

    models, page = [], 1
    while True:
        result = client.api.models.list(page=page, limit=100)
        models += result.data
        if page >= (getattr(result.meta, "total_pages", 1) or 1):
            break
        page += 1
    by_name = {m.model_name: m for m in models}
    for model, (input_price, output_price, cache_price) in prices.items():
        name = f"openai/{model}"
        existing = by_name.get(name)
        if existing is not None and "input_cache_read" in (getattr(existing, "prices", {}) or {}):
            continue
        if existing is not None:
            client.api.models.delete(id=existing.id)
        tier = PricingTierInput(
            name="Standard",
            is_default=True,
            priority=0,
            conditions=[],
            prices={
                "input": input_price / 1e6,
                "output": output_price / 1e6,
                "input_cache_read": cache_price / 1e6,
            },
        )
        client.api.models.create(
            model_name=name,
            match_pattern=f"(?i)^openai/{model}$",
            unit="TOKENS",
            pricing_tiers=[tier],
        )
        log.info("added the %s price to Langfuse", name)


@cache
def get_tracer() -> Tracer:
    """One tracer per process (so the warning is logged once, at start)."""
    return make_tracer()

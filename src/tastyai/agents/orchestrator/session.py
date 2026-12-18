"""A chat session: one MCP connection for the whole chat, shared by every search, plus memory
(the chat saved per thread, and the user's profile loaded at the start and updated at the end).
"""

import os
import sys
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool

from tastyai.agents.finalize import FinalRecipe, Nutrition, finalize_recipe
from tastyai.agents.nutrition import NutritionCache, estimate_nutrition, reuse_cached
from tastyai.agents.orchestrator.graph import CHECKPOINT_TYPES, Deps, Orchestrator, TurnResult
from tastyai.agents.orchestrator.language import update_language
from tastyai.agents.orchestrator.state import Option
from tastyai.agents.search_agent import make_model, open_mcp_tools, run_search_agent
from tastyai.agents.search_models import SearchRequest, SearchResult
from tastyai.memory.profile import (
    Choice,
    ProfileUpdate,
    merge_profile,
    profile_defaults,
    remembered_note,
)
from tastyai.memory.store import ProfileStore, normalize_user, open_checkpointer, open_profile_store
from tastyai.memory.update import extract_update
from tastyai.observability import NoTracer, Tracer, get_tracer
from tastyai.tools.image import (
    IMAGES_DIR,
    ImageGenerator,
    make_dish_image,
    openrouter_image_generator,
)

Opener = Callable[[], AbstractAsyncContextManager[dict[str, BaseTool]]]
FORGET_COMMAND = "/forget"
FORGOTTEN = {
    "en": "Done: I forgot your saved preferences. Your next chat starts fresh.",
    "es": "Listo: olvidé tus preferencias guardadas. Tu próximo chat empieza de cero.",
    "pt": "Pronto: esqueci suas preferências salvas. Seu próximo chat começa do zero.",
    "fr": "C'est fait : j'ai oublié vos préférences enregistrées. Le prochain chat repart de zéro.",
    "it": "Fatto: ho dimenticato le tue preferenze salvate. La prossima chat riparte da zero.",
    "de": "Erledigt: Ich habe deine gespeicherten Vorlieben vergessen. Der nächste Chat ist neu.",
}


class ChatSession:
    """One chat (thread) of one user, on top of the orchestrator."""

    def __init__(
        self,
        bot: Orchestrator,
        thread_id: str,
        user: str,
        profiles: ProfileStore | None,
        profile_model: Any,
        tools: dict[str, BaseTool],
        tracer: Tracer | None = None,
    ) -> None:
        self.bot, self.thread_id, self.user = bot, thread_id, user
        self.profiles, self.profile_model, self.tools = profiles, profile_model, tools
        self.tracer = tracer or NoTracer()
        self.last_trace_id: str | None = None
        self.remembered: dict[str, Any] | None = None  # what the profile applied this turn

    async def state(self) -> dict[str, Any]:
        return await self.bot.state(self.thread_id)

    async def send(self, text: str, callbacks: list | None = None) -> str:
        return (await self.send_turn(text, callbacks)).reply

    async def send_turn(self, text: str, callbacks: list | None = None) -> TurnResult:
        """One turn, traced: session = thread id, user = name, tag = the turn's language."""
        state = await self.state()
        language = update_language(
            state.get("language_state"),
            text,
            ignore=[o.title for o in state.get("last_options", [])],
        )  # the same rule the graph applies, so the tag is the language of this turn's reply
        with self.tracer.turn(
            session_id=self.thread_id, user_id=self.user, tags=[language.reply_code], input=text
        ) as trace:
            result = await self._turn(text, state, [*(callbacks or []), *trace.callbacks])
            trace.update(output=result.reply)
        if trace.trace_id:
            self.last_trace_id = trace.trace_id
            result.trace_id, result.trace_url = (
                trace.trace_id,
                self.tracer.trace_url(trace.trace_id),
            )
        return result

    async def _turn(self, text: str, state: dict[str, Any], callbacks: list) -> TurnResult:
        self.remembered = None
        if text.strip().lower() == FORGET_COMMAND:
            return await self._forget()
        initial = None
        if self.profiles is not None and not state.get("messages"):
            profile = await self.profiles.get(self.user)  # a new chat starts from the profile
            defaults = profile_defaults(profile)
            initial = {"constraints": defaults, "remembered_note": remembered_note(profile)}
            self.remembered = defaults.model_dump(exclude_none=True) or None
        return await self.bot.send_turn(text, self.thread_id, callbacks, initial=initial)

    async def _forget(self) -> TurnResult:
        if self.profiles is not None:
            await self.profiles.delete(self.user)
        state = await self.state()
        await self._mark_saved(state)  # what was said before /forget isn't saved again
        return TurnResult(FORGOTTEN.get(state.get("language", "en"), FORGOTTEN["en"]))

    async def recipes(self, ids: list[int]) -> dict[int, dict[str, Any]]:
        """Full recipes by id, through the MCP server (missing ids are left out)."""
        found = {}
        for recipe_id in dict.fromkeys(ids):
            recipe = await call_tool(self.tools["get_recipe"], {"id": recipe_id})
            if isinstance(recipe, dict) and "error" not in recipe:
                found[recipe_id] = recipe
        return found

    async def drop_unsaved(self) -> None:
        """After the profile is forgotten elsewhere: what was said so far isn't saved again."""
        await self._mark_saved(await self.state())

    async def _mark_saved(self, state: dict[str, Any]) -> None:
        if state.get("messages"):
            await self.bot.mark(
                self.thread_id,
                {
                    "memory_upto": len(state["messages"]),
                    "choices_saved": len(state.get("choices", [])),
                },
            )

    async def end(self, callbacks: list | None = None) -> None:
        """Update the profile from what was said and chosen since the last save (one LLM call)."""
        if self.profiles is None:
            return
        state = await self.state()
        new_messages = state.get("messages", [])[state.get("memory_upto", 0) :]
        choices = [Choice(**c) for c in state.get("choices", [])[state.get("choices_saved", 0) :]]
        said = any(m.type == "human" for m in new_messages)
        if not said and not choices:
            return
        update = ProfileUpdate()
        if said:  # traced in the last turn's trace (or a trace of its own when there's none)
            with self.tracer.span(
                "profile update",
                trace_id=self.last_trace_id,
                session_id=self.thread_id,
                user_id=self.user,
                input=[str(m.content) for m in new_messages if m.type == "human"],
            ) as span:
                update = await extract_update(
                    self.profile_model,
                    new_messages,
                    config={"callbacks": [*(callbacks or []), *span.callbacks]},
                )
                span.update(output=update.model_dump(exclude_defaults=True))
        if update != ProfileUpdate() or choices:
            old = await self.profiles.get(self.user)
            new = merge_profile(old, update, choices)
            if new != old:
                await self.profiles.put(self.user, new)
        await self._mark_saved(state)


async def call_tool(tool: BaseTool, args: dict[str, Any]) -> Any:
    """Call an MCP tool and return its structured result."""
    message = await tool.ainvoke(
        {"type": "tool_call", "id": f"orchestrator_{tool.name}", "name": tool.name, "args": args}
    )
    artifact = getattr(message, "artifact", None) or {}
    content = artifact.get("structured_content")
    if getattr(message, "status", "success") == "error" or content is None:
        return {"error": str(message.content)}
    if isinstance(content, dict) and set(content) == {"result"}:
        return content["result"]
    return content


@asynccontextmanager
async def open_chat(
    opener: Opener = open_mcp_tools,
    understand_model: Any = None,
    reply_model: Any = None,
    search_model: Any = None,
    format_model: Any = None,
    image_generator: ImageGenerator | None = None,
    images_dir: Path = IMAGES_DIR,
    user: str | None = None,
    thread_id: str | None = None,
    checkpoints_path: Path | None = None,
    profiles_path: Path | None = None,
    profile_model: Any = None,
    tracer: Tracer | None = None,
    nutrition_cache: NutritionCache | None = None,
) -> AsyncIterator[ChatSession]:
    """Open the MCP server once, close it when the chat ends.

    Chat models default to OPENROUTER_MODEL and the image to IMAGE_MODEL. Without
    `checkpoints_path` the chat lives in memory; without `profiles_path` there's no profile.
    A missing `thread_id` starts a new chat. On the way out the user's profile is updated.
    `tracer` defaults to Langfuse when its keys are set (see tastyai.observability).
    Nutrition estimates are cached in `nutrition_cache` (in memory for this chat by default).
    """
    nutrition_cache = nutrition_cache or NutritionCache()
    tracer = tracer or get_tracer()
    default = None
    needs_profile_model = profiles_path is not None and profile_model is None
    if None in (understand_model, reply_model, search_model, format_model) or needs_profile_model:
        default = make_model()
    generate = image_generator or openrouter_image_generator()
    async with AsyncExitStack() as stack:
        tools = await stack.enter_async_context(opener())
        checkpointer = None
        if checkpoints_path is not None:
            checkpointer = await stack.enter_async_context(
                open_checkpointer(checkpoints_path, CHECKPOINT_TYPES)
            )
        profiles = None
        if profiles_path is not None:
            profiles = await stack.enter_async_context(open_profile_store(profiles_path))
        search_tool, compare_tool = tools["search_recipes"], tools["compare_recipes"]
        get_tool = tools["get_recipe"]

        async def search(request: SearchRequest, callbacks: list | None = None) -> SearchResult:
            return await run_search_agent(
                request, search_model or default, search_tool, callbacks=callbacks
            )

        async def compare(ids: list[int]) -> dict[str, Any]:
            return await call_tool(compare_tool, {"ids": ids})

        async def recipes(ids: list[int]) -> dict[int, dict[str, Any]]:
            found = {}
            for recipe_id in ids:
                recipe = await call_tool(get_tool, {"id": recipe_id})
                if isinstance(recipe, dict) and "error" not in recipe:
                    found[recipe_id] = recipe
            return found

        async def nutrition(
            found: list[dict[str, Any]], callbacks: list | None = None
        ) -> dict[int, Nutrition]:
            return await estimate_nutrition(
                format_model or default,
                found,
                nutrition_cache,
                config={"callbacks": callbacks or []},
            )

        async def card(
            option: Option, language: str, callbacks: list | None = None
        ) -> tuple[dict[str, Any], FinalRecipe]:
            recipe = await call_tool(get_tool, {"id": option.id})
            if "error" in recipe:
                raise RuntimeError(f"get_recipe failed: {recipe['error']}")
            final = await finalize_recipe(
                recipe, language, format_model or default, config={"callbacks": callbacks or []}
            )
            return recipe, reuse_cached(final, nutrition_cache)  # same numbers as compared

        async def details(
            option: Option, language: str, callbacks: list | None = None
        ) -> FinalRecipe:
            return (await card(option, language, callbacks))[1]  # no image: not chosen

        async def finalize(
            option: Option, language: str, callbacks: list | None = None
        ) -> FinalRecipe:
            recipe, final = await card(option, language, callbacks)
            with tracer.span("image", as_type="generation", input={"id": option.id}) as span:
                image = await make_dish_image(recipe, generate, images_dir=images_dir)
                span.update(
                    model=None if image.cached else os.environ.get("IMAGE_MODEL"),
                    output=str(image.path) if image.path else image.error,
                    metadata={"cached": image.cached, "error": image.error},
                    usage_details={"input": image.input_tokens, "output": image.output_tokens}
                    if image.input_tokens or image.output_tokens
                    else None,
                    cost_details={"total": image.cost} if image.cost is not None else None,
                )
            return final.model_copy(
                update={
                    "image_path": str(image.path) if image.path else None,
                    "image_error": image.error,
                    "image_cost": image.cost,
                    "image_cached": image.cached,
                }
            )

        bot = Orchestrator(
            Deps(
                understand_model or default,
                reply_model or default,
                search,
                compare,
                finalize,
                details,
                recipes,
                nutrition,
            ),
            checkpointer=checkpointer,
        )
        session = ChatSession(
            bot,
            thread_id or uuid.uuid4().hex[:8],
            normalize_user(user),
            profiles,
            profile_model or default,
            tools,
            tracer,
        )
        try:
            yield session
        finally:
            try:
                await session.end()
            except Exception as error:  # noqa: BLE001 - never lose the chat over the profile
                print(f"  profile update failed ({type(error).__name__}: {error})", file=sys.stderr)

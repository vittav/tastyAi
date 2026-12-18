"""The orchestrator: a LangGraph graph that owns the conversation state and routes each turn.

start (language) -> understand -> search | compare | choose | other -> reply
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph

from tastyai.agents.finalize import FinalRecipe
from tastyai.agents.orchestrator.language import update_language
from tastyai.agents.orchestrator.reply import build_facts, loosened_notes, write_reply
from tastyai.agents.orchestrator.rules import apply_relative, merge_constraints, resolve_options
from tastyai.agents.orchestrator.state import ChatState, Option
from tastyai.agents.orchestrator.understand import understand
from tastyai.agents.search_models import Filters, SearchRequest, SearchResult

# Our Pydantic types in the state, allowed when the checkpoint is read back.
CHECKPOINT_TYPES = [
    ("tastyai.agents.search_models", "Filters"),
    ("tastyai.agents.search_models", "Candidate"),
    ("tastyai.agents.search_models", "SearchResult"),
    ("tastyai.agents.orchestrator.state", "Option"),
    ("tastyai.agents.orchestrator.state", "Understanding"),
    ("tastyai.agents.orchestrator.state", "UnderstoodConstraints"),
    ("tastyai.agents.orchestrator.language", "LanguageState"),
    ("tastyai.agents.finalize", "FinalRecipe"),
    ("tastyai.agents.finalize", "Nutrition"),
]

SearchFn = Callable[[SearchRequest, list | None], Awaitable[SearchResult]]
CompareFn = Callable[[list[int]], Awaitable[dict[str, Any]]]
FinalizeFn = Callable[[Option, str, list | None], Awaitable[FinalRecipe]]


@dataclass
class Deps:
    understand_model: Any  # chat model with with_structured_output
    reply_model: Any  # chat model
    search: SearchFn  # the search agent, on the chat's MCP connection
    compare: CompareFn  # MCP compare_recipes
    finalize: FinalizeFn | None = None  # get_recipe + format call + image; None: only confirm


@dataclass
class TurnResult:
    reply: str
    recipe: FinalRecipe | None = field(default=None)
    trace_id: str | None = None
    trace_url: str | None = None


def _message(state: ChatState) -> str:
    return str(state["messages"][-1].content)


def _invalid_note(invalid: list[int], options: list[Option]) -> str:
    if not options:
        return (
            "No options have been shown yet, so nothing can be picked: ask what they'd like to eat."
        )
    return (
        f"The user referred to option {', '.join(map(str, invalid))}, but only {len(options)} "
        "options were shown: nothing was picked. Ask which one they mean."
    )


def build_graph(deps: Deps) -> StateGraph:
    async def start(state: ChatState) -> dict:
        shown = state.get("last_options", [])
        language = update_language(
            state.get("language_state"), _message(state), ignore=[o.title for o in shown]
        )
        return {
            "language_state": language,
            "language": language.reply_code,
            "constraints": state.get("constraints", Filters()),
            "options_shown": state.get("options_shown", []),
            "last_options": shown,
            "chosen_id": state.get("chosen_id"),
            "choices": state.get("choices", []),
            "remembered_note": None,  # only for the first reply
            # turn fields
            "understanding": None,
            "search_result": None,
            "comparison": None,
            "chosen": None,
            "final_recipe": None,
            "notes": [state["remembered_note"]] if state.get("remembered_note") else [],
            "reply_facts": None,
        }

    async def understand_node(state: ChatState, config: RunnableConfig) -> dict:
        result = await understand(
            deps.understand_model,
            _message(state),
            state["last_options"],
            state["messages"][:-1],
            state["constraints"],
            config=config,
        )
        return {"understanding": result}

    def route(state: ChatState) -> str:
        intent = state["understanding"].intent
        return "search" if intent in ("search", "refine") else intent

    async def search_node(state: ChatState, config: RunnableConfig) -> dict:
        u = state["understanding"]
        message = _message(state)
        refine = u.intent == "refine"
        meant, invalid = resolve_options(u.options, state["last_options"])
        if invalid:
            return {"notes": state["notes"] + [_invalid_note(invalid, state["last_options"])]}
        constraints = merge_constraints(state["constraints"], u.constraints, u.removed_constraints)
        notes: list[str] = []
        if u.relative_changes:
            constraints, notes = apply_relative(
                constraints, u.relative_changes, meant[0] if meant else None, state["last_options"]
            )
        if refine:
            request = f"{state.get('request') or ''}\nFollow-up: {message}".strip()
            exclude = [o.id for o in state["options_shown"]]
        else:
            request, exclude = message, []

        result = await deps.search(
            SearchRequest(request=request, constraints=constraints, exclude_ids=exclude),
            config.get("callbacks"),
        )
        options = [Option(**c.model_dump()) for c in result.candidates]
        seen = {o.id for o in state["options_shown"]}
        return {
            "constraints": constraints,
            "request": state.get("request") if refine else message,
            "search_result": result,
            "last_options": options,
            "options_shown": state["options_shown"] + [o for o in options if o.id not in seen],
            "notes": state["notes"] + notes + loosened_notes(result, constraints),
        }

    async def compare_node(state: ChatState) -> dict:
        options = state["last_options"]
        meant, invalid = resolve_options(state["understanding"].options, options)
        if invalid:
            return {"notes": state["notes"] + [_invalid_note(invalid, options)]}
        if not meant:
            meant = options
        if len(meant) < 2:
            return {
                "notes": state["notes"] + ["Comparing needs at least two options: ask which ones."]
            }
        return {"comparison": await deps.compare([o.id for o in meant])}

    async def choose_node(state: ChatState, config: RunnableConfig) -> dict:
        options = state["last_options"]
        meant, invalid = resolve_options(state["understanding"].options, options)
        if invalid or not options:
            return {"notes": state["notes"] + [_invalid_note(invalid or [1], options)]}
        if len(meant) != 1:
            return {
                "notes": state["notes"]
                + ["It isn't clear which option the user picked: ask which one."]
            }
        chosen = meant[0]
        update: dict = {
            "chosen_id": chosen.id,
            "chosen": chosen,
            "choices": state["choices"] + [{"id": chosen.id, "title": chosen.title}],
        }
        if deps.finalize is not None:
            recipe = await deps.finalize(chosen, state["language"], config.get("callbacks"))
            update["final_recipe"] = recipe
            if recipe.image_error:
                update["notes"] = state["notes"] + [
                    "The image of the dish couldn't be made: say so briefly."
                ]
        return update

    async def other_node(state: ChatState) -> dict:
        return {}

    async def reply_node(state: ChatState, config: RunnableConfig) -> dict:
        facts = build_facts(state, _message(state))
        text = await write_reply(deps.reply_model, facts, config=config)
        return {"messages": [AIMessage(text)], "reply_facts": facts}

    graph = StateGraph(ChatState)
    graph.add_node("start", start)
    graph.add_node("understand", understand_node)
    graph.add_node("search", search_node)
    graph.add_node("compare", compare_node)
    graph.add_node("choose", choose_node)
    graph.add_node("other", other_node)
    graph.add_node("reply", reply_node)
    graph.add_edge(START, "start")
    graph.add_edge("start", "understand")
    graph.add_conditional_edges("understand", route, ["search", "compare", "choose", "other"])
    for node in ("search", "compare", "choose", "other"):
        graph.add_edge(node, "reply")
    graph.add_edge("reply", END)
    return graph


class Orchestrator:
    """One compiled graph; the state of each chat (thread) lives in memory between turns."""

    def __init__(self, deps: Deps, checkpointer: Any = None) -> None:
        """Without a checkpointer, chats live in memory only."""
        if checkpointer is None:
            serde = JsonPlusSerializer(allowed_msgpack_modules=CHECKPOINT_TYPES)
            checkpointer = MemorySaver(serde=serde)
        self.graph = build_graph(deps).compile(checkpointer=checkpointer)

    async def send_turn(
        self,
        text: str,
        thread_id: str = "chat",
        callbacks: list | None = None,
        initial: dict[str, Any] | None = None,
    ) -> TurnResult:
        """The reply, and the final recipe when this turn chose one.

        `initial`: state to start a new chat with (e.g. the user's default constraints).
        """
        config = {"configurable": {"thread_id": thread_id}, "callbacks": callbacks or []}
        inputs = {**(initial or {}), "messages": [HumanMessage(text)]}
        state = await self.graph.ainvoke(inputs, config=config)
        return TurnResult(str(state["messages"][-1].content), state.get("final_recipe"))

    async def send(self, text: str, thread_id: str = "chat", callbacks: list | None = None) -> str:
        return (await self.send_turn(text, thread_id, callbacks)).reply

    async def mark(self, thread_id: str, values: dict[str, Any]) -> None:
        """Change state values between turns (used by memory)."""
        config = {"configurable": {"thread_id": thread_id}}
        await self.graph.aupdate_state(config, values, as_node="reply")

    async def state(self, thread_id: str = "chat") -> dict[str, Any]:
        snapshot = await self.graph.aget_state({"configurable": {"thread_id": thread_id}})
        return dict(snapshot.values)

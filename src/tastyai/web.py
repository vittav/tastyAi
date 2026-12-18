"""Web chat: python -m tastyai.web, then open http://localhost:7860.

Two columns: the chat on the left; on the right the current options as short cards and, once
a recipe is chosen, its card and image. Example messages from the brief are buttons.

Each browser tab is its own chat: its own orchestrator state and its own MCP connection,
for the name typed in the name field (its saved profile is used and updated),
held by a background task that lives as long as the tab (the MCP client must be opened and
closed in the same task, and Gradio runs every event in a new one).
"""

import asyncio
from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from tastyai.agents.finalize import FinalRecipe, render_recipe
from tastyai.agents.orchestrator.graph import TurnResult
from tastyai.agents.orchestrator.state import Option
from tastyai.memory.store import CHECKPOINTS_PATH, PROFILES_PATH, normalize_user
from tastyai.tools.image import IMAGES_DIR

HOST, PORT = "127.0.0.1", 7860
OpenChat = Callable[..., AbstractAsyncContextManager[Any]]  # open_chat(user=...)
EXAMPLES = [  # the brief's conversation
    "Hola, busco una cena italiana que sea baja en carbohidratos",
    "Me gusta el primero, pero no tengo mucho tiempo. ¿Algo más rápido?",
    "¿Cómo se compara el tiempo de preparación del primero con el segundo?",
    "Me quedo con el segundo",
]
NO_OPTIONS = "_The options will show up here._"


@dataclass
class Panel:
    """What the right column shows: the current options, then the chosen recipe."""

    options: list[Option] = field(default_factory=list)
    recipe: FinalRecipe | None = None


def options_markdown(options: Sequence[Option]) -> str:
    """One short card per option: title, time, carb level, diet."""
    if not options:
        return NO_OPTIONS
    cards = []
    for i, o in enumerate(options, 1):
        facts = [f"⏱ {o.total_time_min} min", f"carbs {o.carb_level}"]
        facts += [t.replace("_", " ") for t in o.diet_tags]
        cards.append(f"**{i}. {o.title}**  \n{' · '.join(facts)}")
    return "\n\n---\n\n".join(cards)


def recipe_markdown(recipe: FinalRecipe | None) -> str:
    return render_recipe(recipe) if recipe is not None else ""


def panel_image(panel: Panel) -> str | None:
    if panel.recipe is None or not panel.recipe.image_path:
        return None
    return str(Path(panel.recipe.image_path).resolve())


def _with_trace(reply: str, url: str | None) -> str:
    """The reply, with a small trace link under it (not part of the reply text)."""
    return f"{reply}\n\n<sub>[trace]({url})</sub>" if url else reply


class _Tab:
    """One chat, run by its own task; messages go through a queue."""

    def __init__(self, open_chat: OpenChat, user: str) -> None:
        self.user = user
        self.queue: asyncio.Queue = asyncio.Queue()
        self.task = asyncio.create_task(self._run(open_chat))

    async def _run(self, open_chat: OpenChat) -> None:
        try:
            async with open_chat(user=self.user) as bot:
                while (item := await self.queue.get()) is not None:
                    text, future = item
                    try:
                        future.set_result(await bot.send_turn(text))
                    except Exception as error:  # noqa: BLE001 - shown to this tab only
                        future.set_exception(error)
        except Exception as error:  # noqa: BLE001 - the chat couldn't start
            while not self.queue.empty():
                item = self.queue.get_nowait()
                if item is not None:
                    item[1].set_exception(error)
            raise

    async def send(self, text: str) -> TurnResult:
        if self.task.done():
            self.task.result()  # raises why the chat stopped
            raise RuntimeError("This chat has ended. Reload the page to start a new one.")
        future = asyncio.get_running_loop().create_future()
        await self.queue.put((text, future))
        return await future

    async def close(self) -> None:
        if not self.task.done():
            await self.queue.put(None)
        await asyncio.gather(self.task, return_exceptions=True)


class ChatTabs:
    """The open chats, by browser session."""

    def __init__(self, open_chat: OpenChat) -> None:
        self.open_chat = open_chat
        self.tabs: dict[str, _Tab] = {}

    async def send(self, tab_id: str, text: str, user: str | None = None) -> TurnResult:
        user = normalize_user(user)
        tab = self.tabs.get(tab_id)
        if tab is not None and tab.user != user:  # another name: end that chat, start a new one
            await self.close(tab_id)
            tab = None
        if tab is None:
            tab = self.tabs[tab_id] = _Tab(self.open_chat, user)
        return await tab.send(text)

    async def respond(
        self,
        message: str,
        history: list,
        tab_id: str,
        user: str | None = None,
        panel: Panel | None = None,
    ) -> tuple[list[dict], Panel]:
        """Chat history and right panel after one turn.

        The chat gets the reply; new options and the chosen recipe go to the panel.
        """
        history = list(history or []) + [{"role": "user", "content": message}]
        panel = panel or Panel()
        try:
            turn = await self.send(tab_id, message, user)
        except Exception as error:  # noqa: BLE001
            reply = {"role": "assistant", "content": f"Something went wrong: {error}"}
            return history + [reply], panel
        reply = _with_trace(turn.reply, getattr(turn, "trace_url", None))
        history.append({"role": "assistant", "content": reply})
        if getattr(turn, "options", None):
            panel = Panel(options=list(turn.options))
        if turn.recipe is not None:
            panel = replace(panel, recipe=turn.recipe)
        return history, panel

    async def close(self, tab_id: str) -> None:
        tab = self.tabs.pop(tab_id, None)
        if tab is not None:
            await tab.close()

    async def close_all(self) -> None:
        for tab_id in list(self.tabs):
            await self.close(tab_id)


def build_app(tabs: ChatTabs):
    import gradio as gr

    with gr.Blocks(title="TastyAI") as demo:
        panel_state = gr.State(Panel())
        with gr.Row(equal_height=False):
            with gr.Column(scale=3):
                with gr.Row():
                    gr.Markdown(
                        "## TastyAI\nTell me what you'd like to eat, in any language.",
                    )
                    name = gr.Textbox(
                        label="Name (/forget deletes what I remember)",
                        value="guest",
                        max_lines=1,
                        scale=0,
                        min_width=180,
                    )
                chatbot = gr.Chatbot(height=560, show_label=False)
                box = gr.Textbox(
                    placeholder="e.g. Hola, busco una cena italiana baja en carbohidratos",
                    show_label=False,
                    autofocus=True,
                )
                with gr.Row():
                    buttons = [gr.Button(text, size="sm") for text in EXAMPLES]
            with gr.Column(scale=2):
                gr.Markdown("### Options")
                options_md = gr.Markdown(NO_OPTIONS)
                image = gr.Image(show_label=False, visible=False, height=320)
                recipe_md = gr.Markdown()

        outputs = [chatbot, panel_state, options_md, recipe_md, image]

        def view(history: list, panel: Panel) -> tuple:
            path = panel_image(panel)
            return (
                history,
                panel,
                options_markdown(panel.options),
                recipe_markdown(panel.recipe),
                gr.update(value=path, visible=path is not None),
            )

        async def send(message: str, history: list, user: str, panel: Panel, request):
            pending = list(history or []) + [{"role": "user", "content": message}]
            yield view(pending, panel)
            history, panel = await tabs.respond(message, history, request.session_hash, user, panel)
            yield view(history, panel)

        async def on_submit(message: str, history: list, user: str, panel: Panel,
                            request: gr.Request):  # fmt: skip
            if not message.strip():
                yield "", *view(history, panel)
                return
            async for out in send(message, history, user, panel, request):
                yield "", *out

        def example(text: str):
            async def on_click(history: list, user: str, panel: Panel, request: gr.Request):
                async for out in send(text, history, user, panel, request):
                    yield out

            return on_click

        async def on_unload(request: gr.Request) -> None:
            await tabs.close(request.session_hash)

        box.submit(on_submit, [box, chatbot, name, panel_state], [box, *outputs])
        for button, text in zip(buttons, EXAMPLES, strict=True):
            button.click(example(text), [chatbot, name, panel_state], outputs)
        demo.unload(on_unload)
    return demo


def main() -> None:
    import functools

    from tastyai.agents.orchestrator.session import open_chat

    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    chat = functools.partial(
        open_chat, checkpoints_path=CHECKPOINTS_PATH, profiles_path=PROFILES_PATH
    )
    demo = build_app(ChatTabs(chat))
    demo.queue().launch(
        server_name=HOST, server_port=PORT, allowed_paths=[str(IMAGES_DIR.resolve())]
    )


if __name__ == "__main__":
    main()

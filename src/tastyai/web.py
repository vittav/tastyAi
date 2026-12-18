"""Web chat: python -m tastyai.web, then open http://localhost:7860.

Each browser tab is its own chat: its own orchestrator state and its own MCP connection,
for the name typed in the name field (its saved profile is used and updated),
held by a background task that lives as long as the tab (the MCP client must be opened and
closed in the same task, and Gradio runs every event in a new one).
"""

import asyncio
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Any

from tastyai.agents.finalize import render_recipe
from tastyai.agents.orchestrator.graph import TurnResult
from tastyai.memory.store import CHECKPOINTS_PATH, PROFILES_PATH, normalize_user
from tastyai.tools.image import IMAGES_DIR

HOST, PORT = "127.0.0.1", 7860
OpenChat = Callable[..., AbstractAsyncContextManager[Any]]  # open_chat(user=...)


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
        self, message: str, history: list, tab_id: str, user: str | None = None
    ) -> list[dict]:
        """Chatbot history after one turn: the reply, then the recipe card and image if any."""
        history = list(history or []) + [{"role": "user", "content": message}]
        try:
            turn = await self.send(tab_id, message, user)
        except Exception as error:  # noqa: BLE001
            return history + [{"role": "assistant", "content": f"Something went wrong: {error}"}]
        history.append({"role": "assistant", "content": turn.reply})
        if turn.recipe is not None:
            history.append({"role": "assistant", "content": render_recipe(turn.recipe)})
            if turn.recipe.image_path:
                path = str(Path(turn.recipe.image_path).resolve())
                history.append({"role": "assistant", "content": {"path": path}})
        if getattr(turn, "trace_url", None):  # under the reply, to look the turn up in Langfuse
            history.append({"role": "assistant", "content": f"[trace]({turn.trace_url})"})
        return history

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
        gr.Markdown(
            "# TastyAI\nTell me what you'd like to eat, in any language. I'll suggest 2-3 "
            "recipes, answer questions about them, and give you the full recipe with a picture "
            "when you choose one."
        )
        name = gr.Textbox(
            label="Your name (to remember your preferences; /forget deletes them)",
            value="guest",
            max_lines=1,
        )
        chatbot = gr.Chatbot(height=620, label="TastyAI")
        box = gr.Textbox(
            placeholder="e.g. Hola, busco una cena italiana baja en carbohidratos",
            show_label=False,
            autofocus=True,
        )

        async def on_submit(message: str, history: list, user: str, request: gr.Request):
            if not message.strip():
                yield "", history
                return
            yield "", list(history or []) + [{"role": "user", "content": message}]
            yield "", await tabs.respond(message, history, request.session_hash, user)

        async def on_unload(request: gr.Request) -> None:
            await tabs.close(request.session_hash)

        box.submit(on_submit, [box, chatbot, name], [box, chatbot])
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

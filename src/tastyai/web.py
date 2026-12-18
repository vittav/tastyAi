"""Web chat: python -m tastyai.web, then open http://localhost:7860.

Each browser tab is its own chat: its own orchestrator state and its own MCP connection,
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
from tastyai.tools.image import IMAGES_DIR

HOST, PORT = "127.0.0.1", 7860
OpenChat = Callable[[], AbstractAsyncContextManager[Any]]


class _Tab:
    """One chat, run by its own task; messages go through a queue."""

    def __init__(self, open_chat: OpenChat) -> None:
        self.queue: asyncio.Queue = asyncio.Queue()
        self.task = asyncio.create_task(self._run(open_chat))

    async def _run(self, open_chat: OpenChat) -> None:
        try:
            async with open_chat() as bot:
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

    async def send(self, tab_id: str, text: str) -> TurnResult:
        if tab_id not in self.tabs:
            self.tabs[tab_id] = _Tab(self.open_chat)
        return await self.tabs[tab_id].send(text)

    async def respond(self, message: str, history: list, tab_id: str) -> list[dict]:
        """Chatbot history after one turn: the reply, then the recipe card and image if any."""
        history = list(history or []) + [{"role": "user", "content": message}]
        try:
            turn = await self.send(tab_id, message)
        except Exception as error:  # noqa: BLE001
            return history + [{"role": "assistant", "content": f"Something went wrong: {error}"}]
        history.append({"role": "assistant", "content": turn.reply})
        if turn.recipe is not None:
            history.append({"role": "assistant", "content": render_recipe(turn.recipe)})
            if turn.recipe.image_path:
                path = str(Path(turn.recipe.image_path).resolve())
                history.append({"role": "assistant", "content": {"path": path}})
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
        chatbot = gr.Chatbot(height=620, label="TastyAI")
        box = gr.Textbox(
            placeholder="e.g. Hola, busco una cena italiana baja en carbohidratos",
            show_label=False,
            autofocus=True,
        )

        async def on_submit(message: str, history: list, request: gr.Request):
            if not message.strip():
                yield "", history
                return
            yield "", list(history or []) + [{"role": "user", "content": message}]
            yield "", await tabs.respond(message, history, request.session_hash)

        async def on_unload(request: gr.Request) -> None:
            await tabs.close(request.session_hash)

        box.submit(on_submit, [box, chatbot], [box, chatbot])
        demo.unload(on_unload)
    return demo


def main() -> None:
    from tastyai.agents.orchestrator.session import open_chat

    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    demo = build_app(ChatTabs(open_chat))
    demo.queue().launch(
        server_name=HOST, server_port=PORT, allowed_paths=[str(IMAGES_DIR.resolve())]
    )


if __name__ == "__main__":
    main()

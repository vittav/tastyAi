"""Terminal chat: python -m tastyai.chat (type "exit" to quit)."""

import asyncio
import sys
import time
from collections.abc import Callable
from typing import Any

from langchain_core.callbacks import UsageMetadataCallbackHandler

from tastyai.agents.finalize import render_recipe
from tastyai.agents.orchestrator.session import open_chat

GREETING = "TastyAI: tell me what you'd like to eat, in any language. Type 'exit' to quit."


async def run_chat(
    open_chat_fn: Callable[[], Any] = open_chat,
    read: Callable[[str], str] = input,
    write: Callable[[str], None] = print,
) -> None:
    async with open_chat_fn() as bot:
        write(GREETING)
        while True:
            try:
                text = (await asyncio.to_thread(read, "\nyou> ")).strip()
            except (EOFError, KeyboardInterrupt):
                break
            if text.lower() == "exit":
                break
            if not text:
                continue
            usage = UsageMetadataCallbackHandler()
            started = time.perf_counter()
            turn = await bot.send_turn(text, callbacks=[usage])
            tokens = sum(u.get("total_tokens", 0) for u in usage.usage_metadata.values())
            write(f"\ntastyai> {turn.reply}")
            if turn.recipe is not None:
                write("\n" + render_recipe(turn.recipe))
                if turn.recipe.image_path:
                    write(f"\nImage: {turn.recipe.image_path}")
            write(f"  ({time.perf_counter() - started:.1f}s, {tokens:,} tokens)")


def main() -> None:
    try:
        asyncio.run(run_chat())
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()

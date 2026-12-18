"""Terminal chat: python -m tastyai.chat [--user NAME] [--thread ID] (type "exit" to quit).

The chat is saved after every turn in data/checkpoints.sqlite: run again with --thread to
resume it. The user's profile (data/profiles.sqlite) is loaded at the start and updated at the
end. Type /forget to delete it.
"""

import argparse
import asyncio
import functools
import sys
import time
from collections.abc import Callable
from typing import Any

from langchain_core.callbacks import UsageMetadataCallbackHandler

from tastyai.agents.finalize import render_recipe
from tastyai.agents.nutrition import CACHE_PATH as NUTRITION_PATH
from tastyai.agents.nutrition import NutritionCache
from tastyai.agents.orchestrator.session import open_chat
from tastyai.memory.store import CHECKPOINTS_PATH, PROFILES_PATH

GREETING = "TastyAI: tell me what you'd like to eat, in any language. Type 'exit' to quit."


async def run_chat(
    open_chat_fn: Callable[[], Any] = open_chat,
    read: Callable[[str], str] = input,
    write: Callable[[str], None] = print,
) -> None:
    async with open_chat_fn() as bot:
        write(GREETING)
        if getattr(bot, "thread_id", None):
            write(
                f"(user {bot.user}, thread {bot.thread_id}: resume with --thread {bot.thread_id})"
            )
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
            trace = f", trace {turn.trace_id}" if getattr(turn, "trace_id", None) else ""
            write(f"  ({time.perf_counter() - started:.1f}s, {tokens:,} tokens{trace})")


def chat_options(argv: list[str] | None = None) -> dict[str, Any]:
    parser = argparse.ArgumentParser(description="TastyAI terminal chat.")
    parser.add_argument("--user", default="guest", help="your name, for your saved profile")
    parser.add_argument("--thread", help="resume this chat")
    args = parser.parse_args(argv)
    return {"user": args.user, "thread_id": args.thread}


def main(argv: list[str] | None = None) -> None:
    chat = functools.partial(
        open_chat,
        **chat_options(argv),
        checkpoints_path=CHECKPOINTS_PATH,
        profiles_path=PROFILES_PATH,
        nutrition_cache=NutritionCache(NUTRITION_PATH),
    )
    try:
        asyncio.run(run_chat(chat))
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()

"""Profile update at the end of a chat: one cheap LLM call over what the user wrote."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from langchain_core.messages import AnyMessage, HumanMessage, SystemMessage

from tastyai.memory.profile import ProfileUpdate

PROMPT = (Path(__file__).parents[1] / "agents" / "prompts" / "profile_update.md").read_text(
    encoding="utf-8"
)


async def extract_update(
    model: Any, messages: Sequence[AnyMessage], config: dict | None = None
) -> ProfileUpdate:
    """Only the user's own messages are sent: the assistant's text isn't what they said."""
    said = [str(m.content) for m in messages if m.type == "human"]
    structured = model.with_structured_output(ProfileUpdate, method="function_calling")
    result = await structured.ainvoke(
        [
            SystemMessage(PROMPT),
            HumanMessage("User messages:\n" + "\n".join(f"- {s}" for s in said)),
        ],
        config=config,
    )
    return result if isinstance(result, ProfileUpdate) else ProfileUpdate.model_validate(result)

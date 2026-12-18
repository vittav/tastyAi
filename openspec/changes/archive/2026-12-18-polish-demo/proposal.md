## Why
I ran a real conversation in the web chat before recording the demo, and it went badly. "Gosto de coisas com carne" got a question back instead of options, "filet mignon" found only a hamburger steak, asking for details repeated the same summary twice, "Não" restarted the chat, a recipe called "A Meal" was suggested, and the interface was one long column with trace links in every message. Four causes explain most of it: food preferences don't carry over between messages, there's no way to ask for details without choosing, short answers lose the context, and junk titles reach the user.

## What Changes
- The orchestrator keeps a running description of what the user wants to eat ("almoço com carne, filet mignon") and every search uses it.
- A new `details` intent shows a recipe's ingredients and steps without choosing it and without an image.
- Short answers like "não" or "ok" are answered in the context of the options on screen.
- Replies fit the number of options (one option isn't "which of them").
- The search agent skips junk titles like "A Meal".
- The web chat gets a two-column layout: chat on the left, the current options and the chosen recipe with its image on the right, example messages as buttons, and a small trace link.

## Out of scope
- Changing the data or reloading Qdrant
- New languages or new filters
- Styling beyond the layout

## Impact
- Modified capabilities: `orchestrator`, `search-agent`, `finalize` (new requirements)
- Code: understand prompt and state, reply prompt, search rules, web chat
- New eval cases for the fixed problems

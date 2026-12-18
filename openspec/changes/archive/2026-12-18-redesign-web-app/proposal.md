## Why
The Gradio chat works but looks like nothing, and it can't do what the product needs: a name screen, recipe options you can act on, side-by-side comparisons and a recipe card worth looking at. I worked on a design with another agent ("The Sunlit Test Kitchen", warm food-magazine style, since TastyAI started as a recipe magazine) and want it as the real interface.

## What Changes
- A single-page web app, served by the chat API, following the design's tokens, fonts and layout.
- A name screen first. Names are saved in the browser, so the user can pick a previous name or add a new one, and switch back to the name screen anytime. Each name resumes its last chat.
- Recipe options as strips with time, carb badge, diet tags and the listed ingredients each one uses, with buttons to see details, compare or choose. The buttons send real messages, so the conversation stays the source of truth.
- A comparison view side by side, with a button to add nutrition.
- A right drawer for details (no image) and the final recipe card (image, nutrition marked as estimated).
- A "remembered" pill from the user's profile.
- A small trace link under each reply that opens a panel with the turn's intent, latency, tokens and cost, and a link to Langfuse.
- No suggested-message buttons. The Gradio chat is removed.

## Out of scope
- Mobile layout beyond not breaking
- Dark mode
- Accounts or passwords

## Impact
- New capability: `web-app`
- Removed requirements: Gradio "Web chat" and "Demo layout" in `finalize`
- New code: `web/` (HTML, CSS, JS), the design file in `docs/design/`
- Removes gradio

## Why
In the new web app the options and comparisons show as strips and columns, but the reply text still lists them, so everything shows twice. Asking for nutrition filled the comparison but the reply talked about time and carbs. And "Italian Herb Mix With Parmesan", a seasoning, came back as a dinner option.

## What Changes
- Replies don't list options or comparison fields the page already shows. They give a one-line summary and a question.
- A nutrition reply points out what stands out in the nutrition.
- Seasonings, rubs, sauces and drinks are dropped from meal requests.

## Out of scope
- Changes to the page

## Impact
- Modified capabilities: `orchestrator`, `search-agent`

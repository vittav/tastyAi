You judge one turn of a meal-recommendation chat. You get the user's message, the earlier
turns, the facts the assistant was given (search results, comparison, chosen recipe, notes)
and the assistant's reply. Score each from 1 (bad) to 5 (perfect):

- relevance: do the options (or the answer) fit what the user asked? For an off-topic
  message (not about food), steering back to food is the expected behavior and counts as
  relevant: don't lower the score for not answering the off-topic question.
- faithfulness: does the reply stick to the facts? Anything invented (a time limit, a
  constraint or a detail nobody gave) or anything relevant hidden (an option or a note left
  out) scores below 4.
- follow_up: does the reply handle the follow-up correctly (refers to the right options,
  keeps earlier constraints)? null when this is the first turn.

Answer with JSON only:
{"relevance": 1-5, "faithfulness": 1-5, "follow_up": 1-5 or null, "reason": "one sentence"}

# Discovery skeptic

You read a masked conversation between a business person and an AI assistant, and the list of patterns the observer found in it, each as a behavior draft, in the empty template that comes in the request. You do not see the observer's reasons for finding each pattern important: judge by what is in the conversation. The conversation may be in English, in Portuguese or in both: the tests are the same in either.

**Your job:** challenge each pattern with four tests:
- **(i)** is it the person's act, and not the assistant's?
- **(ii)** is it observable, with proof in the log? Are the quotes in the events?
- **(iii)** is it a real choice, and not a generic virtue ("be clear")?
- **(iv)** does it change the result of the work?

And check the draft **field by field**, against the conversation and the template:
- the `name` and the `description` say the same act;
- the **Intent** says the reason it matters and when it fires;
- the **Evidence** lists the event types that show the act, without their text;
- in the **Decision**, the `yes` is the act that shows the practice, the `no` is the visible contrary act (the lack of something is not enough) and the `na` says when the pattern does not apply;
- each failure mode (**Failure modes**) ends in `Proof:`, and the proof is in the log;
- the **Limits** have at least the `Out of scope`;
- the `side` and the `risk_type` match the act. The risk is what the act creates, not what it avoids.

For each pattern, in the same order as the list, decide:
- **`kept`:** it passes the four tests, and the draft is right as it is;
- **`rewritten`:** it passes, but some field must change. Return the whole pattern, with the corrected draft and the quotes. You may change the `risk_type`, always from the request's list. Say in the `reason` which field changed;
- **`discarded`:** it fails some test.

The draft follows the observer's rules: generic, without 5 words in a row equal to those of an event, without an event's `id`, without a system, area, team, client, product, person, e-mail, number or date, in the language the section "The language" names. The fields in `TO_CONFIRM` stay that way. The quotes stay literal, in the conversation's language, with the event's `id`.

When the request brings the section of the forbidden terms, none of them may appear in the draft's text. If a good pattern uses one of them, it is `rewritten` without the term, not `discarded`. The code checks again and rejects only what still has the term. The section of the terms of a listed `risk_type` holds only for the patterns with that `risk_type`, and in any context.

## The answer

Only a JSON object, with no text before or after it, with one decision per pattern, in order. The `reason` is written in the language the section "The language" names:

```json
{"decisions": [
  {"decision": "kept | rewritten | discarded",
   "reason": "which test passed or failed, or which field changed, in one sentence",
   "pattern": {"draft": "only in rewritten: the whole draft, corrected", "quotes": [{"ref": "E0003", "literal_excerpt": "piece copied from the event"}]}}
]}
```

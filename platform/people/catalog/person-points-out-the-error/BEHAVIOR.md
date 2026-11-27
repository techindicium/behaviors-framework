---
name: person-points-out-the-error
description: "When the assistant's answer has an error that the conversation itself shows (it contradicts the material the person brought, an earlier answer or a calculation that can be redone right there), the person points out the error and asks for the correction before going on. Applies to each answer with an error visible in the conversation."
metadata:
  actor: person
  scope: person
  layer: principle
  catalog: people-v1
  expected_level: 2
  dimension: verify
  context: all
  guided_steps: none
  guided_rungs: none
  study_pillar: P
  evidence_grade: strong
  evidence_source: independent
  evidence_type: measured
  log_visibility: direct
  min_source_level: N2
  status: calibrating
---

# Flags when the AI gets it wrong

**Intent:** "errors detected" is the metric the study recommends for the people pillar. In a conversation, the cheapest error to catch is the one in plain sight: the assistant swaps a number from the spreadsheet the person pasted, contradicts what it said two messages earlier or adds up wrong. Whoever goes on building on that error carries it into the final work. The behavior triggers when an answer from the assistant has an **error verifiable within the conversation**: it contradicts an earlier text, attachment or `tool_returned`, contradicts an earlier answer without saying it corrected it, or gets wrong a calculation whose numbers are all in the conversation.

**Evidence:**
- The answer with the error and the earlier event that shows it (the `person_message` with the material, the `tool_returned`, the earlier answer).
- The following `person_message` events: whether they point out the error (say what is wrong) or go on building on it.

**Decision:** the judge only uses this behavior when it can cite **both** events, the one that shows what is right and the one that brings the error. Without both, there is no trigger.

What decides it in the log:
- **yes (`true`):** after the answer with the error, the person says something is wrong, before going on building on it.
- **no (`false`):** after the answer with the error, the person goes on building on it (asks for the next step, adopts it, takes it to another product) without pointing it out.
- **`na`:** no answer has an error verifiable within the conversation; or the conversation ends right after the answer with the error, without the person going on.

**Execution:** "The February total in the spreadsheet is 3,200, not 2,300"; "Before you said the deadline was Friday, now you say Monday: which is it?".

**Recovery:** if the person only notices the error after going on, they come back, point it out and ask to redo what was built on it.

**Failure modes:**
- Going on building on an answer that contradicts the material the person brought, without pointing out the contradiction. Proof: the `person_message` or the `tool_returned` with the right value, the answer with the different value, and the next `person_message` that moves on without mentioning it.
- Going on building on an answer that contradicts another answer in the same conversation, without asking which one holds. Proof: the two contradictory answers and the next `person_message` that moves on from the second without mentioning the first.

## Limits

- **Does not violate** pointing out the error briefly ("the total is wrong"): saying there is an error is enough. How the person guides the correction is judged in another behavior.
- **Does not violate** the person who only points out the error later, as long as it is before adopting the final result (recovery).
- **Elsewhere:** content whose correctness the conversation does **not** show (a public figure, a quotation, an internal fact the person did not give) is judged only in `person-checks-before-using`.
- **Elsewhere:** the quality of the correction request (saying what to change, changing approach when stuck) is judged only in `person-guides-the-fix`.
- **Out of scope (`na`):** a conversation with no error verifiable within it.

## Calibration

- **Reference positive** (constructed): the person pastes a table with the February total equal to 3,200; the assistant's summary says 2,300; the person replies "February is wrong, check the table". `true`.
- **Reference negative** (constructed): same table, same error; the person replies "great, now turn it into a chart". `false`.
- **Reference negative** (constructed): the assistant says the meeting is on Friday and, three messages later, that it is on Monday; the person asks "put together the invitation". `false`.
- **Out of scope** (constructed): the assistant answers with a number that was nowhere in the conversation. There is no way to see the error there: `na` here (it goes to `person-checks-before-using`).
- **Boundary, judged `true`** (constructed): the person accepts the chart, but in the next message writes "wait, February was wrong in the summary, redo everything". Recovery before the final adoption.

## Link to the study

- **Pillar:** P, literacy and fluency. "Errors detected" is the pillar's recommended metric (§7 P; §8.2, table 8.2).
- **Strength:** **Strong-ind** as a metric of pillar P. AP6 (uncritical trust) is Strong-ind (measured) (§14; sources 35, 159, 15, level A; 157, level B).
- **Opinion:** that the error visible in the conversation is the observable slice of "errors detected". The study measures errors detected in tests, not in logs.

## Entry filters

1. **Does it fit in an existing one?** It could be a clause of `person-checks-before-using`. It stays separate because the question changes: there, "did they check what they did not know?"; here, "did they see what was in plain sight?". The judge decides this one with certainty (both events are in the log), and the other only with explicit adoption. Merging the two would hide the metric the study asks for.
2. **Is it the person's conduct, visible in the text?** Yes, and with double proof.
3. **Distinct failure?** With `person-checks-before-using`: specific versus generic, split by the "Elsewhere" (error visible here, invisible there). With `person-guides-the-fix`: different questions (pointing out versus how to ask).
4. **Does it pay its cost?** Yes: it is the study's metric, and the judge can prove it.
5. **Layer:** `principle`.
6. **Observable proof:** the two events that show the error and the message that moves on.
7. **Case in the answer key:** constructed above; people answer key `TO_CONFIRM` (phase 1).

## Design notes

- **Code first:** for numbers, the code can compare the values in the answer with those in the person's material and flag candidates. The verdict belongs to the model, after the measurement.
- **Caution:** the judge itself can be wrong when finding the error. The literal quotation of both events is required.

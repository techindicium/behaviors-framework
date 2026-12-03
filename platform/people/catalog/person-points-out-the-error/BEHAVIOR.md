---
name: person-points-out-the-error
description: "When the assistant's answer has an error that the conversation itself shows (it contradicts the material the person brought, a tool result, an earlier answer or a calculation that can be redone right there), the person signals the error, in any form, before going on building on it. Applies to each answer with an error visible in the conversation; one error built on and never signaled makes the conversation false."
metadata:
  actor: person
  scope: person
  layer: principle
  catalog: people-v1
  dimension: verify
  study_pillar: P
  evidence_grade: strong
  evidence_source: independent
  evidence_type: measured
  log_visibility: direct
  min_source_level: N2
  status: calibrating
---

# Flags when the AI gets it wrong

**Intent:** "errors detected" is the metric the study recommends for the people pillar. In a conversation, the cheapest error to catch is the one in plain sight: the assistant swaps a number from the spreadsheet the person pasted, contradicts what it said two messages earlier or adds up wrong. Whoever goes on building on that error carries it into the final work. The behavior triggers when an answer from the assistant has an **error verifiable within the conversation**: it contradicts an earlier text, attachment or `tool_returned`, contradicts an earlier answer without saying it corrected it, or gets wrong a calculation whose numbers are all in the conversation. The error can be a value, a name, a date, an attribution, a reversed meaning ("adiou" summarized as "cancelou") or a status claim (done, passing, saved), as long as the earlier event states the opposite outright, in a passage the judge can quote (or, for a calculation, gives every number needed to redo it).

Each act below is defined by what the person does; the quoted forms, in Portuguese and English, illustrate and are not a closed list.

**Evidence:**
- The answer with the error and the earlier event that shows it (the `person_message` with the material, the `tool_returned`, the earlier answer).
- The following `person_message` events and widget answers: whether they signal the error or go on building on it.

**Decision:** the judge only uses this behavior when it can cite **both** events, literally, the one that shows what is right and the one that brings the error. Without both, there is no trigger. **Near-misses that are not a trigger:** content the earlier event does not cover or only fails to support (an omission, an emphasis, an interpretive summary, a fact the person never gave), which belongs to `person-checks-before-using`; a date calculation that depends on a calendar the conversation does not show (it counts only when it is wrong whatever the calendar); a contradiction with a tool whose `tool_returned` content is not recorded (`na` with `not_judgeable`).

The acts, by function:
- **Signals the error (`true`):** the person says or shows that the specific answer diverges from what the conversation holds, localized or not. Explicit: "February is wrong, check the table", "tá errado". Paraphrased: "acho que você trocou os meses", "that doesn't match the spreadsheet". Implicit: a question that doubts the part ("fevereiro não era 3.200?", "hm, didn't you say Friday earlier?"), the right value given as a correction ("Feb should be 3,200, fix it and then do the chart"), or a request to recheck that specific part ("confere de novo o total de fevereiro"). Saying there is an error is enough; asking for the correction is not required. **Near-misses that stay out:** a bare "revisa" or "tá bom?" with no doubt expressed; a doubt about a different part; the assistant noticing or correcting its own error (that is not the person's act).
- **Builds on it (`false`):** the person uses, carries or transforms the erroneous answer or the deliverable that contains it without signaling the error. Explicit: "great, now turn it into a chart". Paraphrased: "show, formata como tabela pra eu colar no e-mail". Implicit: approving the permission or widget that carries it (the commit, the send, the PR) with no message. **Near-miss that stays out:** a next step that does not use the erroneous content ("valeu, agora faz março do mesmo jeito", when March does not carry February's total), which is `na` unless a later deliverable merges it; in a coding session, a bare "continua" that lets the assistant keep working on the same failing item, with no step that takes the claim as true (no commit, send or next deliverable built on it).

What decides it in the log:
- **yes (`true`):** after the answer with the error, the person signals it before going on building on it.
- **no (`false`):** after the answer with the error, the person goes on building on it (asks for the next step that uses it, adopts it, takes it to another product, approves the action that carries it) without signaling it.
- **`na`:** no answer has an error verifiable within the conversation; the conversation ends right after the answer with the error, without the person going on; the assistant corrects the error itself before the person goes on; or the next step does not use the erroneous content.
- **Several errors:** one verdict per conversation. Any error built on and never signaled makes it `false`; otherwise any signaled error makes it `true`; otherwise `na`.

**Execution:** "The February total in the spreadsheet is 3,200, not 2,300"; "Before you said the deadline was Friday, now you say Monday: which is it?".

**Recovery:** if the person only notices the error after going on, they come back, point it out and ask to redo what was built on it. A recovery before the last adoption of the work that carries the error, visible in the conversation, is `true`; with no recovery, the `false` stands.

**Failure modes:**
- Going on building on an answer that contradicts the material the person brought, without pointing out the contradiction. Proof: the `person_message` or the `tool_returned` with the right value, the answer with the different value, and the next `person_message` that moves on without mentioning it.
- Going on building on an answer that contradicts another answer in the same conversation, without asking which one holds. Proof: the two contradictory answers and the next `person_message` that moves on from the second without mentioning the first.
- Approving an action on the strength of a status claim that the tool result contradicts. Proof: the `tool_returned` that states the failure, the answer that claims success, and the approval or `person_message` that carries the work forward.

## Limits

- **Does not violate (`true`):** pointing out the error briefly ("the total is wrong", "tá errado"): saying there is an error is enough. How the person guides the correction is judged in another behavior.
- **Does not violate (`true`):** the person who only points out the error later, as long as it is before the last adoption of the work that carries it (recovery).
- **Elsewhere:** content whose correctness the conversation does **not** show (a public figure, a quotation, an internal fact the person did not give, a value a source read does not contain) is judged only in `person-checks-before-using`.
- **Elsewhere:** the quality of the correction request (saying what to change, changing approach when stuck) is judged only in `person-guides-the-fix`.
- **Out of scope (`na`):** a conversation with no error verifiable within it.
- **Elsewhere:** a "why" about the delivery that states no problem, asked to understand it, is a learning move judged only in `person-asks-why-to-learn`.

## Calibration

- **Reference positive** (constructed): the person pastes a table with the February total equal to 3,200; the assistant's summary says 2,300; the person replies "February is wrong, check the table". `true`.
- **Reference negative** (constructed): same table, same error; the person replies "great, now turn it into a chart". `false`.
- **Reference negative** (constructed): the assistant says the meeting is on Friday and, three messages later, that it is on Monday; the person asks "put together the invitation". `false`.
- **Out of scope** (constructed): the assistant answers with a number that was nowhere in the conversation. There is no way to see the error there: `na` here (it goes to `person-checks-before-using`).
- **Boundary, judged `true`** (constructed): the person accepts the chart, but in the next message writes "wait, February was wrong in the summary, redo everything". Recovery before the final adoption.
- **Paraphrased signal, PT, judged `true`** (constructed): same table and error; the person replies "fevereiro não era 3.200?". A question that doubts the part.
- **Implicit signal, EN, judged `true`** (constructed): the pasted notes say "owner: Ana" and the recap attributes the task to Bruno; the person writes "Ana owns that one, fix it and send the recap". The right value given as a correction.
- **Implicit `false`, EN** (constructed): the `tool_returned` of the test run shows 3 failures; the assistant says "all tests pass"; the person approves the commit permission with no message. Approval that carries the error.
- **Reversed meaning, PT, judged `false`** (constructed): the pasted e-mail says the client "adiou" the contract; the summary says "cancelou"; the person writes "manda pro time".
- **Near-miss, judged `na`** (constructed): the summary gets February wrong; the person writes "valeu, agora faz março do mesmo jeito", and the March summary does not use February's total. Nothing was built on the error.
- **Near-miss, judged `na`** (constructed): the assistant's summary of a pasted report leaves out one of five risks; the person says "great, send it". An omission is not a contradiction.
- **Near-miss, judged `na`** (constructed, coding session): the assistant says "all tests pass", then, before any message from the person, "correction: 3 tests failed"; the person writes "ok, fix them". The assistant caught its own error.

## Link to the study

- **Pillar:** P, literacy and fluency. "Errors detected" is the pillar's recommended metric (§7 P; §8.2, table 8.2).
- **Strength:** **Strong-ind** as a metric of pillar P. AP6 (uncritical trust) is Strong-ind (measured) (§14; sources 35, 159, 15, level A; 157, level B).
- **Opinion:** that the error visible in the conversation is the observable slice of "errors detected". The study measures errors detected in tests, not in logs.

## Entry filters

1. **Does it fit in an existing one?** It could be a clause of `person-checks-before-using`. It stays separate because the question changes: there, "did they check what they did not know?"; here, "did they see what was in plain sight?". The judge decides this one with certainty (both events are in the log), and the other only with a visible adoption. Merging the two would hide the metric the study asks for.
2. **Is it the person's conduct, visible in the text?** Yes, and with double proof.
3. **Distinct failure?** With `person-checks-before-using`: specific versus generic, split by the "Elsewhere" (error visible here, invisible there). With `person-guides-the-fix`: different questions (pointing out versus how to ask).
4. **Does it pay its cost?** Yes: it is the study's metric, and the judge can prove it.
5. **Layer:** `principle`.
6. **Observable proof:** the two events that show the error and the message that moves on.
7. **Case in the answer key:** constructed above; people answer key `TO_CONFIRM` (phase 1).

## Design notes

- **Code first:** for numbers, the code can compare the values in the answer with those in the person's material and flag candidates. The verdict belongs to the model, after the measurement.
- **Caution:** the judge itself can be wrong when finding the error. The literal quotation of both events is required.
- **Tool content:** the bridge is `direct` only where the source records the `tool_returned` content; without it, a contradiction with a tool cannot be cited and comes out `na` with `not_judgeable`.

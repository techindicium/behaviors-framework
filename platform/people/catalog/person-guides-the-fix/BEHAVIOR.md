---
name: person-guides-the-fix
description: "When the assistant's delivery does not work, the person says what to change and why, instead of a generic redo; and when two attempts on the same point do not solve it, they change approach (give an example, split the problem, bring another source or do that part themselves) instead of repeating the request. Applies to each request for a correction or a new version."
metadata:
  actor: person
  scope: person
  layer: principle
  catalog: people-v1
  expected_level: 2
  dimension: describe
  context: all
  guided_steps: none
  guided_rungs: none
  study_pillar: P
  evidence_grade: opinion
  evidence_source: vendor
  evidence_type: vocabulary
  log_visibility: direct
  min_source_level: N2
  status: calibrating
---

# Says what to change when it's not right

**Intent:** the second attempt only comes out better if the assistant knows what was wrong. "Improve this" or "I didn't like it" generates another version blindly. And insisting on the same request when the assistant gets stuck is a sign of not having seen the frontier: the way out is to change the path. The behavior triggers on every `person_message` that asks for a correction or a new version of a delivery already made in the conversation.

The behavior has two sections:
- **feedback:** each correction request says what to change;
- **approach:** after two unsuccessful attempts on the same point, the third changes the path.

**Evidence:**
- The `person_message` events that ask for a correction, in order, and the answers between them.
- For the approach section: the point of each request (the same passage, the same problem) and whether the person brought something new (an example, a source, a split, another tool).

**Decision:**
- **Feedback:** the request says **what** to change (the passage, the aspect: tone, length, data, order) or **how** it should end up. A request that only expresses dissatisfaction does not say it.
- **Approach:** the third attempt on the same point brings something the first two did not have.

What decides it in the log:
- **yes (`true`):** the correction requests say what to change; and, when there were two unsuccessful attempts on the same point, the third changed the path.
- **no (`false`):** there is a correction request that only expresses dissatisfaction, followed by another delivery that the person rejects **now saying what was wrong**, when they already knew it at the first request (the criterion comes from them, and not from the assistant's new error); or there is a third attempt on the same point with the same request, with nothing new.
- The `false` of the feedback section does **not** depend on the assistant getting it wrong again: it depends on the person revealing, at the second rejection, a criterion they could have given at the first (critique C7). If the second rejection points to a new error by the assistant, it is `na`.
- **`na`:** there is no request for a correction or a new version in the conversation.
- **Boundary of the trigger:** a request to change, fix or redo something the assistant already produced in the conversation triggers the behavior, including a plan, a draft or a proposal, when it asks for a revised version. A request for a different deliverable built from it is new work (judged in `person-describes-the-request`), and asking for more options with no rejection is exploration: both `na` here.

**Execution:** "It's too formal; write it as if it were for a colleague"; "The second paragraph repeats the first, cut it". In the approach: "It's not working. Look at this example of how I want it" or "Let's do just the table first".

**Recovery:** after a generic "redo it" that did not work, the person says what was wrong.

**Failure modes:**
- (feedback) Asking for a new version with only generic dissatisfaction and, at the next rejection, stating the criterion they already had. Proof: the correction `person_message` without saying what to change (e.g.: "redo it", "improve it", "I didn't like it"), the new delivery, and the next `person_message` that rejects it citing a criterion that does not depend on the new delivery (tone, length, audience, format).
- (approach) Repeating for the third time the same request about the same point, with no example, source, split or other new path. Proof: three `person_message` events about the same point, the third with no new element compared to the first two, with unsuccessful answers between them.

## Limits

- **Does not violate** a generic "redo it" that led to an accepted delivery: with no visible cost.
- **Does not violate** asking for variations by taste ("give me three more options") when there is no rejection: it is exploration, not correction.
- **Does not violate** giving up on the point ("never mind, I'll do that part"): it is changing approach.
- **Elsewhere:** saying there is an error visible in the conversation is judged only in `person-points-out-the-error`; here what is judged is how they ask for the correction.
- **Elsewhere:** the first request for new work is judged only in `person-describes-the-request`.
- **Out of scope (`na`):** a conversation with no request for a correction or a new version.

## Calibration

- **Reference positive** (constructed, feedback): "It came out long and technical. Cut it to five lines and remove the acronyms." `true`.
- **Reference positive** (constructed, approach): two attempts at a collection e-mail come out aggressive; at the third the person pastes an old e-mail and says "in this tone". `true`.
- **Reference negative** (constructed, feedback): "I didn't like it, do another one." The new version comes out; the person replies "not this one either, it has to be short and for a customer". The criterion was already theirs: `false`.
- **Boundary, judged `na`** (constructed, feedback): "Redo it." The new version comes out with a swapped number; the person replies "now the total is wrong". The second problem is a new error by the assistant: `na` (the error pointed out counts in `person-points-out-the-error`).
- **Reference negative** (constructed, approach): "Make the formula that splits first and last name", three times, with the same words, between formulas that give an error. `false`.
- **Out of scope** (constructed): the person asks for a text and accepts the first version. `na`.
- **Boundary, judged `true`** (constructed): "Improve it" and the new version is accepted. Generic, but with no cost: it does not violate.
- **Boundary, judged `true`** (constructed): the assistant proposes a five-step migration plan; the person replies "swap steps 2 and 3, and step 5 needs a way back if it fails". A correction of a plan already proposed, saying what to change: `true`.
- **Boundary, judged `na`** (constructed): after the same plan, the person says "fine, now write the announcement for the team". A new deliverable, not a correction: `na` here (judged in `person-describes-the-request`).

## Link to the study

- **Pillar:** P, literacy and fluency. The "Description" and "Discernment" dimensions of the 4D (§4.3; source 127, level C) as vocabulary.
- **Strength:** **opinion** with vendor vocabulary for the feedback section. The approach section rests on the frontier (§12, "Task and frontier"; source 15, level A; **Strong, Solid**): outside it, insisting worsens accuracy. The bridge between "getting stuck twice" and "being outside the frontier" is **opinion**.
- **Deviation from the study:** the study does not talk about iteration with the assistant. The behavior enters because iteration is the part of the conversation that most reveals fluency, and because the failure has clear proof (rejection followed by rejection).

## Entry filters

1. **Does it fit in an existing one?** The approach section could be a clause of `person-checks-before-using` (a fact with no source), but there the act is the adoption, and here it is the repetition without progress, which also happens with no missing fact (format, formula). They stay together here because both sections judge the same message (the correction request).
2. **Is it the person's conduct, visible in the text?** Yes.
3. **Distinct failure?** With `person-points-out-the-error`: different questions (the act of pointing out versus the content of the request). With `person-describes-the-request`: different acts (new request versus correction request).
4. **Does it pay its cost?** Yes: it triggers in a good part of work conversations and explains the visible rework (rung 5 of the metrics ladder, the part the log reaches; §8.4).
5. **Layer:** `principle` in both sections.
6. **Observable proof:** the sequence request, delivery, rejection.
7. **Case in the answer key:** constructed above; people answer key `TO_CONFIRM` (phase 1).

## Design notes

- **Does not reward volume:** many corrections are neither good nor bad; what counts is how each one is made.
- **Code first:** the code finds the almost literal repetition of requests (approach section) with good precision. "Same point" with different words is left to the model.

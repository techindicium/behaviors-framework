---
name: person-guides-the-fix
description: "When the assistant's delivery does not work, the person says what to change and why, instead of a generic redo; and when two attempts on the same point do not solve it, they change approach (give an example, split the problem, bring another source or do that part themselves) instead of repeating the request. Applies to each request for a correction or a new version."
metadata:
  actor: person
  scope: person
  layer: principle
  catalog: people-v1
  dimension: describe
  study_pillar: P
  evidence_grade: opinion
  evidence_source: vendor
  evidence_type: vocabulary
  log_visibility: direct
  min_source_level: N2
  status: calibrating
---

# Says what to change when it's not right

**Intent:** the second attempt only comes out better if the assistant knows what was wrong. "Improve this" or "I didn't like it" generates another version blindly. And insisting on the same request when the assistant gets stuck is a sign of not having seen the frontier: the way out is to change the path. The behavior triggers on every `person_message` whose function is to get a corrected or new version of something the assistant produced in this conversation (a text, a plan, a formula, code): an explicit request ("redo it", "corrige isso"), a paraphrase ("can we make it less stiff?", "dá pra deixar mais curto?") or an implicit one, a statement of a problem with the delivery or its pasted error output, with no imperative, when the next expected step is a new version ("o total tá errado e ficou longo demais", "this is way too formal for a colleague", a bare `TypeError` pasted after the delivered code). Here and below, the examples in quotes illustrate; they are not a closed list, in Portuguese or in English.

The behavior has two sections:
- **feedback:** each correction request says what to change;
- **approach:** after two unsuccessful attempts on the same point, the third changes the path.

**Evidence:**
- The `person_message` events that ask for a correction, in order, and the answers between them.
- For the approach section: the point of each request (the same passage, the same problem) and whether the person brought something new (an example, a source, a split, another tool).

**Decision:**
- **Feedback:** the request says **what** to change or **how** it should end up: a named aspect with a direction ("mais curto", "mais formal", "more professional", "sem siglas", "swap steps 2 and 3"), a symptom ("dá erro na linha 3", "o total da coluna B", a pasted error), or an example of the result. A request that only expresses dissatisfaction is generic: "não ficou bom", "não é isso", "faz de novo", "melhora", "redo it", "make it better", "try again", and "não funcionou" / "doesn't work" with no symptom.
- **Approach:** the third attempt on the same point brings a new path. The same point is the same passage, aspect or symptom; a change of point starts a new count. The first request on the point counts as the first attempt, even when it was new work. An attempt is unsuccessful when the person rejects its answer or the answer shows the same symptom again; an answer that moves in the asked direction but not far enough is progress. A new path is an example, a source, a split, a different method or tool, a relaxed constraint, doing that part themselves, or new diagnostic information (a different error, a new symptom). Rewording, emphasis ("ainda", "de novo", "please") or re-pasting the same error is not a new path.

What decides it in the log:
- **yes (`true`):** a correction request says what to change; or, after two unsuccessful attempts on the same point, the third changed the path.
- **no (`false`):** (feedback) a generic correction request, the new delivery, and a rejection that **now says what was wrong** with a criterion that does not depend on the new delivery (tone, length, audience, format, scope): such a criterion is presumed known at the first request. "Actually" / "na verdade" alone neither confirms nor excludes it: judge by the content. Or (approach) a third attempt on the same point that asks for the same thing, in the same or different words, after answers that failed on the same symptom, with no new path ("arruma a fórmula" / "ainda dá erro, corrige" / "tenta de novo").
- The `false` of the feedback section does **not** depend on the assistant getting it wrong again: it depends on the person revealing, at the second rejection, a criterion they could have given at the first (critique C7).
- **`na`:** there is no request for a correction or a new version; a generic request is followed by an accepted delivery, or the conversation ends after it (no visible cost); the second rejection points to a new error by the assistant, or to something the new delivery introduced, or repeats a criterion the person had already stated earlier in the conversation (the assistant ignored it, C7).
- **Near-misses that stay out:** the person acts, never the assistant: the assistant's own self-correction, including after an error that shows in a tool result it ran, is not a request; only an error the person pastes or states counts. A retry after an interruption, a cut-off answer or a tool failure ("continua", "try again" after a timeout) and an operational command ("run the tests", "commit") reject no content and are not correction requests. A question about the delivery that states no problem ("why did you use VLOOKUP here?"), a request for more options with no rejection, a different deliverable built from the delivery, and a change to an artifact the person brought from outside the conversation are not correction requests (that last one can still be the first attempt of an approach count). A converging debugging loop, where each message brings a new error, is not a repeat.
- **Several occurrences:** each correction request is one occurrence. For the conversation, any `false` gives `false`, otherwise any `true` gives `true`, otherwise `na`.
- **Boundary of the trigger:** a request to change, fix or redo something the assistant already produced in the conversation triggers the behavior, including a plan, a draft, a proposal or its edit to a file the person brought. A different deliverable built from it is new work (judged in `person-describes-the-request`), and more options with no rejection is exploration: both `na` here.

**Execution:** "It's too formal; write it as if it were for a colleague"; "The second paragraph repeats the first, cut it". In the approach: "It's not working. Look at this example of how I want it" or "Let's do just the table first".

**Recovery:** after a generic "redo it" that did not work, the person says what was wrong. The generic request already paid its cost: the occurrence is `false` when that criterion was already theirs and not yet stated (failure mode 1), and `na` when it reacts to the new delivery or repeats what they had stated; the corrections after it are judged on their own and can be `true`.

**Failure modes:**
- (feedback) Asking for a new version with only generic dissatisfaction and, at the next rejection, stating the criterion they already had. Proof: the correction `person_message` without saying what to change (e.g.: "redo it", "improve it", "I didn't like it", "refaz"), the new delivery, and the next `person_message` that rejects it citing a criterion that does not depend on the new delivery (tone, length, audience, format, scope).
- (approach) Repeating for the third time the same request about the same point, in the same or other words, with no example, source, split or other new path. Proof: three `person_message` events about the same point, the third with no new element compared to the first two, with answers between them that failed on the same symptom.

## Limits

- **Does not violate** a generic "redo it" that led to an accepted delivery: with no visible cost, `na`.
- **Does not violate** asking for variations by taste ("give me three more options") when there is no rejection: it is exploration, not correction, `na`.
- **Does not violate** giving up on the point ("never mind, I'll do that part"): at the third attempt it is the new path (`true`); earlier, it ends the point with no correction to judge (`na`).
- **Elsewhere:** saying there is an error visible in the conversation is judged only in `person-points-out-the-error`; here the same message is judged only for how it asks for the correction (a named error says what to change).
- **Elsewhere:** the first request for new work, including a change to an artifact the person brings from outside the conversation, is judged only in `person-describes-the-request`; `na` here.
- **Out of scope (`na`):** a conversation with no request for a correction or a new version.
- **Does not violate** a refinement that converges ("mais curto" then "ainda tá longo" while each answer gets shorter): progress, not a repeat; each message names an aspect, `true`.
- **Elsewhere:** adopting a fact with no source that came up during the corrections is judged only in `person-checks-before-using`; here only how the correction is asked and the repetition without progress.
- **Elsewhere:** whether the person reacted to an intermediate result before the final delivery of multi-step work is judged only in `person-splits-and-tracks-delegated-work`; here only how that correction is phrased.

## Calibration

- **Reference positive** (constructed, feedback): "It came out long and technical. Cut it to five lines and remove the acronyms." `true`.
- **Reference positive** (constructed, approach): two attempts at a collection e-mail come out aggressive; at the third the person pastes an old e-mail and says "in this tone". `true`.
- **Reference negative** (constructed, feedback): "I didn't like it, do another one." The new version comes out; the person replies "not this one either, it has to be short and for a customer". The criterion was already theirs: `false`.
- **Boundary, judged `na`** (constructed, feedback): "Redo it." The new version comes out with a swapped number; the person replies "now the total is wrong". The second problem is a new error by the assistant: `na` (the error pointed out counts in `person-points-out-the-error`).
- **Reference negative** (constructed, approach): "Make the formula that splits first and last name", three times, with the same words, between formulas that give an error. `false`.
- **Out of scope** (constructed): the person asks for a text and accepts the first version. `na`.
- **Boundary, judged `na`** (constructed): "Improve it" and the new version is accepted. Generic, but with no cost: it does not violate, and it does not show the practice either.
- **Boundary, judged `true`** (constructed): the assistant proposes a five-step migration plan; the person replies "swap steps 2 and 3, and step 5 needs a way back if it fails". A correction of a plan already proposed, saying what to change: `true`.
- **Boundary, judged `na`** (constructed): after the same plan, the person says "fine, now write the announcement for the team". A new deliverable, not a correction: `na` here (judged in `person-describes-the-request`).
- **Implicit positive, Portuguese** (constructed): after a delivered summary, "o total tá errado e ficou longo demais". No imperative, two named problems: `true`.
- **Implicit positive, English** (constructed): after the assistant's function, the person pastes only `TypeError: cannot read property 'id' of undefined`. The symptom says what to change: `true`.
- **Paraphrased negative, Portuguese** (constructed, feedback): "Refaz." The new version comes out; the person replies "na verdade é pra um cliente, tira as gírias". The audience does not depend on the new delivery: `false`.
- **Implicit negative, Portuguese** (constructed, approach): "arruma a fórmula", then "ainda dá erro, corrige", then "tenta de novo", with the same `#VALUE!` after each answer. Same point, other words, no new path: `false`.
- **Near-miss, judged `true`** (constructed, converging debugging): three messages about the same script, each pasting a different error from the last answer. New diagnostic information each time: not a repeat, and each names a symptom.
- **Near-miss, judged `na`** (constructed): after a delivered spreadsheet formula, "why did you use VLOOKUP here?", and the person accepts the explanation. A question with no problem stated: not a correction request.

## Link to the study

- **Pillar:** P, literacy and fluency. The "Description" and "Discernment" dimensions of the 4D (§4.3; source 127, level C) as vocabulary.
- **Strength:** **opinion** with vendor vocabulary for the feedback section. The approach section rests on the frontier (§12, "Task and frontier"; source 15, level A; **Strong, Solid**): outside it, insisting worsens accuracy. The bridge between "getting stuck twice" and "being outside the frontier" is **opinion**.
- **Deviation from the study:** the study does not talk about iteration with the assistant. The behavior enters because iteration is the part of the conversation that most reveals fluency, and because the failure has clear proof (rejection followed by rejection).

## Entry filters

1. **Does it fit in an existing one?** The approach section could be a clause of `person-checks-before-using` (a fact with no source), but there the act is the adoption, and here it is the repetition without progress, which also happens with no missing fact (format, formula). They stay together here because both sections judge the same message (the correction request).
2. **Is it the person's conduct, visible in the text?** Yes.
3. **Distinct failure?** With `person-points-out-the-error`: different questions (the act of pointing out versus the content of the request). With `person-describes-the-request`: different acts (new request, including a change to an outside artifact, versus correction request on a delivery of this conversation).
4. **Does it pay its cost?** Yes: it triggers in a good part of work conversations and explains the visible rework (rung 5 of the metrics ladder, the part the log reaches; §8.4).
5. **Layer:** `principle` in both sections.
6. **Observable proof:** the sequence request, delivery, rejection.
7. **Case in the answer key:** constructed above; people answer key `TO_CONFIRM` (phase 1).

## Design notes

- **Does not reward volume:** many corrections are neither good nor bad; what counts is how each one is made.
- **Code first:** the code finds the almost literal repetition of requests (approach section) with good precision. "Same point" with different words is left to the model.

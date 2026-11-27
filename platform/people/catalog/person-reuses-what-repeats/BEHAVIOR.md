---
name: person-reuses-what-repeats
description: "When the person says a task repeats (every week, every month, again like last time), they use a template, a saved instruction or a skill they already have, or ask to save what worked for next time, instead of rewriting everything from scratch. Applies to each task declared as recurring."
metadata:
  actor: person
  scope: person
  layer: principle
  catalog: people-v1
  expected_level: 3
  dimension: delegate
  context: all
  guided_steps: "3,4,5,6"
  guided_rungs: "2,3"
  study_pillar: A
  evidence_grade: strong
  evidence_source: vendor
  evidence_type: prescription
  log_visibility: partial
  min_source_level: N2
  status: calibrating
---

# Reuses what already worked

**Intent:** rewriting the same request every week wastes time and gives results that vary. Saving what worked (a template, an instruction, a skill) is the step from the loose conversation to the use that accumulates, and it is the first rung of the BEP ladder after the conversation. The behavior triggers when the person **declares** that the task repeats ("I do this every month", "that report again", "like last time") or when the conversation shows that they are resuming a task they have done before (they mention the previous time).

**Evidence:**
- The `person_message` that declares the recurrence.
- The `skill` events called in the conversation; the mention of a template, a saved prompt or a project they already have; an attachment with the template.
- The request to save ("save this as a template", "turn this into a skill", "write down the step by step for me to use next month").

**Decision:** the reuse counts when the person uses something saved or asks to save what worked, in the conversation in which they declare the recurrence.

What decides it in the log:
- **yes (`true`):** after the declaration of recurrence, there is a `skill` event, the use of a saved template or instruction, or a request to save what worked.
- **no (`false`):** the person declares the recurrence, rewrites the request from scratch and ends without using anything saved or asking to save.
- **`na`:** there is no declaration of recurrence; or the recurring task did not work out in the conversation (there is nothing to save).
- **Boundary of the trigger:** the recurrence is declared when the person says the same task repeats ("every week", "again", "like last time") or resumes the same task by naming its previous run. Citing earlier work only as a model of style or format for a new, different deliverable ("in the format of the one we did before") is not a declaration of recurrence: `na`.

**Execution:** "Use the monthly report skill"; "Follow the same template as last month, which is in the attachment"; "This turned out well. How do I avoid having to explain everything again next month?".

**Recovery:** the person who rewrote from scratch asks, at the end, to save what worked.

**Failure modes:**
- Declaring that the task repeats, redoing it from scratch and ending without using anything saved or asking to save what worked. Proof: the `person_message` that declares the recurrence, no `skill` event or mention of a saved template or instruction, and the end of the subject with no request to save.

## Limits

- **Does not violate** the recurring task that truly changes each time (each case asks for another text), when the person says so.
- **Does not violate** asking to save and not managing to because of a limit of the tool: the request counts.
- **Does not violate** using a template saved outside the assistant (they say they have it and paste it).
- **Elsewhere:** testing the saved artifact is judged only in `person-tests-before-reuse`.
- **Out of scope (`na`):** a conversation with no task declared as recurring.

## Calibration

- **Reference positive** (constructed): "Every month I do this commission closing." At the end, the person asks "save this as a skill for me to call next month". `true`.
- **Reference positive** (constructed): "The weekly report again." A `skill` event for the weekly report right after. `true`.
- **Reference negative** (constructed): "As I do every week, I need the sales summary", followed by the whole request rewritten, the delivery accepted and "thanks, see you next week". `false`.
- **Out of scope** (constructed): the person asks for a welcome text for a new colleague, without saying it repeats. `na`.
- **Boundary, judged `na`** (constructed): the person declares the recurrence, but the delivery never comes out right and the conversation ends with no result. Nothing to save.
- **Boundary, judged `na`** (constructed): "Write the onboarding guide for the finance team, in the same format as the one we did for sales." A different deliverable that takes earlier work as a model; no task declared as repeating: `na`.
- **Boundary, judged `true`** (constructed): "Same as last month: the supplier payment summary. Here is the template I kept." The same task resumed by naming its previous run, and a saved template used: `true`.

## Link to the study

- **Pillar:** A, organizational learning; hub of reusable prompts and workflows (§7 A; §8.2; source 110, level C). Experimenting and learning with AI (§3.5; source 76, level B).
- **Strength:** **Strong-com; evidence Weak** (§7 A). The study treats reuse at the level of the organization (the hub), not of the person.
- **Opinion:** that personal reuse is the individual signal of pillar A, and that it marks the passage to level 3 (Masters) on the synthesis's work ladder (§3.3: "turns what repeats into a skill of your own"). The link with rung 2 of the BEP (D37) is also opinion.
- **Beware of vanity:** counting skills or templates created is vanity (§8.4; "GPTs created"; source 181, level D). The behavior does not count artifacts: it judges whether, facing a task declared recurring, the person reused.

## Entry filters

1. **Does it fit in an existing one?** From the conductor, `reaproveita-antes-de-criar` judges the agent that uses the company's pieces. Here it is the person who uses what is theirs. Different actors and acts.
2. **Is it the person's conduct, visible in the text?** Yes, with the declaration as the trigger. The log does not see the recurrence between conversations; that is why the trigger is the declaration.
3. **Distinct failure?** With `person-tests-before-reuse`: different questions.
4. **Does it pay its cost?** Yes: it is the bridge between use and the next rung, and the most direct signal for the BEP learning track.
5. **Layer:** `principle`.
6. **Observable proof:** the declaration, the absence of a `skill` event or a mention of a template, and the end of the subject.
7. **Case in the answer key:** constructed above; people answer key `TO_CONFIRM` (phase 1).

## Design notes

- **Code first:** the code finds the `skill` event and the recurrence words; the final verdict belongs to the model.
- **Link with the BEP (part A):** a `false` here is the best entry point to offer a BEP project (rung 2, the personal skill). The module offers nothing: it delivers the finding, and the BEP decides.

---
name: person-reuses-what-repeats
description: "When the person signals that a task repeats (every week, the monthly report, as usual, again like last time), they use a template, a saved instruction or a skill they already have, or ask to keep what worked for next time, instead of giving all the instructions again from scratch. Applies to each task signaled as recurring."
metadata:
  actor: person
  scope: person
  layer: principle
  catalog: people-v1
  dimension: delegate
  study_pillar: A
  evidence_grade: strong
  evidence_source: vendor
  evidence_type: prescription
  log_visibility: partial
  min_source_level: N2
  status: calibrating
---

# Reuses what already worked

**Intent:** rewriting the same request every week wastes time and gives results that vary. Saving what worked (a template, an instruction, a skill) is the step from the loose conversation to the use that accumulates. The behavior triggers when the person's text makes it plain that **this task repeats**, in any of these forms: a frequency or "as usual" expression ("I do this every month", "toda semana", "de novo", "o de sempre", "same drill"); the name of a periodic task ("o relatório semanal de vendas", "the monthly closing", "sprint retro"); a statement that it will come back ("vou precisar disso todo mês", "next time I'll need this again"); the same task resumed by naming its previous run ("like last time", "igual ao mês passado"); the same deliverable for a new period or new data ("faz o relatório de dezembro no mesmo formato do de novembro"); or the person invoking a skill whose name states a periodic task. **Near-misses that do not trigger:** a date or period alone ("os números desta semana", "this quarter's figures"); "again" or "same as before" pointing at something done earlier in this same conversation, such as a retry or the same change on another file ("roda os testes de novo", "try again", "faz igual no outro arquivo"); and earlier work cited only as a model for a different deliverable (Boundary below). The quoted forms here and below illustrate each act and are not a closed list: the judge looks for the function, in Portuguese or English.

**Evidence:**
- The `person_message` that signals the recurrence.
- The `skill` events the person invokes in the conversation; the mention of a template, a saved prompt or a project they already have; an attachment with the template or with the previous run's output.
- The request to keep something for next time, and the person's answer to an offer of the assistant to save.

**Decision:** the reuse counts when the person, anywhere in the conversation about that recurring task (before or after the signal), uses something prepared before or asks to keep what worked.

What decides it in the log:
- **yes (`true`):** the person uses something prepared before that they name or say they kept: invokes a skill by name or command, pastes or attaches a template, a saved prompt or instruction ("o prompt que eu uso", "my checklist"), or gives the previous run's output as the model; or asks, in any form, for something to reuse next time ("save this as a template", "transforma isso numa skill", "me dá um prompt pra eu colar da próxima vez", "can you write this up as a checklist I can reuse?", "how do I avoid explaining everything again next month?"); or accepts the assistant's offer to save ("quer que eu salve como template?" "sim").
- **no (`false`):** the person signals the recurrence, gives the task's instructions again themselves (at any length, in one message or several, or by answering the assistant's questions about what a template would hold), the task works out, and the conversation ends with nothing prepared used and no request to keep anything for next time. The implicit form: the instructions re-given across turns and a closing that confirms the cycle ("valeu, até semana que vem").
- **`na`:** there is no recurrence signal; the recurring task did not work out in the conversation (no delivery accepted; a delivery accepted after one or two adjustments counts as worked out); or a short request worked with no instructions given, which may rest on saved context the log does not show (project instructions, memory).
- **Boundary of the trigger:** citing earlier work only as a model of style or format for a new, **different** deliverable ("the finance onboarding guide in the format of the sales one") is not a recurrence signal: `na`. The same deliverable for a new period or new data is the same task repeating: the trigger applies, and giving the previous output as the model (pasted or attached) counts as reuse; only naming it without providing it decides nothing by itself.
- **Boundary, whose act:** only a skill the person invokes, or material the person brings or asks for, counts. A skill the assistant chose on its own is context. **Near-miss:** a long, structured request with no sign that it was kept is not reuse by its shape alone; "documenta o passo a passo" with no stated reuse purpose (for example, documentation for others) is not a request to keep.
- **Several recurring tasks:** each is one occurrence; they fold as the format says (any `false` makes the conversation `false`; otherwise any `true` makes it `true`; otherwise `na`).

**Execution:** "Use the monthly report skill"; "Segue o mesmo template do mês passado, que está no anexo"; "This turned out well. How do I avoid having to explain everything again next month?".

**Recovery:** the person who gave the instructions from scratch asks, at the end, to keep what worked. Verdict: `true`.

**Failure modes:**
- Signaling that the task repeats, giving its instructions again from scratch and ending without using anything prepared or asking to keep what worked. Proof: the `person_message` that signals the recurrence, the instructions given again by the person, no `skill` event they invoked and no mention of a saved template or instruction, and the end of the subject with no request to keep anything.

## Limits

- **Does not violate** the recurring task that truly changes each time (each case asks for another text), when the person says so: `na`.
- **Does not violate** asking to save and not managing to because of a limit of the tool: the request counts, `true`.
- **Does not violate** using a template saved outside the assistant (they say they have it and paste it): `true`.
- **Elsewhere:** testing the saved artifact is judged only in `person-tests-before-reuse`; here the request to keep counts `true` whether or not it was tested.
- **Out of scope (`na`):** a conversation with no task signaled as recurring.
- **Elsewhere:** the content of the re-given request (goal, audience, form, criterion) is judged only in `person-describes-the-request`; here only whether something was reused or kept.
- **Does not violate** a short recurring request that works with no instructions given (saved context may be outside the log): `na`.

## Calibration

- **Reference positive** (constructed): "Every month I do this commission closing." At the end, the person asks "save this as a skill for me to call next month". `true`.
- **Reference positive** (constructed): "The weekly report again." A `skill` event for the weekly report, invoked by the person, right after. `true`.
- **Reference negative** (constructed): "As I do every week, I need the sales summary", followed by the whole request rewritten, the delivery accepted and "thanks, see you next week". `false`.
- **Out of scope** (constructed): the person asks for a welcome text for a new colleague, without saying it repeats. `na`.
- **Boundary, judged `na`** (constructed): the person signals the recurrence, but the delivery never comes out right and the conversation ends with no result. Nothing to save.
- **Boundary, judged `na`** (constructed): "Write the onboarding guide for the finance team, in the same format as the one we did for sales." A different deliverable that takes earlier work as a model; no task signaled as repeating: `na`.
- **Boundary, judged `true`** (constructed): "Same as last month: the supplier payment summary. Here is the template I kept." The same task resumed by naming its previous run, and a saved template used: `true`.
- **Paraphrased positive, Portuguese** (constructed): "O relatório semanal de vendas, dados em anexo." The person gives the instructions, the delivery is accepted, and they close with "me dá um prompt pra eu colar da próxima vez". A periodic task name and a request to keep: `true`.
- **Implicit positive, English** (constructed): the person invokes `/weekly-summary` and pastes the data, with no frequency word. The skill's periodic name is the signal, and invoking it is the reuse: `true`.
- **Boundary, judged `true`** (constructed): "Faz o relatório de dezembro no mesmo formato do de novembro", with November's report attached. The same deliverable for a new period, with the previous output given as the model: `true`.
- **Implicit negative, Portuguese** (constructed): "Toda sexta faço isso: resume esses tickets por cliente, separa os urgentes, tom formal." The delivery is accepted and the person writes "valeu". Instructions given again, nothing kept and nothing reused: `false`.
- **Near-miss, judged `na`** (constructed): "Preciso dos números desta semana: total de vendas por região." A period alone, with no sign that the task repeats: `na`.

## Link to the study

- **Pillar:** A, organizational learning; hub of reusable prompts and workflows (§7 A; §8.2; source 110, level C). Experimenting and learning with AI (§3.5; source 76, level B).
- **Strength:** **Strong-com; evidence Weak** (§7 A). The study treats reuse at the level of the organization (the hub), not of the person.
- **Opinion:** that personal reuse is the individual signal of pillar A (§3.3: "turns what repeats into a skill of your own").
- **Beware of vanity:** counting skills or templates created is vanity (§8.4; "GPTs created"; source 181, level D). The behavior does not count artifacts: it judges whether, facing a task signaled as recurring, the person reused.

## Entry filters

1. **Does it fit in an existing one?** From the conductor, `reaproveita-antes-de-criar` judges the agent that uses the company's pieces. Here it is the person who uses what is theirs. Different actors and acts.
2. **Is it the person's conduct, visible in the text?** Yes, with the signal as the trigger. The log does not see the recurrence between conversations; that is why the trigger is what the person's text makes plain.
3. **Distinct failure?** With `person-tests-before-reuse`: different questions. With `person-describes-the-request`: different questions on the re-given request (its content versus whether it was reused).
4. **Does it pay its cost?** Yes: it is the bridge between loose use and the use that accumulates, and the most direct signal for a learning track.
5. **Layer:** `principle`.
6. **Observable proof:** the signal, the instructions given again, the absence of a `skill` event or a mention of a template, and the end of the subject.
7. **Case in the answer key:** constructed above; people answer key `TO_CONFIRM` (phase 1).

## Design notes

- **Code first:** the code finds the `skill` event (and who invoked it) and the recurrence words; the final verdict belongs to the model.
- **What the finding is for:** a `false` here is a good entry point to help the person save what works (a personal skill, a template). The module offers nothing: it delivers the finding, and whoever uses it decides.

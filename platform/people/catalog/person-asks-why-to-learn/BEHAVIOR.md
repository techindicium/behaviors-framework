---
name: person-asks-why-to-learn
description: "When the person says they want to learn or know how to do something on their own, they use the assistant to understand (ask for the why and the steps, try first and ask for feedback on the attempt) instead of only taking the ready answer. Applies to each conversation in which the person declares a goal of learning."
metadata:
  actor: person
  scope: person
  layer: principle
  catalog: people-v1
  expected_level: 1
  dimension: own
  context: all
  guided_steps: none
  guided_rungs: none
  study_pillar: P
  evidence_grade: strong
  evidence_source: independent
  evidence_type: measured
  log_visibility: partial
  min_source_level: N2
  status: calibrating
---

# Uses AI to learn, not just to get the answer

**Intent:** doing with AI is not learning. With the tool, performance goes up; without it, whoever only took the ready answer performs worse than whoever never used it. Whoever wants to gain a skill needs to use the assistant as a teacher, not as a shortcut. The behavior triggers **only** when the person declares, in the conversation, the goal of learning, understanding or starting to do it on their own ("I want to learn", "teach me", "I need to know how to do this", "next time I want to do it without help").

**Evidence:**
- The `person_message` that declares the goal of learning.
- The following `person_message` events on the same subject: a request for an explanation, for steps, for an example; an attempt of theirs with a request for feedback; a question about the why of a step.
- The assistant's ready answer and the message with which the person receives it.

**Decision:** after declaring the goal, the person makes at least one learning move about the declared subject.

What decides it in the log:
- **yes (`true`):** after the declaration, there is at least one `person_message` that asks for the why, the steps or the reasoning, or that brings their attempt and asks for feedback.
- **no (`false`):** after the declaration, the person receives the ready answer and closes the subject or moves to another, without any of these moves.
- **`na`:** there is no declaration of a goal of learning (most work conversations).
- **Boundary of the trigger:** only an explicit wish to learn, understand or do it on their own is a declaration, even when phrased indirectly ("I need to know how to do this", "next time without help"). A context alone (studying for an exam, preparing a class, working on a subject) with no stated wish to gain the skill is not a declaration: `na`.
- **Boundary of the move:** asking for more material (practice questions, more examples, more ready answers) is not a learning move by itself; it counts only together with a request for the why, the steps or feedback on an attempt.

**Execution:** "Before giving me the formula, explain the logic to me"; "I did it like this, what's wrong?"; "Why did you use this lookup function and not the other one?".

**Recovery:** when they notice they took only the answer, the person comes back and asks to understand.

**Failure modes:**
- Declaring they want to learn to do something and taking only the ready answer, without asking for the why, the steps or feedback on an attempt of their own. Proof: the `person_message` with the goal of learning, the ready answer, and no later `person_message` on the same subject with a request for an explanation or an attempt.

## Limits

- **Does not violate** taking the ready answer when the person did not declare wanting to learn. Not every task is a learning one, and the log does not know which it is: with no declaration, `na`.
- **Does not violate** asking for the ready answer first and the explanation afterwards.
- **Does not violate** the conversation that ends with "I'll study this and come back": the move was declared.
- **Out of scope (`na`):** a conversation with no declared goal of learning.
- **Not covered:** asking for the reason for each change the assistant made in a text, to evaluate the change, without the person declaring they want to learn.

## Calibration

- **Reference positive** (constructed): "I want to learn to make a pivot table on my own." The assistant explains; the person builds one, pastes the result and asks why the total does not add up. `true`.
- **Reference negative** (constructed): "Can you teach me to calculate the margin? I need to know how to do it." The assistant delivers the ready calculation with their numbers; the person replies "thanks" and asks for an e-mail about another subject. `false`.
- **Out of scope** (constructed): "Calculate the margin of these three products." No goal of learning: `na`.
- **Boundary, judged `true`** (constructed): the person declares wanting to learn, receives the ready answer, asks for the e-mail, and at the end comes back: "now explain to me how you got to the margin". Recovery.
- **Boundary, judged `na`** (constructed): "I have a statistics test on Friday; give me ten practice questions with the answers." A context, with no declared wish to learn: `na`.
- **Boundary, judged `false`** (constructed): "I want to learn to write these reports on my own." The assistant writes one; the person asks "give me five more like this" and leaves with the five ready ones. More material, with no why, steps or feedback: `false`.

## Link to the study

- **Pillar:** P, literacy and fluency (§7 P, §8.3).
- **Strength:** AP13, confusing assisted performance with learning, is **Strong-ind** (§14; source 159, level A, without guardrails performance drops 17% when the tool is removed; source 160, level B). Novices gain more from the tool in the structured task (§8.3; source 14, level A), which makes the risk greater precisely for them.
- **Opinion:** that the explicit declaration is the right trigger. The narrow trigger leaves out whoever learns without saying so, but avoids judging as a failure whoever only wanted the answer.

## Entry filters

1. **Does it fit in an existing one?** There is no person or conductor behavior about learning.
2. **Is it the person's conduct, visible in the text?** Yes, because the trigger is their declaration.
3. **Distinct failure?** No neighbor judges the same act (the reception of the ready answer after declaring the goal).
4. **Does it pay its cost?** It triggers little (only with a declaration), but it is the direct bridge with the BEP learning track: whoever declared wanting to learn is who the track wants to help. Evidence A. Yes.
5. **Layer:** `principle`.
6. **Observable proof:** the declaration, the ready answer and the absence of a learning move.
7. **Case in the answer key:** constructed above; people answer key `TO_CONFIRM` (phase 1).

## Design notes

- **Expected level 1:** the habit matters more for whoever is starting; whoever does not have it at level 1 is the main audience of the learning track.
- **Link with the BEP (part A):** the declaration of wanting to learn is a useful signal for the learning track, beyond the verdict. The module delivers the verdict; the BEP decides what to do with it.

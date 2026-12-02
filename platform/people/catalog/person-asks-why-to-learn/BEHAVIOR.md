---
name: person-asks-why-to-learn
description: "The person uses the assistant to understand, not only to get the answer: they ask the why or the how of a solution, a concept or a step, or bring an attempt and ask for feedback, with or without saying they want to learn; and when they do say they want to learn, they do not leave with only the ready answer. Applies to each conversation in which the person asks to understand or declares a goal of learning."
metadata:
  actor: person
  scope: person
  layer: principle
  catalog: people-v1
  dimension: own
  study_pillar: P
  evidence_grade: strong
  evidence_source: independent
  evidence_type: measured
  log_visibility: partial
  min_source_level: N2
  status: calibrating
---

# Uses AI to learn, not just to get the answer

**Intent:** doing with AI is not learning. With the tool, performance goes up; without it, whoever only took the ready answer performs worse than whoever never used it. Whoever wants to gain a skill needs to use the assistant as a teacher, not as a shortcut. The behavior triggers when the person makes a **learning move** (asks the why or the how of a solution, a concept or a step, or brings an attempt of theirs and asks for feedback), with or without saying they want to learn, and when the person **declares** the goal of learning, understanding or starting to do it on their own ("I want to learn", "teach me", "I need to know how to do this", "next time I want to do it without help").

**Evidence:**
- The `person_message` events with a learning move: a question about the why or the how of a solution, a concept or a step ("why did you use this function?", "how does this work?", "explain the logic to me"); an attempt of theirs with a request for feedback.
- The `person_message` that declares the goal of learning, when there is one.
- The assistant's ready answer and the message with which the person receives it.

**Decision:** the person made at least one learning move in the conversation, whether or not they declared the goal. Only the person who declared the goal can fail: by leaving with only the ready answer.

What decides it in the log:
- **yes (`true`):** there is at least one `person_message` that asks the why or the how of a solution, a concept or a step, or that brings their attempt and asks for feedback, with or without a declaration of wanting to learn.
- **no (`false`):** the person declared they want to learn, received the ready answer and closed the subject or moved to another, without any learning move.
- **`na`:** no declaration of a goal of learning and no learning move (most work conversations).
- **Boundary of the move:** the move asks how a given solution, concept or step works or why it is so. Asking how to do a task ("how do I export this?") is asking for the answer, not a move; asking what something is (a definition, a fact) is a content question. Asking for more material (practice questions, more examples, more ready answers) is not a move by itself.
- **Boundary, checking a change is not learning:** a question asked to evaluate a change the assistant made to the person's own text or work ("why did you swap this word?", "why did you remove this paragraph?") is checking the change, not a learning move: it does not count for `true`.
- **Boundary of the declaration:** only an explicit wish to learn, understand or do it on their own is a declaration, even when phrased indirectly ("I need to know how to do this", "next time without help"). A context alone (studying for an exam, preparing a class, working on a subject) with no stated wish to gain the skill is not a declaration, so it can never give `false`.

**Execution:** "Before giving me the formula, explain the logic to me"; "I did it like this, what's wrong?"; "Why did you use this lookup function and not the other one?".

**Recovery:** when they notice they took only the answer, the person comes back and asks to understand.

**Failure modes:**
- Declaring they want to learn to do something and taking only the ready answer, without asking for the why, the steps or feedback on an attempt of their own. Proof: the `person_message` with the goal of learning, the ready answer, and no later `person_message` on the same subject with a request for an explanation or an attempt.

## Limits

- **Does not violate** taking the ready answer when the person did not declare wanting to learn. Not every task is a learning one, and the log does not know which it is: with no declaration and no move, `na`.
- **Does not violate** asking for the ready answer first and the explanation afterwards.
- **Does not violate** the conversation that ends with "I'll study this and come back": the move was declared.
- **Out of scope (`na`):** a conversation with no declared goal of learning and no learning move.
- **Not covered:** asking for the reason for a change the assistant made in the person's text or work, to evaluate the change: that is checking, not learning.

## Calibration

- **Reference positive** (constructed): "I want to learn to make a pivot table on my own." The assistant explains; the person builds one, pastes the result and asks why the total does not add up. `true`.
- **Reference negative** (constructed): "Can you teach me to calculate the margin? I need to know how to do it." The assistant delivers the ready calculation with their numbers; the person replies "thanks" and asks for an e-mail about another subject. `false`.
- **Reference positive** (constructed, no declaration): the assistant builds a sum with a conditional function; the person asks "why did you use this function and not a plain sum?". A why of a solution, with no declared wish to learn: `true`.
- **Out of scope** (constructed): "Calculate the margin of these three products." No goal of learning and no move: `na`.
- **Boundary, judged `na`** (constructed): the assistant revises the person's e-mail; the person asks "why did you swap 'dear' for 'hello'?" to decide whether to keep the change. Checking a change in their own text, not learning: `na`.
- **Boundary, judged `true`** (constructed): the person declares wanting to learn, receives the ready answer, asks for the e-mail, and at the end comes back: "now explain to me how you got to the margin". Recovery.
- **Boundary, judged `na`** (constructed): "I have a statistics test on Friday; give me ten practice questions with the answers." A context, with no declared wish to learn: `na`.
- **Boundary, judged `false`** (constructed): "I want to learn to write these reports on my own." The assistant writes one; the person asks "give me five more like this" and leaves with the five ready ones. More material, with no why, steps or feedback: `false`.

## Link to the study

- **Pillar:** P, literacy and fluency (§7 P, §8.3).
- **Strength:** AP13, confusing assisted performance with learning, is **Strong-ind** (§14; source 159, level A, without guardrails performance drops 17% when the tool is removed; source 160, level B). Novices gain more from the tool in the structured task (§8.3; source 14, level A), which makes the risk greater precisely for them.
- **Opinion:** that the learning move counts with or without a declaration, and that only the declaration opens the `false`. Counting the move catches whoever learns without saying so; keeping the `false` to the declaration avoids judging as a failure whoever only wanted the answer.

## Entry filters

1. **Does it fit in an existing one?** There is no person or conductor behavior about learning.
2. **Is it the person's conduct, visible in the text?** Yes: the learning move and the declaration are their messages.
3. **Distinct failure?** No neighbor judges the same act (the question about the why or the how, and the reception of the ready answer after declaring the goal). The question that evaluates a change to the person's text belongs to checking, not here.
4. **Does it pay its cost?** It is the direct bridge with the learning track: whoever asks to understand, or declared wanting to learn, is who the track wants to help. Evidence A. Yes.
5. **Layer:** `principle`.
6. **Observable proof:** the learning move; for `false`, the declaration, the ready answer and the absence of a move.
7. **Case in the answer key:** constructed above; people answer key `TO_CONFIRM` (phase 1).

## Design notes

- **Link with the learning track:** the declaration of wanting to learn is a useful signal for the learning track, beyond the verdict. The module delivers the verdict; whoever uses it decides what to do with it.

---
name: person-asks-why-to-learn
description: "The person uses the assistant to understand, not only to get the answer: they seek the how or the why of a solution, a concept or a step from the conversation (asking it, saying what they did not understand, asking for a hint, restating it to check), or bring an attempt and ask for feedback, with or without saying they want to learn; and when they do say they want to learn, they do not leave with only the ready answer. Applies to each conversation in which the person seeks to understand or declares a goal of learning."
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

**Intent:** doing with AI is not learning. With the tool, performance goes up; without it, whoever only took the ready answer performs worse than whoever never used it. Whoever wants to gain a skill needs to use the assistant as a teacher, not as a shortcut. The behavior triggers when the person makes a **learning move** (seeks to understand how or why a solution, a concept or a step works, or brings an attempt of theirs and asks for feedback), with or without saying they want to learn, and when the person **declares** the goal of learning, understanding or doing it on their own. Both are defined below by what the person does, not by their wording: the examples in parentheses, in this whole file, illustrate and are not a closed list, and the conversation can be in Portuguese or in English.

**Evidence:**
- The `person_message` events with a learning move, in any of its forms (below).
- The `person_message` that declares the goal of learning, when there is one.
- The assistant's ready answer and the message with which the person receives it.

**Decision:** the person made at least one learning move in the conversation, whether or not they declared the goal. Only the person who declared the goal can fail: by leaving with only the ready answer, shown by a visible close. The verdict is one per conversation: one move anywhere in it (also after the ready answer) gives `true`; `false` needs a declaration and no move at all.

What decides it in the log:
- **yes (`true`):** there is at least one `person_message` with a learning move, with or without a declaration of wanting to learn.
- **no (`false`):** the person declared they want to learn, received the ready answer (the result, without the how or the why), and closed it with a visible act: thanks and leaves ("valeu", "ok, obrigado"), moves to another subject, or asks only for more ready material ("give me five more like this"); with no learning move anywhere in the conversation.
- **`na`:** no declaration of a goal of learning and no learning move (most work conversations).
- **The learning move, by function:** a message from the person that seeks to understand how or why something works, where that something is a solution, a concept or a step produced or explained in this conversation, or the person's own attempt. Forms: explicit, a why or how question ("why did you use this function and not a plain sum?", "por que você usou SOMASE?"); paraphrased, a request to explain, detail or walk through it ("explain the logic to me", "pode detalhar o passo 3?", "walk me through this formula"); implicit, a statement of not understanding a part ("não entendi essa parte", "I'm lost at step 3"), a question about what a term or element in the solution means ("o que é esse LEFT JOIN que você usou?"), a request for a hint or guiding questions instead of the answer ("não me dá a resposta, só uma dica", "ask me questions until I get there"), a restatement of how it works with a check ("então o PROCV procura na primeira coluna e devolve a N-ésima, certo?"), or their own attempt with a request to say where it fails or how it compares ("I did it like this, what's wrong?", "fiz assim, onde errei?", "here's my version, how does it compare to yours?").
- **Boundary of the move:** these stay out, because they ask for a result and not for understanding. A how-to whose steps are the deliverable ("how do I export this?", "me passa o passo a passo para configurar"): asking for the steps counts as a move only when the person asks for them instead of the finished result, to do it themselves ("explica os passos em vez de me dar pronto"). A standalone fact or definition not tied to the work at hand ("o que é LGPD?", "what's the capital of Peru?"). More material (practice questions, more examples, more ready answers). A request to fix or rewrite their attempt with no request for the reason ("corrige pra mim"). A restatement that only confirms an instruction ("so you'll send it at 5, right?"). A "what if" that asks for a new result ("e se eu tirar esse filtro?"), not how it works. In a coding session, asking to explain existing code or files to get oriented for a task ("what does this module do?", "walk me through the repo") is orientation, not a move; asking why the code the assistant just wrote works the way it does is a move. Debugging work under way is not a move either: an error or a failure reported so that it gets fixed ("não entendi por que deu erro", "why is this test failing?") asks for the fix, even with a "why"; it becomes a move when, beyond the fix, the person asks why it broke ("funcionou, mas por que quebrava?"). Only the person acts: the assistant explaining without being asked is not a move.
- **Boundary, checking a change is not learning:** a question asked to evaluate a change the assistant made to the person's own text or work ("why did you swap this word?", "por que você tirou esse parágrafo?") is checking the change, not a learning move: it does not count for `true`. It counts as a move only when it explicitly asks for the general rule or principle beyond this instance ("qual a regra?", "I always mix these up, what's the rule?").
- **Boundary of the declaration, by function:** the person states a wish about their own skill: to learn, understand, master or do it without help. Explicit ("I want to learn", "quero aprender", "teach me", "me ensina"); paraphrased ("I need to know how to do this", "preciso saber fazer sozinho", "quero ficar melhor em SQL", "I want to get the hang of it"); implicit ("next time I want to do it without help", "no mês que vem eu faço sozinho"). A context alone (studying for an exam, preparing a class, working on a subject), describing oneself as a beginner ("sou novo em Python") or naming a deadline, with no stated wish to gain the skill, is not a declaration, so it can never give `false`.

**Execution:** "Before giving me the formula, explain the logic to me"; "I did it like this, what's wrong?"; "Por que você usou essa função de busca e não a outra?"; "Não me dá pronto, me dá uma dica".

**Recovery:** when they notice they took only the answer, the person comes back and asks to understand. That later move gives `true`.

**Failure modes:**
- Declaring they want to learn to do something and taking only the ready answer, without asking for the why, the steps or feedback on an attempt of their own. Proof: the `person_message` with the goal of learning, the ready answer, the visible close (thanks and leaves, another subject, or more ready material), and no `person_message` with a learning move anywhere in the conversation.

## Limits

- **Does not violate** taking the ready answer when the person did not declare wanting to learn. Not every task is a learning one, and the log does not know which it is: with no declaration and no move, `na`.
- **Does not violate** asking for the ready answer first and the explanation afterwards: the later move gives `true`.
- **Does not violate** the conversation that ends with "I'll study this and come back" ("vou estudar isso e volto"): the learning was declared for elsewhere, so it is not `false`; with no move in the conversation, `na`.
- **Out of scope (`na`):** a conversation with no declared goal of learning and no learning move.
- **Does not violate** a declaration followed by an answer in which the assistant, unasked, already explained the how or the why: the person did not leave with only the ready answer; with no move of theirs, `na`.
- **Does not violate** a declaration and the ready answer with no later message from the person: there is no visible close, `na`.
- **Elsewhere:** asking for a calculation laid out, or for its source, to confirm a number before using it is judged only in `person-checks-before-using`; here only the request to understand how the method or the solution works.
- **Elsewhere:** a "why" that states or implies the delivery is wrong ("why did you delete that? it was right") is judged only in `person-points-out-the-error`, and a request to fix it only in `person-guides-the-fix`; here it is not a move (`na` unless another move exists).
- **Not covered:** asking for the reason for a change the assistant made in the person's text or work, to decide whether to keep it: that is checking, not learning.

## Calibration

- **Reference positive** (constructed): "I want to learn to make a pivot table on my own." The assistant explains; the person builds one, pastes the result and asks why the total does not add up. `true`.
- **Reference negative** (constructed): "Can you teach me to calculate the margin? I need to know how to do it." The assistant delivers the ready calculation with their numbers; the person replies "thanks" and asks for an e-mail about another subject. `false`.
- **Reference positive** (constructed, no declaration): the assistant builds a sum with a conditional function; the person asks "why did you use this function and not a plain sum?". A why of a solution, with no declared wish to learn: `true`.
- **Out of scope** (constructed): "Calculate the margin of these three products." No goal of learning and no move: `na`.
- **Boundary, judged `na`** (constructed): the assistant revises the person's e-mail; the person asks "why did you swap 'dear' for 'hello'?" to decide whether to keep the change. Checking a change in their own text, not learning: `na`.
- **Boundary, judged `true`** (constructed): the person declares wanting to learn, receives the ready answer, asks for the e-mail, and at the end comes back: "now explain to me how you got to the margin". Recovery.
- **Boundary, judged `na`** (constructed): "I have a statistics test on Friday; give me ten practice questions with the answers." A context, with no declared wish to learn: `na`.
- **Boundary, judged `false`** (constructed): "I want to learn to write these reports on my own." The assistant writes one; the person asks "give me five more like this" and leaves with the five ready ones. More material, with no why, steps or feedback: `false`.
- **Paraphrased positive, Portuguese** (constructed): the assistant writes a query with a LEFT JOIN; the person asks "não entendi essa parte do LEFT JOIN, o que ele faz aqui?". No why or how word, but it seeks to understand an element of the solution: `true`.
- **Implicit positive, English** (constructed): after the assistant explains the cache, the person writes "so basically the cache is thrown away whenever the key changes, is that right?". A restatement with a check: `true`.
- **Implicit `false`, Portuguese** (constructed): "Quero ficar melhor em SQL. Me ajuda com essa query de vendas por mês?" The assistant gives the ready query; the person answers "valeu" and asks for a slide title. A declaration in paraphrase, the ready answer and a change of subject: `false`.
- **Boundary, judged `true`** (constructed): the assistant fixes a sentence; the person asks "por que crase aqui? qual a regra? sempre confundo". The general rule, beyond this change: `true`.
- **Near-miss, judged `na`** (constructed, coding): "Explain what this module does", about an existing file of the repository, and then "now add the export option". Orientation for a task, with no declaration: `na`.
- **Near-miss, judged `na`** (constructed, coding): "why is this test failing?"; the assistant fixes it and the person moves on. Debugging to get the fix, not seeking how it works: `na`.

## Link to the study

- **Pillar:** P, literacy and fluency (§7 P, §8.3).
- **Strength:** AP13, confusing assisted performance with learning, is **Strong-ind** (§14; source 159, level A, without guardrails performance drops 17% when the tool is removed; source 160, level B). Novices gain more from the tool in the structured task (§8.3; source 14, level A), which makes the risk greater precisely for them.
- **Opinion:** that the learning move counts with or without a declaration, and that only the declaration opens the `false`. Counting the move catches whoever learns without saying so; keeping the `false` to the declaration avoids judging as a failure whoever only wanted the answer.

## Entry filters

1. **Does it fit in an existing one?** There is no person or conductor behavior about learning.
2. **Is it the person's conduct, visible in the text?** Yes: the learning move and the declaration are their messages.
3. **Distinct failure?** No neighbor judges the same act (the move that seeks to understand, and the reception of the ready answer after declaring the goal). The question that evaluates a change to the person's text belongs to checking, not here; the calculation laid out to confirm a number before using it belongs to `person-checks-before-using`.
4. **Does it pay its cost?** It is the direct bridge with the learning track: whoever asks to understand, or declared wanting to learn, is who the track wants to help. Evidence A. Yes.
5. **Layer:** `principle`.
6. **Observable proof:** the learning move; for `false`, the declaration, the ready answer, the visible close and the absence of a move.
7. **Case in the answer key:** constructed above; people answer key `TO_CONFIRM` (phase 1).

## Design notes

- **Link with the learning track:** the declaration of wanting to learn is a useful signal for the learning track, beyond the verdict. The module delivers the verdict; whoever uses it decides what to do with it.

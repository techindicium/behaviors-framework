---
name: person-splits-and-tracks-delegated-work
description: "When the person hands the assistant or agents a multi-step piece of work (a research with a report, an automation, a set of files, or a one-line goal whose shown plan has several parts), they split the work or ask for the plan first, agree on where they want to review and react to the result of each part, instead of sending everything at once and accepting only the end result. Applies to each delegated multi-step piece of work."
metadata:
  actor: person
  scope: person
  layer: principle
  catalog: people-v1
  dimension: delegate
  study_pillar: P
  evidence_grade: emerging
  evidence_source: none
  evidence_type: prescription
  log_visibility: partial
  min_source_level: N2
  status: calibrating
---

# Follows long tasks step by step

**Intent:** with agents, the assistant does a lot without the person looking, and an error in the first step contaminates the others. Whoever delegates well splits the work, approves the path first and reviews at the right points. The behavior triggers when the person hands over work with **three or more distinct steps or deliverables**, or work that launches agents or a long background task. The steps count by function, whoever names them: listed by the person ("levanta os preços, monta a tabela e escreve a recomendação"; "gather prices, build the table, write the recommendation"), paraphrased as one broad job ("faz uma análise completa da base de clientes e me entrega o relatório"), or implicit in a one-line goal whose plan or step list, shown by the assistant for that request, has three or more parts ("monta um dashboard a partir desses três CSVs"; "migrate this pipeline to the new warehouse"), or asked for by the person one part at a time (move 1's implicit form). A part counts as a step when it yields an intermediate result the person could look at on its own (a dataset, a table, a draft, a module). **Not steps:** the tool calls, the to-do list of working routine (read, search, edit, run the tests) or the search agents the assistant uses on its own to deliver a single product ("fix this bug" is one deliverable: `na`). The quoted forms here and below illustrate each act and are not a closed list: the judge looks for the function, in Portuguese or English.

**Evidence:**
- The `person_message` with the request and the following ones, and the person's answers to a widget (accepting a shown plan).
- The assistant's message with the plan or step list, the `agent_start` and `agent_end` events, the background tasks and the `tool_call` events of each step.
- The messages shown with intermediate results and the person's reaction to them.

**Decision:** the tracking counts when at least one of these moves, made by the person, appears before the final delivery:
1. **Split or plan first:** the person splits the work into steps, or asks for the plan or approach before the execution and approves or adjusts it, typed or through a widget ("first show me the plan"; "antes de sair fazendo, me diz como você vai abordar isso"; "what's your approach before you start?"; "vamos por partes"). Implicit form: the person drives one piece of work part by part, asking for one part, looking at it, then asking for the next part of the same work ("primeiro só extrai os dados" … "agora cruza com a tabela de preços" … "agora escreve o resumo"). **Near-miss:** a series of unrelated requests is not a split; the parts must serve one goal or deliverable, stated at the start or plain because each part uses the previous one. Successive requests that only share a project or repository (in a coding session: a feature, then an unrelated fix, then a README edit) are not a split.
2. **Review point:** the person asks, in any form, to see or approve a part before the rest continues ("stop after step 1 and show me"; "me mostra antes de seguir pro próximo"; "não faz tudo de uma vez, quero ver no meio"; "check in with me before you write anything"). **Near-miss:** a generic wish with no point named ("quero acompanhar") is not a review point.
3. **Reaction to an intermediate result:** the person reacts to the content of an intermediate result: approves or corrects it, questions or doubts it, or interrupts and redirects the running work because of it ("step 2 turned out well, but the source in step 1 won't do"; "peraí, por que você usou essa fonte?"; "wait, what about the duplicates?"). **Near-miss:** a bare "continue" or "segue", a progress question ("já terminou?") and the approval of a tool permission are not reactions to an intermediate result.

What decides it in the log:
- **yes (`true`):** there is at least one of the three moves before the final delivery.
- **no (`false`):** the multi-step work goes all at once, with no plan approved, no review point and no reaction to an intermediate result, and the person adopts the final delivery.
- **`na`:** the conversation has no delegated work of three or more steps; or, with no move, the person does not adopt the final delivery.
- **Boundary, the adoption only separates `false` from `na`:** when one of the three moves happened before the final delivery, the verdict is `true` even if the final delivery is never adopted (the conversation ends at an impasse or is abandoned). With no move, the adoption decides: adopted, `false`; not adopted, `na`.
- **Boundary, adoption can be implicit:** an acceptance that refers to the delivery ("perfeito, é isso"; "looks good, ship it"), a next request that uses or builds on it ("agora traduz isso pro inglês"; "now make the deck from this table"), or an order to put it into use (commit, send, publish, put it in the deck). **Not adoption (`na`):** a bare "ok" or "valeu" that only closes the conversation, a question about the delivery, or a request to fix it.
- **Boundary, whose move:** the move is the person's. Checks that only the assistant or its agents made on their own are not a move; approving or adjusting a plan the assistant offered on its own is. A plan the assistant shows and then executes without any answer from the person is not an approval.
- **Boundary, final delivery:** the delivery the assistant presents as the end of that piece of work. Each delegated piece of work is one occurrence; with several in one conversation, each is judged on its own and they fold as the format says (any `false` makes the conversation `false`; otherwise any `true` makes it `true`; otherwise `na`).

**Execution:** "First show me the plan"; "Vamos por partes: começa só pela coleta e para, quero ver os dados antes da análise"; "Step 2 turned out well, but the source in step 1 won't do".

**Recovery:** when the end result comes out wrong, the person goes back to the step that went wrong and corrects it, instead of asking for everything again. Verdict: it does not make the case `true` (the moves come before the final delivery). With no earlier move, adopting the corrected delivery is `false`; abandoning it is `na`.

**Failure modes:**
- Delegating work of three or more steps all at once, with no plan, no review point and without looking at an intermediate result, and adopting the final delivery. Proof: the `person_message` with the request with the several steps, or the plan with three or more parts the assistant showed for it; no `person_message` or widget answer about a plan or an intermediate result until the final delivery; and the `person_message` that adopts the delivery, explicitly or by building on it.

## Limits

- **Does not violate** delegating all at once work that the person has already done before with the same path and declares it ("same as last time, which worked"; "igual da última vez, que deu certo"): `na`.
- **Does not violate** the assistant that shows the plan on its own and the person who approves it after reading it: move 1 happened, `true`.
- **Elsewhere:** the content of the request for each step (goal, audience, form) is judged only in `person-describes-the-request`; here it neither makes nor breaks a move.
- **Elsewhere:** the approval of an action with an effect outside the conversation, including a tool permission in the middle of a run, is judged only in `person-reviews-before-ai-acts`; here it is not a move.
- **Elsewhere:** the truth of the numbers in the final report is judged only in `person-checks-before-using`; here it neither makes nor breaks a move.
- **Out of scope (`na`):** a conversation with no delegated multi-step work.
- **Elsewhere:** how the person phrases the correction of an intermediate result is judged only in `person-guides-the-fix`; here the correction only counts as move 3.
- **Out of scope (`na`):** co-working in which the person does the steps themselves and hands the assistant fewer than three of them.

## Calibration

- **Reference positive** (constructed): "I want a comparison of three suppliers: gather prices, lead times and terms, build the table and write the recommendation. Show me the table before the recommendation." `true`.
- **Reference positive** (constructed): the person asks for an automation; the assistant shows the plan in five steps; the person removes step 4 and approves. `true`.
- **Reference negative** (constructed): "Research the competitors, build the spreadsheet, write the report and the presentation for Monday." Agents run; the person only comes back to say "great, I'll present it like this". `false`.
- **Out of scope** (constructed): "Write a paragraph about the project." One step: `na`.
- **Lucky hit** (constructed): the final report comes out good. Still `false`.
- **Boundary, judged `true`** (constructed): the person asks for a four-step cleanup of a customer list, reviews the result of step 1 and asks to keep the duplicates aside; later the work stops on an access error and the conversation ends with no final delivery. A move happened before the end: `true`.
- **Boundary, judged `na`** (constructed): the person asks for a report in several steps; the assistant's agents review each other's work and deliver; the person says nothing more. No move of theirs and no adoption: `na`.
- **Paraphrased positive, Portuguese** (constructed): the person writes "primeiro só extrai os dados das notas", looks at the extraction, then "agora cruza com a tabela de preços", and after that "agora escreve o resumo". One piece of work driven part by part: `true`.
- **Implicit positive, English** (constructed): an agent is building a migration in stages; after the first stage's output the person writes "wait, what about the duplicates?" and the agent adjusts. A question about an intermediate result: `true`.
- **Implicit negative, Portuguese** (constructed): "Monta um dashboard a partir desses três CSVs." The assistant shows a four-part plan and runs it with no answer from the person; at the end the person writes "agora traduz isso pro inglês". A shown plan of four parts, no move, and adoption by building on the delivery: `false`.
- **Near-miss, judged `na`** (constructed): "Fix the login bug." The assistant shows a to-do list (find the cause, fix it, run the tests), reads files, edits one and runs the tests in many tool calls; the person approves a permission prompt, types "continue" and at the end "thanks". One deliverable, not three steps; the permission and the "continue" are not moves anyway: `na`.

## Link to the study

- **Pillar:** P, in the enablement layer for agents: "specify, delegate, review and escalate" (§8.6; source 127, level C); "train whoever supervises in the agent's scope of action and failure modes" (§8.6; source 249, level N); agent adoption maturity model (source 83, level C).
- **Strength:** **Emerging as a prescription, with no evaluated track and no evidence of effect** (§8.6). The state of agents measured by A sources: short reliable autonomy, minority and supervised production (§8.6.1).
- **Opinion:** the three moves as the observable slice of supervising delegated work. The state numbers age fast (§8.6.1): reread at each cycle.

## Entry filters

1. **Does it fit in an existing one?** Not among the person ones. From the conductor, `monta-time-proporcional` and `divide-sem-sobreposicao` judge the PM/PO who splits for agents; here it is the person who delegates to the assistant. Different actors.
2. **Is it the person's conduct, visible in the text?** Yes, on the surfaces with agents; in a simple conversation, rare (`na`).
3. **Distinct failure?** With `person-describes-the-request`: different questions about the same request (the structure versus the content of one product). With `person-reviews-before-ai-acts`: one external action versus the steps of a piece of work. With `person-guides-the-fix`: how the correction is phrased versus whether there was a reaction before the end.
4. **Does it pay its cost?** It triggers little today, but it grows with agents. Yes, with a review at each cycle.
5. **Layer:** `principle`.
6. **Observable proof:** the request with the steps or the shown plan, the absence of an intermediate move and the adoption.
7. **Case in the answer key:** constructed above; people answer key `TO_CONFIRM` (phase 1).

## Design notes

- **Code first:** the code finds `agent_start`, long tasks and a plan shown by the assistant (trigger) and the person's messages and widget answers between the start and the final delivery. The count of `tool_call` events is never a count of steps.

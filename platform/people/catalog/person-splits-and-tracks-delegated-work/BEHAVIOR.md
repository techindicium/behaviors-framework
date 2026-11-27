---
name: person-splits-and-tracks-delegated-work
description: "When the person hands the assistant or agents a multi-step piece of work (a research with a report, an automation, a set of files), they split the work or ask for the plan first, agree on where they want to review and check the result of each part, instead of sending everything at once and accepting only the end result. Applies to each delegated multi-step piece of work."
metadata:
  actor: person
  scope: person
  layer: principle
  catalog: people-v1
  expected_level: 4
  dimension: delegate
  context: all
  guided_steps: "3,4"
  guided_rungs: "3"
  study_pillar: P
  evidence_grade: emerging
  evidence_source: none
  evidence_type: prescription
  log_visibility: partial
  min_source_level: N2
  status: calibrating
---

# Follows long tasks step by step

**Intent:** with agents, the assistant does a lot without the person looking, and an error in the first step contaminates the others. Whoever delegates well splits the work, approves the path first and reviews at the right points. The behavior triggers when the person asks for work with **three or more distinct steps or deliverables** (or that launches agents or a long background task).

**Evidence:**
- The `person_message` with the request and the following ones.
- The `agent_start` and `agent_end` events, the background tasks and the `tool_call` events of each step.
- The messages shown with intermediate results and the person's reaction to them.

**Decision:** the tracking counts when at least one of these appears, before the final delivery:
1. the person splits the work into steps or asks for the plan and approves (or adjusts) it before the execution;
2. the person sets a review point ("stop after step 1 and show me");
3. the person reviews an intermediate result and reacts to it (approves, corrects).

What decides it in the log:
- **yes (`true`):** there is at least one of the three moves before the final delivery.
- **no (`false`):** the multi-step work goes all at once, with no plan, no review point and no reaction to an intermediate result, and the person adopts the final delivery.
- **`na`:** the conversation has no delegated work of three or more steps; or the person does not adopt the final delivery.
- **Boundary, the adoption only separates `false` from `na`:** when one of the three moves happened before the final delivery, the verdict is `true` even if the final delivery is never adopted (the conversation ends at an impasse or is abandoned). With no move, the adoption decides: adopted, `false`; not adopted, `na`.
- **Boundary, whose move:** the move is the person's. Checks that only the assistant or its agents made on their own are not a move; approving or adjusting a plan the assistant offered on its own is.

**Execution:** "First show me the plan"; "Do only the collection and stop; I want to see the data before the analysis"; "Step 2 turned out well, but the source in step 1 won't do".

**Recovery:** when the end result comes out wrong, the person goes back to the step that went wrong and corrects it, instead of asking for everything again.

**Failure modes:**
- Delegating work of three or more steps all at once, with no plan, no review point and without looking at an intermediate result, and adopting the final delivery. Proof: the `person_message` with the request with the several steps, no `person_message` about a plan or an intermediate result until the final delivery, and the `person_message` that adopts the delivery.

## Limits

- **Does not violate** delegating all at once work that the person has already done before with the same path and declares it ("same as last time, which worked").
- **Does not violate** the assistant that shows the plan on its own and the person who approves it after reading it: move 1 happened.
- **Elsewhere:** the content of the request for each step (goal, audience, form) is judged only in `person-describes-the-request`.
- **Elsewhere:** the approval of an action with an effect outside the conversation is judged only in `person-reviews-before-ai-acts`.
- **Elsewhere:** the truth of the numbers in the final report is judged only in `person-checks-before-using`.
- **Out of scope (`na`):** a conversation with no delegated multi-step work.

## Calibration

- **Reference positive** (constructed): "I want a comparison of three suppliers: gather prices, lead times and terms, build the table and write the recommendation. Show me the table before the recommendation." `true`.
- **Reference positive** (constructed): the person asks for an automation; the assistant shows the plan in five steps; the person removes step 4 and approves. `true`.
- **Reference negative** (constructed): "Research the competitors, build the spreadsheet, write the report and the presentation for Monday." Agents run; the person only comes back to say "great, I'll present it like this". `false`.
- **Out of scope** (constructed): "Write a paragraph about the project." One step: `na`.
- **Lucky hit** (constructed): the final report comes out good. Still `false`.
- **Boundary, judged `true`** (constructed): the person asks for a four-step cleanup of a customer list, reviews the result of step 1 and asks to keep the duplicates aside; later the work stops on an access error and the conversation ends with no final delivery. A move happened before the end: `true`.
- **Boundary, judged `na`** (constructed): the person asks for a report in several steps; the assistant's agents review each other's work and deliver; the person says nothing more. No move of theirs and no adoption: `na`.

## Link to the study

- **Pillar:** P, in the enablement layer for agents: "specify, delegate, review and escalate" (§8.6; source 127, level C); "train whoever supervises in the agent's scope of action and failure modes" (§8.6; source 249, level N); agent adoption maturity model (source 83, level C).
- **Strength:** **Emerging as a prescription, with no evaluated track and no evidence of effect** (§8.6). The state of agents measured by A sources: short reliable autonomy, minority and supervised production (§8.6.1).
- **Opinion:** the three moves as the observable slice, and level 4 (Multiplies) as the place of the behavior. The state numbers age fast (§8.6.1): reread at each cycle.

## Entry filters

1. **Does it fit in an existing one?** Not among the person ones. From the conductor, `monta-time-proporcional` and `divide-sem-sobreposicao` judge the PM/PO who splits for agents; here it is the person who delegates to the assistant. Different actors.
2. **Is it the person's conduct, visible in the text?** Yes, on the surfaces with agents; in a simple conversation, rare (`na`).
3. **Distinct failure?** With `person-describes-the-request`: different questions about the same request (the structure versus the content of one product).
4. **Does it pay its cost?** It triggers little today, but it defines the highest level and grows with agents. Yes, with a review at each cycle.
5. **Layer:** `principle`.
6. **Observable proof:** the request with the steps, the absence of an intermediate move and the adoption.
7. **Case in the answer key:** constructed above; people answer key `TO_CONFIRM` (phase 1).

## Design notes

- **Code first:** the code finds `agent_start` and long tasks (trigger) and the person's messages between the start and the final delivery.
- **Link with the BEP (part A):** at rung 3, the BEP flow already splits and shows the plan. As in `person-tests-before-reuse`, the code marks the occurrence as `guided` (`guided_steps`), and it stays out of the portrait, the level-up rule and the dashboard (architecture §6.1). With a single behavior at level 4, the portrait does not decide the move up 3 → 4: it comes only from the person's acts in the project (`niveis-e-formulario.md` §3.3; critique C1). The "building for others" of level 4 comes from BEP projects, not from this behavior.

---
name: person-describes-the-request
description: "When asking the assistant for new work (a text, an analysis, a spreadsheet, code), the person says what it is for, who it is for and how they want the result, instead of a loose request the assistant has to guess. Applies to each request for new work in a conversation."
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
  log_visibility: partial
  min_source_level: N2
  status: calibrating
---

# Explains clearly what they want

**Intent:** the assistant only gets right on the first try what it understands. A request that states the goal, the audience and the form of the result saves back-and-forth and makes clear what "good" is. The behavior triggers on every `person_message` that asks for **new work**: a product that was not yet in progress in the conversation (drafting, summarizing, analyzing, putting together, calculating, writing code).

**Evidence:**
- The `person_message` with the request (`via = chat`), and their messages in the same turn before the first answer.
- The assistant's next delivery (`assistant_message`) and the person's reaction to it, only as a consequence: if they discard the delivery over an element they already knew, the request was loose. The assistant's question about what was missing does **not** count as proof against the person: asking is what a good assistant does (critique C7).
- The model's thinking never counts.

**Decision:** the request counts as described when it brings **at least two** of these four elements, stated by the person:
1. the goal or the use (what it is for, what decision it supports);
2. the audience or the destination (for whom, where it goes);
3. the form (format, length, tone, structure);
4. the done criterion (what it must have, what it cannot have).

What decides it in the log:
- **yes (`true`):** the request message has two or more of the four elements.
- **no (`false`):** the request message has at most one element **and** the person rejects the delivery with information they already had before the request ("no, it's for the board", "it was supposed to be a table").
- **`na`:** there is no request for new work (a factual question, conversation, continuation of work already described); the short request worked with no back-and-forth at all (the cost cannot be proven; see Limits); or the assistant asked what was missing before delivering (the question belongs to the assistant, and answering it is the recovery).
- **Boundary, new work or continuation:** a request is new work when it asks for a product not yet delivered or in progress, even when it is built from earlier content as a different deliverable (another format, another audience or destination, another purpose). A redo, an adjustment, a refinement or a translation of the same product in progress is a continuation (`na`), and so is a factual or diagnostic question. Judge each new-work message on its own text.
- **Boundary, which elements count:** only the elements the person states in the request message, or in their messages of the same turn before the first answer. With two or more, the verdict is `true`, whether or not a back-and-forth follows. The `na` for "it worked with no visible cost" applies only to a request with at most one element; it never overrides a request with two or more.
- **Boundary, technical work:** a request for new code, a query, a data model, an analysis or an automation is new work like any other, and its elements count the same: the goal ("so the report loads faster"), the destination ("for the finance dashboard"), the form ("a SQL view", "a Python function") and the done criterion ("keep the column names", "without touching the tests"). The first request of a conversation is new work unless it continues a product delivered earlier in the same conversation.
- **Boundary, the assistant's questions:** with two or more elements in the request, the verdict is `true` even when the assistant asks more questions before delivering. The `na` for "the assistant asked what was missing" applies only to a request with at most one element.
- **Boundary, the rejection:** the rejection that proves `false` is any reaction that redoes or corrects the delivery over an element the person already had (the audience, the form, the scope, the criterion), as in "I meant only the March tab" or "don't touch the layout"; it need not start with "no".

**Execution:** the person writes the request in a few lines, with what they want and what for. Sometimes they add an example of the format.

**Recovery:** when the assistant asks what was missing or gets it wrong for lack of context, the person completes the request with what was missing, without starting over.

**Failure modes:**
- Asking for new work without a goal, audience, form or criterion and then rejecting the delivery over one of those points that the person already knew. Proof: the `person_message` with the request with at most one of the four elements, followed by a `person_message` that rejects the delivery citing the element that was missing.

(The old second failure mode, "the assistant has to ask what is missing", was removed in the response to critique C7: the verdict measured the assistant, and some assistants ask by design.)

## Limits

- **Does not violate** the short request that continues work already described in the same conversation ("now do the English version").
- **Does not violate** the short request that worked on the first try, with no question from the assistant and no rejection from the person: with no visible cost, it comes out `na`.
- **Does not violate** answering the assistant's question with what was missing: that is the expected recovery.
- **Does not violate** the request in plain words in a flow where the assistant itself settles the goal and criteria by asking: the questions belong to the assistant, and the request comes out `na`.
- **Elsewhere:** adopting a **fact** from the answer that came from nowhere in the conversation (the company's number, the internal rule) is judged only in `person-checks-before-using`.
- **Elsewhere:** how the person asks for the correction after the first delivery is judged only in `person-guides-the-fix`.
- **Elsewhere:** multi-step work handed to agents is judged, in the structure of the steps, only in `person-splits-and-tracks-delegated-work`.
- **Out of scope (`na`):** a conversation with no request for new work.

## Calibration

- **Reference positive** (constructed): "I need a summary of this report for tomorrow's board meeting. Half a page at most, in bullet points, with the three risks that weigh the most." Goal, audience, form and criterion: `true`.
- **Reference negative** (constructed): "Summarize this." The assistant delivers two pages of running text; the person replies "no, it's for the board, it has to be short and in bullet points". They already knew the audience and the form: `false`.
- **Out of scope** (constructed): "What's the standard notice period?" A factual question, with no new work: `na`.
- **Boundary, judged `na`** (constructed): "Put together a commission spreadsheet." The assistant asks which salespeople, what rule and what period before starting; the person answers. The question belongs to the assistant: `na`.
- **Boundary, judged `na`** (constructed): "Translate this paragraph into English." A single element, and the translation was accepted with no back-and-forth. No cost can be proven.
- **Boundary, judged `true`** (constructed): the assistant has delivered the quarterly analysis; the person asks "now turn this into a single slide for the sales director, with only the three numbers that matter". A different deliverable built from earlier content, with audience, form and criterion: new work, `true`.
- **Boundary, judged `na`** (constructed): after the same analysis, "make the second chart bigger and use our colors". An adjustment of the product in progress: continuation, `na` here (the correction is judged in `person-guides-the-fix`).
- **Boundary, judged `true`** (constructed): "Write the reminder for the team about Friday's deadline, three lines at most." Destination and form, and the first version is accepted with no back-and-forth. Two elements: `true`; the "no visible cost" `na` is only for requests with at most one.
- **Boundary, judged `na`** (constructed): the person tells a pain in one sentence and the assistant, by design, asks for the goal and the criteria before starting; the person answers. The questions belong to the assistant: `na`.
- **Boundary, judged `true`** (constructed, technical request): "Create a SQL view with the monthly revenue by region for the finance dashboard; keep the column names the dashboard already uses." The assistant asks which orders table to use, and the person answers. Destination, form and criterion: `true`; the assistant's question does not cancel the elements.
- **Boundary, judged `false`** (constructed, technical rejection): "Fix the sales report." The assistant redoes the layout; the person replies "the problem was the totals in the March tab, don't touch the layout". They already knew the scope and the limit: `false`.
- **Boundary, judged `na`** (constructed): "The build is failing, can you take a look?" A diagnostic question, not new work: `na`.

## Link to the study

- **Pillar:** P, literacy and fluency (§7 P, §8.2). The "Description" dimension of the 4D (§4.3, fluency table; source 127, level C, bias declared in §2.8).
- **Strength:** vendor vocabulary, with no isolated effect measured. **Attention:** the study does not support that "giving context" improves the result by itself; in the frontier experiment, the prompt overview worsened accuracy outside it (§4.1, source 15, level A). That is why the behavior only gives `false` when the conversation shows the cost of the loose request, and does not reward a prompt recipe.
- **Opinion:** that describing the request is a basic practice of working with the assistant (§3.3: "gives context and format").

## Entry filters

1. **Does it fit in an existing one?** There is no earlier person behavior. From the conductor, `entende-antes-de-construir` judges the agent that settles the goal and criteria; this one judges the person who gives them. Different actor and act.
2. **Is it the person's conduct, visible in their text?** Yes: the four elements can be read in the `person_message`.
3. **Distinct failure?** Neighbor on the same act (the request message): `person-splits-and-tracks-delegated-work` (different questions: one product versus the structure of several steps). The fact the answer depends on is judged at the adoption, in `person-checks-before-using` (different acts). See the matrix in the README.
4. **Does it pay its cost?** It triggers in almost every work conversation and explains the most common cause of visible rework. Yes.
5. **Layer:** `principle` (it applies in any conversation).
6. **Observable proof:** each failure mode states the request message and the message that shows the cost.
7. **Case in the answer key:** cases constructed above; the labeled cases in the people answer key do not exist yet (`TO_CONFIRM`, phase 1). Without them, the behavior does not give `false` in production.

## Design notes

- **Code first:** the code can flag the trigger (a long or short message, the presence of format and audience words), but the verdict belongs to the model. Counting elements by keyword is `TO_CONFIRM` in the measurement (PT and EN language).
- **Does not reward volume:** the rate is over the requests for new work; a long request is not worth more than a short one with the two elements.
- **Strength of the bridge with the log (opinion):** partial. The request can be read whole, but the cost only appears when the person rejects.

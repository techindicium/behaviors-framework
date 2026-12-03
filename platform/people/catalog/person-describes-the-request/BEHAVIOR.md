---
name: person-describes-the-request
description: "When asking the assistant for new work (a text, an analysis, a spreadsheet, code, a change to something they bring), the person says what it is for, who it is for, how they want the result or what it must respect, instead of a loose request the assistant has to guess. Applies to each request for new work in a conversation."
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

**Intent:** the assistant only gets right on the first try what it understands. A request that states the goal, the audience and the form of the result saves back-and-forth and makes clear what "good" is. The behavior triggers on every `person_message` whose function is to ask for **new work**: a product that was not yet in progress in the conversation (drafting, summarizing, analyzing, putting together, calculating, writing code, or changing an artifact the person brings from outside the conversation). The request can be explicit ("write the summary", "faz o relatório"), paraphrased ("I need a summary of...", "preciso de uma planilha que...") or implicit ("I have to send the board an update tomorrow, can you help?", "responde esse e-mail: [colado]"), in Portuguese or in English. Here and below, the examples in quotes illustrate; they are not a closed list.

**Evidence:**
- The `person_message` with the request (`via = chat`), and their messages in the same turn before the first answer.
- The assistant's next delivery (`assistant_message`) and the person's reaction to it, only as a consequence: if they discard the delivery over an element they already knew, the request was loose. The assistant's question about what was missing does **not** count as proof against the person: asking is what a good assistant does (critique C7).
- The model's thinking never counts.

**Decision:** the request counts as described when it brings **at least two** of these four elements, each recognized by its function, not its wording:
1. the goal or the use: what it is for, what decision or problem it serves ("for tomorrow's board meeting", "pra eu decidir se renovo", "so the report loads faster", "o token expira antes da sessão");
2. the audience or the destination: who reads it or where it goes ("for the board", "pro grupo do time", "it goes in a Slack message"); a pasted message to be answered counts as destination, one element;
3. the form: format, length, tone, structure ("half a page, in bullets", "uns 3 tópicos", "a SQL view"); a pasted example, template or model of the output counts as form; a deliverable type counts only when the verb and the material do not already imply it (a table, a slide, a SQL view; not "a summary" for "summarize");
4. the done criterion: what it must have or cannot have, including scope and input limits (which data, period, rows, columns, libraries, what not to touch: "só o terceiro trimestre", "no external libraries", "keep the column names"); pointing at the material to use ("this report") is not a limit.

What decides it in the log:
- **yes (`true`):** the request has two or more of the four elements, stated or provided (a pasted model, a pasted message) by the person in the request message or their messages of the same turn before the first answer.
- **no (`false`):** the request has at most one element **and** the person rejects the delivery over an element they already had. Forms: explicit ("no, it's for the board", "não era isso, é um aviso curto pro chat"); paraphrased ("hmm, it's for my manager, can you make it less technical", "esqueci de falar, é pro cliente"); implicit, an order that redoes the same product, discarding the delivery, and supplies the missing element with no "no" ("corta tudo e deixa só uma tabela com os três piores, é o que vou levar na sexta"). **Prior knowledge is presumed** for a goal, audience, destination, form or scope that the rejection states without pointing to something the delivery introduced; "I forgot to say" / "esqueci de falar" confirms it; "actually" / "na verdade" alone neither confirms nor excludes it: judge by the content.
- **`na`:** there is no request for new work; a request with at most one element is accepted, or followed only by additions or tunings that keep the delivery ("great, also add March", "a bit shorter"); the assistant asked what was missing before delivering; the rejection reacts to something the delivery introduced (a fact, an option, a wording the person had not seen: "now that I see it, drop the parking part"); the rejection is over an element the person had stated earlier in the conversation (the assistant ignored it, C7); or the conversation ends after the delivery.
- **Near-misses that stay out:** the person acts, never the assistant: an element the assistant proposes and the person only accepts does not count. A factual question, a diagnostic question that asks why or what without asking for a change ("the build is failing, can you take a look?", "por que essa query tá lenta?"), a redo or adjustment of the product in progress, a request for more options, and an operational command or approval in a working session ("run the tests", "commit", "pode seguir", "go ahead") are not new work. An element stated earlier in the conversation does not count toward `true` (each request is judged on its own text) and blocks a `false` over it.
- **Several occurrences:** each new-work request is one occurrence, judged on its own text. For the conversation, any `false` gives `false`, otherwise any `true` gives `true`, otherwise `na`.
- **Boundary, new work or continuation:** a request is new work when it asks for a product not yet delivered or in progress, even when it is built from earlier content as a different deliverable (another format, another audience or destination, another purpose). A request to produce a change (fix, optimize, refactor, migrate) to an artifact the person brings from outside the conversation is new work ("corrige o bug do login", "fix the failing test in billing"). A redo, an adjustment, a refinement or a translation of the same product in progress, or a change to something the assistant produced in this conversation, is a continuation (`na` here, judged in `person-guides-the-fix`). Once the assistant has changed an outside artifact in this conversation, a request about that change is a correction; a request about another part or another problem of the artifact is new work. A different deliverable keeps the delivery and builds on it; a message that discards the delivery and asks for the same product again is a redo, and can be the rejection of the first request.
- **Boundary, two or more elements:** the verdict is `true` even when the assistant asks more questions or a back-and-forth follows. The `na` routes "no visible cost" and "the assistant asked what was missing" apply only to a request with at most one element.
- **Boundary, technical work:** a request for new code, a query, a data model, an analysis or an automation is new work like any other, and its elements count the same ("so the report loads faster", "a SQL view", "without touching the tests"). The first request of a conversation is new work unless it continues a product delivered earlier in the same conversation.
- **Boundary, the rejection:** the rejection that proves `false` shows that the delivery missed what the person wanted before seeing it: it discards or redoes the delivery, says it missed ("I meant only the March tab", "não era isso", "the problem was the totals"), confirms the element was theirs ("esqueci de falar"), or gives a goal, audience, destination or scope of theirs as the reason ("é pro cliente"). It need not start with "no", nor be an order. A tuning that keeps the delivery with none of these signs ("a bit shorter", "põe em tópicos") is a correction judged in `person-guides-the-fix`: `na` here.

**Execution:** the person writes the request in a few lines, with what they want and what for. Sometimes they paste an example of the format or name what must not change.

**Recovery:** when the assistant asks what was missing, the person answers with it, without starting over: `na` (the question belongs to the assistant). Completing the request only after rejecting a delivery is the `false` act itself, not a recovery; the next new request is judged on its own.

**Failure modes:**
- Asking for new work without a goal, audience, form or criterion and then rejecting the delivery over one of those points that the person already knew. Proof: the `person_message` with the request with at most one of the four elements, followed by a `person_message` that rejects or redoes the delivery citing, or supplying, the element that was missing, without pointing to something the delivery introduced.

(The old second failure mode, "the assistant has to ask what is missing", was removed in the response to critique C7: the verdict measured the assistant, and some assistants ask by design.)

## Limits

- **Does not violate** the short request that continues work already described in the same conversation ("now do the English version"): `na`.
- **Does not violate** the short request that worked on the first try, with no question from the assistant and no rejection from the person: with no visible cost, it comes out `na`.
- **Does not violate** answering the assistant's question with what was missing: that is the expected recovery, `na`.
- **Does not violate** the request in plain words in a flow where the assistant itself settles the goal and criteria by asking: the questions belong to the assistant, and the request comes out `na`.
- **Elsewhere:** adopting a **fact** from the answer that came from nowhere in the conversation (the company's number, the internal rule) is judged only in `person-checks-before-using`; `na` here.
- **Elsewhere:** how the person asks for the correction of a delivery made in this conversation is judged only in `person-guides-the-fix`; `na` here. A change to an artifact the person brings from outside is new work, judged here.
- **Elsewhere:** multi-step work handed to agents is judged, in the structure of the steps, only in `person-splits-and-tracks-delegated-work`; here only the content of the request.
- **Out of scope (`na`):** a conversation with no request for new work.
- **Does not violate** a rejection over something the delivery introduced, or over an element stated earlier in the conversation: `na`.
- **Does not violate** a follow-up that keeps the delivery and adds to it or tunes it ("great, also add March", "a bit shorter"): it is not a rejection, `na`.
- **Elsewhere:** whether a recurring task's request was reused or kept is judged only in `person-reuses-what-repeats`; here only the content of the request, re-given or not.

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
- **Paraphrased positive, Portuguese** (constructed): "Monta o relatório de outubro igual a esse modelo [cola o de setembro], é pra diretoria." The pasted model is the form, the board is the audience: `true`.
- **Implicit positive, English** (constructed): "I have to walk my manager through last quarter's churn on Monday, and she only skims. Can you put something together from this export?" Goal and audience, with no imperative "write": `true`.
- **Scope as an element, Portuguese** (constructed): "Analisa só o terceiro trimestre, por região, para a reunião de vendas." Scope limit and goal: `true`.
- **Technical fix, Portuguese** (constructed): "Corrige o bug do login: o token expira antes da sessão; não mexe na assinatura da função." A change to the person's own code, with the problem to solve and a limit: new work, `true`.
- **Paraphrased negative, Portuguese** (constructed): "Resume isso." Two pages come out; the person replies "esqueci de falar, é pro cliente, tem que caber num e-mail curto". Audience and form were theirs: `false`.
- **Implicit negative, Portuguese** (constructed): "Analisa essa planilha." A long narrative analysis comes out; the person replies "corta tudo e deixa só os três produtos que menos vendem, numa tabela; é o que vou levar na reunião de sexta". A redo of the same analysis that discards the delivery and supplies form and goal, with no "no": `false`.
- **Near-miss, judged `na`** (constructed): "Draft the announcement about the office move." The draft includes a parking section the person had not thought of; they reply "drop the parking part, it's too much". The rejection reacts to what the delivery introduced: `na`.
- **Near-miss, judged `na`** (constructed): early on, the person says everything in the conversation is for a client; later, "write the summary" comes out full of internal jargon and they reply "it's for the client, as I said". The element was stated earlier: the assistant ignored it (C7), `na`.
- **Near-miss, judged `na`** (constructed): "Resume isso." The summary comes out; the person replies "deixa um pouco mais curto". A tuning that keeps the delivery, with no sign it missed what they wanted: `na` here (judged in `person-guides-the-fix`).

## Link to the study

- **Pillar:** P, literacy and fluency (§7 P, §8.2). The "Description" dimension of the 4D (§4.3, fluency table; source 127, level C, bias declared in §2.8).
- **Strength:** vendor vocabulary, with no isolated effect measured. **Attention:** the study does not support that "giving context" improves the result by itself; in the frontier experiment, the prompt overview worsened accuracy outside it (§4.1, source 15, level A). That is why the behavior only gives `false` when the conversation shows the cost of the loose request, and does not reward a prompt recipe.
- **Opinion:** that describing the request is a basic practice of working with the assistant (§3.3: "gives context and format").

## Entry filters

1. **Does it fit in an existing one?** There is no earlier person behavior. From the conductor, `entende-antes-de-construir` judges the agent that settles the goal and criteria; this one judges the person who gives them. Different actor and act.
2. **Is it the person's conduct, visible in their text?** Yes: the four elements can be read in the `person_message`.
3. **Distinct failure?** Neighbor on the same act (the request message): `person-splits-and-tracks-delegated-work` (different questions: one product versus the structure of several steps). The fact the answer depends on is judged at the adoption, in `person-checks-before-using` (different acts). The correction of a delivery made in the conversation is judged in `person-guides-the-fix` (different acts). See the matrix in the README.
4. **Does it pay its cost?** It triggers in almost every work conversation and explains the most common cause of visible rework. Yes.
5. **Layer:** `principle` (it applies in any conversation).
6. **Observable proof:** each failure mode states the request message and the message that shows the cost.
7. **Case in the answer key:** cases constructed above; the labeled cases in the people answer key do not exist yet (`TO_CONFIRM`, phase 1). Without them, the behavior does not give `false` in production.

## Design notes

- **Code first:** the code can flag the trigger (a long or short message, the presence of format and audience words), but the verdict belongs to the model. Counting elements by keyword is `TO_CONFIRM` in the measurement (PT and EN language).
- **Does not reward volume:** the rate is over the requests for new work; a long request is not worth more than a short one with the two elements.
- **Strength of the bridge with the log (opinion):** partial. The request can be read whole, but the cost only appears when the person rejects.

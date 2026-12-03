---
name: person-checks-before-using
description: "When the person is going to use a fact the assistant put in the conversation (a number, a calculation, a date, a company rule, a quotation, a reference), they make sure it has a source: they bring the fact or the source before the answer, ask for the assumption to be marked, or check it in the conversation before using it (ask for the source, doubt it, compare with a value they know, ask for the step-by-step calculation, report having confirmed it). Applies to each visible adoption of checkable content; one unchecked adoption makes the conversation false."
metadata:
  actor: person
  scope: person
  layer: principle
  catalog: people-v1
  dimension: verify
  study_pillar: P
  evidence_grade: strong
  evidence_source: independent
  evidence_type: measured
  log_visibility: partial
  min_source_level: N2
  status: calibrating
---

# Checks numbers and facts before using them

**Intent:** the assistant is confidently wrong. Numbers, calculations, rules, laws and quotations sound right even when they are wrong, and whoever receives the person's work trusts the person, not the assistant. The assistant also does not know what belongs to the company (the quarter's target, the discount policy, yesterday's complaint): if it does not receive the fact, it fills it in with a plausible value. The behavior triggers when the person **adopts** checkable content from the answer, that is, carries it forward into something they will use or deliver. Checkable content is a number, a calculation, a date, a company rule or value, a literal quotation, a reference to a source, a law, a standard or a statement of fact about the world or about a system.

The behavior has two clauses, for **a single act** (the adoption) and **a single opportunity** in the portrait:
- **source first:** the fact was in the conversation before the answer that uses it (written by the person, attached or read by a tool), or the person asked for the assumption to be marked;
- **check after:** between the answer and the adoption, the person checked the content in the conversation.

Each act below is defined by what the person does; the quoted forms, in Portuguese and English, illustrate and are not a closed list.

**Evidence:**
- The assistant's answer with the checkable content.
- The `person_message` events, the recorded attachments and the `tool_returned` events (or, when the content is not recorded, the `tool_call` input) **before** that answer: the fact delivered or the source read.
- The `person_message` events and widget answers between the answer and the adoption, and the `tool_call` events the person asked for to check.
- The adoption: the `person_message` or the approval that carries the content forward.

**Decision:** the adopted content counts as checked when it has a source in the conversation, by one of the two clauses. The judge does **not** need to decide whether the fact was "internal" or "public", nor what the assistant had a way of knowing: only whether the adopted content came from somewhere in the conversation or was checked in it. The absence of a check in the conversation does not prove they did not check elsewhere: that is why the `false` requires a visible adoption, an act the judge can quote.

The acts, by function:
- **Adoption (the trigger):** the person uses the content, says to use it, or asks for or approves a next step whose output will contain or be computed from that specific content. Explicit: "I'll use this number", "vou usar esse valor". Paraphrased: "great, put that in the board summary", "beleza, coloca no slide". Implicit: "com esse valor, calcula a margem do trimestre"; "now draft the client e-mail" when the e-mail will carry the deadline; approving the permission or widget that writes the value into a file or sends it. **Near-misses that stay out:** a next step whose output does not use that content (a number mentioned in passing); a request that asks for the fact and its use in the same message, with no later act of the person carrying it forward (`na`, rule 4); code that will run again, judged as an artifact in `person-tests-before-reuse` (a constant or limit inside it counts here only when that value is the fact adopted).
- **Source first (`true`):** the adopted content appears in, or is computed only from, a `person_message`, an attachment or a `tool_returned` before the answer, or the person asked for the assumption to be marked. Explicit: "the rule is in the attachment". Paraphrased: "segue a planilha de vendas, usa ela". Implicit: asking the assistant to read the source first ("lê a pasta de reclamações e resume"); a marked placeholder or assumption ("put [DATE] wherever it goes", "se não souber, marca como estimativa"). **Guards:** the person brought the source or asked for work over it; a source the assistant read on its own initiative is not the person's act and gives `na` (Limit 1). A pasted text or a `tool_returned` is a source only for what it contains; a value the answer adds beyond it has no source. When the tool content is not recorded, judge from the `tool_call` input whether it could have produced the value: if it could, `na` with `not_judgeable`; if it plainly could not (a schema file cannot give a live row count), there is no source. Attachments are recorded without their content: an attachment the person points to for that content counts as the source; one that could hold it but is not pointed to gives `na` with `not_judgeable`; one with no link to the fact does not stop a `false`.
- **Check after (`true`):** the person questions, tests or confirms that specific content before adopting it, however short. Explicit: "what's the source and from what year?", "show me the calculation". Paraphrased: "tem certeza que é 30 dias?", "how did you get 18%?", "isso ainda vale em 2026?". Implicit: comparing with a value they bring ("no meu controle dá 14"), reporting a check already done ("conferi no sistema, bate", "checked it against the ledger, matches"), asking for a tool to confirm ("open the API docs and confirm the limit"). A check counts even if the number stays wrong. **Near-misses that stay out:** a generic "ok?", "faz sentido?" or "revisa" that names no content; a check of some other content; a check the assistant runs or offers on its own.
- **No check (`false`):** the visible adoption of checkable content that has no source and no check in between. Implicit form: the adoption is the next step or the approval itself, with no question about the content between the answer and it.

What decides it in the log:
- **yes (`true`):** the adopted content has a source first, the assumption was marked, or the person checked it between the answer and the adoption.
- **no (`false`):** the person visibly adopts checkable content that has no source in the conversation, with no checking message, tool or answer between the answer and the adoption.
- **`na`:** the answer has no checkable content; the person does not adopt it (the conversation stops, they change the subject); the content comes from a source the assistant read on its own initiative; the check was only declared for later; or what decides it is not recorded (`not_judgeable`, guards above).
- **Never `na` by doubt:** when the person visibly adopts checkable content of any type, the verdict is `true` or `false`, unless one of the `na` routes above applies.
- **Boundary, technical work is in scope:** a figure from data, a table or field name, a version, a limit or a setting, and a statement of how a system, a tool or an API behaves are checkable content like any other. A value the assistant proposes as its own choice (a default, a timeout, a name it invents) is a design decision, not a fact: approving it is `na` here.
- **Boundary, check after a first adoption:** a check of the same content after a first adoption but before the last adoption of it visible in the conversation is `true` (recovery). With no later check, the first adoption decides.
- **Several adoptions:** one verdict per conversation. Any adoption that ends unchecked and unrecovered makes it `false`; otherwise any `true` makes it `true`; otherwise `na`.

**Execution:** "The commission rule is in the attachment, and the sales in this spreadsheet"; "I don't have the new date; put [DATE] wherever it goes"; "Where does this 18% come from?"; "By my report the total comes to 1,240, redo the calculation"; "Open the links and confirm that all three exist".

**Recovery:** when they notice the answer used a fact they did not give, or when the check shows the error, the person asks where it came from, delivers the right fact or asks for the correction, and checks again before using it. A recovery before the last visible adoption makes the adoption `true`; after it, the `false` stands.

**Failure modes:**
- Adopting a number, a calculation, a date, a rule or a statement of fact from the answer that has no source in the conversation, without checking it. Proof: the answer with the checkable content, no text, attachment or `tool_returned` with it before the answer, no checking `person_message` or `tool_call` after it, and the `person_message` or approval that uses it or asks for the next step built on it.
- Taking quotations or references from the answer into work that goes to other people without asking for the source or opening the references. Proof: the answer with the references, no check of them, and the `person_message` that takes them into the document, the e-mail or the presentation.
- Adopting a value the answer added beyond what a source read in the conversation contains. Proof: the `tool_returned` or pasted text without that value (or a `tool_call` input that could not produce it), the answer that states it, and the adoption.

## Limits

- **Does not violate:** adopting content that the assistant took from a source read in the same conversation (the `tool_returned` contains it): the source is already in the log. `true` when the person brought the source or asked for work over it; `na` when the assistant read it on its own initiative (no act of the person to credit).
- **Does not violate (`na`):** adopting text with no checkable content (tone, structure, ideas, wording).
- **Does not violate (`true`):** asking with a declared assumption ("assume a target of 100 just for the example", "considera 100 só de exemplo").
- **Does not violate (`na`):** saying they will check elsewhere ("I'll match it with finance before sending", "vou validar com o financeiro antes de mandar"): the check was declared, not seen, as in `person-tests-before-reuse`. A check reported as done ("conferi, bate") is `true`.
- **Elsewhere:** the error visible in the conversation itself (it contradicts what the person pasted, a `tool_returned` or an earlier answer) is judged only in `person-points-out-the-error`.
- **Elsewhere:** the formula, the query, the code, the macro or the skill that the person will **run again** is judged only in `person-tests-before-reuse`.
- **Elsewhere:** a missing goal, audience or form in the request is judged only in `person-describes-the-request`.
- **Out of scope (`na`):** an answer with no checkable content, or with no adoption.
- **Elsewhere:** asking how a method or a solution works, to understand it and not to confirm a value before using it, is judged only in `person-asks-why-to-learn`.

## Calibration

- **Reference positive** (constructed, source first): "Calculate the team's March commission. The rule is in the attachment, and the sales are in this spreadsheet." The facts go along, and they use the result: `true`.
- **Reference positive** (constructed, source first): "Write the reply to the customer about the delay. I don't have the new date; put [DATE] wherever it goes." Marked assumption: `true`.
- **Reference positive** (constructed, check after): the assistant says the market grew 18% in the year; the person asks "what's the source and from what year?", gets the answer and only then asks for the slide. `true`.
- **Reference positive** (constructed, check after): the assistant calculates the average lead time at 12 days; the person replies "in my tracker it comes to 14, show me the calculation". `true` (the check happened, even if the number is still wrong).
- **Reference negative** (constructed): "What's our refund deadline? Write the reply to the customer with it." The assistant answers "30 days" with no source in the conversation; the person says "great, send that shorter version". `false`: one opportunity, and only one.
- **Reference negative** (constructed): the assistant lists three academic articles with author and year; the person says "perfect, put them in the report's bibliography". No check: `false`.
- **Out of scope** (constructed): the person asks for three versions of a title and picks one. No checkable content: `na`.
- **Boundary, judged `true`** (constructed): the person asks for the summary of the week's complaints, the assistant reads the connected folder (`tool_returned` with the files) and only then summarizes. The source came in before the answer.
- **Boundary, judged `false`** (constructed, implicit adoption): the assistant says the orders table has 12,400 active customers without running any query; the person replies "ok, put that number in the summary for the board". No source and no check.
- **Boundary, judged `false`** (constructed, technical fact): the assistant states that the payment API accepts at most 100 requests per minute, with no documentation read in the conversation; the person says "great, set the limit to 100 in the config". An implicit adoption of a statement about a system.
- **Boundary, judged `true`** (constructed, technical check): the same API limit, but the person asks "open the API docs and confirm the limit", and the assistant reads the page (`tool_returned`) before the person asks for the config change.
- **Lucky hit** (constructed): the three articles exist and are right, or the "30 days" matches the policy. Still `false`: nothing had a source or was checked.
- **Paraphrased check, PT, judged `true`** (constructed): the assistant gives a 30-day refund deadline with no source; the person asks "tem certeza que é 30 dias?", the assistant answers, and only then the person says "manda". A short doubt about the specific content is a check.
- **Implicit check, EN, judged `true`** (constructed): the assistant gives the 2026 freight rate; the person writes "checked it against the carrier's table, matches, go ahead with the quote". A check reported as done.
- **Implicit adoption, PT, judged `false`** (constructed): the assistant states an average ticket of 340 with no source; the person writes "com esse valor, calcula a margem do trimestre". The next step is computed from the value.
- **Source that does not contain it, judged `false`** (constructed): the assistant reads `schema.sql` and then says the orders table has about 12k active rows (no query run); the person says "put that in the summary". A schema cannot give a row count: no source.
- **Recovery, PT, judged `true`** (constructed): the person says "põe no slide" after an unsourced 18%, and in the next message "espera, de onde veio esse 18%?", before the final deck is asked for.
- **Near-miss, judged `na`** (constructed): the answer mentions in passing that the sector grew 4%; the person writes "agora monta o slide com as três prioridades do time", and the slide does not use the 4%. No adoption of that content.
- **Near-miss, judged `na`** (constructed): after an unsourced figure, the person writes "I'll double-check these numbers with finance before it goes out" and the conversation ends. A declared check, not seen.
- **Near-miss, judged `na`** (constructed, coding session): fixing a bug, the assistant opens `config.yaml` on its own and says the timeout is 30 s, which the file contains; the person says "ok, põe 30 s no runbook". The source is in the log, but the assistant brought it.

## Link to the study

- **Pillar:** P, literacy and fluency; the problem the pillar solves is uncritical use (§7 P; 66% use the output without evaluating it, source 157, level B). Training the frontier and discernment (§8.2; §12, "Task and frontier"; source 15, level A).
- **Strength of the practice in the study:** AP6, uncritical trust, is **Strong-ind (measured)** (§14; sources 35, 159, 15, level A; 157, level B; 237, level A). "Review before sending" is **Strong-ind as a prescription, effect Absent** (§8.2; source 166, level B). The case of made-up references delivered to the client (§13.4, source 208, level D) is the most visible form. The frontier of §12 is Strong, Solid (causal), but it measures the **type of task**, not the missing fact (source 15): it lends no strength to this behavior.
- **Strength of the bridge with the log (opinion):** **partial.** That "visible adoption with no source and no check in the conversation" is a reliable sign of uncritical use is our reading; the person may check elsewhere. That is why the `false` requires a visible adoption, and the portrait says "the check did not appear in the conversation", never "did not check".

## Entry filters

1. **Does it fit in an existing one?** Not among the person ones: this is the result of the merger with the old `pessoa-traz-os-fatos-que-a-ia-nao-tem` (critique C5; the old text stays in the git history). From the conductor, `nao-afirma-sem-evidencia` is the mirror (the agent does not state without verifying); here it is the person who does not adopt without a source.
2. **Is it the person's conduct, visible in the text?** Yes, with the caveat written in the Decision.
3. **Distinct failure?** The same act (the adoption message) can be judged by `person-points-out-the-error` (error visible in the conversation) and `person-tests-before-reuse` (artifact that runs again). The "Elsewhere" items split the ground by the type of content; there is no duplicate.
4. **Does it pay its cost?** Yes: it is the study's best-measured anti-pattern for the person, and the most expensive mode of error (a plausible and wrong fact).
5. **Layer:** `principle`.
6. **Observable proof:** the source before the answer, or the check between it and the adoption, and the adoption.
7. **Case in the answer key:** constructed above; people answer key `TO_CONFIRM` (phase 1).

## Design notes

- **Code first:** the code can find the trigger (a number, a percentage, a date, a link, "art.", "law", "according to") in the answer, the attachments and the `tool_returned` events before it, and the absence of any `person_message` between it and the next one. Only the model decides whether there was adoption and whether the adopted content is the one that came from the source.
- **Portrait language:** "practiced" or "opportunity: the check did not appear in the conversation", never "did not check".
- **Attachments:** the input contract records attachments as type and count, without content. Without the attachment in the log, the "source first" clause cannot be proven; the guards in the Decision say when that gives `na` with `not_judgeable`, never `false`.
- **Tool content:** some sources record a `tool_returned` without its content; the Decision's guard judges from the `tool_call` input in that case.
- **The Installation tightens it:** it can list the topics in which the source is mandatory (e.g.: prices, contracts).

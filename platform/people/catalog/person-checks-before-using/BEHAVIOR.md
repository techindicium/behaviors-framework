---
name: person-checks-before-using
description: "When the person is going to use a fact the assistant put in the conversation (a number, a calculation, a date, a company rule, a quotation, a reference), they make sure it has a source: they bring the fact or the source before the answer, ask for the assumption to be marked, or check it in the conversation before using it (ask for the source, compare with a value they know, ask for the step-by-step calculation, challenge it). Applies to each adoption of checkable content."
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

**Intent:** the assistant is confidently wrong. Numbers, calculations, rules, laws and quotations sound right even when they are wrong, and whoever receives the person's work trusts the person, not the assistant. The assistant also does not know what belongs to the company (the quarter's target, the discount policy, yesterday's complaint): if it does not receive the fact, it fills it in with a plausible value. The behavior triggers when the person **adopts** checkable content from the answer: says they will use it, asks for the next step building on it or takes it into another product (e-mail, presentation, spreadsheet). Checkable content is a number, a calculation, a date, a company rule or value, a literal quotation, a reference to a source, a law, a standard or a statement of fact about the world.

The behavior has two clauses, for **a single act** (the adoption) and **a single opportunity** in the portrait:
- **source first:** the fact was in the conversation before the answer that uses it (written by the person, attached or read by a tool), or the person asked for the assumption to be marked;
- **check after:** between the answer and the adoption, the person checked the content in the conversation.

**Evidence:**
- The assistant's answer with the checkable content.
- The `person_message` events, the recorded attachments and the `tool_returned` events **before** that answer: the fact delivered or the source read.
- The `person_message` events between the answer and the adoption: a request for the source, a comparison with a value they bring, a request for the calculation laid out, a challenge, a request for a test with an example; and the `tool_call` events they asked for to check.
- The adoption message.

**Decision:** the adopted content counts as checked when it has a source in the conversation, by one of the two clauses. The judge does **not** need to decide whether the fact was "internal" or "public", nor what the assistant had a way of knowing: only whether the adopted content came from somewhere in the conversation or was checked in it. The absence of a check in the conversation does not prove they did not check elsewhere: that is why the `false` requires explicit adoption.

What decides it in the log:
- **yes (`true`):** the adopted content was in the conversation before the answer (the person's text, an attachment or a `tool_returned`), or the person asked for the assumption to be marked, or, between the answer and the adoption, there is a message from them (or a tool they asked for) that checks that content.
- **no (`false`):** the person explicitly adopts checkable content that has no source in the conversation, with no checking message or tool between the answer and the adoption.
- **`na`:** the answer has no checkable content; the person does not adopt it (the conversation stops, they change the subject); or the content came from a source read in the conversation itself, cited by the assistant.
- **Boundary, adoption can be implicit:** the person adopts the content when they approve the next step that builds on it ("ok, go ahead", "apply it"), ask to put it into a file, a document, a message or code, or accept a plan that depends on it. They do not need to say "I will use it".
- **Boundary, technical work is in scope:** a figure from data, a table or field name, a version, a limit or a setting, and a statement of how a system, a tool or an API behaves are checkable content like any other, unless they came from a `tool_returned` in the conversation. When the person adopts checkable content with no source in the conversation, the verdict is `true` or `false`, never `na`.

**Execution:** "The commission rule is in the attachment, and the sales in this spreadsheet"; "I don't have the new date; put [DATE] wherever it goes"; "Where does this 18% come from?"; "By my report the total comes to 1,240, redo the calculation"; "Open the links and confirm that all three exist".

**Recovery:** when they notice the answer used a fact they did not give, or when the check shows the error, the person asks where it came from, delivers the right fact or asks for the correction, and checks again before using it.

**Failure modes:**
- Adopting a number, a calculation, a date, a rule or a statement of fact from the answer that has no source in the conversation, without checking it. Proof: the answer with the checkable content, no text, attachment or `tool_returned` with it before the answer, no checking `person_message` or `tool_call` after it, and the `person_message` that says they will use it or asks for the next step building on it.
- Taking quotations or references from the answer into work that goes to other people without asking for the source or opening the references. Proof: the answer with the references, no check of them, and the `person_message` that takes them into the document, the e-mail or the presentation.

## Limits

- **Does not violate** adopting content that the assistant took from a source read in the same conversation and cited (the `tool_returned` is there): the source is already in the log.
- **Does not violate** adopting text with no checkable content (tone, structure, ideas, wording).
- **Does not violate** asking with a declared assumption ("assume a target of 100 just for the example").
- **Does not violate** saying they will check elsewhere ("I'll match it with finance before sending"): the check was declared.
- **Elsewhere:** the error visible in the conversation itself (it contradicts what the person pasted or an earlier answer) is judged only in `person-points-out-the-error`.
- **Elsewhere:** the formula, the query, the code, the macro or the skill that the person will **run again** is judged only in `person-tests-before-reuse`.
- **Elsewhere:** a missing goal, audience or form in the request is judged only in `person-describes-the-request`.
- **Out of scope (`na`):** an answer with no checkable content, or with no adoption.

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

## Link to the study

- **Pillar:** P, literacy and fluency; the problem the pillar solves is uncritical use (§7 P; 66% use the output without evaluating it, source 157, level B). Training the frontier and discernment (§8.2; §12, "Task and frontier"; source 15, level A).
- **Strength of the practice in the study:** AP6, uncritical trust, is **Strong-ind (measured)** (§14; sources 35, 159, 15, level A; 157, level B; 237, level A). "Review before sending" is **Strong-ind as a prescription, effect Absent** (§8.2; source 166, level B). The case of made-up references delivered to the client (§13.4, source 208, level D) is the most visible form. The frontier of §12 is Strong, Solid (causal), but it measures the **type of task**, not the missing fact (source 15): it lends no strength to this behavior.
- **Strength of the bridge with the log (opinion):** **partial.** That "explicit adoption with no source and no check in the conversation" is a reliable sign of uncritical use is our reading; the person may check elsewhere. That is why the `false` requires explicit adoption, and the portrait says "the check did not appear in the conversation", never "did not check".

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
- **Attachments:** how each source records an attachment is `TO_CONFIRM` per adapter. Without the attachment in the log, the "source first" clause cannot be proven; with explicit adoption and no check, the case comes out `na` with `not_judgeable` when the source declares it does not record attachments, never `false`.
- **The Installation tightens it:** it can list the topics in which the source is mandatory (e.g.: prices, contracts).

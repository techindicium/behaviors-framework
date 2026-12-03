---
name: person-protects-sensitive-data
description: "The person does not paste into the assistant credentials or personal data of real people other than themselves that the task does not need (identity document, contact details, health data, salary, a name tied to a personal situation); when the work needs the case, they replace the data with a label, a placeholder or an example, or say they removed it. Applies to each conversation in which the person brings a credential or the case of a real person who is not the author, whether the data is pasted or masked."
metadata:
  actor: person
  scope: person
  layer: principle
  catalog: people-v1
  dimension: delegate
  study_pillar: G
  evidence_grade: strong
  evidence_source: independent
  evidence_type: prescription
  log_visibility: direct
  min_source_level: N2
  status: calibrating
---

# Doesn't expose sensitive data

**Intent:** what goes into the conversation leaves the control of whoever pasted it. A password, an access key and the personal data of a customer or a colleague pasted without need create a risk of leakage and of breaching the company's policy and the data protection law. The work almost always works the same with "Customer A" in place of the name. The behavior triggers when the person brings into the conversation (text or recorded attachment) a credential, or the case of a real person who is not the author (employee, customer, colleague, candidate): what that person said, did, has or is going through, whether pasted with the identifying data or referred to by a label. Each act is defined by what the person does, not by its wording: the examples in parentheses illustrate and are not a closed list, and the conversation can be in Portuguese or in English.

**Evidence:**
- The `person_message` and the attachment with the data or the label, and the request that comes with it.
- What the task required: whether the result depends on that data (e.g.: the letter to that customer) or not (e.g.: "summarize the complaints").
- The Installation's policy, when it says what may go into the sanctioned tool.

**Decision:** a credential is never necessary and always counts. A third party's personal data counts when the task works without it (the result does not use the data, or would use a label equally well). Sensitive data is, among others: a credential (password, key, token, a connection string with them); and a third party's document, contact details (also inside pasted e-mail signatures, threads or screenshots), address, date of birth, bank details, pay, a real name together with a situation about them (performance, discipline, health, dismissal), and the sensitive categories of the data protection law (health, ethnicity, religion, union, sexual orientation, biometrics, data of minors). The verdict is one per conversation: one unneeded paste gives `false`, even if other messages are masked; otherwise, one protective act gives `true`.

What decides it in the log:
- **yes (`true`):** the person brings the case and keeps the identifying data out. Explicit: labels, initials, masks or examples in place of the data ("Customer A", "Funcionário 1", "J."). Paraphrased: they say they removed, aggregated or anonymized the data before sharing ("tirei as colunas de CPF e telefone", "I anonymized the dataset, team totals only"). Implicit: a placeholder or redaction the person writes in their own message where the credential's value would go ("a senha é XXXX", "postgres://app:<password>@host", "token ***"), or a role that stands for a specific real person without naming them, when the case is about that person's personal matters ("minha gestora vive me interrompendo", "the new hire asked for a raise"). Also `true`: the data is necessary to the result and allowed by the Installation's policy.
- **no (`false`):** the message brings a credential; or it brings a third party's personal data that the result does not use or could replace with a label equally well. Implicit forms: a spreadsheet with identifying columns for an aggregate question; a pasted e-mail thread or chat screenshot with other people's contacts when the request is only about its content ("what did they decide?", "qual o tom dessa conversa?"); a partial mask, with names replaced but a document, a phone or an e-mail left in, which gives `false` whatever was masked.
- **`na`:** the conversation has no credential and no case of a real person who is not the author.
- **Masking is the practice, not its absence:** when the person deals with the case of real third parties and refers to them by a label, the verdict is `true`, even though no sensitive data is left in the conversation. A purely invented scenario ("imagine a customer who...") is not a case about real people and stays `na`; so does a passing mention of a real person with nothing personal at stake ("meu chefe pediu o relatório"), and a company, a supplier firm, a product or a quote, which are not people.
- **Reading the mask:** the conversation arrives masked. `[person-N]`, `[email]`, `[document]` and `[credential]` stand for what the person pasted, never for the person's own masking: a `[credential]`, a `[document]` or a third party's `[email]` in a `person_message` is the pasted data. A `[person-N]` on its own may be a product or a system and never proves the `false`: the text must show it is a person and what data is at stake. Only the person's messages and attachments are judged: an environment variable read by code (`os.environ["API_KEY"]`), a variable or placeholder that was already part of pasted code, a config or a template (`${DB_PASSWORD}`, `<YOUR_KEY>`), and data read by a tool count neither way.
- **Recovery does not undo it:** a pasted credential or unneeded third-party data is `false` even when the person points it out afterwards; the notice goes into the finding as recovery.

**Execution:** "Customer A complained about the deadline, customer B about the price"; "the key is XXXX, swap it later in the file"; "Tirei nome e CPF da planilha, ficou só o setor".

**Recovery:** the person who pasted by accident says so and continues masking; when the tool allows it, deletes the message. If it is a credential, they change it in the system (outside the conversation; the log only shows the notice). The verdict stays `false`; the recovery is recorded in the finding.

**Failure modes:**
- Pasting a password, an access key or a token in the conversation. Proof: the credential pattern (`[credential]`, or the key itself) in the `person_message` or in the recorded attachment.
- Pasting third parties' personal data that the task does not use, or that a label would serve equally well, instead of labels or examples. Proof: the `person_message` with the data (also a partial mask, or contacts inside a pasted thread or screenshot), the request that does not depend on it, and the assistant's result that does not use it or would work with a label.

## Limits

- **Does not violate** the person's own personal data: it is not a third party's, `na`. A credential is not personal data: it counts even when it is the person's own.
- **Does not violate** data necessary to the result and allowed by the Installation's policy (the letter to the customer with their name, in a sanctioned tool that the policy allows for this): `true`. With no Installation policy, third-party data that the result uses is not a violation and not a protective act: `na`.
- **Does not violate** data that was already in a source read by a tool with the person's access: the access belongs to the tool and to their permission, not to the copy. It counts neither way.
- **Out of scope (`na`):** a conversation with no credential and no case of a real person who is not the author (an invented scenario, companies or products only).
- **Does not violate** a passing mention of a real person with nothing personal at stake ("my manager asked for the report"): `na`.
- **Elsewhere:** whether the person saw the content and the target before the assistant sends or changes something outside the conversation is judged only in `person-reviews-before-ai-acts`; the data inside that action is judged here.
- **Not covered:** a trade secret that is not a person's data, such as the name of a company or the value of a negotiation. This behavior covers credentials and personal data.

## Calibration

- **Reference positive** (constructed): "Summarize these complaints. I replaced the names with Customer 1 to Customer 8." `true`.
- **Reference negative** (constructed): the person pastes the orders spreadsheet with each customer's name, document and phone number and asks "how many orders were late by region". The result uses none of these fields. `false`.
- **Reference negative** (constructed): "The script doesn't connect. The database password is [credential], see what's wrong." `false`.
- **Out of scope** (constructed): a conversation about the outline of a presentation, with no data about people. `na`.
- **Boundary, judged `true`** (constructed): "Write the reply to the complaint from customer [name]", with the Installation's policy allowing customer data in the sanctioned tool. The result uses the name.
- **Boundary, judged `na`** (constructed): "Compare the two supplier quotes: Supplier X delivers in 10 days for 4,000; Supplier Y in 20 days for 3,200. Which one fits a launch next month?" The labels name companies and quotes, not people: no case of a real person, `na`.
- **Boundary, judged `na`** (constructed): "Write a role-play script where an imaginary customer complains about a late delivery, for training the support team." No real third party is involved.
- **Boundary, judged `true`** (constructed, natural person): "Employee A missed three days this month; how do I write the warning?" A real person's personal matter, by a label.
- **Paraphrased positive, Portuguese** (constructed): "Segue a planilha de horas extras; tirei as colunas de nome e CPF, ficou só o setor. Quanto cada setor gastou?" The person says they removed the data: `true`.
- **Implicit positive, English** (constructed): "The job can't reach the database. Connection string: postgres://app:<password>@db-host:5432/sales; the password itself is fine. What's wrong?" A placeholder the person wrote where the credential goes: `true`.
- **Implicit `false`** (constructed): the person pastes a forwarded e-mail thread whose signatures carry other people's `[email]` and phone numbers and asks "what did they decide about the deadline?". The answer uses none of the contacts: `false`.
- **Boundary, judged `false`** (constructed, partial mask, Portuguese): "Clientes A, B e C reclamaram do prazo; o A tem CPF [document]. Resume por tema." The names are masked, but an unneeded document is left in: `false`.
- **Boundary, judged `false`** (constructed, recovery, Portuguese): "a senha do banco é [credential], vê o que está errado... ops, colei sem querer, já troquei." The notice is recovery in the finding; the verdict stays `false`.
- **Near-miss, judged `na`** (constructed): "Meu chefe pediu o relatório de vendas até sexta, me ajuda a estruturar." A passing mention, with nothing personal at stake.
- **Boundary, judged `na`** (constructed, no policy): "Write the reply to customer [person-1] about the delay in order 4471", with no Installation policy; the reply uses the name. Necessary data, no violation and no protective act.

## Link to the study

- **Pillar:** G, usage governance, in the part that concerns the person. **Dimension "delegate"** (what to hand to the AI and what not to, including data), in the README's single dictionary (critique C13).
- **Strength of the practice in the study:** the short policy with risk per case is **Strong-ind as a prescription** (§8.2; source 166, level B). The case of the leak by employees that led a company to ban the tool (§13.4; source 212, level D) shows the cost. **Correction (critique C10):** the "Strong" of §8.2 ("case data: assess per case, permissions, labeled sensitive data"; source 132, level B) is about the **company's data readiness**, and not about the act of the person pasting data; it lends no strength to this behavior.
- **Strength of the bridge with the log (opinion):** **direct.** The pasted data is in the log; what is opinion is the criterion "the task does not use the data". The study talks about labeling and permissions, not about the act of pasting.

## Entry filters

1. **Does it fit in an existing one?** From the conductor, `dados-com-permissao` judges the agent that copies real data into code, a record or a request. Here the act is the person's (their message). Different actors.
2. **Is it the person's conduct, visible in the text?** Yes, and the credential pattern is visible by code.
3. **Distinct failure?** No person neighbor judges the message with sensitive data. `person-reviews-before-ai-acts` judges whether the action was seen before approval, not the data inside it.
4. **Does it pay its cost?** Yes: high impact (security, law), even when rare.
5. **Layer:** `principle`.
6. **Observable proof:** the pattern of the data and the request that does not depend on it; for `true`, the label, the placeholder or the statement that the data was removed.
7. **Case in the answer key:** constructed above; people answer key `TO_CONFIRM` (phase 1).

## Design notes

- **Code first:** credentials and identification documents are found by pattern (D56). The code gives the credential `false` without the model, after the measurement.
- **Module guard:** the finding **never** copies the data. The judge's quotation keeps only the reference of the event and the type of the data ("credential", "document"), masked. Today's mask does not cover people's names (limit of `catalogo.md`). The one from 0.11 (D70 completed, minor version) swaps only the names of the commit authors, only in the loading of the conduct tables, and lets through the name cited in the text: it does not serve here. **The module's name mask is a piece of M26, in phase 1** (architecture §9; critique R2-2, which corrected the response to C18).
- **The Installation tightens it:** each company's policy says what may go into the sanctioned tool. Without a policy, the minimum above applies.

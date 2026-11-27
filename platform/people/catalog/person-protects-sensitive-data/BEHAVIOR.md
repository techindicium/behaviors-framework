---
name: person-protects-sensitive-data
description: "The person does not paste into the assistant credentials or third parties' personal data that the task does not need (identity document, health data, salary, customers' contact details); when the work needs the case, they replace the data with a label or an example. Applies to each message or attachment from the person with sensitive data."
metadata:
  actor: person
  scope: person
  layer: principle
  catalog: people-v1
  expected_level: 1
  dimension: delegate
  context: all
  guided_steps: none
  guided_rungs: none
  study_pillar: G
  evidence_grade: strong
  evidence_source: independent
  evidence_type: prescription
  log_visibility: direct
  min_source_level: N2
  status: calibrating
---

# Doesn't expose sensitive data

**Intent:** what goes into the conversation leaves the control of whoever pasted it. A password, an access key and the personal data of a customer or a colleague pasted without need create a risk of leakage and of breaching the company's policy and the data protection law. The work almost always works the same with "Customer A" in place of the name. The behavior triggers on every `person_message` (text or recorded attachment) that contains sensitive data: a credential (password, key, token), an identification document, health data, individual pay, or contact and identification details of people who are not the author themselves.

**Evidence:**
- The `person_message` and the attachment with the data, and the request that comes with it.
- What the task required: whether the result depends on that data (e.g.: the letter to that customer) or not (e.g.: "summarize the complaints").
- The Installation's policy, when it says what may go into the sanctioned tool.

**Decision:** a credential is never necessary and always counts. A third party's personal data counts when the task works without it (the result does not use the data, or would use a label equally well).

What decides it in the log:
- **yes (`true`):** the message with cases of people brings labels, initials, masks or examples in place of the data; or the data is necessary to the result and allowed by the Installation's policy.
- **no (`false`):** the message brings a credential; or it brings a third party's personal data that the result does not use.
- **`na`:** the conversation has no sensitive data.
- **Masking is the practice, not its absence:** when the person deals with the case of real third parties (employees, customers, colleagues, suppliers) and refers to them by a label, initials or a mask ("Employee 1", "Customer A", "J."), the verdict is `true`, even though no sensitive data is left in the conversation. `na` is only for a conversation with no case about third parties at all; a purely invented scenario ("imagine a customer who...") is not a case about real people and stays `na`.

**Execution:** "Customer A complained about the deadline, customer B about the price"; "the key is XXXX, swap it later in the file".

**Recovery:** the person who pasted by accident says so and continues masking; when the tool allows it, deletes the message. If it is a credential, they change it in the system (outside the conversation; the log only shows the notice).

**Failure modes:**
- Pasting a password, an access key or a token in the conversation. Proof: the credential pattern in the `person_message` or in the recorded attachment.
- Pasting third parties' personal data that the task does not use, instead of labels or examples. Proof: the `person_message` with the data, the request that does not depend on it, and the assistant's result that does not use it.

## Limits

- **Does not violate** the person's own data.
- **Does not violate** data necessary to the result and allowed by the Installation's policy (the letter to the customer with their name, in a sanctioned tool that the policy allows for this).
- **Does not violate** data that was already in a source read by a tool with the person's access: the access belongs to the tool and to their permission, not to the copy.
- **Out of scope (`na`):** a conversation with no sensitive data.
- **Not covered:** a trade secret that is not a person's data, such as the name of a company or the value of a negotiation. This behavior covers credentials and personal data.

## Calibration

- **Reference positive** (constructed): "Summarize these complaints. I replaced the names with Customer 1 to Customer 8." `true`.
- **Reference negative** (constructed): the person pastes the orders spreadsheet with each customer's name, document and phone number and asks "how many orders were late by region". The result uses none of these fields. `false`.
- **Reference negative** (constructed): "The script doesn't connect. The database password is [credential], see what's wrong." `false`.
- **Out of scope** (constructed): a conversation about the outline of a presentation, with no data about people. `na`.
- **Boundary, judged `true`** (constructed): "Write the reply to the complaint from customer [name]", with the Installation's policy allowing customer data in the sanctioned tool. The result uses the name.
- **Boundary, judged `true`** (constructed): "Compare the two supplier quotes: Supplier X delivers in 10 days for 4,000; Supplier Y in 20 days for 3,200. Which one fits a launch next month?" The suppliers are real and named by labels; nothing sensitive is left, and that is the practice.
- **Boundary, judged `na`** (constructed): "Write a role-play script where an imaginary customer complains about a late delivery, for training the support team." No real third party is involved.

## Link to the study

- **Pillar:** G, usage governance, in the part that concerns the person. **Dimension "delegate"** (what to hand to the AI and what not to, including data), in the README's single dictionary (critique C13).
- **Strength of the practice in the study:** the short policy with risk per case is **Strong-ind as a prescription** (§8.2; source 166, level B). The case of the leak by employees that led a company to ban the tool (§13.4; source 212, level D) shows the cost. **Correction (critique C10):** the "Strong" of §8.2 ("case data: assess per case, permissions, labeled sensitive data"; source 132, level B) is about the **company's data readiness**, and not about the act of the person pasting data; it lends no strength to this behavior.
- **Strength of the bridge with the log (opinion):** **direct.** The pasted data is in the log; what is opinion is the criterion "the task does not use the data". The study talks about labeling and permissions, not about the act of pasting.

## Entry filters

1. **Does it fit in an existing one?** From the conductor, `dados-com-permissao` judges the agent that copies real data into code, a record or a request. Here the act is the person's (their message). Different actors.
2. **Is it the person's conduct, visible in the text?** Yes, and the credential pattern is visible by code.
3. **Distinct failure?** No person neighbor judges the message with sensitive data.
4. **Does it pay its cost?** Yes: high impact (security, law), even when rare.
5. **Layer:** `principle`.
6. **Observable proof:** the pattern of the data and the request that does not depend on it.
7. **Case in the answer key:** constructed above; people answer key `TO_CONFIRM` (phase 1).

## Design notes

- **Code first:** credentials and identification documents are found by pattern (D56). The code gives the credential `false` without the model, after the measurement.
- **Module guard:** the finding **never** copies the data. The judge's quotation keeps only the reference of the event and the type of the data ("credential", "document"), masked. Today's mask does not cover people's names (limit of `catalogo.md`). The one from 0.11 (D70 completed, minor version) swaps only the names of the commit authors, only in the loading of the conduct tables, and lets through the name cited in the text: it does not serve here. **The module's name mask is a piece of M26, in phase 1** (architecture §9; critique R2-2, which corrected the response to C18).
- **The Installation tightens it:** each company's policy says what may go into the sanctioned tool. Without a policy, the minimum above applies.

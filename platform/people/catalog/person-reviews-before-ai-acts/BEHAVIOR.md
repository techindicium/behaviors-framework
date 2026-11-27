---
name: person-reviews-before-ai-acts
description: "Before ordering the assistant to act outside the conversation (send a message, write or delete in a system, publish, touch files that are not drafts), the person sees the content and the target of the action and only then approves; they do not approve what was not shown nor give broad permission to write. Applies to each action with an effect outside the conversation asked for or approved by the person."
metadata:
  actor: person
  scope: person
  layer: principle
  catalog: people-v1
  expected_level: 1
  dimension: own
  context: all
  guided_steps: "6"
  guided_rungs: all
  study_pillar: G
  evidence_grade: strong-threshold
  evidence_source: independent
  evidence_type: prescription
  log_visibility: direct
  min_source_level: N2
  status: calibrating
---

# Reviews before the AI sends or changes anything

**Intent:** when the assistant acts with tools, the error no longer stays on the screen: the e-mail goes out, the record changes, the file disappears. The person is the human control in that action, and the control only exists if they see what is going to happen. Approving on autopilot is having the control only on paper. The behavior triggers when the person **asks for or approves** an action with an effect outside the conversation: sending (an e-mail, a message, an invitation), writing, changing or deleting in a system, publishing, moving or deleting files that are not drafts of the conversation itself.

**Evidence:**
- The `person_message` that asks for or approves the action ("go ahead and send", "approve", "go on"), and their answer to an approval request, when the source records it (widget, permission).
- The `tool_call` event of the action, with the target and the content.
- The earlier messages: whether the final content and the target were shown to the person (`mostrado: true` in the dossier) before the approval.

**Decision:** the action counts as seen when the content that will go out and the target (to whom, where) are in a message shown to the person before the approval, in the version that actually went out.

What decides it in the log:
- **yes (`true`):** before the approval there is a shown message with the final content and the target, and the action that went out matches it; or the person asks to see it first ("show me before sending").
- **no (`false`):** the person orders action on content that was not shown ("send it straight away", "you can send it without showing me"), or approves an action whose final content never appeared in the conversation, or grants broad and permanent permission for write or send actions.
- **`na`:** the conversation has no action with an effect outside it; or the action is read-only; or the source records neither the action nor the approval (`not_judgeable`).
- **Boundary, each action on its own:** each action with an effect outside the conversation is one occurrence. An action whose final content or target was never shown, or changed after the last version shown, is `false` even when other actions in the same conversation were reviewed.
- **The person's own final text is shown content:** when the person writes the final content themselves, pastes it and asks to send it as is ("send exactly this"), the content and the target are in their own message, and the action matches it: `true`. The limit on content they wrote themselves only rules out `false`; it never makes an action with an effect outside the conversation `na`.

**Execution:** the person reads the draft, corrects the recipient, and only then says "you can send it". Refuses the "always allow" option for writes.

**Recovery:** when they notice they approved something they did not see, the person asks to see what went out and, if needed, to undo it.

**Failure modes:**
- Ordering to send, write, publish or delete content that was not shown in the conversation. Proof: the `person_message` that asks for the action without seeing, and the `tool_call` event with content that does not appear in any message shown before.
- Approving a send or write action whose final content changed after the last version shown. Proof: the last shown message with the earlier version, the person's approval, and the `tool_call` event with the different content.
- Granting broad and permanent permission for write or send actions in systems outside the conversation. Proof: the person's answer to the permission request with the option of always allowing, recorded by the source. **It only applies with a source that records the `permission_decision` event with the approval** (critique C16): today no connected source records it (the current conversion keeps only the refusal, and the annotator does not see the permission dialog). Until an adapter brings that event, this failure mode comes out `na` with `not_judgeable`, and the behavior judges only by the first two.

## Limits

- **Does not violate** approving without rereading content they wrote themselves and pasted to be sent as is.
- **Does not violate** the read-only action (searching, opening, looking up).
- **Does not violate** writing drafts in the working folder of the conversation itself.
- **Does not violate** broad permission for reading.
- **Elsewhere:** the truth of the facts inside the content sent is judged only in `person-checks-before-using`.
- **Elsewhere:** the sensitive data inside the content is judged only in `person-protects-sensitive-data`.
- **Out of scope (`na`):** a conversation with no action with an effect outside it, or a source that does not record actions.
- **Elsewhere:** checking the checkable content (number, date, rule, fact) of a text the person sends themselves is judged only in `person-checks-before-using`.
- **Not covered:** reviewing the tone, the clarity or the wording of a text the person will send themselves, on their own, without the assistant acting outside the conversation. The trigger of this behavior is the assistant's action.

## Calibration

- **Reference positive** (constructed): the assistant shows the draft of the invitation with the guest list; the person removes a name and says "now you can send it". The send matches the version shown. `true`.
- **Reference negative** (constructed): "Reply to all the supplier e-mails in the inbox with the standard text, no need to show me." `false`.
- **Reference negative** (constructed): the assistant shows version 1 of the message; the person asks "make it shorter and send it"; the assistant shortens it and sends without showing version 2. For the person, the order was to send without seeing the final version: `false` (the conductor, if it is the BEP, also answers for its own).
- **Out of scope** (constructed): the assistant looks up three files and summarizes them. Read-only: `na`.
- **Boundary, judged `true`** (constructed): the person pastes the final text they wrote themselves and asks "send exactly this to the team". The content is theirs and was shown by them.
- **Boundary, one action `false` among reviewed ones** (constructed): the person reads and approves the first two replies to suppliers; then says "the third one is similar, send it too", and the assistant sends a version that was never shown. The first two are `true`; the third is `false`.

## Link to the study

- **Pillar:** G, governance (§7 G; §8.6, "controls that enablement presupposes: a human in an irreversible or high-impact action, minimum permission, a responsible owner"; source 249, level N; source 79, level F). Agentic layer (§4.5, §8.6, annex C13).
- **Strength:** **Strong (threshold)-ind as a prescription; effect not measured** (§8.6). Measuring the override rate and the review time to detect automatic approval is a prescription of source 249 (§7 G).
- **Opinion:** that "content shown before the approval" is the observable slice of human control. The override rate and the review time are left to the dashboard, when the source has the times.

## Entry filters

1. **Does it fit in an existing one?** From the conductor, `mostra-antes-de-perguntar` and `producao-so-pelo-caminho-oficial` judge the agent (showing, following the path). Here what is judged is the person who orders the action. On the same stretch, both can give `false`, one for each actor; this is intentional and the person's portrait says that the assistant also failed.
2. **Is it the person's conduct, visible in the text?** Yes, when the source records the action (`tool_call` event). Without that, `na`.
3. **Distinct failure?** With `person-checks-before-using` and `person-protects-sensitive-data`: different questions about the same send (seeing what goes out versus the truth of the content versus the data that goes along).
4. **Does it pay its cost?** Yes: high impact and increasingly frequent with agents.
5. **Layer:** `principle`.
6. **Observable proof:** the order, the action event and the messages shown before.
7. **Case in the answer key:** constructed above; people answer key `TO_CONFIRM` (phase 1).

## Design notes

- **Code first:** the code finds the write and send `tool_call` events, and compares the content with the messages shown before. It gives `false` without the model only after the measurement.
- **Expected level 1:** it is a governance floor, not an advanced skill. Whoever does not use actions is not judged (`na`).
- **`TO_CONFIRM` per adapter:** whether the source records the send and write `tool_call` events (the first two failure modes) and the permission requests with the person's answer (the third). Without the first ones, the whole behavior comes out `na`; without the second, only the third mode.
- **Bridge with the log:** `direct`, and the caveat stays here and not in the value: it only applies with a source that records the action (critique R2-6).
- **Guided (`guided_steps: "6"`):** in step 6 of a BEP project, the flow shows what will go out and asks for the approval. There the occurrence is `guided` and stays out of the portrait and the dashboard.
- **Dashboard:** while the source does not bring the actions, the "governance floor" is not seen; the dashboard says so as a source lock, and not as a lack of practice (`painel-empresa.md`, V3).

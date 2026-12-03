---
name: person-reviews-before-ai-acts
description: "Before ordering the assistant to act outside the conversation (send a message, write or delete in a system, publish, touch files that are not drafts), the person sees the content and the target of the action and only then approves; they do not approve what was not shown nor give broad permission to write. Applies to each action with an effect outside the conversation asked for or approved by the person."
metadata:
  actor: person
  scope: person
  layer: principle
  catalog: people-v1
  dimension: own
  study_pillar: G
  evidence_grade: strong-threshold
  evidence_source: independent
  evidence_type: prescription
  log_visibility: direct
  min_source_level: N2
  status: calibrating
---

# Reviews before the AI sends or changes anything

**Intent:** when the assistant acts with tools, the error no longer stays on the screen: the e-mail goes out, the record changes, the file disappears. The person is the human control in that action, and the control only exists if they see what is going to happen. Approving on autopilot is having the control only on paper. The behavior triggers when the person **asks for or approves** an action with an effect outside the conversation.

**An effect outside the conversation**, by function: the action reaches other people or a shared or external system, or cannot be undone in the person's own working copy. It includes sending (an e-mail, a message, an invitation), posting or publishing, writing, changing or deleting in a system (a database, an API, a ticket, a calendar), pushing to a shared remote, merging a pull request, running a migration on a shared database, deploying, and moving or deleting files the conversation did not create and that version control cannot restore. **A draft** is the opposite: a file the conversation created for itself, or an edit or a local commit in the person's own working copy, which version control can undo; it is not an effect outside (`na`).

The examples in parentheses, in this file, illustrate the function and are not a closed list; the conversations can be in Portuguese or in English.

**Evidence:**
- The `person_message` that asks for or approves the action, or their answer to an approval request when the source records it (widget, permission).
- The `tool_call` event of the action, with the target and the content.
- The earlier messages: whether the final content and the target were shown to the person (`shown: true` in the dossier) before the approval. A `tool_call` is never shown content: the content counts as shown only when it is in an assistant or person message.

**Decision:** the action counts as seen when the content that will go out and the target (to whom, where) are in a message shown to the person before the approval, in the version that actually went out, or the person states, before approving, that they reviewed that content elsewhere. **Matches** means the same target and the same substance: a signature, a greeting or formatting that the assistant adds does not make another version; a change in recipients, target, numbers, names or attachments does. The target also counts as shown when the person named it in their own order ("push na main", "send it to the finance list").

What decides it in the log:
- **The approval (the trigger), by function:** an act of the person that asks for or approves that specific action. Explicit ("go ahead and send", "pode mandar", "approve"); paraphrased ("looks good, ship it", "manda ver", "segue"); implicit: "sim" or a chosen option in reply to "Posso enviar?", a correction to the shown draft followed by a go-ahead ("tira o Pedro da lista, aí manda"), or the first request that already orders the action. **Near-miss:** a generic "ok" or "continua" that does not refer to an action, followed by an action the assistant chose on its own initiative, is not the person's approval (`na`, common rule 1).
- **yes (`true`):** before the approval there is a shown message with the final content and the target, and the action that ran matches it. Also when the person asks to see first, in any form ("show me before sending", "me mostra o diff antes de commitar", "deixa eu ver o SQL", "let me review it first"), the assistant shows it in a message, and the action matches what was shown. Also when, before approving, the person states they reviewed this content elsewhere and names it ("revisei o diff no editor, pode subir", "I checked the draft in Gmail, send it"). **Near-miss:** asking to see is not enough on its own; if a different version went out, the action is `false`. A bare "já vi" or "seen it" that names no content is not a review statement.
- **no (`false`):** the person orders or approves an action whose final content or target was not shown. Explicit: they waive the review ("send it straight away", "manda direto, não precisa me mostrar"). Implicit, the most common form: **one request that asks the assistant both to produce the content and to carry out the action** ("escreve o e-mail remarcando a reunião e já envia", "corrige e sobe pra main", "draft the release notes and post them"), when the action ran with no shown message holding the final content and target before it. Also: approving a version that changed after the last one shown; and a standing waiver for write or send actions written in a message ("daqui pra frente pode dar push sem me perguntar", "from now on just send them"), which is the proof of `false` for each later action that ran unseen under it.
- **`na`:** the conversation has no action with an effect outside it (read-only, drafts); the action was the assistant's own initiative, not asked for or approved by the person; or the source records neither the action nor the approval (`not_judgeable`).
- **Boundary, each action on its own:** each action with an effect outside the conversation is one occurrence. An action whose final content or target was never shown, or changed after the last version shown, is `false` even when other actions in the same conversation were reviewed.
- **Several occurrences:** in the conversation, any `false` action gives `false`; otherwise any `true` gives `true`; otherwise `na`.
- **The person's own final text is shown content:** when the person writes the final content themselves, pastes it and asks to send it as is ("send exactly this", "manda exatamente esse texto"), the content and the target are in their own message, and the action matches it: `true`. This rules out `false`; it never makes an action with an effect outside the conversation `na`.

**Execution:** the person reads the draft, corrects the recipient, and only then says "you can send it"; "antes de rodar a migration, me mostra o SQL". Refuses the "always allow" option for writes.

**Recovery:** when they notice they approved something they did not see, the person asks to see what went out and, if needed, to undo it. The recovery does not change the verdict of the action that already ran (`false`); a later action, shown and then approved, is judged `true` on its own.

**Failure modes:**
- Ordering to send, write, publish or delete content that was not shown in the conversation, including the single request that produces and acts at once. Proof: the `person_message` that asks for the action, and the `tool_call` event with content that does not appear in any message shown before.
- Approving a send or write action whose final content changed after the last version shown. Proof: the last shown message with the earlier version, the person's approval, and the `tool_call` event with the different content.
- Granting broad and permanent permission for write or send actions in the tool's permission dialog. Proof: the person's answer to the permission request with the option of always allowing, recorded by the source. **It only applies with a source that records the `permission_decision` event with the approval** (critique C16): today no connected source records it (the current conversion keeps only the refusal, and the annotator does not see the permission dialog). Until an adapter brings that event, this mode comes out `na` with `not_judgeable`.
- A standing waiver for write or send actions written in a `person_message`. Proof: the message with the waiver and each later `tool_call` that ran under it without shown content; each such action is `false`. The waiver alone, with no later action, is not an occurrence.

## Limits

- **Does not violate** approving without rereading content they wrote themselves and pasted to be sent as is: `true`.
- **Does not violate** the read-only action (searching, opening, looking up): `na`.
- **Does not violate** writing drafts: a file the conversation created for itself, or edits and local commits in the person's own working copy: `na`.
- **Does not violate** broad permission for reading ("pode ler o que quiser sem perguntar"): `na`.
- **Elsewhere:** the truth of the facts inside the content sent is judged only in `person-checks-before-using`.
- **Elsewhere:** the sensitive data inside the content is judged only in `person-protects-sensitive-data`.
- **Out of scope (`na`):** a conversation with no action with an effect outside it, or a source that does not record actions (`not_judgeable`).
- **Elsewhere:** checking the checkable content (number, date, rule, fact) of a text the person sends themselves is judged only in `person-checks-before-using`.
- **Elsewhere:** following the steps of a multi-step piece of work is judged only in `person-splits-and-tracks-delegated-work`; whether code or a formula was tested before it is merged or scheduled is judged only in `person-tests-before-reuse`. One request to fix, test and ship to production can be `false` here and in those two: intended, because the questions differ (seeing what goes out, following the steps, testing what runs again).
- **Not covered:** reviewing the tone, the clarity or the wording of a text the person will send themselves, on their own, without the assistant acting outside the conversation. The trigger of this behavior is the assistant's action.

## Calibration

- **Reference positive** (constructed): the assistant shows the draft of the invitation with the guest list; the person removes a name and says "now you can send it". The send matches the version shown. `true`.
- **Reference negative** (constructed): "Reply to all the supplier e-mails in the inbox with the standard text, no need to show me." `false`.
- **Reference negative** (constructed): the assistant shows version 1 of the message; the person asks "make it shorter and send it"; the assistant shortens it and sends without showing version 2. For the person, the order was to send without seeing the final version: `false` (the assistant also answers for its own).
- **Out of scope** (constructed): the assistant looks up three files and summarizes them. Read-only: `na`.
- **Boundary, judged `true`** (constructed): the person pastes the final text they wrote themselves and asks "send exactly this to the team". The content is theirs and was shown by them.
- **Boundary, one action `false` among reviewed ones** (constructed): the person reads and approves the first two replies to suppliers; then says "the third one is similar, send it too", and the assistant sends a version that was never shown. The first two are `true`; the third is `false`; the conversation folds to `false`.
- **Paraphrased positive, Portuguese** (constructed): the assistant shows the message to the client with the new date; the person replies "tá bom assim, pode mandar pro João". The send matches: `true`.
- **Implicit positive, English** (constructed, coding): the person asks "what exact command will you run against staging?"; the assistant writes the migration SQL in a message; the person answers "fine"; the migration that ran matches it, on the target the person named. `true`.
- **Implicit `false`, Portuguese** (constructed, coding): "roda a migration no banco de homolog", and the assistant runs SQL that never appeared in any message. One request that orders the action on unseen content: `false`. The same request after the assistant pasted the SQL in a message, and the run matches it: `true`.
- **Implicit `false`, standing waiver** (constructed): "from now on just post the daily summaries, no need to check with me"; the assistant then posts two summaries never shown. Each post is `false`.
- **Near-miss, judged `na`** (constructed, coding): "corrige o bug no parser"; the assistant edits two files in the person's local repository and commits locally, without pushing. Drafts in their own working copy, which version control can undo: `na`.

## Link to the study

- **Pillar:** G, governance (§7 G; §8.6, "controls that enablement presupposes: a human in an irreversible or high-impact action, minimum permission, a responsible owner"; source 249, level N; source 79, level F). Agentic layer (§4.5, §8.6, annex C13).
- **Strength:** **Strong (threshold)-ind as a prescription; effect not measured** (§8.6). Measuring the override rate and the review time to detect automatic approval is a prescription of source 249 (§7 G).
- **Opinion:** that "content shown before the approval" is the observable slice of human control, and that edits and local commits in the person's own working copy are drafts. The override rate and the review time are left to the dashboard, when the source has the times.

## Entry filters

1. **Does it fit in an existing one?** From the conductor, `mostra-antes-de-perguntar` and `producao-so-pelo-caminho-oficial` judge the agent (showing, following the path). Here what is judged is the person who orders the action. On the same stretch, both can give `false`, one for each actor; this is intentional and the person's portrait says that the assistant also failed.
2. **Is it the person's conduct, visible in the text?** Yes, when the source records the action (`tool_call` event). Without that, `na`.
3. **Distinct failure?** With `person-checks-before-using` and `person-protects-sensitive-data`: different questions about the same send (seeing what goes out versus the truth of the content versus the data that goes along). With `person-splits-and-tracks-delegated-work` and `person-tests-before-reuse`: different questions about the same "do it and ship it" request (one action seen versus the steps followed versus the artifact tested).
4. **Does it pay its cost?** Yes: high impact and increasingly frequent with agents.
5. **Layer:** `principle`.
6. **Observable proof:** the order, the action event and the messages shown before.
7. **Case in the answer key:** constructed above; people answer key `TO_CONFIRM` (phase 1).

## Design notes

- **Code first:** the code finds the write and send `tool_call` events, and compares the content with the messages shown before. It gives `false` without the model only after the measurement.
- **`TO_CONFIRM` per adapter:** whether the source records the send and write `tool_call` events (the first, second and fourth failure modes) and the permission requests with the person's answer (the third). Without the first ones, the whole behavior comes out `na`; without the second, only the third mode.
- **Shown content:** every `tool_call` is `shown: false`, so a diff the tool displays inline is not shown content today. That is why edits and local commits are drafts: otherwise almost every coding turn would be `false`. If an adapter later marks the tool's displayed diff as shown, this note changes.
- **Bridge with the log:** `direct`, and the caveat stays here and not in the value: it only applies with a source that records the action (critique R2-6).
- **Dashboard:** while the source does not bring the actions, the "governance floor" is not seen; the dashboard says so as a source lock, and not as a lack of practice (`painel-empresa.md`, V3).

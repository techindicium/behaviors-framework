---
name: person-<name-in-kebab-case>
description: "<when the pattern applies and what the person does, in one or two sentences, in your own words>"
metadata:
  actor: person
  scope: person
  layer: TO_CONFIRM
  catalog: people-v1
  expected_level: TO_CONFIRM
  dimension: TO_CONFIRM
  context: all
  guided_steps: TO_CONFIRM
  guided_rungs: TO_CONFIRM
  study_pillar: TO_CONFIRM
  evidence_grade: TO_CONFIRM
  evidence_source: TO_CONFIRM
  evidence_type: TO_CONFIRM
  log_visibility: TO_CONFIRM
  min_source_level: N2
  status: candidate
  origin: discovery
  side: <good | risky>
  risk_type: <one from the request's list>
---

# <Short title>

**Intent:** <the reason it matters at work, in one sentence>. <When the pattern fires: the trigger, the situation in which the person chooses>.

**Evidence:**
- <the conversation's event types that show the act (the person's message, the assistant's answer, the tool), never their text>

**Decision:** <the work situation, generic, and the person's act the pattern looks at>

What decides it in the log:
- **yes (`true`):** <what, in the conversation, shows the practice>
- **no (`false`):** <the visible contrary act; the lack of something is not enough>
- **`na`:** <when the pattern does not apply to the conversation>

**Failure modes:**
- <the failure or success mode, in one sentence that stands on its own>. Proof: <what in the log shows it>

## Limits

- **Out of scope (`na`):** <when the pattern does not apply>

## Calibration

TO_CONFIRM

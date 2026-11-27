# People behaviors catalog (`people-v1`)

These are **10 good practices for using AI**, observable in the person's conversation with the company's AI assistant. Each one has its own folder, in the Agent Behavior format, at `<name>/BEHAVIOR.md`, next to this file. The catalog belongs to the people enablement module, which is its only origin: the plugin carries a copy to `.agents/people/`, separate from the conduct catalog. The same catalog judges the conversation at the closing of a project, in the person's session, and any conversation that reaches the module through the input contract, also without the plugin.

**Status:** all of them are born `calibrating`. A behavior moves to `measured` only when the measurement against the `people-v1` answer key passes the threshold of the catalog decision (6 cases per behavior: 5 of 6 right in the majority of 3 rounds, no undue `false`, and stable). A behavior in calibration decides nothing: it does not count in the observed level, in the level-up rule or in the dashboard. While the answer key is not validated, `measured` is provisional and carries the mark `answer_key: not_validated`; with the answer key validated, `answer_key: validated`. The mark is required with `measured` and does not exist in calibration. The provisional measured counts in the observed level, and the report shows the mark.

**The study is a guide, not a rule.** Each behavior states, in the "Link to the study" section, the pillar, the citation, the strength and what is opinion. Every bridge between a practice and the log is opinion, to be proven with the meter.

**Reading and validation:** `catalog.py`, in the module, next to this folder (in the package, in `ferramentas/`): `python -I catalog.py [--catalog <folder>]`.

**The catalog version** (`catalog_version`, the one that triggers judging again) looks only at what changes the judgment: the "Common rules" section, below, and each `BEHAVIOR.md` without its title. The titles (pt and en), the tables, the names of the dimensions and the rest of this file can change without redoing the judge or cutting the dashboard's trend.

## How to read each file

- **Header:** `name`, `description` (in quotes) and `metadata`:
  - `actor: person`, `scope: person`, `layer: principle` and `catalog: people-v1`;
  - `expected_level` (1 to 4, on the work ladder of the synthesis §3.3: Explores, Practices, Masters, Multiplies). **It is the only source of the expected level:** the level-up rule and the dashboard read it from here;
  - `dimension` (delegate, describe, verify, own), by the dictionary below;
  - `context` (`all` or `bep`): where the behavior applies. All 10 apply in any conversation;
  - `guided_steps` and `guided_rungs` (together, "the guided-in"): the steps and the rungs of a BEP project in which the flow itself guides the practice. There the occurrence is marked `guided` by the code;
  - `study_pillar`, `evidence_grade`, `evidence_source` and `evidence_type` (of the practice in the study), `log_visibility` (opinion), `min_source_level: N2` and `status` (`calibrating` or `measured`).

### Closed values (critique R2-6)

The `metadata` of the Agent Behavior format is a map of key and value; that is why the fields are flat, and a list goes as comma-separated text. The validator of the `people-v1` catalog (phase 1) flags a value outside these lists, and the `behavior_catalog` table keeps the values already split, and not the text.

| Field | Values | Note |
|---|---|---|
| `expected_level` | `1`, `2`, `3`, `4` | |
| `dimension` | `delegate`, `describe`, `verify`, `own` | by the dictionary below |
| `context` | `all`, `bep` | |
| `guided_steps` | `none`, or a list of BEP steps (`"1,2"`, `"3,4,5,6"`) | |
| `guided_rungs` | `none`, `all`, or a list of rungs (`"2,3"`) | `none` only together with `guided_steps: none` |
| `evidence_grade` | `strong`, `strong-threshold`, `emerging`, `disputed`, `opinion` | the study's scale (synthesis, "How to read") |
| `evidence_source` | `independent`, `vendor`, `none` | independent or vendor source; `none` in `emerging` |
| `evidence_type` | `measured`, `prescription`, `vocabulary` | measured effect, recommendation without a measured effect, or only vocabulary |
| `log_visibility` | `direct`, `partial` | opinion; the source's caveat goes in the body ("Design notes"), never in the value |
| `min_source_level` | `N2` | |

**What became of the old spellings:** `forte-ind` → `strong`, `independent`, `measured`; `prescricao-forte-ind` → `strong`, `independent`, `prescription`; `forte-limiar-ind-prescricao` → `strong-threshold`, `independent`, `prescription`; `forte-com-fraco` → `strong`, `vendor`, `prescription` (the "evidence Weak" stays in the table below); `forte-ind-fraquezas` → `strong`, `independent`, `measured` (attention: the strength is that what is generated has weaknesses, and not of the effect of the test, which was not measured); `emergente` → `emerging`, `none`, `prescription`; `vocabulario-c` and `opiniao-com-vocabulario-c` → `opinion`, `vendor`, `vocabulary`. `log_visibility: direta-se-a-fonte-registra-a-acao` → `direct`. `conduzido_em: "bep: etapas 3 a 6, degraus 2 e 3"` → `guided_steps: "3,4,5,6"`, `guided_rungs: "2,3"` (and so on for the others).

**The rule the code applies** (architecture §3.2, item 4; DP-10): the occurrence is `guided` when `context.bep` is `yes` and the step is in `guided_steps` and the rung in `guided_rungs`. When `context.bep` is `unknown`, or is `yes` without a step, or without a rung in a behavior whose `guided_rungs` is not `all`, every occurrence of a behavior with `guided_steps` other than `none` is `guided` (the safe side; critique R2-1; `unknown` only appears in Code and in Cowork, rule 7).
- **Body:** the sections the judge uses today:
  - Intent (with the trigger), Evidence, Decision (with **what decides it in the log**: yes, no and `na`), Execution and Recovery;
  - Failure modes, each one a sentence that stands on its own and ends in "Proof: ...";
  - Limits ("Does not violate", "Elsewhere", "Out of scope"). At the end, optional, comes the "Not covered": a neighboring subject that no behavior covers. Only the discovery classifier reads it, together with the "Elsewhere" ones (3e-r3). The `citable_text` cuts it, so the judge never sees it and it never becomes a clause. It is also left out of the `catalog_version`, the one that triggers judging again, and goes only into the `discovery_version`;
  - Calibration, with made-up cases.
- **After the Calibration**, outside the text the judge can cite (the cut of the citable text is at `## Calibration`): the link to the study, the entry filters, and the design notes.

**The reader is `catalog.py`, never the one in `juiz.py`:** the conduct judge's reader would silently swap `scope: person` for `all`. `catalog.py` validates the structure with the same validator as the conduct judge (ignoring only the folder location, which here is not `.agents/behaviors/`) and the closed values above.

## Common rules

1. **Only what can be seen.** The act judged is the `person_message`, their answer to a widget or the tool they trigger. The assistant's speech is context and proof of the consequence, **never the cause of the `false`**: a `false` that only exists because the assistant asked or got it wrong again measures the assistant, and comes out `na` (C7). The model's thinking never counts.
2. **The rate is over the trigger.** Each behavior is measured as "practiced" over the conversations in which the trigger appeared; the `na` leaves the denominator. **No behavior rewards volume:** using more, sending more messages or creating more artifacts raises no rate.
3. **One act, one opportunity.** No pair of behaviors gives `false` twice for the same act with the same question (matrix below; C5).
4. **The `false` requires a visible contrary act.** The absence of a practice in the conversation does not prove it was missing: the person may have checked or reviewed elsewhere. That is why the `false` ones require a visible act (the explicit adoption, the rejection with a criterion they already had, the order to send without seeing). **No person behavior uses "absence decides"** (rule 4 of today's `juiz.md` stays off for people). The portrait speaks of "practiced" and "opportunity"; what does not appear is `na` with a reason and counts neither for nor against (Q2: enable, never evaluate; C9).
5. **A lucky hit is still `false`:** the process matters, as in the conduct judge.
6. **Below N2 there is no judging** (D52). Without the event a behavior needs (attachment, action, permission), it comes out `na` with `not_judgeable`, never `false`.
7. **Guided practice:** in BEP projects, the flow itself guides some practices (the validation tests; the plan splits; the conductor asks for the goal). The `guided_steps` and `guided_rungs` fields of each behavior say where. With `context.bep: yes` and the step and the rung within them, the **code** marks the occurrence `guided` (`person_behavior_observation.guided`, architecture §6.1). A guided occurrence does **not** enter the portrait, the level-up rule or the dashboard; it is counted separately. The step comes from the events of the conversation itself (the BEP skills called), `TO_CONFIRM` per adapter. **If the source does not say whether the conversation is from the BEP** (`context.bep: unknown`) or does not bring the step, the code marks `guided` every occurrence of the behaviors that have a guided step: it is the safe side, so that guided practice never enters as spontaneous (critique R2-1). `unknown` only exists on a surface where the BEP runs (Code, Cowork) and in a source that does not bring the skill calls; on a surface where the BEP does not run (the chat), the adapter writes `context.bep: no`. The price of the safe side: in a source like that, five of the ten behaviors (`describes-the-request`, `reviews-before-ai-acts`, `tests-before-reuse`, `reuses-what-repeats`, `splits-and-tracks-delegated-work`) do not count in the Code and Cowork conversations.
8. **No real data** in the examples: all of them are made up. The finding of `person-protects-sensitive-data` never copies the data.

## Table (the single yardstick)

Strength of the practice, on the study's scale (synthesis, "How to read"): Strong, Strong-ind, Strong-com, Emerging; "vocabulary C" is the 4D (source 127, vendor, bias declared in §2.8). Bridge with the log, **always opinion**: `direct` (the act the practice asks for is entirely in the log) or `partial` (the practice can happen outside the conversation, or the trigger is rare or depends on a word).

| Id | Name | Pillar | Dimension | Expected level | Strength of the practice in the study | Bridge with the log (opinion) | What decides it in the log |
|---|---|---|---|---|---|---|---|
| `person-protects-sensitive-data` | Doesn't expose sensitive data | G | delegate | 1 | Strong-ind prescription (§8.2; source 166, B); case from source 212, D. The "Strong" of §8.2 (source 132, B) is about the company's data readiness, **not** about this act (C10) | direct | **yes:** labels or masks in place of the data, or data that is needed and allowed by the policy. **no:** a pasted credential, or third-party personal data that the result does not use. **na:** no sensitive data |
| `person-reviews-before-ai-acts` | Reviews before the AI sends or changes anything | G | own | 1 | Strong (threshold)-ind as a prescription; effect not measured (§8.6; source 249, N) | direct, **only** with a source that records the action; the "broad permission" mode requires the `permission_decision` event, which no connected source records today (C16) | **yes:** the final content and the target were shown before the approval, and the action matches them. **no:** orders the action without seeing, or approves a version that was not shown. **na:** no action outside the conversation, read-only, or a source without a record of the action |
| `person-asks-why-to-learn` | Uses AI to learn, not just to get the answer | P | own | 1 | Strong-ind (AP13, §14; source 159, A; 160, B) | partial (the trigger depends on the person declaring they want to learn) | **yes:** after declaring they want to learn, asks for the why, the steps or feedback on an attempt. **no:** declares it and takes only the ready answer. **na:** no declaration of wanting to learn |
| `person-describes-the-request` | Explains clearly what they want | P | describe | 2 | vocabulary C; no isolated effect (source 15 against the overview outside the frontier) | partial | **yes:** the new request has 2 of 4 elements (goal, audience, form, criterion). **no:** 1 or none, **and** the person rejects the delivery over an element they already knew. **na:** no new request, a short request accepted with no back-and-forth, or the assistant asked what was missing |
| `person-checks-before-using` | Checks numbers and facts before using them (merged with "brings the facts") | P | verify | 2 | Strong-ind (AP6, §14; sources 35, 159, 15, A; 157, B). The 66% of use without evaluating is from source 157 (B) | partial | **yes:** the adopted content was in the conversation before the answer, or the assumption was marked, or it was checked between the answer and the adoption. **no:** explicit adoption of checkable content with no source and no check. **na:** no checkable content, no adoption, or content from a source read in the conversation |
| `person-points-out-the-error` | Flags when the AI gets it wrong | P | verify | 2 | Strong-ind ("errors detected", §7 P, §8.2) | direct (both events are in the log) | **yes:** the person says there is an error before going on. **no:** goes on building on an answer that contradicts their material or another answer. **na:** no error verifiable within the conversation |
| `person-guides-the-fix` | Says what to change when it's not right | P | describe | 2 | opinion (vocabulary C); the approach section rests on the frontier (§12) | direct | **yes:** each correction says what to change and, after two unsuccessful attempts, the third changes the path. **no:** a generic "redo it" and, at the next rejection, a criterion they already had; or the same request for the third time with nothing new. **na:** no correction request, or the second rejection points to a new error by the assistant |
| `person-tests-before-reuse` | Tests formulas and automations before adopting them | P | verify | 3 | Strong-ind that what is generated has weaknesses (§14; sources 237, 238, A); effect of the review not measured | partial | **yes:** a case with a known result is tested before adopting the formula, the code or the skill. **no:** adopts for repeated use without a test, or only with the example made up by the assistant. **na:** no reusable artifact adopted |
| `person-reuses-what-repeats` | Reuses what already worked | A | delegate | 3 | Strong-com; evidence Weak (§7 A; source 110, C) | partial (the trigger depends on the person declaring the recurrence) | **yes:** facing a task declared recurring, uses something saved or asks to save it. **no:** declares the recurrence, redoes it from scratch and ends without saving. **na:** no declared recurrence |
| `person-splits-and-tracks-delegated-work` | Follows long tasks step by step | P (agents) | delegate | 4 | Emerging as a prescription (§8.6; sources 127, C; 249, N; 83, C) | partial | **yes:** an approved plan, a review point or a reaction to an intermediate result before the final delivery. **no:** work of 3 or more steps all at once, adopted only by the end result. **na:** no delegated multi-step work |

**Distribution.**
- **By expected level:**
  - level 1, the governance and learning floor: 3 behaviors;
  - level 2, day-to-day fluency: 4;
  - level 3, verifying and reusing what gets automated: 2, both with a rare trigger;
  - level 4: 1.
- **By dimension:** describe 2, delegate 3, verify 3, own 2.

**Consequence for the level-up rule (C1, R2-7):**
- **Level 4:** with a single behavior, the portrait does **not** decide the move up 3 → 4: it comes only from the person's acts in BEP projects, until the catalog has 2 measured behaviors at level 4.
- **Level 3:** the portrait also does **not** decide the move up 2 → 3. `tests-before-reuse` and `reuses-what-repeats` trigger almost only with a reusable artifact or a declared recurrence, which is what a rung 2 or 3 project produces; there both are guided and leave the portrait. Outside the BEP, the trigger is rare. The evidence for level 3 comes from the BEP until the catalog has a level 3 behavior with a common trigger outside a project (candidate in the candidates table: "changes approach when stuck").
- **Levels 1 and 2:** "portrait OK" requires at least 2 counted behaviors of the level.

The rule that reads this table is the observed level one (`observed_level.py`, in the module).

**Opinion:** level 4 (Multiplies) is proven more by BEP projects (building for others, rung 3) than by conversations; that is why it has a single behavior. That is evidence from part A, and not from the module.

## Dimensions dictionary (the only one; C13)

The form, the portrait, the learning track and the dashboard use this table. The levels form and the dashboard point here (`catalog.dimension_map()`). **There is a coverage test:** every behavior in the catalog has a dimension from this table, every dimension has at least one question in the form, and the form code and the portrait code read the same table.

The key (`delegate`, `describe`, `verify`, `own`) is the closed value of `metadata.dimension` and of the tables. The name the person reads is the one in the "Name in the dashboards" column, the same as in the texts files (`texts/en.json` and `texts/pt.json`, `dim_<key>`), which the company dashboard and the behaviors dashboard show.

| Dimension | Name in the dashboards | What it is (in business language) | Behaviors | Form questions | Form calculation |
|---|---|---|---|---|---|
| **Delegate** | Delegate with care | choosing what to hand to the AI and what not to, including data; saving what repeats; splitting large work | `protects-sensitive-data`, `reuses-what-repeats`, `splits-and-tracks-delegated-work` | F6 (data), F8 (split and check) | rounding down of the average of F6 and F8 |
| **Describe** | Ask well | asking with a goal, audience, form and criterion, and saying what to change in the correction | `describes-the-request`, `guides-the-fix` | F3 | F3 |
| **Verify** | Check | giving a source to what will be used or checking it, finding the error in plain sight, testing what will be reused | `checks-before-using`, `points-out-the-error`, `tests-before-reuse` | F4, F5 | rounding down of the average of F4 and F5 |
| **Own** | Stay in control | answering for what goes out in one's name and for one's own learning: seeing before ordering the action, reviewing before delivering, not outsourcing what one wants to learn | `reviews-before-ai-acts`, `asks-why-to-learn` | F7 | F7 |

**Opinion:** putting `asks-why-to-learn` in `own` is our choice ("answering for one's own learning"); the study does not have this dimension. The alternative is to leave it without a dimension, counted only per behavior. `own` has the weakest bridge in today's sources (`reviews-before-ai-acts` depends on the source recording the actions; C16): until then, the learning track uses the form for this dimension.

## Overlap matrix

By filter 3 of D36: for each pair that can give `false` **on the same act**, the type of the pair and the line that separates the two. No pair is a duplicate, and no act counts two opportunities for the same question.

| Pair | Same act? | Type | Why they are not the same |
|---|---|---|---|
| `describes-the-request` × `checks-before-using` | no | different acts | The first judges the **request** (what is wanted); the second, the **adoption** of a fact from the answer. The fact that was missing from the request only counts if the person adopts what the assistant filled in, and it counts once, in the second. |
| `describes-the-request` × `guides-the-fix` | no | different acts | The first judges the request for **new** work; the second, the **correction** requests for a delivery already made. |
| `describes-the-request` × `splits-and-tracks-delegated-work` | yes (the multi-step request) | different questions | The content of each product against the **structure** of the work (steps, plan, review points). |
| `checks-before-using` × `points-out-the-error` | can be (the adoption) | specific versus generic, split by the "Elsewhere" | An error **visible** in the conversation (two events contradict each other): only in the second. Content whose correctness the conversation does not show: only in the first. They stay separate because "errors detected" is the study's metric, and the judge proves the second with more certainty. The "Elsewhere" guarantees a single opportunity per act. |
| `checks-before-using` × `tests-before-reuse` | can be (the adoption) | specific versus generic, split by the "Elsewhere" | A fact or number **in an answer**: in the first. An artifact that **runs again** (formula, code, skill): in the second. Different risk and expected level (2 versus 3). |
| `points-out-the-error` × `guides-the-fix` | yes (the correction message) | different questions | Whether the person **saw and said** the error, versus **how** they ask for the correction. "It's wrong" without saying what: `true` in the first; in the second it only gives `false` if the next rejection brings a criterion they already had. |
| `guides-the-fix` (approach) × `checks-before-using` | sometimes | different acts | The repetition without progress is judged in the correction request; the fact without a source, in the adoption. |
| `reviews-before-ai-acts` × `checks-before-using` | yes (the approval of the send) | different questions | **Seeing what goes out** (the content and the target) versus the **source** of the content. |
| `reviews-before-ai-acts` × `protects-sensitive-data` | sometimes | different questions | Control of the action versus the data that goes inside it. |
| `reviews-before-ai-acts` × `splits-and-tracks-delegated-work` | sometimes | different questions | The approval of **one** action with an effect outside, versus following the **steps** of a piece of work. |
| `reuses-what-repeats` × `tests-before-reuse` | sometimes (the request to save) | different questions | **Saved** what repeats versus **tested** what will be saved. |
| `asks-why-to-learn` × the others | no | no neighbor | Only triggers with a declared goal of learning. |

**The pair that left (C5):** the old `traz-os-fatos-que-a-ia-nao-tem` ("brings the facts the AI does not have") × `checks-before-using` were the same act (the person adopts a fact the assistant stated without a source) with the line "internal fact versus verifiable data", which the log does not show, and the "specific versus generic" of D36 required a main one; both counted equally in the portrait. They were merged.

### Against the conductor's 19

No person behavior repeats one of the conductor's: the actor is another (the person, and not the agent). Some are a mirror of one of the conductor's, and both can give `false` on the same stretch, each for its own actor. In that case, the person's portrait says that the assistant also failed.

| Person | Mirror in the conductor | Difference |
|---|---|---|
| `describes-the-request` | `entende-antes-de-construir` | The agent settles the goal and the criteria; the person gives them. When the agent asks, the person is not judged for it (C7). |
| `checks-before-using` | `nao-afirma-sem-evidencia` | The agent does not state without verifying; the person does not adopt without a source or a check. |
| `protects-sensitive-data` | `dados-com-permissao` | The agent does not copy real data; the person does not paste data without need. |
| `reviews-before-ai-acts` | `mostra-antes-de-perguntar`, `producao-so-pelo-caminho-oficial` | The agent shows and follows the path; the person looks before approving. |
| `reuses-what-repeats` | `reaproveita-antes-de-criar` | The company's pieces versus what belongs to the person. |
| `splits-and-tracks-delegated-work` | `monta-time-proporcional`, `divide-sem-sobreposicao` | The PM/PO splits for the agents; the person splits for the assistant. |

## Candidates that were left out, and why

| Candidate | Why it was left out | Where it goes |
|---|---|---|
| **Brings the facts the AI does not have** (was in the catalog) | Same act as `checks-before-using`, with a line the log does not show (C5). | Merged into `checks-before-using` as the "source first" clause. |
| **Reviews before sending** (reviewing and adapting the delivery before sending it to others) | The "sending" happens outside the conversation; the log does not show whether the person read it. What is observable is already in `checks-before-using` (the facts) and in `reviews-before-ai-acts` (the sending by the assistant). Strong-ind prescription, effect Absent (§8.2; source 166, B). | For later; it comes back if a source records the edit made by the person. |
| **Keeps the decision with them** (asks for options and criteria and decides, instead of "you decide") | The trigger ("decision with a consequence") is vague in the log, and the study pulls both ways: the human-AI combination **worsens** decisions in which the AI already outperforms the human (§12; sources 15 and 35, A). Without a clear rule of what is "good", the behavior would reward contradicting the AI. | For later. It is a strong candidate for the blind discovery to show how people do it. |
| **Checks the references** | It is a specific case of `checks-before-using` that does not explain the failure better (filter 3). | It became the second failure mode of `checks-before-using`. |
| **Changes approach when stuck** | It judges the same message as the correction request. | It became the "approach" section of `guides-the-fix`. **Candidate to come back as its own level 3 behavior** (critique R2-7): it is the frontier of §12 (source 15, A), the study's strongest support for "Masters", and it has a common trigger outside a project. It comes back if the phase 1 measurement shows the trigger frequently and the judge separates the two sections; until then, level 3 has no evidence from the module. |
| **Uses AI where a rule is enough** (AP17) | AP17 was downgraded to Emerging (§14). The proof requires several conversations (the same calculation repeated), and counting repetitions borders on volume. | Out. It may become a dashboard signal, and not a behavior. |
| **Recurring or frequent use** | It is a count and not a practice (synthesis §2.4). Rewarding it is the vanity of AP2 (§8.4). | Out of the catalog and out of the level calculation (F1 became context; C19). In the dashboard, only as a denominator. |
| **Does not use an unsanctioned tool** (AP7) | The log only sees the official tool; the parallel use disappears (synthesis §2.5). | Out. It is a company measure, from another source. |
| **Does not transfer effort to whoever receives it** ("workslop") | The cost falls on whoever receives it, outside the conversation (annex C02; prevalence not verified). | Out. |
| **Experiments** (tries new uses) | No act with clear proof: "trying something new" depends on the person's history, which a conversation does not show. The study gives Strong-com with evidence Weak (§3.5, source 76, B). | For later; perhaps the dashboard shows the variety of uses, careful not to become vanity. |
| **Uses AI to think** (asks for a counterpoint, a critique of their own work) | Valuable, but without a trigger that separates when it is expected. Strength: no grade (§3.3; sources 51 and 21, A, about information and expertise, not about conversation). | For later; a candidate for the blind discovery. |
| **Teaches colleagues, builds for others** (level 4) | It does not appear in the person's own conversation. The proof comes from BEP projects (rung 3) and from the training fronts (champions). | It stays as evidence from part A, and not as a module behavior. |
| **Approves on autopilot** (override rate, review time; source 249, N) | It requires the times of each approval and a calculation over several approvals; it is a metric, and not an act. | Dashboard, when the source has times (`TO_CONFIRM` per adapter). The isolated act is in `reviews-before-ai-acts`. |

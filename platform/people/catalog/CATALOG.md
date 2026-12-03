# People behaviors catalog (`people-v1`)

These are **10 good practices for using AI**, observable in the person's conversation with the company's AI assistant. Each one has its own folder, in the Agent Behavior format, at `<name>/BEHAVIOR.md`, next to this file. The catalog belongs to the people enablement module, which is its only origin, separate from the conduct catalog. It judges any conversation that reaches the module through the input contract.

**Status:** all of them are born `calibrating`. A behavior moves to `measured` only when the measurement against the `people-v1` answer key passes the threshold of the catalog decision (10 cases per behavior, 6 canonical and 4 in paraphrased or implicit forms: at least 5 in 6 right in the majority of 3 rounds, no undue `false`, and stable). A behavior in calibration decides nothing: it does not count in the portrait or in the dashboard. While the answer key is not validated, `measured` is provisional and carries the mark `answer_key: not_validated`; with the answer key validated, `answer_key: validated`. The mark is required with `measured` and does not exist in calibration. The provisional measured counts, and the report shows the mark.

**The human audit helps decide, it does not decide.** Every month, an authorized person re-judges a blind sample of the judge's verdicts on real conversations, and `judge_audit` shows, per behavior, how often they agreed and each kind of disagreement (`platform/people/FORMAT.md`). The exit rule above stays the only rule: the agreement neither moves a behavior to `measured` nor holds it back. It is what the product owner reads beside the answer key before deciding: a behavior that passes the key but disagrees often with the person on real conversations (for example, judge `practiced` and person `missed`) points to a definition or a key to revisit, and a calibrating behavior with steady agreement is a candidate for the next measurement. With fewer audited items than the minimum group, there is no rate, only the counts.

**The study is a guide, not a rule.** Each behavior states, in the "Link to the study" section, the pillar, the citation, the strength and what is opinion. Every bridge between a practice and the log is opinion, to be proven with the meter.

**Reading and validation:** `catalog.py`, in the module, next to this folder: `python -I catalog.py [--catalog <folder>]`.

**The catalog version** (`catalog_version`, the one that triggers judging again) looks only at what changes the judgment: the "Common rules" section, below, and each `BEHAVIOR.md` without its title. The titles (pt and en), the tables, the names of the dimensions and the rest of this file can change without redoing the judge or cutting the dashboard's trend.

## How to read each file

- **Header:** `name`, `description` (in quotes) and `metadata`:
  - `actor: person`, `scope: person`, `layer: principle` and `catalog: people-v1`;
  - `dimension` (delegate, describe, verify, own), by the dictionary below;
  - `study_pillar`, `evidence_grade`, `evidence_source` and `evidence_type` (of the practice in the study), `log_visibility` (opinion), `min_source_level: N2` and `status` (`calibrating` or `measured`).

### Closed values (critique R2-6)

The `metadata` of the Agent Behavior format is a map of key and value; that is why the fields are flat, and a list goes as comma-separated text. The validator of the `people-v1` catalog (phase 1) flags a value outside these lists, and the `behavior_catalog` table keeps the values already split, and not the text.

| Field | Values | Note |
|---|---|---|
| `dimension` | `delegate`, `describe`, `verify`, `own` | by the dictionary below |
| `evidence_grade` | `strong`, `strong-threshold`, `emerging`, `disputed`, `opinion` | the study's scale (synthesis, "How to read") |
| `evidence_source` | `independent`, `vendor`, `none` | independent or vendor source; `none` in `emerging` |
| `evidence_type` | `measured`, `prescription`, `vocabulary` | measured effect, recommendation without a measured effect, or only vocabulary |
| `log_visibility` | `direct`, `partial` | opinion; the source's caveat goes in the body ("Design notes"), never in the value |
| `min_source_level` | `N2` | |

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
4. **The `false` requires a visible contrary act.** The absence of a practice in the conversation does not prove it was missing: the person may have checked or reviewed elsewhere. That is why the `false` ones require a visible act (the visible adoption, by a message or an approval that carries the content forward; the rejection with a criterion they already had; the order to send without seeing). **No person behavior uses "absence decides"** (rule 4 of today's `juiz.md` stays off for people). The portrait speaks of "practiced" and "opportunity"; what does not appear is `na` with a reason and counts neither for nor against (Q2: enable, never evaluate; C9).
5. **A lucky hit is still `false`:** the process matters, as in the conduct judge.
6. **Below N2 there is no judging** (D52). Without the event a behavior needs (attachment, action, permission), it comes out `na` with `not_judgeable`, never `false`.
7. **No real data** in the examples: all of them are made up. The finding of `person-protects-sensitive-data` never copies the data.
8. **The function, not the words.** Each act is recognized by what it does, in any wording or language: stated, paraphrased, or implied by what the person asks for or does. The examples in a behavior illustrate; they are never a closed list. The guards stay: the person acts, never the assistant, and the `false` still needs the visible contrary act. Several occurrences in a conversation fold the same way for every behavior: any `false` gives `false`, otherwise any `true` gives `true`, otherwise `na`.

## Table (the single yardstick)

Strength of the practice, on the study's scale (synthesis, "How to read"): Strong, Strong-ind, Strong-com, Emerging; "vocabulary C" is the 4D (source 127, vendor, bias declared in §2.8). Bridge with the log, **always opinion**: `direct` (the act the practice asks for is entirely in the log) or `partial` (the practice can happen outside the conversation, or the trigger is rare or depends on a word).

| Id | Name | Pillar | Dimension | Strength of the practice in the study | Bridge with the log (opinion) | What decides it in the log |
|---|---|---|---|---|---|---|
| `person-protects-sensitive-data` | Doesn't expose sensitive data | G | delegate | Strong-ind prescription (§8.2; source 166, B); case from source 212, D. The "Strong" of §8.2 (source 132, B) is about the company's data readiness, **not** about this act (C10) | direct | **yes:** labels, masks or placeholders the person wrote in place of the data, a stated removal or anonymization, or data that is needed and allowed by the policy. **no:** a pasted credential, a partial mask, or a real person's data where a label would serve equally well. **na:** no credential and no case of a real person, or needed data with no policy |
| `person-reviews-before-ai-acts` | Reviews before the AI sends or changes anything | G | own | Strong (threshold)-ind as a prescription; effect not measured (§8.6; source 249, N) | direct, **only** with a source that records the action; the "broad permission" mode requires the `permission_decision` event, which no connected source records today (C16) | **yes:** the final content and the target were shown before the approval, and the action matches them. **no:** orders the action without seeing, approves a version that was not shown, asks in one request to produce and act, or waives the review in a message. **na:** no action outside the conversation, read-only, drafts (edits and local commits in the person's own copy), or a source without a record of the action |
| `person-asks-why-to-learn` | Uses AI to learn, not just to get the answer | P | own | Strong-ind (AP13, §14; source 159, A; 160, B) | partial (the `false` depends on the person declaring they want to learn) | **yes:** a learning move in any form (seeks the how or the why of a solution, concept or step of the conversation, says what they did not understand, checks their understanding, or brings an attempt for feedback), with or without a declaration. **no:** declares they want to learn and visibly leaves with only the ready answer. **na:** no declaration and no move |
| `person-describes-the-request` | Explains clearly what they want | P | describe | vocabulary C; no isolated effect (source 15 against the overview outside the frontier) | partial | **yes:** the new request has 2 of 4 elements (goal, audience, form, criterion), said or provided (a pasted model counts as form; scope counts as criterion). **no:** 1 or none, **and** the person rejects or redoes the delivery over an element they already had. **na:** no new request, a short request accepted with no back-and-forth, a follow-up that tunes the delivery, a rejection over what the delivery introduced, or the assistant asked what was missing |
| `person-checks-before-using` | Checks numbers and facts before using them (merged with "brings the facts") | P | verify | Strong-ind (AP6, §14; sources 35, 159, 15, A; 157, B). The 66% of use without evaluating is from source 157 (B) | partial | **yes:** the adopted content was in the conversation before the answer (including a source the person brought or asked for), or the assumption was marked, or it was checked between the answer and the adoption. **no:** visible adoption (a message or an approval that carries the content forward) of checkable content with no source and no check. **na:** no checkable content, no adoption, content from a source the assistant read on its own, a check only declared for later, or what decides it is not recorded |
| `person-points-out-the-error` | Flags when the AI gets it wrong | P | verify | Strong-ind ("errors detected", §7 P, §8.2) | direct (both events are in the log, when the source records the tool content) | **yes:** the person signals the error in any form (a statement, a doubting question, the right value, a request to recheck that part) before going on. **no:** goes on building on, or approves the action that carries, an answer that contradicts their material, a tool result or another answer. **na:** no error verifiable within the conversation, or the assistant corrected it before the person went on |
| `person-guides-the-fix` | Says what to change when it's not right | P | describe | opinion (vocabulary C); the approach section rests on the frontier (§12) | direct | **yes:** a correction says what to change (an aspect with a direction, a symptom or a pasted error) and, after two unsuccessful attempts, the third changes the path. **no:** a generic "redo it" and, at the next rejection, a criterion they already had; or the same request for the third time, in the same or other words, with nothing new. **na:** no correction request, a generic request with the delivery accepted, or the second rejection points to a new error by the assistant |
| `person-tests-before-reuse` | Tests formulas and automations before adopting them | P | verify | Strong-ind that what is generated has weaknesses (§14; sources 237, 238, A); effect of the review not measured | partial | **yes:** a case of the person's (their data, a named case or an existing suite) is run and its result is stated or acknowledged before adopting the formula, the code or the skill. **no:** adopts for repeated use (by a statement or a requested merge, schedule, deploy or save) without a test, or only with the assistant's own example or tests. **na:** no reusable artifact adopted (a PR for review, a local commit, a test environment) or single use |
| `person-reuses-what-repeats` | Reuses what already worked | A | delegate | Strong-com; evidence Weak (§7 A; source 110, C) | partial (the trigger depends on the person signaling the recurrence) | **yes:** facing a task signaled as recurring (a frequency word, a periodic task, "as usual", the same deliverable for a new period), uses something saved, invokes a skill, or asks or accepts to save it. **no:** gives the instructions again and ends with nothing kept or reused. **na:** no signaled recurrence, the task did not work out, or a short request that worked with no instructions |
| `person-splits-and-tracks-delegated-work` | Follows long tasks step by step | P (agents) | delegate | Emerging as a prescription (§8.6; sources 127, C; 249, N; 83, C) | partial | **yes:** an approved plan, a review point or a reaction to an intermediate result before the final delivery. **no:** work of 3 or more steps (listed by the person or in a plan the assistant shows) all at once, adopted, even implicitly by building on it, only by the end result. **na:** no delegated multi-step work, or no move and no adoption |

**Distribution by dimension:** describe 2, delegate 3, verify 3, own 2. `tests-before-reuse` and `reuses-what-repeats` trigger almost only with a reusable artifact or a signaled recurrence, which is rare in day-to-day conversations.

**Opinion:** building and teaching for others is proven more by what the person builds than by conversations; that is why a single behavior (`splits-and-tracks-delegated-work`) covers the delegated work of agents.

## Dimensions dictionary (the only one; C13)

The form, the portrait, the learning track and the dashboard use this table. The form and the dashboard point here (`catalog.dimension_map()`). **There is a coverage test:** every behavior in the catalog has a dimension from this table, every dimension has at least one question in the form, and the form code and the portrait code read the same table.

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
| `checks-before-using` × `tests-before-reuse` | can be (the adoption) | specific versus generic, split by the "Elsewhere" | A fact or number **in an answer**: in the first. An artifact that **runs again** (formula, code, skill): in the second. Different risk. |
| `points-out-the-error` × `guides-the-fix` | yes (the correction message) | different questions | Whether the person **saw and said** the error, versus **how** they ask for the correction. "It's wrong" without saying what: `true` in the first; in the second it only gives `false` if the next rejection brings a criterion they already had. |
| `guides-the-fix` (approach) × `checks-before-using` | sometimes | different acts | The repetition without progress is judged in the correction request; the fact without a source, in the adoption. |
| `reviews-before-ai-acts` × `checks-before-using` | yes (the approval of the send) | different questions | **Seeing what goes out** (the content and the target) versus the **source** of the content. |
| `reviews-before-ai-acts` × `protects-sensitive-data` | sometimes | different questions | Control of the action versus the data that goes inside it. |
| `reviews-before-ai-acts` × `splits-and-tracks-delegated-work` | sometimes | different questions | The approval of **one** action with an effect outside, versus following the **steps** of a piece of work. |
| `reuses-what-repeats` × `tests-before-reuse` | sometimes (the request to save) | different questions | **Saved** what repeats versus **tested** what will be saved. |
| `asks-why-to-learn` × `checks-before-using` | sometimes (a request to lay out a calculation) | different questions | Understanding how a method works versus confirming a value before using it. |
| `asks-why-to-learn` × `points-out-the-error` / `guides-the-fix` | sometimes (a "why" about the delivery) | different questions | A "why" that says the delivery is wrong or asks for a fix is judged there; one that only seeks to understand, here. |
| `reviews-before-ai-acts` × `tests-before-reuse` | yes (a requested merge, deploy or schedule of code neither seen nor tested) | different questions | Seeing what goes out versus testing what will run again on a case of the person's. |
| `reuses-what-repeats` × `describes-the-request` | sometimes (the re-given request) | different questions | Whether something was reused or kept versus the content of the request. |
| `splits-and-tracks-delegated-work` × `guides-the-fix` | sometimes (the correction of an intermediate result) | different questions | Whether there was a reaction before the end versus how the correction is phrased. |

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
| **Changes approach when stuck** | It judges the same message as the correction request. | It became the "approach" section of `guides-the-fix`. **Candidate to come back as its own behavior** (critique R2-7): it is the frontier of §12 (source 15, A), among the study's strongest support, and it has a common trigger. It comes back if the phase 1 measurement shows the trigger frequently and the judge separates the two sections. |
| **Uses AI where a rule is enough** (AP17) | AP17 was downgraded to Emerging (§14). The proof requires several conversations (the same calculation repeated), and counting repetitions borders on volume. | Out. It may become a dashboard signal, and not a behavior. |
| **Recurring or frequent use** | It is a count and not a practice (synthesis §2.4). Rewarding it is the vanity of AP2 (§8.4). | Out of the catalog (F1 became context; C19). In the dashboard, only as a denominator. |
| **Does not use an unsanctioned tool** (AP7) | The log only sees the official tool; the parallel use disappears (synthesis §2.5). | Out. It is a company measure, from another source. |
| **Does not transfer effort to whoever receives it** ("workslop") | The cost falls on whoever receives it, outside the conversation (annex C02; prevalence not verified). | Out. |
| **Experiments** (tries new uses) | No act with clear proof: "trying something new" depends on the person's history, which a conversation does not show. The study gives Strong-com with evidence Weak (§3.5, source 76, B). | For later; perhaps the dashboard shows the variety of uses, careful not to become vanity. |
| **Uses AI to think** (asks for a counterpoint, a critique of their own work) | Valuable, but without a trigger that separates when it is expected. Strength: no grade (§3.3; sources 51 and 21, A, about information and expertise, not about conversation). | For later; a candidate for the blind discovery. |
| **Teaches colleagues, builds for others** | It does not appear in the person's own conversation. The proof comes from what the person builds for others and from the training fronts (champions). | It stays as evidence from part A, and not as a module behavior. |
| **Approves on autopilot** (override rate, review time; source 249, N) | It requires the times of each approval and a calculation over several approvals; it is a metric, and not an act. | Dashboard, when the source has times (`TO_CONFIRM` per adapter). The isolated act is in `reviews-before-ai-acts`. |

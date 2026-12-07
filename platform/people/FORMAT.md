# The contracts of the people enablement module

The shared contract of the converter, the mask, the people judge, the company aggregates, the job and the report. Whoever produces a conversation, a judgment or a row for the job delivers **this** format; whoever reads, reads only this one. Changing a name here means changing every workstream. The check in code is in `contract.py`.

Fields may be added; none of the minimum ones may be removed. In every file: JSON Lines, UTF-8, LF line endings.

## `conversation/2`: a conversation

The superset of `conversation/1` (the conduct judge's contract, in `meter/FORMAT.md`). Everything that holds there holds here too: the event types, `shown`, "thinking is never speech", `truncated`, `missing`, `gaps`, `source_level` and the redaction mark. The conduct judge stays on `conversation/1`. The `contract.convert_1_to_2` converter loses no event.

### Header (line 1)

| Field | What it is |
|---|---|
| `schema` | `"conversation/2"` |
| `type` | `"header"` |
| `key` | the D53 key, as in `conversation/1`. `surface` is an open list: those of the assistant profile (by default, `code`, `cowork`, `chat`, `api`; "The profiles", below), plus `other` (and `synthetic` only in tests) |
| `person_id` | the pseudonym, with 64 hexadecimal characters (`contract.person_id`), or null when the caller does not compute a pseudonym |
| `consent_ref` | optional and ignored: the module has no consent acceptance. A caller may send its own; when it comes, only the format is checked (`R<n>-YYYY-MM-DD`, `T<n>-YYYY-MM-DD` or `sintetico`), and nothing goes to the tables |
| `source` | `{type, adapter, adapter_version}`. The `type` is `telemetry`, `ready_conversation`, `ready_verdicts` or `synthetic`. The tool name only appears in `adapter` |
| `mask` | `{version, applied, types, counts}`. `applied: false` until it goes through `mask.py`. `counts` only has numbers per type (`credential`, `long_id`, `email`, `user`, `user_path`, `document`, `long_number`, `name`; version `14`, with the markers `[person-N]`, `[credential]`, `[long-id]`, `[email]`, `[user]`, `[document]`, `[number]`; the mask reads conversations in English and in Portuguese, and keeps a placeholder the person wrote in place of a secret, such as `password=****`, but never the user of a connection URL, which goes whole with its password; a secret-looking value after its label with only a space, or after a short phrase on the same line, such as "the password is below: X", is masked too, while a word that only describes the secret, such as `password: required`, stays; a label inside a placeholder, an identifier, a URL or code, such as `<SECRET>` or `$APP_MASTER_KEY`, a test result such as `PASS`, prose about a credential, such as "if a credential is pasted", and a value that is already a marker, a known name or a long id do not become `[credential]`; nor do a command-line flag such as `--saida1`, a document id of capital words and numbers such as `DOC_2026_0042`, or a value that belongs to a new clause, as in "the token is new and the bucket is x-2026") |
| `language` | `pt`, `en` or `other`, detected by code in the person's messages (`contract.detect_language`). A header that arrives without it (null or missing) gets it the same way before the judge reads the conversation (`contract.with_language`) |
| `subagents`, `missing`, `gaps`, `warnings` | the same as in `conversation/1` |

The `origin` from `conversation/1` is removed; the origin reader moves to `source.adapter`.

**The check after the mask** (7a feedback on 1b, M2). A real conversation is only read after passing
two barriers:
1. the mask (`mask.mask_conversation`);
2. the check (`mask.check(content, forbidden)`). It searches the whole result for a local list of
   values that must not remain, ignoring case and accents and also inside identifiers, and returns **only the
   count**.

With any leftover, the caller (`run.py select`, from 1d) **stops, writes nothing and prints only the count**, without
the value or the session.

The list is a JSON with the keys `names`, `users`, `emails` and `organizations`, each a list of strings. It stays
outside git. The tests use a fictitious list. Without the list, the real conversation is not read.

In the Installation, the list is the `mask.local_list` of the configuration. The real verification of the
`configure` skill reads it from the configurer's machine; the job reads its copy in a volume (`--local-list`,
`sources/config.read_local_list`). In both, the `names` go to the mask and the whole list to the collection check
(`config['names']` and `config['forbidden']`): a conversation with a leftover stays out and is counted in `mask_leftovers`. The
real verification also checks the person's identities (the full e-mail, the part before the at sign and the other ones).

The mask also goes over the `tool`, `name` and `agent` fields (a common name comes back unchanged), and replaces
a `source.uuid` that is not a UUID (in telemetry, the reference to the source file, `<path>:<line>`, which may have the
e-mail in the folder) with `ref-<n>`, one number per conversation.

**The same `names` go to the mask** (`Mask(names)` and `mask_conversation(lines, names)`). It replaces the full name and
each part of it on its own ("Carla", or "Mendes", from "Carla Mendes"), with the same `[person-N]`. The check searches for each
part with 3 letters or more, as a word; with 4 or more, also inside other words. Users, e-mails and
organizations are compared without separators (round 2 of 7a, R2-1).

### Events

The same types and fields as `conversation/1`, with three changes:
- **`agent`:** the main agent is `assistant` in both contracts (`conversation/1` and `/2`), and the subagent types stay as they are;
- **the new event `permission_decision`:** `{tool, decision, tool_use_id}`, with `decision` equal to `accepted`, `rejected` or `automatic`. No source provides it today: without it, the failure mode that asks for approval comes out `na` (`not_judgeable`);
- **`person_message.attachments`:** a list of `{type, count}`, with type `document`, `image`, `spreadsheet` or `other`. It never carries the content or the file name.

## `person-judgment/1`: the JSON of a judge on a dossier

It stays only in the judge's local folder. It never goes to git, a table or the registry.

- **Header:**
  - `schema`: `"person-judgment/1"`;
  - `conversation`: the local id of the conversation;
  - `dimension`: `delegate`, `describe`, `verify`, `own` or `all`;
  - `reading`: `first` or `second`;
  - `catalog_version` and `judge_version`;
  - `judgments`: the list of items, one per behavior of the dossier, no more and no fewer.
- **Items:** only `behavior`, `finding` and `occurrences` (at least one; in `na`, where the judgment stopped). Each occurrence carries only:
  - `responsible: "person"`;
  - `verdict`: `true`, `false` or `na`;
  - `ref`: the event id;
  - `act_ref`: the event of the person's act (their message, the answer to a widget or the permission decision), required in `false`, and it is the first quote;
  - `clause`: the literal text of the catalog, required in `false`, with 20 characters or more, from within an item of "Failure modes" or "Limits" (quotes, dashes and bold do not count);
  - `na_reason`: `out_of_scope`, `no_trigger`, `gap` or `not_judgeable`, required in `na` and forbidden outside it;
  - `quotes`: `[{ref, literal_excerpt}]`, each excerpt with up to 200 characters and from within the text of the `ref` event.

Validation is done by `people_judge.validate_file`. The error says where the problem is (the behavior, the occurrence, the event and the line), never the text.

## `person-consolidated/1`: what the job loads

JSON Lines, one line per item, with two types. It comes out of `run.py export` (or `sources/synthetic.py`) and carries only numbers, codes and pseudonyms. **`contract.validate_consolidated` rejects:**
- every key outside the list. This catches `text`, `finding`, `literal_excerpt`, `excerpt`, `clause` as text, `quotes`, `name`, `identifier`, `email`, `session` and `content`;
- every value outside the format. Each code has its own format, and none accepts the UUID of a session, a user name
  or a nickname (7a feedback on 1b).

**Row `type: conversation`**. Every field is required, except those marked "optional".

| Field | Format |
|---|---|
| `schema` | `"person-consolidated/1"` |
| `conversation_id` | 64 hexadecimal characters: the HMAC of `conversation:<session id>` with the salt (`contract.conversation_id`; the one for `person_id` is of `person:<identifier>`) |
| `person_id` | 64 hexadecimal characters |
| `consent_ref` | optional and ignored (the module has no consent acceptance): null or, when a caller sends its own, `R<n>-YYYY-MM-DD`, `T<n>-YYYY-MM-DD` or `sintetico`. It never goes to the tables. The `person` table carries what comes from the roster (`team_id`, `observed_since`, `roster_origin`) |
| `surface` | the list from `conversation/2` |
| `source_type` | the list from `conversation/2` |
| `adapter` | a `NAME` from `sources/` (`contract.ADAPTERS`: `file`, `synthetic`, `telemetry`), or null (optional) |
| `events` | integer |
| `triggered_dimensions` | list without repetition of `delegate`, `describe`, `verify`, `own` |
| `judged_at` | UTC date and time, `YYYY-MM-DDTHH:MM:SSZ` |
| `day` | `YYYY-MM-DD`, the day of the conversation (the windows of the portrait and of the company aggregates come from here) |
| `catalog_version` | 12 hexadecimal characters (`catalog.catalog_version`) |
| `judge_version` | `<prefix>-<version>`, with the prefix from `contract.JUDGE_VERSION_PREFIXES` (`synthetic`, `people`) and the numeric version (`people-2.1`). 1d sets the engine's |
| `judges` | `1` or `4` |
| `status` | `judged`, `unreliable`, `error` |
| `source_level` | `N0` to `N3` (optional) |
| `language` | `pt`, `en`, `other` (optional) |

**Row `type: occurrence`**. The key is (`conversation_id`, `behavior`, `n`).

| Field | Format |
|---|---|
| `schema`, `conversation_id`, `person_id` | as in the conversation; the conversation must be in the same file, with the same `person_id` |
| `behavior` | `person-...` |
| `dimension` | the behavior's |
| `n` | the number of the behavior's occurrence in the conversation, from 1 up |
| `verdict` | `true`, `false`, `na` |
| `na_reason` | only in `na`, and required there: `out_of_scope`, `no_trigger`, `gap`, `not_judgeable`, `disagreement` (the `na` that the second reading generates when it disagrees with the first; the judge does not write it in `person-judgment/1`, the consolidation adds it) |
| `clause_id` | required in `false`: the section and the number of the failure mode (`failure-modes:2`), never the text |
| `ref` | the event id (`E0012`) |
| `confirmed` | boolean. The job only writes the confirmed occurrence to `person_behavior_observation` |
| `judged_by` | `rule` or `model` (optional) |
| `evidence` | D117 (optional): the first literal quote of the occurrence that supports the verdict (in `false`, the person's act), up to 200 characters, from the already masked conversation. Null, or absent, in the `na` that the code marks. It comes out of `run.export`, which rereads it from `judgment.json`; `result.json` does not keep it |
| `rationale` | D117 (optional): the `finding` of the behavior's judgment, up to 1000 characters; in the `na` that the code marks, the fixed reason. The job masks both texts again and removes whatever has a forbidden term |

**Each load source replaces what it brought before** (C1 of 7a): `judged_conversation` keeps the source (`load_source`), and a conversation that no longer comes in the input leaves `judged_conversation` and `person_behavior_observation`; the company tables are recomputed without it at the same load. A person with no judged conversation leaves `person`. Removing a conversation or a person means sending the input without it. In the load, a repeated conversation is removed entirely (both lines, `repeated_conversation`), and an occurrence whose (behavior, dimension) pair is not in the catalog is rejected (`behavior_not_in_catalog`).

**The load sources** (`load_source`): `synthetic` and `input` replace; `manual` (the consolidated file the session exported) and `judge` (phase 4: what the sessionless judge judged in the load itself, with `model.mode: api`) are incremental, and a version pair already loaded does not come back. The row from the `judge` source is the same `person-consolidated/1` as the session export (`model_judge.rows_from_folder`), with `judged_at` at the load time.

## `person-portrait/1`: a person's portrait

What the person sees of themselves, with no aggregate and no comparison with colleagues. In phase 1, the report writes it outside git.

- **Header:**
  - `schema`: `"person-portrait/1"`;
  - `window`: `{start, end}`, with 90 days by default;
  - `catalog_version`.
- **`behaviors`:** one item per behavior, with:
  - `behavior`, `dimension` and `measurement_status` (`measured` or `calibrating`), plus the gold set mark (`answer_key`) when it exists;
  - `triggered_conversations`, `practiced` and `missed`;
  - `rate`: practiced / (practiced + missed opportunity). It only exists for a `measured` behavior: a behavior in calibration shows the counts with the label "in calibration: decides nothing";
  - `misses`: `[{clause_id, day, surface, ref}]`, never the excerpt.
- **`dimensions`:** the same `rate`, summed by the catalog's dimensions.
- **`coverage`:** how many `conversations` entered, from which `sources`, and how many were left out as `unreliable`.
- **`accesses`:** `[{accessed_at, reader_role, reason, request_ref, tables_read}]`, without the identifier of who read it. It stays empty until the Platform.

**The portrait never carries:** name, `person_id`, excerpt, finding or aggregate.

## The discovery occurrence (`new_behavior_observation`, D118)

The row of each blind discovery candidate in a conversation. It is individual, like `judged_conversation`. Since D118 (a product decision, following D117), it carries three more columns:

| Column | What it is |
|---|---|
| `team_id_at_time` | the person's team on the day of the conversation: the one from `judged_conversation`; without it (a conversation only from the signal), the one from `person` at consolidation. Null without a team |
| `evidence` | the excerpt that supports the pattern: the first quote from the observer or the skeptic, checked against the event, from the already masked text, up to 200 characters (`discovery.MAX_EVIDENCE`, the cap of `person_behavior_observation`) |
| `rationale` | the short reason for the pattern (`why`), from the observer or the skeptic, up to 1000 characters |

**The rules for both texts are those of D117:**
- the consolidation (`discovery.discovery_texts`) passes them again through the mask and the forbidden terms, on the full text, and only then cuts them at the caps; text with a term comes out null;
- both come out null in the critical risk pattern (S2). The critical one is the worst among the candidate's type, the variation's and that of the target new behavior;
- they expire with `retention.texts_days` (180 by default), counted from the `day`. The row stays, and the deletion removes it entirely;
- access is restricted, like that of `person_behavior_observation` (the admin guide says how).

**The individual texts switch** (`individual_texts` in the job configuration; phase 5, decision 4 of the repository prompt): it applies to both tables with text (`people_tables.TABLES_WITH_TEXT`).
- **on** (`true`, the default of this repository): `evidence` and `rationale` go in, following the rules above;
- **off** (`false`, the Installation that promises only summed numbers): both come out null before any computation, in `person_behavior_observation` and in `new_behavior_observation`, and what was already written becomes null in the run (`clear_texts` with `ALL_TEXTS`). The row stays, with the codes. The summary only carries the counts (`texts.disabled`, `disabled_texts`).

The output language is the `language` key (`pt`, the default, or `en`). The output texts that the code builds live in `texts/<language>.json` (`texts.py`), `pt.json` and `en.json` with the same keys; a key missing in `en` falls back to `pt`. The code's fixed reason in `rationale` (`judge.code_rationale.*`) follows the language.

**The whole conversation never goes into the tables.** A table from the previous version, without the three columns, makes the job fail without deleting. Recreating it is the admin's decision.

**The candidate draft** (phase 5, decision 7 of the repository prompt): it is not a column of any table. The observer writes each pattern as a `BEHAVIOR.md` with `status: candidate`, from the empty template (`agents/behavior-template.md`), and the draft lives only in the restricted storage: in the discovery state (`new_behaviors.<id>.draft`, the consolidated new behavior, and `variations.<id>.draft`) and in `<restricted>/discovery/candidates/<new_behavior_id>/BEHAVIOR.md`, with the variations found at the end. The format is the validator's candidate mode (`validate_behaviors.py --candidate`, `catalog.candidate_errors`): the catalog skeleton, with `TO_CONFIRM` accepted, and nothing outside it: at the top of the frontmatter, only `name`, `description` and `metadata`; in the body, only the title and the skeleton headings (the agents' draft does not bring the catalog sections or the variations section, which the skill and the code write). The mask, the forbidden terms and the copy apply to all free text in the draft (`discovery.draft_texts`): every text value of the frontmatter outside the closed lists and each line of the body, including the heading lines. A draft out of format does not go in and counts in `rejected_by_format` (in the round summary); a consolidated draft that the classifier returns and does not pass counts in `drafts_consolidated_rejected`, and the new behavior keeps what it had. A pattern in the previous format (the paraphrase fields) is written into the template by the code.

**The synthetic discovery** (`synthetic_discovery.py`) fills these rows, for the demonstration, with fictitious patterns, variations, excerpts and rationales, chosen by hash. The job runs it with `--synthetic S:P[:M]` only in a destination without real discovery, without restricted storage **and** without a roster. Never with the roster closed. With `M` (from 1 to 12), the window is `M` whole months, up to 2026-11-30. Without `M`, the synthetic rows are the ones from before.

## The variations and their count (`new_behavior_variation`, D122)

What the enablement team reads about each variation of a published new behavior, together with `new_behavior`: its description and how many times it appeared, with no person, area, team, conversation or `event_ref`. A single table holds both, with the description repeated in each row of the variation. The count comes from `new_behavior_observation`, which keeps the variation in `variation_id` (the `new_behavior_id` for the original, the variation id for a merged variation). It is recalculated at each publication (`discovery.publish`, through `count_variations`), except for the frozen months (below). Phase 7 ("clear and delay"): the deletion immediately removes the occurrences of whoever requested it, but does not republish; their variation leaves the count at the next consolidation, and the table history is cleared on the deletion and on every load.

| Column | What it is |
|---|---|
| `new_behavior_id`, `variation_id` | the new behavior and the variation: the `new_behavior_id` itself for the original, the variation id for a merged variation |
| `slice`, `month` | `month`: the month (its first day); `window`: the total of everything the discovery keeps (all stored occurrences, not 90 days), with `month` equal to the new behavior's `last_month`. **The total row is distinguished by `slice`**, never by `month` |
| `relation` | `original`, `duplicate` (the same act with another side or another risk), `variation` or `catalog` (a variation of a catalog behavior) |
| `title`, `description`, `side`, `risk_type` | the paraphrase of the variation, the side (`good` or `risky`) and the risk type; also visible in the suppressed row, as before (D108) |
| `first_month` | the month in which the variation appeared; null for the original (the new behavior's is in `new_behavior`) and with fewer than *k* distinct people, from all origins |
| `fit_reason`, `discovery_version` | only for a variation of a catalog behavior, the reason for the fit; the version of what the classifier read |
| `sampled_occurrences` | the sampled conversations in which the variation appeared (E3). A conversation with two variations counts in both |
| `pct_of_new_behavior` | only in the window: the variation's share of the new behavior's `sampled_occurrences`, in whole percentage points |
| `distinct_people` | people from all origins, in the `new_behavior` band |
| `suppressed`, `suppression_reason` | a hidden cell is published without the three numbers, and the published reason is always `protection` |

**The universe:** only a `visible` or `catalog_variation` new behavior with 3 people or more. An alert, a retained new behavior and a promoted one below 3 have no rows (nor the variations of a promoted one below 3). A critical variation of a catalog behavior, which only comes out as an alert, never has a row and was removed from every count of the new behavior (phase 7). A variation with no occurrence has no row.

**Suppression is on write** (`k` = `discovery.k_variations`, default 3; it can only be made stricter):
- a cell with fewer than *k* distinct sampled people has no number;
- the complementary one, with the aggregates rule (`aggregates._complement`: the hidden ones add up to *k* distinct people and are at least two), repeated until nothing changes: among the variations of each side (`side`), because `new_behavior` publishes the new behavior's good and risky occurrences, which are the sums of the variations of each side; among the variations of the new behavior, whose sum is the new behavior; and among the months of a variation, with the window as the total;
- a variation with a hidden window has no open-month row: its window may already be public, and the months would split it.

**Closed months freeze:** the month row of a month closed for more than `month_freeze_days` days (the job's key, read by `discovery.frozen_since`, counted from the end of the month to the load day) is not recalculated; it is published with the count the table already had, neither with new data nor after a deletion, and only the description is refreshed. In the complementary suppression among months, a visible frozen one is not hidden along with the others and a hidden frozen one counts as hidden. The window and the open month continue to be recalculated.

The test (`tests/test_discovery_variation_counts.py`) proves, by exact algebra, that no combination of the published rows with what `new_behavior` publishes pins down a hidden cell that it alone did not already pin down.

## The company tables (`company_behavior_practice`, `company_coverage`)

What the company reads, with no person: `aggregates.compute`, written by the job at each load for **every month that has a judged conversation** and every month the tables already have (`job.months_to_publish`). Each load recomputes all of them from the individual tables and replaces those months' rows, so the same tables give the same rows and a deletion leaves every month at once.

Two Installation keys, in the job configuration (and in the `configure` skill's configuration):
- **`aggregate_window_days`**: the window of each month, in days, ending on the month's last day. An integer from 1 up; 90 by default;
- **`min_group_size`**: the minimum group, `k`, for any company number. An integer from 3 up; 3 by default. An Installation may raise it, never lower it.

**`company_behavior_practice`**, one row per month, group (`company`, a team or `other_teams`) and item (a behavior, or a dimension with its `measured` behaviors):

| Column | What it is |
|---|---|
| `people_observed` | people with at least one judged conversation of the item in the window, as a band (`<k`, `k-9`, `10-19`, then the number) |
| `conversations_judged` | the conversation × behavior pairs judged in the window. In a behavior item each pair is one conversation |
| `conversations_with_situation` | the pairs in which the situation appeared: `conversations_practiced + conversations_missed` |
| `conversations_practiced`, `conversations_missed` | the pairs whose folded verdict is practiced, or missed |
| `practice_rate` | practiced / (practiced + missed), per conversation, in whole percentage points |
| `situation_rate` | with the situation / judged, in whole percentage points |
| `practice_frequency` | practiced / judged, in whole percentage points: how often the practice shows up. The main measure: `practice_rate` sits near 100% for most behaviors, because a miss needs a visible contrary act. Null like the other rates: in a suppressed or calibrating cell, and with a zero denominator. With no conversation with the situation it is 0, where `practice_rate` is null |
| `na_no_situation` | pairs with no situation (`no_trigger`, `out_of_scope`) |
| `na_not_judgeable` | pairs the judge could not read (`not_judgeable`, `gap`) |
| `na_judge_unsure` | pairs where the two readings disagreed (`disagreement`) |
| `eligible_people` | people with the situation in 3 or more conversations of the item, as a band. In a dimension a conversation counts once, however many of its behaviors had the situation in it |
| `practicing_people` | eligible people who practiced in 2/3 or more of those conversations, as a band. In a dimension, a conversation with some behavior missed counts as missed |
| `people_practice_rate` | practicing / eligible, in whole percentage points |
| `people_rate_suppressed` | true when the three per-person columns are null (fewer than `k` eligible, or hidden so that a hidden team does not come out by difference) |

**The fold, per conversation × behavior:** the occurrences of one behavior in one conversation become one verdict. With some `missed`, missed; otherwise, with some `practiced`, practiced; otherwise `na`, in the first category that applies: no situation, then not judgeable, then judge unsure. So `conversations_practiced + conversations_missed + the three na = conversations_judged`.

**Suppression:** with fewer than `k` people observed, the row has no number (`suppressed`, reason `protection`); a behavior in calibration has no number either (reason `calibrating`). The complementary suppression hides the smallest visible teams along with a hidden one, so that no hidden cell comes out of the company total by difference. The counts of a dimension are also the sum of those of its measured behaviors, so in each group the same rule runs between a dimension and its behaviors (the hidden ones add up to `k` distinct people and are at least two; a behavior nobody in the group was observed in is left out, as it adds nothing). Both rules repeat until nothing changes, so no hidden cell comes out of a sum or a difference of the published rows, in either direction.

## The human audit of the judge (`judge_audit`, `audit.py`)

Every month, an authorized person re-judges a blind sample of the judge's verdicts; the agreement goes to `judge_audit`. It runs in each load that has the restricted storage, and only with `individual_texts` on.

One Installation key: **`audit_sample_size`**, the items of each month's sample. An integer from 0 up; 50 by default. With 0, no new sample is drawn; answers already given keep being compared, and retention and deletion keep applying.

**The sample**, `<restricted>/audit/<YYYY-MM>/sample.json` (`judge-audit-sample/1`), is written once per month, after the month ended and `month_freeze_days` passed, from the month's `person_behavior_observation` rows (by the conversation's `day`) that still have their excerpt. The draw is deterministic, with no clock and no random generator: each row's `item` is the first 16 hex digits of the SHA-256 of `judge-audit|<YYYY-MM>|<conversation_id>|<behavior>|<n>` (never the salt), and the draw gives every behavior the same share (one behavior in turn) and, inside each behavior, takes one verdict in turn, the lowest `item` first, until `audit_sample_size`; the turns follow a hash of the month and the names, not the alphabet. So how many items a behavior gets does not tell how many verdicts it has. Next to the sample, `key.json` keeps, per item, a hash of the verdict at the draw (`audit.fingerprint`); the job reads it, the auditor never receives it. The file has `format`, `month` (the month's last day), `language`, `removed` and `items`, in `item` order; each item has only:

| Field | What it is |
|---|---|
| `item` | the opaque id |
| `behavior`, `title`, `definition` | the behavior's name, its title in the Installation's language and its description, from the catalog |
| `excerpt` | the masked excerpt (`evidence`) |

Never the judge's verdict, its reason, the `na` reason, the person, the team, the day or the conversation. On each load the sample follows the tables: an item whose row left them (deletion) or whose verdict changed under the same key (re-judgment, checked against `key.json`) leaves the file and its id goes to `removed`; an item whose row lost its excerpt (`retention.texts_days`) loses it too.

**The answers**, `<restricted>/audit/<YYYY-MM>/answers.json`: one JSON object in UTF-8 (with or without the byte-order mark), `{"<item>": "practiced" | "missed" | "na"}`; not every item needs an answer, and a repeated key makes the file invalid. On each load, every answers file is checked whole: a key that is not an item of that month's sample (nor in its `removed`), or a value outside the three, refuses it with a fixed message that names only the month folder (`failures.audit`), and the table is not written in that load. An answer to an item in `removed` is ignored.

**`judge_audit`**, replaced whole on each load, one row per month and behavior with at least one answered item still in the tables:

| Column | What it is |
|---|---|
| `items_audited` | answered items whose row is still in the tables |
| `agreements` | items where the answer equals the judge's verdict |
| `agreement_pct` | agreements / items audited, in whole percentage points; null with fewer items than `min_group_size` (`suppression_reason` = `few_items`) |
| `judge_<j>_human_<h>` | the six kinds of disagreement: the judge said `<j>`, the person said `<h>` |

`items_audited = agreements + the six disagreements`. The numbers are about the judge, not people, and come from the closed verdict of the table and the closed values of the answers file. With `individual_texts` off, the sample files are deleted, the table is emptied and the summary carries a fixed warning (`audit.warning`). A month folder is deleted when its last day is more than `retention.texts_days` days old, and its rows leave the table in the same load.

## The effect of an enablement action (`enablement_action_effect`, `enablement.py`)

The enablement team records each action it takes. The load compares how the team's practice changed with how the company's changed. It is a comparison, not a proof that the action caused the change.

Two Installation keys:
- **`enablement_actions`**: the path of the actions file, or null. The default is null: no actions, and the table is emptied.
- **`action_wait_days`**: an integer from 1 up, 30 by default.

**The file**, `enablement-actions/1`, holds one JSON object in UTF-8 (with or without the byte-order mark), and a repeated key makes it invalid. It looks like this: `{"schema": "enablement-actions/1", "actions": [{"team": "<team_id>", "behavior": "<name>" | "dimension": "<dimension>", "date": "YYYY-MM-DD", "description": "<short text>"}]`.

The load checks the whole file and refuses all of it when any entry breaks a rule:
- the keys are exactly `team`, `date`, `description` and one of `behavior` or `dimension`;
- the team is a `team_id` of the `person` table;
- the behavior is in the catalog, or the dimension is one of the four;
- the date is a valid `YYYY-MM-DD` and not after the load's `as_of`;
- the description has 1 to 200 characters and no `@`;
- the same team, item and date do not appear twice.

A refused file gets a fixed message with the entry number and the rule, never a value (`failures.enablement`). The table is emptied and the rest of the load goes on; any other failure of this part empties it too, so a row of an earlier load never stays. The description goes to the table as written: the team must not put a person in it (only an e-mail is refused).

**The comparison**, with no clock:
- **The month before:** the calendar month before the action's month. The action's own month mixes days before and after the action.
- **The month after:** the calendar month that holds the day `action_wait_days` after the action. It is never the action's own month.
- **The frequencies:** in each of the two months, the team's and the company's `practice_frequency` (practiced / judged), as `company_behavior_practice` computes it. Not `practice_rate`: it sits near 100% for most behaviors, because a miss needs a visible contrary act, so an action would hardly move it. The frequency is computed (`aggregates.compute`, with the calendar month as the window). The groups, `min_group_size` and the suppression are the same, complementary suppression included.

The windows are calendar months, never windows that end on the action day. The enablement team writes the dates, and windows it could shift day by day would let two actions one day apart single out one day of one team.

**`enablement_action_effect`** is replaced whole on each load, with one row per action:

| Column | What it is |
|---|---|
| `group_code`, `item_type`, `item`, `action_date`, `description` | the action, as in the file |
| `month_before`, `month_after` | the last day of each month |
| `team_frequency_before`, `team_frequency_after`, `company_frequency_before`, `company_frequency_after` | the four frequencies, in whole percentage points |
| `team_change`, `company_change` | after minus before |
| `effect` | `team_change - company_change` |
| `status` | `waiting`, `too_little_to_conclude` or `measured` |

The three statuses:
- **`waiting`:** the month after has not ended on `as_of`.
- **`too_little_to_conclude`:** at least one of the four cells has no frequency. It is suppressed (fewer than `min_group_size` people, complementary suppression, a behavior in calibration, or a team below `min_group_size` that joined `other_teams`), or no conversation in it was judged. A cell with conversations judged and none with the behavior's situation has a frequency of 0, and counts.
- **`measured`:** all four cells have a number.

Only `measured` rows have numbers, so the effect only uses cells that the company computation shows. A hidden cell never comes back through it. The table carries frequencies only, never a count or a people band: with no denominator, no subtraction across actions, teams or the 90-day company table gives back a hidden count (a test holds this).

## The restricted storage

The job's `restricted` folder keeps what never goes to a table, per day and per person where it can. One name per folder, all of them in `restricted_layout.py`:

| Folder | What it keeps |
|---|---|
| `conversations/<day>/<person_id>/<conversation_id>.jsonl` | the masked conversations that collection stored, for the judge and the discovery |
| `judgments/<day>/<person_id>/<conversation_id>/` | the judge's working folder (the dossiers and the finding). A new judgment is written next to it, in `<conversation_id>.staging/`, and replaces it only when it consolidates: the file `<conversation_id>.swap` is written first, and from then on the swap is only ever finished: the earlier folder is removed, then the new one moves in (a storage that cannot rename a folder, or that stops after moving some files, gets the rest copied on top), and the file goes only once the folder is whole. A failed judgment (the service, the budget, no credential, a stopped run) leaves the earlier folder as it was. A marked one (`unfinished.txt`) only adds the mark to an earlier folder; when that folder holds a judgment of an earlier catalog version, the tables keep showing that judgment until the catalog changes again or the load runs with `rejudge`. Before reading, the next load finishes a swap that has the `.swap` file and drops a staging folder without it. Both names sit in the person's folder, so deletion and retention reach them |
| `queries/<day>/<person_id>/<access_id>.json` | the result of each individual read |
| `cost/<YYYY-MM>.json` | the month's accumulated cost, until it is published |
| `discovery/` | the discovery state; `runs/<day>/` holds a round (`requests/<stage>/`, `responses/<stage>/`) and `candidates/<new_behavior_id>/BEHAVIOR.md` the draft of a promoted new behavior |
| `audit/<YYYY-MM>/sample.json`, `answers.json`, `key.json` | the month's blind sample for the human audit of the judge, the auditor's answers, and the job's own check of each item, never handed out (see the audit section above) |

Before writing anything, the job checks these names: a folder that a storage from an earlier version of the job has under another name stops the load, with a fixed message saying which folder to rename to which (`installation/GUIDE.md`, §3). The job never renames it.

## Names and closed values

Tables and columns are in English, in snake_case, short, clear for someone who does not know the project and identical for the same concept across all of them. The values the tables store are the code's own values (`discovery.to_table` and `discovery.from_table` only pick the columns); ids, hashes and numbers are codes. The semantic layer descriptions are in Portuguese for now.

**The closed values of the company tables:** `group_type` company, team; `group_code` company, other_teams or a team id; `item_type` behavior, dimension; `catalog_version` mixed for a window with two versions; `suppression_reason` protection, calibrating (the internal reasons fewer_than_k_people and complementary are never published).

**The verdict in `person_behavior_observation`:** `practiced`, `missed` or `na`.

**The discovery labels** (the same value inside the code and in the table): `side` good, risky, mixed; `published_as` visible, alert, catalog_variation; `status` new, in_review, promoted, discarded, catalog_variation; `relation` original, duplicate, variation, catalog; `slice` month, window; `risk_type` information_exposure, credential, unchecked_irreversible_action, unverified_decision, company_rule, none; `risk_level` critical, high, medium, low; `reason` sample, signal; `fit_reason` "reason too long" when the classifier went over the limit twice.

## Telemetry

Collection reads the conversations from telemetry, through the `platform/monitoring` interface (`interface.MonitoringSource`). Every adapter has both operations:
- `list_user_sessions(identity, start, end)`: the sessions of **one** person in the window, `[{session, identity, surface, start, end}]`. The job calls it one identity at a time, only for those in the roster;
- `fetch_records(claude_session, start, end, surface)`: the events of a session, which `telemetry.build` decodes into `conversation/1` (levels N1 to N3 and the `missing` codes).

Today's adapters, in `platform/monitoring/adapters/` (each one cites at the top the official documentation of the format it reads):
- `otlp_file`: the OpenTelemetry file export (OTLP logs in JSON, as Claude Code and Cowork telemetry emits; `resourceLogs → scopeLogs → logRecords`). The person comes, in order, from `user.email`, `user.account_uuid`, `user.account_id` and `enduser.id`; the surface, from `service.name`, by the assistant profile (`telemetry.surfaces`);
- `generic`: any JSON or JSONL in a folder, guided by the mapping below;
- the model tracing one (the one that already existed), which lists sessions by the trace's `userId` (TO_CONFIRM in the test Installation).

**Text only comes with the option turned on.** Without it, telemetry brings the event without the text (`<REDACTED>` or nothing), and the conversation comes out N1. The option belongs to the assistant and is in its profile (`content_options`, in "The profiles"); in Claude's: in Code, `OTEL_LOG_USER_PROMPTS=1` brings the person's message, and `OTEL_LOG_ASSISTANT_RESPONSES=1`, the AI's response; in Cowork, `otlpContentCapture` with `userPrompts` and `assistantResponses`. The probe (`text-probe/1`, below) says which one is missing.

### `telemetry-mapping/1`: the generic adapter mapping

A JSON; a new destination is a new mapping, with no code. Paths are strings with `/` between the keys (`attributes/session.id`), or lists of keys; a numeric key at a level that is a list is the index.

| Key | What it is |
|---|---|
| `schema` | `"telemetry-mapping/1"` |
| `description` | optional, free text |
| `origin` | `{folder, files}`: the folder (or the adapter's `folder` parameter) and the file pattern, relative to it (default `*.jsonl`, without `..`). `.jsonl` and `.ndjson` are one object per line; `.json`, a single value or one object per line |
| `list` | optional: the path of the event list inside each object |
| `fields` | `session`, `person` (a path or a list; the first one present applies) and `time`, required; **one** of `role` (with `roles`) or `event` (a core event name, or the tool's own, which the assistant profile renames); optional `text`, `tool`, `input`, `output`, `success`, `sequence`, `surface`, `attributes` (an object passed through whole) and `extras` (`{attribute: path}`) |
| `roles` | with `fields.role`: `{person: [...], ai: [...], tool: [...]}`, the field values in each role. The same value in two roles is rejected; a value outside becomes `other`, which the core counts and leaves out |
| `time` | `iso` (default), `unix_s`, `unix_ms` or `unix_ns` |
| `surface` | `{fixed: <surface>}` or `{values: {<field value>: <surface>}}` (the latter requires `fields.surface`), with short surface names; the core accepts only the assistant profile's. With `fields.surface` and neither, the field value goes as it came (a service name), and the profile turns it into the surface |

A record without a session belongs to another signal and is left out; with a session and without a readable time, the read fails loudly. No error message carries a field value: only the key, the file and the line. A session that does not belong to a single person comes out without an identity, and collection leaves it out. The person fields are looked at together: two people in the same field, two in different fields without a record linking them (A in one field and B only in the other), or the person's message without any person field. A record without a person field that is not the person's message (the AI's response, the tool) stays in the owner's session.

### The telemetry configuration

In the job configuration, the `telemetry` key (or a JSON file with it, the job's `telemetry` parameter):

| Key | What it is |
|---|---|
| `adapter` | the name of a file from `platform/monitoring/adapters/`. An old name (`otlp_arquivo`, `generico`) stops the configuration, naming the new one (`otlp_file`, `generic`) |
| `params` | the adapter's arguments (the folder, the **names** of the credential variables, `var_*`). A parameter that looks like a secret (token, password, key, credential, auth, pwd, pass, dsn, salt, cookie, pat...) and does not start with `var_` rejects the configuration, without stating the value; the value of a `var_*` must be a variable name (letters, numbers and `_`), never the secret |
| `mapping` | only for `generic`, and required there: the `telemetry-mapping/1`, inline or in a file (a relative path starts from the configuration file's folder) |

And the configuration's `language` key (`pt` by default, or `en`; a key missing in `en.json` falls back to `pt`) chooses the `texts/` file for the messages that a person or the company reads.

With `telemetry` and the roster, the job builds the source (`sources/config.build`), lists the sessions of each identity in the roster (with the `other_identities`) and fetches only those. Telemetry without the roster does not turn on: without a roster, nothing is collected. The source is built in the collection part, after the roster and the purge: a rejected configuration (or a mapping that cannot be read) fails only the collection (`failures.collection`, only the error type), and the roster, the deletion and the purge run. **The salt** of the pseudonym is read whenever there is someone to pseudonymize (the roster); without it, the roster is closed and nothing is collected.

### `text-probe/1`: the proof that the text comes

`sources/probe.probe(monitor, identity, start, end, language)` reads up to 5 sessions of the person and checks whether **both** messages come: the person's message and the AI's response. It returns `{schema, ok, person_text, assistant_text, sessions_read, surface, enable, message}`: the two messages say what came, and `enable`, which telemetry option to turn on, by surface, read from the assistant profile (`content_options`; a surface outside the profile gets those of all of them; with no option in the profile, `enable` comes empty and the message only says that the text needs to be turned on); `message` comes from the texts, in the configuration language. It never carries the conversation text or the identity.

## The profiles

The core has no tool name or product surface name. They come from a file in `profiles/`, read the first time they are used (`contract.profile`), and swappable through `contract.use_profiles`:

**`assistant-profile/1`** (`profiles/assistant.json`, Claude's):

| Key | What it is |
|---|---|
| `surfaces` | the assistant's surfaces; the core adds `other` and `synthetic` |
| `tools` | `{read, write, send, delegation}`, each the list of names. The effect is checked in this order: write, delegation, send, read; a name outside all of them is `execution` (when in doubt, it has an effect) |
| `send_by_name` | `{prefix, contains}`: a tool with the prefix and one of the words in its name is a send |
| `fields` | `{file, content}`: the fields of the tool input with the file name and with what it writes or sends |
| `content_options` | optional: `{person_text, assistant_text}`, each `{profile surface: [option]}`, what to turn on in the assistant's telemetry for the text to come (the text probe reads from here), plus a `description` with the sources |
| `telemetry` | optional here, required to read telemetry: how the monitoring core reads the assistant. `surfaces` (`{surface: {service_names, service_contains}}`, each a profile surface), `tools` (`{concept: [tool names]}`, the concepts of `monitoring/vocabulary.py`: `skill_use`, `subagent`, `question_to_person`, `external_tool`, `file_access`, `file_search`, `shell`), `inputs` (`{concept: {field: [input names]}}`), `generic_names`, `external_tool_name` (`{server}` and `{tool}`), and optional `events` and `attributes` renames. `contract` checks only its surfaces; `monitoring/vocabulary.py` checks the rest (the format is in `platform/monitoring/adapters/README.md`, section 4) |

Who reads the assistant profile, besides `contract` and `people_judge`: the monitoring core (the `telemetry` section, which the people source and the probe pass to it; monitoring has no default profile), `judge_common._cap` (the `delegation`: the request to the subagent goes with the message cap), `discovery` (the tools that only read, `read` minus the write, delegation and send ones, and the `fields.file`: the result of reading a file the person named counts as theirs), the text probe (`content_options`) and the synthetic source (a surface outside the profile comes out `other`). A guard (`test_profiles.Guard`) rejects profile names in every `.py` of the module outside `adapters/`, with the listed exceptions and the reason for each.

A profile out of format is rejected (`ProfileRejected`) stating the field, never the value.

**Every copy of the module carries `profiles/`** next to `contract.py` (`contract.PROFILE_FILES`), including the copy that a package embedding the module carries: there is no built-in default, on purpose, because the names would return to the core. Without the file, the first use fails loudly (`ProfileRejected`, stating `profiles/<qual>.json`). A test (`test_profiles.PackageCopy`) assembles the package pieces in a separate folder and proves both sides.

# The contracts of the people enablement module

The shared contract of the converter, the mask, the people judge, the observed level rule, the job and the report. Whoever produces a conversation, a judgment or a row for the job delivers **this** format; whoever reads, reads only this one. Changing a name here means changing every workstream. The check in code is in `contract.py`.

Fields may be added; none of the minimum ones may be removed. In every file: JSON Lines, UTF-8, LF line endings.

## `conversation/2`: a conversation

The superset of `conversation/1` (the conduct judge's contract, in `ferramentas/juiz_medidor/FORMATO.md`). Everything that holds there holds here too: the event types, `shown`, "thinking is never speech", `truncated`, `missing`, `gaps`, `source_level` and the redaction mark. The conduct judge stays on `conversation/1`. The `contract.convert_1_to_2` converter loses no event.

### Header (line 1)

| Field | What it is |
|---|---|
| `schema` | `"conversation/2"` |
| `type` | `"header"` |
| `key` | the D53 key, as in `conversation/1`. `surface` is an open list: those of the assistant profile (by default, `code`, `cowork`, `chat`, `api`; "The profiles", below), plus `other` (and `synthetic` only in tests) |
| `person_id` | the pseudonym, with 64 hexadecimal characters (`contract.person_id`), or null. It is null in the BEP session, because there nothing leaves the folder and the plugin does not compute a pseudonym |
| `consent_ref` | optional and ignored: the module has no consent acceptance (2026-11-25). A consuming plugin (the BEP) may send its own; when it comes, only the format is checked (`R<n>-AAAA-MM-DD`, `T<n>-AAAA-MM-DD` or `sintetico`), and nothing goes to the tables |
| `source` | `{type, adapter, adapter_version}`. The `type` is `telemetry`, `ready_conversation`, `ready_verdicts` or `synthetic`. The tool name only appears in `adapter` |
| `context` | `{bep, rung}`, and nothing else. `bep` is `yes`, `no` or `unknown`; `rung` is an integer or null and comes from the project (the `degrau` of `sabatina.md`), never from the conversation. The step is not here: it goes in each event |
| `mask` | `{version, applied, types, counts}`. `applied: false` until it goes through `mask.py`. `counts` only has numbers per type (`credential`, `long_id`, `email`, `user`, `user_path`, `document`, `long_number`, `name`; version `8` since the translation to English, with the markers `[person-N]`, `[credential]`, `[long-id]`, `[email]`, `[user]`, `[document]`, `[number]`; the mask reads conversations in English and in Portuguese) |
| `language` | `pt`, `en` or `other`, detected by code in the person's messages (`contract.detect_language`) |
| `subagents`, `missing`, `gaps`, `warnings` | the same as in `conversation/1` |

The `origin` from `conversation/1` is removed; the origin reader moves to `source.adapter`.

**The check after the mask** (7a feedback on 1b, M2). A real conversation is only read after passing
two barriers:
1. the mask (`mask.mask_conversation`);
2. the check (`mask.check(conversa, proibidos)`). It searches the whole result for a local list of
   values that must not remain, ignoring case and accents and also inside identifiers, and returns **only the
   count**.

With any leftover, the caller (`run.py select`, from 1d) **stops, writes nothing and prints only the count**, without
the value or the session.

The list is a JSON with the keys `names`, `users`, `emails` and `organizations`, each a list of strings. It stays
outside git; in phase 1, in `construcao-pmo/marcos/M26/fase1-local/valores-proibidos.json`, written by the
orchestrator. The tests use a fictitious list. Without the list, the real conversation is not read.

In the Installation (phase 7 review), the list is the `mask.local_list` of the configuration. The real verification of the
`configure` skill reads it from the configurer's machine; the job reads its copy in a volume (`--local-list`,
`sources/config.read_local_list`). In both, the `names` go to the mask and the whole list to the collection check
(`config['nomes']` and `config['proibidos']`): a conversation with a leftover stays out and is counted in `mask_leftovers`. The
real verification also checks the person's identities (the full e-mail, the part before the at sign and the other ones).

The mask also goes over the `tool`, `name` and `agent` fields (a common name comes back unchanged), and replaces
a `source.uuid` that is not a UUID (in telemetry, the reference to the source file, `<caminho>:<linha>`, which may have the
e-mail in the folder) with `ref-<n>`, one number per conversation.

**The same `names` go to the mask** (`Mask(names)` and `mask_conversation(linhas, names)`). It replaces the full name and
each part of it on its own ("Carla", or "Mendes", from "Carla Mendes"), with the same `[person-N]`. The check searches for each
part with 3 letters or more, as a word; with 4 or more, also inside other words. Users, e-mails and
organizations are compared without separators (round 2 of 7a, R2-1).

### Events

The same types and fields as `conversation/1`, with four changes:
- **`agent`:** the main agent is `assistant` in both contracts (`conversation/1` and `/2`), and the subagent types stay as they are;
- **`step`, in every event:** from 1 to 6, or null. The rule is below;
- **the new event `permission_decision`:** `{tool, decision, tool_use_id}`, with `decision` equal to `accepted`, `rejected` or `automatic`. No source provides it today: without it, the failure mode that asks for approval comes out `na` (`not_judgeable`);
- **`person_message.attachments`:** a list of `{type, count}`, with type `document`, `image`, `spreadsheet` or `other`. It never carries the content or the file name.

### The step (D84)

Each event carries the step of **the last step skill of the consuming plugin called up to it, including the event of the call itself**. The skills, the prefix and the resetting skill come from the consumer profile (`profiles/consumer.json`, "The profiles", below); without a consumer, no event has a step. In the default profile, the BEP's:

| Skill | Step |
|---|---|
| `iniciar` | 1 |
| `entender` | 2 |
| `sabatina`, `planejar` | 3 |
| `construir` | 4 |
| `validar` | 5 |
| `publish` | 6 |
| `retomar` | resets: its event and the following ones have no step until the next step skill |

- **What counts as a call:**
  - the `skill` event of the main assistant (`agent_id` null), with `name` `bep:<skill>` or just `<skill>`. In Code, the name comes with the prefix, as in the Skill tool; in Cowork, the name is TO_CONFIRM;
  - the `person_message` `via: chat` whose text starts with `/bep:<skill>`. It is the typed command, which in Code does not generate a `skill` event.

  A skill with another prefix (`outro:planejar`) does not count.
- **A skill called by a subagent does not change the step.** The subagent's events carry the main assistant's current step.
- **Before the first step skill,** the event has no step.
- **With `context.bep` other than `yes`,** no event has a step.
- **The safe side** (an event without a step counts as guided) belongs to the people judge, with the `catalog.is_guided` rule, and not to this contract.

## `person-judgment/1`: the JSON of a judge on a dossier

It stays only in the project folder (in the session) or in the phase 1 local folder. It never goes to git, a table or the registry.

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

**Row `type: conversa`**. Every field is required, except those marked "optional".

| Field | Format |
|---|---|
| `schema` | `"person-consolidated/1"` |
| `conversation_id` | 64 hexadecimal characters: the HMAC of `conversation:<id da sessão>` with the salt (`contract.conversation_id`; the one for `person_id` is of `person:<identificador>`) |
| `person_id` | 64 hexadecimal characters |
| `consent_ref` | optional and ignored (the module has no consent acceptance, 2026-11-25): null or, when a consuming plugin sends its own, `R<n>-AAAA-MM-DD`, `T<n>-AAAA-MM-DD` or `sintetico`. It never goes to the tables. The `pessoa` table carries what comes from the roster (§6.1: `time_id`, `observada_desde`, `origem_cadastro`) |
| `surface` | the list from `conversation/2` |
| `source_type` | the list from `conversation/2` |
| `adapter` | a `NAME` from `sources/` (`contract.ADAPTERS`: `file`, `synthetic`, `telemetry`), or null (optional) |
| `bep_context` | `yes`, `no`, `unknown` |
| `rung` | integer from 1 up, or null |
| `events` | integer |
| `triggered_dimensions` | list without repetition of `delegate`, `describe`, `verify`, `own` |
| `judged_at` | UTC date and time, `AAAA-MM-DDTHH:MM:SSZ` |
| `day` | `AAAA-MM-DD`, the day of the conversation (the observed level window comes from here) |
| `catalog_version` | 12 hexadecimal characters (`catalog.catalog_version`) |
| `judge_version` | `<prefixo>-<versão>`, with the prefix from `contract.JUDGE_VERSION_PREFIXES` (`synthetic`, `people`) and the numeric version (`people-2.0`). 1d sets the engine's |
| `judges` | `1` or `4` |
| `status` | `judged`, `unreliable`, `error` |
| `source_level` | `N0` to `N3` (optional) |
| `language` | `pt`, `en`, `other` (optional) |

**Row `type: ocorrencia`**. The key is (`conversation_id`, `behavior`, `n`).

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
| `step` | 1 to 6 or null |
| `guided`, `confirmed` | booleans. The job only writes the confirmed occurrence to `person_behavior_observation` |
| `judged_by` | `rule` or `model` (optional) |
| `evidence` | D117 (optional): the first literal quote of the occurrence that supports the verdict (in `false`, the person's act), up to 200 characters, from the already masked conversation. Null, or absent, in the `na` that the code marks. It comes out of `run.export`, which rereads it from `julgamento.json`; `resultado.json` does not keep it |
| `rationale` | D117 (optional): the `finding` of the behavior's judgment, up to 1000 characters; in the `na` that the code marks, the fixed reason. The job masks both texts again and removes whatever has a forbidden term |

## `practice/1`: the person's `.bep-perfil/pratica.jsonl`

One line per occurrence of a behavior judged in a conversation (the grain of `person_behavior_observation`, which `nivel_observado` counts), with no excerpt or finding. It comes out of `people_judge.py consolidate --session`, in `P/pratica.jsonl`. The observed level rule reads this format in the session, and reads the `person_behavior_observation` rows in the module.

| Field | What it is |
|---|---|
| `schema` | `"practice/1"` |
| `at` | UTC date and time of the closing |
| `conversation` | the `sessao_claude` of the judged conversation, which is the name of the `<P>` folder; `prepare --project` and `consolidate --session` take it from the name of `<P>`, and it is through it that the profile's `julgadas` matches the conversation to `<P>` (without it, the practice would be counted twice) |
| `project` | the project id |
| `behavior`, `dimension`, `verdict`, `clause_id`, `ref` | as in the consolidated file |
| `guided`, `confirmed` | booleans |
| `trigger` | true in `true` and `false` |
| `catalog_version`, `judge_version` | versions |
| `judges` | `1` or `4` |
| `n`, `na_reason`, `step` | optional in the schema, as in the consolidated file; `consolidate` writes all three |

The JSON schema is `bep/esquemas/pratica/1.schema.json` (2a, slice 15). `project` is required text in it; in phase 1, without a project, `pratica.jsonl` comes out with `project` null and stays only in `fase1-local/`, outside the registry. The test checks the lines against a copy of the schema (`testes/fixtures/pessoas/pratica-1.schema.json`).

**Judged conversation, for the observed level** (E4 of 7a): it is a conversation with at least one line in the window, **whatever the line**: one with only `guided` lines, one with only `calibrating` behaviors and one with only `na` also count. It is this count, together with the weeks, that decides between `complete` and `partial`. **Both sides count the same window:** in the session, through the `practice/1` lines (which also include the unconfirmed ones); in the module, through the person's `judged_conversation`, even a conversation with no confirmed occurrence in `person_behavior_observation` (`job.py` passes these rows to `observed_level.compute`, in the `conversations` parameter). The trigger, the counted and the practiced of each behavior, on the other hand, use only the confirmed, non-guided lines of a `measured` behavior, with `true` or `false` (`observed_level.py`).

**Sustained missed opportunity only applies to a counted behavior** (N1 of 7a, orchestrator's decision). This **tightens the letter of §3.1 of the spec**, which did not require a sample: the sustained one only exists with the same minimum sample as the counted one (trigger in 3 conversations in `complete`, in 2 in `partial`). An isolated `false`, of a behavior without a sample to count, does not bring the level down: case 3 of the spec, with V `false` in its only conversation, stays at 1.

**Each load source replaces what it brought before** (C1 of 7a): `judged_conversation` keeps the source (`load_source`), and a conversation that no longer comes in the input leaves `judged_conversation`, `person_behavior_observation` and the observed level (the level of whoever lost a conversation is recalculated at `em`; its history, on the previous days, is removed). A person with no judged conversation leaves `person`. Removing a conversation or a person means sending the input without it. In the load, a repeated conversation is removed entirely (both lines, `repeated_conversation`), and an occurrence whose (behavior, dimension) pair is not in the catalog is rejected (`behavior_not_in_catalog`).

**The load sources** (`load_source`): `synthetic` and `input` replace; `manual` (the consolidated file the session exported), `practice` (D115) and `judge` (phase 4: what the sessionless judge judged in the load itself, with `model.mode: api`) are incremental, and a version pair already loaded does not come back. The row from the `judge` source is the same `person-consolidated/1` as the session export (`model_judge.rows_from_folder`), with `julgado_em` at the load time.

## `person-portrait/1`: a person's portrait

What the person sees of themselves, with no aggregate and no comparison with colleagues. In phase 1, the report writes it outside git.

- **Header:**
  - `schema`: `"person-portrait/1"`;
  - `window`: `{start, end}`, with 90 days by default;
  - `catalog_version`.
- **`observed_level`:** `{value, sample_status, computed_on, rule_version, answer_key_not_validated}`.
  - `value`: `1`, `2` or null ("no evidence");
  - `sample_status`: `complete`, `partial`, `few_data` or `none_measured`;
  - `answer_key_not_validated`: boolean, true when some `measured` behavior of the catalog has `answer_key: not_validated` (a provisional `measured` counts as `measured`). The Markdown portrait puts "(gold set not validated)" next to the value (E5 of 7a).
- **`behaviors`:** one item per behavior, with:
  - `behavior`, `dimension` and `measurement_status` (`measured` or `calibrating`), plus the gold set mark (`answer_key`) when it exists and, in the module, the `expected_level`;
  - `triggered_conversations`, `practiced`, `missed` and `guided` (guided ones are counted separately);
  - `rate`: practiced / (practiced + missed opportunity). It only exists for a `measured` behavior: a behavior in calibration shows the counts with the label "in calibration: decides nothing";
  - `misses`: `[{clause_id, day, surface, ref}]`, never the excerpt.
- **`dimensions`:** the same `rate`, summed by the catalog's dimensions.
- **`coverage`:** how many `conversations` entered, from which `sources`, and how many were left out as `unreliable`.
- **`accesses`:** `[{accessed_at, reader_role, reason, request_ref, tables_read}]`, without the identifier of who read it. It stays empty until the Platform.

**The portrait never carries:** BEP level, name, `pessoa_id`, excerpt, finding or aggregate.

## The discovery occurrence (`new_behavior_observation`, D118)

The row of each blind discovery candidate in a conversation. It is individual, like `judged_conversation`. Since D118 (a product decision, following D117), it carries three more columns:

| Column | What it is |
|---|---|
| `team_id_at_time` | the person's team on the day of the conversation: the one from `judged_conversation`; without it (a conversation only from the signal or the closing), the one from `person` at consolidation. Null without a team |
| `evidence` | the excerpt that supports the pattern: the first quote from the observer or the skeptic, checked against the event, from the already masked text, up to 200 characters (`discovery.MAX_EVIDENCE`, the cap of `person_behavior_observation`) |
| `rationale` | the short reason for the pattern (`por_que`), from the observer or the skeptic, up to 1000 characters |

**The rules for both texts are those of D117:**
- the consolidation (`discovery.discovery_texts`) passes them again through the mask and the forbidden terms, on the full text, and only then cuts them at the caps; text with a term comes out null;
- both come out null in the critical risk pattern (S2) and in the closing, which does not upload the quote. The critical one is the worst among the candidate's type, the variation's and that of the target new behavior;
- they expire with `retention.texts_days` (180 by default), counted from the `day`. The row stays, and the deletion removes it entirely;
- access is restricted, like that of `person_behavior_observation` (the admin guide says how).

**The individual texts switch** (`individual_texts` in the job configuration; phase 5, decision 4 of the repository prompt): it applies to both tables with text (`people_tables.TABLES_WITH_TEXT`).
- **on** (`true`, the default of this repository): `evidence` and `rationale` go in, following the rules above;
- **off** (`false`, the Installation that promises only summed numbers, such as the BEP): both come out null before any computation, in `person_behavior_observation` and in `new_behavior_observation`, and what was already written becomes null in the run (`clear_texts` with `ALL_TEXTS`). The row stays, with the codes. The summary only carries the counts (`texts.disabled`, `disabled_texts`).

The output language is the `language` key (`pt`, the default, or `en`). The output texts that the code builds live in `texts/<language>.json` (`texts.py`), `pt.json` and `en.json` with the same keys; a key missing in `en` falls back to `pt`. The code's fixed reason in `rationale` (`judge.code_rationale.*`) follows the language.

**The whole conversation never goes into the tables.** A table from the previous version, without the three columns, makes the job fail without deleting. Recreating it is the admin's decision.

**The candidate draft** (phase 5, decision 7 of the repository prompt): it is not a column of any table. The observer writes each pattern as a `BEHAVIOR.md` with `status: candidate`, from the empty template (`agents/behavior-template.md`), and the draft lives only in the restricted storage: in the discovery state (`grupos.<id>.rascunho`, the consolidated new behavior, and `variantes.<id>.rascunho`) and in `<restrito>/descoberta/candidatos/<grupo_id>/BEHAVIOR.md`, with the variations found at the end. The format is the validator's candidate mode (`validate_behaviors.py --candidate`, `catalog.candidate_errors`): the catalog skeleton, with `TO_CONFIRM` accepted, and nothing outside it: at the top of the frontmatter, only `name`, `description` and `metadata`; in the body, only the title and the skeleton headings (the agents' draft does not bring the catalog sections or the variations section, which the skill and the code write). The mask, the forbidden terms and the copy apply to all free text in the draft (`discovery.draft_texts`): every text value of the frontmatter outside the closed lists and each line of the body, including the heading lines. A draft out of format does not go in and counts in `recusado_por_formato` (in the round summary); a consolidated draft that the classifier returns and does not pass counts in `rascunhos_consolidados_recusados`, and the new behavior keeps what it had. A pattern in the previous format (the paraphrase fields, the closing one) is written into the template by the code.

**The synthetic discovery** (`synthetic_discovery.py`) fills these rows, for the demonstration, with fictitious patterns, variations, excerpts and rationales, chosen by hash. The job runs it with `--synthetic S:P[:M]` only in a destination without real discovery, without restricted storage **and** without a roster. Never with the roster closed. With `M` (from 1 to 12), the window is `M` whole months, up to 2026-11-30. Without `M`, the synthetic rows are the ones from before.

## The variations and their count (`new_behavior_variation`, D122 and the 2026-11-25 merge)

What the enablement team reads about each variation of a published new behavior, together with `new_behavior`: its description and how many times it appeared, with no person, area, team, conversation or `event_ref`. Until 2026-11-25 there were two tables, the variant one (the description) and the form one (the count); the merge (a product owner decision) put them into one, with the description repeated in each row of the variation. The count comes from `new_behavior_observation`, which keeps the variation in `variation_id` (the `new_behavior_id` for the original, the variation id for a merged variation). It is recalculated at each publication (`discovery.publish`, through `count_variations`), except for the frozen months (below). Phase 7 ("clear and delay"): the deletion immediately removes the occurrences of whoever requested it, but does not republish; their variation leaves the count at the next consolidation, and the table history is cleared on the deletion and on every load.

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

**The universe:** only a `visible` or `catalog_variation` new behavior with 3 people or more. An alert, a retained new behavior and a promoted one below 3 have no rows (and the variations of a promoted one below 3, which used to appear only with the description in the variant table, do not either). A critical variation of a catalog behavior, which only comes out as an alert, never has a row and was removed from every count of the new behavior (phase 7). A variation with no occurrence has no row.

**Suppression is on write** (`k` = `discovery.k_variations`, default 3; it can only be made stricter):
- a cell with fewer than *k* distinct sampled people has no number;
- the complementary one, with the aggregates rule (`aggregates._complement`: the hidden ones add up to *k* distinct people and are at least two), repeated until nothing changes: among the variations of each side (`side`), because `new_behavior` publishes the new behavior's good and risky occurrences, which are the sums of the variations of each side; among the variations of the new behavior, whose sum is the new behavior; and among the months of a variation, with the window as the total;
- a variation with a hidden window has no open-month row: its window may already be public, and the months would split it.

**Closed months freeze** (the 2026-11-25 merge): the month row of a month closed for more than `month_freeze_days` days (the key and the rule of `job.months_to_publish`, counted from the end of the month to the load day) is not recalculated; it is published with the count the table already had, neither with new data nor after a deletion, and only the description is refreshed. In the complementary suppression among months, a visible frozen one is not hidden along with the others and a hidden frozen one counts as hidden. The window and the open month continue to be recalculated.

The test (`testes/test_d122_descoberta_forma.py`) proves, by exact algebra, that no combination of the published rows with what `new_behavior` publishes pins down a hidden cell that it alone did not already pin down.

## The table and column names (the 2026-11-25 mapping)

Product owner decision: tables and columns in English, in snake_case, short, clear for someone who does not know the project and identical for the same concept across all of them. The discovery's reading labels also move to English; ids, hashes and numbers do not change. The keys of `practice/1`, `practice-record/1`, `discovery-record/1` and of the discovery's restricted state are in English too (translation, stage 2); the values the tables store are the code's own values, in English since stage 3 (`discovery.to_table` and `discovery.from_table` only pick the columns). The semantic layer descriptions remain in Portuguese.

**The closed values of the company tables are in English too** (translation, stage 3): `group_type` company, team; `group_code` company, other_teams or a team id; `item_type` behavior, dimension; `level_band` 1, 2_or_more, no_evidence; `catalog_version` mixed for a window with two versions; `suppression_reason` protection, calibrating (the internal reasons fewer_than_k_people and complementary are never published); the training focus `focus_type` workshop, track, champions, challenge, protected_time, access, `target_type` dimension, behavior, none, `status` planned, in_progress, done, cancelled, `origin` installation.

| Old table | New table |
|---|---|
| `comportamento_catalogo` | `behavior_catalog` |
| `pessoa` | `person` |
| `conversa_julgada` | `judged_conversation` |
| `pessoa_ocorrencia` | `person_behavior_observation` |
| `pessoa_nivel_observado` | `person_level` |
| `capacitacao_pratica` | `company_behavior_practice` |
| `capacitacao_nivel` | `company_level` |
| `capacitacao_cobertura` | `company_coverage` |
| `capacitacao_frente` | `company_training_focus` |
| `capacitacao_carga_estado` | `load_state` |
| `capacitacao_carga_recusada` | `load_rejected` |
| `capacitacao_carga_custo` | `load_cost` |
| `capacitacao_exclusao_registro` | `deletion_log` |
| `capacitacao_acesso_individual_registro` | `individual_access_log` |
| `descoberta_candidato` | `new_behavior` |
| `descoberta_variante` + `descoberta_forma` | `new_behavior_variation` (a single table) |
| `descoberta_ocorrencia` | `new_behavior_observation` |

**The columns** (old → new, in table order):
- `behavior_catalog`: comportamento → behavior; versao_catalogo → catalog_version; titulo_pt → title_pt; titulo_en → title_en; dimensao → dimension; nivel_esperado → expected_level; pilar_estudo → study_pillar; origem → origin; contexto → context; conduzido_etapas → guided_steps; conduzido_degraus → guided_rungs; forca_grau → evidence_grade; forca_origem → evidence_source; forca_tipo → evidence_type; ponte_log → log_visibility; estado_medicao → measurement_status; gabarito → gold_set; medido_em → measured_on.
- `person`: pessoa_id → person_id; time_id → team_id; observada_desde → observed_since; origem_cadastro → roster_origin; atualizado_em → updated_at.
- `judged_conversation`: conversa_id → conversation_id; pessoa_id → person_id; time_id_no_momento → team_id_at_time; fonte_tipo → source_type; adaptador → adapter; superficie → surface; contexto_bep → bep_context; degrau → rung; nivel_fonte → source_level; dia → day; idioma → language; estado → status; eventos → events; dimensoes_com_gatilho → triggered_dimensions; juizes → judges; julgado_em → judged_at; versao_juiz → judge_version; versao_catalogo → catalog_version; fonte_carga → load_source; carregado_em → loaded_at.
- `person_behavior_observation`: conversa_id → conversation_id; comportamento → behavior; n → n; pessoa_id → person_id; time_id_no_momento → team_id_at_time; dia → day; dimensao → dimension; veredito → verdict (`praticou` → `practiced`, `oportunidade` → `missed`, `na` → `na`); motivo_na → na_reason; clausula_id → clause_id; ref → event_ref; etapa → step; conduzida → guided; julgado_por → judged_by; evidencia → evidence; justificativa → rationale; carregado_em → loaded_at.
- `person_level`: pessoa_id → person_id; em → computed_on; nivel_observado → observed_level; situacao → sample_status; conversas_na_janela → conversations_in_window; regra_versao → rule_version; versao_catalogo → catalog_version; time_id_no_momento → team_id_at_time; carregado_em → loaded_at.
- `company_behavior_practice`: recorte → group_type; grupo → group_code; item_tipo → item_type; item → item; mes_ref → month; janela_inicio → window_start; versao_catalogo → catalog_version; estado_medicao → measurement_status; pessoas_elegiveis → eligible_people; pessoas_praticam → practicing_people; taxa_pessoas → practice_rate; gatilhos_com_teto → capped_triggers; praticou_com_teto → capped_practiced; conduzidas → guided; suprimida → suppressed; motivo_supressao → suppression_reason; gravado_em → written_at.
- `company_level`: recorte → group_type; grupo → group_code; faixa → level_band; mes_ref → month; pessoas → people; reavaliadas_trimestre → reassessed_quarter; movimento_trimestre → moved_up_quarter; suprimida → suppressed; motivo_supressao → suppression_reason; regra_versao → rule_version; gravado_em → written_at.
- `company_coverage`: recorte → group_type; grupo → group_code; mes_ref → month; janela_inicio → window_start; pessoas_no_cadastro → people_in_roster; pessoas_observadas → people_observed; cobertura_julgada → judged_coverage; nao_confiaveis → unreliable; fontes → sources; conduzidas → guided; suprimida → suppressed; gravado_em → written_at.
- `company_training_focus`: frente_id → focus_id; time_id → team_id; tipo → focus_type; alvo_tipo → target_type; alvo → target; inicio → starts_on; fim → ends_on; situacao → status; origem → origin; gravado_em → written_at.
- `load_state`: fonte → source; marca → mark; linhas → rows_loaded; recusadas → rows_rejected; carregado_em → loaded_at.
- `load_rejected`: fonte → source; marca → mark; linha → line; motivo → reason; carregado_em → loaded_at.
- `load_cost`: carregado_em → loaded_at; mes → month; etapa → stage; origem_uso → usage_origin; pessoas → people; atrasado → late; conversas → conversations; fora_por_teto → excluded_by_cap; fora_por_orcamento → excluded_by_budget; modelo → model; tokens_entrada → input_tokens; tokens_saida → output_tokens; tokens_cache_lido → cache_read_tokens; tokens_cache_gravado_5m → cache_write_5m_tokens; tokens_cache_gravado_1h → cache_write_1h_tokens; custo_usd → cost_usd; custo_entrada_brl → input_cost_brl; custo_saida_brl → output_cost_brl; custo_cache_lido_brl → cache_read_cost_brl; custo_cache_gravado_brl → cache_write_cost_brl; custo_brl → cost_brl; economia_cache_usd → cache_savings_usd; economia_cache_brl → cache_savings_brl; precos_versao → price_version; cambio → exchange_rate; custo_usd_fonte → source_cost_usd; diverge_da_fonte → differs_from_source.
- `deletion_log`: pedido_id → request_id; pedido_em → requested_on; executado_em → executed_at; tabelas_afetadas → affected_tables; linhas_apagadas_em → rows_deleted_at; expurgo_ate → purge_by; expurgo_confirmado_em → purge_confirmed_at.
- `individual_access_log`: acesso_id → access_id; pessoa_id → person_id; leitor_papel → reader_role; leitor_ref → reader_ref; motivo → reason; pedido_ref → request_ref; tabelas_lidas → tables_read; em → accessed_at.
- `new_behavior`: grupo_id → new_behavior_id; publicado_como → published_as; titulo → title; descricao → description; parece → side; situacao → status; relacionado_a → catalog_behavior; risco_tipo → risk_type; risco_nivel → risk_level; ocorrencias_sorteio → sampled_occurrences; ocorrencias_sinal → signal_occurrences; ocorrencias_boa_pratica → good_occurrences; ocorrencias_ma_pratica → risky_occurrences; variantes_criticas → critical_variations; ocorrencias_fecho → closing_occurrences; ocorrencias_fecho_boa_pratica → closing_good_occurrences; ocorrencias_fecho_ma_pratica → closing_risky_occurrences; pessoas_distintas → distinct_people; times_distintos → distinct_teams; primeiro_mes → first_month; desde_mes → since_month; ultimo_mes → last_month; decisao_motivo → decision_reason; decidido_em → decided_on; em_revisao_desde → in_review_since.
- `new_behavior_variation` (from the form and the variant tables): grupo_id → new_behavior_id; forma_id and variante_id → variation_id; recorte → slice; mes_ref → month; forma_tipo and relacao → relation; titulo → title; descricao → description; parece → side; risco_tipo → risk_type; primeiro_mes → first_month; encaixe_motivo → fit_reason; versao_descoberta → discovery_version; ocorrencias_sorteio → sampled_occurrences; pct_do_grupo → pct_of_new_behavior; pessoas_distintas → distinct_people; suprimida → suppressed; motivo_supressao → suppression_reason.
- `new_behavior_observation`: candidato_id → variation_id; conversa_id → conversation_id; grupo_id → new_behavior_id; pessoa_id → person_id; time_id_no_momento → team_id_at_time; motivo → reason; refs → event_refs; dia → day; evidencia → evidence; justificativa → rationale; carregado_em → loaded_at.

**The discovery labels** (since stage 3, the same value inside the code and in the table): `side` good, risky, mixed; `published_as` visible, alert, catalog_variation; `status` new, in_review, promoted, discarded, catalog_variation; `relation` original, duplicate, variation, catalog; `slice` month, window; `risk_type` information_exposure, credential, unchecked_irreversible_action, unverified_decision, company_rule, none; `risk_level` critical, high, medium, low; `reason` sample, signal, closing; `fit_reason` "reason too long" when the classifier went over the limit twice.

## Telemetry (framework phase 3)

Collection reads the conversations from telemetry, through the `platform/monitoring` interface (`interface.MonitoringSource`). Every adapter has both operations:
- `list_user_sessions(identity, start, end)`: the sessions of **one** person in the window, `[{session, identity, surface, start, end}]`. The job calls it one identity at a time, only for those in the roster;
- `fetch_records(claude_session, start, end, surface)`: the events of a session, which `telemetry.build` decodes into `conversation/1` (levels N1 to N3 and the `faltou` codes).

Today's adapters, in `platform/monitoring/adapters/` (each one cites at the top the official documentation of the format it reads):
- `otlp_file`: the OpenTelemetry file export (OTLP logs in JSON, as Claude Code and Cowork telemetry emits; `resourceLogs → scopeLogs → logRecords`). The person comes, in order, from `user.email`, `user.account_uuid`, `user.account_id` and `enduser.id`; the surface, from `service.name`;
- `generic`: any JSON or JSONL in a folder, guided by the mapping below;
- the model tracing one (the one that already existed), which lists sessions by the trace's `userId` (TO_CONFIRM in the test Installation).

**Text only comes with the option turned on.** Without it, telemetry brings the event without the text (`<REDACTED>` or nothing), and the conversation comes out N1. The option belongs to the assistant and is in its profile (`opcoes_de_conteudo`, in "The profiles"); in Claude's: in Code, `OTEL_LOG_USER_PROMPTS=1` brings the person's message, and `OTEL_LOG_ASSISTANT_RESPONSES=1`, the AI's response; in Cowork, `otlpContentCapture` with `userPrompts` and `assistantResponses`. The probe (`text-probe/1`, below) says which one is missing.

### `telemetry-mapping/1`: the generic adapter mapping

A JSON; a new destination is a new mapping, with no code. Paths are strings with `/` between the keys (`attributes/session.id`), or lists of keys; a numeric key at a level that is a list is the index.

| Key | What it is |
|---|---|
| `schema` | `"telemetry-mapping/1"` |
| `description` | optional, free text |
| `origin` | `{folder, files}`: the folder (or the adapter's `folder` parameter) and the file pattern, relative to it (default `*.jsonl`, without `..`). `.jsonl` and `.ndjson` are one object per line; `.json`, a single value or one object per line |
| `list` | optional: the path of the event list inside each object |
| `fields` | `session`, `person` (a path or a list; the first one present applies) and `time`, required; **one** of `role` (with `roles`) or `event` (the event name as Claude's telemetry states it); optional `text`, `tool`, `input`, `output`, `success`, `sequence`, `surface`, `attributes` (an object passed through whole) and `extras` (`{attribute: path}`) |
| `roles` | with `fields.role`: `{person: [...], ai: [...], tool: [...]}`, the field values in each role. The same value in two roles is rejected; a value outside becomes `other`, which the core counts and leaves out |
| `time` | `iso` (default), `unix_s`, `unix_ms` or `unix_ns` |
| `surface` | `{fixed: <surface>}` or `{values: {<field value>: <surface>}}` (the latter requires `fields.surface`) |

A record without a session belongs to another signal and is left out; with a session and without a readable time, the read fails loudly. No error message carries a field value: only the key, the file and the line. A session that does not belong to a single person comes out without an identity, and collection leaves it out. The person fields are looked at together: two people in the same field, two in different fields without a record linking them (A in one field and B only in the other), or the person's message without any person field. A record without a person field that is not the person's message (the AI's response, the tool) stays in the owner's session.

### The telemetry configuration

In the job configuration, the `telemetry` key (or a JSON file with it, the job's `telemetria` parameter):

| Key | What it is |
|---|---|
| `adapter` | the name of a file from `platform/monitoring/adapters/` |
| `params` | the adapter's arguments (the folder, the **names** of the credential variables, `var_*`). A parameter that looks like a secret (token, password, key, credential, auth, pwd, pass, dsn, salt, cookie, pat...) and does not start with `var_` rejects the configuration, without stating the value; the value of a `var_*` must be a variable name (letters, numbers and `_`), never the secret |
| `mapping` | only for `generic`, and required there: the `telemetry-mapping/1`, inline or in a file (a relative path starts from the configuration file's folder) |

And the configuration's `language` key (`pt` by default, or `en`; a key missing in `en.json` falls back to `pt`) chooses the `texts/` file for the messages that a person or the company reads.

With `telemetry` and the roster, the job builds the source (`sources/config.build`), lists the sessions of each identity in the roster (with the `other_identities`) and fetches only those. Telemetry without the roster does not turn on: without a roster, nothing is collected. The source is built in the collection part, after the roster and the purge: a rejected configuration (or a mapping that cannot be read) fails only the collection (`falhas.coleta`, only the error type), and the roster, the deletion and the purge run. **The salt** of the pseudonym is read whenever there is someone to pseudonymize (the roster or the practice); without it, the roster is closed and nothing is collected.

### `text-probe/1`: the proof that the text comes

`sources/probe.probe(monitor, identidade, inicio, fim, idioma)` reads up to 5 sessions of the person and checks whether **both** messages come: the person's message and the AI's response. It returns `{schema, ok, person_text, assistant_text, sessions_read, surface, enable, message}`: the two messages say what came, and `enable`, which telemetry option to turn on, by surface, read from the assistant profile (`content_options`; a surface outside the profile gets those of all of them; with no option in the profile, `enable` comes empty and the message only says that the text needs to be turned on); `message` comes from the texts, in the configuration language. It never carries the conversation text or the identity.

## The profiles (framework phase 3)

The core has no tool name, product surface name or plugin name. They come from two files in `profiles/`, read the first time they are used (`contract.profile`), and swappable through `contract.use_profiles`:

**`assistant-profile/1`** (`profiles/assistant.json`, Claude's):

| Key | What it is |
|---|---|
| `surfaces` | the assistant's surfaces; the core adds `other` and `synthetic` |
| `tools` | `{read, write, send, delegation}`, each the list of names. The effect is checked in this order: write, delegation, send, read; a name outside all of them is `execution` (when in doubt, it has an effect) |
| `send_by_name` | `{prefix, contains}`: a tool with the prefix and one of the words in its name is a send |
| `fields` | `{file, content}`: the fields of the tool input with the file name and with what it writes or sends |
| `content_options` | optional: `{person_text, assistant_text}`, each `{superfície do perfil: [opção]}`, what to turn on in the assistant's telemetry for the text to come (the text probe reads from here), plus a `description` with the sources |

Who reads the assistant profile, besides `contrato` and `juiz_pessoas`: `judge_common._teto` (the `delegation`: the request to the subagent goes with the message cap), `descoberta` (the tools that only read, `read` minus the write, delegation and send ones, and the `fields.file`: the result of reading a file the person named counts as theirs), the text probe (`content_options`) and the synthetic source (a surface outside the profile comes out `other`). A guard (`test_m26_perfis.Guarda`) rejects profile names in every `.py` of the module outside `adapters/`, with the listed exceptions and the reason for each.

**`consumer-profile/1`** (`profiles/consumer.json`, the BEP's):

| Key | What it is |
|---|---|
| `prefix` | the prefix of the plugin's skills (`<plugin>:`); the typed command is `/<prefix><skill>` |
| `steps` | `{skill: etapa de 1 a 6}` (the D84 table, above) |
| `resume_skill` | the skill that resets the step, or null |
| `judge_agent` | the agent that the people judge's session mode asks to open, or null |

Without a consumer (`use_profiles(consumer=False)`), no event has a step. The old names (`people_judge.SO_LEITURA`, `GRAVA`, `ENVIA`, `DELEGA`, `CAMPOS_DE_ARQUIVO`, `CAMPOS_DE_CONTEUDO`) remain as attributes, computed from the profiles; with the default profiles, the values are the previous ones, and the previous `person-consolidated/1` and `conversation/2` are still accepted. A profile out of format is rejected (`ProfileRejected`) stating the field, never the value.

**Every copy of the module carries `profiles/`** next to `contract.py` (`contract.PROFILE_FILES`), including the copy that a consuming plugin's package carries: there is no built-in default, on purpose, because the names would return to the core. Without the file, the first use fails loudly (`ProfileRejected`, stating `profiles/<qual>.json`). A test (`test_m26_perfis.Copia`) assembles the package pieces in a separate folder and proves both sides.

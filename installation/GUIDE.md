# Admin guide: the people behaviors module

This guide is for the Installation admin. It says what the module's job writes, what it protects and how to run a deletion. The step-by-step configuration (the telemetry destination, the company account, the schema, the salt) is in this repository's `configure` skill.

## 1. The load job

It is a data platform job, with the code from `platform/people/` and the interface from `platform/monitoring/`. It runs with the Installation's **service identity**, in a **dedicated schema**, and reads from the platform's secret store:
- **the salt**, which generates each person's pseudonym. The job reads it whenever there is someone to pseudonymize (the roster); without it, the roster is closed and nothing is collected;
- **the model credential**, only in `api` mode (the model through the company account). It stays in the job's environment only during the load, in the variable that the model configuration names.

Only the admin writes these secrets, in a separate terminal, and no one reads the value. The secret store names are deployment variables, not run parameters: whoever runs the job does not change the secret store.

**The model:** in `session` mode (the default), the session of whoever operates judges and answers the discovery between one load and the next. In `api` mode, the job judges the conversations that the collection kept and runs the discovery during the load, up to the budget, and the usage of each run goes to `load_cost`. The budgets (`judge_token_budget`, `discovery_token_budget`) are ceilings, also with calls in parallel: each call reserves a safe estimate of its size before it goes (the request's characters divided by 2, plus the model's output cap, `max_tokens`) and does not go when it does not fit, so a load ends a little under the budget; what was left waits for the next load. Only a call that spends more than its estimate (text with more than one token every two characters, such as emoji or Asian scripts) can pass the ceiling, by that difference.

**The schedule is deployed paused** and stays that way until the admin turns it on.

## 2. The 16 tables

Table and column names are in English, short and identical for the same concept across all tables. The semantic layer descriptions are in Portuguese and in English. The job creates the ones that are missing, all with a semantic layer (`platform/people/semantics/`):
- **the catalog:** `behavior_catalog`, the people behaviors;
- **the three individual tables**, by pseudonym only: `person`, `judged_conversation` and `person_behavior_observation`;
- **the two company tables**, with no person, with small groups suppressed: `company_behavior_practice` (how often each behavior is practiced when its situation appears, per conversation and per person) and `company_coverage`;
- **the human audit of the judge:** `judge_audit`, with no person: per month and behavior, how often an authorized person agreed with the judge on a blind sample (§3, "The human audit of the judge");
- **the effect of the enablement actions:** `enablement_action_effect`, with no person: per action the enablement team recorded, the team's and the company's practice frequency before and after, and the difference (§3, "The enablement actions");
- **the six control tables:** the load (`load_state`), the rejected rows (`load_rejected`), the sessions a source could not deliver yet (`session_retry`: tried again on each run, rejected after `session_retry_runs` failed runs, and included in the deletion), the proof of deletion (`deletion_log`, §4), the log of each individual read (`individual_access_log`) and the cost of each month (`load_cost`);
- **the three discovery tables:** `new_behavior` (the new behavior) and `new_behavior_variation` (its variations, with the description, the side, good or risky, and how many times each one appeared, per month and in the window, with suppression on write), which the enablement team reads, with no person or conversation, and `new_behavior_observation`, individual, which is included in the deletion.

**The k for variations** (`discovery.k_variations` in the job configuration; default 3, the same as for the new behavior, to be confirmed by the product owner): a variation with fewer than *k* distinct people is published without numbers in `new_behavior_variation`. Only 3 or more is accepted. With 5, almost every variation of a new behavior with 3 to 4 people is hidden. The deployment example has no variable for it: the default applies.

**The company tables' two keys** (in the job configuration, and in the `configure` skill's configuration, which passes them to the deployment as `--var min_group_size=…` and `--var aggregate_window_days=…`; empty keeps the default):
- `min_group_size`: the minimum group for any company number, in the company tables and in `load_cost`. An integer, 3 by default; an Installation may raise it, never lower it;
- `aggregate_window_days`: the window of each month, in days, ending on the month's last day. An integer from 1 up, 90 by default.

Every load recomputes the company tables for every month that has a judged conversation (and every month they already have), from the individual tables, and replaces those months' rows. The same individual tables give the same rows.

**Updating an Installation whose storage an earlier version of the job wrote.** The job never deletes or recreates a table by itself: before writing anything, it stops with a message naming the table, and the admin acts in the schema, then runs the job again.
- `behavior_catalog` and `company_behavior_practice` changed columns ("is from an earlier load version"): drop both; the next load creates them again and refills them, the catalog from the catalog and the company table from the individual tables, for every month;
- `company_behavior_practice` gained the `practice_frequency` column (practiced over judged, the c1 dashboard's main measure): a table written before it stops the job the same way ("is from an earlier load version"). Drop it; the next load creates it again and refills every month from the individual tables, so nothing is lost. Views or data assistant instructions that read the table by column keep working; one that selects `*` in a fixed order should be checked;
- `enablement_action_effect` now compares `practice_frequency`, and its four columns were renamed from `team_rate_before`, `team_rate_after`, `company_rate_before`, `company_rate_after` to `team_frequency_before`, `team_frequency_after`, `company_frequency_before`, `company_frequency_after`: a table with the old columns stops the job the same way ("is from an earlier load version"). Drop it; the next load writes it again whole from the actions file, so nothing is lost, and every effect is then measured with the frequency. A view or data assistant instruction that reads the old column names must be updated;
- `person_level`, `company_level` and `company_training_focus` are no longer written ("the load no longer has it"): drop all three. `person_level` holds rows by pseudonym that a deletion request no longer reaches, so it must not stay.

**Every measure states what it does not measure:** it is not tested proficiency, performance or business value. This goes into the column comment, which the data assistant reads.

## 3. What it protects

- **What it does not keep:** name, e-mail and conversation text, except for the excerpt below. Free text is turned off. A row outside the contract goes to the rejected rows with a closed code, never with the value.
- **The mask before analysis:** the conversation is masked before the judge or the discovery read it, with the names from the Installation's local list; anything from the list that remains after the mask keeps the conversation out.
- **What goes to the AI:** each call to a model, what it sends, what never goes and the key that turns it off are in [`docs/ai-data-flow.md`](../docs/ai-data-flow.md).
- **The salted pseudonym:** the person only appears by pseudonym.
- **The minimum group:** the company tables suppress small groups.
- **The excerpt and the rationale:** `person_behavior_observation` and `new_behavior_observation` carry the quoted excerpt (`evidence`, up to 200 characters) and its rationale (`rationale`). Both come from the masked conversation and go through the mask and the forbidden terms again during the load; text with a term comes out null. They expire with the `retention.texts_days` retention (default 180, counted from the day of the conversation), and the row, with the codes, stays. The critical risk pattern has neither text.
- **The individual texts switch** (`individual_texts`, a deployment variable; in the example, `--var individual_texts=no`): on by default in this repository. Turn it off when the Installation promises employees "only summed numbers": the excerpt and the rationale come out null in both tables, and what was already written becomes null in the next run.
- **Restricted access:** the admin restricts access, on the platform; the job restricts nothing. All tables go to the same schema, and whoever reads the schema also reads the individual tables. Choose one of two paths:
  - **per-table permissions:** only the individual read group reads the three individual tables and `new_behavior_observation`; the enablement team reads only the company tables, the discovery tables without people and the catalog;
  - **or a schema for the module only,** read only by the individual read group, with the company tables exposed to the team through views in another schema.
- **No consent** (see the `README.md`): the scope is the company roster. Outside it, nothing is collected; with the person's `since`, nothing from before it. What the company owes its employees (notice, legal basis) is a matter of its own policy, outside the module.

**The restricted storage** (the `restricted` parameter) keeps the masked conversations the judge reads, the judge's working folder and the result of each individual read, per day and per person. The load deletes what is past its deadline. If it is empty, the storage is left out, and so are the conversations. Its folders are `conversations/`, `judgments/`, `queries/`, `cost/`, `discovery/` and `audit/` (the layout is in `platform/people/FORMAT.md`).

**The human audit of the judge** (`audit_sample_size` in the job configuration: the items of each month's sample, an integer from 0 up, 50 by default; 0 draws no new sample). Every month, a person the Installation authorizes re-judges a blind sample of the judge's verdicts, and `judge_audit` shows how often they agreed:
- **how the person receives the sample:** after a month ends and `month_freeze_days` pass, the load writes `audit/<YYYY-MM>/sample.json` in the restricted storage. Each item has only an opaque id, the behavior, its title and definition, and the masked excerpt: never the judge's verdict or reason, the person's pseudonym, the team, the day or the conversation. The items are drawn by hash, the same share for every behavior and a few from each verdict inside it, and come in an order that does not reveal either. The admin hands **only `sample.json`** to the auditor; `key.json`, next to it, is the job's own check and stays in the storage. Whoever reads the individual tables can link an item id back to its row, so the auditor must not have them at hand while answering;
- **how they answer:** the auditor writes `audit/<YYYY-MM>/answers.json` next to it, one JSON object, item id to `practiced`, `missed` or `na`; not every item needs an answer. The next load checks the whole file: an unknown item or another value refuses it, with a fixed message naming only the month (`failures.audit`), and the table is not written in that load. Fix the file and run again;
- **who can see what:** only the auditor and whoever already reads the restricted storage see the sample, which carries excerpts. Choose an auditor allowed to read excerpts, and one who does not know the people (the excerpt is masked, not anonymous). `judge_audit` has no person and goes to the enablement team like the company tables; the c1 dashboard shows it in "Human × AI agreement", marked as a code count. With fewer audited items than `min_group_size`, the agreement rate is null (`few_items`);
- **privacy:** the audit only runs with `individual_texts` on; turning it off deletes the sample files, empties the table and the load reports a fixed warning. A month's folder goes with `retention.texts_days`, counted from the month's last day; an item whose excerpt expired keeps its answer but loses its text, and an item whose person asked for deletion leaves the sample and the count.

**The enablement actions** (`enablement_actions` in the job configuration: the path of a JSON file, outside git; empty, no actions). When the enablement team acts on a recommendation, it records the action, and the dashboard later shows whether the team's practice changed more than the company's:
- **how the team records an action:** one entry per action in the file, `{"schema": "enablement-actions/1", "actions": [{"team": "<team_id>", "behavior": "<behavior>", "date": "YYYY-MM-DD", "description": "<what was done>"}]}`. Use `"dimension": "<dimension>"` in place of `behavior` for a whole dimension. The team is the roster's `team_id`; the description is up to 200 characters and goes to the table as written: never put a person's name in it (only an e-mail is refused). Keep adding entries; never edit the date of one already measured;
- **what the load checks:** the whole file. An entry with a team not in the roster, an item not in the catalog, an invalid date or a date after the load's `as_of` refuses all of it, with a fixed message naming the entry number and the rule (`failures.enablement`); the table is emptied (on any other failure of this part too) and the rest of the load goes on. Fix the file and run again;
- **what it compares:** the team's and the company's practice frequency (`practice_frequency`: of the conversations judged, in how many the good practice showed up) in the whole calendar month before the action's month, and in the month that holds the day `action_wait_days` after the action (30 by default). Until that month ends, the action is `waiting`; if any of the four frequencies is missing (a small team, complementary protection, a behavior in calibration, or no conversation judged in the month), it is `too_little_to_conclude`, with no number. The effect is the team's change minus the company's, in percentage points: a comparison, not a proof that the action caused it;
- **where it shows:** `enablement_action_effect` has no person and goes to the enablement team like the company tables; the c1 dashboard shows it in "Actions and effect", marked as a code count. The deployment example has no variable for the file yet: set `enablement_actions` in the job configuration.

**Updating an Installation whose restricted storage an earlier version of the job wrote.** The job never renames a folder or a file by itself: when it finds one under an earlier name, it stops before writing anything, with a message listing each one to rename and its new name, in the order to do it. The day, person, conversation and dimension folders appear as placeholders (`<day>`, `<person_id>`, `<conversation_id>`, `<dimension>`): do the rename in every folder the placeholder stands for. Rename them in the storage, then run the job again. The message has names only, never an id or a file's content. A discovery round left unfinished (a folder under `discovery/runs/`) keeps, inside its request lists, the paths under the earlier names: delete that round's folder instead of renaming inside it, and the next load opens a new round.

**The discovery:** with the restricted storage and the roster, each load advances the open round as far as it can, or opens one with the conversations that arrived since the last sample. With no model turned on in the job, it is session mode: the session writes the answers between one load and the next. The round ends without consolidating when its oldest conversation passes the retention.

**`synthetic` is only for the demonstration,** in a destination without real discovery: the fictitious people enter the individual tables and the aggregates.

**The cost** (`load_cost`): the value is the API price from the Installation's price table (the `prices` parameter; if empty, the tokens stay and the cost is empty), not the invoice. Only the month total is published; a month with fewer people than the minimum group (`min_group_size`, 3 by default) is fully suppressed. The total comes out after the month closes, with the grace period (`grace_days`, default 7).

## 4. A person asks to delete what the module kept

The request goes into the roster in the person's `erase` field, with the date of the request (`YYYY-MM-DD`). Collection for the person stops, and they leave `person`. The next load:
- removes the person's rows from the three individual tables and from `new_behavior_observation`, and their files in the restricted storage (the conversations, the queries, the judge's working folder);
- clears the history of the individual tables and also of the derived ones, which do not have the person but counted them (the two discovery tables, the two company tables, `judge_audit` and `enablement_action_effect`);
- takes the person's items out of the audit samples (their ids go to `removed`) and out of `judge_audit`;
- leaves the row in the access log, but without the pseudonym;
- writes the proof to `deletion_log`, without saying whose it was. The derived tables go into `affected_tables`.

**What is republished after a deletion:**
- **the company tables** are recomputed on every load, every month, so the count without the person comes out at the same load that removes them. Small cells stay suppressed;
- **the discovery** is only republished when a round consolidates, and the month rows of `new_behavior_variation` follow the month rule: a month closed for more than `month_freeze_days` days freezes and is published as it was. The count without the person comes out in the next consolidation, mixed with the new conversations;
- **the history of the derived tables** is cleared on every load, with the platform's retention, so that the version from before each publication also disappears.

`month_freeze_days` is in the job configuration (an integer from 0 up) and applies to the discovery only. The deployment example has no variable for it, so the default applies.

**The remaining risk** (to be confirmed by the product owner):
- Someone who saw the company dashboard before the deletion and sees it right after can compare the two numbers. Small cells remain suppressed, and a load usually also brings new conversations.
- A frozen discovery month keeps the count with the person forever: only the sum, never the person.
- If no discovery round consolidates (no new conversation, no sample, or waiting for the session), the published discovery keeps the count with the person until the next consolidation. Behavior drafts, in the restricted storage, follow the same deadline.
- The closed-month rows of `new_behavior_variation` freeze. The variation's window total and the open-month rows continue to be recalculated at each consolidation, like the new behavior itself.
- Until the retention passes, the version from before the publication can be read through the history.

**The deadline:** if the platform keeps previous versions of the tables, the deleted row can still be read through the old version until the history is cleaned up.
- When the table only marks the row as deleted, without rewriting the file, the cleanup starts by rewriting it. The adapter reads this from the table itself.
- The load does the cleanup on the deletion and on every following run, until it confirms, even if the person leaves the roster.
- The cleanup uses **the retention the platform already has** (`history_retention_hours`, default 168), and never forces it to zero or changes a table property. If the table has a longer retention, the table's applies.
- **The pseudonym in the metadata:** the table's transaction log keeps the minimum and maximum of each column per file, including the pseudonym, for the log's retention period, and the cleanup does not shorten that. The deadline is the longer of the file retention and the log retention.

**Do not remove the deletion request from the roster before `purge_confirmed_at`.** If the request was removed earlier, the summary shows `incomplete_deletion` and the job fails: put the request back in the roster, **with the same request date** (`erase`), and run the load.

**Changing the salt with a deletion request not yet done:** the pseudonym changes with the salt, and the rows written with the old one stay. Before changing the salt, run the load with all deletion requests in the roster and wait for the `purge_confirmed_at` of each one.

**The two deadline columns:**
- `purge_by` is the estimate: the deletion, plus the retention (the longer of the file retention and the log retention), plus one day, if the load runs every day. If the company's policy promises employees a deadline, it has to fit within this one.
- `purge_confirmed_at` is the proof: the first cleanup after the retention has passed since the rows were removed (`rows_deleted_at`).

On a platform without history, both columns show the deletion itself.

## 5. The deployment example

The `installation/example-databricks/` folder is an example for a specific data platform:
- the `databricks.yml` bundle, with `validate`, `deploy` and `run behaviors_load`, and the Installation names in `--var catalog=<catalog> --var schema=<schema>`;
- the run parameters: `synthetic`, `input`, `as_of`, `reread`, `rejudge`, `session_retry_runs`, `retry_rejected_sessions` (`yes` asks again, in that run, for the sessions `session_retry` rejected), `restricted`, `history_retention_hours`, `prices`, `grace_days` and `divergence_threshold`, plus the collection ones (`roster` and `telemetry`, below);
- the secret store names (`--var secret_store=… --var salt_key=… --var model_key=…`);
- what comes from the configuration: `individual_texts`, `language`, `min_group_size`, `aggregate_window_days` and the paths, in a volume and outside git, of the files the job reads (`forbidden_terms`, `roster`, `telemetry`, `local_list` and `model`). The `for-job` of the `configure` skill assembles these variables, the schema ones and the secret store ones, and the content of the files (the roster and the local list are copied by the admin from where they live);
- **the local list** (`--var local_list=…`): the copy, in the restricted volume, of the list of values that must not remain after the mask (`{names, users, emails, organizations}`, each a list of strings). The names go to the collection mask; the whole list goes to the check after it, and a conversation with a leftover stays out of the load, counted in `mask_leftovers`. If it is out of format, the job fails before reading (`ler a lista local: ValueError`). If empty, only the default mask runs;
- only the people module, the monitoring interface and the format validator are uploaded to the workspace. A test checks the list.

**Collection through telemetry:** two JSON files in a restricted volume, never in git:
- `roster`: the list of people in scope, each `{identity, other_identities, team_id, since, erase}`;
- `telemetry`: `{adapter, params, mapping}` (the format is in `platform/people/FORMAT.md`, "The telemetry configuration"; it is the same `telemetry` section as in the skill configuration). The adapter is one from `platform/monitoring/adapters/`: `otlp_file` for the OpenTelemetry file export, `generic` with a mapping for any other JSON (with the `surface` stated). No secret goes in the parameters: only the name of the variable that holds it.
  For an AI tool other than Claude, see section 6.

Both paths are deployment variables (`--var roster=… --var telemetry=…`) and become the defaults of the run parameters: the daily schedule collects without `--params`. With both, the job lists the sessions of whoever is in the roster and fetches only those; telemetry without the roster does not turn on. **Conversation text only comes with the telemetry option turned on** (in Code, `OTEL_LOG_USER_PROMPTS=1` and `OTEL_LOG_ASSISTANT_RESPONSES=1`; in Cowork, the managed key `otlpContentCapture` with `userPrompts` and `assistantResponses`; without these, only metadata arrives). Tool use, which several behaviors read, needs `OTEL_LOG_TOOL_DETAILS=1` in Code and `toolDetails` in Cowork; the tool output itself only comes with tracing turned on plus `OTEL_LOG_TOOL_CONTENT=1`. On an Enterprise plan, the Compliance API is a richer alternative source: it returns the chats and the local Code and Cowork sessions with the assistant's answers. The probe (`platform/people/sources/probe.py`) reads one session and says which option is missing; the `configure` skill runs it in the real verification.

**The model through the company account:** `--var model=<JSON in a volume>` (the `model` section of the configuration: `mode`, `provider`, `credential_variable`...) and `--var model_key=<key in the secret store>`. In `api` mode, the job reads the credential from the secret store and puts it in the environment only during the load; if the key is missing, it fails before reading (`connect model: ValueError`). If empty, or in `session` mode, the run writes the `no_usage` row in the cost table. The first run in `api` mode calls the model and has a cost: only with the product owner's OK.

## 6. Another AI tool: the telemetry options and the assistant profile

The module comes ready for Claude. To read another AI tool, three things must be in place:

1. **a source**: where the module reads that tool's telemetry (6.1);
2. **the tool's options turned on**, so that the text and the tool use reach the telemetry (6.2);
3. **an assistant profile** that tells the module what that tool calls each thing (6.3).

**Who does what.** The admin writes three JSON files: the `telemetry` file, the profile and, for some sources, a mapping. Two steps need a developer or the data platform team: setting up the export of the tool's telemetry to files (6.1), and a new adapter when the tool has telemetry only behind its own API or in a file layout the sources below cannot read ([`platform/monitoring/adapters/README.md`](../platform/monitoring/adapters/README.md)). To check the files before deploying (6.4) you need Python 3.9 or newer and a copy of this repository; nothing else is installed.

### 6.1 The sources and what each captures

Each source is an `adapter` in the `telemetry` file of section 5. That file, like the roster, sits in the restricted volume: a storage folder that only the admins can read, never in git. Whatever the source, the module only gets what the tool sends: with no text, there is nothing to judge.

| Source | Use it when | What it captures |
|---|---|---|
| OpenTelemetry file export (`otlp_file`) | the tool sends OpenTelemetry logs. The data platform team points them at an OpenTelemetry collector that writes them as JSON files to a folder (the collector's file exporter) | each event of a session: the person's message, the AI's answer, each tool call with its input and result, the permission decisions, the subagents that finish, and the token use. The tool must put `session.id` and `service.name` on each event under exactly these names. The person comes from `user.email`, `user.account_uuid`, `user.account_id` or `enduser.id` |
| Any JSON or JSONL files (`generic`, with a mapping) | the tool, or an export of it, writes its events as JSON in a folder, with its own field names | what the mapping points at: the session, the time and the person (required), who speaks (the person, the AI or a tool), and optionally the text, the tool, its input and output, and whether it worked. The mapping must state the surface. Its format is in `platform/people/FORMAT.md`, "`telemetry-mapping/1`" |
| A model-tracing service (`langfuse`) | the tool's telemetry goes to that tracing service | a person's sessions (the traces with their user id) and, for each, the observations with their input and output. Not yet checked against a real instance of the service |
| The Compliance API (Claude Enterprise plans) | the company has a Claude Enterprise plan | the chats and the local and remote sessions, with the AI's answers and the tool results. Being added |

The `telemetry` file for each source (the folders are examples):

```json
{"adapter": "otlp_file", "params": {"folder": "<the restricted volume>/telemetry"}}
```

`otlp_file` also accepts `person_fields`, the list of attributes that carry the person (by default the four above), and `files`, the file pattern (by default `*.json*`).

```json
{"adapter": "generic", "params": {"folder": "<the restricted volume>/telemetry"}, "mapping": "mapping.json"}
```

The mapping path is relative to the `telemetry` file's folder. A fictitious mapping, for a tool that writes one JSON object per line:

```json
{
  "schema": "telemetry-mapping/1",
  "origin": {"files": "*.jsonl"},
  "fields": {"session": "conversation_id", "person": "user/email", "time": "ts", "role": "role",
             "text": "content", "tool": "tool/name", "input": "tool/args", "surface": "app"},
  "roles": {"person": ["user"], "ai": ["assistant"], "tool": ["tool"]},
  "time": "iso",
  "surface": {"values": {"editor": "ide", "desktop-app": "desktop"}}
}
```

Each path names a field of the tool's records, with `/` between levels (`user/email` is the `email` inside `user`). The `surface.values` turn the tool's values into the profile's surfaces (6.3).

```json
{"adapter": "langfuse", "params": {"var_public_key": "LANGFUSE_PUBLIC_KEY", "var_secret_key": "LANGFUSE_SECRET_KEY", "var_host": "LANGFUSE_HOST"}}
```

The three `var_*` values are the names of the environment variables that hold the keys and the service address (these are the defaults); the keys themselves stay in the secret store.

No credential goes in the `telemetry` file: only the name of the environment variable that holds it.

### 6.2 What to turn on in the tool

Most AI tools record only counts by default. Look in the tool's telemetry documentation for the options that send:

- **the person's message** and **the AI's answer**, as text: without both, the conversation arrives without words and no behavior can be judged;
- **the tool details**: which tool the AI used and with what input. Several behaviors read them;
- the tool output, if available (optional; some behaviors read more with it);
- on every event: the **session id**, the **person** (an e-mail or account id the roster knows) and the **service name**, which tells the surface.

Write these options in the profile's `content_options` (6.3): the probe (`platform/people/sources/probe.py`), which the `configure` skill runs in the real verification, then names the missing one. Claude's options are in section 5.

**Finding the tool's names.** The profile needs the names the tool itself uses. With the options on, use the tool for a few minutes (load a skill, run a command, read a file), then open one exported file in a text editor and look for:

- the service name (`service.name`, or the field the mapping reads as the surface): one value per surface;
- the event names (`event.name`, or the role field): the person's message, the AI's answer, a tool call;
- the tool name of each call (`tool_name`) and the keys inside its input (`tool_input`): these are the names for `tools` and `inputs` in 6.3;
- your own `session.id`, to check one session in 6.4.

The tool's telemetry documentation usually lists the same names; write the pages you read in the profile's `description`.

### 6.3 The assistant profile

The profile is the file `platform/people/profiles/assistant.json`. The module reads only this one file, so **a profile for another tool replaces Claude's**: one Installation reads one tool. Edit it in your copy of this repository before deploying, because the deployment uploads the module with it. The full format is in `platform/people/FORMAT.md`, "The profiles"; the fictitious example at the end of this section passes the module's checks.

Outside the `telemetry` section, the profile states:

- `surfaces`: the short names of the places where the tool runs. Lowercase letters, digits and `-` only, starting with a letter (for example `ide` and `desktop`); not `other` or `synthetic`;
- `tools`: the tool names by effect, with all four keys `read`, `write`, `send` (for example e-mail or chat) and `delegation` (handing work to a subagent), even when one has an empty list; a name in none of them counts as running something;
- `send_by_name` (optional): a name prefix and words that make a tool count as sending;
- `fields` (optional): which input fields hold a file path (`file`) and written content (`content`);
- `content_options` (optional): for `person_text` and `assistant_text`, the option to turn on per surface (6.2).

**The `telemetry` section** tells the monitoring part how to read the tool's telemetry. Write it in this order:

1. **`surfaces`**: for each surface, the `service.name` values that the tool's telemetry carries: `service_names` for exact values, `service_contains` for a part of the value, written in lowercase. Prefer `service_names`: the list of a person's sessions recognizes only exact values. Each surface here must also be in `surfaces` above.
2. **`tools`**: the tool's own name for each thing the module recognizes. Leave out what the tool does not have; a tool name may sit in one concept only; a tool not listed is read as an ordinary call.

   | Concept | What it is |
   |---|---|
   | `skill_use` | the AI loads a skill (a stored set of instructions) |
   | `subagent` | the AI hands a task to a subagent |
   | `question_to_person` | the AI asks the person a question with options to pick |
   | `external_tool` | a tool from an external server (for example an MCP server) |
   | `file_access` | reads or writes one file |
   | `file_search` | searches files by a pattern |
   | `shell` | runs a command |

3. **`inputs`**: for each concept listed in `tools`, which input field of the tool carries each piece. Every field below is required for a concept you listed. When the tool uses more than one name, list them all: the first that has a value wins.

   | Concept | Fields |
   |---|---|
   | `skill_use` | `name` |
   | `subagent` | `type`, `description`, `request` |
   | `question_to_person` | `questions`, `question`, `header`, `options`, `label`, `description`, `multiple`, `answers` |
   | `external_tool` | `server`, `tool` |
   | `file_access` | `file` |
   | `file_search` | `pattern`, `path` |
   | `shell` | `command` |

4. **`external_tool_name`** (required with `external_tool`): how to write an external tool's real name, with `{server}` and `{tool}` in it, for example `"ext__{server}__{tool}"`. **`generic_names`** (optional): tool or agent names that say nothing about the task, such as `custom`.
5. **`events`** (optional): when the tool names its events differently, `{the tool's event name: the module's event}`. Write only the last part of the tool's name (after the last dot). The module's events are:

   | Event | What it is |
   |---|---|
   | `user_prompt` | the person's message to the AI |
   | `assistant_response` | the AI's answer |
   | `tool_result` | a tool call and its result |
   | `tool_decision` | the permission decision on a tool call |
   | `subagent_completed` | a subagent finished |
   | `api_request` | one request to the model, with tokens and cost (usage only) |

6. **`attributes`** (optional): when the tool names its attributes differently, `{the tool's attribute name: the module's name}`. The module's names: `prompt` (the person's text); `response` (the AI's text); `tool_name`; `tool_input`; `tool_output`; `success`; `error`; `decision`; `agent_id`; `parent_agent_id`; `agent_type`; for usage, `model`, `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_creation_tokens` and `cost_usd`. The full list is `ATTRIBUTES` in `platform/monitoring/telemetry.py`. The session, the person and the service name are found before any rename, so they cannot be renamed here: with `otlp_file` the tool must send `session.id` and `service.name` itself (the person through `person_fields`); with another name, use `generic` and point its mapping at the tool's fields.
7. **`description`** (optional): the pages of the tool's documentation you read, with the date.

A fictitious example, for a tool that runs in an editor and on the desktop:

```json
{
  "schema": "assistant-profile/1",
  "description": "Example Assistant, a fictitious AI tool: where it runs and what each of its tools does.",
  "surfaces": ["ide", "desktop"],
  "tools": {
    "read": ["read_file", "find_files", "load_skill", "delegate"],
    "write": ["write_file"],
    "send": ["send_email"],
    "delegation": ["delegate"]
  },
  "fields": {"file": ["path"], "content": ["text", "cmd"]},
  "content_options": {
    "person_text": {"ide": ["log_prompts = true"], "desktop": ["Settings > Telemetry > Include prompts"]},
    "assistant_text": {"ide": ["log_responses = true"], "desktop": ["Settings > Telemetry > Include responses"]}
  },
  "telemetry": {
    "description": "Sources: <the tool's telemetry documentation page>, read on <date>.",
    "surfaces": {
      "ide": {"service_names": ["example-assistant-ide"]},
      "desktop": {"service_names": ["example-assistant-desktop"]}
    },
    "tools": {
      "skill_use": ["load_skill"],
      "subagent": ["delegate"],
      "file_access": ["read_file", "write_file"],
      "file_search": ["find_files"],
      "shell": ["run_command"]
    },
    "inputs": {
      "skill_use": {"name": ["skill"]},
      "subagent": {"type": ["agent"], "description": ["title"], "request": ["task"]},
      "file_access": {"file": ["path"]},
      "file_search": {"pattern": ["glob"], "path": ["folder"]},
      "shell": {"command": ["cmd"]}
    },
    "events": {"prompt_submitted": "user_prompt", "model_reply": "assistant_response", "tool_finished": "tool_result"},
    "attributes": {"user_text": "prompt", "reply_text": "response"}
  }
}
```

### 6.4 Check it before deploying

A profile out of format stops the module with a message that names the wrong field, never a value. To see one real session read with the new profile, copy a few exported files to a folder on your machine and run, from the repository root, on a session of your own (6.2 says where to find its id; the output carries the conversation text, so use only your own):

```
python -I platform/monitoring/fetch.py --adapter otlp_file --profile platform/people/profiles/assistant.json --session <session id> --start 2026-12-01T00:00:00+00:00 --end 2026-12-02T00:00:00+00:00 --params '{"folder": "<the folder>"}'
```

For `generic`, the mapping goes inside `--params`: `--adapter generic --params '{"folder": "<the folder>", "mapping": {...the mapping...}}'`. The single quotes work in a macOS or Linux terminal; on Windows, run it in Git Bash or WSL, because PowerShell and cmd change the quotes.

The command checks the `telemetry` section first and stops on a wrong field. In what it prints:

- `level` `null` with `nothing_in_window` in `missing`: nothing was found. Check the session id and widen `--start` and `--end`;
- `level` `N1` or `no_content` in `missing`: the text did not come; turn on the options of 6.2;
- otherwise the session was read; the tool calls show the names you wrote in `tools`.

Then run the `configure` skill's real verification, which checks the whole configuration and runs the probe.

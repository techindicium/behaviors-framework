# Status

For whoever arrives now: what the framework does today, the decisions that hold, what is still calibrating and what comes next. How it works for a reader outside the project is in `README.md`; the contracts are in `platform/people/FORMAT.md`; the admin guide is in `installation/GUIDE.md`.

## What it does today

- **Collection from telemetry.** The job reads the conversations of the people in the company roster from the AI tool's telemetry, through `platform/monitoring/` (one adapter per source: the OpenTelemetry file export, a generic adapter driven by a `telemetry-mapping/1`, and the model-tracing one). Without a roster, nothing is collected. The text only comes when the tool's content option is on; the probe (`sources/probe.py`) says which option is missing.
- **The mask.** Every conversation is masked before any reading (names, e-mails, documents, numbers, credentials), in English and in Portuguese, and checked against the Installation's local list; a conversation with a leftover stays out.
- **The judge.** It judges the person, not the assistant, against the 10 behaviors of the catalog (`platform/people/catalog/`). The pre-filter, the clause check, the literal quote in the event and the second reading are code; the model only reads and answers. It runs in `session` mode (the operator's session answers) or `api` mode (the company's model account, inside the job, up to a token budget, with the cost per month in `load_cost`).
- **The tables, each with its semantic layer** (`platform/people/semantics/`): the catalog, three individual tables by pseudonym only, two company tables, the human audit of the judge (`judge_audit`), the effect of the enablement actions (`enablement_action_effect`), five control tables and three discovery tables. The model never writes a number in a table.
- **The company aggregates.** `company_behavior_practice` says, per month, team and behavior (or dimension), how often the situation of the behavior appears and how often it is practiced when it does, per conversation and per person; `company_coverage` says how many conversations were judged. Every load recomputes every month with a judged conversation, over the Installation's window (`aggregate_window_days`, 90 by default). Small groups are suppressed on write, with complementary suppression both among the groups of an item and between a dimension and its behaviors (whose counts add up to the dimension's), so that no sum or difference reopens a hidden cell. Deletion on request removes the person's rows, and the next load recomputes the company tables without them.
- **The discovery.** A sample of the conversations is read by blind agents (observer and skeptic) that do not see the catalog; a classifier compares what they found with the catalog. What repeats across people becomes a new behavior, good or risky, with its variations and counts, for the enablement team to decide.
- **The human audit of the judge.** Each month the load draws a blind sample of the judge's verdicts (`audit_sample_size`, 50 by default) into the restricted storage, with only the behavior and the masked excerpt; an authorized person answers it, the next load checks the answers and `judge_audit` counts the agreement per behavior, shown in the c1 dashboard. It helps decide when a behavior leaves calibration, without changing the rule (`platform/people/audit.py`).
- **The effect of an enablement action.** The enablement team records each action (a team, a behavior or dimension, a day) in a file the Installation points to (`enablement_actions`). The load compares the team's and the company's per-conversation practice rate in the calendar month before the action and in the month that holds the day 30 days after it, and writes the team's change minus the company's to `enablement_action_effect` (`waiting`, `too_little_to_conclude` when a cell is suppressed, or `measured`), shown in the c1 dashboard. A comparison, not a proof of cause (`platform/people/enablement.py`).
- **The dashboards.** The c1 behaviors dashboard for the data assistant (`dashboard/`, with ready queries and fictitious demo data) and the company training dashboard (`platform/people/training_dashboard.py`). A person's portrait shows only their own data. Both mark each part as the program's count or the AI's judgment.
- **What goes to the AI.** `docs/ai-data-flow.md` lists each call to a model (the judge and the discovery), what it sends, what never goes and how to turn it off; `tests/test_model_writes_no_number.py` proves that no number written by the model reaches a table.
- **The meter and the answer key.** `meter/` measures the judge against the constructed `people-v1` answer key (60 conversations, 6 per behavior); `generate.py --check` proves the key has not moved.
- **The installation.** The `configure` skill guides the setup in eight steps, ending in an end-to-end verification; `installation/example-databricks/` is a deployment example on a data platform, with the schedule deployed paused and the secrets read from the platform's secret store.

## Decisions that hold

- It is its own product and runs alone. Another product consumes it pinned to a commit, without an edited copy.
- No consent acceptance in the module: who is in scope is whoever the company puts in the roster, with an optional `since` and an `erase` request.
- No tool or vendor name in the core: names live in the adapters and in `profiles/assistant.json`; a guard in the tests checks it, with the known exceptions listed below under "To confirm".
- Tables and columns in English, short, one name per concept. The output texts live in `texts/pt.json` and `texts/en.json`; the Installation chooses `pt` or `en`.
- The catalog version looks only at the "Common rules" section of `CATALOG.md` and each `BEHAVIOR.md` without its title: changing a label does not trigger judging again.
- The excerpt and the rationale of each occurrence go to the individual tables, masked again on load, with restricted access and a retention (180 days by default); the Installation can turn the individual texts off.
- The company numbers (the company tables and `load_cost`) publish nothing below 3 people (`min_group_size`, `aggregates.K`); the discovery variations, below *k* = 3 (`discovery.k_variations`). An Installation may raise either, never lower it.
- The person's level is not measured: the framework reports practice per behavior, not a level per person.
- A closed discovery month freezes after `month_freeze_days` (7 by default) and is never republished; the company tables are recomputed on every load.

## Calibrating or provisional

- **The 10 behaviors are all `calibrating`.** A behavior in calibration decides nothing: it does not count in the portrait or in the dashboards. It becomes `measured` only when the meter passes the catalog threshold against the answer key; while the answer key is `not_validated`, that `measured` is provisional and carries the mark.
- **The answer key** `people-v1` is constructed and not validated.
- **The catalog version** is `209e84b627d6` (before it, `a8baab9c77be`). A change to the catalog notes here the version before and the version after (the `build-behavior` skill says when).
- **A storage written by the earlier job** (the test Installation's) does not load until the admin drops `behavior_catalog` and `company_behavior_practice` (changed columns) and `person_level`, `company_level` and `company_training_focus` (no longer written); the job stops and names each one (`installation/GUIDE.md`, §2). Its restricted storage does not load either until the admin renames the folders and files the job names (`restricted_layout.py`; `installation/GUIDE.md`, §3).
- **Not yet proven with real data:** the telemetry of a real Installation, the first `api` call to the model, the live connection of the c1 dashboard to the data assistant and the SQL dialect on the platform.
- **Thresholds chosen without a decision:** the dashboard's (50%, 60%, 8 points), 2 excerpts per person, 5 people to show excerpts (and their fixed 90-day window), `month_freeze_days`, the audit sample of 50.
- **The audit only samples verdicts with an excerpt:** a verdict without one (in the synthetic data, every `na`) is not audited, so a wrong `na` may go unseen; and the excerpt the judge quoted can lean the auditor toward its verdict.
- **The action effect is new:** the 30-day wait and the calendar-month windows were chosen without data; the deployment example has no variable for the actions file yet; the company comparison includes the team itself; and a measured effect can still move in a later load when conversations of its months are judged late (it is recomputed on every load, with no freeze).
- **Still in Portuguese:** the semantic layer descriptions (the `en` side is mostly empty), `meter/FORMAT.md`, the help and error messages of the command lines, the comments of the deployment example and some keys of the judge's dossier and of the dashboard data.

## To confirm (TO_CONFIRM)

- **The Code reader in `run.py`** (the reader of the Code transcripts and the session mode of the judge) still names the `code` surface and the transcripts folder in its own code instead of reading them from the profile. It is an exception of the guard in `tests/test_profiles.py`.
- **The assistant names in the monitoring core** (`telemetry.py`, `interface.py`, `fetch.py`, `usage.py`: the tools and the surfaces) move to the profiles; that is a change to the monitoring interface. They are exceptions of the same guard.
- **The discovery "window"** is every stored occurrence, not a fixed number of days.

## What comes next

1. An adapter for the Compliance API (Enterprise plan): chats and local and remote sessions, with the AI's answers and the tool results.
2. The telemetry options for AI tools other than Claude, in `installation/GUIDE.md`. How to add an adapter for another tool is in [`platform/monitoring/adapters/README.md`](platform/monitoring/adapters/README.md).
3. The first Installation with real telemetry beyond the test one, with the product owner.

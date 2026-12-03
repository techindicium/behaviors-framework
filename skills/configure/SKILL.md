---
name: configure
description: "Configures the people behaviors module in an Installation, with the admin, in eight steps (the language and the data platform, the identity and the secret store, the telemetry, the model, the roster, the mask and the texts, the job and the dashboard) and ends with an end-to-end verification. Use when the admin asks to install, configure or check the people module, or when the verification needs to run again."
---

# Configure the people module

You guide the Installation admin through the eight steps below, one at a time, and finish with the verification. The result is a configuration file (`people-config/1`) outside git, at `installation/local/configuracao.json`, based on the example `assets/config.example.json`. Whatever is not yet known stays `TO_CONFIRM`, never invented.

## Rules that apply to every step

- **You never choose for the admin** the data platform profile, the schema, the secret store or the source. Ask, show what you found and wait for the answer.
- **Secrets never pass through the conversation.** The salt, the platform token and the model credential are stored by the admin, in a separate terminal, directly in the secret store. The configuration keeps only the key name. Never read `.env`, `*.pem`, `*.key`, `credentials.json` or `secrets.*`, and never print a secret. `check` rejects any value that looks like a secret.
- **Nothing external without the admin's OK:** no deployment, no table created, no job run, no call to the model through the company account. You show the command and wait.
- **No real data** (name, email, conversation) goes into git. The roster and the list of forbidden values stay outside it.
- **No consent in this module:** the roster says only who is in scope. Do not ask for acceptance.
- After each step, run the checker and show what is still open:

```
python -I skills/configure/scripts/verify.py check --config installation/local/configuracao.json
```

It exits with 0 (ready), 1 (there is an error; fix it) or 2 (passes, with `TO_CONFIRM` fields).

## The eight steps

### 1. The language and the data platform

- `language`: the language of the module's outputs, `pt` (the default) or `en`. The texts live in `platform/people/texts/<language>.json` (`pt.json` and `en.json`, with the same keys); a key missing in `en` falls back to `pt`.
- `platform.profile`: the data platform access profile the admin uses. List the profiles the platform tool knows and **ask which one**; never choose on your own.

### 2. The service identity, the schema, the secret store and the salt

- `platform.service_identity`: the identity the job runs as (never the admin as a person).
- `platform.schema`: where the module's tables are created. Each table is created with the semantic layer (`platform/people/semantics/`).
- `platform.secret_store` and `platform.salt_key`: the secret store and the name of the key for the pseudonym salt. The admin creates the salt and stores it in the secret store in a separate terminal; the job reads it from the secret store on every run. Tell the admin that the salt does not change after the first load (changing the salt changes all pseudonyms).

### 3. The telemetry

Read `references/telemetry.md` before this step.

1. Find out with the admin where the conversation telemetry is (`telemetry_origin.where`): the monitoring tool, the file export, or a table in the data platform.
2. Request read access to it for the service identity (`telemetry_origin.access`: who granted it and when).
3. Fill in the `telemetry` section, in the format the job reads (`{adapter, params, mapping}`): the `adapter` is one of `platform/monitoring/adapters/`; the `params` are the adapter's own (the folder, the **names** of the credential variables, never the value); the `mapping` only for the `generic` one (the `telemetry-mapping/1`, whole or as the path of the file relative to the configuration folder).
4. Run the text probe in the real verification (below): the telemetry must bring the person's message and the AI's response, not just counts. Without the text, the probe says which option to turn on; the admin turns it on and runs it again.

### 4. The model

The `model` section is the one the job reads:
- `mode`: `session` (the default: the session of whoever operates reads the dossiers and writes the judgments) or `api` (the job calls the model through the company account, and the cost of each run goes to the cost table).
- In `api`: `provider` (the name of an adapter `platform/people/adapters/model_<provider>.py`), `credential_variable` (the **name** of the credential's environment variable), and the optional `judges`, `judge_token_budget`, `discovery_token_budget` (the discovery cap for the whole load; when it runs out, the round continues in the next load) and the adapter's own (`model`, `endpoint`, `max_tokens`...). Both budgets are ceilings, also with `concurrency` above 1: each call reserves an estimate before it goes (the request's characters divided by 2, plus the adapter's `max_tokens`) and does not go when it does not fit, so a load ends a little under the budget, not over it. The ceiling can only give way when a call spends more than its estimate (text with more than one token every two characters, such as emoji or Asian scripts), and then only by that difference. The `credential_variable` cannot be a name that already exists in the job's environment (the system's, the platform's): the job refuses before reading the secret store. The credential stays in the secret store, stored by the admin in a separate terminal; the configuration keeps only the key name, in `platform.model_key`.

### 5. The roster of who is in scope

- `roster.origin`: where the list comes from (a file outside git, or the company's people system, through an adapter). Each person has `identity`, `other_identities` (their other accounts), `team_id`, `since` (optional, the start of observation) and `erase` (the date of the deletion request, or null).
- `roster.file`: the path, outside git, of the copy of the list on the machine of whoever configures. The real verification picks the person from there; you never read or show its content.
- `roster.min_group_size`: the smallest group for which the company sees a number, in the company tables and in the cost table. An integer, 3 by default (`aggregates.K`); the Installation may raise it, never lower it, and the job applies the value it receives.
- `aggregate_window_days` (optional, at the top of the configuration): the window of each month in the company tables, in days, ending on the month's last day. An integer from 1 up, 90 by default.

### 6. The mask and the individual texts

- `mask.forbidden_terms`: the terms that can never appear in a discovery paraphrase (an internal system, a project). The team codes from the roster are included automatically.
- `mask.terms_file_in_job`: with any term, the path, in the place the job reads and outside git, of the file with them. The terms reach the job only through this file: `for-job` (step 7) builds the content, and the admin stores it there. Without terms, it stays `null`.
- `mask.local_list`: the path, outside git, of the list of values that cannot remain after the mask: a JSON with `names`, `users`, `emails` and `organizations`, each a list of texts. The names go to the mask; the whole list goes to the check after it (a conversation with a leftover is left out). You never read or show its content.
- `mask.local_list_in_job`: with collection turned on, the path, in the place the job reads and outside git, of the copy of the local list. The admin copies the file there, like the roster; it does not pass through the conversation. Without collection, it stays `null`.
- `individual_texts`: `true` (the default; the excerpt and the reason for each occurrence go into the individual tables, with 180 days and restricted access) or `false` (the Installation that promises only summed numbers; both come out null, and what was already stored becomes null).

### 7. The job

Generate the parameters and show them to the admin:

```
python -I skills/configure/scripts/verify.py for-job --config installation/local/configuracao.json
```

Before that, fill in `job.files`: the paths, in the place the job reads and outside git, of the `roster` and the `telemetry` (with collection on) and of the `model` (in `api` mode); null for what is not used.

The output brings:
- `variables`: the deployment's, fixed in it. They are the schema (with the top level, when the name is `<top level>.<schema>`), the secret store scope and the salt and model keys (`platform.secret_store`, `platform.salt_key` and `platform.model_key`), the paths of the files in the volume (the terms, the roster, the telemetry, the local list and the model), the individual texts, the language, the minimum group, the aggregate window and the schedule. Empty leaves the piece out;
- `parameters`: the same values, as the job's entry point receives them;
- `pause_status`: the job's schedule state;
- `terms_file`, `telemetry_file` and `model_file`: the `path` and the `content` the admin stores in the place the job reads, outside git (the generic mapping already goes inside the telemetry). None carries a secret;
- `roster_file` and `local_list_file`: only the `path` in the volume and where to copy from (`copy_from`). The content has identities and names: the admin copies the files, and they do not pass through the conversation.

`for-job` prints nothing if what goes to the volume files has a value that looks like a secret, at any level.

With a job field in `TO_CONFIRM` (the schema, the secret store, the salt key, the terms file, the copy of the local list and, with collection or `api` mode on, the paths and the model key), `for-job` builds nothing and exits with 2. With another field open, it builds and exits with 2.

The job reads from the secret store the salt (whenever there is a roster) and, in `api` mode, the model credential, which stays in the environment only during the load.

The deployment uses the platform example in `installation/` and `installation/GUIDE.md`. The job is deployed paused (`job.pause_status: PAUSED`); only the admin turns it on, and only after the verification. You never deploy or run the job: you show the command and wait for the OK.

### 8. The dashboard

`dashboard.where`: where the company dashboard lives (the platform's data assistant, with the ready-made queries). The step by step is in `dashboard/README.md`: `dashboard/build.py` writes the queries with the Installation's names, and the live connection is up to the admin, with their OK. The dashboard reads only the company tables, with small-group suppression; the individual excerpts only with the individual-reading group.

## The verification

The end of the configuration: list a person's sessions, mask a conversation and judge it.

```
python -I skills/configure/scripts/verify.py verify --config installation/local/configuracao.json
```

- Without `--real`, it runs in synthetic mode: the source, the person and the conversation are for demonstration, and nothing leaves the machine. What is proven is the path (the listing, the text probe, the mask, the dossier and the consolidation), not the measurement. Start with it.
- `--real`: the source from the `telemetry` section and the first person in `roster.file` without a deletion request (ask the admin to put themselves or a volunteer at the top of the local copy), over the last 30 days or in `--start <iso> --end <iso>`. It needs `mask.local_list`: the names go to the mask, and a conversation in which a value from the list or one of the person's identities remains (the email, the part before the at sign, the other accounts) is left out, and the verification stops at step 2. It runs the text probe, with the same identities and the same observation start as the collection, and stops there if one side is missing. The identity never appears on screen. `--identity <id>` puts the identity on the command line: only the admin uses it, in their own terminal, never you.
- `--judge session --folder <dir>`: stops after the dossier. You read `people-judge.md` and the dossier (`<dimension>/dossier.json`) from the folder, judge as `people-judge.md` says (the conversation may be in English or in Portuguese), write the judgment where the dossier's `output` points (`<dimension>/judgment.json`) and close with `close --folder <dir>`. Without `--folder`, session mode does not run.
- With `--folder` and `--real`, with either judge, the masked conversation stays in the folder, and the output says so. Use a folder outside git and ask the admin to delete it entirely when finished.
- `--judge api`: the model from the `model` section, through the company account. It calls the model and has a cost: only with the admin's OK. The credential must be in the environment variable that `model.credential_variable` names, set by the admin in a separate terminal; you never ask for it or show it.

Show the admin each line of the output. If it stops at a step, go back to the configuration step it points to.

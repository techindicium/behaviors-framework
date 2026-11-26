# Admin guide: the people behaviors module

This guide is for the Installation admin. It says what the module's job writes, what it protects and how to run a deletion. The step-by-step configuration (the telemetry destination, the company account, the schema, the salt) is in this repository's `configurar` skill.

## 1. The load job

It is a data platform job, with the code from `plataforma/pessoas/` and the interface from `plataforma/monitoramento/`. It runs with the Installation's **service identity**, in a **dedicated schema**, and reads from the platform's secret store:
- **the salt**, which generates each person's pseudonym. The job reads it whenever there is someone to pseudonymize (the roster or the practice); without it, the roster is closed and nothing is collected;
- **the registry read token**, only when the practice that comes up through the registry is turned on;
- **the model credential**, only in `api` mode (the model through the company account). It stays in the job's environment only during the load, in the variable that the model configuration names.

Only the admin writes these secrets, in a separate terminal, and no one reads the value. The secret store names are deployment variables, not run parameters: whoever runs the job does not change the secret store.

**The model:** in `sessao` mode (the default), the session of whoever operates judges and answers the discovery between one load and the next. In `api` mode, the job judges the conversations that the collection kept and runs the discovery during the load, up to the budget, and the usage of each run goes to `load_cost`.

**The schedule is deployed paused** and stays that way until the admin turns it on.

## 2. The 17 tables

Table and column names are in English, short and identical for the same concept across all tables (since 2026-11-25; the mapping from the old names is in `plataforma/pessoas/FORMATO.md`). The semantic layer descriptions remain in Portuguese. The job creates the ones that are missing, all with a semantic layer (`plataforma/pessoas/semantica/`):
- **the catalog:** `behavior_catalog`, the people behaviors;
- **the four individual tables**, by pseudonym only: `person`, `judged_conversation`, `person_behavior_observation` and `person_level`;
- **the four company tables**, with no person, with small groups suppressed: `company_behavior_practice`, `company_level`, `company_coverage` and `company_training_focus`;
- **the five control tables:** the load (`load_state`), the rejected rows (`load_rejected`), the proof of deletion (`deletion_log`, §4), the log of each individual read (`individual_access_log`) and the cost of each month (`load_cost`);
- **the three discovery tables:** `new_behavior` (the new behavior) and `new_behavior_variation` (its variations, with the description, the side, good or risky, and how many times each one appeared, per month and in the window, with suppression on write), which the enablement team reads, with no person or conversation, and `new_behavior_observation`, individual, which is included in the deletion.

**The k for variations** (`descoberta.k_formas` in the job configuration; default 3, the same as for the new behavior, to be confirmed by the product owner): a variation with fewer than *k* distinct people is published without numbers in `new_behavior_variation`. Only 3 or more is accepted. With 5, almost every variation of a new behavior with 3 to 4 people is hidden. The deployment example has no variable for it: the default applies.

**Every measure states what it does not measure:** it is not tested proficiency, performance or business value. This goes into the column comment, which the data assistant reads.

## 3. What it protects

- **What it does not keep:** name, e-mail and conversation text, except for the excerpt below. Free text is turned off. A row outside the contract goes to the rejected rows with a closed code, never with the value.
- **The mask before analysis:** the conversation is masked before the judge or the discovery read it, with the names from the Installation's local list; anything from the list that remains after the mask keeps the conversation out.
- **The salted pseudonym:** the person only appears by pseudonym.
- **The minimum group:** the company tables suppress small groups.
- **The excerpt and the rationale:** `person_behavior_observation` and `new_behavior_observation` carry the quoted excerpt (`evidence`, up to 200 characters) and its rationale (`rationale`). Both come from the masked conversation and go through the mask and the forbidden terms again during the load; text with a term comes out null. They expire with the `textos_dias` retention (default 180, counted from the day of the conversation), and the row, with the codes, stays. The critical risk pattern has neither text.
- **The individual texts switch** (`textos_individuais`, a deployment variable; in the example, `--var textos_individuais=nao`): on by default in this repository. Turn it off when the Installation promises employees "only summed numbers": the excerpt and the rationale come out null in both tables, and what was already written becomes null in the next run. **The BEP consumes this module with it turned off.**
- **Restricted access:** the admin restricts access, on the platform; the job restricts nothing. All tables go to the same schema, and whoever reads the schema also reads the individual tables. Choose one of two paths:
  - **per-table permissions:** only the individual read group reads the four individual tables and `new_behavior_observation`; the enablement team reads only the company tables, the discovery tables without people and the catalog;
  - **or a schema for the module only,** read only by the individual read group, with the company tables exposed to the team through views in another schema.
- **No consent** (see the `README.md`): the scope is the company roster. Outside it, nothing is collected; with the person's `desde`, nothing from before it. What the company owes its employees (notice, legal basis) is a matter of its own policy, outside the module.

**The restricted storage** (the `restrito` parameter) keeps the masked conversations the judge reads, the judge's working folder and the result of each individual read, per day and per person. The load deletes what is past its deadline. If it is empty, the storage is left out, and so are the conversations.

**The discovery:** with the restricted storage and the roster, each load advances the open round as far as it can, or opens one with the conversations that arrived since the last sample. With no model turned on in the job, it is session mode: the session writes the answers between one load and the next. The round ends without consolidating when its oldest conversation passes the retention.

**`sintetico` is only for the demonstration,** in a destination without real discovery: the fictitious people enter the individual tables and the aggregates.

**The cost** (`load_cost`): the value is the API price from the Installation's price table (the `precos` parameter; if empty, the tokens stay and the cost is empty), not the invoice. Only the month total is published; a month with fewer than 5 people is fully suppressed. The total comes out after the month closes, with the grace period (`folga_dias`, default 7).

## 4. A person asks to delete what the module kept

The request goes into the roster in the person's `apagar` field, with the date of the request (`AAAA-MM-DD`). Collection for the person stops, and they leave `person`. The next load:
- removes the person's rows from the four individual tables and from `new_behavior_observation`, and their files in the restricted storage (the conversations, the queries, the judge's working folder);
- clears the history of the individual tables and also of the derived ones, which do not have the person but counted them (the two discovery tables and the three company tables with a month);
- leaves the row in the access log, but without the pseudonym;
- writes the proof to `deletion_log`, without saying whose it was. The derived tables go into `affected_tables`.

**Clear and delay.** Deletion **does not republish** anything on its own. If the load republished just because of it, comparing the number before and after would be enough to know how much came from the person. The count without them comes out in the next normal publication, mixed with the new conversations:
- **the discovery** is only republished when a round consolidates, and the month rows of `new_behavior_variation` follow the same rule as the months: a month closed for more than `congela_mes_dias` days freezes and is published as it was;
- **the company tables** follow the month rule. A month that has never been published is published. A month closed for more than `congela_mes_dias` days (default 7, counted from the end of the month) freezes and is never republished, neither with new data nor after a deletion. The open month is only republished when the load writes a new conversation within its 90-day window. The load summary says which months were published and why the others were not (`congelado`, `sem_dado_novo`). `company_training_focus`, with no month and no person, is published on every load;
- **the history of the derived tables** is cleared on every load, with the platform's retention, so that the version from before each publication also disappears.

`congela_mes_dias` is in the job configuration (an integer from 0 up). The deployment example has no variable for it, so the default applies.

**The remaining risk** (to be confirmed by the product owner):
- Someone who saw the dashboard before the deletion and sees it after the next publication can still compare the two numbers. The difference, however, comes mixed with the new conversations, and small cells remain suppressed.
- A frozen month keeps the count with the person forever: only the sum, never the person.
- If no discovery round consolidates (no new conversation, no sample, or waiting for the session), the published discovery keeps the count with the person until the next consolidation. Behavior drafts, in the restricted storage, follow the same deadline.
- The closed-month rows of `new_behavior_variation` freeze like the aggregates (since 2026-11-25). The variation's window total and the open-month rows continue to be recalculated at each consolidation, like the new behavior itself.
- Until the retention passes, the version from before the publication can be read through the history.

**What came from outside the module stays outside the deletion.** The practice that comes up through a plugin's registry (such as the BEP) remains in that registry, subject to the deletion there.

**The deadline:** if the platform keeps previous versions of the tables, the deleted row can still be read through the old version until the history is cleaned up.
- When the table only marks the row as deleted, without rewriting the file, the cleanup starts by rewriting it. The adapter reads this from the table itself.
- The load does the cleanup on the deletion and on every following run, until it confirms, even if the person leaves the roster.
- The cleanup uses **the retention the platform already has** (`retencao_historico_horas`, default 168), and never forces it to zero or changes a table property. If the table has a longer retention, the table's applies.
- **The pseudonym in the metadata:** the table's transaction log keeps the minimum and maximum of each column per file, including the pseudonym, for the log's retention period, and the cleanup does not shorten that. The deadline is the longer of the file retention and the log retention.

**Do not remove the deletion request from the roster before `expurgo_confirmado_em`.** If the request was removed earlier, the summary shows `exclusao_incompleta` and the job fails: put the request back in the roster, **with the same request date** (`apagar`), and run the load.

**Changing the salt with a deletion request not yet done:** the pseudonym changes with the salt, and the rows written with the old one stay. Before changing the salt, run the load with all deletion requests in the roster and wait for the `expurgo_confirmado_em` of each one.

**The two deadline columns:**
- `expurgo_ate` is the estimate: the deletion, plus the retention (the longer of the file retention and the log retention), plus one day, if the load runs every day. If the company's policy promises employees a deadline, it has to fit within this one.
- `expurgo_confirmado_em` is the proof: the first cleanup after the retention has passed since the rows were removed (`linhas_apagadas_em`).

On a platform without history, both columns show the deletion itself.

## 5. The deployment example

The `instalacao/exemplo-databricks/` folder is an example for a specific data platform:
- the `databricks.yml` bundle, with `validate`, `deploy` and `run capacitacao_carga`, and the Installation names in `--var catalogo=<catalogo> --var schema=<schema>`;
- the run parameters: `sintetico`, `entrada`, `em`, `reler`, `rejulgar`, `restrito`, `retencao_historico_horas`, `precos`, `folga_dias` and `limiar_divergencia`, plus the practice ones (`pratica_repo`, `pratica_branch` and `pratica_contas`), and the collection ones (`cadastro` and `telemetria`, below);
- the secret store names (`--var segredo_escopo=… --var segredo_token=… --var segredo_sal=… --var segredo_modelo=…`);
- what comes from the configuration: `textos_individuais`, `idioma` and the paths, in a volume and outside git, of the files the job reads (`termos_proibidos`, `cadastro`, `telemetria`, `lista_local` and `modelo`). The `para-job` of the `configurar` skill assembles these variables, the schema ones and the secret store ones, and the content of the files (the roster and the local list are copied by the admin from where they live);
- **the local list** (`--var lista_local=…`): the copy, in the restricted volume, of the list of values that must not remain after the mask (`{nomes, usuarios, emails, organizacoes}`, each a list of strings). The names go to the collection mask; the whole list goes to the check after it, and a conversation with a leftover stays out of the load, counted in `sobras_da_mascara`. If it is out of format, the job fails before reading (`ler a lista local: ValueError`). If empty, only the default mask runs;
- only the people module, the monitoring interface and the format validator are uploaded to the workspace. A test checks the list.

**Collection through telemetry** (phase 3): two JSON files in a restricted volume, never in git:
- `cadastro`: the list of people in scope, each `{identidade, outras, time_id, desde, apagar}`;
- `telemetria`: `{adaptador, parametros, mapeamento}` (the format is in `plataforma/pessoas/FORMATO.md`, "The telemetry configuration"; it is the same `telemetria` section as in the skill configuration). The adapter is one from `plataforma/monitoramento/adaptadores/`: `otlp_arquivo` for the OpenTelemetry file export, `generico` with a mapping for any other JSON (with the `superficie` stated). No secret goes in the parameters: only the name of the variable that holds it.

Both paths are deployment variables (`--var cadastro=… --var telemetria=…`) and become the defaults of the run parameters: the daily schedule collects without `--params`. With both, the job lists the sessions of whoever is in the roster and fetches only those; telemetry without the roster does not turn on. **Conversation text only comes with the telemetry option turned on** (in Code, `OTEL_LOG_USER_PROMPTS=1` and `OTEL_LOG_ASSISTANT_RESPONSES=1`; in Cowork, `otlpContentCapture` with `userPrompts` and `assistantResponses`). The probe (`plataforma/pessoas/fontes/sonda.py`) reads one session and says which option is missing; the `configurar` skill runs it in the real verification.

**The model through the company account** (phase 4): `--var modelo=<JSON num volume>` (the `modelo` section of the configuration: `modo`, `provedor`, `variavel_credencial`...) and `--var segredo_modelo=<chave no cofre>`. In `api` mode, the job reads the credential from the secret store and puts it in the environment only during the load; if the key is missing, it fails before reading (`ligar o modelo: ValueError`). If empty, or in `sessao` mode, the run writes the `sem_uso` row in the cost table. The first run in `api` mode calls the model and has a cost: only with the product owner's OK.

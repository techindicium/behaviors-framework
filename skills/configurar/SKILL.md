---
name: configurar
description: "Configures the people behaviors module in an Installation, with the admin, in eight steps (the language and the data platform, the identity and the secret store, the telemetry, the model, the roster, the mask and the texts, the job and the dashboard) and ends with an end-to-end verification. Use when the admin asks to install, configure or check the people module, or when the verification needs to run again."
---

# Configure the people module

You guide the Installation admin through the eight steps below, one at a time, and finish with the verification. The result is a configuration file (`configuracao-pessoas/1`) outside git, at `instalacao/local/configuracao.json`, based on the example `assets/configuracao.exemplo.json`. Whatever is not yet known stays `A_CONFIRMAR`, never invented.

## Rules that apply to every step

- **You never choose for the admin** the data platform profile, the schema, the secret store or the source. Ask, show what you found and wait for the answer.
- **Secrets never pass through the conversation.** The salt, the platform token and the model credential are stored by the admin, in a separate terminal, directly in the secret store. The configuration keeps only the key name. Never read `.env`, `*.pem`, `*.key`, `credentials.json` or `secrets.*`, and never print a secret. `conferir` rejects any value that looks like a secret.
- **Nothing external without the admin's OK:** no deployment, no table created, no job run, no call to the model through the company account. You show the command and wait.
- **No real data** (name, email, conversation) goes into git. The roster and the list of forbidden values stay outside it.
- **No consent in this module:** the roster says only who is in scope. Do not ask for acceptance.
- After each step, run the checker and show what is still open:

```
python -I skills/configurar/scripts/verificar.py conferir --config instalacao/local/configuracao.json
```

It exits with 0 (ready), 1 (there is an error; fix it) or 2 (passes, with `A_CONFIRMAR` fields).

## The eight steps

### 1. The language and the data platform

- `idioma`: the language of the module's outputs, `pt` (the default) or `en`. While there is no translation, `en` falls back to `pt`; the texts live in `plataforma/pessoas/textos/<idioma>.json`.
- `plataforma.perfil`: the data platform access profile the admin uses. List the profiles the platform tool knows and **ask which one**; never choose on your own.

### 2. The service identity, the schema, the secret store and the salt

- `plataforma.identidade_de_servico`: the identity the job runs as (never the admin as a person).
- `plataforma.schema`: where the module's tables are created. Each table is created with the semantic layer (`plataforma/pessoas/semantica/`).
- `plataforma.cofre` and `plataforma.chave_do_sal`: the secret store and the name of the key for the pseudonym salt. The admin creates the salt and stores it in the secret store in a separate terminal; the job reads it from the secret store on every run. Tell the admin that the salt does not change after the first load (changing the salt changes all pseudonyms).

### 3. The telemetry

Read `references/telemetria.md` before this step.

1. Find out with the admin where the conversation telemetry is (`origem_da_telemetria.onde`): the monitoring tool, the file export, or a table in the data platform.
2. Request read access to it for the service identity (`origem_da_telemetria.acesso`: who granted it and when).
3. Fill in the `telemetria` section, in the format the job reads (`{adaptador, parametros, mapeamento}`): the `adaptador` is one of `plataforma/monitoramento/adaptadores/`; the `parametros` are the adapter's own (the folder, the **names** of the credential variables, never the value); the `mapeamento` only for the `generico` one (the `mapeamento-telemetria/1`, whole or as the path of the file relative to the configuration folder).
4. Run the text probe in the real verification (below): the telemetry must bring the person's message and the AI's response, not just counts. Without the text, the probe says which option to turn on; the admin turns it on and runs it again.

### 4. The model

The `modelo` section is the one the job reads:
- `modo`: `sessao` (the default: the session of whoever operates reads the dossiers and writes the judgments) or `api` (the job calls the model through the company account, and the cost of each run goes to the cost table).
- In `api`: `provedor` (the name of an adapter `plataforma/pessoas/adaptadores/modelo_<provedor>.py`), `variavel_credencial` (the **name** of the credential's environment variable), and the optional `juizes`, `orcamento_tokens_juiz`, `orcamento_tokens_descoberta` (the discovery cap for the whole load; when it runs out, the round continues in the next load) and the adapter's own (`modelo`, `endpoint`...). The `variavel_credencial` cannot be a name that already exists in the job's environment (the practice token's, the system's, the platform's): the job refuses before reading the secret store. The credential stays in the secret store, stored by the admin in a separate terminal; the configuration keeps only the key name, in `plataforma.chave_do_modelo`.

### 5. The roster of who is in scope

- `cadastro.origem`: where the list comes from (a file outside git, or the company's people system, through an adapter). Each person has `identidade`, `outras` (their other accounts), `time_id`, `desde` (optional, the start of observation) and `apagar` (the date of the deletion request, or null).
- `cadastro.arquivo`: the path, outside git, of the copy of the list on the machine of whoever configures. The real verification picks the person from there; you never read or show its content.
- `cadastro.grupo_minimo`: the smallest group for which the company sees a number, currently fixed at 5 (the `agregados.K`, which the job applies). Any other value is an error: a smaller one never applies, and a larger one does not reach the job yet (`A_CONFIRMAR`, phase 8). Do not promise employees a minimum above 5.

### 6. The mask and the individual texts

- `mascara.termos_proibidos`: the terms that can never appear in a discovery paraphrase (an internal system, a project). The team codes from the roster are included automatically.
- `mascara.arquivo_no_job`: with any term, the path, in the place the job reads and outside git, of the file with them. The terms reach the job only through this file: `para-job` (step 7) builds the content, and the admin stores it there. Without terms, it stays `null`.
- `mascara.lista_local`: the path, outside git, of the list of values that cannot remain after the mask: a JSON with `nomes`, `usuarios`, `emails` and `organizacoes`, each a list of texts. The names go to the mask; the whole list goes to the check after it (a conversation with a leftover is left out). You never read or show its content.
- `mascara.lista_no_job`: with collection turned on, the path, in the place the job reads and outside git, of the copy of the local list. The admin copies the file there, like the roster; it does not pass through the conversation. Without collection, it stays `null`.
- `textos_individuais`: `true` (the default; the excerpt and the reason for each occurrence go into the individual tables, with 180 days and restricted access) or `false` (the Installation that promises only summed numbers; both come out null, and what was already stored becomes null).

### 7. The job

Generate the parameters and show them to the admin:

```
python -I skills/configurar/scripts/verificar.py para-job --config instalacao/local/configuracao.json
```

Before that, fill in `job.arquivos`: the paths, in the place the job reads and outside git, of the `cadastro` and the `telemetria` (with collection on) and of the `modelo` (in `api` mode); null for what is not used.

The output brings:
- `variaveis`: the deployment's, fixed in it. They are the schema (with the top level, when the name is `<nível de cima>.<schema>`), the secret store scope and the salt and model keys (`plataforma.cofre`, `plataforma.chave_do_sal` and `plataforma.chave_do_modelo`), the paths of the files in the volume (the terms, the roster, the telemetry, the local list and the model), the individual texts, the language and the schedule. Empty leaves the piece out;
- `parametros`: the same values, as the job's entry point receives them;
- `arquivo_dos_termos`, `arquivo_da_telemetria` and `arquivo_do_modelo`: the path and the content the admin stores in the place the job reads, outside git (the generic mapping already goes inside the telemetry). None carries a secret;
- `arquivo_do_cadastro` and `arquivo_da_lista_local`: only the path in the volume and where to copy from. The content has identities and names: the admin copies the files, and they do not pass through the conversation.

`para-job` prints nothing if what goes to the volume files has a value that looks like a secret, at any level.

With a job field in `A_CONFIRMAR` (the schema, the secret store, the salt key, the terms file, the copy of the local list and, with collection or `api` mode on, the paths and the model key), `para-job` builds nothing and exits with 2. With another field open, it builds and exits with 2.

The job reads from the secret store the salt (whenever there is a roster) and, in `api` mode, the model credential, which stays in the environment only during the load.

The deployment uses the platform example in `instalacao/` and `instalacao/GUIA.md`. The job is deployed paused (`job.horario: PAUSED`); only the admin turns it on, and only after the verification. You never deploy or run the job: you show the command and wait for the OK.

### 8. The dashboard

`painel.onde`: where the company dashboard lives (the platform's data assistant, with the ready-made queries). The step by step is in `painel/README.md`: `painel/montar.py` writes the queries with the Installation's names, and the live connection is up to the admin, with their OK. The dashboard reads only the company tables, with small-group suppression; the individual excerpts only with the individual-reading group.

## The verification

The end of the configuration: list a person's sessions, mask a conversation and judge it.

```
python -I skills/configurar/scripts/verificar.py verificar --config instalacao/local/configuracao.json
```

- Without `--real`, it runs in synthetic mode: the source, the person and the conversation are for demonstration, and nothing leaves the machine. What is proven is the path (the listing, the text probe, the mask, the dossier and the consolidation), not the measurement. Start with it.
- `--real`: the source from the `telemetria` section and the first person in `cadastro.arquivo` without a deletion request (ask the admin to put themselves or a volunteer at the top of the local copy), over the last 30 days or in `--inicio <iso> --fim <iso>`. It needs `mascara.lista_local`: the names go to the mask, and a conversation in which a value from the list or one of the person's identities remains (the email, the part before the at sign, the other accounts) is left out, and the verification stops at step 2. It runs the text probe, with the same identities and the same observation start as the collection, and stops there if one side is missing. The identity never appears on screen. `--identidade <id>` puts the identity on the command line: only the admin uses it, in their own terminal, never you.
- `--juiz sessao --pasta <dir>`: stops after the dossier. You read `dossie.json` and `juiz-pessoas.md` from the folder, write `julgamento.json` and close with `fechar --pasta <dir>`. Without `--pasta`, session mode does not run.
- With `--pasta` and `--real`, with either judge, the masked conversation stays in the folder, and the output says so. Use a folder outside git and ask the admin to delete it entirely when finished.
- `--juiz api`: the model from the `modelo` section, through the company account. It calls the model and has a cost: only with the admin's OK. The credential must be in the environment variable that `modelo.variavel_credencial` names, set by the admin in a separate terminal; you never ask for it or show it.

Show the admin each line of the output. If it stops at a step, go back to the configuration step it points to.

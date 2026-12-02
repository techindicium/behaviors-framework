# The telemetry (step 3)

The module judges the person's conversation with the AI. The conversation comes from the telemetry: the events the AI tool records (the person's message, the AI's response, the tools used), exported to a monitoring tool or to the data platform.

## What to ask the admin

1. **Where the telemetry is:** the monitoring tool, the file export, or a table in the data platform. If nobody knows, ask the team that administers the company's AI tool.
2. **Whether the text comes with it:** many tools record only counts by default. The module needs the text of the messages; without it, there is nothing to judge. The text probe (below) checks this. Ask also for the tool details (which tool the AI used and with what): several behaviors read them, and they are usually a separate option. `installation/GUIDE.md` lists the options for Claude and the richer source an Enterprise plan has.
3. **Whether the source lists sessions per person:** a source that filters by person (`FILTERS_BY_USER = "yes"`) receives only the identities from the roster. One that delivers everyone's text (`"no"`) is only turned on with the admin's step written in the configuration, and the module discards the text of anyone outside the roster before storing (`platform/people/sources/interface.py`).

## The access

The job's service identity reads the telemetry; the admin as a person does not. Request read access, only to what the module needs, and note in `telemetry_origin.access` who granted it and when (without a token).

## The adapter

The `telemetry` section of the configuration is the same one the job reads (`platform/people/sources/config.py`; the format is in `platform/people/FORMAT.md`, "The telemetry configuration"): `{adapter, params, mapping}`.

- The `adapter` is one of `platform/monitoring/adapters/` (one file per destination; the tool's name appears only there): the telemetry file export, the generic one by mapping, or that of a monitoring tool. All of them list a person's sessions and fetch the events of a session.
- The `params` are the adapter's own (the folder, for example). Never a credential: only the **name** of the environment variable that holds it (the `var_*` parameters). `check` rejects any parameter that looks like a secret.
- **The generic one by mapping:** for any other JSON or JSONL in a folder, the `mapping` (`telemetry-mapping/1`) says where the events are and which field is which: the session, the person (the same identity as in the roster), the time, the role (person, AI or tool) and the text. It goes whole in the configuration, or as the path of a file relative to the configuration's folder. **State the surface** (`surface`, fixed or by values): without it, the conversation does not reach the judge, and `check` demands it.

## The text probe

The real verification (`verify --real`) lists the sessions of a person in the roster, reads up to five and checks that the person's message and the AI's response came through (`platform/people/sources/probe.py`). If either is missing, the configuration stops there, and the message says which telemetry option to turn on (it comes from the assistant's profile). The probe never shows the text or the identity.

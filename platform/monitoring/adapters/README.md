# Adding a telemetry integration

This guide is for someone who wants the module to read the telemetry of another AI tool (Copilot, Gemini, ChatGPT Enterprise or another). It says what an adapter must do, when configuration is enough, and what else changes around it. Each point names the file it comes from; when the guide and the code disagree, the code wins.

## 1. The path in one picture

```
the tool's telemetry ──► adapter (this folder) ──► interface.fetch_conversation ──► telemetry.build ──► conversation/1
                            records, in the                checks each record             events the judge reads
                            interface contract             (check_record)
```

- The adapter only translates the tool's records into the interface contract. It does not judge, mask, count or write anything.
- The core (`../interface.py`, `../telemetry.py`) checks the records and builds the conversation.
- The job finds the adapter by its file name: `adapters/<name>.py`. The configuration says which one to use (`platform/people/sources/config.py`), and so does the command line (`../fetch.py --adapter <name>`).
- The configuration's `params` (and, for `generic`, the `mapping`) become keyword arguments of `Adapter(...)`. An argument the class does not accept is refused (`config.monitor`, `fetch.load_adapter`).

## 2. First question: configuration or a new file?

**Configuration is enough** when the tool already writes its events as JSON or JSONL files in a folder. That covers a collector's file exporter or an export to storage. Use the `generic` adapter (`generic.py`) with a `telemetry-mapping/1`. The format is in `platform/people/FORMAT.md`, "`telemetry-mapping/1`: the generic adapter mapping". The mapping states:

- where the events are (`origin.folder`, `origin.files`, and `list` when the events sit inside each object);
- which field is the session, the time and the person (all required);
- the role, with a `roles` table that maps the tool's values to `person`, `ai` and `tool`. Instead of the role, the mapping can give the event name when the tool already uses the names of section 3;
- optionally the text, the tool, the input, the output, the success flag, the sequence and the extra attributes;
- the time format (`iso`, `unix_s`, `unix_ms` or `unix_ns`);
- the surface, `{fixed}` or `{values}`, with the assistant profile's telemetry surfaces as values (for Claude, `code`, `cowork` and `chat`). `generic.check_mapping` checks only that each is a short name; the core checks it against the profile and stops on one outside it. Without `{fixed}` or `{values}`, a `fields.surface` passes the field's value as it came (a service name), and the profile turns it into the surface. The mapping format treats the surface as optional, but the `configure` skill refuses a mapping without the `surface` key (`skills/configure/scripts/verify.py`). Without a surface, the conversation silently drops out of the load. See "The surface" in section 3.

The configuration is `{"adapter": "generic", "params": {...}, "mapping": "<file>.json" | {...}}` (`platform/people/sources/config.py`). `generic` requires a mapping, and no other adapter accepts one (`config.check`).

**A new file is needed** in two cases:

- The telemetry is behind an API (network, credential, pagination). `langfuse.py` is the model for this case. `compliance_api.py` is the model for an API that keeps the conversations themselves rather than telemetry events, with rate limits:
  - it turns each stored message into records: the person's text into `user_prompt`, the answer into `assistant_response`, and each tool call with its result into one `tool_result`;
  - it retries a 429 and the passing server errors, waiting the `retry-after` or a doubling backoff through an injectable `sleep`, with the same page or cursor;
  - when the API cannot filter by person, it reads the window once per adapter object and keeps each person's own;
  - person-side text the person did not type never becomes their words. The API marks none in the sessions (instruction files and skill content come as ordinary user text), so the adapter leaves out only: context the client added (`added_as_context`); in a remote session, a message `sent_by_user_id` another user; text beside a tool result (a choice: typed text in the same turn would go too); and, in the sessions, whole elements of a closed list of the client's own wrappers at the edge of a block (`CLIENT_WRAPPERS`, such as `<system-reminder>`, which carries the instruction files). Any other tag, and the command and arguments the person typed, stay the person's. Each piece goes out as a `not_person_text` mark, which the core counts as `text_not_from_person`. An instruction file or a skill body the client sends untagged, in a message of its own, still cannot be told apart;
  - it leaves out the API's stand-ins for images and other content it does not carry, and it keeps the API's order even when the times invert;
  - its `kinds` parameter picks chats, local sessions and remote sessions. Remote sessions are off by default, because the API returns a chat's continued work there too, and with both the same work would count twice;
  - what the API does not give (tokens, subagents, thinking) simply does not come, and the core counts it.

  Its docstring lists the endpoints, the fields and what is missing. It is NOT CONFIRMED against the real API: the tests (`tests/test_monitoring_compliance.py`) use made-up responses with the documented shape.
- The file has its own structure that a path cannot reach, such as the OpenTelemetry `resourceLogs` → `scopeLogs` → `logRecords` nesting with `{key, value}` attributes. `otlp_file.py` handles this by subclassing `generic.Adapter`:
  - it builds its own mapping in `__init__` (`otlp_file.mapping`, with `person_fields` and `files` as parameters);
  - it replaces `items()`;
  - everything else (the listing, the fetch, the reading rules) comes from `generic`.

  Start there for any file format of your own.

## 3. The contract an adapter meets

From `../interface.py` (the module docstring, rules 1 to 8, and `check_record`) and `../telemetry.py`:

- **The file and the class.** `adapters/<name>.py` with a class `Adapter(MonitoringSource)`. The file name matches `[a-z][a-z0-9_]{0,39}` (`platform/people/sources/config.py`, `_NAME`) and is what the configuration's `adapter` key uses. The class attribute `name` goes into the output; the core does not interpret it. Every `.py` in this folder is treated as an adapter, so helpers go elsewhere or inside the adapter file.
- **The session id** must match `[A-Za-z0-9][A-Za-z0-9._:-]{0,127}`, or `fetch_conversation` raises `ValueError` (`interface.VALID_SESSION`).
- **`fetch_records(claude_session, start, end, surface)`** receives UTC datetimes. It must return a list of dicts; the core refuses anything else with `MalformedResponse`. The adapter may return more than asked, because the core filters by window and by session again. Each dict:

  | key | required | what |
  |---|---|---|
  | `event` | yes | event name, non-empty text |
  | `at` | yes | ISO 8601 with a time zone |
  | `attributes` | yes | dict, as the tool stored it |
  | `ref` | yes | non-empty text, the record's id in the tool; citations lead back to it |
  | `sequence` | no | integer or None (not a bool) |
  | `session` | no | the session the tool gives the record, as text. Never copy the requested id |
  | `received_at` | no | when the tool received it, ISO 8601 with a time zone; `usage.py` uses it |

- **The session must be confirmed** (`telemetry.build`).
  - Every session a record states (its `session.id` attribute, its `session` value, or both) must equal the requested one. A record that states none, or states another session, is left out.
  - If records were left out for this reason and none was accepted, the fetch fails loudly.
  - An empty window is not an error: it comes out with level None and `nothing_in_window`.
- **The event names are the core events** (`vocabulary.EVENTS`). `telemetry.HANDLED_EVENTS` lists those that become conversation: `user_prompt`, `assistant_response`, `tool_result`, `tool_decision` and `subagent_completed`.
  - A dotted prefix is ignored: `telemetry.build` keeps only the part after the last `.`.
  - Any other event is counted as ignored.
  - `api_request` is read separately, by `usage.py`. It needs `model`, `input_tokens` and `output_tokens`, or the usage fails loudly.
  - A tool whose telemetry names them differently does not rename them in the adapter: its profile declares the renames (`telemetry.events`), and the core applies them.
- **The attribute names are the ones the core looks up.** `telemetry.ATTRIBUTES` lists them in order of preference:
  - the person's text in `prompt`;
  - the answer in `response`. Text equal to `<REDACTED>` counts as missing;
  - the tool in `tool_name` (a `tool_result` without it is `MalformedResponse`), with its input in `tool_input`;
  - the session in `session.id`;
  - the subagent in `agent_id`, `parent_agent_id` and `agent_type`;
  - `not_person_text` (true) on a `user_prompt` the source shows the person did not type: the core never turns it into the person's message, whatever text it carries, and counts it in `text_not_from_person` (it does not lower the level).

  A tool with other attribute names declares the renames in its profile (`telemetry.attributes`).
- **The tool names come from the assistant profile, never from the adapter.** The core knows only concepts (`vocabulary.CONCEPTS`): `skill_use`, `subagent`, `question_to_person`, `external_tool`, `file_access`, `file_search` and `shell`. The profile's `telemetry` section (section 4) maps each of the assistant's tool names to a concept, and says which input fields carry the skill name, the subagent type and request, the widget questions and answers, the file, the command. A tool in no concept is an ordinary call. The adapter delivers the names as the tool wrote them; the events keep them (`tool`), so the judge reads the assistant's own names.
  - `usage.skill_calls` counts the `skill_use` tool, with the skill name from the profile's input field.
  - An external tool (a server's tool) gets its real name from the profile's `external_tool_name` template, with the server and the tool from the attributes or the input.
  - `fetch_conversation`, `usage` and `skill_calls` take the profile (`profile=`) and have no default: without it, or with a profile without the `telemetry` section, they stop.
- **The surface comes from the profile.** The monitoring core accepts only the profile's telemetry surfaces (`telemetry.surfaces`; Claude's are `code`, `cowork` and `chat`, the last only through `compliance_api`):
  - `fetch_conversation` refuses any other;
  - `telemetry.build` marks a session without a known surface `unknown_surface`;
  - `to_jsonl` refuses to write a conversation without a surface.

  `telemetry.build` reads the surface from `service.name`, by the profile's rules (`service_names`, exact; `service_contains`, a part), and refuses a session whose records show two surfaces.
- **`list_user_sessions(identity, start, end)`** returns `[{session, identity, surface, start, end}]`: the sessions of one person with records in the window, without content (`platform/people/sources/telemetry.py` checks it). This listing is how the job applies the roster; the people source refuses an adapter without it (`interface.lists_by_user`).
  - `session` is text.
  - `identity` is the owner the tool states, never the requested identity copied. If it is not null, it must match the requested identity, ignoring case and spaces at the ends; otherwise the collection stops with `SourceRejected`.
  - A session with two owners comes out with `identity` null, and the core leaves it out.
  - `start` and `end` are ISO 8601 with a time zone, or null.
  - `surface` is a profile surface (text; one outside the profile stops the collection), the list of the session's service names as they came (the people source turns it into the surface by the profile's exact `service_names`, `Vocabulary.listing_surface`; two surfaces or none known give null), or null.
- **Optional: `list_records_by_event(event, start, end)`** returns the records of one event across all sessions, for `usage.skill_calls`. Without it, that operation reports `no_data`.
- **Errors.**
  - A credential problem raises `AuthenticationError`.
  - A response out of format raises `MalformedResponse`, and nothing partial is returned.
  - Anything else raises `SourceError`.
  - No message carries a credential or a field value.
- **Credential and network** (API adapters):
  - The credential is read from the environment on each call, by variable name. It is never stored in the object.
  - Network goes only through `urllib`, with an injectable transport for tests.
  - Redirects are not followed, and `http://` is allowed only for a local address.
  - Pagination runs to the end. The adapter fails loudly when the page metadata is missing.
  - In the configuration, a credential goes in `params` only as a `var_*` key whose value is the variable name. Other parameters, such as `folder` or `timeout`, are ordinary arguments.
  - `config.check` refuses secret-looking keys and bad `var_*` values. The `configure` skill also scans the values (`verify.py`, `_secrets_in`).

## 4. The assistant profile

The people core (`platform/people/`) takes the assistant's tool names, surfaces and content options from `platform/people/profiles/assistant.json`, in the `assistant-profile/1` format. The format is in `platform/people/FORMAT.md`, "The profiles", and `contract.check_assistant_profile` checks it. The monitoring core receives the same profile from its callers (the people source, the probe, `fetch.py --profile`) and reads its `telemetry` section (`monitoring/vocabulary.py`, which checks it); monitoring never imports the people module.

| key | what |
|---|---|
| `schema` | `assistant-profile/1` |
| `surfaces` | the assistant's surfaces: short names, not `other` or `synthetic` |
| `tools` | exactly `read`, `write`, `send`, `delegation`: the assistant's tool names, by effect |
| `send_by_name` | optional. `{prefix, contains}`: tools that count as sending because of their name |
| `fields` | optional. `{file, content}`: the input fields that hold a file path and written content |
| `content_options` | optional. `{person_text, assistant_text}`, each `{surface: [option]}`: what to turn on in the tool's telemetry so the text arrives. A `description` with the sources is allowed |
| `telemetry` | required to read telemetry. How the monitoring core reads the assistant (below) |

The `telemetry` section (`monitoring/vocabulary.py`, `Vocabulary`):

| key | what |
|---|---|
| `surfaces` | `{surface: {service_names, service_contains}}`: the surfaces telemetry can show (each also in `surfaces` above), and the `service.name` values of each, exact or as a part. Checked in this order |
| `tools` | `{concept: [tool names]}`, concepts from `vocabulary.CONCEPTS`; a name in one concept only |
| `inputs` | `{concept: {field: [input names]}}`, the fields of `vocabulary.INPUT_FIELDS` for each concept in `tools`. With more than one name, the first with a value wins |
| `generic_names` | optional. Tool or agent names that say nothing (counted in `generic_name`) |
| `external_tool_name` | required with `external_tool`: the real name's template, with `{server}` and `{tool}` |
| `events` | optional. `{the tool's event name: core event}` |
| `attributes` | optional. `{the tool's attribute name: core attribute name}` |
| `description` | optional. The sources |

Writing a second assistant's profile is enough for the core to read its telemetry; `tests/test_monitoring_vocabulary.py` reads the same conversation from Claude and from a fictitious assistant, through `otlp_file`, and gets the same events.

The module reads a single profile, `profiles/assistant.json` (`contract._PROFILE_FILE_NAMES`). `contract.use_profiles` swaps its origin, and today only the tests call it. No configuration key picks a profile. A second tool's profile therefore replaces Claude's; it is not added next to it. A profile out of format is rejected with `ProfileRejected`, which names the field.

## 5. The text probe

`platform/people/sources/probe.py` checks that the telemetry carries **both** the person's words and the AI's answer. It runs through the same `fetch_conversation`, so it exercises your adapter.

- `probe(monitor, identity, start, end)`:
  - `identity` may be one identity or a list of them;
  - it lists the person's sessions with `list_user_sessions`;
  - it reads up to 5 sessions, newest first. It stops at a session that has both sides; the sides found also add up across the sessions read;
  - an optional `since` skips the sessions that start before the person's observation.
- `probe_records(records, session, start, end)` runs the same check over records already in the contract, pasted or exported.
- When a side is missing, `enable` lists the options from the profile's `content_options` for that surface:
  - a surface outside the profile gets the options of all surfaces;
  - with no options in the profile, the message only says that the text must be turned on.

The `configure` skill runs the probe in the real verification (`skills/configure/scripts/verify.py --real`) and stops there when a side is missing. The output never carries text or identity.

## 6. The tests a new adapter needs

Model them on the current ones.

**File adapters** (`tests/test_monitoring_files.py`). The tests write fictitious files to a temporary folder (`TempFolder`).

- Class `OtlpFile`, for an adapter with its own format, covers:
  - only the person's sessions are listed;
  - the window cuts the listing;
  - another identity of the person lists too;
  - a device id is not a person;
  - a fetch brings both texts;
  - without the content options the conversation is N1;
  - a session with two owners has no owner;
  - a line that is not JSON fails loudly without the content;
  - a missing folder.
- Class `Generic`, for a mapping, covers:
  - listing and fetching;
  - an event already named as in the telemetry;
  - an unreadable time fails loudly without the value;
  - a mapping out of format;
  - no folder.

**API adapters** (`tests/test_monitoring_adapter.py`). The tests run against `StandIn`, a local HTTP server that stands in for the tool, and against an injected transport. They cover:

- pagination;
- the request carries the session, the window and the credential;
- a record of another session fails loudly;
- pagination without metadata;
- no redirect, and `http://` refused outside the machine;
- the credential refused, missing (the network is not even called), and not kept in the object;
- a response out of format;
- a server error;
- the command line (`fetch.py`).

The per-person listing of the API adapter is tested in `tests/test_monitoring_files.py`, class `LlmTracing`.

**Every adapter** (`tests/test_monitoring_files.py`, `BothOperations.test_every_adapter_lists_by_person_and_fetches`). It imports every `*.py` in this folder and checks that each `Adapter` overrides both operations. It asserts the exact set of adapters, so add yours to it.

**Configuration and probe** (`tests/test_telemetry_config.py`). It covers the `{adapter, params, mapping}` checks (secrets in `params`, variable names) and the probe, including with another profile.

Test data is fictitious: identities in `exemplo.invalid`, no real conversation (`tests/test_module_guards.py`, `Privacy`).

## 7. Where to document the tool's telemetry options

In `installation/GUIDE.md`, "Collection through telemetry" (section 5): the adapter to use, and the options that make the text and the tool details arrive. Claude's options are written there today. Put the same options in the profile's `content_options`, so the probe can name them.

## 8. Tool names stay in this folder

A tool or vendor name should appear only in its adapter file, in `profiles/` and in `installation/`. Two guards check this:

- `tests/test_module_guards.py`, `ToolAgnosticism`, scans `platform/people/`, `platform/monitoring/`, `dashboard/`, `skills/` and `meter/`.
  - It skips any path with an `adapters` or `profiles` part.
  - Today's exceptions are in its `EXCEPTIONS` table, each with a reason. Among them are the Claude names in the monitoring core (section 3).
  - When you add a tool, add its name to the `TOOL_NAMES` pattern in the same file, so the guard catches it outside the adapter.
- `tests/test_profiles.py`, `Guard`, rejects the profile's tool names in the core's `.py` files.

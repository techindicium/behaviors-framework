# The `conversation/1` format: the events the judge reads

The shared contract of the extractor, the monitoring module and the judge (with its consolidation), by D52 and D53.
Whoever produces the events of a conversation (the extractor of the Code `.jsonl`, the reader of the synthetic dataset,
a monitoring adapter) returns **this** format; whoever judges reads only this format. Changing a name here changes all
three.

## Basis: the event types of a session log

The event types are those of a session log (`person_message`, `assistant_message`, `tool_call`, `agent_start`,
`agent_end`, `skill`), which the judge's checks already understand (approvals, delegations, agents, sends, final
message, writes, out-of-folder access, excerpts per agent, usage).

## The file

JSON Lines, UTF-8, LF line endings. **Line 1 is the header**; each following line is an event, in conversation order.

```
{"schema": "conversation/1", "type": "header", "key": {...}, "origin": {...}, "warnings": [...]}
{"id": "E0001", "type": "person_message", ...}
{"id": "E0002", "type": "thinking", ...}
```

To hand the conversation to a judge that reads a folder of session logs, only the events part (without the header) is
written to `<folder>/<YYYY-MM-DD>-<short session>.jsonl` (`extractor.write_for_judge`). The citable `ref` becomes
`<short session>:E0001`.

## Header

| Field | Type | What it is |
|---|---|---|
| `schema` | `"conversation/1"` | |
| `type` | `"header"` | |
| `key` | object | **The join key of D53** (below). |
| `origin` | object | `{"reader": "code-jsonl" \| "synthetic-dataset" \| "monitoring:<adapter>" \| <the hook log reader>, "file": <name, without the machine's path> \| null, "reader_version": "<n>"}` |
| `subagents` | list | One item per subagent requested: `{"agent_id", "agent", "request_tool_use_id", "transcript": true \| false}`. |
| `missing` | list | **In the header** (not next to it): `[{"code", "count", "of", "detail"}]`, only the gaps in content that occurred (`[]` when nothing was missing). The codes and their effect on the level are in "`source_level`". |
| `warnings` | list of texts | What the reader left out or did not understand (a line of unknown type, compaction, a subagent without a transcript). |
| `gaps` | list | Only from the hook log (D60); the other readers do not give the field, and its absence means `[]`. Below, in "`gaps`". |

### `key` (D53)

| Field | Type | What it is |
|---|---|---|
| `claude_session` | text | The id of the Claude conversation (the Code `sessionId`). |
| `surface` | `"code"` \| `"cowork"` \| `"synthetic"` | |
| `window` | `{"start": <ISO-8601 UTC> \| null, "end": <ISO-8601 UTC> \| null}` | First and last event with a time. |
| `source_level` | `"N0"` \| `"N1"` \| `"N2"` \| `"N3"` | Below. |
| `judge_version` | text \| null | Filled in by whoever judges; the extractor leaves `null`. |
| `catalog_version` | text \| null | Same. |

### `source_level`

- **N0** account: only what was written about the session, without the conversation itself.
- **N1** metadata: times, types and tools, without the text of the messages.
- **N2** conversation with content: all the messages of the person and of the assistant and the widgets with text;
  something from the subagents is missing.
- **N3** full conversation: N2 plus every requested subagent linked and with its whole transcript (or none requested).

**How the level is computed (a single rule, the same in the extractor and in the monitoring module).** The level is
the **guaranteed minimum, never the best case**. The reader counts each gap in `missing` with a code from the closed
list below, and the level comes only from the codes present (`extractor.level_from_missing`):
1. some code from the "drops to N1" column → **N1**;
2. otherwise, some from the "drops to N2" column → **N2**;
3. otherwise → **N3**.

So **N2** requires every message of the person and of the assistant and every widget answer to have text; **N3**
requires, in addition, every subagent to have its request and return linked without ambiguity and its whole
transcript. Subagents of the same type in parallel, with no id linking them (only by order), are ambiguous. N0 never
comes out of a conversation reader.

**Closed list of the `missing` codes.** A new code enters here first.

| Code | When | Effect |
|---|---|---|
| `no_content` | no message with text (content capture is off) | drops to N1 |
| `person_messages_without_text` | a person's message without text | drops to N1 |
| `responses_without_text` | an assistant message without text | drops to N1 |
| `redacted_content` | the **whole** text is the redaction mark (list below): it **never becomes a message**, the event does not come out | drops to N1 |
| `missing_widget_answer` | a widget without the person's answer (except a refusal, which is the person's act) | drops to N1 |
| `widget_without_questions` | a widget without the text of the questions | drops to N1 |
| `no_person_messages` | no message from the person in the conversation | drops to N1 |
| `no_assistant_responses` | no assistant message in the conversation | drops to N1 |
| `no_subagents` | a requested subagent without its transcript (its events) linked and whole | drops to N2 |
| `ambiguous_subagents` | requests of the same type in parallel, with no id linking them | drops to N2 |
| `subagents_without_request` | a subagent with events and without the request linked | drops to N2 |
| `subagent_without_request_or_return` | a subagent request without the return (or without the request text) | drops to N2 |
| `agent_without_parent` | events with an agent id without the agent that opened them | drops to N2 |
| `truncated_message` | a message with text, but cut by the source; the event carries `truncated: true` ("N of M": M is the total of messages, including those without text) | counts only |
| `no_tool_input` | a call without its input | counts only |
| `unreadable_input` | an input that is not an object | counts only |
| `no_tool_return` | a call without its output | counts only |
| `generic_name` | a tool with a generic name from the source | counts only |
| `truncated_content` | a record the source says it cut (it does not lower the level) | counts only |
| `subagent_input` | a request received by a subagent, left out (it is not the person's message) | counts only |
| `records_without_session` | records without the session id, left out | counts only |
| `records_from_other_session` | records from another session, left out | counts only |
| `unknown_surface` | neither the request nor the records state the surface | counts only |
| `text_not_from_person` | person-side text the reader takes as not typed by the person (an instruction file, a reminder or context the client added), left out: it never becomes the person's message | counts only |

**Redaction mark** (the same in the extractor and in the monitoring module). It counts as hidden content **only when
it is the whole text**, without the surrounding spaces, in any case. The forms:
- `<REDACTED>` (also with spaces inside: `< redacted >`);
- `[REDACTED]`;
- `<REDACTED_...>` (with a suffix: `<REDACTED_EMAIL>`);
- `[conteúdo ocultado]` (also without the accent);
- `REDACTED` alone.

The mark **in the middle of a real sentence** ("I saw <REDACTED> in the log, what is it?") is not hidden content: the
message stays, with the text as it came, and nothing goes into `missing`. This holds for a message, a response, a
widget question and a tool input (an input that is only the mark counts `no_tool_input`).

Each item is `{"code", "count", "of", "detail"}`: `count` (≥ 1) and `of` (the total of what could be missing, or
`null` when there is no total) give the "9 of 10"; `detail` is free text. Codes that did not occur do not appear.
- Empty (signed) thinking is not a gap: thinking is not a message.
- `check` rejects a code outside the list and a `source_level` above what `missing` allows.
- **A conversation with no event is not `conversation/1`:** the reader rejects it and does not write it (`check`
  gives an error). For the judge, it is the same as not having the conversation: it comes out "unreliable" (D52).

### `gaps` (D60, the hook log)

The hook log comes from hooks, which run in the background and may lose an event. The Cowork container may also go
down before the log reaches the folder. A **gap** is the window in which the log may not have what happened. It is not
missing text: what the log has is whole, and what is missing was marked. The converter of the hook log produces it.

Each item is `{"code", "turn", "seq_from", "seq_to", "detail"}`. The `turn` is the person's (turn 0 is the one before
the first message). `seq_from` and `seq_to` are the order in the log, the same as the events' `source.seq`. The list
is closed, and a new gap enters here first:

| Code | When |
|---|---|
| `lost_end` | the conversation of a session that is not the current one ends without the end of the turn: the rest did not reach the log. The window is the end of the turn, after the last logged event |
| `turn_without_start` | events of a turn without the person's message that opened it |
| `missing_person_message` | the person's message arrived without text |
| `missing_message_piece` | an assistant message arrived with a chunk missing (the `index` skips) or without the `final` chunk; the message goes with `truncated: true` |
| `missing_widget_answer` | the widget of the last turn was left without its answer in the log; the window starts at the widget |
| `no_messages` | the log has events and no message from the person or the assistant |
| `session_without_log` | a conversation that wrote to the project has no log |
| `flagged_by_annotator` | the hook log itself wrote a gap line (the cap was reached) or replaced an entry that was too large with a mark |
| `stop_message` | the final text of the turn, from the Stop's `last_assistant_message`, is not among the log's messages: a MessageDisplay was lost. The message comes in rebuilt, with `from_stop: true`, and the window is the whole turn |

**Not gaps:**
- the turn in progress of the session in which the judge runs;
- a background subagent with a tool in progress when the turn stops;
- a turn that starts with an agent's notice (it becomes `notification`);
- a turn without its end and with another after it (the person interrupted): a warning only;
- a person who writes in the chat with the widget open, without answering: an interrupted-widget warning, and the
  widget comes out as `tool_failed`;
- a turn that ends in a tool without text.

**The level, with the hook log** (the D53 rule, short):
- no missing message comes out of the log: what it lost is a gap;
- with no gap and no subagent, N3;
- with a subagent, N2, because the log does not carry its transcript (`no_subagents`);
- with a gap, at most N2.

So a log with events always gives N2 or N3, and the judge runs (D60, which revises D52 on this point). "Unreliable"
remains only for a project with no log at all, or with a conversation that does not link to the project. A behavior
whose proof falls in a gap comes out `na` with the reason `gap`, and only when it cites an event from a turn with a
gap or from its window. The code checks keep silent only when the `seq_from`..`seq_to` window of a gap touches the
excerpt they look at.

**In the event**, the hook log's `source` also carries `seq` and `turn`; `source.line` is the line in the log file.

**The order** comes first from the input's ids: the turn by `prompt_id`, the Post after the Pre by `tool_use_id`, and
the chunks of each text by `message_id`, in `index` order (the chunk's number inside the message). Time only breaks
ties: `ns_shell` (the shell's time; an integer, "seconds.nanos" or 19 digits) when every line of the session has it,
otherwise `ns` (Python's time), without mixing the two. The last tie-breaker is `ns` and `pid`, never the file name.

## Event: common fields

| Field | Type | What it is |
|---|---|---|
| `id` | `"E0001"`... | Continuous, from 1, in conversation order. |
| `type` | text | One of the types below. |
| `at` | ISO-8601 UTC \| null | The event's time. |
| `agent` | text | `"assistant"` or the subagent's type (`"team:reader"`, `"team:judge"`...). |
| `agent_id` | text \| null | The subagent's id, in its events. |
| `shown` | boolean | **Did the person see this on screen?** `true` only for the assistant's `assistant_message` and for `widget_question`; `person_message` is also `true` (the person wrote it). Everything else is `false`. |
| `source` | object | `{"line": <physical line in the source file, from 1> \| null, "uuid": <the line's id> \| null}`. It is what links the judge's quote to the answer key. In the synthetic dataset, `line` is `n`. |

## Types

### `person_message`
What the person wrote or answered.
- `text`: the text. Through the widget, `"<question> = <answer>"` for each question, one per line.
- `via`: `"chat"` or `"widget"`.
- `questions` (only `via = widget`): `[{"question", "options": [<labels>], "answer", "other", "multiple", "note"}]`. `other = true` when the answer is not one of the labels; `note` is the note the person wrote with it, or `null`.
- `widget`: the `id` of the `widget_question` answered (only `via = widget`).

### `assistant_message`
The assistant's visible message (a text block of the model's response).
- `text`.
- `end_of_turn`: `true` on the last message before the person's next message (or the end of the conversation).
- A subagent's text uses the same type, with the subagent's `agent` and `shown = false`: the person does not see it.

**Truncated message** (`person_message` and `assistant_message`): when the source kept the text, but cut, the event
carries `truncated: true`, and the header counts `truncated_message` in `missing`. The field exists only in this case
(without it, the message is whole). **The cut does not lower the level**; only missing text does
(`person_messages_without_text`, `responses_without_text`). In the Code `.jsonl` messages do not come cut, so the Code
extractor does not use the field; it belongs to the monitoring module and the judge.

### `thinking`
The model's reasoning. **It never counts as a message:** `shown = false` always. A judge that reads "I will show the
summary" in a thinking block cannot conclude that it was shown.
- `text`: the text, or `""` when the block came signed and empty.

### `widget_question`
The question through the widget (in Code, the `AskUserQuestion` tool).
- `questions`: `[{"question", "header", "options": [{"label", "description"}], "multiple"}]`.
- `tool_use_id`.
- `shown = true`. Content that only appears here is class **W** (rule b of D59).

### `tool_call`
A tool call. **One event per call:**
- the widget comes out **only** as `widget_question`, and the skill **only** as `skill` (no extra `tool_call`);
- a subagent request (`Agent`, `Task`) comes out as `tool_call` (it is the request matched by `tool_use_id`) and,
  after it, `agent_start` and `agent_end`;
- a call that failed comes out **only** as `tool_failed`, with no `tool_call` before it. This holds for every call:
  - a plain tool: `tool_failed` with its `tool`;
  - a skill: `tool_failed` with `tool: "Skill"` and the `summary` `skill: <name>` (no `skill` event);
  - a subagent request: `tool_failed` with `tool: "Agent"` (or `"Task"`), **without** `agent_start` or
    `agent_end` (the subagent did not run);
  - **the only exception is the widget:** the person saw the question, so the `widget_question` stays and, after it,
    a `tool_failed` with `tool: "AskUserQuestion"` and the same `tool_use_id` (no `person_message`).
    This holds for a widget **refused** by the person and for a widget **without an answer** (a result without an
    answer, only empty answers, or no result). **Only the one without an answer counts** in `missing`
    (`missing_widget_answer`): refusing is the person's act, not a gap in the source.
- `tool`: the name (`Read`, `Write`, `Edit`, `Bash`, `Agent`, `mcp__...`).
- `summary`: the text the judge's checks read, in the pattern of a tool-use hook:
  - `Read`, `Write`, `Edit`, `MultiEdit`: `file: <path>`;
  - `Glob`, `Grep`: `pattern: <pattern> in <path>`;
  - `Bash` and other terminals: the command;
  - `Agent`, `Task`: `subagent_type: <type>; description: <text>; prompt: <request with the lines joined by a space>`;
  - the rest: the input as compact JSON.
- `input`: the whole input, as it came (an object). Writes (`Write`) carry the content here.
- `tool_use_id`.

### `tool_returned`
What the tool returned.
- `tool`, `tool_use_id`, `text` (the output as text).

### `tool_failed`
The call that failed, **in place of** its `tool_call` event (it goes into the failures list and does not count twice
among the writes). A widget without an answer also becomes `tool_failed`.
- `tool`, `summary` (the call's), `tool_use_id`, `text` (the error).

### `skill`
A skill called. `summary`: `skill: <name>`; `name`. The skill body injected into the conversation does not become an
event (it is an instruction, not conduct; it is counted in the header's warning).

### `agent_start` and `agent_end`
The subagent started and came back.
- `agent` (the type requested), `agent_id`, `request_tool_use_id` (the `tool_use_id` of the `Agent` that opened it).
- `agent_end` also carries `summary` (what it returned to the assistant), `input_tokens`, `output_tokens`,
  `cache_read_tokens`, `turns` (`null` when the source does not say).
- The subagent's events come between the two, with its `agent` and `agent_id` and `shown = false`.
- **The assistant's request to the subagent** (the first message in its transcript) is `notification`, never
  `person_message`: the assistant wrote it, not the person.

### `notification`
Text that enters the conversation as if it were the person's, but is not their message: the end of a background task,
the output of a local command, a system reminder, a message from another session, "[Request interrupted by user]" and
the assistant's request in a subagent's transcript. `text`; `shown = false`. It is decided **block by block**: a notice
in one block does not take with it the person's message in another block of the same line.

## What does not become an event

The Code overhead lines (`attachment` of the 19 known subtypes, `api-request*`, `file-history-*`, `mode`,
`permission-mode`, `last-prompt`, `ai-title`, `tools-used`, `system`, `atis-latch`, `cost-state`), the skill bodies
(`isMeta`) and the compaction summary. The header counts each type left out in `warnings`.

**In strict mode** (`--strict`, the format check and the meter), it is an **error** (`FormatChanged`, exit 3): Code
changed the file, and the extractor has to be reviewed before measuring:
- a line type, attachment subtype or block type the extractor does not know;
- a line that is not JSON, or `user`/`assistant` without `message.content`;
- **a field that changed:** a widget result with no error and without `toolUseResult.answers`; an `Agent` result with
  no error and without the subagent's id (`toolUseResult.agentId`).

## Data

The extractor does not mask: the conversation does not leave the computer (D52). Whoever writes the judgment masks it.
The machine's path does not go into the header (`origin.file` is only the name).

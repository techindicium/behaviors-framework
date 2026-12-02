"""From an AI assistant's telemetry to `conversation/1` events (the agnostic core of the monitoring module, D55).

It reads records already normalized by the adapter (`interface.check_record`) and returns the header and the
events of the `conversation/1` format (`meter/FORMAT.md`).

The events and attribute keys are those of the record contract (`vocabulary.EVENTS` and `ATTRIBUTES` below), not
those of a monitoring tool: any adapter delivers the same records. The assistant's own names (its tools, its
surfaces, its tool input fields) come from its profile, through `vocabulary.Vocabulary`; the core only knows the
concepts (`vocabulary.CONCEPTS`). The events keep the tool's own names (`tool`), as the assistant called them.

Rules:
- it never invents an event: each one comes from a record and carries its `ref` in `fonte.uuid`; words with no text,
  or only with the redaction mark (`<REDACTED>`), do not become an event: they become a `missing` item;
- a record without session confirmation (its `session.id`, or the session the tool gives it) stays out; if only
  that is left, the fetch fails loudly;
- thinking only comes out if the source carries it, as `thinking`, always `shown: false`; it never becomes words;
- an event with `agent_id` belongs to a subagent: it is never the conductor's words nor shown;
- the level is the **guaranteed minimum** and comes only from the `missing` codes (`level_from_missing`, the same as
  the F1 extractor's): the closed list and the effect of each one are in FORMAT.md (0f08615) and in `MISSING_*` below;
- `missing` goes in the header, `[{code, count, of, detail}]`;
- words cut by the source carry `truncated: true` and count in `truncated_message`, without lowering the level;
- the conductor's request to the subagent comes out as `notification`, never as the person's words;
- a failed call is a single event, `tool_failed`; the widget is the exception (`widget_question` stays).
"""

from __future__ import annotations

import json
import re

from .interface import MalformedResponse, iso_time, parse_time

READER_VERSION = "3"

# Attribute names, in order of preference. Those marked (?) are NOT CONFIRMED in the documentation read: session 2
# checks against a real record and fixes them here, in a single place. `input` and `output` are where the adapter puts
# the input and the output when the monitoring tool stores them outside the attributes (in the span, the output is `output`).
ATTRIBUTES = {
    "session": ("session.id",),
    "person_text": ("prompt", "input"),
    "assistant_text": ("response", "assistant_response", "text", "content", "output"),  # (?) besides `response`
    "tool": ("tool_name",),
    "input": ("tool_input", "tool_parameters", "input"),
    "output": ("tool.output", "output", "tool_output", "tool_result"),  # only in the span, with the tool content option on
    "success": ("success",),
    "error": ("error",),
    "decision": ("decision",),
    "tool_use_id": ("tool_use_id",),  # (?)
    "agent_id": ("agent_id", "agent.id"),
    "parent_agent": ("parent_agent_id", "parent_agent.id"),
    "agent_type": ("agent_type",),
    "service": ("service.name",),
    # person-side text the adapter takes as not typed by the person (an instruction file, a reminder the client added):
    # the adapter sends it without the text and with this mark; it is counted (`text_not_from_person`), never shown
    "not_person": ("not_person_text",),
    # usage (D106, `usage.py`): the attributes of the `api_request` event. The cache write comes as a single
    # number; the two marked (?) are the split into 5 minutes and 1 hour, which the documentation read does not have:
    # without them, everything goes to 5 minutes, with the `cache_not_split` mark
    "model": ("model",),
    "input_tokens": ("input_tokens",),
    "output_tokens": ("output_tokens",),
    "cache_read_tokens": ("cache_read_tokens",),
    "cache_write_tokens": ("cache_creation_tokens",),
    "cache_write_5m_tokens": ("cache_creation_5m_tokens",),  # (?)
    "cache_write_1h_tokens": ("cache_creation_1h_tokens",),  # (?)
    "cost_usd": ("cost_usd",),
    # who uses the assistant, only to count distinct people in `skill_calls` (X4); it never leaves the operation
    "user": ("user.account_uuid", "user.id", "user.email"),
}

# The telemetry events that become conversation. The rest (api_request, api_error, plugin_loaded...) is counted and
# left out, like the overhead lines in the F1 extractor. `api_request` is read separately, by `usage.py` (D106).
HANDLED_EVENTS = ("user_prompt", "assistant_response", "tool_result", "tool_decision", "subagent_completed")
REFUSALS = ("reject", "rejected", "deny", "denied")
# The widget answers inside the tool output, `"question"="answer"`, when the input does not carry them.
_ANSWER_IN_TEXT = re.compile(r'"([^"]*)"="([^"]*)"')
# The mark the telemetry puts in place of disabled content (`<REDACTED>` in the `response`) and variants; the
# same as the F1 extractor's `OCULTADO`, plus the bare word.
REDACTION = re.compile(r"\s*(<\s*redacted\s*>|\[\s*redacted\s*\]|<\s*redacted_[a-z_]*\s*>|\[\s*conte[uú]do ocultado\s*\]|"
                       r"redacted)\s*", re.I)

# The closed list of `missing` codes and the effect of each on the level: the table in F1's FORMAT.md (0f08615,
# "The closed list of `missing` codes"). A new code goes in there first. The test ties this table to that one.
MISSING_MESSAGE = ("no_content", "person_messages_without_text", "responses_without_text", "redacted_content",
                   "missing_widget_answer", "widget_without_questions", "no_person_messages",
                   "no_assistant_responses")  # lower to N1
MISSING_SUBAGENT = ("no_subagents", "ambiguous_subagents", "subagents_without_request",
                    "subagent_without_request_or_return", "agent_without_parent")  # lower to N2
MISSING_COUNT_ONLY = ("truncated_message", "no_tool_input", "unreadable_input", "no_tool_return",
                      "generic_name", "truncated_content", "subagent_input", "records_without_session",
                      "records_from_other_session", "unknown_surface", "text_not_from_person")
MISSING_CODES = MISSING_MESSAGE + MISSING_SUBAGENT + MISSING_COUNT_ONLY
# Outside the FORMATO, only for this front: a window with no record at all. It does not go into a `conversation/1` (a
# conversation without events is not `conversation/1`, and `to_jsonl` refuses); it only appears in the fetch result.
NOTHING_IN_WINDOW = "nothing_in_window"


def level_from_missing(missing: list) -> str:
    """The same calculation as F1's `extractor.level_from_missing`: N1 with missing words; N2 with a missing subagent;
    N3 with none. Those that only count (words cut, tool without input or output...) do not lower it."""
    codes = {f["code"] for f in missing}
    if codes & set(MISSING_MESSAGE):
        return "N1"
    if codes & set(MISSING_SUBAGENT):
        return "N2"
    return "N3"


def get_attr(attrs: dict, key: str):
    for name in ATTRIBUTES[key]:
        v = attrs.get(name)
        if v is not None and v != "":
            return v
    return None


def parse_json(v):
    if isinstance(v, str) and v[:1] in ("{", "["):
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


def _to_text(v):
    if v is None:
        return None
    if isinstance(v, str):
        return v
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


def is_redacted(v) -> bool:
    return isinstance(v, str) and bool(REDACTION.fullmatch(v))


def _content(v):
    """The text, or None if there is no text or it is only the redaction mark. Returns (text, redacted)."""
    t = _to_text(v)
    if t is None or not t.strip():
        return None, False
    if is_redacted(t):
        return None, True
    return t, False


def to_bool(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, str) and v.lower() in ("true", "false"):
        return v.lower() == "true"
    return None


def _is_truncated(attrs: dict) -> bool:
    return any(str(k).endswith("truncated") and to_bool(v) for k, v in attrs.items())


def _blocks(v):
    """Content blocks (messages API format), only if the source brought them that way: a list of objects with `type`.
    The Code telemetry sends only text in `response`; a gateway or another source may send blocks."""
    if isinstance(v, list):
        items = v
    elif isinstance(v, str) and v[:1] == "[":
        items = parse_json(v)
    else:
        return None
    if isinstance(items, list) and items and all(isinstance(b, dict) and "type" in b for b in items):
        return items
    return None


def tool_summary(name: str, tool_input, vocab) -> str:
    """The `summary` in the V1 hook pattern (FORMAT.md, type `tool_call`), by the tool's concept."""
    if not isinstance(tool_input, dict):
        return ""
    concept, field = vocab.concept(name), vocab.field
    if concept == "file_access":
        return f"file: {field(tool_input, concept, 'file', '')}"
    if concept == "file_search":
        return f"pattern: {field(tool_input, concept, 'pattern', '')} in {field(tool_input, concept, 'path', '')}"
    if concept == "shell" and vocab.has_field(tool_input, concept, "command"):
        return str(field(tool_input, concept, "command"))
    if concept == "subagent":
        request = " ".join(str(field(tool_input, concept, "request", "")).splitlines())
        return (f"subagent_type: {field(tool_input, concept, 'type', '')}; "
                f"description: {field(tool_input, concept, 'description', '')}; prompt: {request}")
    return json.dumps(tool_input, ensure_ascii=False, separators=(",", ":"))


def _norm_type(t) -> str:
    return str(t).split(":")[-1] if t else ""


def _surface(used: list, requested, warnings: list, vocab):
    """The session surface: the requested one or, without it, the one the `service.name` shows by the profile rules."""
    seen = set()
    for *_, r in used:
        s = vocab.surface_of_service(get_attr(r["attributes"], "service"))
        if s is not None:
            seen.add(s)
    if len(seen) > 1:
        raise MalformedResponse("records of two surfaces in the same session")
    observed = next(iter(seen), None)
    if requested and observed and observed != requested:
        # m4 of the review: a service name may not be confirmed; the requested one applies, with a warning.
        warnings.append(f"requested surface {requested}, but the records' service.name suggests {observed}; the requested one applies")
    elif not requested and observed:
        warnings.append(f"surface deduced from service.name ({observed}); NOT CONFIRMED by the request")
    return requested or observed


def build(records: list, session: str, start, end, surface, adapter: str, vocab) -> dict:
    """The `conversation/1` header and events of the records, read with the assistant's vocabulary
    (`vocabulary.Vocabulary`)."""
    read, outside, ignored, used = len(records), 0, {}, []
    no_session = other_session = accepted = 0
    for i, r in enumerate(records):
        at = parse_time(r["at"])
        if at < start or at > end:
            outside += 1
            continue
        stated = {str(s) for s in (get_attr(r["attributes"], "session"), r.get("session")) if s is not None}
        if not stated:
            no_session += 1
            continue
        if stated != {session}:  # another session, or the record and the tool disagree
            other_session += 1
            continue
        accepted += 1
        name = r["event"].rsplit(".", 1)[-1]
        if name not in HANDLED_EVENTS:
            ignored[name] = ignored.get(name, 0) + 1
            continue
        used.append((at, r.get("sequence") or 0, i, name, r))
    if not accepted and (no_session or other_session):
        raise MalformedResponse(f"no confirmed record of the requested session ({no_session} without the session id, "
                                f"{other_session} of another session)")
    used.sort(key=lambda u: u[:3])
    extra_warnings = []
    surf = _surface(used, surface, extra_warnings, vocab)
    generic = (None, *vocab.generic_names)

    # 1st pass: who is a subagent, of which type, and the subagent requests.
    types, sub_order, first_of_sub, decisions, requests = {}, [], {}, {}, []
    for at, seq, i, name, r in used:
        a = r["attributes"]
        aid = _to_text(get_attr(a, "agent_id"))
        if aid and name != "subagent_completed" and aid not in first_of_sub:
            first_of_sub[aid] = (at, 0, seq, i)
            sub_order.append(aid)
        if aid and get_attr(a, "agent_type"):
            types[aid] = str(get_attr(a, "agent_type"))
        tuid = _to_text(get_attr(a, "tool_use_id"))
        if name == "tool_decision" and tuid:
            decisions[tuid] = (at, 1, seq, i)
        if (name == "tool_result" and not aid and vocab.concept(get_attr(a, "tool")) == "subagent"
                and to_bool(get_attr(a, "success")) is not False):
            tool_input = parse_json(get_attr(a, "input"))
            tool_input = tool_input if isinstance(tool_input, dict) else {}
            requests.append({"ref": r["ref"], "type": vocab.field(tool_input, "subagent", "type"), "agent_id": None,
                             "has_request": bool(_content(vocab.field(tool_input, "subagent", "request"))[0]),
                             "has_return": _content(get_attr(a, "output"))[0] is not None})
    # I7: links the request to the subagent only without ambiguity: one request and one subagent of that type in the
    # session. With more than one of the same type (in parallel, in the team), the order is not enough, and nothing is linked.
    ambiguous = 0
    for t in {_norm_type(p["type"]) for p in requests if p["type"]}:
        ps = [p for p in requests if _norm_type(p["type"]) == t]
        subs = [a for a in sub_order if types.get(a) not in generic and _norm_type(types[a]) == t]
        if len(ps) == 1 and len(subs) == 1:
            ps[0]["agent_id"] = subs[0]
        elif subs:
            ambiguous += len(ps)
    linked = {p["agent_id"] for p in requests if p["agent_id"]}
    subs_without_request = [a for a in sub_order if a not in linked]
    by_ref = {p["ref"]: p for p in requests}

    # 2nd pass: the events.
    items, counts = [], {}

    def count(key, n=1):
        counts[key] = counts.get(key, 0) + n

    def new_event(order_key, kind, at, ref, aid, shown, **fields):
        ev = {"id": None, "type": kind, "at": iso_time(at), "agent": "assistant" if aid is None else None,
              "agent_id": aid, "shown": shown, "source": {"line": None, "uuid": ref}}
        ev.update(fields)
        items.append((order_key, len(items), ev))
        return ev

    for at, seq, i, name, r in used:
        a, ref = r["attributes"], r["ref"]
        aid = _to_text(get_attr(a, "agent_id"))
        if aid and get_attr(a, "parent_agent") is None and name != "subagent_completed":
            count("agent_without_parent")
        k = (at, 1, seq, i)
        truncated = _is_truncated(a)
        if truncated and name not in ("user_prompt", "assistant_response"):
            count("truncated")
        if name == "user_prompt" and to_bool(get_attr(a, "not_person")):
            count("not_person")  # not the person's words: never an event, whatever text it carries
            continue
        if name == "user_prompt":
            text, red = _content(get_attr(a, "person_text"))
            if aid:  # the conductor's request to the subagent: `notification`, never the person's words (FORMATO, 0f08615)
                if text:
                    new_event(k, "notification", at, ref, aid, False, text=text)
                else:
                    count("subagent_input")
                continue
            count("person_total")
            if text:
                ev = new_event(k, "person_message", at, ref, None, True, text=text, via="chat")
                if truncated:
                    ev["truncated"] = True
                    count("truncated_message")
            elif red:
                count("person_redacted")
            else:
                count("person_no_text")
        elif name == "assistant_response":
            if not aid:
                count("assistant_total")
            raw = get_attr(a, "assistant_text")
            blocks = _blocks(raw)
            pieces = [raw] if blocks is None else [b.get("text") for b in blocks if b.get("type") == "text"]
            found = hidden = False
            for b in blocks or []:
                if b.get("type") in ("thinking", "redacted_thinking"):
                    new_event(k, "thinking", at, ref, aid, False, text=str(b.get("thinking") or ""))
            for piece in pieces:
                text, red = _content(piece)
                hidden = hidden or red
                if text:
                    ev = new_event(k, "assistant_message", at, ref, aid, aid is None, text=text, end_of_turn=False)
                    found = True
                    if truncated:
                        ev["truncated"] = True
            if found and truncated and not aid:
                count("truncated_message")
            if not found and not aid:
                count("assistant_redacted" if hidden else "assistant_no_text")
        elif name == "tool_decision":
            if str(get_attr(a, "decision") or "").lower() in REFUSALS:
                extra_warnings.append(f"permission refused: {get_attr(a, 'tool')} at {iso_time(at)} ({ref})")
        elif name == "tool_result":
            _tool_events(a, ref, at, k, aid, by_ref, decisions, first_of_sub, new_event, count, vocab)

    items.sort(key=lambda x: (x[0], x[1]))
    events = [ev for _, _, ev in items]
    type_of = {p["agent_id"]: p["type"] for p in requests if p["agent_id"]}
    last = None
    for n, ev in enumerate(events, 1):
        ev["id"] = f"E{n:04d}"
        if ev["agent"] is None:
            ev["agent"] = types.get(ev["agent_id"]) or type_of.get(ev["agent_id"]) or "unknown"
        if ev["type"] == "person_message" and ev["agent_id"] is None:
            if last is not None:
                last["end_of_turn"] = True
            last = None
        elif ev["type"] == "assistant_message" and ev["agent_id"] is None:
            last = ev
    if last is not None:
        last["end_of_turn"] = True
    for ev in events:
        if "_widget" in ev:
            ev["widget"] = ev.pop("_widget")["id"]
    for t in types.values():
        if t in vocab.generic_names:
            count("generic_name")

    subagents = [{"agent_id": p["agent_id"], "agent": p["type"], "request_tool_use_id": p.get("tool_use_id"),
                  "transcript": bool(p["agent_id"]) and any(e["agent_id"] == p["agent_id"] for e in events)}
                 for p in requests]
    counts["ambiguous"] = ambiguous
    counts["subs_without_request"], counts["subs_total"] = len(subs_without_request), len(sub_order)
    counts["no_session"], counts["other_session"], counts["read"] = no_session, other_session, read

    # The level comes only from the `missing` codes (the single FORMATO rule, the same as the F1 extractor's).
    missing = _missing(used, counts, subagents, requests, surf, vocab)
    level = level_from_missing(missing) if used else None
    warnings = list(extra_warnings)
    if any(e["type"] == "person_message" and e.get("via") == "widget" for e in events):
        warnings.append("the person's note in the widget is not read from this source: `note: null` means not read")
    if ignored:
        warnings.append("records left out: " + ", ".join(f"{k} ({v})" for k, v in sorted(ignored.items())))
    if outside:
        warnings.append(f"{outside} records outside the requested window, left out")
    timed = [e["at"] for e in events if e["at"]]
    header = {"schema": "conversation/1", "type": "header",
              "key": {"claude_session": session, "surface": surf,
                      "window": {"start": timed[0] if timed else None,
                                 "end": timed[-1] if timed else None},
                      "source_level": level, "judge_version": None, "catalog_version": None},
              "origin": {"reader": f"monitoring:{adapter}", "file": None, "reader_version": READER_VERSION},
              "subagents": subagents, "missing": missing, "warnings": warnings}
    return {"header": header, "events": events, "missing": missing,
            "records": {"read": read, "used": len(used), "outside_window": outside, "ignored": ignored,
                        "no_session": no_session, "other_session": other_session}}


def _tool_events(a, ref, at, k, aid, by_ref, decisions, first_of_sub, new_event, count, vocab):
    name = get_attr(a, "tool")
    if not isinstance(name, str) or not name:
        raise MalformedResponse(f"record {ref}: tool result without the tool name")
    count("tools_total")
    raw = get_attr(a, "input")
    if is_redacted(raw):  # hidden input: counts as no input, which does not lower N2 (it is not words)
        raw = None
    raw = parse_json(raw)
    tool_input = raw if isinstance(raw, dict) or raw is None else None
    if raw is None:
        count("no_input")
    elif tool_input is None:
        count("unreadable_input")
    concept = vocab.concept(name)
    field = vocab.field
    if concept == "external_tool":
        # the real name: the server and the tool, in the attributes or in the input, by the profile's names
        server = vocab.field(a, concept, "server") or vocab.field(tool_input or {}, concept, "server")
        tool = vocab.field(a, concept, "tool") or vocab.field(tool_input or {}, concept, "tool")
        if server and tool:
            name = vocab.external_name(server, tool)
            concept = vocab.concept(name)
        else:
            count("generic_name")
    output, _ = _content(get_attr(a, "output"))  # hidden output: counts as no output, which does not lower N2
    success, error = to_bool(get_attr(a, "success")), _to_text(get_attr(a, "error"))
    tuid = _to_text(get_attr(a, "tool_use_id"))
    sub = aid is not None

    skill_name = field(tool_input or {}, concept, "name") if concept == "skill_use" else None
    summary = f"skill: {skill_name or ''}" if concept == "skill_use" else tool_summary(name, tool_input, vocab)
    if success is False and concept != "question_to_person":
        # FORMATO (0f08615): a failed call is a single event, `tool_failed`, in place of its type; the skill
        # with the tool's name and `summary: "skill: <name>"`; a subagent request without `agent_start` or `agent_end`.
        new_event(k, "tool_failed", at, ref, aid, False, tool=name, summary=summary, tool_use_id=tuid,
                  text=error)
        return
    if concept == "question_to_person":
        questions = []
        for q in field(tool_input or {}, concept, "questions") or []:
            if isinstance(q, dict):
                questions.append({"question": field(q, concept, "question"), "header": field(q, concept, "header"),
                                  "options": [{"label": field(o, concept, "label"),
                                               "description": field(o, concept, "description")}
                                             for o in field(q, concept, "options") or [] if isinstance(o, dict)],
                                  "multiple": bool(field(q, concept, "multiple", False))})
        if not sub:
            count("widget_total")
            if not questions:
                count("widget_no_questions")
        w = new_event(k, "widget_question", at, ref, aid, not sub, questions=questions, tool_use_id=tuid)
        if success is False:
            # The only FORMATO exception: the person saw the question; `widget_question` stays and `tool_failed`
            # comes with the same `tool_use_id`, without `person_message`. Declining is the person's act, not a source gap.
            new_event(k, "tool_failed", at, ref, aid, False, tool=name, summary="widget without answer",
                      tool_use_id=tuid, text=error)
            return
        answers = field(tool_input or {}, concept, "answers")
        if not isinstance(answers, dict) or not answers:
            answers = dict(_ANSWER_IN_TEXT.findall(output or ""))
        answered, unanswered = [], 0
        for q in questions:
            r, red = _content(answers.get(q["question"]))
            if red and not sub:
                count("widget_redacted")
            if r is None:
                unanswered += 0 if red else 1
                continue
            labels = [o["label"] for o in q["options"]]
            parts = [x.strip() for x in r.split(",")] if q["multiple"] else [r]
            answered.append({"question": q["question"], "options": labels, "answer": r,
                             "other": any(x not in labels for x in parts), "multiple": q["multiple"], "note": None})
        if answered:
            new_event(k, "person_message", at, ref, aid, not sub, via="widget", questions=answered, _widget=w,
                      text="\n".join(f"{x['question']} = {x['answer']}" for x in answered))
        if unanswered and not sub:  # a hidden answer counts in `redacted_content`, not here
            count("widget_no_answer")
        if not answered:  # like the F1 extractor: a widget with no answer also becomes `tool_failed`
            new_event(k, "tool_failed", at, ref, aid, False, tool=name, summary="widget without answer",
                      tool_use_id=tuid, text=output)
        return
    if concept == "skill_use":
        if not skill_name:
            count("generic_name")
        new_event(k, "skill", at, ref, aid, False, tool=name, name=skill_name, summary=summary, tool_use_id=tuid)
        return
    if concept == "subagent" and not sub:
        p = by_ref[ref]
        p["tool_use_id"] = tuid
        begin = decisions.get(tuid) if tuid else None
        if begin is None and p["agent_id"]:
            begin = first_of_sub[p["agent_id"]]
        begin = begin or k
        agent_type = p["type"] or "unknown"
        new_event(begin, "tool_call", begin[0], ref, None, False, tool=name,
                  summary=tool_summary(name, tool_input, vocab), input=tool_input, tool_use_id=tuid)
        start_ev = new_event(begin, "agent_start", begin[0], ref, None, False, request_tool_use_id=tuid)
        start_ev.update(agent=agent_type, agent_id=p["agent_id"])
        end_ev = new_event(k, "agent_end", at, ref, None, False, request_tool_use_id=tuid, summary=output,
                           input_tokens=None, output_tokens=None, cache_read_tokens=None, turns=None)
        end_ev.update(agent=agent_type, agent_id=p["agent_id"])
        if output is None:
            count("no_output")
        return
    new_event(k, "tool_call", at, ref, aid, False, tool=name, summary=tool_summary(name, tool_input, vocab),
              input=tool_input, tool_use_id=tuid)
    if output is not None:
        new_event(k, "tool_returned", at, ref, aid, False, tool=name, tool_use_id=tuid, text=output)
    else:
        count("no_output")


def _missing(used, counts, subagents, requests, surf, vocab) -> list:
    """The header `missing`: `[{code, count, of, detail}]`, only the codes that occurred, from the FORMAT.md closed
    list. `of` is the total of what could be missing, or None when there is no total."""
    if not used:
        return [{"code": NOTHING_IN_WINDOW, "count": 1, "of": None,
                 "detail": "no record of this session in the requested window"}]
    f = []

    def add(code, how_many, of, detail):
        if how_many:
            f.append({"code": code, "count": how_many, "of": of, "detail": detail})

    pt, ps, pr = counts.get("person_total", 0), counts.get("person_no_text", 0), counts.get("person_redacted", 0)
    at, as_, ar = (counts.get("assistant_total", 0), counts.get("assistant_no_text", 0),
                   counts.get("assistant_redacted", 0))
    wt, wr = counts.get("widget_total", 0), counts.get("widget_redacted", 0)
    ft = counts.get("tools_total", 0)
    if (pt or at) and ps + pr == pt and as_ + ar == at:
        add("no_content", pt + at, pt + at, f"no message with text ({pt} from the person, {at} from the assistant): "
                                              "content capture is off or the tool did not keep it")
    else:
        add("person_messages_without_text", ps, pt, f"{ps} of {pt} person messages without text")
        add("responses_without_text", as_, at, f"{as_} of {at} assistant responses without text")
    add("no_person_messages", int(not pt), None, "no person message in the window")
    add("no_assistant_responses", int(not at), None, "no assistant response in the window")
    add("redacted_content", pr + ar + wr, pt + at + wt,
        f"{pr + ar + wr} messages or widget answers with only the redaction mark (<REDACTED>): they do not become messages")
    add("missing_widget_answer", counts.get("widget_no_answer", 0), wt,
        f"{counts.get('widget_no_answer', 0)} of {wt} widget questions without the person's answer")
    add("widget_without_questions", counts.get("widget_no_questions", 0), wt,
        f"{counts.get('widget_no_questions', 0)} of {wt} widgets without the text of the questions")
    without = [s for s in subagents if not s["transcript"]]
    add("no_subagents", len(without), len(subagents),
        f"{len(without)} of {len(subagents)} requested subagents without their events linked")
    add("ambiguous_subagents", counts.get("ambiguous", 0), len(requests),
        f"{counts.get('ambiguous', 0)} subagent requests with another of the same type: with no id to link them, none "
        "was linked")
    add("subagents_without_request", counts.get("subs_without_request", 0), counts.get("subs_total", 0),
        f"{counts.get('subs_without_request', 0)} subagents with events and without the request linked")
    incomplete = [p for p in requests if not (p["has_request"] and p["has_return"])]
    add("subagent_without_request_or_return", len(incomplete), len(requests),
        f"{len(incomplete)} of {len(requests)} subagent requests without the text of the request or of the return")
    add("agent_without_parent", counts.get("agent_without_parent", 0), None,
        f"{counts.get('agent_without_parent', 0)} records with agent_id and without parent_agent_id, treated as a "
        "subagent's and not shown (the documentation says, in summary, that the parent is missing when the main "
        "session opened it: NOT CONFIRMED)")
    add("truncated_message", counts.get("truncated_message", 0), pt + at,
        f"{counts.get('truncated_message', 0)} of {pt + at} messages with the text cut by the source (the event carries it cut)")
    add("no_tool_input", counts.get("no_input", 0), ft,
        f"{counts.get('no_input', 0)} of {ft} calls without the input")
    add("unreadable_input", counts.get("unreadable_input", 0), ft,
        f"{counts.get('unreadable_input', 0)} of {ft} inputs that are not an object (cut?)")
    add("no_tool_return", counts.get("no_output", 0), ft,
        f"{counts.get('no_output', 0)} of {ft} calls without the output")
    add("generic_name", counts.get("generic_name", 0), None,
        f"{counts.get('generic_name', 0)} generic names (the profile's generic names, an external tool without its server or a skill "
        "without a name)")
    add("truncated_content", counts.get("truncated", 0), None,
        f"{counts.get('truncated', 0)} tool records that the source says it cut")
    add("subagent_input", counts.get("subagent_input", 0), None,
        f"{counts.get('subagent_input', 0)} requests received by a subagent without text, left out")
    add("records_without_session", counts.get("no_session", 0), counts.get("read"),
        f"{counts.get('no_session', 0)} records without the session id, left out")
    add("records_from_other_session", counts.get("other_session", 0), counts.get("read"),
        f"{counts.get('other_session', 0)} records from another session, left out")
    add("unknown_surface", int(surf not in vocab.surfaces), None,
        "neither the request nor the records state the surface")
    add("text_not_from_person", counts.get("not_person", 0), None,
        f"{counts.get('not_person', 0)} pieces of person-side text the adapter takes as not typed by the person (an "
        "instruction file, a reminder or context the client added), left out")
    return f

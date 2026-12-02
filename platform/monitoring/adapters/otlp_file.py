"""Adapter for the OpenTelemetry export in files: the OTLP logs (events) in JSON, as the Claude telemetry emits them.

Sources read on 2026-11-25:
- the Claude Code telemetry: https://code.claude.com/docs/en/monitoring-usage (the events `claude_code.user_prompt`,
  `claude_code.assistant_response`, `claude_code.tool_result`, `claude_code.tool_decision`, `claude_code.api_request`
  and `claude_code.subagent_completed`; the standard attributes `session.id`, `user.email`, `user.account_uuid`,
  `user.account_id`, `event.timestamp` and `event.sequence`; the `service.name` `claude-code`, and `claude-code-desktop`
  in the app's Code tab);
- the Cowork one: https://claude.com/docs/cowork/monitoring.md (the same events, without the prefix; the
  `service.name` `cowork`; `enduser.id` in place of the accounts in third-party deployments);
- the OTLP format in JSON: https://opentelemetry.io/docs/specs/otlp/#json-protobuf-encoding (`resourceLogs` →
  `scopeLogs` → `logRecords`; each attribute is `{key, value}`, with the value in an `AnyValue`: `stringValue`,
  `intValue` as text, `boolValue`, `doubleValue`, `arrayValue`, `kvlistValue`, `bytesValue`; the time in
  `timeUnixNano`, as text).

**The conversation text does not come by default.** Without the content options, `prompt` does not exist and
`response` arrives as `<REDACTED>`; the text probe (`platform/people/sources/probe.py`) says which one to turn on:
- in Code: `OTEL_LOG_USER_PROMPTS=1` brings the person's words (and, without `OTEL_LOG_ASSISTANT_RESPONSES`, also the
  answer); `OTEL_LOG_ASSISTANT_RESPONSES=1` brings the answer; `OTEL_LOG_TOOL_DETAILS=1` brings the tool inputs;
- in Cowork: the managed key `otlpContentCapture` with `userPrompts` (and `assistantResponses`; `toolDetails` for the
  tools).

How it reads: the folder the configuration gives (a collector's file exporter, or an export to a storage), the
`*.json`, `*.jsonl` and `*.ndjson` files; each JSON value is an `ExportLogsServiceRequest` (`{"resourceLogs": [...]}`).
What is not a log (`resourceSpans`, `resourceMetrics`) is left out. Each log record becomes an interface record:
the event is the `event.name` attribute (or the body, if it is text), the time is `event.timestamp` (or
`timeUnixNano`), the attributes are the resource ones plus the record ones (the record ones win), and `ref` is the
file, the line and the position. The person is `user.email`, `user.account_uuid`, `user.account_id` or `enduser.id`
(the list is changed in the `person_fields` parameter); `user.id` is an anonymous device id and does not count.
The session listing carries the `service.name` as it came; the core turns it into the surface by the assistant
profile (`telemetry.surfaces`), so another assistant's OTLP export is read with its own profile.

The rest (the folder, the per-person listing, the fetch, the reading rules) is that of the generic adapter
(`generic.py`).
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone

from ..interface import MalformedResponse
from . import generic

DEFAULT_PERSON_FIELDS = ("user.email", "user.account_uuid", "user.account_id", "enduser.id")
OTHER_SIGNALS = ("resourceSpans", "resourceMetrics", "resourceProfiles")


def any_value(v):
    """The OTLP `AnyValue` in JSON to the Python value. Empty becomes None."""
    if not isinstance(v, dict):
        raise MalformedResponse("attribute value outside the OTLP AnyValue")
    if "stringValue" in v:
        return v["stringValue"]
    if "boolValue" in v:
        return bool(v["boolValue"])
    if "intValue" in v:
        try:
            return int(v["intValue"])
        except (TypeError, ValueError):
            raise MalformedResponse("intValue that is not an integer") from None
    if "doubleValue" in v:
        return v["doubleValue"]
    if "arrayValue" in v:
        return [any_value(x) for x in (v["arrayValue"] or {}).get("values") or []]
    if "kvlistValue" in v:
        return attributes_of((v["kvlistValue"] or {}).get("values") or [])
    if "bytesValue" in v:
        return base64.b64decode(v["bytesValue"]).hex() if isinstance(v["bytesValue"], str) else None
    return None


def attributes_of(items) -> dict:
    """The OTLP `[{key, value}]` list to a dictionary."""
    if items is None:
        return {}
    if not isinstance(items, list):
        raise MalformedResponse("OTLP attributes outside a list")
    output = {}
    for kv in items:
        if not isinstance(kv, dict) or not isinstance(kv.get("key"), str):
            raise MalformedResponse("OTLP attribute without key")
        output[kv["key"]] = any_value(kv.get("value") or {})
    return output


def _time_from_nano(nano) -> str | None:
    if isinstance(nano, str) and nano.strip().isdigit():
        nano = int(nano.strip())
    if isinstance(nano, bool) or not isinstance(nano, int) or nano <= 0:
        return None
    d = datetime.fromtimestamp(nano // 1000 / 1_000_000, tz=timezone.utc)
    return generic.iso_time_ms(d)


def mapping(person_fields=DEFAULT_PERSON_FIELDS, files: str = "*.json*") -> dict:
    """The fixed mapping of the flattened format that `items` delivers."""
    return {"schema": generic.SCHEMA, "origin": {"files": files},
            "fields": {"session": "session", "person": [f"attributes/{c}" for c in person_fields], "time": "time",
                       "event": "event", "attributes": "attributes", "sequence": "sequence",
                       "surface": "attributes/service.name"},
            "time": "iso"}


class Adapter(generic.Adapter):
    name = "otlp_file"

    def __init__(self, folder, person_fields=DEFAULT_PERSON_FIELDS, files: str = "*.json*"):
        if isinstance(person_fields, str) or not person_fields \
                or not all(isinstance(c, str) and c.strip() for c in person_fields):
            raise generic.MappingRejected("person_fields: a list of attribute names")
        super().__init__(mapping(tuple(person_fields), files), folder)

    def items(self, obj, ref: str):
        """Each log record of an `ExportLogsServiceRequest`, flattened: {event, time, attributes, session,
        sequence}."""
        if not isinstance(obj, dict):
            raise MalformedResponse(f"{ref}: not an OTLP object")
        if "resourceLogs" not in obj:
            if any(s in obj for s in OTHER_SIGNALS):
                return  # traces and metrics: another signal
            raise MalformedResponse(f"{ref}: not an OTLP logs export (missing resourceLogs)")
        if not isinstance(obj["resourceLogs"], list):
            raise MalformedResponse(f"{ref}: resourceLogs is not a list")
        n = 0
        for rl in obj["resourceLogs"]:
            resource = attributes_of(((rl or {}).get("resource") or {}).get("attributes"))
            for sl in (rl or {}).get("scopeLogs") or []:
                for lr in (sl or {}).get("logRecords") or []:
                    n += 1
                    if not isinstance(lr, dict):
                        raise MalformedResponse(f"{ref}:{n}: log record out of format")
                    attrs = {**resource, **attributes_of(lr.get("attributes"))}
                    body = lr.get("body")
                    body = any_value(body) if isinstance(body, dict) else None
                    event = attrs.get("event.name") or (body if isinstance(body, str) else None)
                    time = attrs.get("event.timestamp") or _time_from_nano(lr.get("timeUnixNano")) \
                        or _time_from_nano(lr.get("observedTimeUnixNano"))
                    yield {"event": event, "time": time, "attributes": attrs, "session": attrs.get("session.id"),
                           "sequence": attrs.get("event.sequence")}, f"{ref}:{n}"

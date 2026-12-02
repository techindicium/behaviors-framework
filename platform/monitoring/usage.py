"""Model usage and skill calls, through the assistant's telemetry (D106, D107): two operations of the monitoring
module, over the same normalized adapter records (`interface.check_record`). Both take the assistant profile
(`profile=`, as `interface.fetch_conversation`): its renames and its tool names come from it.

- **`usage(source, claude_session, start, end)`:** the `api_request` events of a session in the window, one per
  request to the model: `{at, received_at, model, the five tokens, source_cost_usd, agent}`, and the sum per model.
  It never returns conversation text. With no `api_request`, `status = no_usage`. When the telemetry carries the
  cache write without the split into 5 minutes and 1 hour, everything goes to 5 minutes, and the output says
  `cache_not_split`. `agent` is the type of the subagent that made the request, when the telemetry states it (the
  matching sends the review one to the `revisoes` bucket, X1 of 7a).
- **`skill_calls(source, start, end, prefix)`:** how many sessions called each skill whose name starts with `prefix`
  (a plugin's namespace, such as `team:`; required), per month, from the `tool_result` events of the profile's `skill_use` tool across **all** sessions. Counts only. The suppression is here (X4 of 7a): a
  cell with fewer than 3 distinct people (`cost.K_MIN`) (counted by the telemetry user, which never comes out) goes without a
  number; so does a cell with any record lacking the user, because k cannot be checked. It asks the adapter for the
  `list_records_by_event(event, start, end)` method; without it, `status = no_data`.

The session rules are those of `telemetry.build`: only a record with positive session confirmation goes in.
"""

from __future__ import annotations

from . import cost as cost_mod
from .interface import VALID_SESSION, MalformedResponse, check_record, iso_time, parse_time
from .telemetry import get_attr, parse_json, to_bool
from .vocabulary import vocabulary

USAGE_SCHEMA = "monitoring-usage/1"
SKILL_CALLS_SCHEMA = "monitoring-skill-calls/1"
HAS_USAGE, NO_USAGE = "has_usage", "no_usage"
HAS_DATA, NO_DATA = "has_data", "no_data"
CACHE_NOT_SPLIT = "cache_not_split"
LISTING_METHOD = "list_records_by_event"
NO_LISTING = "the adapter does not list the records of all sessions (list_records_by_event)"


def _window(start, end):
    start_utc, end_utc = parse_time(start, "window start"), parse_time(end, "window end")
    if end_utc <= start_utc:
        raise ValueError("the window ends before it starts")
    return start_utc, end_utc


def _records(items) -> list:
    if not isinstance(items, list):
        raise MalformedResponse("the adapter did not return a list of records")
    for i, r in enumerate(items, 1):
        check_record(r, i)
    return items


def _integer(v, where: str, required: bool) -> int:
    """The number of tokens: a non-negative integer, as a number or as text (the telemetry sends text). Missing counts
    as zero when not required; otherwise, fails loudly."""
    if v is None and not required:
        return 0
    if isinstance(v, str) and v.strip().isdigit():
        return int(v.strip())
    if isinstance(v, int) and not isinstance(v, bool) and v >= 0:
        return v
    raise MalformedResponse(f"{where}: not a number of tokens")


def _money(v, where: str):
    if v is None or v == "":
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise MalformedResponse(f"{where}: the cost is not a number") from None
    if x < 0 or isinstance(v, bool):
        raise MalformedResponse(f"{where}: the cost is not a number")
    return x


def usage(source, claude_session: str, start, end, surface: str | None = None, *, profile) -> dict:
    """A session's requests to the model, in the window, and the sum per model (`monitoring-usage/1`). The
    assistant profile is required, as in `interface.fetch_conversation`."""
    if not isinstance(claude_session, str) or not VALID_SESSION.fullmatch(claude_session):
        raise ValueError("session id empty or out of format")
    vocab = vocabulary(profile)
    start_utc, end_utc = _window(start, end)
    records = vocab.translate(_records(source.fetch_records(claude_session, start_utc, end_utc, surface)))
    requests, flags = [], set()
    outside = no_session = other = accepted = 0
    for r in records:
        at = parse_time(r["at"])
        if at < start_utc or at > end_utc:
            outside += 1
            continue
        stated = {str(s) for s in (get_attr(r["attributes"], "session"), r.get("session")) if s is not None}
        if not stated:
            no_session += 1
            continue
        if stated != {claude_session}:
            other += 1
            continue
        accepted += 1
        if r["event"].rsplit(".", 1)[-1] != "api_request":
            continue
        a, where = r["attributes"], f"record {r['ref']}"
        model = get_attr(a, "model")
        if not isinstance(model, str) or not model.strip():
            raise MalformedResponse(f"{where}: model request without the model")
        w5, w1 = get_attr(a, "cache_write_5m_tokens"), get_attr(a, "cache_write_1h_tokens")
        if w5 is None and w1 is None:
            w5, w1 = _integer(get_attr(a, "cache_write_tokens"), where, False), 0
            if w5:
                flags.add(CACHE_NOT_SPLIT)
        else:
            w5, w1 = _integer(w5, where, False), _integer(w1, where, False)
        agent = get_attr(a, "agent_type")
        requests.append({
            "at": iso_time(at),
            "received_at": iso_time(parse_time(r["received_at"])) if r.get("received_at") is not None else None,
            "model": model.strip(),
            "input_tokens": _integer(get_attr(a, "input_tokens"), where, True),
            "output_tokens": _integer(get_attr(a, "output_tokens"), where, True),
            "cache_read_tokens": _integer(get_attr(a, "cache_read_tokens"), where, False),
            "cache_write_5m_tokens": w5, "cache_write_1h_tokens": w1,
            "source_cost_usd": _money(get_attr(a, "cost_usd"), where),
            "agent": str(agent) if agent is not None else None})
    if not accepted and (no_session or other):
        raise MalformedResponse(f"no confirmed record of the requested session ({no_session} without the session id, "
                                f"{other} of another session)")
    requests.sort(key=lambda p: p["at"])
    by_model = {}
    for m in sorted({p["model"] for p in requests}):
        by_model[m] = cost_mod.sum_usage([p for p in requests if p["model"] == m])
    return {"schema": USAGE_SCHEMA, "claude_session": claude_session,
            "requested_window": {"start": iso_time(start_utc), "end": iso_time(end_utc)},
            "status": HAS_USAGE if requests else NO_USAGE, "requests": requests, "by_model": by_model,
            "flags": sorted(flags),
            "records": {"read": len(records), "requests": len(requests), "outside_window": outside,
                        "no_session": no_session, "other_session": other}}


def _skill(a, vocab) -> str | None:
    tool_input = parse_json(get_attr(a, "input"))
    if not isinstance(tool_input, dict):
        return None
    name = vocab.field(tool_input, "skill_use", "name")
    return name if isinstance(name, str) else None


def skill_calls(source, start, end, prefix: str, *, profile) -> dict:
    """The sessions per skill whose name starts with `prefix` and per month, with suppression by distinct people
    (`monitoring-skill-calls/1`). An empty prefix is refused: the count is always of one namespace. Without the
    listing in the adapter, `no_data`."""
    if not isinstance(prefix, str) or not prefix.strip():
        raise ValueError("the skills prefix is required")
    vocab = vocabulary(profile)
    if "skill_use" not in vocab.inputs:
        raise ValueError("the assistant profile has no skill_use tool: there are no skill calls to count")
    start_utc, end_utc = _window(start, end)
    window = {"start": iso_time(start_utc), "end": iso_time(end_utc)}
    list_records = getattr(source, LISTING_METHOD, None)
    if not callable(list_records):
        return {"schema": SKILL_CALLS_SCHEMA, "status": NO_DATA, "reason": NO_LISTING, "requested_window": window,
                "counts": []}
    # the adapter lists by the tool's own event name: the rename the profile declares, read backwards
    listed = next((raw for raw, core in vocab.event_renames.items() if core == "tool_result"), "tool_result")
    records = vocab.translate(_records(list_records(listed, start_utc, end_utc)))
    cells: dict[tuple[str, str], dict] = {}
    outside = no_session = 0
    for r in records:
        at = parse_time(r["at"])
        if at < start_utc or at > end_utc:
            outside += 1
            continue
        a = r["attributes"]
        if r["event"].rsplit(".", 1)[-1] != "tool_result" or vocab.concept(get_attr(a, "tool")) != "skill_use":
            continue
        if to_bool(get_attr(a, "success")) is False:
            continue
        name = _skill(a, vocab)
        if not name or not name.startswith(prefix):
            continue
        session = get_attr(a, "session") or r.get("session")
        if session is None:
            no_session += 1
            continue
        c = cells.setdefault((name, iso_time(at)[:7]), {"sessions": set(), "users": set(), "no_user": False})
        c["sessions"].add(str(session))
        user = get_attr(a, "user")
        if user is None:
            c["no_user"] = True
        else:
            c["users"].add(str(user))
    counts = []
    for (name, month), c in sorted(cells.items()):
        valid = not c["no_user"] and len(c["users"]) >= cost_mod.K_MIN
        counts.append({"skill": name, "month": month, "sessions": len(c["sessions"]) if valid else None,
                       "distinct_users": len(c["users"]) if valid else None, "suppressed": not valid})
    return {"schema": SKILL_CALLS_SCHEMA, "status": HAS_DATA, "requested_window": window, "counts": counts,
            "records": {"read": len(records), "outside_window": outside, "no_session": no_session}}

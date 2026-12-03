"""The interface of the conversation sources and the core of the collection (M26, front 3a; D86, architecture §2.2).

One adapter per source, each in a file in this folder, with an `Adapter(Source)` class. The tool name only appears
in the adapter file (D4). Each adapter declares three constants, checked by `check_adapter`:
- `NAME`: the adapter name (lowercase letters, digits and `_`);
- `TYPE`: one of `TYPES`;
- `FILTERS_BY_USER`: `"yes"` (the source lists only the sessions of the given identities) or `"no"` (it delivers
  everyone's text). With `"no"`, the source only turns on if the configuration has, for it, the admin step with the
  phrase `ADMIN_STEP`.

**The order that protects whoever is out of scope (`collect`):**
1. the adapter receives only the identities of those in the registry with no deletion request (`roster.IdentityLink`)
   and lists their sessions;
2. each session goes in only once, even when listed by more than one identity of the person; listed with different
   owners, it is left without identity. A session without identity stays out and is counted, with no value; one with
   an identity outside the list is discarded without counting anything (with `"no"`) or brings the collection down
   (with `"yes"`: it is a breach of the adapter contract);
3. with the start of the person's observation (`IdentityLink.since`, when the registry gives it), a session that starts
   before it (both in UTC) is discarded with no fetch and no count (§5.2), and one that comes with no readable start
   stays out with no fetch, with the reason `unreadable_date`. Without `since`, there is no cutoff;
4. an open conversation (ends after `closed_until`, or has no end) stays out and is counted;
5. only then does the core compute `person_id` and `conversation_id` (the adapter never computes a pseudonym) and fetch
   the text. Before the mask, with `since`, the `key.window.start` of the fetched header is checked against it
   again: before it, the conversation stays out with the reason `before_start`; with no readable start, with
   `unreadable_date`. If the header states the owner and it is not the person from the listing, it stays out with
   `different_identity`. Then it masks and, with the list of forbidden values, checks; with leftovers, it stays out.

No error message and no summary carries an identity, a session or text. The adapter error propagates as it came.

**A session that does not come** (`retry`, used by the job): with the `retry` dict, a `SessionUnavailable` from
`fetch_conversation` leaves only that session out, in `retry["failed"]` (its line, `conversation_id`, `person_id` and
the error type), and the collection goes on. With `retry["only"]` (a set of `conversation_id`), only those sessions
are looked at: the others in the listing are skipped before any count, and the lines start after
`retry["first_line"] - 1`. The dict also gets `seen` (the `conversation_id` of each session looked at), `open` (those
still open), `fetched` (how many fetches were tried) and `positions` (the listing size). Without `retry`,
`SessionUnavailable` propagates like any other error.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

_PEOPLE = Path(__file__).resolve().parents[1]
if str(_PEOPLE) not in sys.path:
    sys.path.insert(0, str(_PEOPLE))

import texts  # noqa: E402

TYPES = ("ready_conversation", "telemetry", "ready_verdicts", "synthetic")
FILTERS = ("yes", "no")
# the admin's phrase comes from `texts/<language>.json` (`sources.admin_step`): the configuration may carry the
# Portuguese one or the English one, byte for byte
ADMIN_STEP = texts.text("sources.admin_step")
ADMIN_STEPS = tuple(texts.text("sources.admin_step", language) for language in texts.LANGUAGES)
_NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")
IDENTITY_IN_HEADER = ("identity", "user", "email")  # the owner, if the fetched header carries it
_ERROR_TYPE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")  # a type name; anything else is not stored


class SourceRejected(Exception):
    """The source cannot be used as it is (missing configuration, identity outside the registry). The message never
    carries an identifier or text."""


class SessionUnavailable(Exception):
    """The adapter could not deliver this one session (a page the tool will not serve, a read limit, a busy server
    after the retries), and the others may still come. `error_type` is a type name, never a message: no identifier
    and no text; what does not read as a name (`_ERROR_TYPE`) becomes `other`. A failure that reaches the whole
    source (the credential, the listing) is not this one."""

    def __init__(self, error_type: str):
        error_type = error_type if isinstance(error_type, str) and _ERROR_TYPE.fullmatch(error_type) else "other"
        super().__init__(error_type)
        self.error_type = error_type


class Source:
    """The interface of a source. `list_sessions` returns `[{session, identity, surface, start, end}]`, without
    content and only for the given identities; `fetch_conversation` returns the lines of a `conversation/1` or
    `conversation/2`, or raises `SessionUnavailable` when only that session cannot come."""

    NAME = ""
    TYPE = ""
    FILTERS_BY_USER = ""
    VERSION = "1"

    def list_sessions(self, window: dict | None, identities) -> list[dict]:
        raise NotImplementedError

    def fetch_conversation(self, session: str) -> list[dict]:
        raise NotImplementedError


def check_adapter(source) -> None:
    """The adapter's three constants. Outside the format, `SourceRejected`."""
    if not isinstance(source.NAME, str) or not _NAME.fullmatch(source.NAME):
        raise SourceRejected("the adapter does not declare a valid NAME")
    if source.TYPE not in TYPES:
        raise SourceRejected(f"the adapter declares a TYPE outside {TYPES}")
    if source.FILTERS_BY_USER not in FILTERS:
        raise SourceRejected(f"the adapter declares FILTERS_BY_USER outside {FILTERS}")


def enable(source, config: dict | None) -> None:
    """Checks the adapter and, with `"no"`, the admin step: `config["sources"][NAME]["admin_step"]` with the exact
    phrase, in Portuguese or in English (`ADMIN_STEPS`). Without it, the source does not turn on."""
    check_adapter(source)
    if source.FILTERS_BY_USER == "yes":
        return
    source_config = (((config or {}).get("sources") or {}).get(source.NAME) or {})
    if not isinstance(source_config, dict) or source_config.get("admin_step") not in ADMIN_STEPS:
        raise SourceRejected("this source delivers everyone's text and only turns on with the admin step in the configuration: "
                             f"\"{ADMIN_STEP}\"")


def _is_open(end, closed_until: str) -> bool:
    return not isinstance(end, str) or not end or end > closed_until


def _before_start(start, since) -> str | None:
    """None without `since` (no cutoff), or if the start is at `since` or later, both in UTC (P6: by instant, not by
    day). Otherwise, the reason: `unreadable_date` (no start, or outside the format: the end does not say when the
    conversation started; F1-b) or `before_start`."""
    import contract
    if since is None:
        return None
    begin, cutoff = contract.utc_instant(start), contract.utc_instant(since)
    if begin is None or cutoff is None:
        return "unreadable_date"
    return "before_start" if begin < cutoff else None


def _header_start(lines):
    """The `key.window.start` of the fetched conversation header (`conversation/1`), or None."""
    header = lines[0] if isinstance(lines, list) and lines and isinstance(lines[0], dict) else {}
    key = header.get("key") if isinstance(header.get("key"), dict) else {}
    window = key.get("window") if isinstance(key.get("window"), dict) else {}
    return window.get("start")


def _owner_matches(lines, identity_link, canonical: str) -> bool:
    """Reinforcement: if the fetched conversation header states the owner (in one of the keys of
    `IDENTITY_IN_HEADER`), it must be the person from the listing. Today's `conversation/1` does not carry the owner,
    and then only the listing check applies."""
    header = lines[0] if isinstance(lines, list) and lines and isinstance(lines[0], dict) else {}
    for key in IDENTITY_IN_HEADER:
        if key in header and identity_link.canonical(header[key]) != canonical:
            return False
    return True


def _one_per_session(sessions: list[dict], identity_link) -> list[tuple[int, dict]]:
    """(position in the listing, session), one per session id, before the cap, the counts and the refusals (phase 7
    review: a person with other identities had the same session listed once per identity). The first one stays, at its
    position. If the listings of the same session state different owners (two people from the registry, or one with
    and another without an owner), the session comes out without identity: it stays out and is counted once."""
    import copy
    order, by_id = [], {}
    for position, s in enumerate(sessions, 1):
        sid = s["session"]
        if sid not in by_id:
            by_id[sid] = (position, s, set())
            order.append(sid)
        identity = s.get("identity")
        has_identity = isinstance(identity, str) and identity.strip()
        by_id[sid][2].add(identity_link.canonical(identity) if has_identity else None)
    out = []
    for sid in order:
        position, s, owners = by_id[sid]
        if len(owners) > 1:
            s = dict(copy.deepcopy(s), identity=None)
        out.append((position, s))
    return out


def collect(source, window: dict | None, identity_link, salt, config: dict | None, closed_until: str, names=None,
            forbidden: dict | None = None, retry: dict | None = None) -> tuple[list[dict], dict]:
    """(conversations, summary) from a source, in the order that protects whoever is out of scope.

    `identity_link` is the current `roster.IdentityLink`; `closed_until` (ISO, UTC) separates a closed conversation from an open
    one. Each conversation is `{person_id, conversation_id, session_end, lines}`, with the lines already masked. The
    summary only has counts: `listed`, `no_identity`, `open`, `mask_leftovers`, `collected`, and `rejected`
    (`[{line, reason}]`, the line is the session's position in the listing, for `load_rejected`, in the `line` and
    `reason` columns)."""
    import contract
    import mask

    enable(source, config)
    identities = identity_link.identities()
    sessions = source.list_sessions(window, sorted(identities)) if identities else []
    if not isinstance(sessions, list):
        raise SourceRejected("the adapter did not return a list of sessions")
    # the whole listing is checked before any fetch: a contract breach stops the collection without reading anything
    for s in sessions:
        if not isinstance(s, dict) or not isinstance(s.get("session"), str) or not s["session"].strip():
            raise SourceRejected("the adapter listed a session out of format")
        identity = s.get("identity")
        if source.FILTERS_BY_USER == "yes" and isinstance(identity, str) and identity.strip() \
                and identity_link.canonical(identity) is None:
            raise SourceRejected("the adapter says it filters by user and listed a session of someone not on the "
                                "list: the collection stops")
    summary = {"listed": 0, "no_identity": 0, "open": 0, "mask_leftovers": 0, "collected": 0, "rejected": []}
    conversations = []
    only, shift = None, 0
    if retry is not None:
        only, shift = retry.get("only"), int(retry.get("first_line") or 1) - 1
        retry.update(failed=[], seen=set(), open=set(), fetched=0, positions=len(sessions))
    for position, s in _one_per_session(sessions, identity_link):
        position += shift
        if retry is not None:
            cid = contract.conversation_id(s["session"], salt)
            if only is not None and cid not in only:
                continue  # the retry pass looks only at the waiting sessions; the rest was settled before
            retry["seen"].add(cid)
        identity = s.get("identity")
        if not isinstance(identity, str) or not identity.strip():
            summary["no_identity"] += 1
            summary["rejected"].append({"line": position, "reason": "no_identity"})
            continue
        canonical = identity_link.canonical(identity)
        if canonical is None:
            continue  # whoever is outside the registry (only in a `no` source): no count, no pseudonym, no fetch
        since = identity_link.since(canonical)
        reason = _before_start(s.get("start"), since)
        if reason == "before_start":
            continue  # F1: a conversation from before the start of the observation is out of scope; not even counted
        if reason:  # no readable start: out, no fetch, counted with no value
            summary["rejected"].append({"line": position, "reason": reason})
            continue
        summary["listed"] += 1
        if _is_open(s.get("end"), closed_until):
            summary["open"] += 1
            if retry is not None:
                retry["open"].add(cid)
            continue
        pid = contract.person_id(canonical, salt)
        cid = contract.conversation_id(s["session"], salt)
        if retry is None:
            raw = source.fetch_conversation(s["session"])
        else:
            retry["fetched"] += 1
            try:
                raw = source.fetch_conversation(s["session"])
            except SessionUnavailable as e:  # only this session stays out; the job keeps it to try again
                retry["failed"].append({"line": position, "conversation_id": cid, "person_id": pid,
                                        "error_type": e.error_type})
                continue
        # F1-b: the list and the header may diverge; the start that counts is also that of the fetched conversation
        reason = _before_start(_header_start(raw), since)
        if reason:
            summary["rejected"].append({"line": position, "reason": reason})
            continue
        if not _owner_matches(raw, identity_link, canonical):
            summary["rejected"].append({"line": position, "reason": "different_identity"})
            continue
        lines = mask.mask_conversation(raw, names)
        if forbidden and mask.check(lines, forbidden):
            summary["mask_leftovers"] += 1
            continue
        conversations.append({"person_id": pid, "conversation_id": cid, "session_end": s["end"], "lines": lines})
        summary["collected"] += 1
    return conversations, summary

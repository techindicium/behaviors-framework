"""The "telemetry" source (M26, front 3a; architecture §2.2): the conversations through the monitoring tool.

The job assembles it from the configuration (`sources/config.py`: the adapter and, for the generic one, the
mapping). It uses an adapter from `platform/monitoring/` (the agnostic interface of D55) that, besides
`fetch_records`, can list a user's sessions: `list_user_sessions(identity, start, end)` returns
`[{session, identity, surface, start, end}]`. The listing is one call per identity, only for those in the
registry: the filter is in the source itself (`FILTERS_BY_USER = "yes"`). A session that comes back under more than
one identity (the same person by e-mail and by account) comes out only once. Without that operation, the source
refuses. The owner of each session comes from the monitor and must be the requested identity: with no owner, the
session stays out; with another one, the collection stops.

The conversation comes from `monitoring.interface.fetch_conversation`, in `conversation/1` (the header and the events).
The credential belongs to the monitoring adapter, which reads it from the environment; here there is no network and no
credential.
"""

from __future__ import annotations

import sys
from pathlib import Path

from . import SessionUnavailable, Source, SourceRejected

_PLATFORM = Path(__file__).resolve().parents[2]


def _key(identity: str) -> str:
    """The same normalization as the registry: no spaces at the ends and in lowercase."""
    return identity.strip().lower()


def _monitoring():
    """The monitoring interface, imported only when the source turns on (the job bundle does not carry it unless
    needed)."""
    if str(_PLATFORM) not in sys.path:
        sys.path.insert(0, str(_PLATFORM))
    from monitoring import interface
    return interface


def _vocabulary():
    """The assistant's telemetry names (the `telemetry` section of its profile, `contract.profile`), read by the
    monitoring core (`monitoring/vocabulary.py`)."""
    _monitoring()
    people = str(_PLATFORM / "people")
    if people not in sys.path:
        sys.path.insert(0, people)
    import contract
    from monitoring.vocabulary import vocabulary
    return vocabulary(contract.profile("assistant"))


class Adapter(Source):
    NAME = "telemetry"
    TYPE = "telemetry"
    FILTERS_BY_USER = "yes"

    def __init__(self, monitor):
        # phase 3: the interface base listing only refuses; the adapter's one applies
        if not callable(getattr(monitor, "list_user_sessions", None)) \
                or not _monitoring().lists_by_user(monitor) \
                or not callable(getattr(monitor, "fetch_records", None)):
            raise SourceRejected("the monitoring adapter does not list the sessions by user: without that, the source "
                                "would deliver everyone's conversation")
        self._monitor = monitor
        self._sessions: dict[str, tuple] = {}

    def list_sessions(self, window, identities) -> list[dict]:
        """The sessions of the given identities, one call per identity. The `{start, end}` window is required."""
        if not isinstance(window, dict) or not window.get("start") or not window.get("end"):
            raise SourceRejected("the telemetry source needs the window with start and end")
        mon, vocab = _monitoring(), _vocabulary()
        start_dt, end_dt = (mon.parse_time(window["start"], "window start"),
                            mon.parse_time(window["end"], "window end"))
        out, seen = [], set()
        for identity in identities or []:
            sessions = self._monitor.list_user_sessions(identity, start_dt, end_dt)
            if not isinstance(sessions, list):
                raise mon.MalformedResponse("the session listing is not a list")
            for s in sessions:
                if not isinstance(s, dict) or not isinstance(s.get("session"), str):
                    raise mon.MalformedResponse("listed session out of format")
                # the listing may carry the tool's service name: the surface comes from the assistant profile
                s = dict(s, surface=vocab.listing_surface(s.get("surface")))
                # F2 of 7a: the owner comes from the monitor, never from the requested identity. With no owner, the
                # session comes out without identity (the core leaves it out and counts it) and cannot be fetched;
                # with another owner, the filter failed
                owner = s.get("identity")
                if not isinstance(owner, str) or not owner.strip():
                    if s["session"] in seen:
                        continue
                    seen.add(s["session"])
                    out.append({"session": s["session"], "identity": None, "surface": s.get("surface"),
                                "start": s.get("start"), "end": s.get("end")})
                    continue
                if _key(owner) != _key(identity):
                    raise SourceRejected("the monitor returned, in one person's listing, a session of another: the "
                                        "collection stops")
                # phase 7 review: a person with other identities (the e-mail and the account) has the same session in
                # both listings; it comes out only once (the core also removes the duplicate, for every source)
                if s["session"] in seen:
                    continue
                seen.add(s["session"])
                # the fetch covers the whole session, also the part outside the requested window
                s_start = mon.parse_time(s["start"], "session start") if s.get("start") else start_dt
                s_end = mon.parse_time(s["end"], "session end") if s.get("end") else end_dt
                self._sessions[s["session"]] = (min(start_dt, s_start), max(end_dt, s_end), s.get("surface"))
                out.append({"session": s["session"], "identity": owner, "surface": s.get("surface"),
                            "start": s.get("start"), "end": s.get("end")})
        return out

    def fetch_conversation(self, session: str) -> list[dict]:
        """The `conversation/1` of an already listed session: the header on line 1 and the events."""
        if session not in self._sessions:
            raise SourceRejected("session not listed: list the sessions of the roster identities before fetching")
        start_dt, end_dt, surface = self._sessions[session]
        mon = _monitoring()
        try:
            r = mon.fetch_conversation(self._monitor, session, start_dt, end_dt, surface, profile=_vocabulary())
        except mon.AuthenticationError:
            raise  # the credential reaches every session: the whole source stops
        except (mon.SourceError, ValueError) as e:
            # only this session did not come (a page the tool will not serve, a read limit, a busy server after the
            # retries, a response out of format): the job keeps it to try again. The type name only, never the message
            raise SessionUnavailable(type(e).__name__) from None
        return [r["header"], *r["events"]]

"""The "telemetria" source (M26, front 3a; architecture §2.2): the conversations through the monitoring tool.

The job assembles it from the configuration (`fontes/configuracao.py`: the adapter and, for the generic one, the
mapping). It uses an adapter from `plataforma/monitoramento/` (the agnostic interface of D55) that, besides
`fetch_records`, can list a user's sessions: `list_user_sessions(identity, start, end)` returns
`[{session, identity, surface, start, end}]`. The listing is one call per identity, only for those in the
registry: the filter is in the source itself (`FILTERS_BY_USER = "sim"`). A session that comes back under more than
one identity (the same person by e-mail and by account) comes out only once. Without that operation, the source
refuses. The owner of each session comes from the monitor and must be the requested identity: with no owner, the
session stays out; with another one, the collection stops.

The conversation comes from `monitoramento.interface.fetch_conversation`, in `conversation/1` (the header and the events).
The credential belongs to the monitoring adapter, which reads it from the environment; here there is no network and no
credential.
"""

from __future__ import annotations

import sys
from pathlib import Path

from . import Source, SourceRejected

_PLATFORM = Path(__file__).resolve().parents[2]


def _key(identity: str) -> str:
    """The same normalization as the registry: no spaces at the ends and in lowercase."""
    return identity.strip().lower()


def _monitoring():
    """The monitoring interface, imported only when the source turns on (the job bundle does not carry it unless
    needed)."""
    if str(_PLATFORM) not in sys.path:
        sys.path.insert(0, str(_PLATFORM))
    from monitoramento import interface
    return interface


class Adapter(Source):
    NAME = "telemetria"
    TYPE = "telemetria"
    FILTERS_BY_USER = "sim"

    def __init__(self, monitor):
        # phase 3: the interface base listing only refuses; the adapter's one applies
        if not callable(getattr(monitor, "list_user_sessions", None)) \
                or not _monitoring().lists_by_user(monitor) \
                or not callable(getattr(monitor, "fetch_records", None)):
            raise SourceRejected("o adaptador de monitoramento não lista as sessões por usuário: sem isso, a fonte "
                                "entregaria a conversa de todos")
        self._monitor = monitor
        self._sessions: dict[str, tuple] = {}

    def list_sessions(self, window, identities) -> list[dict]:
        """The sessions of the given identities, one call per identity. The `{start, end}` window is required."""
        if not isinstance(window, dict) or not window.get("start") or not window.get("end"):
            raise SourceRejected("a fonte telemetria precisa da janela com início e fim")
        mon = _monitoring()
        start_dt, end_dt = (mon.parse_time(window["start"], "início da janela"),
                            mon.parse_time(window["end"], "fim da janela"))
        out, seen = [], set()
        for identity in identities or []:
            sessions = self._monitor.list_user_sessions(identity, start_dt, end_dt)
            if not isinstance(sessions, list):
                raise mon.MalformedResponse("a listagem de sessões não é uma lista")
            for s in sessions:
                if not isinstance(s, dict) or not isinstance(s.get("session"), str):
                    raise mon.MalformedResponse("sessão listada fora do formato")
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
                    raise SourceRejected("o monitor devolveu, na listagem de uma pessoa, uma sessão de outra: a "
                                        "coleta para")
                # phase 7 review: a person with other identities (the e-mail and the account) has the same session in
                # both listings; it comes out only once (the core also removes the duplicate, for every source)
                if s["session"] in seen:
                    continue
                seen.add(s["session"])
                # the fetch covers the whole session, also the part outside the requested window
                s_start = mon.parse_time(s["start"], "início da sessão") if s.get("start") else start_dt
                s_end = mon.parse_time(s["end"], "fim da sessão") if s.get("end") else end_dt
                self._sessions[s["session"]] = (min(start_dt, s_start), max(end_dt, s_end), s.get("surface"))
                out.append({"session": s["session"], "identity": owner, "surface": s.get("surface"),
                            "start": s.get("start"), "end": s.get("end")})
        return out

    def fetch_conversation(self, session: str) -> list[dict]:
        """The `conversation/1` of an already listed session: the header on line 1 and the events."""
        if session not in self._sessions:
            raise SourceRejected("sessão não listada: liste as sessões das identidades do cadastro antes de buscar")
        start_dt, end_dt, surface = self._sessions[session]
        r = _monitoring().fetch_conversation(self._monitor, session, start_dt, end_dt, surface)
        return [r["header"], *r["events"]]

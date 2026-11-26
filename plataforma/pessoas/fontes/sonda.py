"""The text probe (framework phase 3; part of the configuration): does the telemetry carry the person's words AND the
AI's answer?

It reads a real record (in the tests, a fictitious one) through the same interface as the collection
(`monitoramento.interface.fetch_conversation`) and confirms both sides. Without both, it says which telemetry option to
turn on, and the configuration stops there.

**An assistant's telemetry may not carry the text by default.** The option that brings it belongs to the assistant,
not to the core: it comes from the assistant profile (`content_options`, per side and per surface; `FORMATO.md`,
"Os perfis"), where the official sources also are. Without the option in the profile, the message only says the text
still needs to be turned on in the telemetry.

The output never carries conversation text or identity: only whether each side came, how many sessions were read, the
options to turn on and the message (from `textos/<language>.json`, `telemetria.sonda.*`).
"""

from __future__ import annotations

import sys
from pathlib import Path

_PEOPLE = Path(__file__).resolve().parents[1]
_PLATFORM = _PEOPLE.parent
for _p in (_PEOPLE, _PLATFORM):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import contrato  # noqa: E402
import textos  # noqa: E402

SCHEMA = "text-probe/1"
MAX_SESSIONS = 5


def _sides(events: list) -> tuple[bool, bool]:
    """(the person's words came, the AI's answer came), only from the main assistant and with text."""
    person = any(e.get("type") == "mensagem_pessoa" and not e.get("agent_id") and str(e.get("text") or "").strip()
                 for e in events)
    ai = any(e.get("type") == "mensagem_condutor" and not e.get("agent_id") and str(e.get("text") or "").strip()
             for e in events)
    return person, ai


def _options(side: str, surface) -> list:
    """The option that brings the side, by the assistant profile: the surface's one; a surface outside the profile
    gets those of all surfaces (in name order); with no option in the profile, none."""
    by_surface = contrato.profile("assistant")["content_options"][side]
    if surface in by_surface:
        return list(by_surface[surface])
    return [o for s in sorted(by_surface) for o in by_surface[s]]


def result(person: bool, ai: bool, sessions: int, surface=None, language: str = textos.DEFAULT) -> dict:
    """The probe output from what was seen."""
    ok = person and ai
    enable = []
    if sessions and not person:
        enable += _options("person_text", surface)
    if sessions and not ai:
        enable += [o for o in _options("assistant_text", surface) if o not in enable]
    if not sessions:
        message = textos.text("telemetria.sonda.sem_sessao", language)
    elif ok:
        message = textos.text("telemetria.sonda.ok", language, sessoes=sessions)
    else:
        # the text keys keep the Portuguese side names (`telemetria.sonda.fala_da_pessoa`)
        missing = [textos.text(f"telemetria.sonda.{text_key}", language)
                   for text_key, came in (("fala_da_pessoa", person), ("resposta_da_ia", ai)) if not came]
        message = textos.text("telemetria.sonda.falta", language, sessoes=sessions,
                              o_que=textos.text("telemetria.sonda.e", language).join(missing),
                              ligar="; ".join(enable) or textos.text("telemetria.sonda.sem_opcao_no_perfil", language))
    return {"schema": SCHEMA, "ok": ok, "person_text": person, "assistant_text": ai, "sessions_read": sessions,
            "surface": surface, "enable": enable, "message": message}


def probe_conversation(fetched: dict, language: str = textos.DEFAULT) -> dict:
    """The probe over an already fetched conversation (the result of `fetch_conversation`)."""
    person, ai = _sides(fetched.get("events") or [])
    surface_ = ((fetched.get("header") or {}).get("key") or {}).get("surface")
    return result(person, ai, 1, surface_, language)


def probe_records(records: list, session: str, start, end, surface=None,
                  language: str = textos.DEFAULT) -> dict:
    """The probe over records that the person configuring pasted or exported (in the adapter contract)."""
    from monitoramento import interface

    class _List(interface.MonitoringSource):
        name = "sonda"

        def fetch_records(self, *_a):
            return records

    return probe_conversation(interface.fetch_conversation(_List(), session, start, end, surface), language)


def probe(monitor, identity, start, end, language: str = textos.DEFAULT,
          maximum: int = MAX_SESSIONS, since=None) -> dict:
    """The probe through the configured source: lists the person's sessions in the window and reads up to `maximum`,
    from the most recent backwards, until it finds one with both sides. The person is the one configuring (or a
    volunteer), never someone outside the registry.

    Phase 7 review, the same scope as the collection: `identity` is one identity or the list of them (the main one
    and the others in the registry; each session counts once), and with `since` (the start of the person's
    observation) a session that starts before it, or with no readable start, is not read."""
    from monitoramento import interface
    start_dt, end_dt = interface.parse_time(start, "início da janela"), interface.parse_time(end, "fim da janela")
    identities = [identity] if isinstance(identity, str) else list(identity or [])
    sessions, seen = [], set()
    for i in identities:
        for s in monitor.list_user_sessions(i, start_dt, end_dt):
            if not isinstance(s, dict) or not isinstance(s.get("session"), str) or not s.get("identity") \
                    or s["session"] in seen:
                continue
            if since is not None:
                begin, cutoff = contrato.utc_instant(s.get("start")), contrato.utc_instant(since)
                if begin is None or cutoff is None or begin < cutoff:
                    continue
            seen.add(s["session"])
            sessions.append(s)
    sessions.sort(key=lambda s: str(s.get("end") or s.get("start") or ""), reverse=True)
    person = ai = False
    read_count, surface_ = 0, None
    for s in sessions[:maximum]:
        s_start = interface.parse_time(s["start"], "início da sessão") if s.get("start") else start_dt
        s_end = interface.parse_time(s["end"], "fim da sessão") if s.get("end") else end_dt
        fetched = interface.fetch_conversation(monitor, s["session"], min(start_dt, s_start), max(end_dt, s_end),
                                               s.get("surface"))
        read_count += 1
        p, i = _sides(fetched["events"])
        surface_ = surface_ or (fetched["header"]["key"] or {}).get("surface")
        person, ai = person or p, ai or i
        if p and i:
            person = ai = True
            break
    return result(person, ai, read_count, surface_, language)

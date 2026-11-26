"""The "telemetria" source (M26, front 3a; architecture §2.2): the conversations through the monitoring tool.

The job assembles it from the configuration (`fontes/configuracao.py`: the adapter and, for the generic one, the
mapping). It uses an adapter from `plataforma/monitoramento/` (the agnostic interface of D55) that, besides
`fetch_records`, can list a user's sessions: `list_user_sessions(identity, start, end)` returns
`[{session, identity, surface, start, end}]`. The listing is one call per identity, only for those in the
registry: the filter is in the source itself (`FILTRA_POR_USUARIO = "sim"`). A session that comes back under more than
one identity (the same person by e-mail and by account) comes out only once. Without that operation, the source
refuses. The owner of each session comes from the monitor and must be the requested identity: with no owner, the
session stays out; with another one, the collection stops.

The conversation comes from `monitoramento.interface.fetch_conversation`, in `conversa/1` (the header and the events).
The credential belongs to the monitoring adapter, which reads it from the environment; here there is no network and no
credential.
"""

from __future__ import annotations

import sys
from pathlib import Path

from . import Fonte, FonteRecusada

_PLATAFORMA = Path(__file__).resolve().parents[2]


def _chave(identidade: str) -> str:
    """The same normalization as the registry: no spaces at the ends and in lowercase."""
    return identidade.strip().lower()


def _monitoramento():
    """The monitoring interface, imported only when the source turns on (the job bundle does not carry it unless
    needed)."""
    if str(_PLATAFORMA) not in sys.path:
        sys.path.insert(0, str(_PLATAFORMA))
    from monitoramento import interface
    return interface


class Adaptador(Fonte):
    NOME = "telemetria"
    TIPO = "telemetria"
    FILTRA_POR_USUARIO = "sim"

    def __init__(self, monitor):
        # phase 3: the interface base listing only refuses; the adapter's one applies
        if not callable(getattr(monitor, "list_user_sessions", None)) \
                or not _monitoramento().lists_by_user(monitor) \
                or not callable(getattr(monitor, "fetch_records", None)):
            raise FonteRecusada("o adaptador de monitoramento não lista as sessões por usuário: sem isso, a fonte "
                                "entregaria a conversa de todos")
        self._monitor = monitor
        self._sessoes: dict[str, tuple] = {}

    def listar_sessoes(self, janela, identidades) -> list[dict]:
        """The sessions of the given identities, one call per identity. The `{inicio, fim}` window is required."""
        if not isinstance(janela, dict) or not janela.get("inicio") or not janela.get("fim"):
            raise FonteRecusada("a fonte telemetria precisa da janela com início e fim")
        mon = _monitoramento()
        ini, fim = mon.parse_time(janela["inicio"], "início da janela"), mon.parse_time(janela["fim"], "fim da janela")
        saida, vistas = [], set()
        for identidade in identidades or []:
            sessoes = self._monitor.list_user_sessions(identidade, ini, fim)
            if not isinstance(sessoes, list):
                raise mon.MalformedResponse("a listagem de sessões não é uma lista")
            for s in sessoes:
                if not isinstance(s, dict) or not isinstance(s.get("session"), str):
                    raise mon.MalformedResponse("sessão listada fora do formato")
                # F2 of 7a: the owner comes from the monitor, never from the requested identity. With no owner, the
                # session comes out without identity (the core leaves it out and counts it) and cannot be fetched;
                # with another owner, the filter failed
                dono = s.get("identity")
                if not isinstance(dono, str) or not dono.strip():
                    if s["session"] in vistas:
                        continue
                    vistas.add(s["session"])
                    saida.append({"sessao": s["session"], "identidade": None, "superficie": s.get("surface"),
                                  "inicio": s.get("start"), "fim": s.get("end")})
                    continue
                if _chave(dono) != _chave(identidade):
                    raise FonteRecusada("o monitor devolveu, na listagem de uma pessoa, uma sessão de outra: a "
                                        "coleta para")
                # phase 7 review: a person with other identities (the e-mail and the account) has the same session in
                # both listings; it comes out only once (the core also removes the duplicate, for every source)
                if s["session"] in vistas:
                    continue
                vistas.add(s["session"])
                # the fetch covers the whole session, also the part outside the requested window
                s_ini = mon.parse_time(s["start"], "início da sessão") if s.get("start") else ini
                s_fim = mon.parse_time(s["end"], "fim da sessão") if s.get("end") else fim
                self._sessoes[s["session"]] = (min(ini, s_ini), max(fim, s_fim), s.get("surface"))
                saida.append({"sessao": s["session"], "identidade": dono, "superficie": s.get("surface"),
                              "inicio": s.get("start"), "fim": s.get("end")})
        return saida

    def buscar_conversa(self, sessao: str) -> list[dict]:
        """The `conversa/1` of an already listed session: the header on line 1 and the events."""
        if sessao not in self._sessoes:
            raise FonteRecusada("sessão não listada: liste as sessões das identidades do cadastro antes de buscar")
        ini, fim, superficie = self._sessoes[sessao]
        r = _monitoramento().fetch_conversation(self._monitor, sessao, ini, fim, superficie)
        return [r["header"], *r["events"]]

"""The text probe (framework phase 3; part of the configuration): does the telemetry carry the person's words AND the
AI's answer?

It reads a real record (in the tests, a fictitious one) through the same interface as the collection
(`monitoramento.interface.fetch_conversation`) and confirms both sides. Without both, it says which telemetry option to
turn on, and the configuration stops there.

**An assistant's telemetry may not carry the text by default.** The option that brings it belongs to the assistant,
not to the core: it comes from the assistant profile (`opcoes_de_conteudo`, per side and per surface; `FORMATO.md`,
"Os perfis"), where the official sources also are. Without the option in the profile, the message only says the text
still needs to be turned on in the telemetry.

The output never carries conversation text or identity: only whether each side came, how many sessions were read, the
options to turn on and the message (from `textos/<idioma>.json`, `telemetria.sonda.*`).
"""

from __future__ import annotations

import sys
from pathlib import Path

_PESSOAS = Path(__file__).resolve().parents[1]
_PLATAFORMA = _PESSOAS.parent
for _p in (_PESSOAS, _PLATAFORMA):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import contrato  # noqa: E402
import textos  # noqa: E402

ESQUEMA = "sonda-texto/1"
MAXIMO_DE_SESSOES = 5


def _lados(eventos: list) -> tuple[bool, bool]:
    """(the person's words came, the AI's answer came), only from the main assistant and with text."""
    pessoa = any(e.get("tipo") == "mensagem_pessoa" and not e.get("agent_id") and str(e.get("texto") or "").strip()
                 for e in eventos)
    ia = any(e.get("tipo") == "mensagem_condutor" and not e.get("agent_id") and str(e.get("texto") or "").strip()
             for e in eventos)
    return pessoa, ia


def _opcoes(lado: str, superficie) -> list:
    """The option that brings the side, by the assistant profile: the surface's one; a surface outside the profile
    gets those of all surfaces (in name order); with no option in the profile, none."""
    por_sup = contrato.perfil("assistente")["opcoes_de_conteudo"][lado]
    if superficie in por_sup:
        return list(por_sup[superficie])
    return [o for s in sorted(por_sup) for o in por_sup[s]]


def resultado(pessoa: bool, ia: bool, sessoes: int, superficie=None, idioma: str = textos.PADRAO) -> dict:
    """The probe output from what was seen."""
    ok = pessoa and ia
    ligar = []
    if sessoes and not pessoa:
        ligar += _opcoes("fala_da_pessoa", superficie)
    if sessoes and not ia:
        ligar += [o for o in _opcoes("resposta_da_ia", superficie) if o not in ligar]
    if not sessoes:
        mensagem = textos.texto("telemetria.sonda.sem_sessao", idioma)
    elif ok:
        mensagem = textos.texto("telemetria.sonda.ok", idioma, sessoes=sessoes)
    else:
        faltam = [textos.texto(f"telemetria.sonda.{lado}", idioma)
                  for lado, veio in (("fala_da_pessoa", pessoa), ("resposta_da_ia", ia)) if not veio]
        mensagem = textos.texto("telemetria.sonda.falta", idioma, sessoes=sessoes,
                                o_que=textos.texto("telemetria.sonda.e", idioma).join(faltam),
                                ligar="; ".join(ligar) or textos.texto("telemetria.sonda.sem_opcao_no_perfil", idioma))
    return {"esquema": ESQUEMA, "ok": ok, "fala_da_pessoa": pessoa, "resposta_da_ia": ia, "sessoes_lidas": sessoes,
            "superficie": superficie, "ligar": ligar, "mensagem": mensagem}


def sondar_conversa(buscada: dict, idioma: str = textos.PADRAO) -> dict:
    """The probe over an already fetched conversation (the result of `fetch_conversation`)."""
    pessoa, ia = _lados(buscada.get("events") or [])
    sup = ((buscada.get("header") or {}).get("chave") or {}).get("superficie")
    return resultado(pessoa, ia, 1, sup, idioma)


def sondar_registros(registros: list, sessao: str, inicio, fim, superficie=None,
                     idioma: str = textos.PADRAO) -> dict:
    """The probe over records that the person configuring pasted or exported (in the adapter contract)."""
    from monitoramento import interface

    class _Lista(interface.MonitoringSource):
        name = "sonda"

        def fetch_records(self, *_a):
            return registros

    return sondar_conversa(interface.fetch_conversation(_Lista(), sessao, inicio, fim, superficie), idioma)


def sondar(monitor, identidade, inicio, fim, idioma: str = textos.PADRAO,
           maximo: int = MAXIMO_DE_SESSOES, desde=None) -> dict:
    """The probe through the configured source: lists the person's sessions in the window and reads up to `maximo`,
    from the most recent backwards, until it finds one with both sides. The person is the one configuring (or a
    volunteer), never someone outside the registry.

    Phase 7 review, the same scope as the collection: `identidade` is one identity or the list of them (the main one
    and the others in the registry; each session counts once), and with `desde` (the start of the person's
    observation) a session that starts before it, or with no readable start, is not read."""
    from monitoramento import interface
    ini, fi = interface.parse_time(inicio, "início da janela"), interface.parse_time(fim, "fim da janela")
    identidades = [identidade] if isinstance(identidade, str) else list(identidade or [])
    sessoes, vistas = [], set()
    for i in identidades:
        for s in monitor.list_user_sessions(i, ini, fi):
            if not isinstance(s, dict) or not isinstance(s.get("session"), str) or not s.get("identity") \
                    or s["session"] in vistas:
                continue
            if desde is not None:
                comeco, marco = contrato.instante_utc(s.get("start")), contrato.instante_utc(desde)
                if comeco is None or marco is None or comeco < marco:
                    continue
            vistas.add(s["session"])
            sessoes.append(s)
    sessoes.sort(key=lambda s: str(s.get("end") or s.get("start") or ""), reverse=True)
    pessoa = ia = False
    lidas, sup = 0, None
    for s in sessoes[:maximo]:
        s_ini = interface.parse_time(s["start"], "início da sessão") if s.get("start") else ini
        s_fim = interface.parse_time(s["end"], "fim da sessão") if s.get("end") else fi
        buscada = interface.fetch_conversation(monitor, s["session"], min(ini, s_ini), max(fi, s_fim),
                                               s.get("surface"))
        lidas += 1
        p, i = _lados(buscada["events"])
        sup = sup or (buscada["header"]["chave"] or {}).get("superficie")
        pessoa, ia = pessoa or p, ia or i
        if p and i:
            pessoa = ia = True
            break
    return resultado(pessoa, ia, lidas, sup, idioma)

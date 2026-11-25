"""A sonda do texto (fase 3 do framework; parte da configuração): a telemetria traz a fala da pessoa E a resposta da IA?

Lê um registro real (nos testes, fictício) pela mesma interface da coleta (`monitoramento.interface.buscar_conversa`)
e confirma os dois lados. Sem os dois, diz qual opção da telemetria ligar, e a configuração para ali.

**A telemetria do Claude não traz o texto por padrão** (https://code.claude.com/docs/en/monitoring-usage e
https://claude.com/docs/cowork/monitoring.md, lidas em 2026-11-25):
- no Code, a fala da pessoa (`prompt` do `user_prompt`) só vem com `OTEL_LOG_USER_PROMPTS=1`, e a resposta
  (`response` do `assistant_response`) vem como `<REDACTED>` sem `OTEL_LOG_ASSISTANT_RESPONSES=1` (que, sem valor,
  segue o `OTEL_LOG_USER_PROMPTS`);
- no Cowork, as duas vêm pela chave gerenciada `otlpContentCapture` do app, com `userPrompts` (que traz também a
  resposta) ou `assistantResponses`.

A saída nunca leva texto da conversa nem identidade: só se veio cada lado, quantas sessões foram lidas, as opções a
ligar e a mensagem (de `textos/<idioma>.json`, `telemetria.sonda.*`).
"""

from __future__ import annotations

import sys
from pathlib import Path

_PESSOAS = Path(__file__).resolve().parents[1]
_PLATAFORMA = _PESSOAS.parent
for _p in (_PESSOAS, _PLATAFORMA):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import textos  # noqa: E402

ESQUEMA = "sonda-texto/1"
# o lado que falta → a opção da telemetria que o traz, por superfície (a desconhecida leva as duas)
OPCOES = {
    "fala_da_pessoa": {"code": ["OTEL_LOG_USER_PROMPTS=1"],
                       "cowork": ["otlpContentCapture com userPrompts"]},
    "resposta_da_ia": {"code": ["OTEL_LOG_ASSISTANT_RESPONSES=1"],
                       "cowork": ["otlpContentCapture com assistantResponses"]},
}
MAXIMO_DE_SESSOES = 5


def _lados(eventos: list) -> tuple[bool, bool]:
    """(veio a fala da pessoa, veio a resposta da IA), só do assistente principal e com texto."""
    pessoa = any(e.get("tipo") == "mensagem_pessoa" and not e.get("agent_id") and str(e.get("texto") or "").strip()
                 for e in eventos)
    ia = any(e.get("tipo") == "mensagem_condutor" and not e.get("agent_id") and str(e.get("texto") or "").strip()
             for e in eventos)
    return pessoa, ia


def _opcoes(lado: str, superficie) -> list:
    por_sup = OPCOES[lado]
    if superficie in por_sup:
        return list(por_sup[superficie])
    return [o for s in sorted(por_sup) for o in por_sup[s]]


def resultado(pessoa: bool, ia: bool, sessoes: int, superficie=None, idioma: str = textos.PADRAO) -> dict:
    """A saída da sonda a partir do que se viu."""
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
                                o_que=textos.texto("telemetria.sonda.e", idioma).join(faltam), ligar="; ".join(ligar))
    return {"esquema": ESQUEMA, "ok": ok, "fala_da_pessoa": pessoa, "resposta_da_ia": ia, "sessoes_lidas": sessoes,
            "superficie": superficie, "ligar": ligar, "mensagem": mensagem}


def sondar_conversa(buscada: dict, idioma: str = textos.PADRAO) -> dict:
    """A sonda sobre uma conversa já buscada (o resultado do `buscar_conversa`)."""
    pessoa, ia = _lados(buscada.get("eventos") or [])
    sup = ((buscada.get("cabecalho") or {}).get("chave") or {}).get("superficie")
    return resultado(pessoa, ia, 1, sup, idioma)


def sondar_registros(registros: list, sessao: str, inicio, fim, superficie=None,
                     idioma: str = textos.PADRAO) -> dict:
    """A sonda sobre registros que a pessoa que configura colou ou exportou (no contrato do adaptador)."""
    from monitoramento import interface

    class _Lista(interface.Fonte):
        nome = "sonda"

        def buscar_registros(self, *_a):
            return registros

    return sondar_conversa(interface.buscar_conversa(_Lista(), sessao, inicio, fim, superficie), idioma)


def sondar(monitor, identidade: str, inicio, fim, idioma: str = textos.PADRAO,
           maximo: int = MAXIMO_DE_SESSOES) -> dict:
    """A sonda pela fonte configurada: lista as sessões da identidade na janela e lê até `maximo`, da mais recente
    para trás, até achar uma com os dois lados. A identidade é a de quem configura (ou de um voluntário), nunca de
    alguém fora do cadastro."""
    from monitoramento import interface
    ini, fi = interface.ler_hora(inicio, "início da janela"), interface.ler_hora(fim, "fim da janela")
    sessoes = [s for s in monitor.listar_sessoes_do_usuario(identidade, ini, fi)
               if isinstance(s, dict) and isinstance(s.get("sessao"), str) and s.get("identidade")]
    sessoes.sort(key=lambda s: str(s.get("fim") or s.get("inicio") or ""), reverse=True)
    pessoa = ia = False
    lidas, sup = 0, None
    for s in sessoes[:maximo]:
        s_ini = interface.ler_hora(s["inicio"], "início da sessão") if s.get("inicio") else ini
        s_fim = interface.ler_hora(s["fim"], "fim da sessão") if s.get("fim") else fi
        buscada = interface.buscar_conversa(monitor, s["sessao"], min(ini, s_ini), max(fi, s_fim),
                                            s.get("superficie"))
        lidas += 1
        p, i = _lados(buscada["eventos"])
        sup = sup or (buscada["cabecalho"]["chave"] or {}).get("superficie")
        pessoa, ia = pessoa or p, ia or i
        if p and i:
            pessoa = ia = True
            break
    return resultado(pessoa, ia, lidas, sup, idioma)

"""A sonda do texto (fase 3 do framework; parte da configuração): a telemetria traz a fala da pessoa E a resposta da IA?

Lê um registro real (nos testes, fictício) pela mesma interface da coleta (`monitoramento.interface.buscar_conversa`)
e confirma os dois lados. Sem os dois, diz qual opção da telemetria ligar, e a configuração para ali.

**A telemetria de um assistente pode não trazer o texto por padrão.** A opção que o traz é do assistente, e não do
núcleo: vem do perfil do assistente (`opcoes_de_conteudo`, por lado e por superfície; `FORMATO.md`, "Os perfis"), onde
estão também as fontes oficiais. Sem a opção no perfil, a mensagem diz só que falta ligar o texto na telemetria.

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

import contrato  # noqa: E402
import textos  # noqa: E402

ESQUEMA = "sonda-texto/1"
MAXIMO_DE_SESSOES = 5


def _lados(eventos: list) -> tuple[bool, bool]:
    """(veio a fala da pessoa, veio a resposta da IA), só do assistente principal e com texto."""
    pessoa = any(e.get("tipo") == "mensagem_pessoa" and not e.get("agent_id") and str(e.get("texto") or "").strip()
                 for e in eventos)
    ia = any(e.get("tipo") == "mensagem_condutor" and not e.get("agent_id") and str(e.get("texto") or "").strip()
             for e in eventos)
    return pessoa, ia


def _opcoes(lado: str, superficie) -> list:
    """A opção que traz o lado, pelo perfil do assistente: a da superfície; a superfície fora do perfil leva as de
    todas (em ordem de nome); sem opção no perfil, nenhuma."""
    por_sup = contrato.perfil("assistente")["opcoes_de_conteudo"][lado]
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
                                o_que=textos.texto("telemetria.sonda.e", idioma).join(faltam),
                                ligar="; ".join(ligar) or textos.texto("telemetria.sonda.sem_opcao_no_perfil", idioma))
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


def sondar(monitor, identidade, inicio, fim, idioma: str = textos.PADRAO,
           maximo: int = MAXIMO_DE_SESSOES, desde=None) -> dict:
    """A sonda pela fonte configurada: lista as sessões da pessoa na janela e lê até `maximo`, da mais recente
    para trás, até achar uma com os dois lados. A pessoa é a de quem configura (ou de um voluntário), nunca alguém fora
    do cadastro.

    Crítica da fase 7, o mesmo escopo da coleta: `identidade` é uma identidade ou a lista delas (a principal e as
    outras do cadastro; cada sessão conta uma vez), e com o `desde` (o início da observação da pessoa) a sessão que
    começa antes dele, ou sem início legível, não é lida."""
    from monitoramento import interface
    ini, fi = interface.ler_hora(inicio, "início da janela"), interface.ler_hora(fim, "fim da janela")
    identidades = [identidade] if isinstance(identidade, str) else list(identidade or [])
    sessoes, vistas = [], set()
    for i in identidades:
        for s in monitor.listar_sessoes_do_usuario(i, ini, fi):
            if not isinstance(s, dict) or not isinstance(s.get("sessao"), str) or not s.get("identidade") \
                    or s["sessao"] in vistas:
                continue
            if desde is not None:
                comeco, marco = contrato.instante_utc(s.get("inicio")), contrato.instante_utc(desde)
                if comeco is None or marco is None or comeco < marco:
                    continue
            vistas.add(s["sessao"])
            sessoes.append(s)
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

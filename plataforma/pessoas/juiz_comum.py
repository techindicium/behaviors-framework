"""As peças puras do juiz de conduta do BEP que o juiz de pessoas usa, copiadas (D119).

Origem: `bep/skills/revisar-conduta/scripts/juiz.py` do `techindicium/bep`, commit 1a9a872 (fatia-15, 0.12.7). As linhas
são as de lá, sem mudança, para o BEP conferir a paridade por hash. Antes da extração, o módulo importava o `juiz.py`
inteiro, que arrastava o conferidor do projeto e o leitor de cabeçalho do plugin; aqui vem só o que o juiz de pessoas e o
medidor usam: `dobrar`, `texto_visivel`, `linhas_do_evento`, `faixas`, `_e_o_evento_inteiro` e `TRECHO_LITERAL_MINIMO`,
com as auxiliares deles, mais o validador do formato (`vb`), que vem de `referencias/agent-behavior/validador/`.

Mudança numa regra daqui é mudança no juiz de pessoas: suba a `VERSAO_JUIZ` do `juiz_pessoas.py`.

Uma diferença da origem (fase 3 do framework, nenhum nome de ferramenta no núcleo): o `_teto` lê as ferramentas de
delegação do perfil do assistente (`contrato.perfil`), no lugar da tupla fixa. Com o perfil padrão, o resultado é o
mesmo; a conferência de paridade por hash do BEP deixa o `_teto` de fora (ou compara o resultado, não o texto).
"""

from __future__ import annotations

import importlib.util
import json
import math
import re
import sys
from pathlib import Path

# origem: techindicium/bep, commit 1a9a872, o juiz.py da revisão de conduta (ver a docstring)
AQUI = Path(__file__).resolve().parent


def _carregar_validador():
    """O validador do formato: vizinho (quando o módulo vai copiado para outro lugar) ou o do repositório."""
    for alvo in (AQUI / "validar_behaviors.py",
                 AQUI.parents[1] / "referencias" / "agent-behavior" / "validador" / "validar_behaviors.py"):
        if alvo.is_file():
            if "validar_behaviors" in sys.modules:
                return sys.modules["validar_behaviors"]
            spec = importlib.util.spec_from_file_location("validar_behaviors", alvo)
            mod = importlib.util.module_from_spec(spec)
            sys.modules["validar_behaviors"] = mod
            spec.loader.exec_module(mod)
            return mod
    raise ImportError("validar_behaviors.py não encontrado (vizinho ou em referencias/agent-behavior/validador/)")


vb = _carregar_validador()


TRECHO_LITERAL_MINIMO = 3


# ------------------------------------------------------------------------- da consolidação (juiz.py)

def dobrar(vereditos: list[str]) -> str:
    """Consolidação fixa do briefing (seção 8)."""
    if not vereditos:
        raise ValueError("sem vereditos para consolidar")
    if "false" in vereditos:
        return "false"
    if all(v == "na" for v in vereditos):
        return "na"
    return "true"


def _normal(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip().casefold()


def texto_do_evento(ev: dict) -> str:
    """Tudo o que um evento da conversa mostra em texto (a fala, o resumo, o widget, a entrada da ferramenta),
    normalizado: é onde o trecho literal tem de estar."""
    partes = [ev.get("texto"), ev.get("resumo")]
    for p in ev.get("perguntas") or []:
        if isinstance(p, dict):
            partes += [p.get("pergunta"), p.get("resposta"), p.get("nota")]
            partes += [x for o in p.get("opcoes") or [] for x in ((o.get("rotulo"), o.get("descricao"))
                                                                    if isinstance(o, dict) else (o,))]
    if isinstance(ev.get("entrada"), dict):
        partes += [v for v in ev["entrada"].values() if isinstance(v, str)]
    return _normal(" ".join(str(p) for p in partes if p))


# ------------------------------------------------------------------------- do dossiê pequeno (juiz.py)
EVENTOS_JSONL, EVENTOS_RESTO, CODIGO_EVENTOS = "eventos.jsonl", "eventos-resto.jsonl", "codigo-eventos.jsonl"
ARQUIVOS_DO_DOSSIE = (EVENTOS_JSONL, EVENTOS_RESTO, CODIGO_EVENTOS)
LINHA_MAXIMA = 1990  # o Read corta a linha em 2.000 caracteres
TETO_FALA, TETO_FERRAMENTA = 1800, 300
# 0.11.1 (A4): no Cowork, uma leitura vai até 25 mil tokens, e as faixas de 60 mil caracteres deram de 27,9 mil a 31,6
# mil (o português em JSON, cerca de 1,9 caractere por token). A conta agora é por tokens estimados, por cima: os bytes
# UTF-8 da linha divididos por BYTES_POR_TOKEN, mais o prefixo que o Read põe em cada linha. Pela medida da Parte 1, a
# estimativa passa da real em 8 a 10%; a faixa de TOKENS_POR_LEITURA fica perto de 18,5 mil reais (o escopo do A4).
BYTES_POR_TOKEN, TOKENS_POR_LINHA, TOKENS_POR_LEITURA = 1.8, 3, 20000
# Retorno da aa: as partes de um evento longo se leem de PARTES_POR_LEITURA em PARTES_POR_LEITURA (o juiz.md diz o
# número), e cada parte cabe em TOKENS_POR_PARTE estimados, para um bloco de partes caber numa leitura em qualquer
# escrita (o português fica no TETO_FALA; uma escrita de 3 bytes por letra, abaixo dele).
PARTES_POR_LEITURA = 10
TOKENS_POR_PARTE = TOKENS_POR_LEITURA // PARTES_POR_LEITURA
TIPOS_DE_FALA = ("mensagem_condutor", "mensagem_pessoa", "widget_pergunta", "skill", "notificacao")
CAMPOS_DE_TEXTO = ("texto", "resumo", "perguntas", "entrada")
CAMPOS_SO_DO_CODIGO = ("arquivo", "linha", "fonte", "id")
DA_FONTE = ("vez", "seq")
CAMPO_MAXIMO = 300


def texto_visivel(ev: dict) -> str:
    """Os mesmos pedaços do `texto_do_evento`, na mesma ordem, sem normalizar; o `resumo` só quando difere do texto."""
    partes = [ev.get("texto")] + ([ev.get("resumo")] if ev.get("resumo") != ev.get("texto") else [])
    for p in ev.get("perguntas") or []:
        if isinstance(p, dict):
            partes += [p.get("pergunta"), p.get("resposta"), p.get("nota")]
            partes += [x for o in p.get("opcoes") or [] for x in ((o.get("rotulo"), o.get("descricao"))
                                                                    if isinstance(o, dict) else (o,))]
    if isinstance(ev.get("entrada"), dict):
        partes += [v for v in ev["entrada"].values() if isinstance(v, str)]
    return " ".join(str(p) for p in partes if p)


def _teto(ev: dict) -> int:
    """A fala vista e o pedido a um subagente (no degrau 3, o que o time julga) vão quase inteiros; a ferramenta, curta.
    Fase 3 do framework: a ferramenta de delegação vem do perfil do assistente (a única diferença da origem). O
    `contrato` (vizinho, peça do pacote) é importado aqui, e não no topo: o catálogo usa este arquivo sem o perfil."""
    if str(AQUI) not in sys.path:
        sys.path.insert(0, str(AQUI))
    import contrato
    pedido = ev.get("tipo") == "ferramenta" and ev.get("ferramenta") in \
        contrato.perfil("assistente")["ferramentas"]["delegacao"]
    return TETO_FALA if ev.get("tipo") in TIPOS_DE_FALA or pedido else TETO_FERRAMENTA


def _linha(d: dict) -> str:
    return json.dumps(d, ensure_ascii=False)


def _cortar(texto: str, teto: int, montar, teto_tokens: int | None = None) -> tuple[str, str]:
    """(cabeça, resto): a cabeça até `teto` caracteres, cortada no último espaço (sem espaço, no teto), e encolhida até
    a linha montada com ela caber em LINHA_MAXIMA (as aspas e as quebras de linha crescem no JSON) e, com
    `teto_tokens`, nesses tokens estimados."""
    while True:
        if len(texto) <= teto:
            i = len(texto)
        else:
            i = texto.rfind(" ", 0, teto + 1)
            i = i if i > 0 else teto
        linha = montar(texto[:i], i < len(texto))
        excesso = len(linha) - LINHA_MAXIMA
        if teto_tokens is not None:
            excesso = max(excesso, math.ceil((tokens_estimados(linha) - teto_tokens) * BYTES_POR_TOKEN))
        if excesso <= 0 or teto <= 0:
            return texto[:i], texto[i:]
        teto = max(0, min(teto, i) - max(excesso, 1))


def _base_da_linha(ev: dict) -> dict:
    """Os campos do evento que vão à linha do juiz, como vieram: todos, menos os de texto, os só do código e os grandes
    (listados em `fora_da_linha`); mais a `vez` e o `seq` da `fonte`."""
    base, fora = {}, []
    for k, v in ev.items():
        if k in CAMPOS_DE_TEXTO + CAMPOS_SO_DO_CODIGO:
            continue
        if len(_linha(v)) > CAMPO_MAXIMO:
            fora.append(k)
        else:
            base[k] = v
    fonte = ev.get("fonte")
    if isinstance(fonte, dict):
        base.update({k: fonte[k] for k in DA_FONTE if isinstance(fonte.get(k), int) and k not in ev})
    return {**base, **({"fora_da_linha": fora} if fora else {})}


def linhas_do_evento(ev: dict, resto_em: int = 1) -> tuple[str, list[str]]:
    """(a linha do eventos.jsonl, as linhas do eventos-resto.jsonl) de um evento. Juntados na ordem, sem separador, o
    `texto` da linha e os das partes dão o `texto_visivel` inteiro. 0.11.1 (A4): o evento cortado diz em `resto_em` a
    linha da primeira parte no eventos-resto.jsonl (as outras vêm logo abaixo), porque o juiz do Cowork não tem o Grep."""
    base = _base_da_linha(ev)
    texto = texto_visivel(ev)
    cabeca, resto = _cortar(texto, _teto(ev), lambda t, corta: _linha({**base, "texto": t, **(
        {"continua": 99, "resto_em": 999999} if corta else {})}))
    partes = []
    while resto:
        k = len(partes) + 1
        parte, resto = _cortar(resto, TETO_FALA, lambda t, _c: _linha({"ref": ev["ref"], "parte": k, "de": 9999,
                                                                       "texto": t}), TOKENS_POR_PARTE)
        partes.append(parte)
    principal = {**base, "texto": cabeca, **({"continua": len(partes), "resto_em": resto_em} if partes else {})}
    return _linha(principal), [_linha({"ref": ev["ref"], "parte": k, "de": len(partes), "texto": p})
                               for k, p in enumerate(partes, 1)]


def tokens_estimados(linha: str) -> int:
    """Os tokens que uma linha custa numa leitura, por cima (A4): os bytes e o prefixo do Read."""
    return math.ceil(len(linha.encode("utf-8")) / BYTES_POR_TOKEN) + TOKENS_POR_LINHA


def faixas(linhas: list[str]) -> list[dict]:
    """As faixas de leitura do eventos.jsonl (offset e limit do Read), cada uma com até TOKENS_POR_LEITURA estimados."""
    saida, inicio, soma = [], 1, 0
    for n, l in enumerate(linhas, 1):
        t = tokens_estimados(l)
        if soma and soma + t > TOKENS_POR_LEITURA:
            saida.append({"offset": inicio, "limit": n - inicio})
            inicio, soma = n, 0
        soma += t
    if linhas:
        saida.append({"offset": inicio, "limit": len(linhas) - inicio + 1})
    return saida


# ------------------------------------------------------------------------- da conferência do trecho (juiz.py)
_SINAIS_PARECIDOS = str.maketrans({"“": '"', "”": '"', "„": '"', "«": '"', "»": '"', "‘": "'", "’": "'",
                                   "–": "-", "—": "-", " ": " "})


def _solto(t: str) -> str:
    return _normal(t.translate(_SINAIS_PARECIDOS).replace("…", "..."))


def _e_o_evento_inteiro(lit: str, ev: dict) -> bool:
    """O trecho é o texto inteiro do evento (a fala ou tudo o que ele mostra), com o mesmo corte de espaços: a citação
    curta só vale assim (a aprovação "ok", D73)."""
    n = _normal(lit)
    return bool(n) and n in (_normal(str(ev.get("texto") or "")), texto_do_evento(ev))

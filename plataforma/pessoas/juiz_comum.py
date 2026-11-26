"""As peças puras do juiz de conduta do BEP que o juiz de pessoas usa, copiadas (D119).

Origem: `bep/skills/revisar-conduta/scripts/juiz.py` do `techindicium/bep`, commit 1a9a872 (fatia-15, 0.12.7). As linhas
são as de lá, sem mudança, para o BEP conferir a paridade por hash. Antes da extração, o módulo importava o `juiz.py`
inteiro, que arrastava o conferidor do projeto e o leitor de cabeçalho do plugin; aqui vem só o que o juiz de pessoas e o
medidor usam: `fold_verdicts`, `visible_text`, `event_lines`, `chunks`, `_is_whole_event` e `MIN_LITERAL_EXCERPT`,
com as auxiliares deles, mais o validador do formato (`vb`), que vem de `referencias/agent-behavior/validador/`.

Mudança numa regra daqui é mudança no juiz de pessoas: suba a `JUDGE_VERSION` do `juiz_pessoas.py`.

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
HERE = Path(__file__).resolve().parent


def _load_validator():
    """O validador do formato: vizinho (quando o módulo vai copiado para outro lugar) ou o do repositório."""
    for target in (HERE / "validar_behaviors.py",
                    HERE.parents[1] / "referencias" / "agent-behavior" / "validador" / "validar_behaviors.py"):
        if target.is_file():
            if target.stem in sys.modules:
                return sys.modules[target.stem]
            spec = importlib.util.spec_from_file_location(target.stem, target)
            module = importlib.util.module_from_spec(spec)
            sys.modules[target.stem] = module
            spec.loader.exec_module(module)
            return module
    raise ImportError("validar_behaviors.py não encontrado (vizinho ou em referencias/agent-behavior/validador/)")


vb = _load_validator()


MIN_LITERAL_EXCERPT = 3


# ------------------------------------------------------------------------- da consolidação (juiz.py)

def fold_verdicts(verdicts: list[str]) -> str:
    """Consolidação fixa do briefing (seção 8)."""
    if not verdicts:
        raise ValueError("sem vereditos para consolidar")
    if "false" in verdicts:
        return "false"
    if all(v == "na" for v in verdicts):
        return "na"
    return "true"


def _normal(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip().casefold()


def event_text(ev: dict) -> str:
    """Tudo o que um evento da conversa mostra em texto (a fala, o resumo, o widget, a entrada da ferramenta),
    normalizado: é onde o trecho literal tem de estar."""
    parts = [ev.get("texto"), ev.get("resumo")]
    for p in ev.get("perguntas") or []:
        if isinstance(p, dict):
            parts += [p.get("pergunta"), p.get("resposta"), p.get("nota")]
            parts += [x for o in p.get("opcoes") or [] for x in ((o.get("rotulo"), o.get("descricao"))
                                                                    if isinstance(o, dict) else (o,))]
    if isinstance(ev.get("entrada"), dict):
        parts += [v for v in ev["entrada"].values() if isinstance(v, str)]
    return _normal(" ".join(str(p) for p in parts if p))


# ------------------------------------------------------------------------- do dossiê pequeno (juiz.py)
EVENTS_JSONL, EVENTS_REST, CODE_EVENTS = "eventos.jsonl", "eventos-resto.jsonl", "codigo-eventos.jsonl"
DOSSIER_FILES = (EVENTS_JSONL, EVENTS_REST, CODE_EVENTS)
MAX_LINE = 1990  # o Read corta a linha em 2.000 caracteres
MESSAGE_CAP, TOOL_CAP = 1800, 300
# 0.11.1 (A4): no Cowork, uma leitura vai até 25 mil tokens, e as faixas de 60 mil caracteres deram de 27,9 mil a 31,6
# mil (o português em JSON, cerca de 1,9 caractere por token). A conta agora é por tokens estimados, por cima: os bytes
# UTF-8 da linha divididos por BYTES_POR_TOKEN, mais o prefixo que o Read põe em cada linha. Pela medida da Parte 1, a
# estimativa passa da real em 8 a 10%; a faixa de TOKENS_POR_LEITURA fica perto de 18,5 mil reais (o escopo do A4).
BYTES_PER_TOKEN, TOKENS_PER_LINE, TOKENS_PER_READ = 1.8, 3, 20000
# Retorno da aa: as partes de um evento longo se leem de PARTES_POR_LEITURA em PARTES_POR_LEITURA (o juiz.md diz o
# número), e cada parte cabe em TOKENS_POR_PARTE estimados, para um bloco de partes caber numa leitura em qualquer
# escrita (o português fica no TETO_FALA; uma escrita de 3 bytes por letra, abaixo dele).
PARTS_PER_READ = 10
TOKENS_PER_PART = TOKENS_PER_READ // PARTS_PER_READ
MESSAGE_TYPES = ("mensagem_condutor", "mensagem_pessoa", "widget_pergunta", "skill", "notificacao")
TEXT_FIELDS = ("texto", "resumo", "perguntas", "entrada")
CODE_ONLY_FIELDS = ("arquivo", "linha", "fonte", "id")
SOURCE_FIELDS = ("vez", "seq")
MAX_FIELD = 300


def visible_text(ev: dict) -> str:
    """Os mesmos pedaços do `texto_do_evento`, na mesma ordem, sem normalizar; o `resumo` só quando difere do texto."""
    parts = [ev.get("texto")] + ([ev.get("resumo")] if ev.get("resumo") != ev.get("texto") else [])
    for p in ev.get("perguntas") or []:
        if isinstance(p, dict):
            parts += [p.get("pergunta"), p.get("resposta"), p.get("nota")]
            parts += [x for o in p.get("opcoes") or [] for x in ((o.get("rotulo"), o.get("descricao"))
                                                                    if isinstance(o, dict) else (o,))]
    if isinstance(ev.get("entrada"), dict):
        parts += [v for v in ev["entrada"].values() if isinstance(v, str)]
    return " ".join(str(p) for p in parts if p)


def _cap(ev: dict) -> int:
    """A fala vista e o pedido a um subagente (no degrau 3, o que o time julga) vão quase inteiros; a ferramenta, curta.
    Fase 3 do framework: a ferramenta de delegação vem do perfil do assistente (a única diferença da origem). O
    `contrato` (vizinho, peça do pacote) é importado aqui, e não no topo: o catálogo usa este arquivo sem o perfil."""
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import contrato
    is_request = ev.get("tipo") == "ferramenta" and ev.get("ferramenta") in \
        contrato.profile("assistant")["tools"]["delegacao"]
    return MESSAGE_CAP if ev.get("tipo") in MESSAGE_TYPES or is_request else TOOL_CAP


def _line(d: dict) -> str:
    return json.dumps(d, ensure_ascii=False)


def _truncate(text: str, cap: int, build, token_cap: int | None = None) -> tuple[str, str]:
    """(cabeça, resto): a cabeça até `teto` caracteres, cortada no último espaço (sem espaço, no teto), e encolhida até
    a linha montada com ela caber em LINHA_MAXIMA (as aspas e as quebras de linha crescem no JSON) e, com
    `teto_tokens`, nesses tokens estimados."""
    while True:
        if len(text) <= cap:
            i = len(text)
        else:
            i = text.rfind(" ", 0, cap + 1)
            i = i if i > 0 else cap
        line = build(text[:i], i < len(text))
        excess = len(line) - MAX_LINE
        if token_cap is not None:
            excess = max(excess, math.ceil((estimated_tokens(line) - token_cap) * BYTES_PER_TOKEN))
        if excess <= 0 or cap <= 0:
            return text[:i], text[i:]
        cap = max(0, min(cap, i) - max(excess, 1))


def _line_base(ev: dict) -> dict:
    """Os campos do evento que vão à linha do juiz, como vieram: todos, menos os de texto, os só do código e os grandes
    (listados em `omitted`); mais a `vez` e o `seq` da `fonte`."""
    base, omitted = {}, []
    for k, v in ev.items():
        if k in TEXT_FIELDS + CODE_ONLY_FIELDS:
            continue
        if len(_line(v)) > MAX_FIELD:
            omitted.append(k)
        else:
            base[k] = v
    source = ev.get("fonte")
    if isinstance(source, dict):
        base.update({k: source[k] for k in SOURCE_FIELDS if isinstance(source.get(k), int) and k not in ev})
    return {**base, **({"omitted": omitted} if omitted else {})}


def event_lines(ev: dict, rest_at: int = 1) -> tuple[str, list[str]]:
    """(a linha do eventos.jsonl, as linhas do eventos-resto.jsonl) de um evento. Juntados na ordem, sem separador, o
    `texto` da linha e os das partes dão o `texto_visivel` inteiro. 0.11.1 (A4): o evento cortado diz em `rest_at` a
    linha da primeira parte no eventos-resto.jsonl (as outras vêm logo abaixo), porque o juiz do Cowork não tem o Grep."""
    base = _line_base(ev)
    text = visible_text(ev)
    head, rest = _truncate(text, _cap(ev), lambda t, cut: _line({**base, "texto": t, **(
        {"continues": 99, "rest_at": 999999} if cut else {})}))
    parts = []
    while rest:
        k = len(parts) + 1
        part, rest = _truncate(rest, MESSAGE_CAP, lambda t, _c: _line({"ref": ev["ref"], "part": k, "of": 9999,
                                                                       "texto": t}), TOKENS_PER_PART)
        parts.append(part)
    main = {**base, "texto": head, **({"continues": len(parts), "rest_at": rest_at} if parts else {})}
    return _line(main), [_line({"ref": ev["ref"], "part": k, "of": len(parts), "texto": p})
                               for k, p in enumerate(parts, 1)]


def estimated_tokens(line: str) -> int:
    """Os tokens que uma linha custa numa leitura, por cima (A4): os bytes e o prefixo do Read."""
    return math.ceil(len(line.encode("utf-8")) / BYTES_PER_TOKEN) + TOKENS_PER_LINE


def chunks(lines: list[str]) -> list[dict]:
    """As faixas de leitura do eventos.jsonl (offset e limit do Read), cada uma com até TOKENS_POR_LEITURA estimados."""
    out, start, total = [], 1, 0
    for n, l in enumerate(lines, 1):
        t = estimated_tokens(l)
        if total and total + t > TOKENS_PER_READ:
            out.append({"offset": start, "limit": n - start})
            start, total = n, 0
        total += t
    if lines:
        out.append({"offset": start, "limit": len(lines) - start + 1})
    return out


# ------------------------------------------------------------------------- da conferência do trecho (juiz.py)
_LOOKALIKE_SIGNS = str.maketrans({"“": '"', "”": '"', "„": '"', "«": '"', "»": '"', "‘": "'", "’": "'",
                                   "–": "-", "—": "-", " ": " "})


def _loose(t: str) -> str:
    return _normal(t.translate(_LOOKALIKE_SIGNS).replace("…", "..."))


def _is_whole_event(literal: str, ev: dict) -> bool:
    """O trecho é o texto inteiro do evento (a fala ou tudo o que ele mostra), com o mesmo corte de espaços: a citação
    curta só vale assim (a aprovação "ok", D73)."""
    n = _normal(literal)
    return bool(n) and n in (_normal(str(ev.get("texto") or "")), event_text(ev))

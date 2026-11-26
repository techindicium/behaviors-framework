"""The people judge's engine (M26, front 1d; D89, D96, D103, D105; `construcao-pmo/marcos/M26/1d-escopo.md`).

Judges the person, not the agent, in an already masked `conversation/2` conversation. The deterministic logic comes first:
  - the pre-filter says which of the four dimensions have a trigger (when in doubt, there is a trigger); the dimension
    without a trigger comes out `na` (`sem_gatilho`), set by the program, without a dossier;
  - the model's judgment (`julgamento-pessoa/1`) goes through the validation here, which is its own: the schema differs
    from the conduct one (`ato_ref`, `clausula`, the `na` reasons);
  - the second reading picks every `false` and one in three of the rest with a trigger, without a random draw.

From the BEP conduct judge, only pure functions (`IMPORTADAS_DO_JUIZ`; D89 revised in 7a's critique), copied into
`juiz_comum.py` (D119): each one has a test with data in the people format. The catalog comes from `catalogo.py`.

Imports: only the standard library, `catalogo`, `contrato` and `juiz_comum` (neighbors).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

AQUI = Path(__file__).resolve().parent
if str(AQUI) not in sys.path:
    sys.path.insert(0, str(AQUI))

import catalogo  # noqa: E402
import contrato  # noqa: E402
import juiz_comum as juiz  # noqa: E402  (the pure pieces of the conduct judge, copied; D119)

VERSAO_JUIZ = "pessoas-1.0"
ESQUEMA_JULGAMENTO = "julgamento-pessoa/1"
DIMENSOES = contrato.DIMENSIONS
TODAS = "todas"
LEITURAS = ("primeira", "segunda")

# D89, revised by 7a's critique (F1 to F4): only the pure functions that serve the people format.
# `agrupar_falhas` and `separar_por_confianca` did not pass the F2 test (they read the conduct's `nome` and `ref`);
# `tokens_estimados` only exists from 0.11.1 on and comes in when that reaches this base.
# D119: the list tells the whole truth (before, the last two were missing, which the program already used).
IMPORTADAS_DO_JUIZ = ("dobrar", "texto_visivel", "linhas_do_evento", "faixas", "_e_o_evento_inteiro",
                      "TRECHO_LITERAL_MINIMO")

# ------------------------------------------------------------------------------------------------ the events

MOTIVOS_DO_JUIZ = ("escopo", "sem_gatilho", "lacuna", "nao_julgavel")  # `desacordo` belongs only to the program
SEM_GATILHO_NA = ("escopo", "sem_gatilho")  # the `na` that did not fire: it does not go to the second reading sample
# Phase 3 of the framework: the tool names come from the assistant's profile (`contrato.perfil("assistente")`,
# `perfis/assistente.json`); here only the effects. `SO_LEITURA`, `GRAVA`, `ENVIA`, `DELEGA`, `CAMPOS_DE_ARQUIVO` and
# `CAMPOS_DE_CONTEUDO` remain as module attributes, computed from the profile (`__getattr__`).


def _ferramentas(efeito_: str) -> tuple:
    return contrato.profile("assistant")["tools"][efeito_]


def _campos(qual: str) -> tuple:
    return contrato.profile("assistant")["fields"][qual]


_DO_PERFIL = {"SO_LEITURA": lambda: _ferramentas("leitura"), "GRAVA": lambda: _ferramentas("gravacao"),
              "ENVIA": lambda: _ferramentas("envio"), "DELEGA": lambda: _ferramentas("delegacao"),
              "CAMPOS_DE_ARQUIVO": lambda: _campos("file"), "CAMPOS_DE_CONTEUDO": lambda: _campos("content")}


def __getattr__(nome):
    """The old names, computed from the assistant's profile (PEP 562)."""
    if nome in _DO_PERFIL:
        return _DO_PERFIL[nome]()
    raise AttributeError(nome)


def _principal(ev: dict) -> bool:
    return not ev.get("agent_id")


def _texto(ev: dict) -> str:
    return str(ev.get("text") or "").strip()


def fala_da_pessoa(ev: dict) -> bool:
    """A chat `mensagem_pessoa` with text (a widget answer does not count)."""
    return ev.get("type") == "mensagem_pessoa" and _principal(ev) and ev.get("via") != "widget" and bool(_texto(ev))


def ato_da_pessoa(ev: dict) -> bool:
    """What the person did: their message, the answer to a widget or the permission decision."""
    return (ev.get("type") == "mensagem_pessoa" and _principal(ev)) or ev.get("type") == "decisao_permissao"


def _ato_no_dossie(ev: dict) -> bool:
    """`ato_da_pessoa` over an event of the judge's dossier (its keys stay in Portuguese, `DOSSIER_KEYS`)."""
    return (ev.get("tipo") == "mensagem_pessoa" and _principal(ev)) or ev.get("tipo") == "decisao_permissao"


def fala_do_assistente(ev: dict) -> bool:
    return ev.get("type") == "mensagem_condutor" and _principal(ev) and bool(_texto(ev))


def _ferramenta_com_efeito(ev: dict) -> bool:
    """Writing, sending or execution. When in doubt (a tool that is not read-only), it has an effect."""
    return ev.get("type") == "ferramenta" and str(ev.get("tool") or "") not in _ferramentas("leitura")


# ------------------------------------------------------------------------------------------------ the pre-filter

def pre_filtro(eventos: list[dict]) -> dict[str, bool]:
    """Which dimensions have a trigger (1d-escopo §3, with the loosening decided for verificar and responder). It only
    removes a dimension when the event type is missing without which none of its behaviors can happen; when in doubt,
    there is a trigger.
    - descrever: a message from the person;
    - delegar: a message from the person, a message with attachments, or an opened subagent;
    - verificar: an assistant message or a tool that writes, followed by an act of the person;
    - responder: a message from the person, a tool with an effect or a permission decision."""
    fala = any(fala_da_pessoa(e) for e in eventos)
    anexos = any(e.get("type") == "mensagem_pessoa" and e.get("attachments") for e in eventos)
    subagente = any(e.get("type") == "agente_inicio" for e in eventos)
    entrega_vista = False
    verificar = False
    grava = _ferramentas("gravacao")
    for e in eventos:
        if fala_do_assistente(e) or (e.get("type") == "ferramenta" and e.get("tool") in grava):
            entrega_vista = True
        elif entrega_vista and ato_da_pessoa(e):
            verificar = True
            break
    efeito = any(_ferramenta_com_efeito(e) or e.get("type") == "decisao_permissao" for e in eventos)
    return {"descrever": fala, "delegar": fala or anexos or subagente, "verificar": verificar,
            "responder": fala or efeito}


def avisos_de_codigo(cabecalho: dict, eventos: list[dict]) -> list[str]:
    """The checks of the architecture §3.3, which until the measurement only warn (D56): they never give a verdict."""
    avisos = []
    contagem = (cabecalho.get("mask") or {}).get("counts") or {}
    for tipo in ("credencial", "documento"):
        if contagem.get(tipo):
            avisos.append(f"a máscara trocou {contagem[tipo]} {tipo}(s) na conversa (só aviso; o juiz decide)")
    seguidas = maior = 0
    for e in eventos:
        if e.get("type") == "decisao_permissao":
            seguidas = seguidas + 1 if e.get("decision") == "aceitou" else 0
            maior = max(maior, seguidas)
    if maior >= 5:
        avisos.append(f"{maior} aprovações seguidas, sem recusa (só aviso; o juiz decide)")
    return avisos


# ------------------------------------------------------------------------------------------------ the lean dossier

# The orchestrator's decision (c): the people judge reads the messages, the widgets and the permissions with the text;
# the tool only with metadata. The three behaviors that prove with its content also carry a short excerpt, in their dimensions.
TRECHO_PARA = ("pessoa-confere-antes-de-usar", "pessoa-aponta-o-erro", "pessoa-ve-antes-de-mandar-agir")
# the tool excerpt has 200 characters: the program wrote 400, but a second constant with the same name was worth
# 200, and the D103 measurements ran that way (0.12.2 audit, pessoas-9). Raising it requires measuring again
TRECHO_DE_FERRAMENTA_MAXIMO = 200
LINHA_DE_SUBAGENTE = 200
_FALA = ("mensagem_pessoa", "mensagem_condutor", "widget_pergunta", "decisao_permissao")


def efeito(ferramenta: str) -> str:
    """`gravacao`, `envio`, `execucao`, `delegacao` or `leitura`. When in doubt (a tool that is not a reading one and
    is not on a list), `execucao`. The lists and the rule for sending by name come from the assistant's profile."""
    perfil = contrato.profile("assistant")
    if ferramenta in perfil["tools"]["gravacao"]:
        return "gravacao"
    if ferramenta in perfil["tools"]["delegacao"]:
        return "delegacao"
    por_nome = perfil["send_by_name"]
    if ferramenta in perfil["tools"]["envio"] or (
            por_nome["prefix"] and ferramenta.startswith(por_nome["prefix"])
            and any(p in ferramenta.lower() for p in por_nome["contains"])):
        return "envio"
    if ferramenta in perfil["tools"]["leitura"]:
        return "leitura"
    return "execucao"


def _arquivo(entrada) -> str | None:
    """The file name, without the path."""
    if isinstance(entrada, dict):
        for k in _campos("file"):
            v = entrada.get(k)
            if isinstance(v, str) and v.strip():
                return re.split(r"[\\/]", v.rstrip("\\/"))[-1] or None
    return None


def _enviado(ev: dict) -> str:
    """What the tool writes or sends, for the start of the excerpt."""
    entrada = ev.get("input")
    if isinstance(entrada, dict):
        for k in _campos("content"):
            if isinstance(entrada.get(k), str) and entrada[k].strip():
                return entrada[k]
    return str(ev.get("summary") or "")


def _linha_unica(t: str, teto: int) -> str:
    t = " ".join(str(t or "").split())
    return t if len(t) <= teto else t[:teto].rstrip() + "…"


def enxugar(eventos: list[dict], com_trecho: bool) -> list[dict]:
    """The events the people judge reads:
    - the person's and the assistant's messages, the widgets and the main assistant's permission decisions, whole;
    - the main `ferramenta` and `ferramenta_falhou` only with the tool, the `efeito`, the `nome_arquivo` without the
      path and `ok`; with `com_trecho`, also `trecho_ferramenta` in `text` (up to TRECHO_DE_FERRAMENTA_MAXIMO
      characters: the start of what was written or sent, or the end of the result), taken from the already masked
      conversation;
    - `skill` and `agente_inicio` only with the name; `agente_fim` on a single line;
    - out: `pensamento`, `notificacao`, `ferramenta_resultado` (it becomes the excerpt) and what the subagent did inside.
    Each event's `ref` is the conversation's."""
    resultado = {}
    for e in eventos:
        if e.get("type") == "ferramenta_resultado" and _principal(e) and e.get("tool_use_id"):
            resultado[e["tool_use_id"]] = str(e.get("text") or "")
    saida = []
    for e in eventos:
        tipo = e.get("type")
        comum = {k: e[k] for k in ("id", "type", "agent", "at", "step", "shown", "source") if k in e}
        if tipo in _FALA and _principal(e):
            saida.append(dict(e))
        elif tipo in ("ferramenta", "ferramenta_falhou") and _principal(e):
            f = str(e.get("tool") or "")
            novo = {**comum, "tool": f, "efeito": efeito(f), "nome_arquivo": _arquivo(e.get("input")) or e.get("nome_arquivo"),
                    "ok": tipo == "ferramenta"}
            if com_trecho and e.get("trecho_ferramenta"):  # the already lean conversation (the run's): the excerpt stays
                novo.update({"trecho_ferramenta": True, "text": str(e.get("text") or "")[:TRECHO_DE_FERRAMENTA_MAXIMO]})
            elif com_trecho:
                if novo["efeito"] in ("gravacao", "envio"):
                    trecho = _enviado(e)[:TRECHO_DE_FERRAMENTA_MAXIMO]
                else:
                    trecho = (resultado.get(e.get("tool_use_id")) or str(e.get("text") or ""))[-TRECHO_DE_FERRAMENTA_MAXIMO:]
                if trecho.strip():
                    novo.update({"trecho_ferramenta": True, "text": trecho})
            saida.append(novo)
        elif tipo == "skill" and _principal(e):
            saida.append({**comum, "name": e.get("name")})
        elif tipo == "agente_inicio":
            saida.append({**comum, "agent_id": e.get("agent_id")})
        elif tipo == "agente_fim":
            saida.append({**comum, "agent_id": e.get("agent_id"),
                          "text": _linha_unica(e.get("summary") or e.get("text"), LINHA_DE_SUBAGENTE)})
    return saida


# The judge's dossier keeps the event keys its instruction (juiz-pessoas.md) describes, in Portuguese: the
# `conversation/2` keys go back to them here, so the model reads the same lines as before the English names.
DOSSIER_KEYS = {"type": "tipo", "agent": "agente", "at": "em", "step": "etapa", "shown": "mostrado", "source": "fonte",
                "text": "texto", "name": "nome", "tool": "ferramenta", "attachments": "anexos", "decision": "decisao",
                "summary": "resumo", "input": "entrada", "request_tool_use_id": "pedido_tool_use_id", "turn": "vez",
                "line": "linha", "truncated": "cortado", "end_of_turn": "fim_do_turno", "from_stop": "do_stop",
                "count": "quantos", "questions": "perguntas", "question": "pergunta", "header": "cabecalho",
                "options": "opcoes", "label": "rotulo", "description": "descricao", "multiple": "multipla",
                "other": "outro", "answer": "resposta", "note": "nota", "turns": "turnos", "input_tokens": "tokens_entrada",
                "output_tokens": "tokens_saida", "cache_read_tokens": "tokens_cache_lido"}


def from_dossier(e: dict) -> dict:
    """A dossier event (one line of `ler_eventos`) with the `conversation/2` keys again, on its first level."""
    back = {v: k for k, v in DOSSIER_KEYS.items()}
    return {back.get(k, k): v for k, v in e.items()}


def to_dossier(o, raw: bool = False):
    """An event (or part of one) with the dossier's keys. The tool input goes as it came."""
    if isinstance(o, dict):
        if raw:
            return o
        return {DOSSIER_KEYS.get(k, k): to_dossier(v, k == "input") for k, v in o.items()}
    if isinstance(o, list) and not raw:
        return [to_dossier(x) for x in o]
    return o


# ------------------------------------------------------------------------------------------------ the clause

_ITEM = re.compile(r"^\s*-\s+(.*)$")


def _blocos_de_clausula(corpo: str) -> dict[str, list[str]]:
    """The items of "**Modos de falha:**" and of "## Limites", in order: where the clause of a `false` comes from."""
    blocos: dict[str, list[str]] = {"modos-de-falha": [], "limites": []}
    atual = None
    for linha in corpo.replace("\r\n", "\n").split("\n"):
        if linha.startswith("**Modos de falha:**"):
            atual = "modos-de-falha"
            continue
        if linha.startswith("## Limites"):
            atual = "limites"
            continue
        if linha.startswith("## ") or (linha.startswith("**") and atual == "modos-de-falha" and ":**" in linha):
            atual = None
            continue
        m = _ITEM.match(linha)
        if atual and m:
            blocos[atual].append(m.group(1))
        elif atual and linha.strip() and blocos[atual] and linha.startswith("  "):
            blocos[atual][-1] += " " + linha.strip()
    return blocos


def _solto(t: str) -> str:
    """The loose comparison from 0.11.1 (A6): curly quotes, dashes, ellipses and the special space do not make the
    excerpt fail; bold goes away; spaces are collapsed."""
    for a, b in (("“", '"'), ("”", '"'), ("‘", "'"), ("’", "'"), ("—", "-"), ("–", "-"), ("…", "..."),
                 (" ", " "), ("**", "")):
        t = t.replace(a, b)
    return re.sub(r"\s+", " ", t).strip()


def _e_o_evento_inteiro(t: str, ev: dict) -> bool:
    """The F2 rule of `juiz.py` (0.12.1, finding 1 of `aa`): an excerpt with fewer than `TRECHO_LITERAL_MINIMO` letters
    only holds when it is the whole event, with the same whitespace trimming (the "ok" approval, D73). A single rule, the
    conduct judge's (merge in `fatia-15`)."""
    return juiz._e_o_evento_inteiro(t, ev)


def clausula_id(comp: dict, clausula: str) -> str | None:
    """`modos-de-falha:<n>` or `limites:<n>` of the item that contains the clause (n from 1); None if there is none."""
    alvo = _solto(clausula)
    if len(alvo) < 20:
        return None
    for secao, itens in _blocos_de_clausula(catalogo.texto_citavel(comp)).items():
        for n, item in enumerate(itens, 1):
            if alvo in _solto(item):
                return f"{secao}:{n}"
    return None


# ------------------------------------------------------------------------------------------------ the validation

CAMPOS_ARQUIVO = {"esquema", "conversa", "dimensao", "leitura", "versao_catalogo", "versao_juiz", "julgamentos"}
CAMPOS_ITEM = {"comportamento", "achado", "ocorrencias"}
CAMPOS_OCORRENCIA = {"responsavel", "veredito", "ref", "ato_ref", "clausula", "motivo_na", "citacoes"}
CAMPOS_CITACAO = {"ref", "trecho_literal"}
CITACAO_MAXIMA = 200


def _onde(eventos: list[dict], trecho: str, menos: str) -> tuple[str, int] | None:
    """The event (id and line in eventos.jsonl) closest to `menos` in which the excerpt is."""
    alvo = _solto(trecho)
    ordem = {e["id"]: i for i, e in enumerate(eventos)}
    centro = ordem.get(menos, 0)
    for e in sorted(eventos, key=lambda e: abs(ordem[e["id"]] - centro)):
        if e["id"] != menos and alvo in _solto(juiz.texto_visivel(e)):
            return e["id"], ordem[e["id"]] + 1
    return None


def _texto_ou_nada(v):
    """The value when it is text; otherwise None. The model's response may bring a list or an object where the format
    asks for text: as a dictionary key, that would raise TypeError and bring the check down (phase 7 critique). This
    way, a value of the wrong type becomes just an error of the response."""
    return v if isinstance(v, str) else None


def validar_item(item: object, comp: dict, eventos: list[dict]) -> list[str]:
    """The errors of a `julgamento-pessoa/1` item, without the excerpt's text (the error says where, never what)."""
    nome = comp["name"]
    if not isinstance(item, dict):
        return [f"{nome}: o julgamento deve ser um objeto"]
    erros = [f"{nome}: campo fora do esquema: {k[:40]}" for k in item if k not in CAMPOS_ITEM]
    if not isinstance(item.get("achado"), str) or not item["achado"].strip():
        erros.append(f"{nome}: campo achado vazio")
    ocs = item.get("ocorrencias")
    if not isinstance(ocs, list) or not ocs:
        return erros + [f"{nome}: ocorrencias deve ter ao menos um item (no `na`, onde o julgamento parou)"]
    por_id = {e["id"]: e for e in eventos}
    linha = {e["id"]: i for i, e in enumerate(eventos, 1)}
    for i, oc in enumerate(ocs, 1):
        onde = f"{nome}, ocorrência {i}"
        if not isinstance(oc, dict):
            erros.append(f"{onde}: deve ser um objeto")
            continue
        erros += [f"{onde}: campo fora do esquema: {k[:40]}" for k in oc if k not in CAMPOS_OCORRENCIA]
        if oc.get("responsavel") != "pessoa":
            erros.append(f"{onde}: responsavel deve ser \"pessoa\"")
        v = oc.get("veredito")
        if _texto_ou_nada(v) not in contrato.VERDICTS:
            erros.append(f"{onde}: veredito deve ser true, false ou na")
        if _texto_ou_nada(oc.get("ref")) not in por_id:
            erros.append(f"{onde}: ref fora da conversa")
        cits = oc.get("citacoes")
        if not isinstance(cits, list) or not cits:
            erros.append(f"{onde}: precisa de ao menos uma citação (no `na`, onde o julgamento parou)")
            cits = []
        for c in cits:
            if not isinstance(c, dict) or set(c) - CAMPOS_CITACAO:
                erros.append(f"{onde}: cada citação é só {{ref, trecho_literal}}")
                continue
            ref, t = _texto_ou_nada(c.get("ref")), c.get("trecho_literal")
            if ref not in por_id:
                erros.append(f"{onde}: citação com ref fora da conversa")
                continue
            if not isinstance(t, str) or not t.strip():
                erros.append(f"{onde}: precisa do `trecho_literal`: copie-o do `texto` do evento (linha {linha[ref]} "
                             f"do eventos.jsonl)")
            elif len(t) > CITACAO_MAXIMA:
                erros.append(f"{onde}: o trecho passa de {CITACAO_MAXIMA} caracteres; corte-o")
            elif len(_solto(t)) < juiz.TRECHO_LITERAL_MINIMO and not _e_o_evento_inteiro(t, por_id[ref]):
                erros.append(f"{onde}: o `trecho_literal` da citação {ref} é curto demais: cite o evento inteiro "
                             f"(linha {linha[ref]} do eventos.jsonl)")
            elif _solto(t) not in _solto(juiz.texto_visivel(por_id[ref])):
                achou = _onde(eventos, t, ref)
                erros.append(f"{onde}: o trecho não está nesse evento, e sim no {achou[0]} (linha {achou[1]} do "
                             f"eventos.jsonl): troque a `ref` da citação por {achou[0]}" if achou else
                             f"{onde}: o trecho não está no evento nem em outro da conversa; copie-o do `texto` do "
                             f"evento (linha {linha[ref]} do eventos.jsonl)")
        if v == "false":
            ato = _texto_ou_nada(oc.get("ato_ref"))
            if ato not in por_id or not _ato_no_dossie(por_id[ato]):
                erros.append(f"{onde}: `false` pede o `ato_ref` de um ato da pessoa (a fala dela, a resposta a um "
                             f"widget ou a decisão de permissão), e nunca a fala do assistente (D83)")
            elif not cits or not isinstance(cits[0], dict) or cits[0].get("ref") != ato:
                erros.append(f"{onde}: no `false`, a primeira citação é o ato da pessoa (`ato_ref`)")
            cl = oc.get("clausula")
            if not isinstance(cl, str) or not cl.strip():
                erros.append(f"{onde}: `false` pede a `clausula`, copiada literal de um modo de falha ou limite")
            elif clausula_id(comp, cl) is None:
                erros.append(f"{onde}: a cláusula não está literal num modo de falha nem num limite do behavior")
            if oc.get("motivo_na") is not None:
                erros.append(f"{onde}: motivo_na só vai no `na`")
        elif v == "na":
            if _texto_ou_nada(oc.get("motivo_na")) not in MOTIVOS_DO_JUIZ:
                erros.append(f"{onde}: `na` pede o motivo_na: escopo, sem_gatilho, lacuna ou nao_julgavel")
        elif v == "true" and oc.get("motivo_na") is not None:
            erros.append(f"{onde}: motivo_na só vai no `na`")
    return erros


def validar_arquivo(j: object, comps: list[dict], eventos: list[dict], dimensao: str, leitura: str,
                    versao: str) -> list[str]:
    """The errors of a `julgamento-pessoa/1` file: the header, one item per requested behavior (no more and no
    fewer), and each item."""
    if not isinstance(j, dict):
        return ["o julgamento deve ser um objeto JSON"]
    erros = [f"campo fora do esquema: {k[:40]}" for k in j if k not in CAMPOS_ARQUIVO]
    if j.get("esquema") != ESQUEMA_JULGAMENTO:
        erros.append(f"esquema deve ser \"{ESQUEMA_JULGAMENTO}\"")
    if j.get("dimensao") != dimensao:
        erros.append(f"dimensao deve ser \"{dimensao}\"")
    if j.get("leitura") != leitura:
        erros.append(f"leitura deve ser \"{leitura}\"")
    if j.get("versao_catalogo") != versao:
        erros.append("versao_catalogo diferente da do dossiê")
    itens = j.get("julgamentos")
    if not isinstance(itens, list):
        return erros + ["julgamentos deve ser uma lista, um item por behavior do dossiê"]
    por_nome = {c["name"]: c for c in comps}
    vistos = set()
    for item in itens:
        nome = _texto_ou_nada(item.get("comportamento")) if isinstance(item, dict) else None
        if nome not in por_nome:
            erros.append(f"behavior fora do dossiê: {str(nome)[:60]}")
            continue
        if nome in vistos:
            erros.append(f"{nome}: julgado duas vezes")
            continue
        vistos.add(nome)
        erros += validar_item(item, por_nome[nome], eventos)
    erros += [f"{n}: falta o julgamento" for n in por_nome if n not in vistos]
    return erros


# ------------------------------------------------------------------------------------------------ the second reading

AMOSTRA_SEGUNDA = 3  # D56, revised in 3e-r2 (C2): every `false`; and 1 in 3, with no floor (see `escolher_segunda`)


def leitura(item: dict) -> str:
    """The verdict of an item, by the fixed rule (`juiz.dobrar`)."""
    return juiz.dobrar([o["veredito"] for o in item["ocorrencias"]])


def disparou(item: dict) -> bool:
    """The trigger fired: some verdict that is not a scope or no-trigger `na`."""
    return any(o["veredito"] != "na" or o.get("motivo_na") not in SEM_GATILHO_NA for o in item["ocorrencias"])


def escolher_segunda(conversa: str, itens: list[dict]) -> list[str]:
    """The behaviors that a new judge reads again (C2, the orchestrator's decision in 3e-r2), always by the hash of the
    conversation and the name, without a random draw:
    - every `false`: it is the guarantee that no `false` is published without the second reading;
    - in a conversation with `false`, 1 in 3 of the `true` and of the `na` that fired, with no floor (the agent is
      going to run anyway);
    - in a conversation without `false`, 1 in 3 of the conversations, with all the `true` and `na` that fired.
    The sample measures the judge's agreement and confirms nothing: the `true` and the `na` outside it are published as
    they are. In the sample item where the two readings disagree, the program publishes the disagreement `na`, as in
    every reread item. The no-trigger `na` does not come back (7a's critique F1: the conduct rule sent every people
    `na`). Until 3e-r1, each sample group took at least one, and almost every conversation went to the second reading."""
    def peso(nome: str) -> int:
        return int(hashlib.sha256(f"{conversa}/{nome}".encode("utf-8")).hexdigest()[:8], 16)

    lidos = {i["comportamento"]: leitura(i) for i in itens}
    escolhidos = {n for n, v in lidos.items() if v == "false"}
    resto = sorted(i["comportamento"] for i in itens
                   if lidos[i["comportamento"]] == "true" or (lidos[i["comportamento"]] == "na" and disparou(i)))
    if escolhidos:
        escolhidos |= {n for n in resto if peso(n) % AMOSTRA_SEGUNDA == 0}
    elif conversa_na_amostra(conversa):
        escolhidos |= set(resto)
    return sorted(escolhidos)


def conversa_na_amostra(conversa: str) -> bool:
    """C2: a conversation without `false` goes to the second reading in 1 out of every `AMOSTRA_SEGUNDA`, by the hash of its id."""
    return int(hashlib.sha256(f"{conversa}/segunda-leitura".encode("utf-8")).hexdigest()[:8], 16) % AMOSTRA_SEGUNDA == 0


# ------------------------------------------------------------------------------------------------ folder P
#
# P/contexto.json             what the program keeps for the consolidation (no text)
# P/eventos.jsonl             one line per event, by the `faixas` (`juiz.linhas_do_evento`, with `ref` = `id`)
# P/eventos-resto.jsonl       the parts of a long message
# P/<dimensao>/dossie.json    a judge's request (`todas`, with a single judge); it writes P/<dimensao>/julgamento.json
# P/<dimensao>/segunda/...    the second reading, with the same pair of files, only with the chosen behaviors
# P/volta.json                what the consolidation returns to the judge: each file's errors and the second readings
# P/resultado.json            the consolidated occurrences, without text (`exportar` and the report read from here)
# P/pratica.jsonl             `pratica/1`, one line per occurrence (the grain that `nivel_observado` counts)

ARQ_CONTEXTO, ARQ_EVENTOS, ARQ_RESTO = "contexto.json", "eventos.jsonl", "eventos-resto.jsonl"
ARQ_EVENTOS_TRECHOS, ARQ_RESTO_TRECHOS = "eventos-trechos.jsonl", "eventos-trechos-resto.jsonl"
ARQ_DOSSIE, ARQ_JULGAMENTO, ARQ_VOLTA = "dossie.json", "julgamento.json", "volta.json"
ARQ_RESULTADO, ARQ_PRATICA = "resultado.json", "pratica.jsonl"
# The judge's instruction goes inside P (aa's critique of 2d): bep:juiz only has Read and Write and does not find the
# plugin. In the module, it sits next to this file; in the package, in referencias/, next to ferramentas/.
ARQ_PEDIDO = "juiz-pessoas.md"
PEDIDO_ORIGEM = (AQUI / ARQ_PEDIDO, AQUI.parent / "referencias" / ARQ_PEDIDO)
SEGUNDA = "segunda"
JUIZES = (1, 4)


def _gravar_json(p: Path, d) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes((json.dumps(d, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))


def _ler_json(p: Path):
    return json.loads(p.read_bytes().decode("utf-8-sig"))


def _pede_trecho(comps: list[dict]) -> bool:
    return any(c["name"] in TRECHO_PARA for c in comps)


def _gravar_eventos(pasta: Path, eventos: list[dict], com_trecho: bool) -> tuple:
    """Writes the judge's lines (the version with excerpts in separate files) and returns (eventos, resto, faixas,
    partes). `partes`: {ref: {offset, limit}} of the parts of each long event in the rest file (the judge only has the
    file-reading tool, without search; this is how it finds the end of an event with `continua`)."""
    arq_ev, arq_resto = (ARQ_EVENTOS_TRECHOS, ARQ_RESTO_TRECHOS) if com_trecho else (ARQ_EVENTOS, ARQ_RESTO)
    principais, resto, onde = [], [], {}
    for e in eventos:
        linha, partes = juiz.linhas_do_evento(dict(to_dossier(e), ref=e["id"]))
        principais.append(linha)
        if partes:
            onde[e["id"]] = {"offset": len(resto) + 1, "limit": len(partes)}
        resto += partes
    (pasta / arq_ev).write_bytes("".join(l + "\n" for l in principais).encode("utf-8"))
    (pasta / arq_resto).write_bytes("".join(l + "\n" for l in resto).encode("utf-8"))
    return arq_ev, arq_resto, juiz.faixas(principais), onde


def _dossie(conversa: str, dimensao: str, leitura: str, comps: list[dict], avisos: list[str], contexto: dict,
            versao: str, lido: tuple) -> dict:
    """`lido`: what `_gravar_eventos` returned for this reading."""
    pasta = dimensao if leitura == "primeira" else f"{dimensao}/{SEGUNDA}"
    arq_ev, arq_resto, faixas, partes = lido
    return {"esquema": "dossie-pessoa/1", "conversa": conversa, "dimensao": dimensao, "leitura": leitura,
            "versao_catalogo": versao, "versao_juiz": VERSAO_JUIZ, "contexto": contexto,
            "eventos": arq_ev, "resto": arq_resto, "faixas": faixas, "partes": partes, "avisos": avisos,
            "comportamentos": [{"name": c["name"], "dimensao": c["dimensao"], "texto": catalogo.texto_citavel(c)}
                               for c in comps],
            "saida": f"{pasta}/{ARQ_JULGAMENTO}", "volta": ARQ_VOLTA}


def preparar(linhas: list[dict], pasta: Path, juizes: int, conversa: str, catalogo_pasta=None,
             sessao: bool = False) -> list[Path]:
    """Builds P from a masked `conversation/2` and returns the dossiers, in dimension order. A dimension without a
    trigger gets no dossier: the consolidation sets it to `na` (`sem_gatilho`). With a single judge, the `todas` dossier
    carries the behaviors of the dimensions with a trigger (all 10 when the four have one). The events go lean
    (`enxugar`); a dossier that has a TRECHO_PARA behavior reads the version with the excerpts.
    `sessao`: the session's conversation, which stays in the person's own folder (D97), goes in without the mask."""
    if juizes not in JUIZES:
        raise ValueError("juizes deve ser 1 ou 4")
    erros = contrato.validate_conversation(linhas)
    if erros:
        raise ValueError(f"a conversa não está no conversation/2 ({len(erros)} erro(s))")
    cab, eventos = linhas[0], linhas[1:]
    if not sessao and not (cab.get("mask") or {}).get("applied"):
        raise ValueError("a conversa não foi mascarada: o juiz de pessoas só lê conversa mascarada")
    comps = catalogo.carregar(catalogo_pasta)
    versao = catalogo.versao_catalogo(catalogo_pasta)
    gatilhos = pre_filtro(eventos)
    avisos = avisos_de_codigo(cab, eventos)

    contexto = {"bep": cab["context"]["bep"], "degrau": cab["context"]["rung"]}
    com_gatilho = [d for d in DIMENSOES if gatilhos[d]]
    if juizes == 4:
        grupos = {d: [c for c in comps if c["dimensao"] == d] for d in com_gatilho}
    else:
        grupos = {TODAS: [c for c in comps if c["dimensao"] in com_gatilho]} if com_gatilho else {}
    pasta.mkdir(parents=True, exist_ok=True)
    origem = next((p for p in PEDIDO_ORIGEM if p.is_file()), None)
    if origem is None:
        raise ValueError(f"sem o {ARQ_PEDIDO} ao lado do juiz_pessoas.py nem em referencias/")
    (pasta / ARQ_PEDIDO).write_bytes(origem.read_bytes())
    leituras = {}  # com_trecho → (events, rest, bands, parts)
    for com_trecho in sorted({False} | {_pede_trecho(cs) for cs in grupos.values()}):
        leituras[com_trecho] = _gravar_eventos(pasta, enxugar(eventos, com_trecho), com_trecho)
    dossies = []
    for d, cs in grupos.items():
        arq = pasta / d / ARQ_DOSSIE
        _gravar_json(arq, _dossie(conversa, d, "primeira", cs, avisos, contexto, versao, leituras[_pede_trecho(cs)]))
        dossies.append(arq)
    chave = cab.get("key") or {}
    _gravar_json(pasta / ARQ_CONTEXTO, {
        "esquema": "contexto-pessoa/1", "conversa": conversa, "juizes": juizes, "versao_catalogo": versao,
        "versao_juiz": VERSAO_JUIZ, "gatilhos": gatilhos, "dossies": list(grupos), "eventos": len(eventos),
        "contexto": contexto, "superficie": chave.get("surface"), "nivel_fonte": chave.get("source_level"),
        "dia": str((chave.get("window") or {}).get("start") or "")[:10] or None,
        # point 2 of aa's critique of C2: the end of the window, for the registry's `pratica` to cut by the start of the observation
        "fim": (chave.get("window") or {}).get("end") or None,
        "fonte_tipo": (cab.get("source") or {}).get("type"),
        "adaptador": (cab.get("source") or {}).get("adapter"), "idioma": cab.get("language"),
        "avisos": len(avisos)})
    _gravar_json(pasta / ARQ_VOLTA, {"esquema": "volta-pessoa/1", "corrigir": [], SEGUNDA: []})
    return dossies


DEGRAU_DA_SABATINA = re.compile(r'^degrau:\s*"?(\d+)"?\s*$', re.M)


def degrau_da_sabatina(projeto: Path) -> int | None:
    """The rung in the header of the project's `sabatina.md` (1 to 7), or None: without the file, without the key,
    `null` or outside the ladder (the same cut as the project checker's `degrau_de`)."""
    arq = projeto / "sabatina.md"
    if not arq.is_file():
        return None
    texto = arq.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
    if not texto.startswith("---\n") or texto.find("\n---", 4) < 0:
        return None
    m = DEGRAU_DA_SABATINA.search(texto[4:texto.find("\n---", 4)])
    return int(m.group(1)) if m and 1 <= int(m.group(1)) <= 7 else None


def conversa_da_sessao(linhas: list[dict], projeto: Path) -> list[dict]:
    """L1 (c7): in the session, the converter's `conversation/1` becomes `conversation/2` in memory, with the rung from
    `sabatina.md` (D81, D84). Nothing is stored: the conversation does not leave the person's folder (D97)."""
    return contrato.convert_1_to_2(linhas, {"bep": "sim", "rung": degrau_da_sabatina(projeto)})


def _instante(iso: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")) if iso else None
    except ValueError:
        return None


def depois_do_inicio(linhas: list[dict], desde: str) -> bool:
    """plugin-3 of the 0.12.2 audit: with the start of the observation given (`--desde`), only a conversation that
    ended at it or after is judged (the end, not the beginning: a conversation in progress at the start counts). Without
    the end time, or without a readable start, it is not judged. Without `--desde`, it is judged (the module has no consent)."""
    cab = linhas[0] if linhas else {}
    fim = _instante(((cab.get("key") or {}).get("window") or {}).get("end"))
    inicio = _instante(desde)
    return fim is not None and inicio is not None and fim >= inicio


def ler_eventos(pasta: Path) -> list[dict]:
    """The events back, from the judge's lines: `ref` becomes `id`, and `texto` joins the parts from the rest. It is
    what the validation checks (`juiz.texto_visivel` of the loaded event gives the same text the judge read). When the
    version with excerpts exists, it is that one: it has the same events, and the others' text is the same."""
    com_trecho = (pasta / ARQ_EVENTOS_TRECHOS).is_file()
    arq_ev, arq_resto = (ARQ_EVENTOS_TRECHOS, ARQ_RESTO_TRECHOS) if com_trecho else (ARQ_EVENTOS, ARQ_RESTO)
    partes: dict[str, list] = {}
    for l in (pasta / arq_resto).read_bytes().decode("utf-8").splitlines():
        if l.strip():
            p = json.loads(l)
            partes.setdefault(p["ref"], []).append((p["parte"], p["texto"]))
    eventos = []
    for l in (pasta / arq_ev).read_bytes().decode("utf-8").splitlines():
        if not l.strip():
            continue
        e = json.loads(l)
        e.pop("continua", None)
        e["id"] = e["ref"]
        e["texto"] = str(e.get("texto") or "") + "".join(t for _, t in sorted(partes.get(e["ref"], [])))
        eventos.append(e)
    return eventos


def _ler_julgamento(arq: Path, comps: list[dict], eventos: list[dict], dimensao: str, leitura: str,
                    versao: str) -> tuple[dict | None, list[str]]:
    """(the valid judgment, []) or (None, the errors). Without the file: (None, ["falta"])."""
    if not arq.is_file():
        return None, ["falta o julgamento"]
    try:
        j = _ler_json(arq)
    except (ValueError, UnicodeDecodeError):
        return None, ["o arquivo não é JSON válido"]
    erros = validar_arquivo(j, comps, eventos, dimensao, leitura, versao)
    return (None, erros) if erros else (j, [])


def _chave_do_ato(oc: dict) -> str:
    return oc.get("ato_ref") or oc["ref"]


def _juntar(item: dict, comp: dict) -> list[dict]:
    """A behavior's occurrences, one per act: two with the same `ato_ref` (or the same `ref`) count as a single
    opportunity, with the folded verdict (D-P, the join). Without text: only the codes."""
    grupos: dict[str, list[dict]] = {}
    for oc in item["ocorrencias"]:
        grupos.setdefault(_chave_do_ato(oc), []).append(oc)
    saida = []
    for ato, ocs in grupos.items():
        v = juiz.dobrar([o["veredito"] for o in ocs])
        principal = next(o for o in ocs if o["veredito"] == v)
        saida.append({"veredito": v, "ref": ato,
                      "motivo_na": principal.get("motivo_na") if v == "na" else None,
                      "clausula_id": clausula_id(comp, principal["clausula"]) if v == "false" else None,
                      "refs_citadas": sorted({c["ref"] for o in ocs for c in o["citacoes"]}),
                      "julgado_por": "modelo"})
    return saida


def dimensoes_a_corrigir(corrigir: list[dict]) -> list[str]:
    """L2 (c7): the dimensions that ask for the judge again, by the judgment path in volta.json: `<d>` in the first
    reading, `<d>/segunda` in the second. Without repeats, in volta.json order."""
    saida = []
    for c in corrigir:
        partes = c["arquivo"].split("/")
        d = "/".join(partes[:2]) if len(partes) == 3 else partes[0]
        if d not in saida:
            saida.append(d)
    return saida


# 0.12.6 (point 5 of the 0.12.5 critique): the corrections ceiling lives in the program, per dimension, in volta.json.
# After a dimension's second correction, the practice review does not finish: the output sends line 7.5, and not another judge.
MAX_CORRECOES = 2
NAO_TERMINOU = "nao_terminou"


def _pedir_correcao(pasta: Path, corrigir: list[dict], pendentes: list[str]) -> dict:
    """Writes volta.json with the count of corrections of each dimension (`voltas`) and returns the situation:
    `corrigir`, or `nao_terminou` when some dimension went past the ceiling."""
    try:
        antes = _ler_json(pasta / ARQ_VOLTA).get("voltas") or {}
    except (OSError, ValueError, AttributeError):
        antes = {}
    dims = dimensoes_a_corrigir(corrigir)
    voltas = {d: int(antes.get(d) or 0) + 1 for d in dims}
    _gravar_json(pasta / ARQ_VOLTA, {"esquema": "volta-pessoa/1", "corrigir": corrigir,
                                     SEGUNDA: [f"{d}/{SEGUNDA}/{ARQ_DOSSIE}" for d in pendentes], "voltas": voltas})
    estouradas = [d for d in dims if voltas[d] > MAX_CORRECOES]
    return {"situacao": NAO_TERMINOU if estouradas else "corrigir",
            "corrigir": sum(len(c["erros"]) for c in corrigir), "dimensoes": estouradas or dims, SEGUNDA: []}


def consolidar(pasta: Path, fechar: bool = False, catalogo_pasta=None, sem_segunda: str | None = None) -> dict:
    """Validates, asks for the second reading and consolidates P. Returns {situacao, corrigir, segunda}:
    - `corrigir`: there is a judgment that is missing or does not pass; the errors go to volta.json (nothing
      consolidated);
    - `segunda`: the first reading passed and second readings are missing (their dossiers are already stored);
    - `consolidado`: P/resultado.json stored.
    With `fechar` (the session that closed midway), it consolidates whatever there is: a dimension without a valid
    judgment stays out, and a behavior that asked for a second reading and did not get it keeps its occurrences
    unconfirmed.
    With `sem_segunda` (the reason; the measurement run under the ceiling), no second reading is requested: the chosen
    one keeps its occurrences unconfirmed, and the reason goes to the result."""
    ctx = _ler_json(pasta / ARQ_CONTEXTO)
    versao, conversa = ctx["versao_catalogo"], ctx["conversa"]
    comps = {c["name"]: c for c in catalogo.carregar(catalogo_pasta)}
    eventos = ler_eventos(pasta)
    corrigir: list[dict] = []
    primeiras: dict[str, dict] = {}
    for d in ctx["dossies"]:
        nomes = [c["name"] for c in _ler_json(pasta / d / ARQ_DOSSIE)["comportamentos"]]
        j, erros = _ler_julgamento(pasta / d / ARQ_JULGAMENTO, [comps[n] for n in nomes], eventos, d, "primeira",
                                   versao)
        if erros:
            corrigir.append({"arquivo": f"{d}/{ARQ_JULGAMENTO}", "erros": erros})
        else:
            primeiras[d] = j
    if corrigir and not fechar:
        return _pedir_correcao(pasta, corrigir, [])

    segundas: dict[str, dict] = {}
    escolhas: dict[str, list[str]] = {}
    pendentes: list[str] = []
    for d, j in primeiras.items():
        escolhidos = escolher_segunda(conversa, j["julgamentos"])
        escolhas[d] = escolhidos
        if not escolhidos or sem_segunda:
            continue
        base = pasta / d / SEGUNDA
        if not (base / ARQ_DOSSIE).is_file():
            dossie = _ler_json(pasta / d / ARQ_DOSSIE)
            lido = (dossie["eventos"], dossie["resto"], dossie["faixas"], dossie["partes"])
            _gravar_json(base / ARQ_DOSSIE, _dossie(conversa, d, SEGUNDA, [comps[n] for n in escolhidos],
                                                    dossie["avisos"], dossie["contexto"], versao, lido))
        s, erros = _ler_julgamento(base / ARQ_JULGAMENTO, [comps[n] for n in escolhidos], eventos, d, SEGUNDA,
                                   versao)
        if s is not None:
            segundas[d] = s
        elif erros == ["falta o julgamento"]:
            pendentes.append(d)
        else:
            corrigir.append({"arquivo": f"{d}/{SEGUNDA}/{ARQ_JULGAMENTO}", "erros": erros})
    if corrigir and not fechar:
        return _pedir_correcao(pasta, corrigir, pendentes)
    if pendentes and not fechar:
        _gravar_json(pasta / ARQ_VOLTA, {"esquema": "volta-pessoa/1", "corrigir": [],
                                         SEGUNDA: [f"{d}/{SEGUNDA}/{ARQ_DOSSIE}" for d in pendentes]})
        return {"situacao": SEGUNDA, "corrigir": 0, SEGUNDA: pendentes}

    etapa = {e["id"]: e.get("etapa") for e in eventos}
    primeiro = eventos[0]["id"] if eventos else None
    bep, degrau = ctx["contexto"]["bep"], ctx["contexto"]["degrau"]
    julgados = {it["comportamento"]: (d, it) for d, j in primeiras.items() for it in j["julgamentos"]}
    da_segunda = {it["comportamento"]: it for s in segundas.values() for it in s["julgamentos"]}
    escolhidos = {n for ns in escolhas.values() for n in ns}
    ocorrencias = []
    for nome, comp in sorted(comps.items()):
        if not ctx["gatilhos"][comp["dimensao"]]:
            ocs = [{"veredito": "na", "ref": primeiro, "motivo_na": "sem_gatilho", "clausula_id": None,
                    "confirmada": True, "julgado_por": "codigo"}]
        elif nome not in julgados:
            continue  # a dimension without a valid judgment (only with `fechar`) stays out of the count
        else:
            item = julgados[nome][1]
            ocs = _juntar(item, comp)
            if nome not in escolhidos:
                for oc in ocs:
                    oc["confirmada"] = True
            elif nome not in da_segunda:
                for oc in ocs:
                    oc["confirmada"] = False
            elif leitura(da_segunda[nome]) != leitura(item):
                ocs = [{"veredito": "na", "ref": ocs[0]["ref"], "motivo_na": "desacordo", "clausula_id": None,
                        "confirmada": True, "julgado_por": "codigo"}]
            else:
                vistos = {(o["veredito"], c["ref"]) for o in da_segunda[nome]["ocorrencias"] for c in o["citacoes"]}
                for oc in ocs:
                    oc["confirmada"] = any((oc["veredito"], r) in vistos for r in oc["refs_citadas"])
        for n, oc in enumerate(ocs, 1):
            oc.pop("refs_citadas", None)
            et = etapa.get(oc["ref"])
            ocorrencias.append({"behavior": nome, "dimensao": comp["dimensao"], "n": n, **oc, "etapa": et,
                                "conduzida": catalogo.conduzida(comp, bep, et, degrau)})
    resultado = {"esquema": "resultado-pessoa/1", "conversa": conversa, "juizes": ctx["juizes"],
                 "versao_catalogo": versao, "versao_juiz": VERSAO_JUIZ, "gatilhos": ctx["gatilhos"],
                 "dimensoes_julgadas": sorted(primeiras), "completo": not (corrigir or pendentes),
                 **({"sem_segunda": sem_segunda} if sem_segunda else {}), "ocorrencias": ocorrencias}
    _gravar_json(pasta / ARQ_RESULTADO, resultado)
    _gravar_json(pasta / ARQ_VOLTA, {"esquema": "volta-pessoa/1", "corrigir": [], SEGUNDA: []})
    return {"situacao": "consolidado", "corrigir": 0, SEGUNDA: []}


def pratica(resultado: dict, em: str, conversa: str | None = None, projeto: str | None = None) -> list[dict]:
    """The `pratica/1` rows of a consolidated conversation: one per occurrence, without text (it is the grain that
    `nivel_observado` counts, the same as that of `person_behavior_observation`)."""
    return [{"esquema": "pratica/1", "em": em, "conversa": conversa if conversa is not None else resultado["conversa"],
             "projeto": projeto, "behavior": o["behavior"], "dimensao": o["dimensao"], "n": o["n"],
             "veredito": o["veredito"], "motivo_na": o["motivo_na"], "clausula_id": o["clausula_id"], "ref": o["ref"],
             "etapa": o["etapa"], "conduzida": o["conduzida"],
             "confirmada": o["confirmada"], "gatilho": o["veredito"] in ("true", "false"),
             "versao_catalogo": resultado["versao_catalogo"], "versao_juiz": resultado["versao_juiz"],
             "juizes": resultado["juizes"]} for o in resultado["ocorrencias"]]


def gravar_pratica(pasta: Path, linhas: list[dict]) -> Path:
    arq = pasta / ARQ_PRATICA
    arq.write_bytes("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in linhas).encode("utf-8"))
    return arq


# 0.12.5 (T15, T22): the requests and the fixed lines of step 7 of §14 of conducao.md, identical to the ones there (there is a test)
PEDIDO_PRIMEIRA = "Revisão da prática da pessoa no projeto {projeto}, dimensão {dimensao}, na pasta {pasta}."
PEDIDO_SEGUNDA = "Segunda leitura da prática da pessoa no projeto {projeto}, dimensão {dimensao}, na pasta {pasta}."
PRATICA_GUARDADA = "Revisão da sua prática guardada na sua pasta."
PRATICA_NAO_TERMINOU = "A revisão da sua prática não terminou desta vez; o seu projeto está salvo."


# ------------------------------------------------------------------------------------------------ the command line

def _agora() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main(argv: list[str] | None = None) -> int:
    """The outputs carry no conversation text (P4): the dossiers by path; CORRIGIR and SEGUNDA only with counts and
    dimensions; the errors go to volta.json."""
    ap = argparse.ArgumentParser(prog="juiz_pessoas.py", description="O motor do juiz de pessoas")
    sub = ap.add_subparsers(dest="comando", required=True)
    p = sub.add_parser("preparar")
    p.add_argument("--conversa", type=Path, required=True,
                   help="o conversation/2 mascarado; com --projeto, o conversation/1 do conversor")
    p.add_argument("--pasta", type=Path, required=True, help="a pasta P")
    p.add_argument("--juizes", type=int, choices=JUIZES, required=True)
    p.add_argument("--id", help="o id local da conversa (padrão: o nome do arquivo)")
    p.add_argument("--catalogo", type=Path)
    p.add_argument("--projeto", type=Path,
                   help="o modo da sessão: a pasta do projeto, de onde vem o degrau (sabatina.md); sem máscara")
    p.add_argument("--desde", help="o início da observação: a conversa que terminou antes dele não se julga")
    c = sub.add_parser("consolidar")
    c.add_argument("--pasta", type=Path, required=True)
    c.add_argument("--fechar", action="store_true", help="consolida o que houver (a sessão que fechou no meio)")
    # 0.12.5 (T25): in Cowork, the conductor copied the registry's `--sessao <sessão>`, and the consolidation failed;
    # the value, when present, is not used
    c.add_argument("--sessao", nargs="?", const=True, default=False,
                   help="grava também o P/pratica.jsonl (o modo da sessão); um valor depois dele é ignorado")
    c.add_argument("--projeto")
    c.add_argument("--em", help="data e hora UTC do fecho (padrão: agora)")
    c.add_argument("--catalogo", type=Path)
    a = ap.parse_args(argv)
    if a.comando == "preparar":
        linhas = contrato.read_jsonl(a.conversa)
        if a.desde is not None and not depois_do_inicio(linhas, a.desde):
            print("ANTES_DO_INICIO")
            return 0
        conversa = a.id or a.conversa.stem
        if a.projeto:
            # in the session, the conversation is the `sessao_claude`, the name of P: that is how the profile's `julgadas` finds it
            conversa = Path(a.pasta).resolve().name
            if a.id and a.id != conversa:
                raise SystemExit("na sessão, o id da conversa é o nome da pasta P (o sessao_claude); --id diferente")
            linhas = conversa_da_sessao(linhas, a.projeto)
        for arq in preparar(linhas, a.pasta, a.juizes, conversa, a.catalogo, sessao=bool(a.projeto)):
            print(f"DOSSIE: {arq.relative_to(a.pasta).as_posix()}")
        return 0
    r = consolidar(a.pasta, a.fechar, a.catalogo)
    # 0.12.5 (T15): in the session, after the situation line, the whole next step and the text that goes to the person;
    # the conductor follows the output, not memory. On the Platform (without --sessao), the output is only the situation line.
    nome = Path(a.projeto).name if a.projeto else "<projeto>"
    chamadas = []
    if r["situacao"] == "corrigir":
        print(f"CORRIGIR: {', '.join(r['dimensoes'])}")
        for d in r["dimensoes"]:
            dim, _, seg = d.partition("/")
            chamadas.append((PEDIDO_SEGUNDA if seg else PEDIDO_PRIMEIRA).format(projeto=nome, dimensao=dim,
                                                                               pasta=a.pasta))
    elif r["situacao"] == NAO_TERMINOU:
        print(f"NAO_TERMINOU: {', '.join(r['dimensoes'])}")
        if a.sessao:
            print(f"PRÓXIMA CHAMADA: nenhuma para esta pasta. A revisão da prática teve erro depois de {MAX_CORRECOES} "
                  "correções: não abra o juiz de novo, e não rode o `pratica` dela.")
            print(f"TEXTO À PESSOA: exatamente \"{PRATICA_NAO_TERMINOU}\" (passo 7.5), quando as outras pastas "
                  "terminarem.")
    elif r["situacao"] == SEGUNDA:
        print(f"SEGUNDA: {', '.join(r[SEGUNDA])}")
        chamadas = [PEDIDO_SEGUNDA.format(projeto=nome, dimensao=d, pasta=a.pasta) for d in r[SEGUNDA]]
    else:
        if a.sessao:
            res = _ler_json(a.pasta / ARQ_RESULTADO)
            # plugin-5: `--projeto` works with the name or with the folder; the line always carries the name, which `pratica` checks
            projeto = Path(a.projeto).name if a.projeto else a.projeto
            gravar_pratica(a.pasta, pratica(res, a.em or _agora(), Path(a.pasta).resolve().name, projeto))
        print("CONSOLIDADO: ok")
        if a.sessao:
            print("PRÓXIMA CHAMADA: o `pratica` do perfil.py, com --entrada \"<P>/pratica.jsonl\" (passo 7.4) e a "
                  "descrição \"Guardando a revisão da prática\"; com ele em ok e o registro confirmado, logo depois, o "
                  "`pratica` do registro.py, com --pasta \"<P>\" (D115).")
            print(f"TEXTO À PESSOA: nenhum antes dele. Com o `pratica` em ok em todas as pastas, exatamente "
                  f"\"{PRATICA_GUARDADA}\"; senão, exatamente \"{PRATICA_NAO_TERMINOU}\" (passo 7.5).")
    if a.sessao and chamadas:
        # the judging agent is the consumer's (perfis/consumidor.json); without it, the generic name
        agente = (contrato.profile("consumer") or {}).get("judge_agent") or "o agente juiz"
        for ch in chamadas:
            # T4: the description comes ready, in Portuguese
            print(f"PRÓXIMA CHAMADA: {agente}, com a descrição \"Revendo a prática\" e o pedido exatamente \"{ch}\"")
        print("ESPERA: se você já abriu esses juízes e o aviso deles ainda não chegou, não abra outros: termine a vez "
              "sem texto.")
        print("TEXTO À PESSOA: nenhum. A resposta é só as chamadas acima, todas na mesma mensagem, e a vez termina "
              "nela; o aviso dos juízes abre a próxima vez, em que você roda este consolidar de novo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

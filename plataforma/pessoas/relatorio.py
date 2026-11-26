"""The per-conversation report and a person's portrait (M26, front 1c; FORMATO.md, `person-portrait/1`), in Markdown,
saved outside git.

- **Nothing from the conversation:** no excerpt, no name, no `pessoa_id`, no `conversa_id`. The conversation appears by
  the number the caller gives; the evidence, by the event `ref`. The text that appears is the catalog's: the failure
  mode clause, read from `BEHAVIOR.md` by `clausula_id`.
- **The words:** "praticou" and "oportunidade"; never the word for failure, nor the name of the catalog section the
  clause comes from (the report says "o ponto do catálogo").
- **In calibration:** the behavior shows the counts with the label "em calibração: não decide nada", with no rate. A
  `medido` with `gabarito: nao_validado` carries "(gabarito não validado)", also next to the observed level value (E5 of 7a).
- **No aggregate:** the portrait is of one person, with no comparison with colleagues nor team average.
- **Outside git:** `gravar` refuses a path inside a repository (a folder above with `.git`, folder or file,
  as in a worktree; E3 of 7a).
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from pathlib import Path

import catalogo as _catalogo
import nivel_observado

ESQUEMA_RETRATO = "person-portrait/1"
EM_CALIBRACAO = "em calibração: não decide nada"
NAO_VALIDADO = "(gabarito não validado)"
SEM_EVIDENCIA = "sem evidência"
PALAVRA = {"true": "praticou", "false": "oportunidade", "na": "não se aplica"}
_VEREDITO = {"true": "true", "false": "false", "na": "na", "practiced": "true", "missed": "false"}
_ITEM = re.compile(r"^(?:- |\d+\. )(.+)$")
_ROTULO = re.compile(r"^\*\*(.+?):\*\*\s*$")


def _slug(texto: str) -> str:
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", texto) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", sem_acento.lower()).strip("-")


def clausula(comp: dict, clausula_id: str | None) -> str | None:
    """The text of item `n` of the `clausula_id` section (`modos-de-falha:1`) in the behavior's citable text, without
    the evidence part ("Prova: ..."). None when the section or the item does not exist."""
    if not clausula_id or ":" not in clausula_id:
        return None
    secao, n = clausula_id.rsplit(":", 1)
    itens, dentro = [], False
    for linha in _catalogo.citable_text(comp).split("\n"):
        r = _ROTULO.match(linha.strip())
        if r:
            if dentro:
                break
            dentro = _slug(r.group(1)) == secao
            continue
        if not dentro:
            continue
        m = _ITEM.match(linha.strip())
        if m:
            itens.append(m.group(1))
        elif linha.strip() and itens:
            break
    if not n.isdigit() or not 1 <= int(n) <= len(itens):
        return None
    return itens[int(n) - 1].split(" Prova:")[0].strip()


def ponto(clausula_id: str | None) -> str:
    """What the person reads when the clause is not found: "o ponto N do catálogo", never the raw `clausula_id` (C6)."""
    n = str(clausula_id or "").rsplit(":", 1)[-1]
    return f"o ponto {int(n)} do catálogo" if n.isdigit() else "um ponto do catálogo"


def _por_nome(catalogo) -> dict[str, dict]:
    return {c["name"]: c for c in catalogo}


def _marca(comp: dict) -> str:
    if comp["status"] != "medido":
        return f" ({EM_CALIBRACAO})"
    return f" {NAO_VALIDADO}" if comp.get("answer_key") == "nao_validado" else ""


def relatorio_conversa(linhas: list[dict], catalogo: list[dict], numero: int) -> str:
    """The report of one conversation, from its `person-consolidated/1` rows (the conversation one and the occurrences).
    Only confirmed occurrences appear."""
    cat = _por_nome(catalogo)
    conversa = next((l for l in linhas if l.get("type") == "conversa"), {})
    saida = [f"## Conversa {int(numero)}", ""]
    if conversa:
        saida += [f"- Dia: {conversa.get('day')}; superfície: {conversa.get('surface')}; com o BEP: "
                  f"{conversa.get('bep_context')}; estado: {conversa.get('status')}", ""]
    ocs = sorted((l for l in linhas if l.get("type") == "ocorrencia" and l.get("confirmed")),
                 key=lambda l: (l["behavior"], l["n"]))
    if not ocs:
        saida.append("Nenhuma ocorrência confirmada.")
    for o in ocs:
        comp = cat.get(o["behavior"])
        titulo = comp.get("title_pt", o["behavior"]) if comp else o["behavior"]
        linha = f"- **{titulo}**{_marca(comp) if comp else ''}: {PALAVRA[o['verdict']]}"
        if o["verdict"] == "false" and comp:
            texto = clausula(comp, o.get("clause_id"))
            linha += f" (o ponto do catálogo: {texto.rstrip('.')})" if texto else f" ({ponto(o.get('clause_id'))})"
        if o["verdict"] == "na" and o.get("na_reason"):
            linha += f" ({o['na_reason']})"
        if o.get("guided"):
            linha += "; conduzida pelo BEP, conta à parte"
        saida.append(linha + f". Prova: evento {o['ref']}.")
    return "\n".join(saida) + "\n"


def _normalizar(l: dict) -> dict:
    """A `pratica/1` or `person_behavior_observation` row (the columns in English) in the same format."""
    if "conversation_id" in l:
        return {"conversa": l["conversation_id"], "behavior": l["behavior"], "dia": str(l["day"])[:10],
                "veredito": _VEREDITO.get(str(l.get("verdict"))), "conduzida": l.get("guided") is True,
                "confirmada": True, "clausula_id": l.get("clause_id"), "ref": l.get("event_ref"),
                "superficie": l.get("superficie"), "fonte_tipo": l.get("fonte_tipo")}
    return {"conversa": l.get("conversa", l.get("conversa_id")), "behavior": l["behavior"],
            "dia": str(l.get("dia") or l.get("em"))[:10], "veredito": _VEREDITO.get(str(l.get("veredito"))),
            "conduzida": l.get("conduzida") is True, "confirmada": l.get("confirmada", True) is not False,
            "clausula_id": l.get("clausula_id"), "ref": l.get("ref"), "superficie": l.get("superficie"),
            "fonte_tipo": l.get("fonte_tipo")}


def retrato(linhas: list[dict], catalogo: list[dict], em: str, nao_confiaveis: int = 0, conversas=None) -> dict:
    """The `person-portrait/1` of a person, from her rows (`pratica/1` or `person_behavior_observation`) in the 90-day
    window up to `em`. In the module, `conversas` are her `judged_conversation` rows (the window counts by them)."""
    fim = date.fromisoformat(em)
    inicio = fim - timedelta(days=nivel_observado.JANELA_DIAS)
    ls = [n for n in map(_normalizar, linhas) if n["confirmada"] and inicio.isoformat() <= n["dia"] <= em]
    nivel = nivel_observado.calcular(linhas, catalogo, em, conversas=conversas)
    medidos = [c for c in catalogo if c["status"] == "medido"]
    comportamentos, dimensoes = [], {}
    for c in catalogo:
        dele = [n for n in ls if n["behavior"] == c["name"]]
        julgadas = [n for n in dele if not n["conduzida"] and n["veredito"] in ("true", "false")]
        praticou = sum(1 for n in julgadas if n["veredito"] == "true")
        item = {"behavior": c["name"], "dimension": c["dimension"], "measurement_status": c["status"],
                "triggered_conversations": len({n["conversa"] for n in julgadas}), "practiced": praticou,
                "missed": len(julgadas) - praticou, "guided": sum(1 for n in dele if n["conduzida"]),
                "misses": [{"clause_id": n["clausula_id"], "day": n["dia"], "surface": n["superficie"],
                            "ref": n["ref"]} for n in julgadas if n["veredito"] == "false"]}
        if c.get("answer_key"):
            item["answer_key"] = c["answer_key"]
        if c["status"] == "medido":
            item["rate"] = round(praticou / len(julgadas), 3) if julgadas else None
            d = dimensoes.setdefault(c["dimension"], [0, 0])
            d[0] += praticou
            d[1] += len(julgadas)
        comportamentos.append(item)
    return {
        "schema": ESQUEMA_RETRATO, "window": {"start": inicio.isoformat(), "end": em},
        "catalog_version": catalogo[0]["catalog_version"] if catalogo else None,
        "observed_level": {"value": nivel["valor"], "sample_status": nivel["situacao"],
                           "computed_on": nivel["calculado_em"], "rule_version": nivel["regra_versao"],
                           "answer_key_not_validated": any(c.get("answer_key") == "nao_validado" for c in medidos)},
        "behaviors": comportamentos,
        "dimensions": {d: {"rate": round(p / t, 3) if t else None} for d, (p, t) in sorted(dimensoes.items())},
        "coverage": {"conversations": len({n["conversa"] for n in ls}),
                     "sources": sorted({n["fonte_tipo"] for n in ls if n["fonte_tipo"]}),
                     "unreliable": int(nao_confiaveis)},
        "accesses": [],
    }


def retrato_md(r: dict, catalogo: list[dict]) -> str:
    """The portrait in Markdown."""
    cat = _por_nome(catalogo)
    n = r["observed_level"]
    valor = SEM_EVIDENCIA if n["value"] is None else str(n["value"])
    if n["answer_key_not_validated"]:
        valor += f" {NAO_VALIDADO}"
    saida = ["# O seu retrato de prática", "",
             f"Janela: de {r['window']['start']} a {r['window']['end']}.", "",
             f"**Nível observado:** {valor}; amostra {n['sample_status']} (regra {n['rule_version']}).", "",
             "## Comportamentos", ""]
    for b in r["behaviors"]:
        comp = cat.get(b["behavior"], {})
        linha = (f"- **{comp.get('title_pt', b['behavior'])}**{_marca(comp) if comp else ''}: praticou "
                 f"{b['practiced']}, oportunidade {b['missed']}, em {b['triggered_conversations']} conversas")
        if b.get("rate") is not None:
            linha += f"; taxa {b['rate']:.0%}"
        if b["guided"]:
            linha += f"; {b['guided']} conduzidas pelo BEP, à parte"
        saida.append(linha + ".")
        for o in b["misses"]:
            texto = clausula(comp, o["clause_id"]) if comp else None
            saida.append(f"  - {o['day']}, evento {o['ref']}: {texto or ponto(o['clause_id'])}")
    saida += ["", "## Dimensões", ""]
    for d, v in r["dimensions"].items():
        saida.append(f"- {d}: " + ("sem ocorrência" if v["rate"] is None else f"taxa {v['rate']:.0%}"))
    c = r["coverage"]
    saida += ["", f"Cobertura: {c['conversations']} conversas; fontes: {', '.join(c['sources']) or 'nenhuma'}; "
                  f"{c['unreliable']} não confiáveis, fora."]
    return "\n".join(saida) + "\n"


def dentro_de_git(caminho) -> bool:
    """Whether the path is inside a repository: some folder above it (or itself) has `.git`, folder or
    file (a worktree's `.git` is a file)."""
    p = Path(caminho).resolve()
    return any((d / ".git").exists() for d in (p, *p.parents))


def gravar(texto: str, arquivo) -> Path:
    """Saves the report in UTF-8 with LF, only outside git (ValueError inside)."""
    arquivo = Path(arquivo)
    if dentro_de_git(arquivo):
        raise ValueError("o relatório não se grava dentro de um repositório git; escolha uma pasta fora")
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_bytes(texto.replace("\r\n", "\n").encode("utf-8"))
    return arquivo

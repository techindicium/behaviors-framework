"""The per-conversation report and a person's portrait (M26, front 1c; FORMAT.md, `person-portrait/1`), in Markdown,
saved outside git.

- **Nothing from the conversation:** no excerpt, no name, no `pessoa_id`, no `conversa_id`. The conversation appears by
  the number the caller gives; the evidence, by the event `ref`. The text that appears is the catalog's: the failure
  mode clause, read from `BEHAVIOR.md` by `clausula_id`.
- **The words:** "praticou" and "oportunidade"; never the word for failure, nor the name of the catalog section the
  clause comes from (the report says "o ponto do catálogo").
- **In calibration:** the behavior shows the counts with the label "em calibração: não decide nada", with no rate. A
  `measured` with `answer_key: not_validated` carries "(gabarito não validado)", also next to the observed level value (E5 of 7a).
- **No aggregate:** the portrait is of one person, with no comparison with colleagues nor team average.
- **Outside git:** `gravar` refuses a path inside a repository (a folder above with `.git`, folder or file,
  as in a worktree; E3 of 7a).
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from pathlib import Path

import catalog as _catalog
import observed_level
import texts

PORTRAIT_SCHEMA = "person-portrait/1"
CALIBRATING = "em calibração: não decide nada"
NOT_VALIDATED = "(gabarito não validado)"
NO_EVIDENCE = "sem evidência"
VERDICT_WORD = {"true": texts.text("report.word.practiced"), "false": texts.text("report.word.missed"),
                "na": texts.text("report.word.na")}
_VERDICT = {"true": "true", "false": "false", "na": "na", "practiced": "true", "missed": "false"}


def _label(group: str, value) -> str:
    """The portrait's word for a stored value (`sample_status`, dimension), from texts/<language>; an unknown value
    shows as it is."""
    try:
        return texts.text(f"report.{group}.{value}")
    except KeyError:
        return str(value)


_ITEM = re.compile(r"^(?:- |\d+\. )(.+)$")
_LABEL = re.compile(r"^\*\*(.+?):\*\*\s*$")


def _slug(text: str) -> str:
    plain = "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")


def clause(comp: dict, clause_id: str | None) -> str | None:
    """The text of item `n` of the `clausula_id` section (`failure-modes:1`, from the `**Failure modes:**` label) in the behavior's citable text, without
    the evidence part ("Proof: ..."). None when the section or the item does not exist."""
    if not clause_id or ":" not in clause_id:
        return None
    section, n = clause_id.rsplit(":", 1)
    items, inside = [], False
    for line in _catalog.citable_text(comp).split("\n"):
        r = _LABEL.match(line.strip())
        if r:
            if inside:
                break
            inside = _slug(r.group(1)) == section
            continue
        if not inside:
            continue
        m = _ITEM.match(line.strip())
        if m:
            items.append(m.group(1))
        elif line.strip() and items:
            break
    if not n.isdigit() or not 1 <= int(n) <= len(items):
        return None
    return items[int(n) - 1].split(" Proof:")[0].strip()


def point(clause_id: str | None) -> str:
    """What the person reads when the clause is not found: "o ponto N do catálogo", never the raw `clausula_id` (C6)."""
    n = str(clause_id or "").rsplit(":", 1)[-1]
    return f"o ponto {int(n)} do catálogo" if n.isdigit() else "um ponto do catálogo"


def _by_name(catalog) -> dict[str, dict]:
    return {c["name"]: c for c in catalog}


def _mark(comp: dict) -> str:
    if comp["status"] != _catalog.MEASURED:
        return f" ({CALIBRATING})"
    return f" {NOT_VALIDATED}" if comp.get("answer_key") == _catalog.ANSWER_KEY_VALUES[1] else ""


def conversation_report(rows: list[dict], catalog: list[dict], number: int) -> str:
    """The report of one conversation, from its `person-consolidated/1` rows (the conversation one and the occurrences).
    Only confirmed occurrences appear."""
    cat = _by_name(catalog)
    conversation = next((l for l in rows if l.get("type") == "conversation"), {})
    out = [f"## Conversa {int(number)}", ""]
    if conversation:
        out += [f"- Dia: {conversation.get('day')}; superfície: {conversation.get('surface')}; com o BEP: "
                  f"{conversation.get('bep_context')}; estado: {conversation.get('status')}", ""]
    obs = sorted((l for l in rows if l.get("type") == "occurrence" and l.get("confirmed")),
                 key=lambda l: (l["behavior"], l["n"]))
    if not obs:
        out.append("Nenhuma ocorrência confirmada.")
    for o in obs:
        comp = cat.get(o["behavior"])
        title = comp.get("title_pt", o["behavior"]) if comp else o["behavior"]
        line = f"- **{title}**{_mark(comp) if comp else ''}: {VERDICT_WORD[o['verdict']]}"
        if o["verdict"] == "false" and comp:
            text = clause(comp, o.get("clause_id"))
            line += f" (o ponto do catálogo: {text.rstrip('.')})" if text else f" ({point(o.get('clause_id'))})"
        if o["verdict"] == "na" and o.get("na_reason"):
            line += f" ({o['na_reason']})"
        if o.get("guided"):
            line += "; conduzida pelo BEP, conta à parte"
        out.append(line + f". Prova: evento {o['ref']}.")
    return "\n".join(out) + "\n"


def _normalize(l: dict) -> dict:
    """A `practice/1` or `person_behavior_observation` row (the columns in English) in the same format."""
    if "conversation_id" in l:
        return {"conversa": l["conversation_id"], "behavior": l["behavior"], "dia": str(l["day"])[:10],
                "veredito": _VERDICT.get(str(l.get("verdict"))), "conduzida": l.get("guided") is True,
                "confirmada": True, "clausula_id": l.get("clause_id"), "ref": l.get("event_ref"),
                "superficie": l.get("superficie"), "fonte_tipo": l.get("fonte_tipo")}
    return {"conversa": l.get("conversation"), "behavior": l["behavior"],
            "dia": str(l.get("day") or l.get("at"))[:10], "veredito": _VERDICT.get(str(l.get("verdict"))),
            "conduzida": l.get("guided") is True, "confirmada": l.get("confirmed", True) is not False,
            "clausula_id": l.get("clause_id"), "ref": l.get("ref"), "superficie": l.get("superficie"),
            "fonte_tipo": l.get("fonte_tipo")}


def portrait(rows: list[dict], catalog: list[dict], as_of: str, unreliable: int = 0, conversations=None) -> dict:
    """The `person-portrait/1` of a person, from her rows (`practice/1` or `person_behavior_observation`) in the 90-day
    window up to `em`. In the module, `conversas` are her `judged_conversation` rows (the window counts by them)."""
    end = date.fromisoformat(as_of)
    start = end - timedelta(days=observed_level.WINDOW_DAYS)
    ls = [n for n in map(_normalize, rows) if n["confirmada"] and start.isoformat() <= n["dia"] <= as_of]
    level = observed_level.compute(rows, catalog, as_of, conversations=conversations)
    measured = [c for c in catalog if c["status"] == _catalog.MEASURED]
    behaviors, dimensions = [], {}
    for c in catalog:
        own = [n for n in ls if n["behavior"] == c["name"]]
        judged = [n for n in own if not n["conduzida"] and n["veredito"] in ("true", "false")]
        practiced = sum(1 for n in judged if n["veredito"] == "true")
        item = {"behavior": c["name"], "dimension": c["dimension"], "measurement_status": c["status"],
                "triggered_conversations": len({n["conversa"] for n in judged}), "practiced": practiced,
                "missed": len(judged) - practiced, "guided": sum(1 for n in own if n["conduzida"]),
                "misses": [{"clause_id": n["clausula_id"], "day": n["dia"], "surface": n["superficie"],
                            "ref": n["ref"]} for n in judged if n["veredito"] == "false"]}
        if c.get("answer_key"):
            item["answer_key"] = c["answer_key"]
        if c["status"] == _catalog.MEASURED:
            item["rate"] = round(practiced / len(judged), 3) if judged else None
            d = dimensions.setdefault(c["dimension"], [0, 0])
            d[0] += practiced
            d[1] += len(judged)
        behaviors.append(item)
    return {
        "schema": PORTRAIT_SCHEMA, "window": {"start": start.isoformat(), "end": as_of},
        "catalog_version": catalog[0]["catalog_version"] if catalog else None,
        "observed_level": {"value": level["value"], "sample_status": level["sample_status"],
                           "computed_on": level["computed_on"], "rule_version": level["rule_version"],
                           "answer_key_not_validated": any(c.get("answer_key") == _catalog.ANSWER_KEY_VALUES[1] for c in measured)},
        "behaviors": behaviors,
        "dimensions": {d: {"rate": round(p / t, 3) if t else None} for d, (p, t) in sorted(dimensions.items())},
        "coverage": {"conversations": len({n["conversa"] for n in ls}),
                     "sources": sorted({n["fonte_tipo"] for n in ls if n["fonte_tipo"]}),
                     "unreliable": int(unreliable)},
        "accesses": [],
    }


def portrait_markdown(r: dict, catalog: list[dict]) -> str:
    """The portrait in Markdown."""
    cat = _by_name(catalog)
    n = r["observed_level"]
    value = NO_EVIDENCE if n["value"] is None else str(n["value"])
    if n["answer_key_not_validated"]:
        value += f" {NOT_VALIDATED}"
    out = ["# O seu retrato de prática", "",
             f"Janela: de {r['window']['start']} a {r['window']['end']}.", "",
             f"**Nível observado:** {value}; amostra {_label('sample_status', n['sample_status'])} (regra {n['rule_version']}).", "",
             "## Comportamentos", ""]
    for b in r["behaviors"]:
        comp = cat.get(b["behavior"], {})
        line = (f"- **{comp.get('title_pt', b['behavior'])}**{_mark(comp) if comp else ''}: praticou "
                 f"{b['practiced']}, oportunidade {b['missed']}, em {b['triggered_conversations']} conversas")
        if b.get("rate") is not None:
            line += f"; taxa {b['rate']:.0%}"
        if b["guided"]:
            line += f"; {b['guided']} conduzidas pelo BEP, à parte"
        out.append(line + ".")
        for o in b["misses"]:
            text = clause(comp, o["clause_id"]) if comp else None
            out.append(f"  - {o['day']}, evento {o['ref']}: {text or point(o['clause_id'])}")
    out += ["", "## Dimensões", ""]
    for d, v in r["dimensions"].items():
        out.append(f"- {_label('dimension', d)}: " +("sem ocorrência" if v["rate"] is None else f"taxa {v['rate']:.0%}"))
    c = r["coverage"]
    out += ["", f"Cobertura: {c['conversations']} conversas; fontes: {', '.join(c['sources']) or 'nenhuma'}; "
                  f"{c['unreliable']} não confiáveis, fora."]
    return "\n".join(out) + "\n"


def inside_git(path) -> bool:
    """Whether the path is inside a repository: some folder above it (or itself) has `.git`, folder or
    file (a worktree's `.git` is a file)."""
    p = Path(path).resolve()
    return any((d / ".git").exists() for d in (p, *p.parents))


def write(text: str, path) -> Path:
    """Saves the report in UTF-8 with LF, only outside git (ValueError inside)."""
    path = Path(path)
    if inside_git(path):
        raise ValueError("o relatório não se grava dentro de um repositório git; escolha uma pasta fora")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))
    return path

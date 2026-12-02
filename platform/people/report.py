"""The per-conversation report and a person's portrait (M26, front 1c; FORMAT.md, `person-portrait/1`), in Markdown,
saved outside git.

- **Nothing from the conversation:** no excerpt, no name, no `person_id`, no `conversation_id`. The conversation appears by
  the number the caller gives; the evidence, by the event `ref`. The text that appears is the catalog's: the failure
  mode clause, read from `BEHAVIOR.md` by `clause_id`.
- **The words:** "practiced" and "opportunity"; never the word for failure, nor the name of the catalog section the
  clause comes from (the report says "the catalog point"). Every fixed word comes from texts/<language> (`report.*`).
- **In calibration:** the behavior shows the counts with the label "in calibration: decides nothing", with no rate. A
  `measured` with `answer_key: not_validated` carries "(answer key not validated)" (E5 of 7a).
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
import texts

PORTRAIT_SCHEMA = "person-portrait/1"
WINDOW_DAYS = 90  # the portrait's window, in days up to `as_of`
CALIBRATING = texts.text("report.calibrating")
NOT_VALIDATED = texts.text("report.not_validated")
VERDICT_WORD = {"true": texts.text("report.word.practiced"), "false": texts.text("report.word.missed"),
                "na": texts.text("report.word.na")}
_VERDICT = {"practiced": "true", "missed": "false", "na": "na"}  # the table's verdicts, in the report's terms


def _label(group: str, value) -> str:
    """The portrait's word for a stored value (the dimension), from texts/<language>; an unknown value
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
    """The text of item `n` of the `clause_id` section (`failure-modes:1`, from the `**Failure modes:**` label) in the behavior's citable text, without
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
    """What the person reads when the clause is not found: "catalog point N", never the raw `clause_id` (C6)."""
    n = str(clause_id or "").rsplit(":", 1)[-1]
    return texts.text("report.point_n", n=int(n)) if n.isdigit() else texts.text("report.point_any")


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
    out = [texts.section("report_headings")["conversation"].format(number=int(number)), ""]
    if conversation:
        out += [texts.text("report.conversation_line", day=conversation.get("day"),
                           surface=conversation.get("surface"), status=conversation.get("status")), ""]
    obs = sorted((l for l in rows if l.get("type") == "occurrence" and l.get("confirmed")),
                 key=lambda l: (l["behavior"], l["n"]))
    if not obs:
        out.append(texts.text("report.no_confirmed_occurrence"))
    for o in obs:
        comp = cat.get(o["behavior"])
        title = comp.get("title_pt", o["behavior"]) if comp else o["behavior"]
        line = f"- **{title}**{_mark(comp) if comp else ''}: {VERDICT_WORD[o['verdict']]}"
        if o["verdict"] == "false" and comp:
            text = clause(comp, o.get("clause_id"))
            line += (" (" + texts.text("report.catalog_point", text=text.rstrip(".")) + ")" if text
                     else f" ({point(o.get('clause_id'))})")
        if o["verdict"] == "na" and o.get("na_reason"):
            line += f" ({o['na_reason']})"
        out.append(line + ". " + texts.text("report.evidence", ref=o["ref"]))
    return "\n".join(out) + "\n"


def _normalize(l: dict) -> dict:
    """A `person_behavior_observation` row in the portrait's format."""
    return {"conversation": l["conversation_id"], "behavior": l["behavior"], "day": str(l["day"])[:10],
            "verdict": _VERDICT.get(str(l.get("verdict"))), "clause_id": l.get("clause_id"),
            "ref": l.get("event_ref"), "surface": l.get("surface"), "source_type": l.get("source_type")}


def portrait(rows: list[dict], catalog: list[dict], as_of: str, unreliable: int = 0) -> dict:
    """The `person-portrait/1` of a person, from her `person_behavior_observation` rows in the 90-day window up to
    `as_of`."""
    end = date.fromisoformat(as_of)
    start = end - timedelta(days=WINDOW_DAYS)
    ls = [n for n in map(_normalize, rows) if start.isoformat() <= n["day"] <= as_of]
    behaviors, dimensions = [], {}
    for c in catalog:
        own = [n for n in ls if n["behavior"] == c["name"]]
        judged = [n for n in own if n["verdict"] in ("true", "false")]
        practiced = sum(1 for n in judged if n["verdict"] == "true")
        item = {"behavior": c["name"], "dimension": c["dimension"], "measurement_status": c["status"],
                "triggered_conversations": len({n["conversation"] for n in judged}), "practiced": practiced,
                "missed": len(judged) - practiced,
                "misses": [{"clause_id": n["clause_id"], "day": n["day"], "surface": n["surface"],
                            "ref": n["ref"]} for n in judged if n["verdict"] == "false"]}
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
        "behaviors": behaviors,
        "dimensions": {d: {"rate": round(p / t, 3) if t else None} for d, (p, t) in sorted(dimensions.items())},
        "coverage": {"conversations": len({n["conversation"] for n in ls}),
                     "sources": sorted({n["source_type"] for n in ls if n["source_type"]}),
                     "unreliable": int(unreliable)},
        "accesses": [],
    }


def portrait_markdown(r: dict, catalog: list[dict]) -> str:
    """The portrait in Markdown."""
    cat = _by_name(catalog)
    out = [texts.text("report.portrait_heading"), "",
           texts.text("report.window", start=r["window"]["start"], end=r["window"]["end"]), "",
           texts.section("report_headings")["behaviors"], ""]
    for b in r["behaviors"]:
        comp = cat.get(b["behavior"], {})
        line = (f"- **{comp.get('title_pt', b['behavior'])}**{_mark(comp) if comp else ''}: "
                + texts.text("report.behavior_counts", practiced=b["practiced"], missed=b["missed"],
                             conversations=b["triggered_conversations"]))
        if b.get("rate") is not None:
            line += "; " + texts.text("report.rate", rate=f"{b['rate']:.0%}")
        out.append(line + ".")
        for o in b["misses"]:
            text = clause(comp, o["clause_id"]) if comp else None
            out.append("  - " + texts.text("report.miss", day=o["day"], ref=o["ref"],
                                           text=text or point(o["clause_id"])))
    out += ["", texts.section("report_headings")["dimensions"], ""]
    for d, v in r["dimensions"].items():
        out.append(f"- {_label('dimension', d)}: " + (texts.text("report.no_occurrence") if v["rate"] is None
                                                      else texts.text("report.rate", rate=f"{v['rate']:.0%}")))
    c = r["coverage"]
    out += ["", texts.text("report.coverage", conversations=c["conversations"],
                           sources=", ".join(c["sources"]) or texts.text("report.no_source"),
                           unreliable=c["unreliable"])]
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
        raise ValueError("the report is not written inside a git repository; choose a folder outside")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))
    return path

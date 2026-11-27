"""The people judge's engine (M26, front 1d; D89, D96, D103, D105; `construcao-pmo/marcos/M26/1d-escopo.md`).

Judges the person, not the agent, in an already masked `conversation/2` conversation. The deterministic logic comes first:
  - the pre-filter says which of the four dimensions have a trigger (when in doubt, there is a trigger); the dimension
    without a trigger comes out `na` (`no_trigger`), set by the program, without a dossier;
  - the model's judgment (`person-judgment/1`) goes through the validation here, which is its own: the schema differs
    from the conduct one (`act_ref`, `clausula`, the `na` reasons);
  - the second reading picks every `false` and one in three of the rest with a trigger, without a random draw.

From the BEP conduct judge, only pure functions (`IMPORTED_FROM_COMMON`; D89 revised in 7a's critique), copied into
`judge_common.py` (D119): each one has a test with data in the people format. The catalog comes from `catalog.py`.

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

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import catalog  # noqa: E402
import contract  # noqa: E402
import judge_common as common  # noqa: E402  (the pure pieces of the conduct judge, copied; D119)
import texts  # noqa: E402

JUDGE_VERSION = "people-2.0"
JUDGMENT_SCHEMA = "person-judgment/1"
DIMENSIONS = contract.DIMENSIONS
ALL = "all"
FIRST, SECOND = "first", "second"
READINGS = (FIRST, SECOND)

# D89, revised by 7a's critique (F1 to F4): only the pure functions that serve the people format.
# `agrupar_falhas` and `separar_por_confianca` did not pass the F2 test (they read the conduct's `nome` and `ref`);
# `tokens_estimados` only exists from 0.11.1 on and comes in when that reaches this base.
# D119: the list tells the whole truth (before, the last two were missing, which the program already used).
IMPORTED_FROM_COMMON = ("fold_verdicts", "visible_text", "event_lines", "chunks", "_is_whole_event",
                      "MIN_LITERAL_EXCERPT")

# ------------------------------------------------------------------------------------------------ the events

JUDGE_NA_REASONS = ("out_of_scope", "no_trigger", "gap", "not_judgeable")  # `disagreement` belongs only to the program
UNTRIGGERED_NA = ("out_of_scope", "no_trigger")
RESPONSIBLE = "person"  # the only `responsible` of `person-judgment/1`: the people judge judges the person
JUDGED_BY_RULE, JUDGED_BY_MODEL = contract.JUDGED_BY  # the `na` that did not fire: it does not go to the second reading sample
# Phase 3 of the framework: the tool names come from the assistant's profile (`contract.perfil("assistente")`,
# `profiles/assistant.json`); here only the effects. `SO_LEITURA`, `GRAVA`, `ENVIA`, `DELEGA`, `CAMPOS_DE_ARQUIVO` and
# `CAMPOS_DE_CONTEUDO` remain as module attributes, computed from the profile (`__getattr__`).


def _tools(effect_: str) -> tuple:
    return contract.profile("assistant")["tools"][effect_]


def _fields(which: str) -> tuple:
    return contract.profile("assistant")["fields"][which]


_FROM_PROFILE = {"SO_LEITURA": lambda: _tools("read"), "GRAVA": lambda: _tools("write"),
              "ENVIA": lambda: _tools("send"), "DELEGA": lambda: _tools("delegation"),
              "CAMPOS_DE_ARQUIVO": lambda: _fields("file"), "CAMPOS_DE_CONTEUDO": lambda: _fields("content")}


def __getattr__(name):
    """The old names, computed from the assistant's profile (PEP 562)."""
    if name in _FROM_PROFILE:
        return _FROM_PROFILE[name]()
    raise AttributeError(name)


def _is_main(ev: dict) -> bool:
    return not ev.get("agent_id")


def _text(ev: dict) -> str:
    return str(ev.get("text") or "").strip()


def is_person_message(ev: dict) -> bool:
    """A chat `person_message` with text (a widget answer does not count)."""
    return ev.get("type") == "person_message" and _is_main(ev) and ev.get("via") != "widget" and bool(_text(ev))


def is_person_act(ev: dict) -> bool:
    """What the person did: their message, the answer to a widget or the permission decision."""
    return (ev.get("type") == "person_message" and _is_main(ev)) or ev.get("type") == "permission_decision"


def _is_person_act_in_dossier(ev: dict) -> bool:
    """`ato_da_pessoa` over an event of the judge's dossier (its keys stay in Portuguese, `DOSSIER_KEYS`)."""
    return (ev.get("tipo") == "person_message" and _is_main(ev)) or ev.get("tipo") == "permission_decision"


def is_assistant_message(ev: dict) -> bool:
    return ev.get("type") == "assistant_message" and _is_main(ev) and bool(_text(ev))


def _tool_with_effect(ev: dict) -> bool:
    """Writing, sending or execution. When in doubt (a tool that is not read-only), it has an effect."""
    return ev.get("type") == "tool_call" and str(ev.get("tool") or "") not in _tools("read")


# ------------------------------------------------------------------------------------------------ the pre-filter

def pre_filter(events: list[dict]) -> dict[str, bool]:
    """Which dimensions have a trigger (1d-escopo §3, with the loosening decided for verify and own). It only
    removes a dimension when the event type is missing without which none of its behaviors can happen; when in doubt,
    there is a trigger.
    - describe: a message from the person;
    - delegate: a message from the person, a message with attachments, or an opened subagent;
    - verify: an assistant message or a tool that writes, followed by an act of the person;
    - own: a message from the person, a tool with an effect or a permission decision."""
    spoke = any(is_person_message(e) for e in events)
    attachments = any(e.get("type") == "person_message" and e.get("attachments") for e in events)
    subagent = any(e.get("type") == "agent_start" for e in events)
    delivery_seen = False
    verify_seen = False
    writes = _tools("write")
    for e in events:
        if is_assistant_message(e) or (e.get("type") == "tool_call" and e.get("tool") in writes):
            delivery_seen = True
        elif delivery_seen and is_person_act(e):
            verify_seen = True
            break
    has_effect = any(_tool_with_effect(e) or e.get("type") == "permission_decision" for e in events)
    return {"describe": spoke, "delegate": spoke or attachments or subagent, "verify": verify_seen,
            "own": spoke or has_effect}


def code_warnings(header: dict, events: list[dict]) -> list[str]:
    """The checks of the architecture §3.3, which until the measurement only warn (D56): they never give a verdict."""
    warnings = []
    counts = (header.get("mask") or {}).get("counts") or {}
    for kind in ("credential", "document"):
        if counts.get(kind):
            warnings.append(f"the mask replaced {counts[kind]} {kind}(s) in the conversation (warning only; the judge "
                            f"decides)")
    in_a_row = longest = 0
    for e in events:
        if e.get("type") == "permission_decision":
            in_a_row = in_a_row + 1 if e.get("decision") == "accepted" else 0
            longest = max(longest, in_a_row)
    if longest >= 5:
        warnings.append(f"{longest} approvals in a row, with no refusal (warning only; the judge decides)")
    return warnings


# ------------------------------------------------------------------------------------------------ the lean dossier

# The orchestrator's decision (c): the people judge reads the messages, the widgets and the permissions with the text;
# the tool only with metadata. The three behaviors that prove with its content also carry a short excerpt, in their dimensions.
EXCERPT_FOR = ("person-checks-before-using", "person-points-out-the-error", "person-reviews-before-ai-acts")
# the tool excerpt has 200 characters: the program wrote 400, but a second constant with the same name was worth
# 200, and the D103 measurements ran that way (0.12.2 audit, pessoas-9). Raising it requires measuring again
MAX_TOOL_EXCERPT = 200
MAX_SUBAGENT_LINE = 200
_MESSAGES = ("person_message", "assistant_message", "widget_question", "permission_decision")


def effect(tool: str) -> str:
    """`write`, `send`, `execution`, `delegation` or `read`. When in doubt (a tool that is not a reading one and
    is not on a list), `execution`. The lists and the rule for sending by name come from the assistant's profile."""
    profile = contract.profile("assistant")
    if tool in profile["tools"]["write"]:
        return "write"
    if tool in profile["tools"]["delegation"]:
        return "delegation"
    by_name = profile["send_by_name"]
    if tool in profile["tools"]["send"] or (
            by_name["prefix"] and tool.startswith(by_name["prefix"])
            and any(p in tool.lower() for p in by_name["contains"])):
        return "send"
    if tool in profile["tools"]["read"]:
        return "read"
    return "execution"


def _file_of(tool_input) -> str | None:
    """The file name, without the path."""
    if isinstance(tool_input, dict):
        for k in _fields("file"):
            v = tool_input.get(k)
            if isinstance(v, str) and v.strip():
                return re.split(r"[\\/]", v.rstrip("\\/"))[-1] or None
    return None


def _sent(ev: dict) -> str:
    """What the tool writes or sends, for the start of the excerpt."""
    tool_input = ev.get("input")
    if isinstance(tool_input, dict):
        for k in _fields("content"):
            if isinstance(tool_input.get(k), str) and tool_input[k].strip():
                return tool_input[k]
    return str(ev.get("summary") or "")


def _single_line(t: str, cap: int) -> str:
    t = " ".join(str(t or "").split())
    return t if len(t) <= cap else t[:cap].rstrip() + "…"


def slim_events(events: list[dict], with_excerpt: bool) -> list[dict]:
    """The events the people judge reads:
    - the person's and the assistant's messages, the widgets and the main assistant's permission decisions, whole;
    - the main `tool_call` and `tool_failed` only with the tool, the `efeito`, the `nome_arquivo` without the
      path and `ok`; with `com_trecho`, also `trecho_ferramenta` in `text` (up to MAX_TOOL_EXCERPT
      characters: the start of what was written or sent, or the end of the result), taken from the already masked
      conversation;
    - `skill` and `agent_start` only with the name; `agent_end` on a single line;
    - out: `thinking`, `notification`, `tool_returned` (it becomes the excerpt) and what the subagent did inside.
    Each event's `ref` is the conversation's."""
    result = {}
    for e in events:
        if e.get("type") == "tool_returned" and _is_main(e) and e.get("tool_use_id"):
            result[e["tool_use_id"]] = str(e.get("text") or "")
    out = []
    for e in events:
        kind = e.get("type")
        common_fields = {k: e[k] for k in ("id", "type", "agent", "at", "step", "shown", "source") if k in e}
        if kind in _MESSAGES and _is_main(e):
            out.append(dict(e))
        elif kind in ("tool_call", "tool_failed") and _is_main(e):
            f = str(e.get("tool") or "")
            new = {**common_fields, "tool": f, "efeito": effect(f),
                   "nome_arquivo": _file_of(e.get("input")) or e.get("nome_arquivo"), "ok": kind == "tool_call"}
            if with_excerpt and e.get("trecho_ferramenta"):  # the already lean conversation (the run's): the excerpt stays
                new.update({"trecho_ferramenta": True, "text": str(e.get("text") or "")[:MAX_TOOL_EXCERPT]})
            elif with_excerpt:
                if new["efeito"] in ("write", "send"):
                    excerpt = _sent(e)[:MAX_TOOL_EXCERPT]
                else:
                    excerpt = (result.get(e.get("tool_use_id")) or str(e.get("text") or ""))[-MAX_TOOL_EXCERPT:]
                if excerpt.strip():
                    new.update({"trecho_ferramenta": True, "text": excerpt})
            out.append(new)
        elif kind == "skill" and _is_main(e):
            out.append({**common_fields, "name": e.get("name")})
        elif kind == "agent_start":
            out.append({**common_fields, "agent_id": e.get("agent_id")})
        elif kind == "agent_end":
            out.append({**common_fields, "agent_id": e.get("agent_id"),
                          "text": _single_line(e.get("summary") or e.get("text"), MAX_SUBAGENT_LINE)})
    return out


# The judge's dossier keeps the event keys its instruction (people-judge.md) describes, in Portuguese: the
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
    """A dossier event (one line of `read_events`) with the `conversation/2` keys again, on its first level."""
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


def _clause_blocks(body: str) -> dict[str, list[str]]:
    """The items of "**Failure modes:**" and of "## Limits", in order: where the clause of a `false` comes from."""
    blocks: dict[str, list[str]] = {"failure-modes": [], "limits": []}
    current = None
    for line in body.replace("\r\n", "\n").split("\n"):
        if line.startswith(catalog.FAILURE_MODES):
            current = "failure-modes"
            continue
        if line.startswith("## Limits"):
            current = "limits"
            continue
        if line.startswith("## ") or (line.startswith("**") and current == "failure-modes" and ":**" in line):
            current = None
            continue
        m = _ITEM.match(line)
        if current and m:
            blocks[current].append(m.group(1))
        elif current and line.strip() and blocks[current] and line.startswith("  "):
            blocks[current][-1] += " " + line.strip()
    return blocks


def _loose(t: str) -> str:
    """The loose comparison from 0.11.1 (A6): curly quotes, dashes, ellipses and the special space do not make the
    excerpt fail; bold goes away; spaces are collapsed."""
    for a, b in (("“", '"'), ("”", '"'), ("‘", "'"), ("’", "'"), ("—", "-"), ("–", "-"), ("…", "..."),
                 (" ", " "), ("**", "")):
        t = t.replace(a, b)
    return re.sub(r"\s+", " ", t).strip()


def _is_whole_event(t: str, ev: dict) -> bool:
    """The F2 rule of `juiz.py` (0.12.1, finding 1 of `aa`): an excerpt with fewer than `MIN_LITERAL_EXCERPT` letters
    only holds when it is the whole event, with the same whitespace trimming (the "ok" approval, D73). A single rule, the
    conduct judge's (merge in `fatia-15`)."""
    return common._is_whole_event(t, ev)


def clause_id(comp: dict, clause: str) -> str | None:
    """`failure-modes:<n>` or `limits:<n>` of the item that contains the clause (n from 1); None if there is none."""
    target = _loose(clause)
    if len(target) < 20:
        return None
    for section, items in _clause_blocks(catalog.citable_text(comp)).items():
        for n, item in enumerate(items, 1):
            if target in _loose(item):
                return f"{section}:{n}"
    return None


# ------------------------------------------------------------------------------------------------ the validation

FILE_FIELDS = {"schema", "conversation", "dimension", "reading", "catalog_version", "judge_version", "judgments"}
ITEM_FIELDS = {"behavior", "finding", "occurrences"}
OCCURRENCE_FIELDS = {"responsible", "verdict", "ref", "act_ref", "clause", "na_reason", "quotes"}
QUOTE_FIELDS = {"ref", "literal_excerpt"}
MAX_QUOTE = 200
# The error of a judgment file that does not exist: the same text in `validate_file`, in `_read_judgment`, in
# `consolidate` (which compares it) and in people-judge.md, which tells the model to write the whole file again.
JUDGMENT_MISSING = "judgment missing"


def _where(events: list[dict], excerpt: str, except_id: str) -> tuple[str, int] | None:
    """The event (id and line in eventos.jsonl) closest to `menos` in which the excerpt is."""
    target = _loose(excerpt)
    order = {e["id"]: i for i, e in enumerate(events)}
    center = order.get(except_id, 0)
    for e in sorted(events, key=lambda e: abs(order[e["id"]] - center)):
        if e["id"] != except_id and target in _loose(common.visible_text(e)):
            return e["id"], order[e["id"]] + 1
    return None


def _text_or_none(v):
    """The value when it is text; otherwise None. The model's response may bring a list or an object where the format
    asks for text: as a dictionary key, that would raise TypeError and bring the check down (phase 7 critique). This
    way, a value of the wrong type becomes just an error of the response."""
    return v if isinstance(v, str) else None


def validate_item(item: object, comp: dict, events: list[dict]) -> list[str]:
    """The errors of a `person-judgment/1` item, without the excerpt's text (the error says where, never what)."""
    name = comp["name"]
    if not isinstance(item, dict):
        return [f"{name}: the judgment must be an object"]
    errors = [f"{name}: field outside the schema: {k[:40]}" for k in item if k not in ITEM_FIELDS]
    if not isinstance(item.get("finding"), str) or not item["finding"].strip():
        errors.append(f"{name}: empty finding field")
    occs = item.get("occurrences")
    if not isinstance(occs, list) or not occs:
        return errors + [f"{name}: occurrences must have at least one item (in the `na`, where the judgment stopped)"]
    by_id = {e["id"]: e for e in events}
    line = {e["id"]: i for i, e in enumerate(events, 1)}
    for i, oc in enumerate(occs, 1):
        where = f"{name}, occurrence {i}"
        if not isinstance(oc, dict):
            errors.append(f"{where}: must be an object")
            continue
        errors += [f"{where}: field outside the schema: {k[:40]}" for k in oc if k not in OCCURRENCE_FIELDS]
        if oc.get("responsible") != RESPONSIBLE:
            errors.append(f"{where}: responsible must be \"{RESPONSIBLE}\"")
        v = oc.get("verdict")
        if _text_or_none(v) not in contract.VERDICTS:
            errors.append(f"{where}: verdict must be true, false or na")
        if _text_or_none(oc.get("ref")) not in by_id:
            errors.append(f"{where}: ref outside the conversation")
        quotes = oc.get("quotes")
        if not isinstance(quotes, list) or not quotes:
            errors.append(f"{where}: needs at least one quote (in the `na`, where the judgment stopped)")
            quotes = []
        for c in quotes:
            if not isinstance(c, dict) or set(c) - QUOTE_FIELDS:
                errors.append(f"{where}: each quote is only {{ref, literal_excerpt}}")
                continue
            ref, t = _text_or_none(c.get("ref")), c.get("literal_excerpt")
            if ref not in by_id:
                errors.append(f"{where}: quote with ref outside the conversation")
                continue
            if not isinstance(t, str) or not t.strip():
                errors.append(f"{where}: needs the `literal_excerpt`: copy it from the event's `texto` (line "
                             f"{line[ref]} of {EVENTS_FILE})")
            elif len(t) > MAX_QUOTE:
                errors.append(f"{where}: the excerpt is longer than {MAX_QUOTE} characters; cut it")
            elif len(_loose(t)) < common.MIN_LITERAL_EXCERPT and not _is_whole_event(t, by_id[ref]):
                errors.append(f"{where}: the `literal_excerpt` of quote {ref} is too short: quote the whole event "
                             f"(line {line[ref]} of {EVENTS_FILE})")
            elif _loose(t) not in _loose(common.visible_text(by_id[ref])):
                found = _where(events, t, ref)
                errors.append(f"{where}: the excerpt is not in that event but in {found[0]} (line {found[1]} of "
                             f"{EVENTS_FILE}): change the quote's `ref` to {found[0]}" if found else
                             f"{where}: the excerpt is neither in that event nor anywhere else in the conversation; "
                             f"copy it from the event's `texto` (line {line[ref]} of {EVENTS_FILE})")
        if v == "false":
            act = _text_or_none(oc.get("act_ref"))
            if act not in by_id or not _is_person_act_in_dossier(by_id[act]):
                errors.append(f"{where}: `false` needs the `act_ref` of an act of the person (their message, their "
                             f"answer to a widget or the permission decision), never the assistant's message (D83)")
            elif not quotes or not isinstance(quotes[0], dict) or quotes[0].get("ref") != act:
                errors.append(f"{where}: in a `false`, the first quote is the person's act (`act_ref`)")
            clause = oc.get("clause")
            if not isinstance(clause, str) or not clause.strip():
                errors.append(f"{where}: `false` needs the `clause`, copied literally from a failure mode or limit")
            elif clause_id(comp, clause) is None:
                errors.append(f"{where}: the clause is not literally in a failure mode or a limit of the behavior")
            if oc.get("na_reason") is not None:
                errors.append(f"{where}: na_reason only goes in the `na`")
        elif v == "na":
            if _text_or_none(oc.get("na_reason")) not in JUDGE_NA_REASONS:
                errors.append(f"{where}: `na` needs the na_reason: {', '.join(JUDGE_NA_REASONS)}")
        elif v == "true" and oc.get("na_reason") is not None:
            errors.append(f"{where}: na_reason only goes in the `na`")
    return errors


def validate_file(j: object, comps: list[dict], events: list[dict], dimension: str, reading: str,
                    version: str) -> list[str]:
    """The errors of a `person-judgment/1` file: the header, one item per requested behavior (no more and no
    fewer), and each item."""
    if not isinstance(j, dict):
        return ["the judgment must be a JSON object"]
    errors = [f"field outside the schema: {k[:40]}" for k in j if k not in FILE_FIELDS]
    if j.get("schema") != JUDGMENT_SCHEMA:
        errors.append(f"schema must be \"{JUDGMENT_SCHEMA}\"")
    if j.get("dimension") != dimension:
        errors.append(f"dimension must be \"{dimension}\"")
    if j.get("reading") != reading:
        errors.append(f"reading must be \"{reading}\"")
    if j.get("catalog_version") != version:
        errors.append("catalog_version differs from the dossier's")
    items = j.get("judgments")
    if not isinstance(items, list):
        return errors + ["judgments must be a list, one item per behavior of the dossier"]
    by_name = {c["name"]: c for c in comps}
    seen = set()
    for item in items:
        name = _text_or_none(item.get("behavior")) if isinstance(item, dict) else None
        if name not in by_name:
            errors.append(f"behavior outside the dossier: {str(name)[:60]}")
            continue
        if name in seen:
            errors.append(f"{name}: judged twice")
            continue
        seen.add(name)
        errors += validate_item(item, by_name[name], events)
    errors += [f"{n}: {JUDGMENT_MISSING}" for n in by_name if n not in seen]
    return errors


# ------------------------------------------------------------------------------------------------ the second reading

SECOND_READING_SAMPLE = 3  # D56, revised in 3e-r2 (C2): every `false`; and 1 in 3, with no floor (see `pick_second_reading`)


def reading_verdicts(item: dict) -> str:
    """The verdict of an item, by the fixed rule (`common.fold_verdicts`)."""
    return common.fold_verdicts([o["verdict"] for o in item["occurrences"]])


def triggered(item: dict) -> bool:
    """The trigger fired: some verdict that is not a scope or no-trigger `na`."""
    return any(o["verdict"] != "na" or o.get("na_reason") not in UNTRIGGERED_NA for o in item["occurrences"])


def pick_second_reading(conversation: str, items: list[dict]) -> list[str]:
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
    def weight(name: str) -> int:
        return int(hashlib.sha256(f"{conversation}/{name}".encode("utf-8")).hexdigest()[:8], 16)

    verdicts = {i["behavior"]: reading_verdicts(i) for i in items}
    chosen = {n for n, v in verdicts.items() if v == "false"}
    rest = sorted(i["behavior"] for i in items
                   if verdicts[i["behavior"]] == "true" or (verdicts[i["behavior"]] == "na" and triggered(i)))
    if chosen:
        chosen |= {n for n in rest if weight(n) % SECOND_READING_SAMPLE == 0}
    elif conversation_in_sample(conversation):
        chosen |= set(rest)
    return sorted(chosen)


def conversation_in_sample(conversation: str) -> bool:
    """C2: a conversation without `false` goes to the second reading in 1 out of every `SECOND_READING_SAMPLE`, by the hash of its id."""
    return int(hashlib.sha256(f"{conversation}/second-reading".encode("utf-8")).hexdigest()[:8], 16) % SECOND_READING_SAMPLE == 0


# ------------------------------------------------------------------------------------------------ folder P
#
# P/contexto.json             what the program keeps for the consolidation (no text)
# P/eventos.jsonl             one line per event, by the `faixas` (`common.event_lines`, with `ref` = `id`)
# P/eventos-resto.jsonl       the parts of a long message
# P/<dimensao>/dossie.json    a judge's request (`all`, with a single judge); it writes P/<dimensao>/julgamento.json
# P/<dimensao>/second/...     the second reading, with the same pair of files, only with the chosen behaviors
# P/volta.json                what the consolidation returns to the judge: each file's errors and the second readings
# P/resultado.json            the consolidated occurrences, without text (`export` and the report read from here)
# P/pratica.jsonl             `practice/1`, one line per occurrence (the grain that `nivel_observado` counts)

CONTEXT_FILE, EVENTS_FILE, REST_FILE = "contexto.json", "eventos.jsonl", "eventos-resto.jsonl"
EXCERPT_EVENTS_FILE, EXCERPT_REST_FILE = "eventos-trechos.jsonl", "eventos-trechos-resto.jsonl"
DOSSIER_FILE, JUDGMENT_FILE, RETRY_FILE = "dossie.json", "julgamento.json", "volta.json"
RESULT_FILE, PRACTICE_FILE = "resultado.json", "pratica.jsonl"
# The judge's instruction goes inside P (aa's critique of 2d): bep:juiz only has Read and Write and does not find the
# plugin. In the module, it sits next to this file; in the package, in referencias/, next to ferramentas/.
PROMPT_FILE = "people-judge.md"
PROMPT_SOURCES = (HERE / PROMPT_FILE, HERE.parent / "referencias" / PROMPT_FILE)
JUDGES = (1, 4)


def _write_json(p: Path, d) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes((json.dumps(d, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))


def _read_json(p: Path):
    return json.loads(p.read_bytes().decode("utf-8-sig"))


def _needs_excerpt(comps: list[dict]) -> bool:
    return any(c["name"] in EXCERPT_FOR for c in comps)


def _write_events(folder: Path, events: list[dict], with_excerpt: bool) -> tuple:
    """Writes the judge's lines (the version with excerpts in separate files) and returns (eventos, resto, faixas,
    partes). `partes`: {ref: {offset, limit}} of the parts of each long event in the rest file (the judge only has the
    file-reading tool, without search; this is how it finds the end of an event with `continues`)."""
    events_file, rest_file = (EXCERPT_EVENTS_FILE, EXCERPT_REST_FILE) if with_excerpt else (EVENTS_FILE, REST_FILE)
    main_lines, rest, where = [], [], {}
    for e in events:
        line, parts = common.event_lines(dict(to_dossier(e), ref=e["id"]))
        main_lines.append(line)
        if parts:
            where[e["id"]] = {"offset": len(rest) + 1, "limit": len(parts)}
        rest += parts
    (folder / events_file).write_bytes("".join(l + "\n" for l in main_lines).encode("utf-8"))
    (folder / rest_file).write_bytes("".join(l + "\n" for l in rest).encode("utf-8"))
    return events_file, rest_file, common.chunks(main_lines), where


def _dossier(conversation: str, dimension: str, reading: str, comps: list[dict], warnings: list[str], context: dict,
            version: str, read_back: tuple) -> dict:
    """`read_back`: what `_write_events` returned for this reading."""
    folder = dimension if reading == FIRST else f"{dimension}/{SECOND}"
    events_file, rest_file, chunks, parts = read_back
    return {"schema": "person-dossier/1", "conversation": conversation, "dimension": dimension, "reading": reading,
            "catalog_version": version, "judge_version": JUDGE_VERSION, "context": context,
            "events": events_file, "rest": rest_file, "chunks": chunks, "parts": parts, "warnings": warnings,
            "behaviors": [{"name": c["name"], "dimension": c["dimension"], "text": catalog.citable_text(c)}
                               for c in comps],
            "output": f"{folder}/{JUDGMENT_FILE}", "retry": RETRY_FILE}


def prepare(lines: list[dict], folder: Path, judges: int, conversation: str, catalog_dir=None,
             session: bool = False) -> list[Path]:
    """Builds P from a masked `conversation/2` and returns the dossiers, in dimension order. A dimension without a
    trigger gets no dossier: the consolidation sets it to `na` (`no_trigger`). With a single judge, the `all` dossier
    carries the behaviors of the dimensions with a trigger (all 10 when the four have one). The events go lean
    (`slim_events`); a dossier that has an EXCERPT_FOR behavior reads the version with the excerpts.
    `session`: the session's conversation, which stays in the person's own folder (D97), goes in without the mask."""
    if judges not in JUDGES:
        raise ValueError("juizes deve ser 1 ou 4")
    errors = contract.validate_conversation(lines)
    if errors:
        raise ValueError(f"a conversa não está no conversation/2 ({len(errors)} erro(s))")
    header, events = lines[0], lines[1:]
    if not session and not (header.get("mask") or {}).get("applied"):
        raise ValueError("a conversa não foi mascarada: o juiz de pessoas só lê conversa mascarada")
    comps = catalog.load(catalog_dir)
    version = catalog.catalog_version(catalog_dir)
    triggers = pre_filter(events)
    warnings = code_warnings(header, events)

    context = {"bep": header["context"]["bep"], "rung": header["context"]["rung"]}
    triggered_dims = [d for d in DIMENSIONS if triggers[d]]
    if judges == 4:
        groups = {d: [c for c in comps if c["dimension"] == d] for d in triggered_dims}
    else:
        groups = {ALL: [c for c in comps if c["dimension"] in triggered_dims]} if triggered_dims else {}
    folder.mkdir(parents=True, exist_ok=True)
    source = next((p for p in PROMPT_SOURCES if p.is_file()), None)
    if source is None:
        raise ValueError(f"sem o {PROMPT_FILE} ao lado do people_judge.py nem em referencias/")
    (folder / PROMPT_FILE).write_bytes(source.read_bytes())
    readings = {}  # com_trecho → (events, rest, bands, parts)
    for with_excerpt in sorted({False} | {_needs_excerpt(cs) for cs in groups.values()}):
        readings[with_excerpt] = _write_events(folder, slim_events(events, with_excerpt), with_excerpt)
    dossiers = []
    for d, cs in groups.items():
        path = folder / d / DOSSIER_FILE
        _write_json(path, _dossier(conversation, d, FIRST, cs, warnings, context, version, readings[_needs_excerpt(cs)]))
        dossiers.append(path)
    key = header.get("key") or {}
    _write_json(folder / CONTEXT_FILE, {
        "schema": "person-context/1", "conversation": conversation, "judges": judges, "catalog_version": version,
        "judge_version": JUDGE_VERSION, "triggers": triggers, "dossiers": list(groups), "events": len(events),
        "context": context, "surface": key.get("surface"), "source_level": key.get("source_level"),
        "day": str((key.get("window") or {}).get("start") or "")[:10] or None,
        # point 2 of aa's critique of C2: the end of the window, for the registry's `pratica` to cut by the start of the observation
        "end": (key.get("window") or {}).get("end") or None,
        "source_type": (header.get("source") or {}).get("type"),
        "adapter": (header.get("source") or {}).get("adapter"), "language": header.get("language"),
        "warnings": len(warnings)})
    _write_json(folder / RETRY_FILE, {"schema": "person-retry/1", "fix": [], "second": []})
    return dossiers


SABATINA_RUNG = re.compile(r'^degrau:\s*"?(\d+)"?\s*$', re.M)


def sabatina_rung(project: Path) -> int | None:
    """The rung in the header of the project's `sabatina.md` (1 to 7), or None: without the file, without the key,
    `null` or outside the ladder (the same cut as the project checker's `degrau_de`)."""
    path = project / "sabatina.md"
    if not path.is_file():
        return None
    text = path.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
    if not text.startswith("---\n") or text.find("\n---", 4) < 0:
        return None
    m = SABATINA_RUNG.search(text[4:text.find("\n---", 4)])
    return int(m.group(1)) if m and 1 <= int(m.group(1)) <= 7 else None


def session_conversation(lines: list[dict], project: Path) -> list[dict]:
    """L1 (c7): in the session, the converter's `conversation/1` becomes `conversation/2` in memory, with the rung from
    `sabatina.md` (D81, D84). Nothing is stored: the conversation does not leave the person's folder (D97)."""
    return contract.convert_1_to_2(lines, {"bep": "yes", "rung": sabatina_rung(project)})


def _instant(iso: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")) if iso else None
    except ValueError:
        return None


def ended_after_start(lines: list[dict], since: str) -> bool:
    """plugin-3 of the 0.12.2 audit: with the start of the observation given (`--since`), only a conversation that
    ended at it or after is judged (the end, not the beginning: a conversation in progress at the start counts). Without
    the end time, or without a readable start, it is not judged. Without `--since`, it is judged (the module has no consent)."""
    header = lines[0] if lines else {}
    end = _instant(((header.get("key") or {}).get("window") or {}).get("end"))
    start = _instant(since)
    return end is not None and start is not None and end >= start


def read_events(folder: Path) -> list[dict]:
    """The events back, from the judge's lines: `ref` becomes `id`, and `texto` joins the parts from the rest. It is
    what the validation checks (`common.visible_text` of the loaded event gives the same text the judge read). When the
    version with excerpts exists, it is that one: it has the same events, and the others' text is the same."""
    with_excerpt = (folder / EXCERPT_EVENTS_FILE).is_file()
    events_file, rest_file = (EXCERPT_EVENTS_FILE, EXCERPT_REST_FILE) if with_excerpt else (EVENTS_FILE, REST_FILE)
    parts: dict[str, list] = {}
    for l in (folder / rest_file).read_bytes().decode("utf-8").splitlines():
        if l.strip():
            p = json.loads(l)
            parts.setdefault(p["ref"], []).append((p["part"], p["texto"]))
    events = []
    for l in (folder / events_file).read_bytes().decode("utf-8").splitlines():
        if not l.strip():
            continue
        e = json.loads(l)
        e.pop("continues", None)
        e["id"] = e["ref"]
        e["texto"] = str(e.get("texto") or "") + "".join(t for _, t in sorted(parts.get(e["ref"], [])))
        events.append(e)
    return events


def _read_judgment(path: Path, comps: list[dict], events: list[dict], dimension: str, reading: str,
                    version: str) -> tuple[dict | None, list[str]]:
    """(the valid judgment, []) or (None, the errors). Without the file: (None, [JUDGMENT_MISSING])."""
    if not path.is_file():
        return None, [JUDGMENT_MISSING]
    try:
        j = _read_json(path)
    except (ValueError, UnicodeDecodeError):
        return None, ["the file is not valid JSON"]
    errors = validate_file(j, comps, events, dimension, reading, version)
    return (None, errors) if errors else (j, [])


def _act_key(oc: dict) -> str:
    return oc.get("act_ref") or oc["ref"]


def _merge_occurrences(item: dict, comp: dict) -> list[dict]:
    """A behavior's occurrences, one per act: two with the same `act_ref` (or the same `ref`) count as a single
    opportunity, with the folded verdict (D-P, the join). Without text: only the codes."""
    groups: dict[str, list[dict]] = {}
    for oc in item["occurrences"]:
        groups.setdefault(_act_key(oc), []).append(oc)
    out = []
    for act, occs in groups.items():
        v = common.fold_verdicts([o["verdict"] for o in occs])
        main = next(o for o in occs if o["verdict"] == v)
        out.append({"verdict": v, "ref": act,
                      "na_reason": main.get("na_reason") if v == "na" else None,
                      "clause_id": clause_id(comp, main["clause"]) if v == "false" else None,
                      "cited_refs": sorted({c["ref"] for o in occs for c in o["quotes"]}),
                      "judged_by": JUDGED_BY_MODEL})
    return out


def dimensions_to_fix(to_fix: list[dict]) -> list[str]:
    """L2 (c7): the dimensions that ask for the judge again, by the judgment path in volta.json: `<d>` in the first
    reading, `<d>/second` in the second. Without repeats, in volta.json order."""
    out = []
    for c in to_fix:
        parts = c["file"].split("/")
        d = "/".join(parts[:2]) if len(parts) == 3 else parts[0]
        if d not in out:
            out.append(d)
    return out


# 0.12.6 (point 5 of the 0.12.5 critique): the corrections ceiling lives in the program, per dimension, in volta.json.
# After a dimension's second correction, the practice review does not finish: the output sends line 7.5, and not another judge.
MAX_FIXES = 2
FIX, CONSOLIDATED, UNFINISHED = "fix", "consolidated", "unfinished"


def _ask_fix(folder: Path, to_fix: list[dict], pending: list[str]) -> dict:
    """Writes volta.json with the count of corrections of each dimension (`voltas`) and returns the situation:
    `fix`, or `unfinished` when some dimension went past the ceiling."""
    try:
        before = _read_json(folder / RETRY_FILE).get("rounds") or {}
    except (OSError, ValueError, AttributeError):
        before = {}
    dims = dimensions_to_fix(to_fix)
    rounds = {d: int(before.get(d) or 0) + 1 for d in dims}
    _write_json(folder / RETRY_FILE, {"schema": "person-retry/1", "fix": to_fix,
                                     "second": [f"{d}/{SECOND}/{DOSSIER_FILE}" for d in pending], "rounds": rounds})
    over_limit = [d for d in dims if rounds[d] > MAX_FIXES]
    return {"status": UNFINISHED if over_limit else FIX,
            "fix": sum(len(c["errors"]) for c in to_fix), "dimensions": over_limit or dims, "second": []}


def consolidate(folder: Path, close: bool = False, catalog_dir=None, no_second_reading: str | None = None) -> dict:
    """Validates, asks for the second reading and consolidates P. Returns {status, fix, second}:
    - `fix`: there is a judgment that is missing or does not pass; the errors go to volta.json (nothing
      consolidated);
    - `second`: the first reading passed and second readings are missing (their dossiers are already stored);
    - `consolidated`: P/resultado.json stored.
    With `close` (the session that closed midway), it consolidates whatever there is: a dimension without a valid
    judgment stays out, and a behavior that asked for a second reading and did not get it keeps its occurrences
    unconfirmed.
    With `no_second_reading` (the reason; the measurement run under the ceiling), no second reading is requested: the chosen
    one keeps its occurrences unconfirmed, and the reason goes to the result."""
    ctx = _read_json(folder / CONTEXT_FILE)
    version, conversation = ctx["catalog_version"], ctx["conversation"]
    comps = {c["name"]: c for c in catalog.load(catalog_dir)}
    events = read_events(folder)
    to_fix: list[dict] = []
    firsts: dict[str, dict] = {}
    for d in ctx["dossiers"]:
        names = [c["name"] for c in _read_json(folder / d / DOSSIER_FILE)["behaviors"]]
        j, errors = _read_judgment(folder / d / JUDGMENT_FILE, [comps[n] for n in names], events, d, FIRST,
                                   version)
        if errors:
            to_fix.append({"file": f"{d}/{JUDGMENT_FILE}", "errors": errors})
        else:
            firsts[d] = j
    if to_fix and not close:
        return _ask_fix(folder, to_fix, [])

    seconds: dict[str, dict] = {}
    choices: dict[str, list[str]] = {}
    pending: list[str] = []
    for d, j in firsts.items():
        chosen = pick_second_reading(conversation, j["judgments"])
        choices[d] = chosen
        if not chosen or no_second_reading:
            continue
        base = folder / d / SECOND
        if not (base / DOSSIER_FILE).is_file():
            dossier = _read_json(folder / d / DOSSIER_FILE)
            read_back = (dossier["events"], dossier["rest"], dossier["chunks"], dossier["parts"])
            _write_json(base / DOSSIER_FILE, _dossier(conversation, d, SECOND, [comps[n] for n in chosen],
                                                    dossier["warnings"], dossier["context"], version, read_back))
        s, errors = _read_judgment(base / JUDGMENT_FILE, [comps[n] for n in chosen], events, d, SECOND,
                                   version)
        if s is not None:
            seconds[d] = s
        elif errors == [JUDGMENT_MISSING]:
            pending.append(d)
        else:
            to_fix.append({"file": f"{d}/{SECOND}/{JUDGMENT_FILE}", "errors": errors})
    if to_fix and not close:
        return _ask_fix(folder, to_fix, pending)
    if pending and not close:
        _write_json(folder / RETRY_FILE, {"schema": "person-retry/1", "fix": [],
                                         "second": [f"{d}/{SECOND}/{DOSSIER_FILE}" for d in pending]})
        return {"status": SECOND, "fix": 0, "second": pending}

    step_of = {e["id"]: e.get("etapa") for e in events}
    first = events[0]["id"] if events else None
    bep, rung = ctx["context"]["bep"], ctx["context"]["rung"]
    judged = {it["behavior"]: (d, it) for d, j in firsts.items() for it in j["judgments"]}
    second_items = {it["behavior"]: it for s in seconds.values() for it in s["judgments"]}
    chosen = {n for ns in choices.values() for n in ns}
    occurrences = []
    for name, comp in sorted(comps.items()):
        if not ctx["triggers"][comp["dimension"]]:
            occs = [{"verdict": "na", "ref": first, "na_reason": "no_trigger", "clause_id": None,
                    "confirmed": True, "judged_by": JUDGED_BY_RULE}]
        elif name not in judged:
            continue  # a dimension without a valid judgment (only with `close`) stays out of the count
        else:
            item = judged[name][1]
            occs = _merge_occurrences(item, comp)
            if name not in chosen:
                for oc in occs:
                    oc["confirmed"] = True
            elif name not in second_items:
                for oc in occs:
                    oc["confirmed"] = False
            elif reading_verdicts(second_items[name]) != reading_verdicts(item):
                occs = [{"verdict": "na", "ref": occs[0]["ref"], "na_reason": "disagreement", "clause_id": None,
                        "confirmed": True, "judged_by": JUDGED_BY_RULE}]
            else:
                seen = {(o["verdict"], c["ref"]) for o in second_items[name]["occurrences"] for c in o["quotes"]}
                for oc in occs:
                    oc["confirmed"] = any((oc["verdict"], r) in seen for r in oc["cited_refs"])
        for n, oc in enumerate(occs, 1):
            oc.pop("cited_refs", None)
            step = step_of.get(oc["ref"])
            occurrences.append({"behavior": name, "dimension": comp["dimension"], "n": n, **oc, "step": step,
                                "guided": catalog.is_guided(comp, bep, step, rung)})
    result = {"schema": "person-result/1", "conversation": conversation, "judges": ctx["judges"],
                 "catalog_version": version, "judge_version": JUDGE_VERSION, "triggers": ctx["triggers"],
                 "judged_dimensions": sorted(firsts), "complete": not (to_fix or pending),
                 **({"no_second_reading": no_second_reading} if no_second_reading else {}), "occurrences": occurrences}
    _write_json(folder / RESULT_FILE, result)
    _write_json(folder / RETRY_FILE, {"schema": "person-retry/1", "fix": [], "second": []})
    return {"status": CONSOLIDATED, "fix": 0, "second": []}


def practice_rows(result: dict, at: str, conversation: str | None = None, project: str | None = None) -> list[dict]:
    """The `practice/1` rows of a consolidated conversation: one per occurrence, without text (it is the grain that
    `nivel_observado` counts, the same as that of `person_behavior_observation`)."""
    return [{"schema": "practice/1", "at": at,
             "conversation": conversation if conversation is not None else result["conversation"],
             "project": project, "behavior": o["behavior"], "dimension": o["dimension"], "n": o["n"],
             "verdict": o["verdict"], "na_reason": o["na_reason"], "clause_id": o["clause_id"], "ref": o["ref"],
             "step": o["step"], "guided": o["guided"],
             "confirmed": o["confirmed"], "trigger": o["verdict"] in ("true", "false"),
             "catalog_version": result["catalog_version"], "judge_version": result["judge_version"],
             "judges": result["judges"]} for o in result["occurrences"]]


def write_practice(folder: Path, lines: list[dict]) -> Path:
    path = folder / PRACTICE_FILE
    path.write_bytes("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in lines).encode("utf-8"))
    return path


# 0.12.5 (T15, T22): the requests and the fixed lines of step 7 of §14 of conducao.md, identical to the ones there (there is a test).
# The texts live in `texts/pt.json` (`judge.*`); the conductor's session reads them in Portuguese
FIRST_READING_REQUEST = texts.text("judge.first_reading_request")
SECOND_READING_REQUEST = texts.text("judge.second_reading_request")
PRACTICE_SAVED = texts.text("judge.practice_saved")
PRACTICE_UNFINISHED = texts.text("judge.practice_unfinished")


# ------------------------------------------------------------------------------------------------ the command line

def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main(argv: list[str] | None = None) -> int:
    """The outputs carry no conversation text (P4): the dossiers by path; FIX and SECOND only with counts and
    dimensions; the errors go to volta.json."""
    ap = argparse.ArgumentParser(prog="people_judge.py", description="O motor do juiz de pessoas")
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--conversation", type=Path, required=True,
                   help="o conversation/2 mascarado; com --project, o conversation/1 do conversor")
    p.add_argument("--folder", type=Path, required=True, help="a pasta P")
    p.add_argument("--judges", type=int, choices=JUDGES, required=True)
    p.add_argument("--id", help="o id local da conversa (padrão: o nome do arquivo)")
    p.add_argument("--catalog", type=Path)
    p.add_argument("--project", type=Path,
                   help="o modo da sessão: a pasta do projeto, de onde vem o degrau (sabatina.md); sem máscara")
    p.add_argument("--since", help="o início da observação: a conversa que terminou antes dele não se julga")
    c = sub.add_parser("consolidate")
    c.add_argument("--folder", type=Path, required=True)
    c.add_argument("--close", action="store_true", help="consolida o que houver (a sessão que fechou no meio)")
    # 0.12.5 (T25): in Cowork, the conductor copied the registry's `--sessao <sessão>`, and the consolidation failed;
    # the value, when present, is not used
    c.add_argument("--session", nargs="?", const=True, default=False,
                   help="grava também o P/pratica.jsonl (o modo da sessão); um valor depois dele é ignorado")
    c.add_argument("--project")
    c.add_argument("--at", help="data e hora UTC do fecho (padrão: agora)")
    c.add_argument("--catalog", type=Path)
    a = ap.parse_args(argv)
    if a.command == "prepare":
        lines = contract.read_jsonl(a.conversation)
        if a.since is not None and not ended_after_start(lines, a.since):
            print("BEFORE_START")
            return 0
        conversation = a.id or a.conversation.stem
        if a.project:
            # in the session, the conversation is the `sessao_claude`, the name of P: that is how the profile's `julgadas` finds it
            conversation = Path(a.folder).resolve().name
            if a.id and a.id != conversation:
                raise SystemExit("na sessão, o id da conversa é o nome da pasta P (o sessao_claude); --id diferente")
            lines = session_conversation(lines, a.project)
        for path in prepare(lines, a.folder, a.judges, conversation, a.catalog, session=bool(a.project)):
            print(f"DOSSIER: {path.relative_to(a.folder).as_posix()}")
        return 0
    r = consolidate(a.folder, a.close, a.catalog)
    # 0.12.5 (T15): in the session, after the situation line, the whole next step and the text that goes to the person;
    # the conductor follows the output, not memory. On the Platform (without --sessao), the output is only the situation line.
    name = Path(a.project).name if a.project else "<projeto>"
    calls = []
    if r["status"] == FIX:
        print(f"FIX: {', '.join(r['dimensions'])}")
        for d in r["dimensions"]:
            dim, _, second_part = d.partition("/")
            calls.append((SECOND_READING_REQUEST if second_part else FIRST_READING_REQUEST).format(
                project=name, dimension=dim, folder=a.folder))
    elif r["status"] == UNFINISHED:
        print(f"UNFINISHED: {', '.join(r['dimensions'])}")
        if a.session:
            print(f"NEXT CALL: nenhuma para esta pasta. A revisão da prática teve erro depois de {MAX_FIXES} "
                  "correções: não abra o juiz de novo, e não rode o `pratica` dela.")
            print(f"TEXT TO PERSON: exatamente \"{PRACTICE_UNFINISHED}\" (passo 7.5), quando as outras pastas "
                  "terminarem.")
    elif r["status"] == SECOND:
        print(f"SECOND: {', '.join(r['second'])}")
        calls = [SECOND_READING_REQUEST.format(project=name, dimension=d, folder=a.folder) for d in r["second"]]
    else:
        if a.session:
            res = _read_json(a.folder / RESULT_FILE)
            # plugin-5: `--projeto` works with the name or with the folder; the line always carries the name, which `pratica` checks
            project = Path(a.project).name if a.project else a.project
            write_practice(a.folder, practice_rows(res, a.at or _now(), Path(a.folder).resolve().name, project))
        print("CONSOLIDATED: ok")
        if a.session:
            print("NEXT CALL: o `pratica` do perfil.py, com --entrada \"<P>/pratica.jsonl\" (passo 7.4) e a "
                  "descrição \"Guardando a revisão da prática\"; com ele em ok e o registro confirmado, logo depois, o "
                  "`pratica` do registro.py, com --pasta \"<P>\" (D115).")
            print(f"TEXT TO PERSON: nenhum antes dele. Com o `pratica` em ok em todas as pastas, exatamente "
                  f"\"{PRACTICE_SAVED}\"; senão, exatamente \"{PRACTICE_UNFINISHED}\" (passo 7.5).")
    if a.session and calls:
        # the judging agent is the consumer's (profiles/consumer.json); without it, the generic name
        agent = (contract.profile("consumer") or {}).get("judge_agent") or "o agente juiz"
        for request in calls:
            # T4: the description comes ready, in Portuguese
            print(f"NEXT CALL: {agent}, com a descrição \"Revendo a prática\" e o pedido exatamente \"{request}\"")
        print("WAIT: se você já abriu esses juízes e o aviso deles ainda não chegou, não abra outros: termine a vez "
              "sem texto.")
        print("TEXT TO PERSON: nenhum. A resposta é só as chamadas acima, todas na mesma mensagem, e a vez termina "
              "nela; o aviso dos juízes abre a próxima vez, em que você roda este consolidar de novo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

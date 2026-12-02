"""The pure pieces the people judge and the meter share.

Only what they use: `fold_verdicts`, `visible_text`, `event_lines`, `chunks`, `_is_whole_event` and
`MIN_LITERAL_EXCERPT`, with their helpers, plus the format validator (`vb`), which comes from
`references/agent-behavior/validator/`.

A change in a rule here is a change in the people judge: raise the `JUDGE_VERSION` of `people_judge.py`.

No tool name in the core: `_cap` reads the delegation tools from the assistant profile (`contract.profile`).
"""

from __future__ import annotations

import importlib.util
import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load_validator():
    """The format validator: a neighbor (when the module is copied somewhere else) or the repository's."""
    for target in (HERE / "validate_behaviors.py",
                    HERE.parents[1] / "references" / "agent-behavior" / "validator" / "validate_behaviors.py"):
        if target.is_file():
            if target.stem in sys.modules:
                return sys.modules[target.stem]
            spec = importlib.util.spec_from_file_location(target.stem, target)
            module = importlib.util.module_from_spec(spec)
            sys.modules[target.stem] = module
            spec.loader.exec_module(module)
            return module
    raise ImportError("validate_behaviors.py not found (neighbor or in references/agent-behavior/validator/)")


vb = _load_validator()


MIN_LITERAL_EXCERPT = 3


# ------------------------------------------------------------------------- the consolidation

def fold_verdicts(verdicts: list[str]) -> str:
    """The fixed consolidation of verdicts: any `false` wins, all `na` stays `na`, otherwise `true`."""
    if not verdicts:
        raise ValueError("no verdicts to consolidate")
    if "false" in verdicts:
        return "false"
    if all(v == "na" for v in verdicts):
        return "na"
    return "true"


def _normal(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip().casefold()


def event_text(ev: dict) -> str:
    """Everything a conversation event shows as text (the message, the summary, the widget, the tool input),
    normalized: it is where the literal excerpt must be."""
    parts = [ev.get("text"), ev.get("summary")]
    for p in ev.get("questions") or []:
        if isinstance(p, dict):
            parts += [p.get("question"), p.get("answer"), p.get("note")]
            parts += [x for o in p.get("options") or [] for x in ((o.get("label"), o.get("description"))
                                                                    if isinstance(o, dict) else (o,))]
    if isinstance(ev.get("input"), dict):
        parts += [v for v in ev["input"].values() if isinstance(v, str)]
    return _normal(" ".join(str(p) for p in parts if p))


# ------------------------------------------------------------------------- the dossier lines
EVENTS_JSONL, EVENTS_REST, CODE_EVENTS = "eventos.jsonl", "eventos-resto.jsonl", "codigo-eventos.jsonl"
DOSSIER_FILES = (EVENTS_JSONL, EVENTS_REST, CODE_EVENTS)
MAX_LINE = 1990  # the Read tool cuts a line at 2,000 characters
MESSAGE_CAP, TOOL_CAP = 1800, 300
# A read goes up to 25 thousand tokens. The count is by estimated tokens, from above: the UTF-8 bytes of the line divided
# by BYTES_PER_TOKEN, plus the prefix the Read tool puts on each line. The estimate is 8 to 10% above the real count, so
# a TOKENS_PER_READ chunk stays near 18.5 thousand real tokens.
BYTES_PER_TOKEN, TOKENS_PER_LINE, TOKENS_PER_READ = 1.8, 3, 20000
# The parts of a long event are read PARTS_PER_READ at a time (the judge's instruction states the number), and each
# part fits in TOKENS_PER_PART estimated tokens, so a block of parts fits in one read in any script (Portuguese stays
# within MESSAGE_CAP; a script of 3 bytes per letter, below it).
PARTS_PER_READ = 10
TOKENS_PER_PART = TOKENS_PER_READ // PARTS_PER_READ
MESSAGE_TYPES = ("assistant_message", "person_message", "widget_question", "skill", "notification")
TEXT_FIELDS = ("text", "summary", "questions", "input")
CODE_ONLY_FIELDS = ("line", "source", "id")
SOURCE_FIELDS = ("turn", "seq")
MAX_FIELD = 300


def visible_text(ev: dict) -> str:
    """The same pieces as `event_text`, in the same order, without normalizing; the `summary` only when it differs
    from the text."""
    parts = [ev.get("text")] + ([ev.get("summary")] if ev.get("summary") != ev.get("text") else [])
    for p in ev.get("questions") or []:
        if isinstance(p, dict):
            parts += [p.get("question"), p.get("answer"), p.get("note")]
            parts += [x for o in p.get("options") or [] for x in ((o.get("label"), o.get("description"))
                                                                    if isinstance(o, dict) else (o,))]
    if isinstance(ev.get("input"), dict):
        parts += [v for v in ev["input"].values() if isinstance(v, str)]
    return " ".join(str(p) for p in parts if p)


def _cap(ev: dict) -> int:
    """The shown message and the request to a subagent go almost whole; a tool, short. The delegation tool comes
    from the assistant profile. `contract` (a neighbor) is imported here, not at the top: the catalog uses this file
    without the profile."""
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    import contract
    is_request = ev.get("type") == "tool_call" and ev.get("tool") in \
        contract.profile("assistant")["tools"]["delegation"]
    return MESSAGE_CAP if ev.get("type") in MESSAGE_TYPES or is_request else TOOL_CAP


def _line(d: dict) -> str:
    return json.dumps(d, ensure_ascii=False)


def _truncate(text: str, cap: int, build, token_cap: int | None = None) -> tuple[str, str]:
    """(head, rest): the head up to `cap` characters, cut at the last space (without a space, at the cap), and shrunk
    until the line built with it fits in MAX_LINE (quotes and line breaks grow in JSON) and, with `token_cap`, in
    those estimated tokens."""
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
    """The event fields that go to the judge's line, as they came: all of them, except the text ones, the code-only
    ones and the large ones (listed in `omitted`); plus the `turn` and the `seq` of the `source`."""
    base, omitted = {}, []
    for k, v in ev.items():
        if k in TEXT_FIELDS + CODE_ONLY_FIELDS:
            continue
        if len(_line(v)) > MAX_FIELD:
            omitted.append(k)
        else:
            base[k] = v
    source = ev.get("source")
    if isinstance(source, dict):
        base.update({k: source[k] for k in SOURCE_FIELDS if isinstance(source.get(k), int) and k not in ev})
    return {**base, **({"omitted": omitted} if omitted else {})}


def event_lines(ev: dict, rest_at: int = 1) -> tuple[str, list[str]]:
    """(the events-file line, the rest-file lines) of an event. Joined in order, with no separator, the line's `text`
    and those of the parts give the whole visible text. A cut event states in `rest_at` the line of its first part in
    the rest file (the others come right below), because a judge without a search tool has to find it by reading."""
    base = _line_base(ev)
    text = visible_text(ev)
    head, rest = _truncate(text, _cap(ev), lambda t, cut: _line({**base, "text": t, **(
        {"continues": 99, "rest_at": 999999} if cut else {})}))
    parts = []
    while rest:
        k = len(parts) + 1
        part, rest = _truncate(rest, MESSAGE_CAP, lambda t, _c: _line({"ref": ev["ref"], "part": k, "of": 9999,
                                                                       "text": t}), TOKENS_PER_PART)
        parts.append(part)
    main = {**base, "text": head, **({"continues": len(parts), "rest_at": rest_at} if parts else {})}
    return _line(main), [_line({"ref": ev["ref"], "part": k, "of": len(parts), "text": p})
                               for k, p in enumerate(parts, 1)]


def estimated_tokens(line: str) -> int:
    """The tokens a line costs in a read, from above: the bytes and the Read tool's prefix."""
    return math.ceil(len(line.encode("utf-8")) / BYTES_PER_TOKEN) + TOKENS_PER_LINE


def chunks(lines: list[str]) -> list[dict]:
    """The read chunks of the events file (the Read tool's offset and limit), each with up to TOKENS_PER_READ
    estimated tokens."""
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


# ------------------------------------------------------------------------- the excerpt check
_LOOKALIKE_SIGNS = str.maketrans({"“": '"', "”": '"', "„": '"', "«": '"', "»": '"', "‘": "'", "’": "'",
                                   "–": "-", "—": "-", " ": " "})


def _loose(t: str) -> str:
    return _normal(t.translate(_LOOKALIKE_SIGNS).replace("…", "..."))


def _is_whole_event(literal: str, ev: dict) -> bool:
    """The excerpt is the whole text of the event (the message or everything it shows), with the same space cut: a
    short quote only counts this way (the approval "ok", D73)."""
    n = _normal(literal)
    return bool(n) and n in (_normal(str(ev.get("text") or "")), event_text(ev))

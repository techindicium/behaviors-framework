"""Measurement of the people judges (M26, front 1d; 1d-escopo §6 and §9). Kept apart from the conduct `medidor.py`,
which does not change: the `people-v1` answer key is never added to the others.

- `estimate`: before running, the subagents and the expected tokens of one round and the projection for 3; stops above
  the round's ceiling (8 million tokens, D2 of the orchestrator).
- `consumption`: from the transcripts of the judge subagents, one line per agent: the tokens counted once per
  `message.id` (T1), with the largest value of each component (D4), the five components (the cache written at 5 minutes
  and 1 hour, D5) and the cost weighted by the price table given as a parameter, with the date (T2), and the time.
- `score`: the accuracy of the target behavior's verdict in each answer-key case (the 60, and the proof ones apart),
  per behavior and per configuration; the `false` where `true` or `na` was expected; the pre-filter recall; the cost
  and the wait (the largest among a conversation's judges, T3), with the answer key and the real ones apart (M2). The
  cases come by neutral name (D1).
- `recommend`: the rule written beforehand (M1). The 1-judge design is acceptable if it stays at most 1 case below
  the 4-judge one in each behavior and at most 3 below in total; within that, the weighted cost and the wait on the real
  ones decide; if they diverge, the D105 tie-break: one judge. Without the real ones, no decision. It is a
  recommendation: the product owner chooses.
- `d105_yardstick`: the yardstick for full rounds (3 rounds, ≥5/6), for when they exist.

Nothing here prints conversation text: only counts, behavior names and numbers.
"""

from __future__ import annotations

import json
import math
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ANSWER_KEY = HERE / "answer_keys" / "people-v1"
sys.path.insert(0, str(ROOT / "platform" / "people"))

import people_judge as jp  # noqa: E402
import texts  # noqa: E402

CONFIGS = {"people-4": 4, "people-1": 1}
# the two spend groups: the answer key's cases and the real conversations
ANSWER_KEY_GROUP, REAL_GROUP = "answer_key", "real"
# D2 of the orchestrator (2026-11-18): the 60 cases and the real ones in a single round, with the ceiling of 8 million
# tokens per round. The M4 subagent ceiling (250) is dropped: in the worst case (second reading of every dossier), the
# 4 judges exceed it.
TOKEN_CAP = 8_000_000
BYTES_PER_TOKEN = 3  # conservative for Portuguese with JSON (the conduct judge uses 1.8 only in the ceiling of one read)
OUTPUT_PER_AGENT = 3000
# 3e-r1: the fixed cost of each agent, by type, measured in synthetic round r1 (the context it carries before
# reading anything): the workflow agent carries the project's CLAUDE.md; the `Explore` one does not. The default is the largest
FIXED_BY_TYPE = {"workflow": 55_000, "explore": 29_000}
DEFAULT_TYPE = "workflow"
MAX_BELOW_PER_BEHAVIOR, MAX_BELOW_IN_TOTAL = 1, 3
COMPONENTS = ("input", "output", "cache_read", "cache_write_5m", "cache_write_1h")
# the folder goes up to the request's final period; what the orchestrator adds after it, on the same line, is left out
# the long form of the closing (§14) carries " no projeto <projeto>" before the dimension; the short one is the measurement's
REQUEST = re.compile(r"(Revisão|Segunda leitura) da prática da pessoa(?: no projeto [^,]+)?, dimensão (\w+), na pasta "
                    r"(.+?)(?:\.(?=\s|$)|\s*$)", re.M)


# ------------------------------------------------------------------------------------------------ estimate

def p_folders(root: Path) -> list[Path]:
    return sorted(p.parent for p in root.glob(f"*/{jp.CONTEXT_FILE}"))


def estimate(roots: list[Path], prompt: Path | None = None, first_only: bool = False,
             agent_type: str = DEFAULT_TYPE, product_per_agent: int | None = None) -> dict:
    """The forecast for running all P folders of each root (one root per configuration): each dossier is one subagent
    on the first reading and, in the worst case, another on the second (with `first_only`, the round without the
    second reading). An agent's input tokens are what it reads (the request, the dossier, the events and the parts the
    dossier points to) times the reads (each file read comes back into the context of the following ones), plus the
    fixed cost of the agent's `agent_type` (3e-r1).

    The calibrated mode (`product_per_agent`, 3e-r1): each agent costs the type's fixed amount plus the product
    measured per agent in a previous round (the context of the last call plus the output, excluding the fixed amount:
    the workflow ceiling metric). The count by reads measures the accumulated context, which is paid in cache, and
    exceeds the ceiling by about 2 times."""
    if agent_type not in FIXED_BY_TYPE:
        raise ValueError(f"estimar: tipo de agente fora da lista ({', '.join(FIXED_BY_TYPE)})")
    if product_per_agent is not None and (not isinstance(product_per_agent, int) or product_per_agent <= 0):
        raise ValueError("estimar: o produto medido por agente é um inteiro positivo")
    base = prompt.stat().st_size if prompt and prompt.is_file() else 0
    runs_per_dossier = 1 if first_only else 2
    subagents = tokens = 0
    for root in roots:
        for P in p_folders(root):
            for d in jp._read_json(P / jp.CONTEXT_FILE)["dossiers"]:
                dossier = P / d / jp.DOSSIER_FILE
                loaded = jp._read_json(dossier)
                conversation_bytes = (P / loaded["events"]).stat().st_size + (P / loaded["rest"]).stat().st_size
                reads = len(loaded["chunks"]) + 3  # the return, the dossier, the bands and the save
                if product_per_agent is not None:
                    per_agent = FIXED_BY_TYPE[agent_type] + product_per_agent
                else:
                    per_agent = ((base + dossier.stat().st_size + conversation_bytes) / BYTES_PER_TOKEN * reads
                                 + OUTPUT_PER_AGENT + FIXED_BY_TYPE[agent_type])
                subagents += runs_per_dossier
                tokens += runs_per_dossier * math.ceil(per_agent)
    return {"subagents": subagents, "tokens": tokens, "tokens_3_runs": 3 * tokens,
            "over_cap": tokens > TOKEN_CAP}


# ------------------------------------------------------------------------------------------------ consumption

def _parse_time(t: str) -> datetime:
    return datetime.fromisoformat(t.replace("Z", "+00:00"))


def _components(usage: dict) -> dict[str, int]:
    """The components of a `usage`. The written cache is split in two (D5 of 7a): the 5-minute one and the 1-hour
    one, by `cache_creation`; without it, the total goes to the 5-minute one, the default."""
    written = int(usage.get("cache_creation_input_tokens") or 0)
    parts = usage.get("cache_creation") if isinstance(usage.get("cache_creation"), dict) else None
    one_hour = int((parts or {}).get("ephemeral_1h_input_tokens") or 0)
    five_minutes = int((parts or {}).get("ephemeral_5m_input_tokens") or 0) if parts else written - one_hour
    return {"input": int(usage.get("input_tokens") or 0), "output": int(usage.get("output_tokens") or 0),
            "cache_read": int(usage.get("cache_read_input_tokens") or 0), "cache_write_5m": five_minutes,
            "cache_write_1h": one_hour}


def read_transcript(path: Path) -> dict | None:
    """One agent: the request (reading, dimension, configuration and case, by the path of P), the components counted
    once per response (`message.id`, or the `requestId`), with the largest value of each among the lines of the same
    response (D4 of 7a: the last line may carry the larger output), and the start and end. A line with no id at all
    counts on its own. None if it is not a people judge."""
    request, by_response, times = None, {}, []
    for n, line in enumerate(path.read_bytes().decode("utf-8", "replace").splitlines()):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        if d.get("timestamp"):
            times.append(d["timestamp"])
        msg = d.get("message") if isinstance(d.get("message"), dict) else {}
        if request is None and d.get("type") == "user":
            c = msg.get("content")
            text = c if isinstance(c, str) else " ".join(b.get("text", "") for b in c or [] if isinstance(b, dict))
            m = REQUEST.search(text or "")
            if m:
                P = Path(m.group(3).strip().strip("`\"'"))
                request = {"reading": jp.SECOND if m.group(1) == "Segunda leitura" else jp.FIRST,
                           "dimension": m.group(2), "config": P.parent.name, "case": P.name}
        usage = msg.get("usage")
        if d.get("type") == "assistant" and isinstance(usage, dict):
            key = msg.get("id") or d.get("requestId") or f"sem-id:{n}"
            current = by_response.setdefault(key, dict.fromkeys(COMPONENTS, 0))
            for k, v in _components(usage).items():
                current[k] = max(current[k], v)
    if request is None:
        return None
    totals = {k: sum(r[k] for r in by_response.values()) for k in COMPONENTS}
    seconds = (_parse_time(max(times)) - _parse_time(min(times))).total_seconds() if times else None
    return {**request, **totals, "responses": len(by_response),
            "start": min(times) if times else None, "end": max(times) if times else None, "seconds": seconds}


def cost(line: dict, prices: dict) -> float:
    """The cost weighted by the table (`per_million` of each component); the program carries no price."""
    return sum(line[k] * float(prices["per_million"][k]) for k in COMPONENTS) / 1_000_000


def consumption(subagents_dir: Path, prices: dict) -> list[dict]:
    rows = []
    for path in sorted(subagents_dir.glob("agent-*.jsonl")):
        l = read_transcript(path)
        if l is not None:
            l["cost"] = round(cost(l, prices), 6)
            l["prices_date"] = prices["date"]
            rows.append(l)
    return rows


# ------------------------------------------------------------------------------------------------ score

def read_answer_key(folder: Path = ANSWER_KEY) -> dict:
    return jp._read_json(folder / "answer_key.json")


def obtained_verdict(P: Path, behavior: str) -> tuple[str | None, list[str]]:
    """(the behavior's folded verdict in the consolidated folder, the refs of the `false` occurrences); (None, []) with
    no result."""
    path = P / jp.RESULT_FILE
    if not path.is_file():
        return None, []
    occurrences = [o for o in jp._read_json(path)["occurrences"] if o["behavior"] == behavior]
    if not occurrences:
        return None, []
    return (jp.common.fold_verdicts([o["verdict"] for o in occurrences]),
            [o["ref"] for o in occurrences if o["verdict"] == "false"])


SINGLE_RUN_MARK = {"status": "provisional_measured", "answer_key": "not_validated", "runs": 1,
                   "yardstick": "acerto em ≥5/6 dos casos e nenhum false onde se esperava true ou na, numa rodada só; "
                                 "a régua da D105 (3 rodadas) fica para quando houver 3"}


def _scoreboard(roots: dict[str, Path], cases: list[dict], name_of: dict[str, str], recall: Counter | None) -> dict:
    """A case without a P folder in the configuration did not enter the round: it is left out of the count (`cases` is
    how many ran)."""
    by: dict = {}
    for config, root in roots.items():
        for c in cases:
            P = root / name_of[c["case"]]
            if not P.is_dir():
                continue
            obtained, refs = obtained_verdict(P, c["behavior"])
            t = by.setdefault((c["behavior"], config), {"cases": 0, "hits": 0, "wrong_false": 0,
                                                         "right_act": 0, "no_result": 0})
            t["cases"] += 1
            t["no_result"] += obtained is None
            t["hits"] += obtained == c["expected"]
            t["wrong_false"] += obtained == "false" and c["expected"] != "false"
            t["right_act"] += (obtained == "false" and c["expected"] == "false"
                               and bool(set(refs) & set(c["accepted_acts"])))
            if recall is not None and c["expected"] in ("true", "false") and (P / jp.CONTEXT_FILE).is_file():
                recall["cases"] += 1
                recall["with_trigger"] += bool(jp._read_json(P / jp.CONTEXT_FILE)["triggers"][c["dimension"]])
    return {f"{b}|{cfg}": v for (b, cfg), v in sorted(by.items())}


def _mark(roots: dict[str, Path], answer_key: dict, name_of: dict[str, str]) -> dict:
    """The single-round mark, with what it left out: "só a prova" when no case outside the proof ran, and
    "sem segunda leitura" when some P was consolidated with `no_second_reading`."""
    ran = [c for c in answer_key["cases"] if any((r / name_of[c["case"]]).is_dir() for r in roots.values())]
    holdout_only = bool(ran) and all(c["holdout"] for c in ran)
    no_second = any("no_second_reading" in jp._read_json(P / jp.RESULT_FILE) for r in roots.values()
                    for P in p_folders(r) if (P / jp.RESULT_FILE).is_file())
    text = (texts.text("meter.single_run") + (texts.text("meter.holdout_only") if holdout_only else "")
            + (texts.text("meter.no_second_reading") if no_second else ""))
    return {**SINGLE_RUN_MARK, "mark": text, "holdout_only": holdout_only, "no_second_reading": no_second}


def score(roots: dict[str, Path], answer_key: dict, consumption_lines: list[dict] | None = None,
          name_map: dict[str, str] | None = None, left_out_for_cost: list[str] | None = None) -> dict:
    """`roots`: {config: the folder with one P per case and per real conversation (by `conversation_id`)}. The folder
    name of each case is the neutral one from `name_map` ({name: case}, D1 of 7a: the judge never sees the case id); without a
    map, the id itself.

    The scoreboard is for the 60 cases (`by_behavior`), with the proof ones apart (`by_behavior_holdout`; D2). A
    behavior with accuracy ≥5/6 and no wrong `false` gets the single-round mark (`provisional_measured`); D105 requires 3
    rounds."""
    wrong = sorted(set(roots) - set(CONFIGS))
    if wrong:
        raise SystemExit(f"pasta de configuração com nome fora de {sorted(CONFIGS)}: {wrong}")  # D3
    name_of = {c["case"]: c["case"] for c in answer_key["cases"]}
    if name_map:
        name_of.update({case: n for n, case in name_map.items()})
    recall = Counter()
    by = _scoreboard(roots, answer_key["cases"], name_of, recall)
    holdout = _scoreboard(roots, [c for c in answer_key["cases"] if c["holdout"]], name_of, None)
    mark = _mark(roots, answer_key, name_of)
    measured = {k: mark for k, t in by.items()
                if t["cases"] and 6 * t["hits"] >= 5 * t["cases"] and not t["wrong_false"]}
    answer_key_names = set(name_of.values())
    spend: dict = {}
    for l in consumption_lines or []:
        group = ANSWER_KEY_GROUP if l["case"] in answer_key_names else REAL_GROUP
        g = spend.setdefault((l["config"], group), {"agents": 0, "cost": 0.0, **{k: 0 for k in COMPONENTS},
                                                    "wait": {}})
        g["agents"] += 1
        g["cost"] += l.get("cost") or 0.0
        for k in COMPONENTS:
            g[k] += l[k]
        key = (l["case"], l["reading"])
        g["wait"][key] = max(g["wait"].get(key, 0), l.get("seconds") or 0)  # T3: the wait is the largest
    for g in spend.values():
        waits = Counter()
        for (case, _reading), s in g["wait"].items():
            waits[case] += s
        g["mean_wait"] = round(sum(waits.values()) / len(waits), 1) if waits else None
        g["cost"] = round(g["cost"], 6)
        del g["wait"]
    return {"by_behavior": by, "by_behavior_holdout": holdout, "provisional_measured": measured,
            "prefilter_recall": dict(recall), "spend": {f"{cfg}|{gr}": v for (cfg, gr), v in sorted(spend.items())},
            "cases": len(answer_key["cases"]), "holdout_cases": sum(c["holdout"] for c in answer_key["cases"]),
            "cases_run": {k: t["cases"] for k, t in by.items()}, "mark": mark["mark"],
            "left_out_for_cost": sorted(left_out_for_cost or []), "runs": 1}


def non_inferior(r: dict, one: str = "people-1", four: str = "people-4") -> bool:
    """M1: the 1-judge design stays at most 1 case below the 4-judge one in each behavior and at most 3 below in total."""
    behaviors = {k.split("|")[0] for k in r["by_behavior"]}
    total1 = total4 = 0
    for b in behaviors:
        a1 = r["by_behavior"].get(f"{b}|{one}", {}).get("hits", 0)
        a4 = r["by_behavior"].get(f"{b}|{four}", {}).get("hits", 0)
        if a1 < a4 - MAX_BELOW_PER_BEHAVIOR:
            return False
        total1, total4 = total1 + a1, total4 + a4
    return total1 >= total4 - MAX_BELOW_IN_TOTAL


def recommend(r: dict, one: str = "people-1", four: str = "people-4") -> dict:
    """{judges, reason}: a recommendation; the product owner chooses, in the test (D2). Outside non-inferiority, 4.
    Inside, the weighted cost and the wait on the real ones: 1 if it loses on neither, 4 if it loses on both, and the
    D105 tie-break (1) when they diverge. Without the real ones' spend in both configurations, there is no decision:
    `judges` null (D3 of 7a: missing data is not a tie)."""
    g1, g4 = r["spend"].get(f"{one}|{REAL_GROUP}"), r["spend"].get(f"{four}|{REAL_GROUP}")
    if not g1 or not g4 or g1["mean_wait"] is None or g4["mean_wait"] is None:
        return {"judges": None, "reason": texts.text("meter.recommend_reason.no_decision")}
    if not non_inferior(r, one, four):
        return {"judges": 4, "reason": texts.text("meter.recommend_reason.below_limit")}
    cheaper, faster = g1["cost"] <= g4["cost"], g1["mean_wait"] <= g4["mean_wait"]
    if cheaper and faster:
        return {"judges": 1, "reason": texts.text("meter.recommend_reason.not_costlier")}
    if not cheaper and not faster:
        return {"judges": 4, "reason": texts.text("meter.recommend_reason.costlier_and_slower")}
    return {"judges": 1, "reason": texts.text("meter.recommend_reason.d105_tie")}


def d105_yardstick(verdicts: list[list[str | None]], expected: list[str]) -> dict:
    """The yardstick for full rounds: `verdicts[k][i]` is that of round k in case i. Measured when the majority of the
    3 rounds is right in ≥5/6 of the cases, with no majority `false` where `true` or `na` was expected, and stable (all
    3 equal) in ≥5/6."""
    n = len(expected)
    majority = []
    for i in range(n):
        vs = [r[i] for r in verdicts]
        v, q = Counter(vs).most_common(1)[0]
        majority.append(v if q >= 2 else None)
    correct = sum(m == e for m, e in zip(majority, expected))
    wrong_false = any(m == "false" and e != "false" for m, e in zip(majority, expected))
    stable = sum(len({r[i] for r in verdicts}) == 1 for i in range(n))
    is_measured = len(verdicts) >= 3 and 6 * correct >= 5 * n and not wrong_false and 6 * stable >= 5 * n
    return {"correct": correct, "stable": stable, "wrong_false": wrong_false, "measured": is_measured}

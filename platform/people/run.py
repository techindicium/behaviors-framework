"""The command line for phase 1 of the people module.

`select` picks, programmatically, the Code sessions of the given folders, and only the interactive ones (those from
`claude -p` belong to a simulated person and stay out, counted). For each one, in this order: extracts
(the meter's extractor, in strict mode), converts to `conversation/2`, masks (with the names from the local list) and
checks (the whole local list). Only then does it save, in `<output>/conversations/<conversation_id>.jsonl`, and only the
masked version.

Privacy (D85; 7a review, P1 and P2):
  - nothing is shown on screen beyond counts per reason: not the session id, nor the file name, nor the message of an
    exception (the extractor's one carries the file name, which is the raw id);
  - a session with leftovers in the check is skipped and counted, and the run goes on. No one opens the raw session to
    find the value: the way is to add values to the list and run again;
  - the local list, the salt and the exclusion folder stay outside git.

Usage:
  python -I run.py select --root <projects> --output <phase1-local> --forbidden <json> --salt <file>
                                [--exclude-folder <folder>]... [--from-folder <folder>]...
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
_METER = HERE.parents[1] / "meter"
if str(_METER) not in sys.path:
    sys.path.insert(0, str(_METER))

import catalog  # noqa: E402
import contract  # noqa: E402
import extractor  # noqa: E402
import people_judge as jp  # noqa: E402
import mask  # noqa: E402
import people_meter as mp  # noqa: E402
import model_judge as mj  # noqa: E402
import report  # noqa: E402
import restricted_layout as layout  # noqa: E402

INTERACTIVE = "cli"


# ------------------------------------------------------------------------------------------------ selecionar (select)

def is_interactive(path: Path) -> bool:
    """Whether the session is interactive, by structure only: the `entrypoint` of the lines. No text is kept."""
    for line in path.read_bytes().decode("utf-8", "replace").splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("entrypoint") == INTERACTIVE:
            return True
    return False


def read_forbidden(path) -> dict:
    """The local list (`names`, `users`, `emails`, `organizations`), each key a list of texts."""
    d = json.loads(Path(path).read_bytes().decode("utf-8"))
    if not isinstance(d, dict) or set(d) - set(mask.FORBIDDEN_KEYS) or \
            not all(isinstance(d.get(k, []), list) for k in mask.FORBIDDEN_KEYS):
        raise SystemExit("the forbidden values list must have only the keys names, users, emails and organizations")
    return {k: [str(v) for v in d.get(k, [])] for k in mask.FORBIDDEN_KEYS}


def read_salt(path) -> bytes:
    salt = Path(path).read_bytes().strip()
    if not salt:
        raise SystemExit("the salt file is empty")
    return salt


def candidates(root: Path | None, from_folders: list[Path], excluded: set[str]) -> list[Path]:
    """The `.jsonl` files in `<root>/*/`, without the excluded ones (by file name, without opening it), plus those of
    the given folders. The exclusion only applies to the root: the session 1 folder comes in via `--from-folder` and is
    removed from the root via `--exclude-folder`."""
    found = [a for a in (sorted(root.glob("*/*.jsonl")) if root else []) if a.stem not in excluded]
    for p in from_folders:
        found += sorted(p.glob("*.jsonl"))
    return found


PERSON_N = re.compile(r"\[person-(\d+)\]")


def mask_numbers(before: list[dict], after: list[dict], names: list[str]) -> dict[str, int]:
    """R5-2 of 7a, numbers only: how many `[person-N]` came out (and how many distinct N) and how many distinct names
    from the local list were in the conversation before the mask. A high ratio of N per list name is noise for the
    judge."""
    marks = PERSON_N.findall(json.dumps(after, ensure_ascii=False))
    from_list = sum(1 for n in names if mask.check(before, {"names": [n]}) > 0)
    return {"person_n": len(marks), "person_n_distinct": len(set(marks)), "list_names": from_list}


STOP_GROUPS = ("header", "person", "assistant", "tool", "subagent", "other")


def event_group(ev: dict) -> str:
    """Where the leftover is: the person's words, the assistant's, the tool (the call, the result or the failure), what
    the subagent did inside or the rest (thinking, notification, widget, skill)."""
    if ev.get("agent_id") and ev.get("type") not in ("agent_start", "agent_end"):
        return "subagent"
    kind = ev.get("type")
    if kind == "person_message":
        return "person"
    if kind == "assistant_message":
        return "assistant"
    if kind in ("tool_call", "tool_returned", "tool_failed"):
        return "tool"
    return "other"


def diagnose_stop(conversation: list[dict], forbidden: dict) -> dict:
    """Orchestrator decision (c): where the check found leftovers, as counts only, with no value or position.
    {"by_category": {category: {group: leftovers}}, "in_slim": leftovers}. `in_slim` is what would remain in the
    events of the slim dossier with the excerpts (what the judge would read)."""
    groups = {"header": [conversation[0]]}
    for ev in conversation[1:]:
        groups.setdefault(event_group(ev), []).append(ev)
    by_category = {}
    for category in sorted(forbidden):
        only = {category: forbidden[category]}
        by_category[category] = {g: mask.check(groups[g], only) for g in STOP_GROUPS if g in groups}
    return {"by_category": by_category, "in_slim": mask.check(jp.slim_events(conversation[1:], True), forbidden)}


def prepare_one(path: Path, forbidden: dict, numbers: list | None = None,
                 stops: list | None = None) -> tuple[list[dict] | None, str, str | None]:
    """(the masked and slim `conversation/2`, "saved", the raw session id) or (None, the reason, None). The check applies
    to what the judge reads (`jp.slim_events` with the excerpts); the whole conversation is not saved. The raw id only
    serves the HMAC of the file name and is read before the mask. It never returns error text. For a saved
    conversation, the mask numbers go to `numbers`; for a stop by the check, the diagnosis goes to `stops`."""
    try:
        raw = extractor.read_code(path, strict=True)
    except extractor.FormatChanged:
        return None, "format_changed", None
    except Exception as e:  # the type only (the message may carry the raw id)
        return None, f"extraction_error:{type(e).__name__}", None
    try:  # D6 of 7a: the rest of the preparation also skips and counts, by error type only
        session = raw["header"]["key"]["claude_session"]
        rows = [raw["header"]] + raw["events"]
        source = {"type": "ready_conversation", "adapter": "file", "adapter_version": extractor.VERSION}
        conversation = contract.convert_1_to_2(rows, {"source": source, "surface": "code"})
        before = conversation
        whole = mask.mask_conversation(conversation, names=forbidden["names"])
        # orchestrator decision: saves and checks what the judge reads, the slim version with the excerpts
        conversation = [whole[0]] + jp.slim_events(whole[1:], True)
        if mask.check(conversation, forbidden):
            if stops is not None:
                stops.append(diagnose_stop(whole, forbidden))
            return None, "stopped_by_check", None
        if contract.validate_conversation(conversation):
            return None, "outside_conversation_2", None
        if numbers is not None:
            numbers.append(mask_numbers(before, conversation, forbidden["names"]))
    except Exception as e:
        return None, f"preparation_error:{type(e).__name__}", None
    return conversation, "saved", session


def select(root: Path | None, output: Path, forbidden: dict, salt: bytes, exclude_folders: list[Path],
               from_folders: list[Path], numbers: list | None = None,
               stops: list | None = None) -> Counter:
    """The count per reason. Saves only what is masked and checked, by `conversation_id` (HMAC). The mask numbers of each
    saved conversation go to `numbers`, and the diagnosis of each stop to `stops`, in order, without its name."""
    excluded = {p.stem for folder in exclude_folders for p in folder.glob("*.jsonl")}
    count: Counter = Counter()
    count["excluded_by_folder"] = sum(1 for a in (sorted(root.glob("*/*.jsonl")) if root else [])
                                        if a.stem in excluded)
    for file_path in candidates(root, from_folders, excluded):
        if not is_interactive(file_path):
            count["simulated_left_out"] += 1
            continue
        conversation, reason, session = prepare_one(file_path, forbidden, numbers, stops)
        count[reason] += 1
        if conversation is not None:
            contract.write_jsonl(conversation, output / layout.CONVERSATIONS / f"{contract.conversation_id(session, salt)}.jsonl")
    return count


# ------------------------------------------------------------------------------------------------ the run answer key

CASE_DOMAIN = "case"
ID_SUFFIX = re.compile(r"-[tfn][12]\b")  # the end of the case id, which states the expected verdict


def neutral_answer_key(conversations: Path, salt: bytes, map_file: Path) -> int:
    """D1 of 7a: copies the 60 conversations from `people-v1` to `conversations/`, each with a neutral name (the first 12
    hex digits of the HMAC of the case id with the run salt), also in the header `claude_session`. The map
    {name: case}, which only the score reads, goes to the map file, outside git. Refuses a copy that still carries the case id."""
    if report.inside_git(map_file):
        raise SystemExit("the case map stays outside git")
    names = {}
    for c in mp.read_answer_key()["cases"]:
        name = contract._hmac(CASE_DOMAIN, c["case"], salt)[:12]
        rows = contract.read_jsonl(mp.ANSWER_KEY / c["file"])
        rows[0]["key"]["claude_session"] = f"answer-key-{name}"
        # the case id is also in the fictitious ids (the subagents' `agent_id`, `ag-splits-and-tracks-delegated-work-t1-03`): it becomes the name
        rows = [json.loads(json.dumps(l, ensure_ascii=False).replace(c["case"], name)) for l in rows]
        raw_text = json.dumps(rows, ensure_ascii=False)
        if c["case"] in raw_text or ID_SUFFIX.search(raw_text):
            raise SystemExit("an answer-key conversation still carries the case id")
        contract.write_jsonl(rows, conversations / f"{name}.jsonl")
        names[name] = c["case"]
    if len(names) != len(mp.read_answer_key()["cases"]):
        raise SystemExit("two cases with the same neutral name: change the run salt")
    map_file.parent.mkdir(parents=True, exist_ok=True)
    map_file.write_bytes((json.dumps(names, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    return len(names)


# ------------------------------------------------------------------------------------------------ prepare and consolidate

DOSSIERS_FILE, SECOND_READINGS_FILE = layout.DOSSIERS_LIST_FILE, layout.SECOND_READINGS_FILE
NO_SECOND_READING_NO_LOAD = "run without the second reading: for measurement only, it does not load"


def prepare_all(conversations: Path, output: Path, judges: int) -> Counter:
    """One folder P per conversation (`<output>/<file name>/`) and the list of dossiers in `<output>/dossiers.txt`,
    with the path of each P and the dimension: it is from this list that the orchestrator builds the requests. The
    conversation is already masked."""
    count, rows = Counter(), []
    for file_path in sorted(conversations.glob("*.jsonl")):
        P = output / file_path.stem
        for d in jp.prepare(contract.read_jsonl(file_path), P, judges, file_path.stem):
            rows.append(f"{d.parent.name}\t{P.resolve()}")
        count["conversations"] += 1
    count["dossiers"] = len(rows)
    output.mkdir(parents=True, exist_ok=True)
    (output / DOSSIERS_FILE).write_bytes("".join(l + "\n" for l in rows).encode("utf-8"))
    return count


def consolidate_all(output: Path, close: bool = False, no_second_reading: str | None = None) -> Counter:
    """Consolidates each P of `output`; the missing second readings go to `SECOND_READINGS_FILE` in `output`, like the
    dossiers. With `no_second_reading` (the reason), no second reading is requested (the measurement run under the cap)."""
    count, second_readings = Counter(), []
    for P in mp.p_folders(output):
        r = jp.consolidate(P, close, no_second_reading=no_second_reading)
        count[r["status"]] += 1
        second_readings += [f"{d}\t{P.resolve()}" for d in r["second"]]
        if no_second_reading and r["status"] == jp.CONSOLIDATED:
            # 3e-r1: what was left out for lack of the second reading, for the measurement report
            left_out = [o for o in jp._read_json(P / jp.RESULT_FILE)["occurrences"] if not o["confirmed"]]
            count["unconfirmed_without_second"] += len(left_out)
            count["false_without_second"] += sum(1 for o in left_out if o["verdict"] == "false")
    (output / SECOND_READINGS_FILE).write_bytes("".join(l + "\n" for l in second_readings).encode("utf-8"))
    count["second_readings_requested"] = len(second_readings)
    return count


# ------------------------------------------------------------------------------------------------------------ export

def export(output: Path, person_id: str, judged_at: str) -> list[dict]:
    """The `person-consolidated/1` of all consolidated P of `output` (`model_judge.rows_from_folder`, one per P): the
    conversation row and only the confirmed occurrences, with text only in the evidence and the justification (the
    conversation already came masked); these live in `model_judge.py`, the same path as the session-less judge. The
    name of each P is the `conversation_id` (the HMAC); one that is not an HMAC,
    or is not complete, stays out.

    A result consolidated with `no_second_reading` is for measurement only and never loads: export refuses it
    entirely, and nothing goes to the tables or the dashboard."""
    rows = []
    for P in mp.p_folders(output):
        try:
            rows += mj.rows_from_folder(P, person_id, judged_at)
        except mj.NoSecondReading:
            raise SystemExit(NO_SECOND_READING_NO_LOAD) from None
    errors = contract.validate_consolidated(rows)
    if errors:
        raise SystemExit(f"the consolidated rows did not pass the contract ({len(errors)} error(s)); nothing was written")
    return rows


def reports(consolidated: Path, folder: Path) -> int:
    """One 1c report per consolidated conversation, numbered in file order (the name does not carry the HMAC).
    `report.gravar` refuses a folder inside git."""
    rows = contract.read_jsonl(consolidated)
    behaviors = catalog.load()
    ids = list(dict.fromkeys(l["conversation_id"] for l in rows if l["type"] == "conversation"))
    for n, cid in enumerate(ids, 1):
        text = report.conversation_report([l for l in rows if l["conversation_id"] == cid], behaviors, n)
        report.write(text, folder / f"conversation-{n:02d}.md")
    return len(ids)


def score_on_screen(outputs: list[Path], usage: Path | None, map_file: Path | None, result: Path | None,
                    left_out_for_cost: list[str] | None = None) -> int:
    """The `people_meter.score` scoreboard and the M1 recommendation. On screen, only behavior names and numbers
    (and the ids of the answer key cases cut for cost, which are fictitious)."""
    if not outputs:
        raise SystemExit("measure --score: give at least one --output")
    roots = {p.name: p for p in outputs}
    rows = contract.read_jsonl(usage) if usage else None
    names = jp._read_json(map_file) if map_file else None
    r = mp.score(roots, mp.read_answer_key(), consumption_lines=rows, name_map=names, left_out_for_cost=left_out_for_cost)
    print(f"cases: {r['cases']} (holdout: {r['holdout_cases']}); runs: {r['runs']}; mark: {r['mark']}")
    if r["left_out_for_cost"]:
        print(f"left out of the run for cost: {', '.join(r['left_out_for_cost'])}")
    for key, t in r["by_behavior"].items():
        p = r["by_behavior_holdout"].get(key) or {"hits": 0, "cases": 0}
        mark = f"; provisionally measured ({r['mark']}, answer key not validated)" if key in r["provisional_measured"] \
            else ""
        print(f"{key}: {t['hits']}/{t['cases']} (holdout {p['hits']}/{p['cases']}; wrong false "
              f"{t['wrong_false']}, right act {t['right_act']}, no result {t['no_result']}){mark}")
    rec = r["prefilter_recall"]
    print(f"prefilter recall: {rec.get('with_trigger', 0)}/{rec.get('cases', 0)}")
    for key, g in r["spend"].items():
        print(f"spend {key}: {g['agents']} agents, cost {g['cost']}, mean wait {g['mean_wait']} s")
    if set(mp.CONFIGS) <= set(roots):
        r["recommendation"] = mp.recommend(r)
        judges = r["recommendation"]["judges"]
        print(f"recommendation (the product owner chooses): {'none' if judges is None else f'{judges} judge(s)'}; "
              f"{r['recommendation']['reason']}")
    if result:
        result.parent.mkdir(parents=True, exist_ok=True)
        result.write_bytes((json.dumps(r, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    return 0


# ------------------------------------------------------------------------------------------------ the command line

def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Phase 1 of the people module (counts on screen only)")
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--conversations", type=Path, required=True, help="the folder of masked conversations")
    p.add_argument("--output", type=Path, required=True, help="the configuration folder (one P per conversation)")
    p.add_argument("--judges", type=int, choices=jp.JUDGES, required=True)
    c = sub.add_parser("consolidate")
    c.add_argument("--output", type=Path, required=True)
    c.add_argument("--close", action="store_true")
    c.add_argument("--no-second-reading", metavar="REASON",
                   help="consolidates without asking for the second reading; the chosen ones get confirmed false and the reason")
    e = sub.add_parser("export")
    e.add_argument("--output", type=Path, required=True)
    e.add_argument("--salt", type=Path, required=True)
    e.add_argument("--person", type=Path, required=True, help="a file with the person's identifier (one line)")
    e.add_argument("--path", type=Path, required=True, help="where to write the person-consolidated/1")
    e.add_argument("--judged-at")
    r = sub.add_parser("report")
    r.add_argument("--consolidated", type=Path, required=True)
    r.add_argument("--folder", type=Path, required=True, help="where to write one report per conversation (outside git)")
    m = sub.add_parser("measure")
    m.add_argument("--estimate", action="store_true", help="only the forecast, before running (M4)")
    m.add_argument("--first-only", action="store_true", help="with --estimate, the run without the second reading")
    m.add_argument("--agent-type", choices=sorted(mp.FIXED_BY_TYPE), default=mp.DEFAULT_TYPE,
                   help="with --estimate, the type of agent that will run (the fixed cost of each)")
    m.add_argument("--product-per-agent", type=int,
                   help="with --estimate, the calibrated mode: the product measured per agent in an earlier run")
    m.add_argument("--output", type=Path, action="append", default=[], help="a configuration folder (repeatable)")
    m.add_argument("--subagents", type=Path, help="the subagents/ folder of the session that ran the judges")
    m.add_argument("--prices", type=Path, help="the price table (JSON with date and per_million)")
    m.add_argument("--usage", type=Path, help="where to write the usage, one line per agent (with --score, reads it)")
    m.add_argument("--score", action="store_true",
                   help="the score against the people-v1 answer key in the --output folders (the folder name is the configuration)")
    m.add_argument("--map-file", type=Path, help="with --score, the map of neutral names (from the answer-key command)")
    m.add_argument("--left-out-for-cost", help="with --score, the test cases cut for cost (ids, comma separated)")
    g = sub.add_parser("answer-key", help="the people-v1 conversations with neutral names, for the run (D1)")
    g.add_argument("--conversations", type=Path, required=True)
    g.add_argument("--run-salt", type=Path, required=True)
    g.add_argument("--map-file", type=Path, required=True, help="the {name: case} map, outside git")
    m.add_argument("--result", type=Path, help="with --score, where to write the whole score (JSON)")
    s = sub.add_parser("select")
    s.add_argument("--root", type=Path, help="the folder of Code transcripts (one subfolder per project)")
    s.add_argument("--from-folder", type=Path, action="append", default=[], help="one more folder of `.jsonl`")
    s.add_argument("--exclude-folder", type=Path, action="append", default=[],
                   help="the sessions whose `.jsonl` are in this folder are left out of --root (by name)")
    s.add_argument("--output", type=Path, required=True)
    s.add_argument("--forbidden", type=Path, required=True)
    s.add_argument("--salt", type=Path, required=True)
    a = ap.parse_args(argv)
    if a.command == "select":
        if not a.root and not a.from_folder:
            raise SystemExit("give --root or a --from-folder")
        numbers: list = []
        stops: list = []
        count = select(a.root, a.output, read_forbidden(a.forbidden), read_salt(a.salt), a.exclude_folder,
                           a.from_folder, numbers, stops)
        for reason in sorted(count):
            print(f"{reason}: {count[reason]}")
        for i, n in enumerate(numbers, 1):  # R5-2: numbers only, without the conversation name
            print(f"conversation {i}: [person-N] {n['person_n']} ({n['person_n_distinct']} distinct); "
                  f"list names found {n['list_names']}")
        for i, p in enumerate(stops, 1):  # decision (c): counts only, with no value, position or conversation name
            parts = [f"{category} " + ", ".join(f"{g} {n}" for g, n in groups.items() if n)
                      for category, groups in p["by_category"].items() if any(groups.values())]
            print(f"stop {i}: {'; '.join(parts) or 'no category alone'}; in the slim dossier {p['in_slim']}")
        return 1 if count["stopped_by_check"] else 0
    if a.command in ("prepare", "consolidate"):
        count = prepare_all(a.conversations, a.output, a.judges) if a.command == "prepare" else \
            consolidate_all(a.output, a.close, a.no_second_reading)
        for k in sorted(count):
            print(f"{k}: {count[k]}")
        return 0
    if a.command == "export":
        identity = Path(a.person).read_bytes().decode("utf-8").strip()
        rows = export(a.output, contract.person_id(identity, read_salt(a.salt)), a.judged_at or _now())
        contract.write_jsonl(rows, a.path)
        print(f"conversations: {sum(l['type'] == 'conversation' for l in rows)}")
        print(f"occurrences: {sum(l['type'] == 'occurrence' for l in rows)}")
        return 0
    if a.command == "answer-key":
        print(f"cases: {neutral_answer_key(a.conversations, read_salt(a.run_salt), a.map_file)}")
        return 0
    if a.command == "report":
        print(f"reports: {reports(a.consolidated, a.folder)}")
        return 0
    if a.estimate:
        r = mp.estimate(a.output, HERE / jp.PROMPT_FILE, a.first_only, a.agent_type, a.product_per_agent)
        print(f"subagents, {'first reading only' if a.first_only else 'worst case'}: {r['subagents']}")
        print(f"tokens of the run: {r['tokens']} (cap {mp.TOKEN_CAP})")
        print(f"tokens in 3 runs: {r['tokens_3_runs']}")
        print("cap: over, do not run" if r["over_cap"] else "cap: ok")
        return 2 if r["over_cap"] else 0
    if a.score:
        return score_on_screen(a.output, a.usage, a.map_file, a.result,
                               [c for c in (a.left_out_for_cost or "").split(",") if c])
    if not (a.subagents and a.prices and a.usage):
        raise SystemExit("measure: --subagents, --prices and --usage (or --estimate with --output)")
    prices = json.loads(a.prices.read_bytes().decode("utf-8"))
    rows = mp.consumption(a.subagents, prices)
    contract.write_jsonl(rows, a.usage)
    print(f"agents: {len(rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

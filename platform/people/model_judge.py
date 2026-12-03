"""The people judge without a session, through the company's account (phase 4; item 2 of the inventory's pending list).

In session mode, the judge is a subagent that reads the files of folder P with the read tool and stores the judgment
with the write tool. Here, inside the job, there is no session and no tool: the same folder P (`people_judge.prepare`),
the same rules and the same check, but **the dossier and the conversation go whole in the call**, and **the response
is only the judgment's JSON**, which the program checks before storing:
- **the request** (`dossier_prompt`): the dossier without the paths and the events file it points to, one line per
  event, in order (the "line N of events.jsonl" of the errors is the N-th line there), with the whole text of each
  event;
- **the system** (`judge_system_prompt`): the whole `people-judge.md`, with the sessionless-mode preamble in front and the
  `finding` language line at the end (from `texts/`). It is the same on every call of the run: it is the prefix the
  cache keeps;
- **the output** has a schema (`judgment_json_schema`, `person-judgment/1` in JSON Schema, with the dossier's
  behaviors), which the adapter asks the service for when it can; and it goes through **the same check as session
  mode** (`people_judge.validate_file`: the literal excerpt in the cited event, the `false` with the person's act and
  the literal clause, the `na` with the reason), plus the dossier's `conversation`. A response that does not pass comes
  back once, with the errors (the two-round ceiling of `model.judge_dossiers`); one that does not pass on the second
  is not stored;
- **the second reading** is that of `people_judge.consolidate`: the behaviors it picks go to a new dossier, judged the
  same way, without the first reading in the request;
- **the usage** of each call is added up per model, in the cost's `judge` stage (D106), without person or conversation.

`judge_conversation` returns only the status and counts. The masked text stays in folder P (in the restricted
storage, with the conversations' retention); `rows_from_folder` builds the `person-consolidated/1` of the consolidated
P, with the evidence and the justification (D117), along the same path as session mode's `run.export`.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import catalog
import contract
import people_judge as jp
import restricted_layout as layout
import model as model_mod

STAGE = "judge"
CONSOLIDATED, REJECTED, FAILED, OVER_BUDGET, UNFINISHED, NO_END, LARGER_THAN_BUDGET = (
    "consolidated", "rejected", "failed", "over_budget", "unfinished", "no_end", "larger_than_budget")
STATUSES = (CONSOLIDATED, REJECTED, FAILED, OVER_BUDGET, UNFINISHED, NO_END, LARGER_THAN_BUDGET)
# the P that did not finish for a reason that repeats (the response out of format twice, the consolidation that does
# not close) gets this mark and does not go back to the judge in the next run: the cost does not repeat on every load.
# The mark keeps the pair (`judge_version`, `catalog_version`) and only holds with it (`mark_is_valid`): with a new catalog
# or judge, or on the job's `rejulgar`, the conversation goes back to the judge (phase 4 critique). Phase 7 critique:
# also the response the service charged for and is of no use (cut at the token limit or refused: `no_end`) and the
# conversation that did not fit in the run's whole budget (`larger_than_budget`); this one keeps the budget and
# comes back when the run has a bigger one (or none)
UNFINISHED_MARK = layout.UNFINISHED_FILE
MARKED = (REJECTED, UNFINISHED, NO_END, LARGER_THAN_BUDGET)
_NO_PATH_KEYS = ("events", "rest", "chunks", "parts", "output", "retry")

PREAMBLE = """# Sessionless mode

You run inside a job, with no tools. The rules of the text below hold, with these changes:
- **there are no files to read or write:** the dossier and the whole events file come in this message, in the section
  "The events file", one line per event, in order, each with its whole text (none has `continues`);
- **the answer is only the judgment's JSON object** from step 4, with no ``` fences and no text before or after it.
  Do not answer `ok <n>`;
- **the fix round** comes in the same message, after the request, with the errors: answer the whole judgment again,
  fixing only what the errors point out;
- in the second reading, the dossier brings only the behaviors to read again, and the first reading does not come.

---

"""
# the headings of the request and of the language line at the end of the system (tests split the request by them)
DOSSIER_HEADING = "## The dossier\n\n"
EVENTS_HEADING = f"## The events file ({jp.EVENTS_FILE}), one line per event, in order\n\n"
LANGUAGE_HEADING = "## The language\n\n"


def _read_json(p: Path):
    return json.loads(p.read_bytes().decode("utf-8-sig"))


def judge_system_prompt(language: str = model_mod.DEFAULT_LANGUAGE) -> str:
    origin = next(p for p in jp.PROMPT_SOURCES if p.is_file())
    return (PREAMBLE + origin.read_bytes().decode("utf-8").replace("\r\n", "\n").rstrip() + "\n\n" + LANGUAGE_HEADING
            + model_mod.text("model.judge.finding_language", language) + "\n")


def _dossier_events(P: Path, dossier: dict) -> list[dict]:
    """The events of the file the dossier points to, with the whole text (the parts of the rest joined), without the
    `id` or the continuation marks: what a session judge would read through the chunks."""
    parts: dict[str, list] = {}
    for l in (P / dossier["rest"]).read_bytes().decode("utf-8").splitlines():
        if l.strip():
            p = json.loads(l)
            parts.setdefault(p["ref"], []).append((p["part"], p["text"]))
    events = []
    for l in (P / dossier["events"]).read_bytes().decode("utf-8").splitlines():
        if not l.strip():
            continue
        e = json.loads(l)
        for k in ("continues", "rest_at", "id"):
            e.pop(k, None)
        e["text"] = str(e.get("text") or "") + "".join(t for _, t in sorted(parts.get(e["ref"], [])))
        events.append(e)
    return events


def dossier_prompt(P: Path, dossier: dict) -> str:
    without_paths = {k: v for k, v in dossier.items() if k not in _NO_PATH_KEYS}
    lines = [json.dumps(e, ensure_ascii=False) for e in _dossier_events(P, dossier)]
    return (DOSSIER_HEADING + json.dumps(without_paths, ensure_ascii=False, indent=1)
            + "\n\n" + EVENTS_HEADING + "\n".join(lines) + "\n")


def _nullable(schema: dict) -> dict:
    return {"anyOf": [schema, {"type": "null"}]}


def judgment_json_schema(dossier: dict) -> dict:
    """The `person-judgment/1` of this dossier in JSON Schema (the subset that structured output accepts: every
    object closed, no length limits). The rest (the excerpt in the event, the clause, the act) only the program checks."""
    closed = {"type": "object", "additionalProperties": False}
    quote = {**closed, "required": ["ref", "literal_excerpt"],
             "properties": {"ref": {"type": "string"}, "literal_excerpt": {"type": "string"}}}
    occurrence = {**closed, "required": sorted(jp.OCCURRENCE_FIELDS), "properties": {
        "responsible": {"type": "string", "enum": [jp.RESPONSIBLE]},
        "verdict": {"type": "string", "enum": list(contract.VERDICTS)},
        "ref": {"type": "string"},
        "act_ref": _nullable({"type": "string"}),
        "clause": _nullable({"type": "string"}),
        "na_reason": _nullable({"type": "string", "enum": list(jp.JUDGE_NA_REASONS)}),
        "quotes": {"type": "array", "items": quote}}}
    item = {**closed, "required": ["behavior", "finding", "occurrences"], "properties": {
        "behavior": {"type": "string", "enum": [c["name"] for c in dossier["behaviors"]]},
        "finding": {"type": "string"},
        "occurrences": {"type": "array", "items": occurrence}}}
    return {**closed, "required": sorted(jp.FILE_FIELDS), "properties": {
        "schema": {"type": "string", "enum": [jp.JUDGMENT_SCHEMA]},
        "conversation": {"type": "string", "enum": [dossier["conversation"]]},
        "dimension": {"type": "string", "enum": [dossier["dimension"]]},
        "reading": {"type": "string", "enum": [dossier["reading"]]},
        "catalog_version": {"type": "string", "enum": [dossier["catalog_version"]]},
        "judge_version": {"type": "string", "enum": [jp.JUDGE_VERSION]},
        "judgments": {"type": "array", "items": item}}}


_FENCE = re.compile(r"^```[a-z]*\s*|\s*```$")


def read_response(text) -> tuple[object, list[str]]:
    """(the object, []) or (None, [the error]). A fence around it is tolerated; anything else is not."""
    if not isinstance(text, str):
        return None, ["the answer is not text"]
    try:
        return json.loads(_FENCE.sub("", text.strip())), []
    except ValueError:
        return None, ["the answer is not valid JSON: answer only the judgment object"]


def make_validator(P: Path, dossier: dict, comps: list[dict], events: list[dict]):
    """The check of a response: that of `jp.validate_file` (the same as session mode) and the dossier's `conversation`.
    The errors say where, never the excerpt."""
    def validate(text) -> list[str]:
        obj, errors = read_response(text)
        if errors:
            return errors
        errors = jp.validate_file(obj, comps, events, dossier["dimension"], dossier["reading"],
                                 dossier["catalog_version"])
        if isinstance(obj, dict) and obj.get("conversation") != dossier["conversation"]:
            errors.append("conversation must be the dossier's")
        return errors
    return validate


def judge_dossier(P: Path, dossier_file: Path, model, budget, system: str,
                  catalog_dir=None) -> dict:
    """One dossier of P, through the model: stores the judgment only when it passes. Returns the result of
    `model.judge_dossiers` (summary and usage). `budget` as there (an integer, None, a `TokenBudget` or an account)."""
    dossier = _read_json(dossier_file)
    by_name = {c["name"]: c for c in catalog.load(catalog_dir)}
    comps = [by_name[c["name"]] for c in dossier["behaviors"]]
    prompt = dossier_prompt(P, dossier)
    validate = make_validator(P, dossier, comps, jp.read_events(P))
    r = model_mod.judge_dossiers([(dossier["dimension"], str(dossier_file))], model, validate, budget, system,
                                  read=lambda _c: prompt, schema=judgment_json_schema(dossier))
    for j in r["judged"]:
        jp._write_json(P / dossier["output"], read_response(j["text"])[0])
    return r


def _source_of_header(header: dict) -> dict:
    """The source of a `conversation/1` by the header's reader: the monitoring one (`monitoring:<tool>`) is the
    telemetry; the other is a ready conversation, with the adapter only when it is one on the list."""
    origin = header.get("origin") if isinstance(header.get("origin"), dict) else {}
    reader = str(origin.get("reader") or "")
    if reader.startswith("monitoring:"):
        return {"type": "telemetry", "adapter": "telemetry", "adapter_version": origin.get("reader_version")}
    return {"type": "ready_conversation", "adapter": reader if reader in contract.ADAPTERS else None,
            "adapter_version": origin.get("reader_version")}


def to_conversation_2(lines: list[dict], person_id: str) -> list[dict] | None:
    """The conversation the collection kept (masked, in `conversation/1` or `conversation/2`) in the `conversation/2` the judge
    reads, with the folder's `person_id` and the language detected in the person's messages when the header lacks it
    (`contract.with_language`); None when it does not become valid (what is missing is not invented: the
    conversation is left out)."""
    if not lines or not isinstance(lines[0], dict):
        return None
    if lines[0].get("schema") == contract.SCHEMA_1:
        mask = lines[0].get("mask")  # the mask the collection applied: the conversion does not undo it
        try:
            lines = contract.convert_1_to_2(lines, {"person_id": person_id, "source": _source_of_header(lines[0])})
        except ValueError:
            return None
        if isinstance(mask, dict):
            lines = [{**lines[0], "mask": mask}] + lines[1:]
    else:
        if lines[0].get("person_id") is None:
            lines = [{**lines[0], "person_id": person_id}] + lines[1:]
        # a `conversation/2` that arrives without the language (the telemetry's) gets it from the person's messages
        lines = contract.with_language(lines)
    return None if contract.validate_conversation(lines) else lines


def mark_is_valid(P: Path, catalog_version: str, budget: int | None = None) -> bool:
    """P has the `unfinished.txt` mark with this run's pair of versions. The mark of another pair, or the old one
    (only the situation, without the pair), does not hold: the conversation goes back to the judge. The one of
    `larger_than_budget` only holds while the run's `budget` (the `judge_token_budget`) does not exceed what it
    kept: with a bigger one, or without a ceiling, it comes back."""
    path = P / UNFINISHED_MARK
    if not path.is_file():
        return False
    try:
        m = json.loads(path.read_bytes().decode("utf-8"))
    except ValueError:
        return False
    if not isinstance(m, dict) or (m.get("judge_version"), m.get("catalog_version")) != (jp.JUDGE_VERSION,
                                                                                          catalog_version):
        return False
    if m.get("status") == LARGER_THAN_BUDGET:
        stored = m.get("budget")
        return (budget is not None and isinstance(stored, int) and not isinstance(stored, bool)
                and budget <= stored)
    return True


def staging_of(P: Path) -> Path:
    """Where a new judgment of P is written until it is complete (next to P, in the same person's folder)."""
    return P.with_name(P.name + layout.STAGING_SUFFIX)


def swap_mark_of(P: Path) -> Path:
    """The file that says the staging folder holds a complete judgment that is replacing P (the swap's commit point)."""
    return P.with_name(P.name + layout.SWAP_SUFFIX)


def recover(P: Path) -> None:
    """P back to one complete state after a run that stopped in the middle. With the swap mark, the staging folder is
    a complete judgment: the swap is finished (it replaces P). Without it, a staging folder is an unfinished
    judgment: it goes, and P stays as it was."""
    staging, mark = staging_of(P), swap_mark_of(P)
    if mark.exists():
        _roll_forward(staging, P, mark)
    elif staging.exists():
        shutil.rmtree(staging)


def _swap_in(staging: Path, P: Path) -> None:
    """The complete new judgment replaces P. The swap mark goes first: from then on, a stop at any step is finished by
    `recover`, never undone, and the earlier P is never moved."""
    mark = swap_mark_of(P)
    mark.write_bytes(b"")
    _roll_forward(staging, P, mark)


_MOVING = b"moving"  # the swap mark's second phase: the earlier P is gone, and P now only receives the new one


def _roll_forward(staging: Path, P: Path, mark: Path) -> None:
    """Replaces P by the complete staging folder, then removes the mark, in two phases the mark records:
    1. the earlier P goes (only in this phase: after it, a P is part of the new judgment);
    2. the staging folder moves in. A storage that cannot rename a folder (a mounted volume), or whose rename stops
       after moving some files, gets the rest copied on top of what already moved: each file is in one of the two,
       so P ends whole. The mark goes only then; the staging folder left after it is only a leftover."""
    if staging.exists():
        if mark.read_bytes() != _MOVING:
            if P.exists():
                shutil.rmtree(P)
            mark.write_bytes(_MOVING)
        if not P.exists():
            try:
                staging.rename(P)
            except OSError:
                pass
        if staging.exists():
            shutil.copytree(staging, P, dirs_exist_ok=True)
            mark.unlink()
            shutil.rmtree(staging)
    if mark.exists():
        mark.unlink()


def judge_conversation(lines: list[dict], P: Path, conversation_id: str, model, budget=None,
                    judges: int = 1, system: str | None = None, catalog_dir=None,
                    whole_budget: bool = False, usages: list | None = None) -> dict:
    """Prepares P, judges the first reading, the second one the consolidation asks for, and consolidates. Returns
    {status, tokens, calls, second_round, usage}, without text. The judgment is written in the staging folder
    (`staging_of`) and replaces the earlier P only when it ends consolidated. A marked end (`MARKED`) writes only the
    mark into the earlier P, whose judgment stays (without an earlier P, the marked attempt becomes P, as before); on a
    service failure, over budget or an exception, the staging folder goes and the earlier P stays as it was. A run
    that stopped in the middle is redone from the start. `ModelMissingCredential` propagates: without a credential,
    nothing runs. `budget`: the run's `model.TokenBudget`, shared with the conversations judged at the same time, an
    integer, or None; it is a ceiling (each call reserves its estimate before it goes, `model.judge_dossiers`). When a
    call does not fit, the conversation ends `over_budget`; when what the conversation itself already spent plus that
    call's estimate passes the whole run's budget, it does not fit in it even alone and gets marked
    (`larger_than_budget`). The whole budget is the shared one's limit; an integer is the whole one only with
    `whole_budget`. `usages`, when given, receives the usage of each call as soon as it returns (the caller's is not
    lost in an exception)."""
    recover(P)
    final, P = P, staging_of(P)  # from here on, P is the staging folder
    system = system if system is not None else judge_system_prompt()
    tally = {"tokens": 0, "calls": 0, "second_round": 0}
    usages = [] if usages is None else usages
    start = len(usages)
    # the whole run's budget, against which `larger_than_budget` is measured: the shared one's limit; an integer only
    # when the caller says it is the whole one
    if isinstance(budget, model_mod.TokenBudget):
        whole = budget.limit
    else:
        whole = budget if whole_budget else None
    account = model_mod.as_account(budget)

    def judge_one(path: Path) -> str | None:
        r = judge_dossier(P, path, model, account, system, catalog_dir)
        tally["tokens"] += r["summary"]["tokens"]
        tally["calls"] += sum(u["calls"] for u in r["usage"])
        tally["second_round"] += r["summary"]["second_round"]
        usages.extend(r["usage"])
        if r["judged"]:
            return None
        for key, status in (("over_budget", OVER_BUDGET), ("no_end", NO_END),
                            ("failures", FAILED), ("rejected", REJECTED)):
            if r["summary"].get(key):
                if status == OVER_BUDGET and whole is not None and account.alone_too_big:
                    return LARGER_THAN_BUDGET  # not even the run's whole budget is enough: it does not come back on every load
                return status
        return UNFINISHED

    def finish(status: str) -> dict:
        if status in MARKED:
            mark = {"status": status, "judge_version": jp.JUDGE_VERSION,
                     "catalog_version": catalog.catalog_version(catalog_dir)}
            if status == LARGER_THAN_BUDGET:
                mark["budget"] = whole
            # the mark holds for this pair of versions; an earlier P keeps its judgment and gets only the mark (a
            # marked attempt is not a judgment and never replaces one); without an earlier P, the marked attempt is P
            target = final if final.is_dir() else P
            target.mkdir(parents=True, exist_ok=True)
            (target / UNFINISHED_MARK).write_bytes(json.dumps(mark, sort_keys=True).encode("utf-8"))
            if target == P:
                _swap_in(P, final)
            else:
                shutil.rmtree(P, ignore_errors=True)
        elif status == CONSOLIDATED:  # the complete new judgment replaces the earlier P
            _swap_in(P, final)
        else:  # the service failure and the budget try again on the next load; the earlier P stays
            shutil.rmtree(P, ignore_errors=True)
        return {"status": status, **tally, "usage": model_mod.sum_usage(usages[start:], STAGE)}

    try:
        for path in jp.prepare(lines, P, judges, conversation_id, catalog_dir):
            stopped = judge_one(path)
            if stopped:
                return finish(stopped)
        c = jp.consolidate(P, catalog_dir=catalog_dir)
        if c["status"] == jp.SECOND:
            for d in c["second"]:
                stopped = judge_one(P / d / jp.SECOND / jp.DOSSIER_FILE)
                if stopped:
                    return finish(stopped)
            c = jp.consolidate(P, catalog_dir=catalog_dir)
        return finish(CONSOLIDATED if c["status"] == jp.CONSOLIDATED else UNFINISHED)
    except BaseException:  # an unfinished judgment never replaces the earlier P (also when the swap itself failed)
        recover(final)
        raise


# ------------------------------------------------------------------------------------------------ the consolidated result

# D117: the verdict the program gives (without the model's judgment) carries a fixed justification, and no evidence.
# The text comes from `texts/<language>.json` (`judge.code_rationale.*`), by the `na_reason`
CODE_RATIONALE_KEYS = {"no_trigger": "judge.code_rationale.no_trigger", "disagreement": "judge.code_rationale.disagreement"}


def code_rationale(language: str = model_mod.DEFAULT_LANGUAGE) -> dict[str, str]:
    """{na_reason: the fixed justification} in the language."""
    return {reason: model_mod.text(key, language) for reason, key in CODE_RATIONALE_KEYS.items()}


CODE_RATIONALE = code_rationale()


def _truncate(text, cap: int):
    """The text without surrounding spaces and up to `cap` characters (the cut ends in an ellipsis); empty becomes None."""
    if not isinstance(text, str) or not text.strip():
        return None
    t = text.strip()
    return t if len(t) <= cap else t[:cap - 1].rstrip() + "…"


def judgment_texts(P: Path) -> dict[tuple[str, int], tuple]:
    """D117: {(behavior, n): (evidence, rationale)} of P, reread from the first reading's judgments (the ones
    `consolidate` uses), with the same join as it (`jp._merge_occurrences`: one occurrence per act, the folded verdict, `n` in the
    act's order). The evidence is the first citation of the occurrence that gives the verdict (on `false`, the person's
    act), already checked in the event by `validate_item`; the justification, the behavior's `finding`. The
    `result.json` stays without text (P4); only the run, with the masked conversation, exports."""
    ctx = jp._read_json(P / jp.CONTEXT_FILE)
    texts = {}
    for d in ctx["dossiers"]:
        path = P / d / jp.JUDGMENT_FILE
        if not path.is_file():
            continue
        for item in jp._read_json(path).get("judgments", []):
            groups: dict[str, list[dict]] = {}
            for oc in item.get("occurrences", []):
                groups.setdefault(jp._act_key(oc), []).append(oc)
            for n, occs in enumerate(groups.values(), 1):
                v = jp.common.fold_verdicts([o["verdict"] for o in occs])
                main = next(o for o in occs if o["verdict"] == v)
                quotes = main.get("quotes") or [{}]
                texts[(item["behavior"], n)] = (
                    _truncate(quotes[0].get("literal_excerpt"), contract.MAX_EVIDENCE),
                    _truncate(item.get("finding"), contract.MAX_RATIONALE))
    return texts


def _occurrence_texts(o: dict, texts: dict, language: str = model_mod.DEFAULT_LANGUAGE) -> dict:
    """The two D117 fields of an occurrence of the result (only the ones that are not null)."""
    if o["judged_by"] == jp.JUDGED_BY_RULE:
        ev, rationale = None, code_rationale(language).get(o["na_reason"])
    else:
        ev, rationale = texts.get((o["behavior"], o["n"]), (None, None))
    return {k: v for k, v in (("evidence", ev), ("rationale", rationale)) if v is not None}


class NoSecondReading(Exception):
    """The consolidated result without the second reading is for measurement only and never loads (3e-r1, decision C)."""


def rows_from_folder(P: Path, person_id: str, judged_at: str,
                     language: str = model_mod.DEFAULT_LANGUAGE) -> list[dict]:
    """The `person-consolidated/1` of a consolidated P: the conversation row and only the confirmed occurrences, with
    text only in the evidence and the justification (D117; the conversation already came masked; the code's fixed
    justification in the output `language`). P's name is the
    `conversation_id` (the HMAC); one that is not an HMAC, or is not complete, gives []. A result with `no_second_reading` fails
    (`NoSecondReading`)."""
    if not contract.HEX64.match(P.name) or not (P / jp.RESULT_FILE).is_file():
        return []
    ctx, res = jp._read_json(P / jp.CONTEXT_FILE), jp._read_json(P / jp.RESULT_FILE)
    if res.get("no_second_reading"):
        raise NoSecondReading("run without the second reading: for measurement only, it does not load")
    if not res["complete"]:
        return []
    base = {"schema": contract.CONSOLIDATED_SCHEMA, "conversation_id": P.name, "person_id": person_id}
    conversation = {**base, "type": "conversation", "surface": ctx["surface"],
                "source_type": ctx["source_type"], "adapter": ctx["adapter"],
                "events": ctx["events"], "triggered_dimensions": [d for d in jp.DIMENSIONS if ctx["triggers"][d]],
                "judged_at": judged_at, "day": ctx["day"], "catalog_version": res["catalog_version"],
                "judge_version": res["judge_version"], "judges": res["judges"], "status": "judged"}
    for key in ("source_level", "language"):
        if ctx.get(key):
            conversation[key] = ctx[key]
    lines = [conversation]
    texts = judgment_texts(P)
    # the result's occurrence keys are already the `person-consolidated/1` ones
    occurrence_keys = ("behavior", "dimension", "n", "verdict", "na_reason", "clause_id", "ref", "confirmed",
                       "judged_by")
    for o in res["occurrences"]:
        if o["confirmed"]:
            lines.append({**base, "type": "occurrence", **{k: o[k] for k in occurrence_keys},
                           **_occurrence_texts(o, texts, language)})
    return lines

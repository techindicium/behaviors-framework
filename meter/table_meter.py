"""The people judge's measurement through the load: the answer key's synthetic conversations go through the same load
as the real ones (`job.run`, the judge through the configured model, the tables), and the score comes from the
tables. Kept apart from `people_meter.py`, whose subagent path does not change; the score rule is the same. The
platform's entry point is an adapter (`adapters/`); this core names no tool.

- **staging (`stage`):** each answer-key case becomes a masked conversation in the restricted storage, in the layout
  the collection writes (`conversations/<day>/<person_id>/<conversation_id>.jsonl`), for a fictitious person of its own
  (`answer_key_roster`, one per case, team `answer-key`: the per-person cap never cuts a case). The `conversation_id`
  is a hash of the answer key's name and the case, never the case id, and the header's session key becomes that hash
  too: the judge never sees which behavior a case targets (D1 of 7a). Every staging starts from nothing (the earlier
  conversations and judge folders go);
- **the load (`measure`):** `job.run` with that roster, the restricted folder, the model configuration, `rejudge` and
  discovery off (`discovery_enabled: false`: the measurement is the judge's), into a destination that keeps the
  measurement apart from the real load (on the platform, its own table prefix in the same schema);
- **the score (`score_rows`):** from the rows of `person_behavior_observation` and `judged_conversation`, the
  target behavior's folded verdict per case, with the same tally as `people_meter.score`: the hits per behavior, the
  `false` where `true` or `na` was expected, the act of a right `false`, the pre-filter recall, and the proof cases
  (holdout) apart. A case whose conversation is not in `judged_conversation` did not run and stays out of the count.
  The table keeps only the confirmed occurrences: a judged case with none for its behavior counts as `no_result`;
- **the spend (`spend_between`):** the judge's tokens and cost, as the difference between before and after the load in
  the month's total the load accumulates in the restricted storage (`run_cost`): `load_cost` only gets a month after
  it closes, so a round's spend cannot be read there yet.

Counts, behavior names and numbers only: never conversation text or a secret."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ANSWER_KEY = HERE / "answer_keys" / "people-v1"
TEAM = "answer-key"
TABLE_VERDICT = {"practiced": "true", "missed": "false", "na": "na"}
CONFIG_OF_JUDGES = {4: "people-4", 1: "people-1"}  # the names of `people_meter.CONFIGS`
COST_COLUMNS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_5m_tokens",
                "cache_write_1h_tokens", "cost_usd")


def use_code(code: Path | None = None) -> None:
    """Puts the people code on the path: the repository's, or the one given (on the platform, the deployed copy)."""
    path = str(code or ROOT / "platform" / "people")
    if path not in sys.path:
        sys.path.insert(0, path)


def read_answer_key(folder: Path = ANSWER_KEY) -> dict:
    return json.loads((folder / "answer_key.json").read_text(encoding="utf-8"))


def conversation_id(answer_key: dict, case: str) -> str:
    """The case's conversation id: 64 hexadecimals, neutral (it does not say the behavior), the same on every run."""
    return hashlib.sha256(f"answer-key:{answer_key['name']}:{case}".encode("utf-8")).hexdigest()


def identity(answer_key: dict, case: str) -> str:
    """The case's fictitious person."""
    return f"answer-key-{answer_key['name']}-{conversation_id(answer_key, case)[:16]}"


def roster_rows(answer_key: dict) -> list[dict]:
    return [{"identity": identity(answer_key, c["case"]), "other_identities": [], "team_id": TEAM, "since": None,
             "erase": None} for c in answer_key["cases"]]


def answer_key_roster(answer_key: dict):
    """The roster of the answer key's fictitious people, for `job.run`."""
    use_code()
    import roster as roster_mod

    class AnswerKeyRoster(roster_mod.Roster):
        name = "answer_key"

        def read(self):
            return roster_rows(answer_key)

    return AnswerKeyRoster()


def stage(answer_key: dict, folder: Path, restricted: Path, day: str, salt: bytes) -> dict[str, str]:
    """Writes each case's conversation into the restricted storage, after removing what an earlier staging left (the
    conversations and the judge's folders). Returns {case: conversation_id}."""
    use_code()
    import contract
    import restricted_layout as layout
    dt.date.fromisoformat(day)
    layout.check(restricted)  # a folder under an earlier name stops the staging before any write, as in the load
    for part in (layout.CONVERSATIONS, layout.JUDGMENTS):
        shutil.rmtree(restricted / part, ignore_errors=True)
    ids = {}
    for c in answer_key["cases"]:
        cid = conversation_id(answer_key, c["case"])
        # the case id also appears inside made-up ids (a subagent's `agent_id`): it becomes the neutral one
        raw = (folder / c["file"]).read_text(encoding="utf-8").replace(c["case"], cid[:16])
        lines = [json.loads(l) for l in raw.splitlines() if l.strip()]
        header = {**lines[0], "key": {**lines[0]["key"], "claude_session": cid}}
        target = restricted / layout.CONVERSATIONS / day / contract.person_id(identity(answer_key, c["case"]), salt) / f"{cid}.jsonl"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in [header] + lines[1:]),
                          encoding="utf-8")
        ids[c["case"]] = cid
    return ids


def _new_tally() -> dict:
    return {"cases": 0, "hits": 0, "wrong_false": 0, "right_act": 0, "no_result": 0}


def score_rows(answer_key: dict, observations: list[dict], judged: list[dict], judges: int = 1) -> dict:
    """The scoreboard from the table rows. `observations`: {conversation_id, behavior, verdict, event_ref} (the table's
    verdict: practiced, missed, na); `judged`: {conversation_id, triggered_dimensions} (comma-separated)."""
    use_code()
    import judge_common
    config = CONFIG_OF_JUDGES[judges]
    ran = {j["conversation_id"]: j for j in judged}
    by_case: dict[tuple, list[dict]] = {}
    for o in observations:
        by_case.setdefault((o["conversation_id"], o["behavior"]), []).append(o)
    by: dict = {}
    holdout: dict = {}
    recall = {"cases": 0, "with_trigger": 0}
    for c in answer_key["cases"]:
        cid = conversation_id(answer_key, c["case"])
        if cid not in ran:
            continue
        occs = by_case.get((cid, c["behavior"]), [])
        obtained = judge_common.fold_verdicts([TABLE_VERDICT[o["verdict"]] for o in occs]) if occs else None
        refs = {o["event_ref"] for o in occs if o["verdict"] == "missed"}
        for board in (by, holdout) if c["holdout"] else (by,):
            t = board.setdefault(f"{c['behavior']}|{config}", _new_tally())
            t["cases"] += 1
            t["no_result"] += obtained is None
            t["hits"] += obtained == c["expected"]
            t["wrong_false"] += obtained == "false" and c["expected"] != "false"
            t["right_act"] += obtained == "false" and c["expected"] == "false" and bool(refs & set(c["accepted_acts"]))
        if c["expected"] in ("true", "false"):
            recall["cases"] += 1
            recall["with_trigger"] += c["dimension"] in (ran[cid].get("triggered_dimensions") or "").split(",")
    measured = sorted(k for k, t in by.items()
                      if t["cases"] and 6 * t["hits"] >= 5 * t["cases"] and not t["wrong_false"])
    totals = {k: sum(t[k] for t in by.values()) for k in _new_tally()}
    return {"by_behavior": dict(sorted(by.items())), "by_behavior_holdout": dict(sorted(holdout.items())),
            "provisional_measured": measured, "prefilter_recall": recall, "totals": totals,
            "cases": len(answer_key["cases"]), "holdout_cases": sum(c["holdout"] for c in answer_key["cases"]),
            "runs": 1}


def usage_totals(restricted: Path) -> dict[str, dict]:
    """{`stage|model`: the five tokens} summed over the months the load accumulated in the restricted storage
    (`run_cost`). `load_cost` only gets a month after it closes, so a round's spend is read here."""
    use_code()
    import run_cost
    totals: dict[str, dict] = {}
    for p in sorted((restricted / run_cost.DIR).glob("*.json")):
        for key, tokens in json.loads(p.read_text(encoding="utf-8")).get("usage", {}).items():
            t = totals.setdefault(key, dict.fromkeys(run_cost.pricing.TOKENS, 0))
            for k in t:
                t[k] += int(tokens.get(k) or 0)
    return totals


def spend_between(before: dict, after: dict, prices=None, stage: str = "judge") -> dict:
    """The stage's tokens added by the load (`usage_totals` after minus before) and their cost at the price table
    (`cost_usd` null without one), summed over the models."""
    use_code()
    import run_cost
    out = dict.fromkeys(COST_COLUMNS, 0)
    out["cost_usd"] = 0.0 if prices is not None else None
    for key, tokens in after.items():
        if key.split("|", 1)[0] != stage:
            continue
        earlier = before.get(key, {})
        diff = {k: tokens[k] - int(earlier.get(k) or 0) for k in tokens}
        for k, v in diff.items():
            out[k] += v
        if prices is not None:
            out["cost_usd"] += run_cost.pricing.cost({"model": key.split("|", 1)[1], **diff}, prices)["cost_usd"] or 0
    if out["cost_usd"] is not None:
        out["cost_usd"] = round(out["cost_usd"], 4)
    return out


def measure(destination, read_table, answer_key: dict, folder: Path, restricted: Path, as_of: str, salt: bytes,
            model_config: dict, prices=None, language: str = "pt", model=None, resume: bool = False) -> dict:
    """Stages, loads and scores. `read_table(logical, columns)` reads the destination's rows as dicts ([] when the
    table does not exist yet); `model` (the tests' double) replaces the configured one. The credential is the
    caller's: in the environment variable the configuration names, during the call.

    `resume` continues an interrupted round: no staging and no `rejudge`, so the conversations whose judge folder is
    already complete for this catalog version are loaded from it, and only the rest goes to the model. The spend is
    then this run's part only (the month's total is accumulated at the end of a load, so an interrupted one left none)."""
    use_code()
    import job
    if not resume:
        stage(answer_key, folder, restricted, as_of, salt)
    before = usage_totals(restricted)
    summary = job.run(destination, as_of=as_of, roster=answer_key_roster(answer_key), restricted=restricted,
                      rejudge=not resume, salt=salt, prices=prices, model=model,
                      config={"model": model_config, "discovery_enabled": False, "language": language})
    observations = read_table("person_behavior_observation", ("conversation_id", "behavior", "verdict", "event_ref"))
    judged = read_table("judged_conversation", ("conversation_id", "triggered_dimensions"))
    return {"judge": summary.get("judge"), "failures": summary.get("failures"),
            "score": score_rows(answer_key, observations, judged, model_config.get("judges", 1)),
            "spend": spend_between(before, usage_totals(restricted), prices)}

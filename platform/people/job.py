"""The load of the people tables (M26, fronts 1c and 3b; architecture §7, parts 2, 4, 5, 8 and 11).

A **Platform** piece: runs with no open session, with the company credential, through a destination (`adapters/`).
In order, and each part fails without hiding the other (the failure goes to the summary with its type only):
1. `prepare`: creates the tables that do not exist (and fails on one of another owner, or of a previous version,
   without deleting). Before it, a restricted storage folder or file under an earlier name stops the load, without renaming
   it (`restricted_layout.check`);
2. the catalog: the `behavior_catalog` rows of this version, on every run, as the `catalog` source;
3. **the roster** (part 2, with `roster`): the salt from the environment, the people in scope, the `person` rows
   (§6.1) and the deletion requests (the module has no consent). Whoever asked for deletion leaves the individual
   tables, including previous runs, and the request stays in `deletion_log`, without whom it was for. Without a readable
   roster, nothing is collected or loaded (the default is closed), and `--manual` without a roster fails before
   reading (B4). Purging the platform history follows the log, not the roster: every run redoes it until the purge is
   confirmed (`clear_pending`, B2-b.2);
4. **collection** (part 4, with `sources` and the roster). Phase 3: with no `sources` given, the source comes from the
   configuration (`config["telemetry"]`: the telemetry adapter and, in the generic one, the mapping;
   `sources/config.py`), and the listing covers only the roster's identities. For each source,
   `sources.interface.collect` over the window from its marker (`collection:<NAME>`) to `closed_until` = `loaded_at`
   − 24 hours. A conversation already judged with the same pair (`judge_version`, `catalog_version`) is skipped.
   `rejudge` does not skip and moves collection back to `window_days`, without the marker: what the source still
   keeps goes back to the judge, and a month with mixed versions comes out `mixed` in the aggregates. Any adapter
   exception becomes the source's failure, with the type and a fixed text (F3 of 7a: never the message, which may
   carry the identity), and the marker does not move. Except one: a single session the source cannot deliver
   (`sources.interface.SessionUnavailable`) does not hold the others back. It goes to `session_retry` as `waiting`, in
   the same write as the marker, which moves; each run lists that session's window again and fetches only the waiting
   ones; after `session_retry_runs` runs that failed (3 by default), it is `rejected`, with a `session_unavailable`
   row in that run's `load_rejected`, until the admin asks for it again (`retry_rejected`). A failed retry listing
   counts as a failed run for the waiting ones, not as the source's failure. A run where every fetch failed (two or
   more) reads as the source being down: it shows as the source's failure, but the failed sessions wait without a run
   counted against them, and the marker moves;
5. **the cap and the budget** (part 5): at most `cap_per_person` conversations per person, in `conversation_id` order
   (which is already an HMAC: deterministic and with no date bias), and at most `conversation_budget` in the run. Stops
   without error and counts what was left out. What remains goes, masked, to `<restricted>/conversations/<day>/`, for the
   judge; **the sessionless judge** (phase 4, only with `model.mode: api`): the restricted conversations not yet in
   the table with the pair of versions go to `model_judge` (the inline dossier, the JSON answer checked as in the
   session, the second reading), up to `judge_token_budget`, a ceiling (`model.TokenBudget`); the consolidated ones get in as the `judge` source,
   incremental, and the usage goes to cost, in the `judge` stage. In `session` mode (the default), nothing changes: the
   judge is the session's, and the load comes through `--manual`;
6. the consolidated sources, each with a marker: the **synthetic** (`--synthetic S:P`), the **input** (`--input`,
   which replaces what it brought before, C1) and the **manual** (`--manual <pasta>`: the `person-consolidated/1` files
   that the orchestrator session exported, loaded through the same path as the input, but incremental: nothing goes).
   With a roster, only the conversation of someone in the roster gets in (the other goes to the rejected ones as
   `not_in_roster`), and the team comes from it;
7. **retention** (part 11), before discovery: deletes from the restricted storage the expired `<day>` folders
   (`retention`, defaults of 30 days for conversations and 7 for queries) and the discovery runs whose oldest
   conversation has passed the conversations' deadline (J1 of 7a). The date comes from the folder name, never from the
   file's clock; and, with the restricted storage and the roster, **discovery** (3e, `discovery.py`): the open run
   advances as far as it can, or opens one with the conversations that arrived since the last sample
   (`_discovery_part`);
8. **the aggregates** (part 8): always recomputed from the individual tables (`destination.individual_tables()`), in
   every month that has a judged conversation and every month the company tables already have, and written by
   `write_aggregates`, which replaces those months' rows: no month stays frozen, and deletion is reflected in the
   panel. The window is `aggregate_window_days` (90 by default) and the minimum group `min_group_size` (3 by default,
   which an Installation may raise, never lower). Before them, with the restricted storage, **the human audit of the
   judge** (`audit.py`, `_audit_part`): the month's blind sample, the check of the auditor's answers and the
   `judge_audit` table; after them, **the effect of the enablement actions** (`enablement.py`, `_action_effect_part`):
   with the Installation's `enablement_actions` file, each action's team and company practice frequencies in the month before and
   the month after, in `enablement_action_effect`; a refused file leaves the table empty, with a fixed warning;
9. the cost (`run_cost.py`, D106 and Y1 of 7a): the run adds to the month's total, in the restricted storage,
   and only the months that close now go to `load_cost`; and the semantics (`semantics/`), applied by the destination.

Outside the run, **`individual_query`**: only with the complete request, logs the access before reading, and fails
closed.

The summary has counts only: no `person_id`, no conversation, no row value.

Local command line (the test double, an adapter from `adapters/` that writes to a file; the load on the platform
is `adapters/<platform>_job.py`):
`python -I job.py --destination <adapter>:<file> [--synthetic 7:20] [--input <consolidated.jsonl>]
 [--manual <folder>] --as-of YYYY-MM-DD [--reread]`
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import hmac
import json
import re
import secrets
import shutil
import sys
import threading
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aggregates  # noqa: E402
import audit  # noqa: E402
import enablement  # noqa: E402
import roster as roster_mod  # noqa: E402
import catalog  # noqa: E402
import contract  # noqa: E402
import run_cost  # noqa: E402
import restricted_layout as layout  # noqa: E402
import discovery  # noqa: E402
import synthetic_discovery  # noqa: E402
import people_judge as jp  # noqa: E402
import mask  # noqa: E402
import model as model_mod  # noqa: E402
import model_judge  # noqa: E402
import semantics  # noqa: E402
import people_tables  # noqa: E402
import texts as texts_mod  # noqa: E402
from sources import config as config_source  # noqa: E402
from sources import interface as sources_interface  # noqa: E402
from sources import synthetic  # noqa: E402

SOURCE_CATALOG = "catalog"
SOURCE_SYNTHETIC = "synthetic"
SOURCE_INPUT = "input"
SOURCE_MANUAL = "manual"
SOURCE_JUDGE = "judge"  # phase 4: what the sessionless judge judged in this load, incremental like the manual one
COLLECTION_PREFIX = "collection:"
STAGE_DISCOVERY = "discovery"  # the cost stage of discovery's model usage (`people_tables.COST_STAGES`)
JUDGE_VERSION = "people-2.1"  # that of the 1d engine (`people_judge.JUDGE_VERSION`)
CLOSED_AFTER = dt.timedelta(hours=24)
DEFAULTS = {"cap_per_person": 20, "conversation_budget": None, "window_days": 30,
           # D117: `texts_days`, the retention of the evidence and the rationale in `person_behavior_observation`, by
           # the conversation's `day` (the row, with its closed values, stays). 180 days by default (product decision,
           # 2026-11-25)
           "retention": {"conversations_days": 30, "queries_days": 7, "texts_days": 180},
           "grace_days": run_cost.pricing.GRACE_DAYS, "divergence_threshold": run_cost.pricing.DIVERGENCE,
           # 3e: the discovery configuration (`forbidden_terms` and the hardening of the risk levels) and the token
           # budget of the automatic mode, for the whole discovery load, summing the four steps (null, no cap; phase 7
           # critique: it used to apply per step). When it runs out, the run waits for the next load
           "discovery": None, "discovery_token_budget": None,
           # `false` leaves discovery out of the load (the judge's measurement over the answer key, which only measures
           # the judge); true by default
           "discovery_enabled": True,
           # phase 3: where the telemetry is ({adapter, params, mapping}); null, no conversation source
           "telemetry": None,
           # phase 4: the model through the company account (`model.check_config`: the `mode`, `session` or `api`,
           # the provider and its part, the credential variable, the judges and the judge budget)
           "model": None,
           # phase 5 (decision 4 of the repository prompt; D117, D118): the key for the individual texts, the excerpt
           # (`evidence`) and the why (`rationale`) of each occurrence, in the two `TABLES_WITH_TEXT`. On here;
           # off (`False`) when the Installation promises only summed numbers: both come out null, and
           # what was already stored becomes null in the run
           "individual_texts": True,
           # the days, after a month ends, during which the month rows of the new behaviors' variations are still
           # recounted; after that, the closed month freezes (`discovery.frozen_since`). 7 by default
           "month_freeze_days": 7,
           # the company aggregates: the window in days ending on the last day of each month (90 by default) and the
           # minimum group for a company number (`aggregates.K`, 3; an Installation may raise it, never lower it)
           "aggregate_window_days": aggregates.WINDOW_DAYS, "min_group_size": aggregates.K,
           # the human audit of the judge (`audit.py`): the items of each month's blind sample; 0 draws no new sample
           # (what was already answered keeps being compared, and retention and deletion keep applying)
           "audit_sample_size": audit.DEFAULT_SIZE,
           # the enablement team's actions (`enablement.py`): the path of the `enablement-actions/1` file (null, no
           # actions), and the days after an action before its after month (30 by default)
           "enablement_actions": None, "action_wait_days": enablement.DEFAULT_WAIT_DAYS,
           # the output language (`texts.LANGUAGES`); a key missing in `en.json` falls back to `pt`
           "language": texts_mod.DEFAULT,
           # the runs a session the source could not deliver is tried in before it is rejected (`session_retry`)
           "session_retry_runs": 3}
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
_HEX64 = re.compile(r"[0-9a-f]{64}")
ACCESS_LOG = people_tables.ACCESS_LOG
# `judgments/<day>/<person_id>/`: the judge's working folder in manual mode (the dossier with the masked events and
# the finding), with the conversations' deadline (pessoas-5 of audit 0.12.2)
RESTRICTED_PARTS = (layout.CONVERSATIONS, layout.QUERIES, layout.JUDGMENTS)
# the key of the individual query request; in the log row, the column is `tables_read`
TABLES_READ = "tables_read"
SOURCE_FAILURE = "the source failed; the adapter's message is not shown, because it may carry an identifier"
# a run where every fetch failed (two or more): the source is down, not one session
SOURCE_DOWN = ("every session fetch failed: read as the source being down; the sessions wait to be tried again "
               "without a failed run counted against them")
SESSION_UNAVAILABLE = "session_unavailable"


class QueryRejected(Exception):
    """The individual query does not run: the request is not complete. Nothing was read."""


def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def seed_and_people(text: str) -> tuple[int, int]:
    """`S:P` → (semente, pessoas), with both parts integers and people from 1 to 1000."""
    try:
        s, p = (int(x) for x in str(text).split(":"))
    except ValueError:
        raise ValueError("--synthetic must be seed:people, two integers") from None
    if not 1 <= p <= 1000:
        raise ValueError("--synthetic: people from 1 to 1000")
    return s, p


def synthetic_parts(text: str) -> tuple[int, int, int | None]:
    """`S:P` or `S:P:M` → (semente, pessoas, meses or None). D118: with `M` (1 to 12), the window is `M` whole months
    and the conversations per person grow with it; without `M`, everything as before."""
    parts = str(text).split(":")
    if len(parts) != 3:
        return (*seed_and_people(text), None)
    s, p = seed_and_people(":".join(parts[:2]))
    try:
        m = int(parts[2])
    except ValueError:
        raise ValueError("--synthetic must be seed:people or seed:people:months, integers") from None
    if not 1 <= m <= synthetic.MAX_MONTHS:
        raise ValueError(f"--synthetic: months from 1 to {synthetic.MAX_MONTHS}")
    return s, p, m


def max_conversations_for_months(months: int | None) -> int:
    """8 conversations per person in the usual 3 months; with more months, in the same proportion."""
    return 8 if months is None else max(8, -(-8 * months // 3))


def needs_salt(roster) -> bool:
    """Whether the run has a person to pseudonymize: the roster (the people, the deletion requests and the source
    collection, which only runs with it). The synthetic one uses its fictitious salt; the input and the manual one
    already arrive pseudonymized."""
    return roster is not None


def _expire_texts(destination, cfg: dict, loaded_at: str) -> int:
    """D117 and D118: the retention of the evidence and the rationale, by the conversation's day (only the texts; the
    row stays)."""
    limit = (dt.date.fromisoformat(loaded_at[:10])
              - dt.timedelta(days=cfg["retention"]["texts_days"])).isoformat()
    return destination.clear_texts(limit)


def _synthetic_discovery(destination, rows: list[dict], cfg: dict, loaded_at: str) -> dict:
    """D118: the discovery of the fictitious people (`descoberta_sintetica`), only in a destination with no real
    discovery: without the restricted storage and without the roster (aa, point 5: never with the closed roster, which
    is a real run that failed). The texts go through the same check as consolidation (mask, terms and S2). Counts
    only."""
    state, observations = synthetic_discovery.generate(rows, synthetic.SALT, loaded_at)
    team_of = {p["person_id"]: p.get("team_id") for p in destination.individual_tables()["person"]}
    critical = discovery.critical_types(cfg.get("discovery"))
    risks = {o["variation_id"]: discovery.row_risks(state, o, None) for o in observations}
    terms = discovery.forbidden_terms(sorted({t for t in team_of.values() if t}), cfg.get("discovery"))
    texts = discovery.discovery_texts(observations, risks, terms, critical)
    if not cfg["individual_texts"]:
        texts["disabled"] = people_tables.without_texts(observations)
    destination.write_discovery_observations(observations)
    published = discovery.publish(destination, state, team_of, cfg.get("discovery"), salt=synthetic.SALT,
                                   today=loaded_at[:10], freeze_days=cfg["month_freeze_days"])
    return {"observations": len(observations), "texts": texts, **published}


def _jsonl_rows(content: bytes) -> list:
    """A line that is not JSON becomes None, and the check rejects it (`not_an_object`); blank lines are removed
    first."""
    rows = []
    for l in content.decode("utf-8").splitlines():
        if not l.strip():
            continue
        try:
            rows.append(json.loads(l))
        except ValueError:
            rows.append(None)
    return rows


def read_input(file_path) -> tuple[str, list]:
    """(marca, linhas) of a consolidated file."""
    content = Path(file_path).read_bytes()
    return people_tables.mark_of(content), _jsonl_rows(content)


def read_manual(folder) -> tuple[str, list]:
    """(marca, linhas) of the `person-consolidated/1` files in a folder (`*.jsonl`, in name order). The marker is that
    of the content of all of them, in the same order: same folder, same marker."""
    files = sorted(Path(folder).glob("*.jsonl"))
    if not files:
        raise ValueError("--manual: the folder has no consolidated file (*.jsonl)")
    contents = [a.read_bytes() for a in files]
    return people_tables.mark_of(b"\n".join(contents)), [l for c in contents for l in _jsonl_rows(c)]


def observation_texts(observations: list[dict], terms) -> dict[str, int]:
    """D117: the `evidence` and the `rationale` of each `person_behavior_observation` row go through the mask again
    (what it replaces comes out replaced) and through the forbidden terms check (a text with a term comes out null).
    Changes the rows and returns only the counts."""
    count = {"masked": 0, "nulled_by_term": 0}
    m = mask.Mask()
    for o in observations:
        for field in people_tables.TEXT_FIELDS:
            t = o.get(field)
            if not isinstance(t, str) or not t.strip():
                o[field] = None
                continue
            clean = m.text(t)
            if clean != t:
                count["masked"] += 1
            if discovery.has_term(clean, terms):
                count["nulled_by_term"] += 1
                clean = None
            o[field] = clean
    return count


def _config(config: dict | None) -> dict:
    c = {**DEFAULTS, **(config or {})}
    c["retention"] = {**DEFAULTS["retention"], **((config or {}).get("retention") or {})}
    for key in ("conversations_days", "queries_days", "texts_days"):
        if isinstance(c["retention"][key], bool) or not isinstance(c["retention"][key], int) \
                or c["retention"][key] < 1:
            raise ValueError(f"retention.{key}: an integer from 1 up")
    if not isinstance(c["cap_per_person"], int) or c["cap_per_person"] < 1:
        raise ValueError("cap_per_person: an integer from 1 up")
    if c["conversation_budget"] is not None and (not isinstance(c["conversation_budget"], int)
                                                 or c["conversation_budget"] < 0):
        raise ValueError("conversation_budget: an integer from 0 up, or null")
    if isinstance(c["grace_days"], bool) or not isinstance(c["grace_days"], int) or c["grace_days"] < 0:
        raise ValueError("grace_days: an integer from 0 up")
    if (isinstance(c["divergence_threshold"], bool) or not isinstance(c["divergence_threshold"], (int, float))
            or c["divergence_threshold"] < 0):
        raise ValueError("divergence_threshold: a fraction from 0 up (0.10 is 10%)")
    o = c["discovery_token_budget"]
    if o is not None and (isinstance(o, bool) or not isinstance(o, int) or o < 1):
        raise ValueError("discovery_token_budget: an integer from 1 up, or null")
    c["model"] = model_mod.check_config(c["model"])
    if c["discovery_token_budget"] is None:  # phase 7 critique: the one from the model file, when the top-level one is missing
        c["discovery_token_budget"] = c["model"]["discovery_token_budget"]
    n = c["month_freeze_days"]
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        raise ValueError("month_freeze_days: an integer from 0 up")
    aggregates.check_window(c["aggregate_window_days"])
    aggregates.check_k(c["min_group_size"])
    if not isinstance(c["individual_texts"], bool):
        raise ValueError("individual_texts: true (the excerpt and the reason of each occurrence) or false (numbers only)")
    audit.check_size(c["audit_sample_size"])
    enablement.check_path(c["enablement_actions"])
    enablement.check_wait_days(c["action_wait_days"])
    if not isinstance(c["discovery_enabled"], bool):
        raise ValueError("discovery_enabled: true or false")
    if c["language"] not in texts_mod.LANGUAGES:
        raise ValueError(texts_mod.text("job.config.language"))
    n = c["session_retry_runs"]
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError("session_retry_runs: an integer from 1 up")
    return c


# ------------------------------------------------------------------------------------------------ part 2

def request_id(person_id: str, requested_on: str, salt) -> str:
    """N1 of 7a: same request, same id (32 hex digits), by HMAC with the pseudonym salt and a separate label, from the
    day of the deletion request (the roster's `erase`). Without the salt, there is no way back from the id to the
    person."""
    key = salt if isinstance(salt, bytes) else str(salt).encode("utf-8")
    return hmac.new(key, f"deletion|{person_id}|{requested_on}".encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def erase_from_restricted(restricted: Path, person_ids) -> int:
    """Removes the people's folders from the restricted storage (`<part>/<day>/<person_id>`), in conversations and
    queries, before retention. Returns how many folders were removed."""
    out, n = set(person_ids), 0
    for part in RESTRICTED_PARTS:
        base = restricted / part
        if not base.is_dir():
            continue
        for day in sorted(base.iterdir()):
            for p in (sorted(day.iterdir()) if day.is_dir() else ()):
                if p.is_dir() and p.name in out:
                    shutil.rmtree(p)
                    n += 1
    return n


def _roster_part(destination, roster, salt, loaded_at: str,
                    restricted: Path | None) -> tuple[dict, object, dict, set, set]:
    """(summary, link, {person_id: team_id} of those in the roster with no deletion request, those who asked for
    deletion, the roster's `request_id` values). Stores `person` and applies deletion, on every run while the request is
    in the roster (running again finds nothing)."""
    roster_rows = roster_mod.check(roster.read())
    origin = getattr(roster, "origin", roster_mod.ORIGIN)
    destination.write_people(roster_mod.person_rows(roster_rows, salt, loaded_at, origin))
    link = roster_mod.IdentityLink(roster_rows)
    roster_scope = {contract.person_id(a["identity"], salt): a["team_id"] for a in roster_rows
                   if link.canonical(a["identity"]) is not None}
    # the destinations' deletion request ({person_id, requested_on, request_id}), from the roster's {person_id, requested_on}
    requests = [{"person_id": p["person_id"], "requested_on": p["requested_on"],
                "request_id": request_id(p["person_id"], p["requested_on"], salt)}
               for p in roster_mod.erase_requests(roster_rows, salt)]
    to_erase = {p["person_id"] for p in requests}
    erased = destination.erase_people(requests, loaded_at) if requests else 0
    folders = erase_from_restricted(restricted, to_erase) if restricted is not None and to_erase else 0
    runs = 0
    if restricted is not None and to_erase:  # the month totals still open keep who went to the judge (3b-custo)
        run_cost.remove_people(restricted, to_erase)
        # 3e: the accumulated alert sample and the not-yet-consolidated discovery run that has their conversations
        runs = discovery.remove_people(restricted, to_erase)
    return ({"people": len(roster_rows), "in_scope": len(roster_scope), "erase_requests": len(requests),
             "erase_requests_done": erased, "restricted_folders_erased": folders,
             "discovery_runs_dropped": runs},
            link, roster_scope, to_erase, {p["request_id"] for p in requests})


# ------------------------------------------------------------------------------------------------ parts 4 and 5

def apply_cap(conversations: list[dict], cap: int, budget: int | None) -> tuple[list[dict], int, int]:
    """(those that stay, out by the cap, out by the budget). Per person, the first `teto` in `conversation_id` order;
    then, the first `orcamento` of the run, in the same order. The conversations are those of `collect`."""
    per_person: dict[str, int] = {}
    kept, over_cap = [], 0
    for c in sorted(conversations, key=lambda c: c["conversation_id"]):
        per_person[c["person_id"]] = per_person.get(c["person_id"], 0) + 1
        if per_person[c["person_id"]] > cap:
            over_cap += 1
        else:
            kept.append(c)
    if budget is None or len(kept) <= budget:
        return kept, over_cap, 0
    return kept[:budget], over_cap, len(kept) - budget


def _store_conversation(restricted: Path, day: str, conversation: dict) -> None:
    folder = restricted / layout.CONVERSATIONS / day / conversation["person_id"]  # per person: deletion removes their folder
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{conversation['conversation_id']}.jsonl").write_bytes(
        b"".join(json.dumps(l, ensure_ascii=False).encode("utf-8") + b"\n" for l in conversation["lines"]))


def _retry_window(rows, fallback: dict) -> dict:
    """The window that covers the waiting sessions' windows (the retry pass lists it again)."""
    starts = [contract.utc_instant(r.get("window_start")) for r in rows]
    ends = [contract.utc_instant(r.get("window_end")) for r in rows]
    starts, ends = [s for s in starts if s], [e for e in ends if e]
    return {"start": contract.utc_text(min(starts)) if starts else fallback["start"],
            "end": contract.utc_text(max(ends)) if ends else fallback["end"]}


def _next_retry_state(previous: dict, passes: list, waiting: dict, window: dict, loaded_at: str,
                      runs: int, down: bool = False) -> tuple[list[dict], list[dict], dict]:
    """(the source's new `session_retry` rows, this run's `session_unavailable` rejections, counts). A session the
    run looked at that neither failed nor is still open was settled (delivered, or left out with a reason) and leaves
    the state; one that failed adds a run, and so does a waiting one the retry listing no longer returned
    (`not_listed`, or the listing error's type name when the retry listing failed). At `runs`, `rejected`. A rejected
    one stays as it is until the admin asks for it again. With `down` (every fetch of the run failed), a failure is
    kept but adds no run. Counts only."""
    state = {cid: dict(r) for cid, r in previous.items()}
    seen = set().union(*(p["seen"] for p in passes))
    still_open = set().union(*(p["open"] for p in passes))
    failed = {f["conversation_id"]: f for p in passes for f in p["failed"]}
    settled = [cid for cid in state if cid in seen and cid not in failed and cid not in still_open]
    for cid in settled:
        del state[cid]
    rejected, line = [], sum(p["positions"] for p in passes)

    def fail(row: dict, error_type: str) -> bool:
        row.update(failed_runs=int(row.get("failed_runs") or 0) + (0 if down else 1), error_type=error_type,
                   last_failed_at=loaded_at)
        if not down and row["failed_runs"] >= runs:
            row["status"] = "rejected"
            return True
        return False

    for cid, f in failed.items():
        row = state.get(cid) or {"conversation_id": cid, "status": "waiting", "failed_runs": 0,
                                 "window_start": window["start"], "window_end": window["end"],
                                 "first_failed_at": loaded_at}
        if row["status"] == "rejected":
            continue  # stays rejected (the main window met it again): only the admin opens it
        row["person_id"] = f["person_id"]
        state[cid] = row
        if fail(row, f["error_type"]):
            rejected.append({"line": f["line"], "reason": SESSION_UNAVAILABLE})
    unlisted = next((p["listing_error"] for p in passes if p.get("listing_error")), people_tables.NOT_LISTED)
    for cid in sorted(waiting):
        if cid not in seen and cid in state:
            if fail(state[cid], unlisted):
                line += 1  # it is in no listing of this run: a line after them
                rejected.append({"line": line, "reason": SESSION_UNAVAILABLE})
    rows = [state[cid] for cid in sorted(state)]
    counts = {"unavailable": len(failed) + sum(1 for cid in waiting if cid not in seen),
              "recovered": len(settled), "waiting": sum(1 for r in rows if r["status"] == "waiting"),
              "rejected_unavailable": len(rejected)}
    return rows, rejected, counts


def _collection_part(destination, sources, link, salt, config: dict, loaded_at: str, catalog_version: str,
                  restricted: Path | None, rejudge: bool, retry_rejected: bool = False) -> tuple[dict, dict]:
    """({fonte: resumo}, custo). A source that fails does not advance the marker and does not stop the others; a
    session that does not come does not stop its source (`session_retry`)."""
    now = contract.utc_instant(loaded_at)
    closed_until = contract.utc_text(now - CLOSED_AFTER)
    summary, to_store = {}, []
    for source in sources:
        name = COLLECTION_PREFIX + str(getattr(source, "NAME", "") or "unnamed")
        # rejulgar moves collection back to the whole window, as in the first load (audit 0.12.2, pessoas-7): what the
        # source still keeps goes back to the judge; what it no longer keeps stays with the old version, and the
        # aggregate comes out `mixed`
        start = (None if rejudge else destination.last_mark(name)) \
            or contract.utc_text(now - CLOSED_AFTER - dt.timedelta(days=config["window_days"]))
        window = {"start": start, "end": closed_until}
        previous = {r["conversation_id"]: r for r in destination.retry_state(name)}
        reopened = 0
        if retry_rejected:  # the admin asks again: the rejected sessions go back to waiting, from zero runs
            for r in previous.values():
                if r["status"] == "rejected":
                    r.update(status="waiting", failed_runs=0)
                    reopened += 1
        try:
            passes = [{}]
            conversations, r = sources_interface.collect(source, window, link, salt, config, closed_until,
                                                         config.get("names"), config.get("forbidden"),
                                                         retry=passes[0])
        except Exception as e:  # F3: the type and a fixed text; the marker does not move
            summary[name] = {"failure": type(e).__name__, "detail": SOURCE_FAILURE,
                             **({"retry_rejected": "not_applied"} if reopened else {})}
            continue
        # the waiting sessions the main window did not meet: their window is listed again, and only they are fetched
        waiting = {cid: row for cid, row in previous.items()
                   if row["status"] == "waiting" and cid not in passes[0]["seen"]}
        if waiting:
            passes.append({"only": set(waiting), "first_line": passes[0]["positions"] + 1})
            try:
                more, r2 = sources_interface.collect(source, _retry_window(waiting.values(), window), link, salt,
                                                     config, closed_until, config.get("names"),
                                                     config.get("forbidden"), retry=passes[1])
            except Exception as e:  # the retry listing failed: a run against the waiting ones, not the source
                passes[1] = {"failed": [], "seen": set(), "open": set(), "fetched": 0, "positions": 0,
                             "listing_error": type(e).__name__}
            else:
                got = {c["conversation_id"] for c in conversations}
                conversations += [c for c in more if c["conversation_id"] not in got]
                r["rejected"] = r["rejected"] + r2["rejected"]
                for k in ("listed", "no_identity", "open", "mask_leftovers", "collected"):
                    r[k] += r2[k]
        fetched = sum(p["fetched"] for p in passes)
        # every fetch failed (two or more): the source is down, not one session. The failed ones wait without a run
        # counted against them, and the marker moves (nothing is skipped: each one is in the state)
        down = fetched >= 2 and sum(len(p["failed"]) for p in passes) == fetched
        rows, rejected_now, counts = _next_retry_state(previous, passes, waiting, window, loaded_at,
                                                       config["session_retry_runs"], down)
        already = {} if rejudge else destination.judged([c["conversation_id"] for c in conversations])
        new = [c for c in conversations if already.get(c["conversation_id"]) != (JUDGE_VERSION, catalog_version)]
        rejected = r["rejected"] + rejected_now
        # the retry state goes in with the marker; with none before and none now, the write is today's
        extra = {"retry": rows} if previous or rows else {}
        destination.write(name, closed_until, loaded_at, {}, rejected, **extra)
        summary[name] = {**{k: v for k, v in r.items() if k != "rejected"}, "rejected": len(rejected),
                        "already_judged": len(conversations) - len(new)}
        if previous or rows:
            summary[name]["retry"] = {**counts, **({"reopened": reopened} if reopened else {})}
        if down:
            summary[name].update(failure=sources_interface.SessionUnavailable.__name__, detail=SOURCE_DOWN)
        to_store += new
    kept, over_cap, over_budget = apply_cap(to_store, config["cap_per_person"],
                                                    config["conversation_budget"])
    if restricted is not None:
        for c in kept:
            _store_conversation(restricted, loaded_at[:10], c)
    # the run's cost (3b-custo): the counts and who went to the judge, only for the suppression k (never goes to the table)
    cost = {"people": sorted({c["person_id"] for c in kept}),
             "counts": {"conversations": len(kept), "over_cap": over_cap, "over_budget": over_budget}}
    return {"sources": summary, "to_judge": len(kept) if restricted is not None else 0,
            "over_cap": over_cap, "over_budget": over_budget}, cost


# --------------------------------------------------------------------------------------------- the judge (phase 4)

def _p_of_version(P: Path, catalog_version: str) -> bool:
    """The P already consolidated, with this run's pair of versions: comes back only through export, without calling
    the model."""
    path = P / jp.RESULT_FILE
    if not path.is_file():
        return False
    r = json.loads(path.read_bytes().decode("utf-8"))
    return (r.get("judge_version"), r.get("catalog_version")) == (jp.JUDGE_VERSION, catalog_version)


def _judge_part(destination, restricted: Path, model, config: dict, loaded_at: str, catalog_version: str,
                roster_scope: dict, rejudge: bool, catalog_dir=None,
                usages: list | None = None) -> tuple[dict, list[dict], list[dict]]:
    """Phase 4, the `api` mode: (summary, `person-consolidated/1` lines, usage). Judges, through `model_judge`, the
    masked conversations in the restricted storage (`conversations/<day>/<person_id>/<conversation_id>.jsonl`) that are not yet
    in the table with the same pair of versions, in path order, up to the run's `judge_token_budget`. The budget is
    one ceiling shared by the threads (`model.TokenBudget`): each call reserves its estimate before it goes, and once a
    conversation finds no room for its next call, the ones not started are counted `over_budget` and come back on the
    next load. The P of each
    one stays in `judgments/<day>/<person_id>/<conversation_id>/`, with the conversations' deadline and on the deletion
    path: one that consolidated and did not reach the table comes back only through export; one marked
    (`unfinished.txt`) with the same pair of versions does not go back to the judge, except in `rejudge` (a marker
    from another pair does not count). A judgment that fails (the service, the budget, an exception, no credential)
    never removes the earlier P: the new one is swapped in only when complete (`model_judge.judge_conversation`).
    Without a credential, it stops (`failure`), and what was already judged goes on to the load. Counts only in the
    summary. Phase 7 critique: a cut or refused answer marks the conversation
    (`no_end`), and so does one that does not fit in the run's whole budget (`larger_than_budget`): neither comes
    back paid on every load nor blocks the queue. `usages` (the caller's list) receives each call's usage as soon as it
    returns: the spending is not lost if the load stops afterwards."""
    usages = [] if usages is None else usages
    start = len(usages)
    cm = config["model"]
    concurrency = cm.get("concurrency", 1)
    system = model_judge.judge_system_prompt(config["language"])
    pairs = [(a.parent.parent.name, a.parent.name, a.stem, a)
             for a in sorted((restricted / layout.CONVERSATIONS).glob("*/*/*.jsonl"))
             if _DAY.fullmatch(a.parent.parent.name) and a.parent.name in roster_scope and _HEX64.fullmatch(a.stem)]
    already = {} if rejudge else destination.judged([cid for _, _, cid, _ in pairs])
    summary = {**{s: 0 for s in model_judge.STATUSES}, "already_judged": 0, "marked": 0, "reexported": 0,
              "outside_conversation_2": 0, "errors": 0, "tokens": 0, "calls": 0, "second_round": 0}
    budget = cm["judge_token_budget"]
    # first, in path order, what each conversation needs without the model; the model ones become a queue
    plan, queue = [], []
    for day, pid, cid, path in pairs:
        P = restricted / layout.JUDGMENTS / day / pid / cid
        try:
            model_judge.recover(P)  # a swap a stopped run left halfway: P whole again before anything reads it
        except OSError:  # a swap the storage cannot finish now: this conversation waits, the others go on
            summary["errors"] += 1
            continue
        if already.get(cid) == (jp.JUDGE_VERSION, catalog_version):
            summary["already_judged"] += 1
            continue
        # a P consolidated with this run's pair of versions goes to the table first, even with the mark a later marked
        # attempt added to it (`judge_conversation` keeps a judgment and only adds the mark)
        if not rejudge and _p_of_version(P, catalog_version):
            summary["reexported"] += 1
            plan.append((P, pid, True))
            continue
        # the marker only counts with this run's pair of versions, and not in `rejudge` (`judge_conversation` redoes the P)
        if not rejudge and model_judge.mark_is_valid(P, catalog_version, budget):
            summary["marked"] += 1
            continue
        plan.append((P, pid, False))
        queue.append((P, pid, cid, path))
    consolidated = set()
    lock = threading.Lock()
    # one ceiling for the whole run, shared by the threads: each call reserves its estimate before it goes
    shared_budget = model_mod.TokenBudget(budget)
    pending = list(queue)
    while pending:
        batch, pending = pending[:concurrency], pending[concurrency:]

        def work(item):
            P, pid, cid, path = item
            own = model_mod.SharedUsage(usages, lock)
            conversation = model_judge.to_conversation_2(contract.read_jsonl(path), pid)
            if conversation is None:  # what is missing is not invented: it stays out, without calling the model
                return None, own
            try:
                return model_judge.judge_conversation(conversation, P, cid, model, shared_budget, cm["judges"],
                                                      system, catalog_dir, usages=own), own
            except Exception as e:
                e.own_usage = own  # what was already spent on it still counts
                raise
        stop = False
        ran_out = False
        for (P, pid, cid, _), (ok, value) in zip(batch, model_mod.run_batch(work, batch, concurrency)):
            # a failed judgment leaves the earlier P as it was (`judge_conversation` only swaps in a complete one)
            if stop:  # without a credential, the rest of the batch failed the same way; one that consolidated is
                continue  # exported on the next load from its P (`_p_of_version`)
            if not ok:
                if isinstance(value, model_mod.ModelMissingCredential):
                    summary["failure"] = type(value).__name__
                    stop = True
                    continue
                # a conversation that cannot be prepared does not stop the others; the message may carry an excerpt
                summary["errors"] += 1
                own = getattr(value, "own_usage", [])
                summary["tokens"] += sum(model_mod._spend(u) for u in own)
                summary["calls"] += sum(int(u.get("calls") or 0) for u in own)
                continue
            r, _own = value
            if r is None:
                summary["outside_conversation_2"] += 1
                continue
            summary[r["status"]] += 1
            for k in ("tokens", "calls", "second_round"):
                summary[k] += r[k]
            if r["status"] == model_judge.CONSOLIDATED:
                consolidated.add(P)
            ran_out = ran_out or r["status"] == model_judge.OVER_BUDGET
        if stop:
            break
        if ran_out and pending:  # the budget had no room for a call: the rest come back on the next load
            summary[model_judge.OVER_BUDGET] += len(pending)
            break
    rows = []
    for P, pid, reexported in plan:  # the rows in path order, whatever the timing of the calls
        if reexported or P in consolidated:
            rows += model_judge.rows_from_folder(P, pid, loaded_at, config["language"])
    return summary, rows, model_mod.sum_usage(usages[start:], model_judge.STAGE)


# ------------------------------------------------------------------------------------------------ discovery

# in <restricted>/discovery/: the `conversation_id` values that already had their turn in the sample (pessoas-1 of audit
# 0.12.2). Only a judged one (which may come up in the draw) and one that entered the sample by signal count as seen;
# one not yet judged becomes a candidate again in the next load. The list only keeps those still in the restricted
# storage.
DISCOVERY_SEEN = layout.SEEN_FILE
LEGACY_DISCOVERY_MARK = layout.LEGACY_LAST_DAY_FILE  # the earlier per-day marker: only for migration (what it covered counts as seen)


def _seen(base: Path, restricted: Path) -> set[str]:
    file_path, mark = base / DISCOVERY_SEEN, base / LEGACY_DISCOVERY_MARK
    if file_path.is_file():
        return set(file_path.read_bytes().decode("utf-8").split())
    if mark.is_file():
        last_day = mark.read_bytes().decode("utf-8").strip()
        return {a.stem for a in (restricted / layout.CONVERSATIONS).glob("*/*/*.jsonl")
                if _DAY.fullmatch(a.parent.parent.name) and a.parent.parent.name <= last_day}
    return set()


def restricted_conversations(restricted: Path, after: str | None = None) -> list[dict]:
    """The masked conversations that collection stored (`<restricted>/conversations/<day>/<person_id>/<conversation_id>.jsonl`),
    only from the day folders after `after`. The conversation's day is that of the first event with a time; without
    it, the folder's."""
    base, conversations = restricted / layout.CONVERSATIONS, []
    for folder in (sorted(base.iterdir()) if base.is_dir() else ()):
        if not folder.is_dir() or not _DAY.fullmatch(folder.name) or (after and folder.name <= after):
            continue
        for file_path in sorted(folder.glob("*/*.jsonl")):
            rows = _jsonl_rows(file_path.read_bytes())
            c = {"conversation_id": file_path.stem, "person_id": file_path.parent.name, "lines": rows}
            try:
                c["day"] = discovery.day_of(c)
            except ValueError:
                c["day"] = folder.name
            conversations.append(c)
    return conversations


def _pending(run_dir: Path, stage: str) -> int:
    """How many requests of the stage still have no answer in `responses/<stage>/`."""
    listing = (run_dir / f"{layout.REQUEST_LIST_PREFIX}{stage}.txt").read_bytes().decode("utf-8").splitlines()
    return sum(not (run_dir / layout.RESPONSES / stage / f"{Path(l.split(chr(9), 1)[1]).stem}.json").is_file()
               for l in listing if l.strip())


def _oldest_day(run_dir: Path, restricted: Path) -> dt.date:
    """The collection folder day of the oldest conversation in the run's sample, the same one part 11 uses to delete
    the conversation (`apply_retention`). A conversation that part 11 already deleted counts as expired, and a run with no
    readable sample expires right away (note from 7a: fails closed, because it is unknown when its text is from)."""
    folder_of = {a.stem: a.parent.parent.name for a in (restricted / layout.CONVERSATIONS).glob("*/*/*.jsonl")
                if _DAY.fullmatch(a.parent.parent.name)}
    try:
        read_data = json.loads((run_dir / layout.SAMPLE_FILE).read_bytes().decode("utf-8"))
        ids = [a["conversation_id"] for a in read_data] if isinstance(read_data, list) else []
    except (OSError, ValueError, KeyError, TypeError):
        ids = []
    if not ids:  # a run with an empty sample does not stay open: one with nothing sampled goes right away (`no_sample`)
        return dt.date.min
    if any(not isinstance(i, str) or i not in folder_of for i in ids):
        return dt.date.min
    return min(dt.date.fromisoformat(d) for d in [folder_of[i] for i in ids] + [run_dir.name])


def _discovery_part(destination, restricted: Path, salt, cat: list[dict], config: dict, loaded_at: str,
                      model=None, usages: list | None = None) -> tuple[dict, list]:
    """3e: (summary, usage). Advances the open discovery run as far as it can, or opens one with the conversations
    that arrived since the last sample. In manual mode (without `modelo`), each step stores the requests and stops
    until the session stores the answers; the next load continues from there. With `modelo`, all steps run in the
    load, and the usage goes to cost, in the `discovery` stage. Consolidation deletes the run (masked text) and tidies
    the drafts. An expired run already went in `apply_retention`, which runs first. Counts only. Phase 7 critique:
    `discovery_token_budget` applies to the whole load (the four steps summed) as one ceiling shared by the threads
    (`model.TokenBudget`: each request reserves its estimate before it goes); when it runs out, the run stops and
    continues in the next load, without paying again for what already has an answer. `usages` (the caller's list)
    receives each request's usage as soon as it returns."""
    usages = [] if usages is None else usages
    start = len(usages)
    language = config.get("language", texts_mod.DEFAULT)  # the agents write the draft, `why` and `reason` in it
    base = discovery.state_file(restricted).parent
    open_runs = sorted(p for p in (base / layout.RUNS).iterdir() if p.is_dir()) if (base / layout.RUNS).is_dir() else []
    summary: dict = {}
    if open_runs:
        run_dir = open_runs[0]
        conversations = restricted_conversations(restricted)
    else:
        seen = _seen(base, restricted)
        conversations = [c for c in restricted_conversations(restricted) if c["conversation_id"] not in seen]
        if not conversations:
            return {**summary, "step": "no_new_conversation"}, []
        run_dir = discovery.run_dir(restricted, loaded_at)
        julgadas = set(destination.judged([c["conversation_id"] for c in conversations]))
        summary["sample"] = discovery.prepare_observer(run_dir, conversations, julgadas, language)
        sample = run_dir / layout.SAMPLE_FILE
        sampled = {a["conversation_id"] for a in json.loads(sample.read_bytes().decode("utf-8"))} \
            if sample.is_file() else set()
        existing = {a.stem for a in (restricted / layout.CONVERSATIONS).glob("*/*/*.jsonl")}
        base.mkdir(parents=True, exist_ok=True)
        (base / DISCOVERY_SEEN).write_bytes("\n".join(sorted((seen | julgadas | sampled) & existing))
                                                  .encode("utf-8"))
        (base / LEGACY_DISCOVERY_MARK).unlink(missing_ok=True)
        if not summary["sample"]["sampled"]:
            shutil.rmtree(run_dir)
            return {**summary, "step": "no_sample"}, []
    names = [c["name"] for c in cat]
    teams = sorted({p.get("team_id") for p in destination.individual_tables()["person"] if p.get("team_id")})
    terms = discovery.forbidden_terms(teams, config.get("discovery"))
    # one ceiling for the whole load (the steps summed), shared by the threads of each step
    budget = model_mod.TokenBudget(config["discovery_token_budget"])

    def usage() -> list:
        return model_mod.sum_usage(usages[start:], STAGE_DISCOVERY)

    for stage in discovery.STAGES:
        if not (run_dir / f"{layout.REQUEST_LIST_PREFIX}{stage}.txt").is_file():
            if stage == "skeptic":
                discovery.prepare_skeptic(  # 3e-r1: the skeptic rewrites without them; in the critical pattern, the strict rule
                    run_dir, conversations, terms, discovery.strict_terms(teams, config.get("discovery")),
                    discovery.critical_types(config.get("discovery")), language)
            elif stage == "classifier":
                discovery.prepare_classifier(run_dir, conversations, cat,
                                              discovery.read_state(discovery.state_file(restricted)),
                                              terms, salt, language)
            elif stage == "merge":
                discovery.prepare_merge(run_dir, language)
        if model is not None:
            r = discovery.answer_with_model(run_dir, stage, model, budget, names, usages=usages,
                                            concurrency=(config.get("model") or {}).get("concurrency", 1))
            if r["summary"]["over_budget"]:  # the load's budget ran out: the run continues in the next one
                return {**summary, "step": f"budget {stage}",
                        "pending_requests": r["summary"]["over_budget"]}, usage()
        else:
            # 3e-r2: an answer that only fails on the long reason goes back to the session once
            missing = _pending(run_dir, stage) or discovery.ask_again(run_dir, stage, names)
            if missing:
                return {**summary, "step": f"waiting {stage}", "pending_requests": missing}, usage()
    summary["consolidated"] = discovery.consolidate(run_dir, destination, discovery.state_file(restricted), salt, names,
                                                   config.get("discovery"), loaded_at,
                                                   individual_texts=config.get("individual_texts", True),
                                                   freeze_days=config.get("month_freeze_days"))
    return {**summary, "step": "consolidated"}, usage()


# ------------------------------------------------------------------------------------------------ the cost

def _cost_part(destination, cost, model_usage, prices, config: dict, loaded_at: str,
                 restricted: Path | None, spent: dict | None = None) -> dict:
    """Y1: the run only adds to the month's total (in the restricted storage); the table receives only the months that
    close now. Without the restricted storage, nothing. Counts only in the summary. `spent` (that of `run`) is marked
    as soon as the usage enters the total: a failure after that (in the table) does not add it again."""
    if restricted is None:
        return {"rows": 0, "accumulated_in": None, "months_published": [], "no_restricted": True}
    month = None
    if cost is not None or model_usage:  # 3e: discovery usage adds up even in a run without collection
        cost = cost or {"people": [], "counts": {}}
        month = run_cost.accumulate(restricted, loaded_at, cost["people"], cost["counts"], model_usage)
    if spent is not None:
        spent["in_cost"] = True
    rows = run_cost.publish(restricted, loaded_at, prices, config["grace_days"],
                                   config["divergence_threshold"], config["min_group_size"])
    if rows:
        destination.write_cost(rows)
    return {"rows": len(rows), "accumulated_in": month, "months_published": sorted({l["month"] for l in rows}),
            "no_prices": prices is None}


# ------------------------------------------------------------------------------------------------ part 8

def months_to_publish(individual: dict, published_months) -> list[str]:
    """Every month (its last day, `YYYY-MM-DD`) that has a judged conversation in the individual tables, plus every
    month the company tables already have (`published_months`), in order. Each load recomputes all of them from what
    the tables have: the same tables give the same rows, and no month stays frozen without a number (a published month
    whose conversations left is recomputed too, and comes out without them)."""
    return sorted(set(aggregates.months_with_conversations(individual.get("judged_conversation", [])))
                  | {str(m)[:10] for m in published_months})


def _aggregates_part(destination, cat: list[dict], loaded_at: str, window_days: int = aggregates.WINDOW_DAYS,
                     k: int = aggregates.K) -> dict:
    """The company tables of every month of `months_to_publish`, written by `write_aggregates`."""
    individual = destination.individual_tables()
    months = months_to_publish(individual, destination.aggregate_months())
    data: dict[str, list] = {name: [] for name in people_tables.COMPANY}
    for month in months:
        for name, rows in aggregates.compute(individual, cat, month, loaded_at, window_days=window_days,
                                             k=k).items():
            data[name].extend(rows)
    destination.write_aggregates(months, data)
    return {"months": months, "rows": {n: len(v) for n, v in sorted(data.items())}}


def _audit_part(destination, restricted: Path, cat: list[dict], cfg: dict, loaded_at: str) -> dict:
    """The human audit of the judge (`audit.py`). With `individual_texts` off: the sample files go, the table is
    emptied and a fixed warning comes out. Otherwise: the expired month folders go, each sample follows the tables
    (deletion, retention of the excerpts), the due months get their sample, and the table is replaced with the
    comparison of the answers. An invalid answers file raises `audit.AnswersRefused` before the table is written.
    Counts only."""
    today = loaded_at[:10]
    expired = audit.expire(restricted, today, cfg["retention"]["texts_days"])
    if not cfg["individual_texts"]:
        deleted = audit.drop_samples(restricted)
        destination.write_judge_audit([])
        return {"warning": audit.TEXTS_OFF, "samples_deleted": deleted, "months_expired": expired}
    observations = destination.individual_tables()["person_behavior_observation"]
    changed = audit.prune(restricted, observations)
    built = []
    if cfg["audit_sample_size"]:
        built = audit.build_samples(restricted, observations, cat, today, cfg["audit_sample_size"],
                                    cfg["month_freeze_days"], cfg["retention"]["texts_days"], cfg["language"])
    rows = audit.rows(restricted, observations, cfg["min_group_size"], loaded_at)
    destination.write_judge_audit(rows)
    return {"samples_built": len(built), "items_changed": changed, "months_expired": expired, "rows": len(rows)}


def _action_effect_part(destination, cat: list[dict], cfg: dict, as_of: str, loaded_at: str) -> dict:
    """The effect of the enablement actions (`enablement.py`). Without the file, the table is emptied. Any failure
    (a refused file, with its fixed message in `enablement.ActionsRefused`, or anything else) empties the table too
    before raising: a row of an earlier load never stays, since it could still count a person deleted since. Counts
    only."""
    if cfg["enablement_actions"] is None:
        destination.write_action_effect([])
        return {"actions": 0}
    try:
        individual = destination.individual_tables()
        teams = {p["team_id"] for p in individual.get("person", []) if p.get("team_id")}
        actions = enablement.check(enablement.read(cfg["enablement_actions"]), teams, cat, as_of)
        rows = enablement.rows(actions, individual, cat, as_of, cfg["action_wait_days"], cfg["min_group_size"],
                               loaded_at)
    except Exception:
        destination.write_action_effect([])
        raise
    destination.write_action_effect(rows)
    return {"actions": len(rows), "by_status": {s: sum(r["status"] == s for r in rows) for s in enablement.STATUSES}}


# ------------------------------------------------------------------------------------------------ part 11

def apply_retention(restricted: Path, today: str, retention: dict) -> dict[str, int]:
    """Deletes the `<restricted>/<part>/<YYYY-MM-DD>` folders older than the part's deadline. The date is that of the
    folder name; what has no day name stays (and is not counted). First, the discovery runs whose oldest conversation
    has passed the conversations' deadline (J1 of 7a): the run's masked text does not outlast the source conversation,
    and goes here also when discovery does not run (closed roster, discovery turned off)."""
    limit_of = {layout.CONVERSATIONS: retention["conversations_days"], layout.QUERIES: retention["queries_days"],
                layout.JUDGMENTS: retention["conversations_days"]}
    today_d = dt.date.fromisoformat(today)
    runs = discovery.state_file(restricted).parent / layout.RUNS
    expired_runs = [p for p in (sorted(runs.iterdir()) if runs.is_dir() else ())
                if p.is_dir() and _DAY.fullmatch(p.name)
                and (today_d - _oldest_day(p, restricted)).days > retention["conversations_days"]]
    for p in expired_runs:
        shutil.rmtree(p)
    deleted = {"discovery_runs": len(expired_runs)}
    for part, days in limit_of.items():
        deleted[part] = 0
        base = restricted / part
        if not base.is_dir():
            continue
        for p in sorted(base.iterdir()):
            if not p.is_dir() or not _DAY.fullmatch(p.name):
                continue
            try:
                day = dt.date.fromisoformat(p.name)
            except ValueError:
                continue
            if (today_d - day).days > days:
                shutil.rmtree(p)
                deleted[part] += 1
    return deleted


# ------------------------------------------------------------------------------------------------ the run

def _store_usage_on_failure(spent: dict) -> None:
    """Phase 7 critique: the load stopped on an exception (an `DestinationError` after the judge, or another) before the
    cost added the model usage to the month's total. The usage the load spent (the judge's and discovery's) goes to
    the month's total now, without a person or count. The `model_usage` that came from outside stays with the caller,
    who can run again with it. A failure here does not replace the original exception."""
    if spent["in_cost"] or spent["restricted"] is None or spent["loaded_at"] is None:
        return
    usages = (model_mod.sum_usage(spent["judge"], model_judge.STAGE)
            + model_mod.sum_usage(spent["discovery"], STAGE_DISCOVERY))
    if not usages:
        return
    try:
        run_cost.accumulate(spent["restricted"], spent["loaded_at"], [], {}, usages)
    except Exception:  # the exception that counts is the original one
        pass


def run(destination, **k) -> dict:
    """The whole load (`_load`, which has the parameters and the summary). Phase 7 critique: if an exception escapes
    after the model answers, the usage already spent goes to the month's cost total before it propagates
    (`_store_usage_on_failure`)."""
    spent = {"restricted": None, "loaded_at": None, "judge": [], "discovery": [], "in_cost": False}
    try:
        return _load(destination, spent=spent, **k)
    except BaseException:
        _store_usage_on_failure(spent)
        raise


def _load(destination, *, synthetic_spec: str | None = None, input_path=None, as_of: str, catalog_dir=None,
           reread: bool = False, loaded_at: str | None = None, roster=None, sources=(), manual_dir=None,
           restricted=None, config: dict | None = None, rejudge: bool = False, salt=None,
           prices=None, model_usage=None, model=None, spent: dict | None = None, retry_rejected: bool = False) -> dict:
    """The whole load. `as_of` is the load's reference day (`YYYY-MM-DD`). Returns {sources: {source: {mark, skipped,
    rows, rejected, reasons}}, people, cost, semantics: [tables]} and, when they run, `roster`, `collection`,
    `discovery`, `aggregates`, `retention` and `failures` ({part: type}). `prices` is
    the already checked `prices/1` (`monitoring.cost`), or None; `model_usage`, the `uso` from the run's
    `model.judge_dossiers`, or None with no model turned on; `modelo`, the `model.Model` of discovery's automatic
    mode (without it, the manual one). Phase 4: without `modelo`, the configuration's applies (`config.model`, in
    `api` mode); and only in `api` mode does the judge run in the load (`_judge_part`, the `judge` source).
    `retry_rejected`: the admin asks again for the sessions `session_retry` rejected (they go back to waiting)."""
    dt.date.fromisoformat(as_of)  # an invalid date fails before any write
    if manual_dir and roster is None:  # B4 of 7a: the manual one brings real conversations; without a roster, nothing gets in
        raise ValueError("--manual requires the roster: without it, there is no way to know who is in scope; nothing was read")
    loaded_at = loaded_at or now_utc()
    if contract.utc_instant(loaded_at) is None:
        raise ValueError("loaded_at must be a date and time")
    cfg = _config(config)
    language = config_source.texts.language_of(cfg)  # a language outside the list is rejected before writing
    # phase 3: the source from the configuration is built only in the collection part (after the roster and the purge):
    # a rejected telemetry stops collection and nothing else (phase 3 critique)
    telemetry = cfg.get("telemetry") if not sources else None
    # salt follow-up (phase 3): the salt is read whenever there is a person to pseudonymize (the roster, with
    # collection), once, before everything; the failure closes the roster (nothing collected), without the error text
    salt_failure = None
    if salt is None and needs_salt(roster):
        try:
            salt = roster_mod.read_salt()
        except Exception as e:
            salt_failure = type(e).__name__
    # phase 4: in `api` mode, the configuration's model (the provider adapter; nothing is called here) judges and
    # answers discovery; a given `modelo` (the tests, with the test-double transport) applies in its place
    if model is None:
        model = model_mod.connect(cfg["model"])
    restricted = Path(restricted) if restricted is not None else None
    # a folder or file under an earlier name stops the load before any write: the admin renames it (`restricted_layout`)
    layout.check(restricted)
    if spent is None:
        spent = {"judge": [], "discovery": [], "in_cost": False}
    spent["restricted"], spent["loaded_at"] = restricted, loaded_at
    destination.prepare()
    cat = catalog.load(catalog_dir)
    version = cat[0]["catalog_version"]
    # the catalog goes in on every run, as its own source: it changes version without the input changing
    destination.write(SOURCE_CATALOG, f"catalog:{version}", loaded_at,
                   {"behavior_catalog": catalog.behavior_catalog_rows(catalog_dir)}, [])
    summary = {"sources": {}, "people": 0, "semantics": []}
    failures: dict[str, str] = {}
    roster_scope, link, closed, to_erase, requests = None, None, False, set(), set()
    if roster is not None and salt_failure:  # without the salt, nothing is pseudonymized: the roster closes
        failures["roster"], closed = salt_failure, True
    elif roster is not None:
        try:
            summary["roster"], link, roster_scope, to_erase, requests = _roster_part(destination, roster, salt,
                                                                                        loaded_at, restricted)
        except people_tables.DestinationError:
            raise
        except Exception as e:  # without a readable roster, nothing is collected or loaded
            failures["roster"], closed = type(e).__name__, True
    # B2-b.2: history purging follows the deletion log, with or without a roster, until confirmation; B5: a request
    # that started, did not finish and left the roster makes the job fail, at the end, after the other parts
    summary["purge"] = destination.clear_pending(loaded_at, None if closed else requests)
    cost = None
    if telemetry is not None and not closed:
        try:
            sources = config_source.build(telemetry, language=language)
        except Exception as e:  # the message may carry a mapping path: the type only
            failures["collection"] = type(e).__name__
    if sources and not closed:
        if link is None:
            failures["collection"] = "no roster: collection does not run"
        else:
            summary["collection"], cost = _collection_part(destination, list(sources), link, salt, cfg, loaded_at, version,
                                                    restricted, rejudge, retry_rejected)
            summary["source_failures"] = sorted(n for n, r in summary["collection"]["sources"].items() if "failure" in r)
    loads = []
    synthetic_rows: list[dict] = []
    if synthetic_spec:
        s, p, m = synthetic_parts(synthetic_spec)
        synthetic_rows = synthetic.generate(s, p, max_conversations=max_conversations_for_months(m), months=m)
        mark = f"synthetic:{s}:{p}" if m is None else f"synthetic:{s}:{p}:{m}"
        loads.append((SOURCE_SYNTHETIC, mark, synthetic_rows, True))
    if input_path:
        mark, rows = read_input(input_path)
        loads.append((SOURCE_INPUT, mark, rows, True))
    if manual_dir:
        mark, rows = read_manual(manual_dir)
        loads.append((SOURCE_MANUAL, mark, rows, False))
    judge_usage: list = []
    if cfg["model"]["mode"] == "api" and not closed:  # phase 4: the sessionless judge, over what collection stored
        if restricted is None or link is None:
            failures[SOURCE_JUDGE] = model_mod.text("job.judge.no_restricted", cfg["language"])
        else:
            try:
                summary[SOURCE_JUDGE], judge_rows, _ = _judge_part(
                    destination, restricted, model, cfg, loaded_at, version, roster_scope, rejudge, catalog_dir,
                    usages=spent["judge"])
            except people_tables.DestinationError:
                raise
            except Exception as e:  # the message may carry a masked excerpt: the type only
                failures[SOURCE_JUDGE], judge_rows = type(e).__name__, []
            # phase 7 critique: the usage comes from the list that receives each call, not from the return value
            # (which is lost on exception)
            judge_usage = model_mod.sum_usage(spent["judge"], model_judge.STAGE)
            if summary.get(SOURCE_JUDGE, {}).get("failure"):
                failures[SOURCE_JUDGE] = summary[SOURCE_JUDGE]["failure"]
            if judge_rows:
                content = b"".join(json.dumps(l, ensure_ascii=False, sort_keys=True).encode("utf-8") + b"\n"
                                    for l in judge_rows)
                loads.append((SOURCE_JUDGE, people_tables.mark_of(content), judge_rows, False))
    people: dict[str, str | None] = {}
    texts = {"masked": 0, "nulled_by_term": 0}
    for source, mark, consolidated, replace in loads:
        if closed and source != SOURCE_SYNTHETIC:
            continue
        skipped = not reread and destination.last_mark(source) == mark
        scope = None if source == SOURCE_SYNTHETIC else roster_scope
        data, rejected = people_tables.load_rows(consolidated, loaded_at, cat, source, scope)
        if not cfg["individual_texts"]:  # the key turned off: both texts come out null before any count
            texts["disabled"] = texts.get("disabled", 0) + people_tables.without_texts(
                data["person_behavior_observation"])
        # D117: the two texts, again through the mask and the terms (the roster's teams and the load's)
        teams = {t for t in (roster_scope or {}).values() if t} | \
            {o["team_id_at_time"] for o in data["person_behavior_observation"] if o["team_id_at_time"]}
        for k, v in observation_texts(data["person_behavior_observation"],
                                         discovery.forbidden_terms(sorted(teams), cfg.get("discovery"))).items():
            texts[k] += v
        # whoever asked for deletion does not come back through the input, in any run while the request is in the roster
        data = roster_mod.without_people(data, to_erase)
        if not replace and not rejudge:  # the manual one is incremental: a pair of versions already loaded does not come back
            already = destination.judged([c["conversation_id"] for c in data["judged_conversation"]])
            repeated = {c["conversation_id"] for c in data["judged_conversation"]
                         if already.get(c["conversation_id"]) == (c["judge_version"], c["catalog_version"])}
            data = {t: [l for l in v if l.get("conversation_id") not in repeated] if t != "person" else v
                     for t, v in data.items()}
        if not skipped:
            destination.write(source, mark, loaded_at, data, rejected, replace=replace)
        reasons: dict[str, int] = {}
        for r in rejected:
            reasons[r["reason"]] = reasons.get(r["reason"], 0) + 1
        summary["sources"][source] = {"mark": mark, "skipped": skipped,
                                   "rows": len(data["judged_conversation"])
                                   + len(data["person_behavior_observation"]),
                                   "rejected": len(rejected), "reasons": reasons}
        people.update({p["person_id"]: p["team_id"] for p in data["person"]})
        people.update({c["person_id"]: c["team_id_at_time"] for c in data["judged_conversation"]})
    summary["people"] = len(people)
    if any(texts.values()):
        summary["texts"] = texts
    discovery_usage: list = []
    if restricted is not None:  # before discovery: it neither advances an expired run nor samples an expired conversation
        summary["retention"] = apply_retention(restricted, loaded_at[:10], cfg["retention"])
    # D117 and D118: text retention before discovery (if it stops on a destination error, the expired ones are already
    # gone; aa, point 3) and again after, so the excerpt stored in this run also expires right away
    expired = _expire_texts(destination, cfg, loaded_at)
    if restricted is not None and roster is not None and not closed and cfg["discovery_enabled"]:
        # 3e: the salt and the deletion come from the roster
        try:
            # phase 7 ("limpar e atrasar"): deletion does not republish discovery on its own (the difference between
            # the two publications would isolate the person); the count without them comes out in the next
            # consolidation, together with what it brings
            summary["discovery"], _ = _discovery_part(destination, restricted, salt, cat, cfg, loaded_at, model,
                                                        usages=spent["discovery"])
        except people_tables.DestinationError:
            raise
        except Exception as e:  # the message may carry a masked excerpt: the type only
            failures["discovery"] = type(e).__name__
        # phase 7 critique: the usage of the steps that answered counts, even when a later step fails
        discovery_usage = model_mod.sum_usage(spent["discovery"], STAGE_DISCOVERY)
    elif synthetic_rows and restricted is None and roster is None:
        # D118: the discovery of the fictitious people, only in a destination with no real discovery (aa, point 5)
        try:
            summary["synthetic_discovery"] = _synthetic_discovery(destination, synthetic_rows, cfg, loaded_at)
        except people_tables.DestinationError:
            raise
        except Exception as e:
            failures["synthetic_discovery"] = type(e).__name__
    expired += _expire_texts(destination, cfg, loaded_at)
    if expired:
        summary["expired_texts"] = expired
    if not cfg["individual_texts"]:
        # the key turned off after the Installation already stored texts: what remained becomes null, on every run (the
        # row stays, with its closed values); with history on the platform, it disappears in `clear_history`, as in
        # retention
        erased = destination.clear_texts(people_tables.ALL_TEXTS)
        if erased:
            summary["disabled_texts"] = erased
    if restricted is not None:
        try:
            summary["audit"] = _audit_part(destination, restricted, cat, cfg, loaded_at)
        except people_tables.DestinationError:
            raise
        except audit.AnswersRefused as e:  # fixed text with the month folder names only
            failures["audit"] = str(e)
        except Exception as e:
            failures["audit"] = type(e).__name__
    try:
        summary["aggregates"] = _aggregates_part(destination, cat, loaded_at, cfg["aggregate_window_days"],
                                                 cfg["min_group_size"])
    except people_tables.DestinationError:
        raise
    except Exception as e:
        failures["aggregates"] = type(e).__name__
    try:
        summary["enablement"] = _action_effect_part(destination, cat, cfg, as_of, loaded_at)
    except people_tables.DestinationError:
        raise
    except enablement.ActionsRefused as e:  # fixed text: the entry number and the rule, never a value
        failures["enablement"] = str(e)
    except Exception as e:
        failures["enablement"] = type(e).__name__
    if destination.keeps_history:
        # phase 7: the version before each publication of the derived tables (which could count whoever asked for
        # deletion) disappears from history with retention, on every run; purging never forces retention to zero
        destination.clear_history(people_tables.PERSON_DERIVED)
        summary["derived_history"] = len(people_tables.PERSON_DERIVED)
    # 3e and phase 4: the `discovery` and `judge` stages add to the month's total
    usages = list(model_usage or []) + judge_usage + discovery_usage
    summary["cost"] = _cost_part(destination, cost, usages or None, prices, cfg, loaded_at, restricted, spent)
    summary["semantics"] = destination.apply_semantics(semantics.load(language=cfg["language"]))
    if failures:
        summary["failures"] = failures
    if summary["purge"].get(people_tables.INCOMPLETE_DELETION):
        summary["failure"] = (f"purge: {summary['purge'][people_tables.INCOMPLETE_DELETION]} "
                           f"{people_tables.INCOMPLETE_DELETION} (return the request to the roster)")
    return summary


# ------------------------------------------------------------------------------------------------ query

def check_request(request) -> dict:
    """The individual query request, complete: `person_id` (64 hex digits), `reason` (`dispute_on_request`),
    `request_ref`, `tables_read` (a list without repeats from `QUERY_TABLES`; goes to the log's `tables_read`
    column)
    and `reader_ref`. Anything missing, or anything extra, rejects without reading; the error carries no value."""
    fields = {"person_id", "reason", "request_ref", TABLES_READ, "reader_ref"}
    ok = (isinstance(request, dict) and set(request) == fields
          and isinstance(request["person_id"], str) and bool(_HEX64.fullmatch(request["person_id"]))
          and request["reason"] == people_tables.QUERY_REASON
          and isinstance(request["request_ref"], str) and bool(_REF.fullmatch(request["request_ref"]))
          and isinstance(request["reader_ref"], str) and bool(_REF.fullmatch(request["reader_ref"]))
          and isinstance(request[TABLES_READ], list) and bool(request[TABLES_READ])
          and len(set(map(str, request[TABLES_READ]))) == len(request[TABLES_READ])
          and all(t in people_tables.QUERY_TABLES for t in request[TABLES_READ]))
    if not ok:
        raise QueryRejected("the individual query needs the complete request: person_id, reason "
                               f"{people_tables.QUERY_REASON}, request_ref, tables_read from the list and reader_ref; "
                               "nothing was read")
    return request


def individual_query(destination, request, restricted, as_of: str | None = None) -> dict:
    """Logs the access in `individual_access_log` and only then reads; if logging fails, it does not read. The output
    goes to `<restricted>/queries/<day>/<person_id>/<access_id>.json`. Returns {access_id, file, rows: {table: n}}."""
    request = check_request(request)
    if restricted is None:
        raise QueryRejected("the individual query needs the restricted storage; nothing was read")
    layout.check(restricted)
    as_of = as_of or now_utc()
    if contract.utc_instant(as_of) is None:
        raise QueryRejected("as_of must be a date and time; nothing was read")
    access_id = secrets.token_hex(16)
    destination.log_access({"access_id": access_id, "person_id": request["person_id"], "reader_role": "enablement",
                              "reader_ref": request["reader_ref"], "reason": request["reason"],
                              "request_ref": request["request_ref"], "tables_read": ",".join(request[TABLES_READ]),
                              "accessed_at": as_of})
    read_rows = destination.read_individual(request["person_id"], request[TABLES_READ])
    folder = Path(restricted) / layout.QUERIES / as_of[:10] / request["person_id"]
    folder.mkdir(parents=True, exist_ok=True)
    file_path = folder / f"{access_id}.json"
    file_path.write_bytes(json.dumps(read_rows, ensure_ascii=False, indent=1).encode("utf-8") + b"\n")
    return {"access_id": access_id, "file": str(file_path), "rows": {t: len(v) for t, v in read_rows.items()}}


# ------------------------------------------------------------------------------------------------ command line

_LOCAL_DESTINATION = re.compile(r"([a-z][a-z0-9_]{0,39}):(.+)", re.S)


def local_destination(value: str):
    """The command-line destination, `<adapter>:<file>`: the adapter from `adapters/` that writes to a local
    file (the test double). The destination's name stays in the adapter, not here."""
    m = _LOCAL_DESTINATION.fullmatch(value or "")
    if not m:
        raise ValueError("the destination is <adapter>:<file>")
    import importlib
    try:
        module = importlib.import_module(f"adapters.{m.group(1)}")
    except ImportError:
        raise ValueError("the destination is not an adapter from adapters/") from None
    if not isinstance(getattr(module, "Adapter", None), type) \
            or not issubclass(module.Adapter, people_tables.Destination):
        raise ValueError("the destination is not an adapter from adapters/")
    return module.Adapter({"file": m.group(2), "free_text": "no"})


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Local load of the people tables, into a local destination (the test double).")
    p.add_argument("--destination", required=True, help="<adapter>:<file>, an adapter from adapters/")
    p.add_argument("--synthetic")
    p.add_argument("--input", dest="input_path")
    p.add_argument("--manual", dest="manual_dir")
    p.add_argument("--restricted")
    p.add_argument("--as-of", required=True)
    p.add_argument("--catalog", dest="catalog_dir")
    p.add_argument("--reread", action="store_true")
    return p.parse_args(argv)


def main(argv=None) -> int:
    a = parse_args(argv)
    try:
        summary = run(local_destination(a.destination), synthetic_spec=a.synthetic, input_path=a.input_path,
                      manual_dir=a.manual_dir, restricted=a.restricted, as_of=a.as_of, catalog_dir=a.catalog_dir,
                      reread=a.reread)
    except layout.LayoutError as e:  # fixed text with folder and file names only
        print(f"LOAD: failed ({e})", file=sys.stderr)
        return 2
    except (ValueError, OSError, people_tables.DestinationError) as e:
        print(f"LOAD: failed ({type(e).__name__})", file=sys.stderr)
        return 2
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    if "failure" in summary:
        print(f"LOAD: failed ({summary['failure']})", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

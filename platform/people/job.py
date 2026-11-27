"""The load of the people tables (M26, fronts 1c and 3b; architecture §7, parts 2, 4, 5, 8 and 11).

A **Platform** piece: runs with no open session, with the company credential, through a destination (`adapters/`).
In order, and each part fails without hiding the other (the failure goes to the summary with its type only):
1. `prepare`: creates the tables that do not exist (and fails on one of another owner, or of a previous version,
   without deleting);
2. the catalog: the `behavior_catalog` rows of this version, on every run, as the `catalog` source;
3. **the roster** (part 2, with `roster`): the salt from the environment, the people in scope, the `person` rows
   (§6.1) and the deletion requests (the module has no consent). Whoever asked for deletion leaves the four individual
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
   carry the identity), and the marker does not move;
5. **the cap and the budget** (part 5): at most `cap_per_person` conversations per person, in `conversation_id` order
   (which is already an HMAC: deterministic and with no date bias), and at most `conversation_budget` in the run. Stops
   without error and counts what was left out. What remains goes, masked, to `<restrito>/conversas/<dia>/`, for the
   judge; **the sessionless judge** (phase 4, only with `model.mode: api`): the restricted conversations not yet in
   the table with the pair of versions go to `modelo_juiz` (the inline dossier, the JSON answer checked as in the
   session, the second reading), up to `judge_token_budget`; the consolidated ones get in as the `judge` source,
   incremental, and the usage goes to cost, in the `judge` stage. In `session` mode (the default), nothing changes: the
   judge is the session's, and the load comes through `--manual`;
6. the consolidated sources, each with a marker: the **synthetic** (`--synthetic S:P`), the **input** (`--input`,
   which replaces what it brought before, C1) and the **manual** (`--manual <pasta>`: the `person-consolidated/1` files
   that the orchestrator session exported, loaded through the same path as the input, but incremental: nothing goes).
   With a roster, only the conversation of someone in the roster gets in (the other goes to the rejected ones as
   `not_in_roster`), and the team comes from it. D115: the **practice** (`practice`, `practice.py`), what the plugin
   published on the registry's practice branch, also incremental, with the marker at the tip commit; the project
   owner gets in through the roster or through the closed list of the test bridge, and without either nothing is
   read. D116 (2): with the roster and the restricted storage, the closing discovery from the same tip
   (`descoberta/`) waits in `<restrito>/fecho/` for the next discovery run, which takes it to the classifier;
7. the observed level of each person who got in, computed **over what the table has**;
8. **retention** (part 11), before discovery: deletes from the restricted storage the expired `<dia>` folders
   (`retention`, defaults of 30 days for conversations and 7 for queries) and the discovery runs whose oldest
   conversation has passed the conversations' deadline (J1 of 7a). The date comes from the folder name, never from the
   file's clock; and, with the restricted storage and the roster, **discovery** (3e, `discovery.py`): the open run
   advances as far as it can, or opens one with the conversations that arrived since the last sample
   (`_discovery_part`);
9. **the aggregates** (part 8): always recomputed from the individual tables (`destination.individual_tables()`), in the month
   of `as_of` and the previous one, and written by `write_aggregates`, which replaces those months' rows: deletion is
   reflected in the panel;
10. the cost (`run_cost.py`, D106 and Y1 of 7a): the run adds to the month's total, in the restricted storage,
   and only the months that close now go to `load_cost`; and the semantics (`semantics/`), applied by the destination.

Outside the run, **`individual_query`**: only with the complete request, logs the access before reading, and fails
closed.

The summary has counts only: no `person_id`, no conversation, no row value.

Local command line (the test double, an adapter from `adapters/` that writes to a file; the load on the platform
is `adapters/<plataforma>_job.py`):
`python -I job.py --destination <adaptador>:<arquivo> [--synthetic 7:20] [--input <consolidado.jsonl>]
 [--manual <pasta>] --as-of AAAA-MM-DD [--reread]`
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
import roster as roster_mod  # noqa: E402
import catalog  # noqa: E402
import contract  # noqa: E402
import run_cost  # noqa: E402
import discovery  # noqa: E402
import synthetic_discovery  # noqa: E402
import people_judge as jp  # noqa: E402
import mask  # noqa: E402
import model as model_mod  # noqa: E402
import model_judge  # noqa: E402
import observed_level  # noqa: E402
import practice as practice_mod  # noqa: E402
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
SOURCE_PRACTICE = "practice"
SOURCE_JUDGE = "judge"  # phase 4: what the sessionless judge judged in this load, incremental like the manual one
COLLECTION_PREFIX = "collection:"
STAGE_DISCOVERY = "discovery"  # the cost stage of discovery's model usage (`people_tables.COST_STAGES`)
JUDGE_VERSION = "people-2.0"  # that of the 1d engine (`people_judge.JUDGE_VERSION`)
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
           # off (`False`) when the Installation promises only summed numbers, like the BEP: both come out null, and
           # what was already stored becomes null in the run
           "individual_texts": True,
           # phase 7 ("limpar e atrasar"): the days, after a month ends, during which its aggregate is still
           # republished with new data; after that, the closed month freezes (`months_to_publish`). 7 by default: covers
           # the conversation that arrives late, and deletion never republishes on its own
           "month_freeze_days": 7,
           # the output language (`texts.LANGUAGES`); a key missing in `en.json` falls back to `pt`
           "language": texts_mod.DEFAULT}
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
_HEX64 = re.compile(r"[0-9a-f]{64}")
ACCESS_LOG = people_tables.ACCESS_LOG
# `julgamentos/<dia>/<pessoa_id>/`: the judge's working folder in manual mode (the dossier with the masked events and
# the finding), with the conversations' deadline (pessoas-5 of audit 0.12.2). D116 (2): `fecho/<dia>/<pessoa_id>/`, the
# closing discovery that arrived through the practice and waits for the next run, also with the conversations' deadline
RESTRICTED_PARTS = ("conversas", "consultas", "julgamentos", "fecho")
# the key of the individual query request; in the log row, the column is `tables_read`
TABLES_READ = "tables_read"
SOURCE_FAILURE = "the source failed; the adapter's message is not shown, because it may carry an identifier"


class QueryRejected(Exception):
    """The individual query does not run: the request is not complete. Nothing was read."""


def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def seed_and_people(text: str) -> tuple[int, int]:
    """`S:P` → (semente, pessoas), with both parts integers and people from 1 to 1000."""
    try:
        s, p = (int(x) for x in str(text).split(":"))
    except ValueError:
        raise ValueError("--synthetic deve ser semente:pessoas, dois inteiros") from None
    if not 1 <= p <= 1000:
        raise ValueError("--synthetic: pessoas de 1 a 1000")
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
        raise ValueError("--synthetic deve ser semente:pessoas ou semente:pessoas:meses, inteiros") from None
    if not 1 <= m <= synthetic.MAX_MONTHS:
        raise ValueError(f"--synthetic: meses de 1 a {synthetic.MAX_MONTHS}")
    return s, p, m


def max_conversations_for_months(months: int | None) -> int:
    """8 conversations per person in the usual 3 months; with more months, in the same proportion."""
    return 8 if months is None else max(8, -(-8 * months // 3))


def needs_salt(roster, practice) -> bool:
    """Whether the run has a person to pseudonymize: the roster (the people, the deletion requests and the source
    collection, which only runs with it) or the practice. The synthetic one uses its fictitious salt; the input and the
    manual one already arrive pseudonymized."""
    return roster is not None or bool(practice)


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
        raise ValueError("--manual: a pasta não tem nenhum consolidado (*.jsonl)")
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
            raise ValueError(f"retention.{key}: um inteiro de 1 em diante")
    if not isinstance(c["cap_per_person"], int) or c["cap_per_person"] < 1:
        raise ValueError("cap_per_person: um inteiro de 1 em diante")
    if c["conversation_budget"] is not None and (not isinstance(c["conversation_budget"], int)
                                                 or c["conversation_budget"] < 0):
        raise ValueError("conversation_budget: um inteiro de 0 em diante, ou nulo")
    if isinstance(c["grace_days"], bool) or not isinstance(c["grace_days"], int) or c["grace_days"] < 0:
        raise ValueError("grace_days: um inteiro de 0 em diante")
    if (isinstance(c["divergence_threshold"], bool) or not isinstance(c["divergence_threshold"], (int, float))
            or c["divergence_threshold"] < 0):
        raise ValueError("divergence_threshold: uma fração de 0 em diante (0.10 é 10%)")
    o = c["discovery_token_budget"]
    if o is not None and (isinstance(o, bool) or not isinstance(o, int) or o < 1):
        raise ValueError("discovery_token_budget: um inteiro de 1 em diante, ou nulo")
    c["model"] = model_mod.check_config(c["model"])
    if c["discovery_token_budget"] is None:  # phase 7 critique: the one from the model file, when the top-level one is missing
        c["discovery_token_budget"] = c["model"]["discovery_token_budget"]
    n = c["month_freeze_days"]
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        raise ValueError("month_freeze_days: um inteiro de 0 em diante")
    if not isinstance(c["individual_texts"], bool):
        raise ValueError("individual_texts: true (o trecho e o porquê de cada ocorrência) ou false (só números)")
    if not isinstance(c["discovery_enabled"], bool):
        raise ValueError("discovery_enabled: true or false")
    if c["language"] not in texts_mod.LANGUAGES:
        raise ValueError(texts_mod.text("job.config.language"))
    return c


def _levels(destination, people: dict[str, str | None], cat: list[dict], version: str, as_of: str,
           loaded_at: str) -> dict[str, int]:
    """Stores the observed level of each person (`{person_id: team_id}`) and returns the count per status."""
    per_person: dict[str, list] = {p: [] for p in people}
    conversations: dict[str, list] = {p: [] for p in people}
    for o in destination.observations(sorted(people)):
        per_person.setdefault(o["person_id"], []).append(o)
    for c in destination.conversations(sorted(people)):  # the window counts by judged_conversation, as in the session
        conversations.setdefault(c["person_id"], []).append(c)
    rows, count_by_status = [], {}
    for p, obs in sorted(per_person.items()):
        r = observed_level.compute(obs, cat, as_of, conversations=conversations.get(p))
        count_by_status[r["sample_status"]] = count_by_status.get(r["sample_status"], 0) + 1
        rows.append({"person_id": p, "computed_on": r["computed_on"], "observed_level": r["value"],
                       "sample_status": r["sample_status"], "conversations_in_window": r["conversations_in_window"],
                       "rule_version": r["rule_version"], "catalog_version": version,
                       "team_id_at_time": people.get(p), "loaded_at": loaded_at})
    destination.write_level(rows)
    return count_by_status


# ------------------------------------------------------------------------------------------------ part 2

def request_id(person_id: str, requested_on: str, salt) -> str:
    """N1 of 7a: same request, same id (32 hex digits), by HMAC with the pseudonym salt and a separate label, from the
    day of the deletion request (the roster's `erase`). Without the salt, there is no way back from the id to the
    person."""
    key = salt if isinstance(salt, bytes) else str(salt).encode("utf-8")
    return hmac.new(key, f"deletion|{person_id}|{requested_on}".encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def erase_from_restricted(restricted: Path, person_ids) -> int:
    """Removes the people's folders from the restricted storage (`<parte>/<dia>/<pessoa_id>`), in conversations and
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
    folder = restricted / "conversas" / day / conversation["person_id"]  # per person: deletion removes their folder
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{conversation['conversation_id']}.jsonl").write_bytes(
        b"".join(json.dumps(l, ensure_ascii=False).encode("utf-8") + b"\n" for l in conversation["lines"]))


def _collection_part(destination, sources, link, salt, config: dict, loaded_at: str, catalog_version: str,
                  restricted: Path | None, rejudge: bool) -> tuple[dict, dict]:
    """({fonte: resumo}, custo). A source that fails does not advance the marker and does not stop the others."""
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
        try:
            conversations, r = sources_interface.collect(source, {"start": start, "end": closed_until}, link, salt,
                                                    config, closed_until, config.get("names"),
                                                    config.get("forbidden"))
        except Exception as e:  # F3: the type and a fixed text; the marker does not move
            summary[name] = {"failure": type(e).__name__, "detail": SOURCE_FAILURE}
            continue
        already = {} if rejudge else destination.judged([c["conversation_id"] for c in conversations])
        new = [c for c in conversations if already.get(c["conversation_id"]) != (JUDGE_VERSION, catalog_version)]
        destination.write(name, closed_until, loaded_at, {}, r["rejected"])
        summary[name] = {**{k: v for k, v in r.items() if k != "rejected"}, "rejected": len(r["rejected"]),
                        "already_judged": len(conversations) - len(new)}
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
    """Phase 4, the `api` mode: (summary, `person-consolidated/1` lines, usage). Judges, through `modelo_juiz`, the
    masked conversations in the restricted storage (`conversas/<dia>/<pessoa_id>/<conversa_id>.jsonl`) that are not yet
    in the table with the same pair of versions, in path order, up to the run's `judge_token_budget`. The P of each
    one stays in `julgamentos/<dia>/<pessoa_id>/<conversa_id>/`, with the conversations' deadline and on the deletion
    path: one that consolidated and did not reach the table comes back only through export; one marked
    (`nao_terminou.txt`) with the same pair of versions does not go back to the judge, except in `rejudge` (a marker
    from another pair does not count). Without a credential, it stops (`failure`), and what was already judged goes on
    to the load. Counts only in the summary. Phase 7 critique: a cut or refused answer marks the conversation
    (`no_end`), and so does one that does not fit in the run's whole budget (`larger_than_budget`): neither comes
    back paid on every load nor blocks the queue. `usages` (the caller's list) receives each call's usage as soon as it
    returns: the spending is not lost if the load stops afterwards."""
    usages = [] if usages is None else usages
    start = len(usages)
    cm = config["model"]
    concurrency = cm.get("concurrency", 1)
    system = model_judge.judge_system_prompt(config["language"])
    pairs = [(a.parent.parent.name, a.parent.name, a.stem, a)
             for a in sorted((restricted / "conversas").glob("*/*/*.jsonl"))
             if _DAY.fullmatch(a.parent.parent.name) and a.parent.name in roster_scope and _HEX64.fullmatch(a.stem)]
    already = {} if rejudge else destination.judged([cid for _, _, cid, _ in pairs])
    summary = {**{s: 0 for s in model_judge.STATUSES}, "already_judged": 0, "marked": 0, "reexported": 0,
              "outside_conversation_2": 0, "errors": 0, "tokens": 0, "calls": 0, "second_round": 0}
    budget = cm["judge_token_budget"]
    # first, in path order, what each conversation needs without the model; the model ones become a queue
    plan, queue = [], []
    for day, pid, cid, path in pairs:
        if already.get(cid) == (jp.JUDGE_VERSION, catalog_version):
            summary["already_judged"] += 1
            continue
        P = restricted / "julgamentos" / day / pid / cid
        # the marker only counts with this run's pair of versions, and not in `rejudge` (`judge_conversation` redoes the P)
        if not rejudge and model_judge.mark_is_valid(P, catalog_version, budget):
            summary["marked"] += 1
            continue
        if not rejudge and _p_of_version(P, catalog_version):
            summary["reexported"] += 1
            plan.append((P, pid, True))
            continue
        plan.append((P, pid, False))
        queue.append((P, pid, cid, path))
    consolidated = set()
    lock = threading.Lock()
    pending = list(queue)
    while pending:
        remaining = None if budget is None else budget - summary["tokens"]
        if remaining is not None and remaining <= 0:
            summary[model_judge.OVER_BUDGET] += len(pending)
            break
        batch, pending = pending[:concurrency], pending[concurrency:]

        def work(item, remaining=remaining):
            P, pid, cid, path = item
            own = model_mod.SharedUsage(usages, lock)
            conversation = model_judge.to_conversation_2(contract.read_jsonl(path), pid)
            if conversation is None:  # what is missing is not invented: it stays out, without calling the model
                return None, own
            try:
                return model_judge.judge_conversation(conversation, P, cid, model, remaining, cm["judges"], system,
                                                      catalog_dir, whole_budget=remaining == budget, usages=own), own
            except Exception as e:
                e.own_usage = own  # what was already spent on it still counts
                raise
        stop = False
        for (P, pid, cid, _), (ok, value) in zip(batch, model_mod.run_batch(work, batch, concurrency)):
            if stop:  # without a credential, the rest of the batch failed the same way
                shutil.rmtree(P, ignore_errors=True)
                continue
            if not ok:
                shutil.rmtree(P, ignore_errors=True)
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
        if stop:
            break
    rows = []
    for P, pid, reexported in plan:  # the rows in path order, whatever the timing of the calls
        if reexported or P in consolidated:
            rows += model_judge.rows_from_folder(P, pid, loaded_at, config["language"])
    return summary, rows, model_mod.sum_usage(usages[start:], model_judge.STAGE)


# ----------------------------------------------------------------------------------------------- the practice (D115)

def _practice_part(destination, practice: dict, link, salt, reread: bool, rejections: dict, restricted: Path | None = None,
                   to_erase=(), loaded_at: str = "", closing: dict | None = None, critical=None) -> tuple:
    """The practice load, (fonte, marca, consolidado, substituir), incremental. The same tip is not read again
    (without `reread`). The project owner gets in through the roster (`link`) or, without it, through the closed list
    `accounts`. The per-file rejections go to `recusas[pratica]`. D116 (2): with `restricted` (only with a roster: without
    it, discovery does not run), the closing discovery from the same tip goes to
    `<restrito>/fecho/<dia>/<pessoa_id>/`, and the counts, to `fecho`."""
    origin = practice["origin"]
    if hasattr(origin, "check_access"):  # T6c: a credential that cannot see the branch does not become "sem branch"
        origin.check_access()
    tip = origin.tip()
    mark = practice_mod.mark(tip)
    if not reread and destination.last_mark(SOURCE_PRACTICE) == mark:
        return SOURCE_PRACTICE, mark, [], False
    identity_of = link.canonical if link is not None else practice_mod.identities_from_list(practice["accounts"])
    # C2 of 7a (D115): with the roster, a conversation from before the observation start is left out, as in collection
    since_of = link.since if link is not None else None
    salt = salt if salt is not None else roster_mod.read_salt()
    rows, rejections[SOURCE_PRACTICE] = practice_mod.read(origin, identity_of, salt, tip, since_of)
    if restricted is not None and closing is not None:
        closing.update(_store_closing(restricted, *practice_mod.read_closing(origin, identity_of, salt, tip, since_of),
                                    to_erase, loaded_at, critical))
    return SOURCE_PRACTICE, mark, rows, False


# D116 (2): in <restrito>/descoberta/, the closing `conversation_id` values already stored. A new tip rereads the whole
# branch: without the list, the same conversation would enter the run again and count twice
CLOSING_SEEN = "fecho-vistas.txt"


def _closing_day(e: dict, loaded_at: str) -> str:
    """S3 of the D116 scope critique: the day of a closing conversation is the file's `day` (the conversation's), like
    that of the collection folder; never after the day it arrived (a `day` in the future does not stretch the
    deadline)."""
    day = e.get("day")
    return min(day, loaded_at[:10]) if isinstance(day, str) and _DAY.fullmatch(day) else loaded_at[:10]


def _store_closing(restricted: Path, entries: list[dict], rejections: list[str], to_erase, loaded_at: str,
                   critical=None) -> dict:
    """Stores the closing conversations not yet seen, per person (deletion removes their folder), and returns counts
    only. Whoever asked for deletion does not get in. S2 of D116: a candidate of critical risk (`critical`, the
    Installation's) does not reach the restricted storage; it stays only in `held_by_risk`. S3: the folder is that
    of the conversation's day (`_closing_day`), and the conversations' deadline counts from there."""
    critical = discovery.critical_types() if critical is None else critical
    file_path = discovery.state_file(restricted).parent / CLOSING_SEEN
    seen = set(file_path.read_bytes().decode("utf-8").split()) if file_path.is_file() else set()
    new = [discovery.hold_critical(e, critical) for e in entries
             if e["conversation_id"] not in seen and e["person_id"] not in set(to_erase)]
    for e in new:
        folder = restricted / "fecho" / _closing_day(e, loaded_at) / e["person_id"]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{e['conversation_id']}.json").write_bytes(json.dumps(e, ensure_ascii=False).encode("utf-8") + b"\n")
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_bytes("\n".join(sorted(seen | {e["conversation_id"] for e in new})).encode("utf-8"))
    reasons: dict[str, int] = {}
    for r in rejections:
        reasons[r] = reasons.get(r, 0) + 1
    return {"read": len(entries), "stored": len(new), "rejected": len(rejections), "reasons": reasons,
            "held_by_risk": sum(int(e["count"].get("held_by_risk") or 0) for e in new)}


def pending_closing(restricted: Path) -> tuple[list[dict], list[Path]]:
    """D116 (2): (the closing conversations waiting for the run, their files). Each one carries `arrived`, the folder's
    day (S3: the conversation's, `_closing_day`), which counts its deadline in the run (`_oldest_day`)."""
    entries, files = [], []
    for a in sorted((restricted / "fecho").glob("*/*/*.json")):
        if _DAY.fullmatch(a.parent.parent.name):
            entries.append({**json.loads(a.read_bytes().decode("utf-8")), "arrived": a.parent.parent.name})
            files.append(a)
    return entries, files


# ------------------------------------------------------------------------------------------------ discovery

# in <restrito>/descoberta/: the `conversation_id` values that already had their turn in the sample (pessoas-1 of audit
# 0.12.2). Only a judged one (which may come up in the draw) and one that entered the sample by signal count as seen;
# one not yet judged becomes a candidate again in the next load. The list only keeps those still in the restricted
# storage.
DISCOVERY_SEEN = "vistas.txt"
LEGACY_DISCOVERY_MARK = "ultimo_dia.txt"  # the earlier per-day marker: only for migration (what it covered counts as seen)


def _seen(base: Path, restricted: Path) -> set[str]:
    file_path, mark = base / DISCOVERY_SEEN, base / LEGACY_DISCOVERY_MARK
    if file_path.is_file():
        return set(file_path.read_bytes().decode("utf-8").split())
    if mark.is_file():
        last_day = mark.read_bytes().decode("utf-8").strip()
        return {a.stem for a in (restricted / "conversas").glob("*/*/*.jsonl")
                if _DAY.fullmatch(a.parent.parent.name) and a.parent.parent.name <= last_day}
    return set()


def restricted_conversations(restricted: Path, after: str | None = None) -> list[dict]:
    """The masked conversations that collection stored (`<restrito>/conversas/<dia>/<pessoa_id>/<conversa_id>.jsonl`),
    only from the day folders after `after`. The conversation's day is that of the first event with a time; without
    it, the folder's."""
    base, conversations = restricted / "conversas", []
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
    """How many requests of the stage still have no answer in `respostas/<etapa>/`."""
    listing = (run_dir / f"pedidos-{stage}.txt").read_bytes().decode("utf-8").splitlines()
    return sum(not (run_dir / "respostas" / stage / f"{Path(l.split(chr(9), 1)[1]).stem}.json").is_file()
               for l in listing if l.strip())


def _oldest_day(run_dir: Path, restricted: Path) -> dt.date:
    """The collection folder day of the oldest conversation in the run's sample, the same one part 11 uses to delete
    the conversation (`apply_retention`). A conversation that part 11 already deleted counts as expired, and a run with no
    readable sample expires right away (note from 7a: fails closed, because it is unknown when its text is from)."""
    folder_of = {a.stem: a.parent.parent.name for a in (restricted / "conversas").glob("*/*/*.jsonl")
                if _DAY.fullmatch(a.parent.parent.name)}
    try:
        read_data = json.loads((run_dir / "amostra.json").read_bytes().decode("utf-8"))
        ids = [a["conversation_id"] for a in read_data] if isinstance(read_data, list) else []
    except (OSError, ValueError, KeyError, TypeError):
        ids = []
    # D116 (2), S3 of 7a: the run's closing counts from the conversation's day (the file's `day`), never after the day
    # of the `fecho/<dia>` folder where it waited, like the collection conversation; with no readable day, the run
    # expires right away
    arrivals = [dt.date.fromisoformat(_closing_day(e, e["arrived"])) if isinstance(e.get("arrived"), str)
                and _DAY.fullmatch(e["arrived"]) else dt.date.min for e in discovery.read_closing(run_dir)]
    if not ids and arrivals:
        return min(arrivals + [dt.date.fromisoformat(run_dir.name)])
    if not ids:  # a run with an empty sample does not stay open: one with nothing sampled goes right away (`no_sample`)
        return dt.date.min
    if any(not isinstance(i, str) or i not in folder_of for i in ids):
        return dt.date.min
    return min([dt.date.fromisoformat(d) for d in [folder_of[i] for i in ids] + [run_dir.name]] + arrivals)


def _discovery_part(destination, restricted: Path, salt, cat: list[dict], config: dict, loaded_at: str,
                      model=None, usages: list | None = None) -> tuple[dict, list]:
    """3e: (summary, usage). Advances the open discovery run as far as it can, or opens one with the conversations
    that arrived since the last sample. In manual mode (without `modelo`), each step stores the requests and stops
    until the session stores the answers; the next load continues from there. With `modelo`, all steps run in the
    load, and the usage goes to cost, in the `discovery` stage. Consolidation deletes the run (masked text) and tidies
    the drafts. An expired run already went in `apply_retention`, which runs first. Counts only. Phase 7 critique:
    `discovery_token_budget` applies to the whole load (the four steps summed); when it runs out, the run stops and
    continues in the next load, without paying again for what already has an answer. `usages` (the caller's list)
    receives each request's usage as soon as it returns."""
    usages = [] if usages is None else usages
    start = len(usages)
    language = config.get("language", texts_mod.DEFAULT)  # the agents write the draft, `why` and `reason` in it
    base = discovery.state_file(restricted).parent
    open_runs = sorted(p for p in (base / "rodadas").iterdir() if p.is_dir()) if (base / "rodadas").is_dir() else []
    summary: dict = {}
    if open_runs:
        run_dir = open_runs[0]
        conversations = restricted_conversations(restricted)
    else:
        seen = _seen(base, restricted)
        conversations = [c for c in restricted_conversations(restricted) if c["conversation_id"] not in seen]
        closing, closing_files = pending_closing(restricted)
        if not conversations and not closing:
            return {**summary, "step": "no_new_conversation"}, []
        run_dir = discovery.run_dir(restricted, loaded_at)
        julgadas = set(destination.judged([c["conversation_id"] for c in conversations]))
        summary["sample"] = discovery.prepare_observer(run_dir, conversations, julgadas, language)
        if closing:  # D116 (2): the closing goes to the run that opens, without observer or skeptic (the session already did them)
            discovery.write_closing(run_dir, closing)
            for a in closing_files:
                a.unlink()
            summary["closing"] = len(closing)
        sample = run_dir / "amostra.json"
        sampled = {a["conversation_id"] for a in json.loads(sample.read_bytes().decode("utf-8"))} \
            if sample.is_file() else set()
        existing = {a.stem for a in (restricted / "conversas").glob("*/*/*.jsonl")}
        base.mkdir(parents=True, exist_ok=True)
        (base / DISCOVERY_SEEN).write_bytes("\n".join(sorted((seen | julgadas | sampled) & existing))
                                                  .encode("utf-8"))
        (base / LEGACY_DISCOVERY_MARK).unlink(missing_ok=True)
        if not summary["sample"]["sampled"] and not closing:
            shutil.rmtree(run_dir)
            return {**summary, "step": "no_sample"}, []
    names = [c["name"] for c in cat]
    teams = sorted({p.get("team_id") for p in destination.individual_tables()["person"] if p.get("team_id")})
    terms = discovery.forbidden_terms(teams, config.get("discovery"))
    budget = config["discovery_token_budget"]

    def usage() -> list:
        return model_mod.sum_usage(usages[start:], STAGE_DISCOVERY)

    for stage in discovery.STAGES:
        if not (run_dir / f"pedidos-{stage}.txt").is_file():
            if stage == "skeptic":
                discovery.prepare_skeptic(  # 3e-r1: the skeptic rewrites without them; in the critical pattern, the strict rule
                    run_dir, conversations, terms, discovery.strict_terms(teams, config.get("discovery")),
                    discovery.critical_types(config.get("discovery")), language)
            elif stage == "classifier":
                discovery.prepare_classifier(run_dir, conversations, cat,
                                              discovery.read_state(discovery.state_file(restricted)),
                                              terms, salt, discovery.critical_types(config.get("discovery")),
                                              language)
            elif stage == "merge":
                discovery.prepare_merge(run_dir, language)
        if model is not None:
            remaining = None if budget is None else budget - sum(model_mod._spend(u) for u in usages[start:])
            r = discovery.answer_with_model(run_dir, stage, model, remaining, names, usages=usages,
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
                                   config["divergence_threshold"])
    if rows:
        destination.write_cost(rows)
    return {"rows": len(rows), "accumulated_in": month, "months_published": sorted({l["month"] for l in rows}),
            "no_prices": prices is None}


# ------------------------------------------------------------------------------------------------ part 8

def months_to_publish(as_of: str, new_days, published_months, freeze_days: int) -> tuple[list, dict[str, str]]:
    """Phase 7 ("limpar e atrasar", product owner's decision): which of the two months (the previous one and that of
    `as_of`) are published in this run, and why the others stay. In order:
    - a month never published (`published_months`, the `month` values the table already has) goes out: there is no earlier
      version to compare;
    - a month closed more than `freeze_days` days ago (from its end to `as_of`) is frozen: it is never republished,
      neither with new data nor after a deletion;
    - an open month is only republished together with new data: some conversation stored in this run (`new_days`)
      within its window (the 90 days ending at the end of the month). Deletion, a team change and leaving the roster,
      on their own, do not republish: the count changes in the next publication, mixed with what it brings.
    Returns ([the end date of each month to publish], {month: reason for staying}). Discovery freezes the variations'
    months by the same rule (`frozen`, in `discovery.publish`)."""
    today = dt.date.fromisoformat(as_of[:10])
    end = aggregates.month_end(as_of[:7])
    days = sorted({dt.date.fromisoformat(str(d)[:10]) for d in new_days})
    out_months, held = [], {}
    for month in (aggregates.months_before(end, 1), end):
        start = month - dt.timedelta(days=aggregates.WINDOW_DAYS)
        if month.isoformat() not in published_months:
            out_months.append(month)
        elif (today - month).days > freeze_days:
            held[month.isoformat()] = "frozen"
        elif any(start <= d <= month for d in days):
            out_months.append(month)
        else:
            held[month.isoformat()] = "no_new_data"
    return out_months, held


def _aggregates_part(destination, cat: list[dict], as_of: str, loaded_at: str, focus=(),
                     focus_origin: str | None = None, new_days=(), freeze_days: int = 0) -> dict:
    """The months that `months_to_publish` releases; `company_training_focus`, with no month and no person, on every
    run."""
    months, held = months_to_publish(as_of, new_days, set(destination.aggregate_months()), freeze_days)
    individual = destination.individual_tables() if months else None
    data: dict[str, list] = {"company_training_focus": aggregates.focus_rows(focus, focus_origin, loaded_at)}
    for month in months:
        for name, rows in aggregates.compute(individual, cat, month.isoformat(), loaded_at, focus,
                                               focus_origin).items():
            if name != "company_training_focus":  # the front has no month: already above
                data.setdefault(name, []).extend(rows)
    destination.write_aggregates([m.isoformat() for m in months], data)
    return {"months": [m.isoformat() for m in months], "months_held": held,
            "rows": {n: len(v) for n, v in sorted(data.items())}}


# ------------------------------------------------------------------------------------------------ part 11

def apply_retention(restricted: Path, today: str, retention: dict) -> dict[str, int]:
    """Deletes the `<restrito>/<parte>/<AAAA-MM-DD>` folders older than the part's deadline. The date is that of the
    folder name; what has no day name stays (and is not counted). First, the discovery runs whose oldest conversation
    has passed the conversations' deadline (J1 of 7a): the run's masked text does not outlast the source conversation,
    and goes here also when discovery does not run (closed roster, discovery turned off)."""
    limit_of = {"conversas": retention["conversations_days"], "consultas": retention["queries_days"],
                 "julgamentos": retention["conversations_days"], "fecho": retention["conversations_days"]}
    today_d = dt.date.fromisoformat(today)
    runs = discovery.state_file(restricted).parent / "rodadas"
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
           restricted=None, config: dict | None = None, rejudge: bool = False, salt=None, focus=None,
           prices=None, model_usage=None, model=None, practice=None, spent: dict | None = None) -> dict:
    """The whole load. `practice` (D115): {origem, contas?}, the origin of the practice branch (in the format of the
    conduct `Origin`) and, without a roster, the closed list {conta: identidade}. Returns {fontes: {fonte: {marca,
    pulada, linhas, recusadas, motivos}}, pessoas, niveis: {situação: quantas}, custo, semantica: [tabelas]} and, when
    they run, `roster`, `coleta`, `descoberta`, `agregados`, `retention` and `failures` ({parte: tipo}). `prices` is
    the already checked `prices/1` (`monitoring.cost`), or None; `model_usage`, the `uso` from the run's
    `model.judge_dossiers`, or None with no model turned on; `modelo`, the `model.Model` of discovery's automatic
    mode (without it, the manual one). Phase 4: without `modelo`, the configuration's applies (`config.model`, in
    `api` mode); and only in `api` mode does the judge run in the load (`_judge_part`, the `judge` source)."""
    dt.date.fromisoformat(as_of)  # an invalid date fails before any write
    if manual_dir and roster is None:  # B4 of 7a: the manual one brings real conversations; without a roster, nothing gets in
        raise ValueError("--manual exige o cadastro: sem ele, não há como saber quem está no escopo; nada foi lido")
    if practice and roster is None and not (practice.get("accounts") or {}):  # D115: closes like the manual one
        raise ValueError("a prática exige o cadastro ou a lista de contas da ponte de teste; nada foi lido")
    loaded_at = loaded_at or now_utc()
    if contract.utc_instant(loaded_at) is None:
        raise ValueError("loaded_at deve ser uma data e hora")
    cfg = _config(config)
    language = config_source.texts.language_of(cfg)  # a language outside the list is rejected before writing
    # phase 3: the source from the configuration is built only in the collection part (after the roster and the purge):
    # a rejected telemetry stops collection and nothing else (phase 3 critique)
    telemetry = cfg.get("telemetry") if not sources else None
    # salt follow-up (phase 3): the salt is read whenever there is a person to pseudonymize (the roster, with
    # collection, or the practice), once, before everything; the failure closes the roster (nothing collected) and the
    # practice, without the error text
    salt_failure = None
    if salt is None and needs_salt(roster, practice):
        try:
            salt = roster_mod.read_salt()
        except Exception as e:
            salt_failure = type(e).__name__
    # phase 4: in `api` mode, the configuration's model (the provider adapter; nothing is called here) judges and
    # answers discovery; a given `modelo` (the tests, with the test-double transport) applies in its place
    if model is None:
        model = model_mod.connect(cfg["model"])
    restricted = Path(restricted) if restricted is not None else None
    if spent is None:
        spent = {"judge": [], "discovery": [], "in_cost": False}
    spent["restricted"], spent["loaded_at"] = restricted, loaded_at
    destination.prepare()
    cat = catalog.load(catalog_dir)
    version = cat[0]["catalog_version"]
    # the catalog goes in on every run, as its own source: it changes version without the input changing
    destination.write(SOURCE_CATALOG, f"catalog:{version}", loaded_at,
                   {"behavior_catalog": catalog.behavior_catalog_rows(catalog_dir)}, [])
    summary = {"sources": {}, "people": 0, "levels": {}, "semantics": []}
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
                                                    restricted, rejudge)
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
    source_rejections: dict[str, list[str]] = {}
    if practice and not closed:
        closing: dict = {}
        try:
            loads.append(_practice_part(destination, practice, link, salt, reread, source_rejections,
                                         restricted if roster is not None else None, to_erase, loaded_at, closing,
                                         discovery.critical_types(cfg.get("discovery"))))
            if closing:
                summary["closing"] = closing
        except people_tables.DestinationError:
            raise
        except Exception as e:  # F3: the origin's message may carry a path or an account; the type only
            failures[SOURCE_PRACTICE] = type(e).__name__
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
    new_days: set = set()  # phase 7: the days of the conversations stored in this run (what releases an open month)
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
        # D115: the rejection of a whole practice file, after the lines (the rejected row's key is source, marker, line)
        rejected += [{"line": len(consolidated) + i, "reason": m}
                      for i, m in enumerate(source_rejections.get(source, []), 1)]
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
            new_days.update(c["day"] for c in data["judged_conversation"] if c.get("day"))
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
    summary["levels"] = _levels(destination, people, cat, version, as_of, loaded_at)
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
    try:
        focus_read, focus_origin = (aggregates.read_focus(focus, cat)[0], "installation") if focus else ((), None)
        summary["aggregates"] = _aggregates_part(destination, cat, as_of, loaded_at, focus_read, focus_origin,
                                               sorted(new_days), cfg["month_freeze_days"])
    except people_tables.DestinationError:
        raise
    except Exception as e:
        failures["aggregates"] = type(e).__name__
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
        raise QueryRejected("a consulta individual precisa do pedido completo: person_id, reason "
                               f"{people_tables.QUERY_REASON}, request_ref, tables_read da lista e reader_ref; "
                               "nada foi lido")
    return request


def individual_query(destination, request, restricted, as_of: str | None = None) -> dict:
    """Logs the access in `individual_access_log` and only then reads; if logging fails, it does not read. The output
    goes to `<restrito>/consultas/<dia>/<acesso_id>.json`. Returns {acesso_id, arquivo, linhas: {tabela: n}}."""
    request = check_request(request)
    if restricted is None:
        raise QueryRejected("a consulta individual precisa do armazenamento restrito; nada foi lido")
    as_of = as_of or now_utc()
    if contract.utc_instant(as_of) is None:
        raise QueryRejected("as_of deve ser uma data e hora; nada foi lido")
    access_id = secrets.token_hex(16)
    destination.log_access({"access_id": access_id, "person_id": request["person_id"], "reader_role": "enablement",
                              "reader_ref": request["reader_ref"], "reason": request["reason"],
                              "request_ref": request["request_ref"], "tables_read": ",".join(request[TABLES_READ]),
                              "accessed_at": as_of})
    read_rows = destination.read_individual(request["person_id"], request[TABLES_READ])
    folder = Path(restricted) / "consultas" / as_of[:10] / request["person_id"]
    folder.mkdir(parents=True, exist_ok=True)
    file_path = folder / f"{access_id}.json"
    file_path.write_bytes(json.dumps(read_rows, ensure_ascii=False, indent=1).encode("utf-8") + b"\n")
    return {"access_id": access_id, "file": str(file_path), "rows": {t: len(v) for t, v in read_rows.items()}}


# ------------------------------------------------------------------------------------------------ command line

_LOCAL_DESTINATION = re.compile(r"([a-z][a-z0-9_]{0,39}):(.+)", re.S)


def local_destination(value: str):
    """The command-line destination, `<adaptador>:<arquivo>`: the adapter from `adapters/` that writes to a local
    file (the test double). The destination's name stays in the adapter, not here."""
    m = _LOCAL_DESTINATION.fullmatch(value or "")
    if not m:
        raise ValueError("o destino é <adaptador>:<arquivo>")
    import importlib
    try:
        module = importlib.import_module(f"adapters.{m.group(1)}")
    except ImportError:
        raise ValueError("o destino não é um adaptador de adapters/") from None
    if not isinstance(getattr(module, "Adapter", None), type) \
            or not issubclass(module.Adapter, people_tables.Destination):
        raise ValueError("o destino não é um adaptador de adapters/")
    return module.Adapter({"file": m.group(2), "free_text": "no"})


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Carga local das tabelas de pessoas, num destino local (o dublê).")
    p.add_argument("--destination", required=True, help="<adaptador>:<arquivo>, um adaptador de adapters/")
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

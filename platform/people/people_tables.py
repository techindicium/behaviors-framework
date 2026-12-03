"""The people tables (M26, front 1c; architecture §6, D-P23): columns, keys, the load rows and the destination
interface. Agnostic: the data platform's name only appears in `adapters/`.

The module has the tables, the semantics reader and its adapters, and does not import from `plataforma/tabelas/`
(D-P23): the rules that apply there apply here, written again:
- **six neutral types** (`TYPES`); the adapter stores each one in the platform's type. Lists go as comma-separated
  text;
- **names only through `valid_name`**: no free text in the SQL;
- **idempotent:** the destination writes by `MERGE` on the key; running again does not duplicate;
- **table of another owner:** one with the same name and other columns does not belong to the load; the destination
  fails (`DestinationError`) without deleting anything. One from a previous version of the load (`PREVIOUS_VERSIONS`)
  also fails without deleting: recreating it takes the admin's OK. So does a table the load no longer has
  (`RETIRED`), until the admin drops it;
- **only the D117 text:** `judged_conversation` has no tokens nor text; `person_behavior_observation` has only the
  `evidence` (the judge's quote) and the `rationale` (its why), masked and checked again in the job, with restricted
  access (product decision, 2026-11-25). The two texts expire by `day` (`clear_texts`), and the row, with its closed
  values, stays;
- **names in English** (product decision, 2026-11-25): the tables, the columns and the column reading labels (the
  verdict, the side and the discovery statuses). The consolidated data and the restricted state keep the contract's
  names; the switch happens here (`load_rows`) and in the discovery publication.

**Rejected rows** (E1 of 7a): a consolidated line that does not pass `contract.validate_consolidated` does not get in;
it goes to `load_rejected` with a **closed reason value** (`REASONS`), never the validator's message, which may carry
the name of a key with text. An occurrence of a rejected conversation is rejected too (`rejected_conversation`).

How an adapter is built (`adapters/<nome>.py`, a class `Adapter(Destination)` that receives the configuration):
1. `prepare()` creates the tables that do not exist and fails on one of another owner;
2. `last_mark(source)` returns the marker stored in `load_state`, or None;
3. `write(source, mark, loaded_at, data, rejected)`, in this order:
   - when `data` carries `judged_conversation`, **the source replaces what it brought before** (C1): the source's
     old conversations (`load_source`) go, with their occurrences. A conversation that no longer comes in the input
     leaves all tables;
   - the old occurrences of the incoming conversations and the source's old rejected rows go;
   - each table by `MERGE`;
   - a person from the phase 1 sources (`PHASE_1_ORIGINS`) with no judged conversation goes; one from the roster
     stays, even without a conversation (3b);
   - with `retry`, the source's `session_retry` rows are replaced by it;
   - last, the state (without a transaction, the rows that left `session_retry` go only after it).
   In a transaction, when the platform has one; without it, in this order (if it fails midway, the marker did not
   change and the next time redoes the load, without duplicating);
4. `apply_semantics(semantics)` does with the semantics whatever the platform supports (comments, keys);
5. does not accept `free_text` other than `no` in the configuration (in phase 1, the module stores no text);
6. the credential comes from the platform environment, never from a file, never in an error message nor in a log.
"""

from __future__ import annotations

import hashlib
import re
from datetime import timedelta

import contract

TYPES = ("text", "integer", "boolean", "date", "timestamp", "decimal")
# `roster_origin` (§6.1): the roster (`installation`; `external`, the roster an outside system delivers) or the phase 1
# sources (`synthetic`, `test_r2`). Only a person from the phase 1 sources leaves the table when left with no judged
# conversation; one from the roster stays (3b)
ROSTER_ORIGINS = ("installation", "external")
PHASE_1_ORIGINS = ("synthetic", "test_r2")
PERSON_ORIGINS = ROSTER_ORIGINS + PHASE_1_ORIGINS
# the fictitious teams are uneven on purpose (3c): the aggregates need a large team, a small team (which goes to
# `other_teams`) and a team that barely exists. (team, share out of 100)
FICTITIOUS_TEAMS = (("fictitious-team-1", 45), ("fictitious-team-2", 30), ("fictitious-team-3", 15),
                   ("fictitious-team-4", 7), ("fictitious-team-5", 3))
# the verdict in the table (the tables and the reading labels are in English)
TABLE_VERDICT = {"true": "practiced", "false": "missed", "na": "na"}

# logical → (columns [(name, type)], key). The order is that of the columns in the table. The names are in English,
# short and the same for the same concept across the tables
TABLES = {
    "behavior_catalog": (
        (("behavior", "text"), ("catalog_version", "text"), ("title_pt", "text"), ("title_en", "text"),
         ("dimension", "text"), ("study_pillar", "text"), ("origin", "text"),
         ("evidence_grade", "text"), ("evidence_source", "text"), ("evidence_type", "text"),
         ("log_visibility", "text"), ("measurement_status", "text"), ("answer_key", "text"),
         ("measured_on", "date")),
        ("behavior", "catalog_version")),
    # §6.1, no consent since 2026-11-25: those in the roster. `observed_since` is only the day (the instant identifies
    # more); the instant stays in the roster, in memory, for the collection. Whoever asked for deletion has no row
    "person": (
        (("person_id", "text"), ("team_id", "text"), ("observed_since", "date"), ("roster_origin", "text"),
         ("updated_at", "timestamp")),
        ("person_id",)),
    "judged_conversation": (
        (("conversation_id", "text"), ("person_id", "text"), ("team_id_at_time", "text"), ("source_type", "text"),
         ("adapter", "text"), ("surface", "text"), ("source_level", "text"), ("day", "date"), ("language", "text"), ("status", "text"),
         ("events", "integer"), ("triggered_dimensions", "text"), ("judges", "integer"),
         ("judged_at", "timestamp"), ("judge_version", "text"), ("catalog_version", "text"),
         ("load_source", "text"), ("loaded_at", "timestamp")),
        ("conversation_id",)),
    "person_behavior_observation": (
        (("conversation_id", "text"), ("behavior", "text"), ("n", "integer"), ("person_id", "text"),
         ("team_id_at_time", "text"), ("day", "date"), ("dimension", "text"), ("verdict", "text"),
         ("na_reason", "text"), ("clause_id", "text"), ("event_ref", "text"), ("judged_by", "text"), ("evidence", "text"), ("rationale", "text"),
         ("loaded_at", "timestamp")),
        ("conversation_id", "behavior", "n")),
    # the company aggregates (3c, `aggregates.py`): without a person, with the groups already merged and the cells suppressed
    "company_behavior_practice": (
        (("group_type", "text"), ("group_code", "text"), ("item_type", "text"), ("item", "text"), ("month", "date"),
         ("window_start", "date"), ("catalog_version", "text"), ("measurement_status", "text"),
         ("people_observed", "text"), ("conversations_judged", "integer"),
         ("conversations_with_situation", "integer"), ("conversations_practiced", "integer"),
         ("conversations_missed", "integer"), ("practice_rate", "integer"), ("situation_rate", "integer"),
         ("practice_frequency", "integer"),
         ("na_no_situation", "integer"), ("na_not_judgeable", "integer"), ("na_judge_unsure", "integer"),
         ("eligible_people", "text"), ("practicing_people", "text"), ("people_practice_rate", "integer"),
         ("people_rate_suppressed", "boolean"),
         ("suppressed", "boolean"), ("suppression_reason", "text"), ("written_at", "timestamp")),
        ("group_type", "group_code", "item_type", "item", "month")),
    "company_coverage": (
        (("group_type", "text"), ("group_code", "text"), ("month", "date"), ("window_start", "date"),
         ("people_in_roster", "text"), ("people_observed", "text"), ("judged_coverage", "integer"),
         ("unreliable", "integer"), ("sources", "text"), ("suppressed", "boolean"),
         ("written_at", "timestamp")),
        ("group_type", "group_code", "month")),
    # the human audit of the judge (`audit.py`): per month and behavior, the agreement between the auditor and the
    # judge over the month's blind sample. No person; every number counted by the code
    "judge_audit": (
        (("month", "date"), ("behavior", "text"), ("items_audited", "integer"), ("agreements", "integer"),
         ("agreement_pct", "integer"), ("judge_practiced_human_missed", "integer"),
         ("judge_practiced_human_na", "integer"), ("judge_missed_human_practiced", "integer"),
         ("judge_missed_human_na", "integer"), ("judge_na_human_practiced", "integer"),
         ("judge_na_human_missed", "integer"), ("suppression_reason", "text"), ("written_at", "timestamp")),
        ("month", "behavior")),
    # the effect of the enablement team's actions (`enablement.py`): per action, the team's and the company's practice
    # frequency in the month before and in the month after, and the difference of the changes. No person; every number
    # counted by the code, from the company computation's cells (suppressed ones give no number)
    "enablement_action_effect": (
        (("group_code", "text"), ("item_type", "text"), ("item", "text"), ("action_date", "date"),
         ("description", "text"), ("month_before", "date"), ("month_after", "date"),
         ("team_frequency_before", "integer"), ("team_frequency_after", "integer"),
         ("company_frequency_before", "integer"), ("company_frequency_after", "integer"),
         ("team_change", "integer"), ("company_change", "integer"),
         ("effect", "integer"), ("status", "text"), ("written_at", "timestamp")),
        ("group_code", "item_type", "item", "action_date")),
    "load_state": (
        (("source", "text"), ("mark", "text"), ("rows_loaded", "integer"), ("rows_rejected", "integer"),
         ("loaded_at", "timestamp")),
        ("source",)),
    "load_rejected": (
        (("source", "text"), ("mark", "text"), ("line", "integer"), ("reason", "text"),
         ("loaded_at", "timestamp")),
        ("source", "mark", "line")),
    # a session the source could not deliver (`sources.interface.SessionUnavailable`): `waiting`, tried again on each
    # run, until it comes or reaches the Installation's `session_retry_runs`; then `rejected`, with a
    # `session_unavailable` row in that run's `load_rejected`, until the admin asks for it again. The error is a type
    # name or `not_listed`, never a message; `person_id` is here so that deletion reaches it (`ERASABLE`)
    "session_retry": (
        (("source", "text"), ("conversation_id", "text"), ("person_id", "text"), ("status", "text"),
         ("failed_runs", "integer"), ("error_type", "text"), ("window_start", "timestamp"),
         ("window_end", "timestamp"), ("first_failed_at", "timestamp"), ("last_failed_at", "timestamp")),
        ("source", "conversation_id")),
    # the 3b control (§6.4). Proof of deletion, without whom it was for; `purge_by` is the estimate of when the platform
    # history stops having the rows, and `purge_confirmed_at`, the proof (B2 and B2-b of 7a); `rows_deleted_at`
    # is only set after all the request's DELETEs, and without it there is no confirmation (B5)
    "deletion_log": (
        (("request_id", "text"), ("requested_on", "date"), ("executed_at", "timestamp"), ("affected_tables", "text"),
         ("rows_deleted_at", "timestamp"), ("purge_by", "timestamp"), ("purge_confirmed_at", "timestamp")),
        ("request_id",)),
    # each read of individual data by the enablement team, logged before reading
    "individual_access_log": (
        (("access_id", "text"), ("person_id", "text"), ("reader_role", "text"), ("reader_ref", "text"),
         ("reason", "text"), ("request_ref", "text"), ("tables_read", "text"), ("accessed_at", "timestamp")),
        ("access_id",)),
    # the month's cost, without a person and without a run (D106, X5 and Y1 of 7a; `run_cost.py`). The cost columns
    # are those of `monitoring/cost.py` (COLUMNS), in the same order and with the same names
    "load_cost": (
        (("loaded_at", "timestamp"), ("month", "date"), ("stage", "text"),
         ("usage_origin", "text"), ("people", "text"), ("late", "boolean"),
         ("conversations", "integer"), ("excluded_by_cap", "integer"), ("excluded_by_budget", "integer"),
         ("model", "text"), ("input_tokens", "integer"), ("output_tokens", "integer"),
         ("cache_read_tokens", "integer"), ("cache_write_5m_tokens", "integer"),
         ("cache_write_1h_tokens", "integer"), ("cost_usd", "decimal"), ("input_cost_brl", "decimal"),
         ("output_cost_brl", "decimal"), ("cache_read_cost_brl", "decimal"), ("cache_write_cost_brl", "decimal"),
         ("cost_brl", "decimal"), ("cache_savings_usd", "decimal"), ("cache_savings_brl", "decimal"),
         ("price_version", "integer"), ("exchange_rate", "decimal"), ("source_cost_usd", "decimal"),
         ("differs_from_source", "boolean")),
        ("month", "stage", "model")),
    # discovery (3e, `discovery.py`; D108). What the enablement team reads: the published new behavior and its
    # variations, without a person or conversation (E1). The columns are those of `discovery.NEW_BEHAVIOR_COLUMNS`
    "new_behavior": (
        (("new_behavior_id", "text"), ("published_as", "text"), ("title", "text"), ("description", "text"),
         ("side", "text"), ("status", "text"), ("catalog_behavior", "text"), ("risk_type", "text"),
         ("risk_level", "text"), ("sampled_occurrences", "integer"), ("signal_occurrences", "integer"),
         ("good_occurrences", "integer"), ("risky_occurrences", "integer"),
         ("critical_variations", "integer"),
         ("distinct_people", "text"), ("distinct_teams", "text"), ("first_month", "date"),
         ("since_month", "date"), ("last_month", "date"), ("decision_reason", "text"), ("decided_on", "date"),
         ("in_review_since", "date")),
        ("new_behavior_id",)),
    # D122 and the merge of 2026-11-25 (the variant and the form in a single table): one row per variation and per slice
    # (each month and the window), with the description, the side, the risk and the count already suppressed
    # (`discovery.count_variations`). No person, area, team nor `event_ref`. The columns are those of
    # `discovery.VARIATION_COLUMNS`
    "new_behavior_variation": (
        (("new_behavior_id", "text"), ("variation_id", "text"), ("slice", "text"), ("month", "date"),
         ("relation", "text"), ("title", "text"), ("description", "text"), ("side", "text"),
         ("risk_type", "text"), ("first_month", "date"), ("fit_reason", "text"), ("discovery_version", "text"),
         ("sampled_occurrences", "integer"), ("pct_of_new_behavior", "integer"), ("distinct_people", "text"),
         ("suppressed", "boolean"), ("suppression_reason", "text")),
        ("new_behavior_id", "variation_id", "slice", "month")),
    # individual (E1): the person and the conversation of each candidate; only the individual query reads it. D118
    # (product decision, following D117): the team on the conversation's day and the excerpt that supports the pattern,
    # with the short why
    "new_behavior_observation": (
        (("variation_id", "text"), ("conversation_id", "text"), ("new_behavior_id", "text"), ("person_id", "text"),
         ("team_id_at_time", "text"), ("reason", "text"), ("event_refs", "text"), ("day", "date"),
         ("evidence", "text"), ("rationale", "text"), ("loaded_at", "timestamp")),
        ("variation_id", "conversation_id")),
}
# D117 and D118: the tables with the two texts (`evidence`, `rationale`), which expire by `retention.texts_days`
TABLES_WITH_TEXT = ("person_behavior_observation", "new_behavior_observation")
TEXT_FIELDS = ("evidence", "rationale")
# the `individual_texts` key turned off (phase 5): `clear_texts` with this day reaches every row
ALL_TEXTS = "9999-12-31"


def without_texts(rows: list[dict]) -> int:
    """The `individual_texts` key turned off: each row's `evidence` and `rationale` come out null. Changes the
    rows and returns how many texts it removed (the count only)."""
    n = 0
    for l in rows:
        for field in TEXT_FIELDS:
            n += l.get(field) is not None
            l[field] = None
    return n
INDIVIDUAL = ("person", "judged_conversation", "person_behavior_observation")
# E1 of 7a: the discovery observation is individual, under the same regime as `judged_conversation` (semantics in
# `individual.json`)
DISCOVERY_INDIVIDUAL = ("new_behavior_observation",)
# what the enablement team reads from discovery (`discovery.json`)
DISCOVERY = ("new_behavior", "new_behavior_variation")
AGGREGATE = ("behavior_catalog", "company_behavior_practice", "company_coverage", "judge_audit",
             "enablement_action_effect")
# the company tables (3c): none has `person_id`
COMPANY = ("company_behavior_practice", "company_coverage")
# the human audit of the judge, replaced whole on each load (`write_judge_audit`)
AUDIT = ("judge_audit",)
# the effect of the enablement actions, replaced whole on each load (`write_action_effect`)
ACTION_EFFECT = ("enablement_action_effect",)
# phase 7 ("limpar e atrasar"): the tables without `person_id` whose count includes the person (discovery and the
# aggregates with a month). Deletion purges their history right away and puts them in the log (`clear_pending`
# keeps purging until confirmation); the job purges their history on every run, so the version before each
# publication disappears with retention. The aggregates' count changes in the next load, which recomputes every month
PERSON_DERIVED = DISCOVERY + ("company_behavior_practice", "company_coverage") + AUDIT + ACTION_EFFECT
# the aggregates that have `month` (those that `aggregate_months` reads)
WITH_MONTH = ("company_behavior_practice", "company_coverage")
CONTROL = ("load_state", "load_rejected", "session_retry", "deletion_log", "individual_access_log", "load_cost")
# the log of reads of individual data
ACCESS_LOG = "individual_access_log"
# the retry state of the sessions a source could not deliver (`write(..., retry=)`, `retry_state`)
SESSION_RETRY = "session_retry"
RETRY_STATUSES = ("waiting", "rejected")
# the `error_type` of a waiting session the retry listing no longer returned (otherwise, the exception's type name)
NOT_LISTED = "not_listed"
# deletion (§6.4): the tables where it looks for the person. N8 of 7a: every table with `person_id` must be here (there
# is a test); in the access log, `person_id` becomes null instead of the row going (B1)
ERASABLE = INDIVIDUAL + DISCOVERY_INDIVIDUAL + (SESSION_RETRY, ACCESS_LOG)
# the columns of a previous version of the load: such a table is ours, and recreating it takes the admin's OK
# (installation/GUIDE.md, "Updating an Installation")
PREVIOUS_VERSIONS: dict = {
    "behavior_catalog": ("behavior", "catalog_version", "title_pt", "title_en", "dimension", "expected_level",
                         "study_pillar", "origin", "evidence_grade", "evidence_source", "evidence_type",
                         "log_visibility", "measurement_status", "answer_key", "measured_on"),
    # before `practice_frequency` (practiced / judged, the dashboard's main measure)
    "company_behavior_practice": ("group_type", "group_code", "item_type", "item", "month", "window_start",
                                  "catalog_version", "measurement_status", "people_observed", "conversations_judged",
                                  "conversations_with_situation", "conversations_practiced", "conversations_missed",
                                  "practice_rate", "situation_rate", "na_no_situation", "na_not_judgeable",
                                  "na_judge_unsure", "eligible_people", "practicing_people", "people_practice_rate",
                                  "people_rate_suppressed", "suppressed", "suppression_reason", "written_at"),
    # before the effect compared `practice_frequency` instead of `practice_rate`
    "enablement_action_effect": ("group_code", "item_type", "item", "action_date", "description", "month_before",
                                 "month_after", "team_rate_before", "team_rate_after", "company_rate_before",
                                 "company_rate_after", "team_change", "company_change", "effect", "status",
                                 "written_at"),
}
# D116: the versions before the previous one, also ours (a table may have gone through more than one)
OLDER_VERSIONS: dict = {
    "company_behavior_practice": (
        ("group_type", "group_code", "item_type", "item", "month", "window_start", "catalog_version",
         "measurement_status", "eligible_people", "practicing_people", "practice_rate", "capped_triggers",
         "capped_practiced", "suppressed", "suppression_reason", "written_at"),
    ),
}
# tables an earlier version of the load wrote and this one no longer has, with their columns. `prepare` fails while one
# of them is still there (`person_level` has `person_id`, which deletion no longer reaches): dropping it takes the
# admin's OK. A table with the same name and other columns is another owner's, and is left alone
RETIRED: dict = {
    "person_level": ("person_id", "computed_on", "observed_level", "sample_status", "conversations_in_window",
                     "rule_version", "catalog_version", "team_id_at_time", "loaded_at"),
    "company_level": ("group_type", "group_code", "level_band", "month", "people", "reassessed_quarter",
                      "moved_up_quarter", "suppressed", "suppression_reason", "rule_version", "written_at"),
    "company_training_focus": ("focus_id", "team_id", "focus_type", "target_type", "target", "starts_on", "ends_on",
                               "status", "origin", "written_at"),
}


def from_previous_version(name: str, columns) -> bool:
    """Are the columns those of a previous version of the load (`PREVIOUS_VERSIONS` or `OLDER_VERSIONS`)?"""
    found = tuple(columns)
    return found == PREVIOUS_VERSIONS.get(name) or found in OLDER_VERSIONS.get(name, ())


def retired(name: str, columns) -> bool:
    """Is it a table an earlier version of the load wrote and this one no longer has (`RETIRED`)?"""
    return tuple(columns) == RETIRED.get(name)
# the individual query (§6.4, §6.6 revised): the single reason and the tables that can be requested
QUERY_REASON = "dispute_on_request"
QUERY_TABLES = ("person", "judged_conversation", "person_behavior_observation", "new_behavior_observation")
COST_STAGES = ("judge", "second_reading", "discovery")
# B5: a deletion request that started, did not finish and left the roster (the count in the summary; the job fails)
INCOMPLETE_DELETION = "incomplete_deletion"

# E1: the closed reason values. Each `validate_consolidated` message becomes one of them by the fixed piece of text;
# one that no piece recognizes becomes `other`. The value and the key name never go to the table.
REASONS = ("not_an_object", "unknown_type", "forbidden_field", "unlisted_field", "missing_field",
           "bad_format", "repeated_conversation", "no_conversation", "different_person", "repeated_occurrence",
           "false_without_clause", "na_without_reason", "reason_outside_na", "rejected_conversation",
           "behavior_not_in_catalog", "no_identity", "different_identity", "before_start", "unreadable_date",
           "not_in_roster", "session_unavailable", "other")
# `no_identity` (3a): a session listed by the source without an identity; `linha` is its position in the collection
# listing.
# `different_identity` (F2 of 7a in 3a): the header of the fetched conversation names another owner; the conversation
# is left out.
# `before_start` (F1-b): the start in the fetched header is before the person's observation start (the roster's
# `since`, when there is one); the conversation is left out.
# `unreadable_date` (3b): the start of the session or of the header is missing or does not read as an instant, with
# `since` given; the conversation is left out.
# `not_in_roster` (3b): with a roster, the conversation of someone not in it, or who asked for deletion; its
# occurrences, `rejected_conversation`.
# `session_unavailable`: the source could not deliver the session in `session_retry_runs` runs (`session_retry`); the
# conversation stays out until the admin asks for it again
_REASON_BY_MESSAGE = (
    ("not an object", "not_an_object"), ("type must be", "unknown_type"), ("forbidden field", "forbidden_field"),
    ("field outside the list", "unlisted_field"), ("missing `", "missing_field"), ("out of format", "bad_format"),
    ("repeated conversation", "repeated_conversation"), ("without the conversation line", "no_conversation"),
    ("person_id different", "different_person"), ("repeated occurrence", "repeated_occurrence"),
    ("`false` without clause_id", "false_without_clause"), ("`na` without na_reason", "na_without_reason"),
    ("na_reason outside `na`", "reason_outside_na"))
_LINE = re.compile(r"^line (\d+): ")
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")


class DestinationError(Exception):
    """The data platform did not write. The message never carries a credential nor a row value."""


def valid_name(name, where: str = "name") -> str:
    """A catalog, schema or table name coming from the configuration: only letters, digits and `_`."""
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise ValueError(f"{where}: invalid name; only letters, digits and _")
    return name


def query_tables(tables) -> list[str]:
    """R3 of 7a: the destination is the last gate of the individual query; it only reads the tables in
    `QUERY_TABLES`."""
    if (not isinstance(tables, (list, tuple)) or not tables
            or any(not isinstance(t, str) or t not in QUERY_TABLES for t in tables)):
        raise DestinationError("read_individual: only the individual tables of the list; nothing was read")
    return list(tables)


def reason_code(message: str) -> str:
    """The closed reason value of a `validate_consolidated` message (E1)."""
    for piece, code in _REASON_BY_MESSAGE:
        if piece in message:
            return code
    return "other"


def fictitious_team(person_id: str) -> str:
    """The team of a synthetic person, by pseudonym, in the uneven shares of `FICTITIOUS_TEAMS`. A real person has no
    team in phase 1 (null)."""
    remainder = int(person_id[:8], 16) % 100
    for team_id, share in FICTITIOUS_TEAMS:
        if remainder < share:
            return team_id
        remainder -= share
    raise AssertionError("the shares of FICTITIOUS_TEAMS add up to 100")


def mark_of(content: bytes) -> str:
    """The marker of an input: the sha256 of the content, in 16 hex digits. Same input, same marker."""
    return hashlib.sha256(content).hexdigest()[:16]


def _rejections(rows: list[dict], dimension_of: dict[str, str], roster: dict | None = None) -> dict[int, str]:
    """{line number (from 1): reason value} of the rejected lines:
    - those that `validate_consolidated` rejects;
    - the whole repeated conversation (C2): the validator rejects the second line, and the first goes too;
    - an occurrence of a rejected conversation (`rejected_conversation`);
    - an occurrence whose (behavior, dimension) pair is not in the load's catalog (C3, `behavior_not_in_catalog`):
      `behavior` is the only text column without a closed list in the contract."""
    rejections: dict[int, str] = {}
    for error in contract.validate_consolidated(rows):
        m = _LINE.match(error)
        if m:
            rejections.setdefault(int(m.group(1)), reason_code(error))

    def is_conversation(l):
        return isinstance(l, dict) and l.get("type") == "conversation"

    repeated = {l.get("conversation_id") for i, l in enumerate(rows, 1)
                 if is_conversation(l) and rejections.get(i) == "repeated_conversation"}
    for i, l in enumerate(rows, 1):
        if i not in rejections and is_conversation(l) and l.get("conversation_id") in repeated:
            rejections[i] = "repeated_conversation"
        # 3b: with a roster, only the conversation of someone in it gets in (with no deletion request)
        elif i not in rejections and is_conversation(l) and roster is not None and l.get("person_id") not in roster:
            rejections[i] = "not_in_roster"
    bad ={l.get("conversation_id") for i, l in enumerate(rows, 1) if i in rejections and is_conversation(l)}
    for i, l in enumerate(rows, 1):
        if i in rejections or not isinstance(l, dict) or l.get("type") != "occurrence":
            continue
        if l.get("conversation_id") in bad:
            rejections[i] = "rejected_conversation"
        elif dimension_of.get(l.get("behavior")) != l.get("dimension"):
            rejections[i] = "behavior_not_in_catalog"
    return rejections


def load_rows(consolidated: list, loaded_at: str, catalog, source: str | None = None,
                    roster: dict | None = None) -> tuple[dict[str, list[dict]], list[dict]]:
    """({logical: rows} of `person`, `judged_conversation` and `person_behavior_observation`, [{line, reason}]) of a
    `person-consolidated/1`. Only a confirmed occurrence goes to `person_behavior_observation`; an unconfirmed one is
    dropped silently (it is not an error). The catalog goes in separately (`job.py`); here, `catalog` (the list from
    `catalog.load`) only checks the behavior of each occurrence (C3). `source` goes to
    `judged_conversation.load_source`: the source replaces what it brought before (C1). Here the consolidated data
    (with the contract's names) becomes the table rows (with the table names).

    `roster` ({person_id: team_id}, 3b) is the roster: the conversation of someone not in it is rejected
    (`not_in_roster`, with no value), the team comes from it, and `person` comes out empty (the roster is what
    writes the person). The consolidated `aceite_ref`, when present, is ignored: the module has no consent."""
    rejections = _rejections(consolidated, {c["name"]: c["dimension"] for c in catalog}, roster)
    conversations = {l["conversation_id"]: l for i, l in enumerate(consolidated, 1)
                 if i not in rejections and l["type"] == "conversation"}
    people: dict[str, dict] = {}
    judged, observations = [], []
    for c in conversations.values():
        synthetic = c["source_type"] == "synthetic"
        if roster is not None:
            team_id = roster[c["person_id"]]
        else:
            team_id = fictitious_team(c["person_id"]) if synthetic else None
        # the phase 1 sources, without a roster: the person gets in without the observation start
        people[c["person_id"]] = {"person_id": c["person_id"], "team_id": team_id, "observed_since": None,
                                   "roster_origin": "synthetic" if synthetic else "test_r2",
                                   "updated_at": loaded_at}
        judged.append({
            "conversation_id": c["conversation_id"], "person_id": c["person_id"], "team_id_at_time": team_id,
            "source_type": c["source_type"], "adapter": c.get("adapter"), "surface": c["surface"],
            "source_level": c.get("source_level"),
            "day": c["day"], "language": c.get("language"), "status": c["status"], "events": c["events"],
            "triggered_dimensions": ",".join(c["triggered_dimensions"]), "judges": c["judges"],
            "judged_at": c["judged_at"], "judge_version": c["judge_version"], "catalog_version": c["catalog_version"],
            "load_source": source, "loaded_at": loaded_at})
    for i, o in enumerate(consolidated, 1):
        if i in rejections or o["type"] != "occurrence" or not o["confirmed"]:
            continue
        c = people[o["person_id"]]
        observations.append({
            "conversation_id": o["conversation_id"], "behavior": o["behavior"], "n": o["n"], "person_id": o["person_id"],
            "team_id_at_time": c["team_id"], "day": conversations[o["conversation_id"]]["day"], "dimension": o["dimension"],
            "verdict": TABLE_VERDICT[o["verdict"]], "na_reason": o.get("na_reason"),
            "clause_id": o.get("clause_id"), "event_ref": o["ref"],
            "judged_by": o.get("judged_by"), "evidence": o.get("evidence"),
            "rationale": o.get("rationale"), "loaded_at": loaded_at})
    if roster is not None:
        people = {}
    data = {"person": sorted(people.values(), key=lambda p: p["person_id"]), "judged_conversation": judged,
             "person_behavior_observation": observations}
    return data, [{"line": i, "reason": m} for i, m in sorted(rejections.items())]


class Destination:
    """Base of the data platform adapters for the people tables. `name` identifies the adapter."""

    name = ""
    # B2 of 7a: if the platform keeps the table's previous versions, a deleted row can be read until the history is
    # purged. The adapter declares this and the deadline (the platform's retention, never forced to zero)
    keeps_history = False
    history_retention_hours = 0

    def retention_hours(self, tables) -> int:
        """The history retention that applies to the tables (B2-b.3: in an adapter with history, the larger of the
        Installation's and the tables' own)."""
        return self.history_retention_hours

    def purge_by(self, executed_at: str, hours: int | None = None) -> str:
        """The estimate of when the history stops having the rows deleted at `executed_at`: the instant itself, without
        history; with it, the instant plus the retention plus one day, if the load runs every day. The proof is
        `purge_confirmed_at`."""
        now = contract.utc_instant(executed_at)
        if not self.keeps_history:
            return contract.utc_text(now)
        hours = self.history_retention_hours if hours is None else hours
        return contract.utc_text(now + timedelta(hours=hours + 24))

    def clear_history(self, tables) -> None:
        """Purges the tables' history, with the platform's retention. Without history, nothing."""
        if self.keeps_history:
            raise NotImplementedError

    def pending_purges(self) -> list[dict]:
        """The `deletion_log` rows without `purge_confirmed_at`."""
        raise NotImplementedError

    def confirm_purge(self, request_ids: list[str], at: str) -> None:
        """Stores `purge_confirmed_at` = `at` in these requests."""
        raise NotImplementedError

    def clear_pending(self, now: str, roster_requests=()) -> dict:
        """B2-b.2: purging follows the deletion log, not the roster. While there is a request without
        `purge_confirmed_at`, every run purges the history of the affected tables, and confirms the request whose
        retention has already passed since the rows went: this run's purge is the one that removes its rows. A
        stopped load only delays the confirmation; it never happens earlier.

        B5 of 7a: only a request with `rows_deleted_at` is confirmed (all DELETEs finished). A request without it and
        outside `roster_requests` (the `request_id` values from this run's roster, which redoes the deletion) has no
        way to finish: it comes out as `incomplete_deletion`, a count, and the job fails. With `roster_requests`
        None (the roster was not read in this run), it is unknown who left, and nothing is counted."""
        pending = self.pending_purges()
        if not pending:
            return {"pending": 0, "confirmed": 0}
        tables = sorted({t for p in pending for t in str(p["affected_tables"] or "").split(",") if t})
        self.clear_history(tables)
        hours = self.retention_hours(tables)
        limit = contract.utc_instant(now) - timedelta(hours=hours)
        ready = sorted(p["request_id"] for p in pending if p.get("rows_deleted_at")
                         and contract.utc_instant(p["rows_deleted_at"]) <= limit)
        if ready:
            self.confirm_purge(ready, now)
        summary = {"pending": len(pending) - len(ready), "confirmed": len(ready), "retention_hours": hours}
        roster = None if roster_requests is None else set(roster_requests)
        incomplete = [] if roster is None else [p for p in pending if not p.get("rows_deleted_at")
                                                      and p["request_id"] not in roster]
        if incomplete:
            summary[INCOMPLETE_DELETION] = len(incomplete)
        return summary

    def prepare(self) -> None:
        raise NotImplementedError

    def last_mark(self, source: str) -> str | None:
        raise NotImplementedError

    def write(self, source: str, mark: str, loaded_at: str, data: dict[str, list[dict]],
               rejected: list[dict], replace: bool = True, retry: list[dict] | None = None) -> None:
        """With `replace` (the default, C1), the source replaces what it brought before. Without it (the manual,
        incremental mode), rows only get in by `MERGE`, and nothing goes. With `retry` (a list, even empty), the
        source's `session_retry` rows become these: the retry state and the marker go in together (without a
        transaction, the new rows before the state and the removal of the others after it)."""
        raise NotImplementedError

    def retry_state(self, source: str) -> list[dict]:
        """The source's `session_retry` rows, in `conversation_id` order."""
        raise NotImplementedError

    # ---- 3b: the roster, deletion, the aggregates, idempotence, the individual query and the cost

    def write_people(self, rows: list[dict]) -> None:
        """The roster's `person` rows, by `MERGE`."""
        raise NotImplementedError

    def erase_people(self, requests: list[dict], executed_at: str) -> int:
        """Deletion (§5.2): `requests` = [{person_id, request_id, requested_on}]. Removes these people's rows from the three
        individual tables, including those from previous runs, and replaces `person_id` with null in
        `individual_access_log`, which stays as audit proof (B1 of 7a).
        The `deletion_log` entry (`request_id`, `requested_on`, `executed_at`, the affected tables,
        `purge_by`, `purge_confirmed_at`), without `person_id`, is written **before** deleting, for a request that
        found something and has no row yet (N1: `request_id` is deterministic, and a resume finds the half-done
        deletion). After all the request's DELETEs and UPDATE, the entry gets `rows_deleted_at` (B5); a request that
        finds nothing more and has the entry without it (it failed between the last DELETE and that marker) also
        gets it. With history, it finishes by purging it (`clear_history`) and leaves the confirmation to
        `clear_pending`; without history, it confirms right away. Returns how many requests it logged now. Running
        again finds nothing and logs nothing."""
        raise NotImplementedError

    def individual_tables(self) -> dict[str, list[dict]]:
        """{`person`, `judged_conversation`, `person_behavior_observation`}: all rows, for the aggregates
        (3c)."""
        raise NotImplementedError

    def write_aggregates(self, months: list[str], data: dict[str, list[dict]]) -> None:
        """Replaces, in the company tables, the rows of the `months` (`month`) with those of `data`."""
        raise NotImplementedError

    def write_judge_audit(self, rows: list[dict]) -> None:
        """Replaces the `judge_audit` table whole with `rows`."""
        raise NotImplementedError

    def write_action_effect(self, rows: list[dict]) -> None:
        """Replaces the `enablement_action_effect` table whole with `rows`."""
        raise NotImplementedError

    def aggregate_months(self) -> list[str]:
        """The `month` values (AAAA-MM-DD) that the company tables with a month (`WITH_MONTH`) already have, without
        repeats, in order."""
        raise NotImplementedError

    def judged(self, conversation_ids: list[str]) -> dict[str, tuple]:
        """{conversation_id: (judge_version, catalog_version)} of those already in `judged_conversation`."""
        raise NotImplementedError

    def log_access(self, row: dict) -> None:
        """Stores the row in `individual_access_log`. Fails with `DestinationError`."""
        raise NotImplementedError

    def accesses(self, person_id: str) -> list[dict]:
        """The person's `individual_access_log` rows, in `accessed_at` order."""
        raise NotImplementedError

    def read_individual(self, person_id: str, tables: list[str]) -> dict[str, list[dict]]:
        """The person's rows in each requested table, only from `QUERY_TABLES` (`query_tables`)."""
        raise NotImplementedError

    def write_cost(self, rows: list[dict]) -> None:
        """The `load_cost` rows, by `MERGE`."""
        raise NotImplementedError

    def clear_texts(self, before: str) -> int:
        """D117 and D118: the retention of the two texts of `TABLES_WITH_TEXT`. Sets to null the `evidence` and the
        `rationale` of rows with `day` before `before` (AAAA-MM-DD) that still have text, and returns how many it
        changed, summing across tables. The row stays. With history on the platform, the old text disappears from it
        in `clear_history`."""
        raise NotImplementedError

    # ---- 3e: discovery

    def write_discovery_observations(self, rows: list[dict]) -> None:
        """The `new_behavior_observation` rows, by `MERGE`."""
        raise NotImplementedError

    def discovery_observations(self) -> list[dict]:
        """All `new_behavior_observation` rows. Only the job reads them, to recount; the enablement team, never
        (E1)."""
        raise NotImplementedError

    def publish_discovery(self, data: dict[str, list[dict]]) -> None:
        """Replaces the `DISCOVERY` tables whole with the rows of `data`."""
        raise NotImplementedError

    def discovery_for_enablement(self) -> dict[str, list[dict]]:
        """What the enablement team role reads: only the `DISCOVERY` tables (E1)."""
        raise NotImplementedError

    def apply_semantics(self, semantics: dict[str, dict]) -> list[str]:
        """Returns the logical names of the tables to which it applied something."""
        raise NotImplementedError


def check_config(config: dict) -> None:
    """What every adapter checks in the configuration: free text turned off (the module only stores the D117 text,
    the evidence and the rationale, masked by the job)."""
    if str(config.get("free_text", "no")) != "no":
        raise ValueError("free_text: in phase 1 the people tables store no text; only `no`")

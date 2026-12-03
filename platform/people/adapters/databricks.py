"""Databricks adapter for the people tables (example from the Indicium Installation): Delta, via `MERGE`, in
Unity Catalog. Written anew, without importing from `plataforma/tabelas/` (D-P23).

- **Installation configuration, never fixed here:** {"catalog", "schema", "free_text" (only `no`)}. The schema must
  exist: the adapter creates the tables, never the catalog nor the schema.
- **Injectable executor:** `sql(text, params)` returns the rows, and `temp_view(name, columns, rows)`
  puts the rows in a session temporary view. In the job, it is `SparkExecutor`; in the test, one that only records the
  SQL.
- **No data in the SQL:** the rows go in through a temporary view, and the query values, as parameters. The names
  go through `valid_name` and are put between backticks. Our only text in the SQL is the semantics one (`semantics/`).
- **Table with other columns:** the load fails stating the name, without deleting anything. Without the
  `behaviors.semantics.version` mark, it belongs to another owner; with it, it is an earlier version of the load, which is
  only recreated with the admin's OK (C4). In phase 1 there is no recreation.
- **Errors:** the message carries the fixed label of the operation (the `MERGE` of a table, a C1 removal, a piece of
  the semantics), the exception type and the platform error class and SQLSTATE, when present. Never the exception text
  nor the SQL, which may carry a row value.
- **Removals without subqueries:** what goes (C1) is computed in Python, from simple reads of identifiers, and
  deleted via `MERGE ... WHEN MATCHED THEN DELETE` against a temporary view.
- **Write order:** that of the interface (`people_tables.py`): the source replaces what it brought before (C1), the
  source's old rejected rows are removed, then the tables, the person with no judged conversation is removed and,
  last, the state.
  Delta has no multi-statement transaction; if it fails midway, the next run redoes the same load (the mark only
  changes at the end), and `MERGE` does not duplicate.
"""

from __future__ import annotations

import datetime as dt
import re

import semantics
from people_tables import (ACCESS_LOG, WITH_MONTH, COMPANY, PERSON_DERIVED, DISCOVERY, ERASABLE, PHASE_1_ORIGINS,
                             RETIRED, SESSION_RETRY, TABLES, TABLES_WITH_TEXT, Destination, DestinationError,
                             check_config,
                             from_previous_version, valid_name, query_tables, retired)

TYPE = {"text": "STRING", "integer": "BIGINT", "boolean": "BOOLEAN", "date": "DATE", "timestamp": "TIMESTAMP",
        "decimal": "DOUBLE"}
PROPERTY = "behaviors.semantics.version"
DATA_TABLES = ("behavior_catalog", "person", "judged_conversation", "person_behavior_observation")
DEFAULT_RETENTION_HOURS = 168  # the Delta default; the Installation reports its own
PROP_VECTORS = "delta.enableDeletionVectors"
PROP_RETENTION = "delta.deletedFileRetentionDuration"
# N4 of 7a: the transaction log keeps the min and max of each column per file (`person_id` too) for its own
# period, which `VACUUM` does not shorten; without the property, the Delta default applies, 30 days
PROP_LOG = "delta.logRetentionDuration"
DEFAULT_LOG_RETENTION_HOURS = 720
_INTERVAL = re.compile(r"(?:interval\s+)?(\d+)\s*(week|day|hour|minute|second)s?", re.I)
_HOURS_PER = {"week": 168, "day": 24, "hour": 1, "minute": 1 / 60, "second": 1 / 3600}


def interval_hours(text) -> int | None:
    """`interval 7 days` → 168. Rounds up; what cannot be parsed gives None (and the Installation retention applies)."""
    m = _INTERVAL.fullmatch(str(text or "").strip())
    if not m:
        return None
    hours = int(m.group(1)) * _HOURS_PER[m.group(2).lower()]
    return int(hours) if hours == int(hours) else int(hours) + 1


_PREFIX = re.compile(r"[a-z][a-z0-9_]{0,30}_")
_CLASS = re.compile(r"[A-Z][A-Z0-9_.]{0,119}")
_SQLSTATE = re.compile(r"[0-9A-Z]{5}")


def _error_type(e: Exception) -> str:
    """The exception type, plus the platform error class and SQLSTATE when present (`getErrorClass`,
    `getCondition`, `getSqlState`, or the attributes). Only fixed-form codes: the exception text never comes out."""
    def call(*names):
        for name in names:
            v = getattr(e, name, None)
            try:
                v = v() if callable(v) else v
            except Exception:
                v = None
            if isinstance(v, str) and v:
                return v
        return None
    parts = [type(e).__name__]
    error_class = call("getErrorClass", "getCondition", "errorClass", "error_class")
    if error_class and _CLASS.fullmatch(error_class):
        parts.append(error_class)
    state = call("getSqlState", "sqlState", "sql_state")
    if state and _SQLSTATE.fullmatch(state):
        parts.append(f"SQLSTATE {state}")
    return ", ".join(parts)


def ddl(columns) -> str:
    return ", ".join(f"{c} {TYPE[t]}" for c, t in columns)


def merge(name: str, source: str, columns, key) -> str:
    names = [c for c, _ in columns]
    rest = [c for c in names if c not in key]
    return (f"MERGE INTO {name} AS t USING {source} AS s ON " + " AND ".join(f"t.{c} = s.{c}" for c in key)
            + " WHEN MATCHED THEN UPDATE SET " + ", ".join(f"t.{c} = s.{c}" for c in rest)
            + f" WHEN NOT MATCHED THEN INSERT ({', '.join(names)}) VALUES ({', '.join(f's.{c}' for c in names)})")


class Adapter(Destination):
    """Delta keeps earlier versions of the table (time travel): a deleted row can be read until `VACUUM` removes the
    files past the table retention (`delta.deletedFileRetentionDuration`, seven days by default).

    With deletion vectors (`delta.enableDeletionVectors`), `DELETE` only marks the row, and the file containing it
    remains the current one: `VACUUM` does not touch it. So the cleanup is `REORG TABLE … APPLY (PURGE)` on the tables
    that have the vectors (read from each one's property), and then `VACUUM` (B2-b.1 of 7a).

    The adapter never changes a table property: neither the vectors nor the retention. The retention that applies is
    the largest among the one the Installation reports (`history_retention_hours`), that of the table's own files
    (B2-b.3) and that of its transaction log (N4)."""
    name = "databricks"
    keeps_history = True

    def __init__(self, config: dict, executor=None):
        check_config(config)
        self.catalog, self.schema = (valid_name(config.get(k), k) for k in ("catalog", "schema"))
        # an optional prefix on every table and constraint name, so a measurement run (the answer key's synthetic
        # conversations) can live in the same schema as the real load without mixing with it
        self.prefix = config.get("table_prefix") or ""
        if not isinstance(self.prefix, str) or (self.prefix and not _PREFIX.fullmatch(self.prefix)):
            raise ValueError("table_prefix: lowercase letters, digits and underscores, ending in an underscore")
        hours = config.get("history_retention_hours", DEFAULT_RETENTION_HOURS)
        if isinstance(hours, bool) or not isinstance(hours, int) or hours < 1:
            raise ValueError("history_retention_hours: an integer from 1 on (the platform's retention)")
        self.history_retention_hours = hours
        self.executor = executor

    def _properties(self, logical: str) -> dict[str, str]:
        return {str(r[0]): str(r[1]) for r in self._sql(f"SHOW TBLPROPERTIES {self._name(logical)}",
                                                        label=f"erase: the properties of {logical}")
                if len(r) > 1}

    def retention_hours(self, tables) -> int:
        """The largest among the Installation retention, each table's `delta.deletedFileRetentionDuration` and its
        `delta.logRetentionDuration` (N4; without the property, or unreadable, the default 30 days). Only reads the
        properties; never changes them."""
        hours = [self.history_retention_hours]
        for t in tables:
            props = self._properties(t)
            h = interval_hours(props.get(PROP_RETENTION))
            if h is not None:
                hours.append(h)
            log = interval_hours(props.get(PROP_LOG))
            hours.append(DEFAULT_LOG_RETENTION_HOURS if log is None else log)
        return max(hours)

    def clear_history(self, tables) -> None:
        """On each table: the purge, if it has deletion vectors, and then `VACUUM` without `RETAIN` (the table
        retention applies, never zero)."""
        for t in tables:
            if self._properties(t).get(PROP_VECTORS, "").strip().lower() == "true":
                self._sql(f"REORG TABLE {self._name(t)} APPLY (PURGE)", label=f"erase: purge {t}")
            self._sql(f"VACUUM {self._name(t)}", label=f"erase: clear the history of {t}")

    def _name(self, logical: str) -> str:
        return f"`{self.catalog}`.`{self.schema}`.`{valid_name(self.prefix + logical)}`"

    def _sql(self, text: str, params: dict | None = None, label: str = "sql") -> list:
        """Runs one statement. On failure, `DestinationError` states the operation label (ours, fixed), the exception type
        and the platform error class, when present: never the exception text nor the SQL, which may carry a value."""
        try:
            return self.executor.sql(text, params)
        except DestinationError:
            raise
        except Exception as e:
            raise DestinationError(f"{label}: the platform refused ({_error_type(e)})") from None

    def _temp(self, name: str, columns, rows: list[dict], label: str | None = None) -> None:
        try:
            self.executor.temp_view(name, columns, rows)
        except Exception as e:
            raise DestinationError(f"{label or 'temporary view ' + name}: the platform refused the rows "
                                f"({_error_type(e)})") from None

    def _delete(self, logical: str, column: str, values, label: str) -> None:
        """Deletes from `logical` the rows with `column` in `values`, via `MERGE ... WHEN MATCHED THEN DELETE` against a
        temporary view (a `DELETE` with a subquery on a temporary view may be refused by the platform)."""
        values = sorted(set(values))
        if not values:
            return
        temp = f"people_erase_{logical}"
        self._temp(temp, ((column, "text"),), [{column: v} for v in values], f"{label} (view)")
        self._sql(f"MERGE INTO {self._name(logical)} AS t USING {temp} AS s ON t.{column} = s.{column} "
                  "WHEN MATCHED THEN DELETE", label=label)

    def _values(self, text: str, params: dict | None, label: str) -> list:
        return [r[0] for r in self._sql(text, params, label)]

    def _columns_of(self, logical: str) -> list[str]:
        return [str(r[0]).lower() for r in self._sql(
            f"SELECT column_name FROM `{self.catalog}`.information_schema.columns WHERE lower(table_schema) = "
            ":schema AND lower(table_name) = :table ORDER BY ordinal_position",
            {"schema": self.schema.lower(), "table": self.prefix + logical}, f"prepare: the columns of {logical}")]

    def _marked(self, logical: str) -> bool:
        return PROPERTY in {r[0] for r in self._sql(f"SHOW TBLPROPERTIES {self._name(logical)}",
                                                       label=f"prepare: the mark of {logical}")}

    def prepare(self) -> None:
        """Creates the tables that do not exist; checks all of them before creating any."""
        for logical, (columns, _) in TABLES.items():
            found = self._columns_of(logical)
            if found and found != [c for c, _ in columns]:
                # C4: an earlier version of the load itself (the mark, or the columns of an earlier version, D116)
                if from_previous_version(logical, found) or self._marked(logical):
                    raise DestinationError(f"the table {logical} is from an earlier load version, with other columns: "
                                        "recreate it with the admin's OK; nothing was deleted")
                raise DestinationError(f"the table {logical} already exists with other columns and is not from the load: "
                                    "nothing was deleted")
        for logical in RETIRED:
            if retired(logical, self._columns_of(logical)):
                raise DestinationError(f"the table {logical} is from an earlier load version and the load no longer "
                                    "has it: drop it with the admin's OK; nothing was deleted")
        sem = semantics.load()
        for logical, (columns, _) in TABLES.items():
            self._sql(f"CREATE TABLE IF NOT EXISTS {self._name(logical)} ({ddl(columns)}) USING DELTA "
                      f"COMMENT '{semantics.object_comment(sem, logical)}'", label=f"prepare: create {logical}")

    def last_mark(self, source: str) -> str | None:
        r = self._sql(f"SELECT mark FROM {self._name('load_state')} WHERE source = :source",
                      {"source": source}, "the source's last mark")
        return r[0][0] if r else None

    def _merge(self, logical: str, rows: list[dict]) -> None:
        if rows:
            columns, key = TABLES[logical]
            temp = f"people_load_{logical}"
            self._temp(temp, columns, rows, f"MERGE of {logical} (view)")
            self._sql(merge(self._name(logical), temp, columns, key), label=f"MERGE of {logical}")

    def write(self, source: str, mark: str, loaded_at: str, data: dict[str, list[dict]],
               rejected: list[dict], replace: bool = True, retry: list[dict] | None = None) -> None:
        """The interface order. The C1 removals are computed here, from simple reads (identifiers only, which do not
        leave this process), and applied via `MERGE ... DELETE`: no `DELETE` with a subquery. Without a transaction,
        the retry rows go in before the marker, and the removal of those that left after it (`_drop_departed_retry`)."""
        judged_table = self._name("judged_conversation")
        new = {l["conversation_id"] for l in data.get("judged_conversation", [])}
        replacing = replace and "judged_conversation" in data
        if replacing:  # the source replaces what it brought before (C1)
            old = self._sql(f"SELECT conversation_id, person_id FROM {judged_table} WHERE load_source = :source",
                                {"source": source}, "C1: the source's old conversations")
            self._delete("person_behavior_observation", "conversation_id", {c for c, _ in old},
                         "C1: the occurrences of the old conversations")
            self._sql(f"DELETE FROM {judged_table} WHERE load_source = :source", {"source": source},
                      "C1: the old conversations")
        self._delete("person_behavior_observation", "conversation_id", new,
                     "the old occurrences of the arriving conversations")
        self._sql(f"DELETE FROM {self._name('load_rejected')} WHERE source = :source", {"source": source},
                  "the source's old rejected rows")
        for logical in DATA_TABLES:
            self._merge(logical, data.get(logical, []))
        self._merge("load_rejected", [{**r, "source": source, "mark": mark, "loaded_at": loaded_at}
                                      for r in rejected])
        if replacing:  # a person from phase 1 sources with no judged conversation is removed; one from the registry stays
            with_conversation = set(self._values(f"SELECT DISTINCT person_id FROM {judged_table}", None,
                                             "C1: the people with a conversation"))
            from_phase_1 = set(self._values(f"SELECT person_id FROM {self._name('person')} WHERE roster_origin IN "
                                          "(:o1, :o2)", {"o1": PHASE_1_ORIGINS[0], "o2": PHASE_1_ORIGINS[1]},
                                          "C1: the people from the phase 1 sources"))
            self._delete("person", "person_id", from_phase_1 - with_conversation,
                         "C1: the person without a judged conversation, in person")
        if retry is not None:  # the new and changed rows before the marker
            self._merge(SESSION_RETRY, [{**r, "source": source} for r in retry])
        self._merge("load_state", [{
            "source": source, "mark": mark, "loaded_at": loaded_at, "rows_rejected": len(rejected),
            "rows_loaded": sum(len(data.get(n, [])) for n in ("judged_conversation", "person_behavior_observation"))}])
        if retry is not None:  # the rows that left, only after the marker
            self._drop_departed_retry(source, retry)

    def _drop_departed_retry(self, source: str, rows: list[dict]) -> None:
        """Removes the source's `session_retry` rows that are not in `rows`. Without a transaction, `write` merges the
        new rows before the marker and calls this after it: a failure midway leaves a row too many (tried again, or
        removed on the next write), never one too few, so a session that left the state because it came is only
        dropped once the marker that goes with it is in."""
        keep = {r["conversation_id"] for r in rows}
        table = self._name(SESSION_RETRY)
        if not keep:
            self._sql(f"DELETE FROM {table} WHERE source = :source", {"source": source},
                      "the source's old retry state")
            return
        present = self._values(f"SELECT conversation_id FROM {table} WHERE source = :source", {"source": source},
                               "the source's retry state")
        for cid in sorted(set(present) - keep):
            self._sql(f"DELETE FROM {table} WHERE source = :source AND conversation_id = :c",
                      {"source": source, "c": cid}, "a session that left the retry state")

    def retry_state(self, source: str) -> list[dict]:
        return self._read(SESSION_RETRY, "the source's retry state",
                          "WHERE source = :source ORDER BY conversation_id", {"source": source})

    def clear_texts(self, before: str) -> int:
        """D117 and D118: counts first, and only changes (and cleans the history of) a table that has something to change."""
        where = "WHERE day < CAST(:before AS DATE) AND (evidence IS NOT NULL OR rationale IS NOT NULL)"
        total, changed = 0, []
        for logical in TABLES_WITH_TEXT:
            table = self._name(logical)
            n = self._values(f"SELECT COUNT(*) FROM {table} {where}", {"before": before},
                              "text retention: count")
            n = int(n[0]) if n else 0
            if n:
                self._sql(f"UPDATE {table} SET evidence = NULL, rationale = NULL {where}", {"before": before},
                          "text retention")
                changed.append(logical)
                total += n
        if changed:
            self.clear_history(changed)
        return total

    # ---- 3b

    def _read(self, logical: str, label: str, where: str = "", params: dict | None = None) -> list[dict]:
        columns = TABLES[logical][0]
        rows = self._sql(f"SELECT {', '.join(c for c, _ in columns)} FROM {self._name(logical)} {where}", params,
                           label)
        return [{c: (v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else v)
                 for (c, _), v in zip(columns, r)} for r in rows]

    def write_people(self, rows: list[dict]) -> None:
        self._merge("person", rows)

    def erase_people(self, requests: list[dict], executed_at: str) -> int:
        """Per request: reads which tables have the person; writes the log entry, if the request does not have one yet
        (N1: before deleting, so a resume finds a half-done deletion); deletes via `DELETE` with a parameter and removes
        `person_id` from the access log (B1). At the end, the cleanup of the affected tables: the purge and `VACUUM`
        (B2-b.1). The purge confirmation is left to `clear_pending`, once the retention has passed. Phase 7: the
        derived tables (`PERSON_DERIVED`, without `person_id`) go into the log entry and the cleanup: the
        pre-publication version that still counted the person disappears with the retention; the current count only
        changes at the next publication."""
        logged, to_clear = 0, set()
        for p in requests:
            affected = [t for t in ERASABLE if self._sql(
                f"SELECT 1 FROM {self._name(t)} WHERE person_id = :p LIMIT 1", {"p": p["person_id"]},
                f"erase: search in {t}")]
            if not affected:  # nothing to delete; a log entry that failed before the mark gets it now (B5)
                self._mark_deleted(p["request_id"], executed_at)
                continue
            with_derived = affected + list(PERSON_DERIVED)
            if not self._sql(f"SELECT 1 FROM {self._name('deletion_log')} WHERE request_id = :id "
                             "LIMIT 1", {"id": p["request_id"]}, "erase: the log row already exists"):
                self._merge("deletion_log", [{
                    "request_id": p["request_id"], "requested_on": p["requested_on"], "executed_at": executed_at,
                    "affected_tables": ",".join(with_derived), "rows_deleted_at": None,
                    "purge_by": self.purge_by(executed_at, self.retention_hours(with_derived)),
                    "purge_confirmed_at": None}])
                logged += 1
            for t in affected:
                if t == ACCESS_LOG:
                    self._sql(f"UPDATE {self._name(t)} SET person_id = NULL WHERE person_id = :p",
                              {"p": p["person_id"]}, "erase: the access log")
                else:
                    self._sql(f"DELETE FROM {self._name(t)} WHERE person_id = :p", {"p": p["person_id"]},
                              f"erase: in {t}")
            self._mark_deleted(p["request_id"], executed_at)
            to_clear.update(with_derived)
        self.clear_history(sorted(to_clear))
        return logged

    def _mark_deleted(self, request_id: str, at: str) -> None:
        """B5: the mark that all the request's rows are gone; only on a log entry that does not have it yet."""
        self._sql(f"UPDATE {self._name('deletion_log')} SET rows_deleted_at = "
                  "CAST(:at AS TIMESTAMP) WHERE request_id = :id AND rows_deleted_at IS NULL",
                  {"at": at, "id": request_id}, "erase: mark the deleted rows")

    def pending_purges(self) -> list[dict]:
        return self._read("deletion_log", "purge: the pending ones",
                         "WHERE purge_confirmed_at IS NULL ORDER BY request_id")

    def confirm_purge(self, request_ids: list[str], at: str) -> None:
        for p in request_ids:
            self._sql(f"UPDATE {self._name('deletion_log')} SET purge_confirmed_at = "
                      "CAST(:at AS TIMESTAMP) WHERE request_id = :id", {"at": at, "id": p},
                      "purge: confirm")

    def individual_tables(self) -> dict[str, list[dict]]:
        return {t: self._read(t, f"aggregates: read {t}")
                for t in ("person", "judged_conversation", "person_behavior_observation")}

    def write_aggregates(self, months: list[str], data: dict[str, list[dict]]) -> None:
        for logical in COMPANY:
            if logical not in data:
                continue
            for m in months:
                self._sql(f"DELETE FROM {self._name(logical)} WHERE month = :month", {"month": m},
                          f"aggregates: remove the month of {logical}")
            self._merge(logical, data[logical])

    def write_judge_audit(self, rows: list[dict]) -> None:
        self._sql(f"DELETE FROM {self._name('judge_audit')}", label="audit: remove judge_audit")
        self._merge("judge_audit", rows)

    def write_action_effect(self, rows: list[dict]) -> None:
        self._sql(f"DELETE FROM {self._name('enablement_action_effect')}",
                  label="enablement: remove enablement_action_effect")
        self._merge("enablement_action_effect", rows)

    def aggregate_months(self) -> list[str]:
        union = " UNION ".join(f"SELECT DISTINCT month FROM {self._name(t)}" for t in WITH_MONTH)
        return sorted({v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else str(v)[:10]
                       for v in self._values(union, None, "os agregados: os meses publicados") if v is not None})

    def judged(self, conversation_ids: list[str]) -> dict[str, tuple]:
        if not conversation_ids:
            return {}
        self._temp("people_load_conversations", (("conversation_id", "text"),),
                         [{"conversation_id": c} for c in conversation_ids], "idempotency: the conversations (view)")
        return {r[0]: (r[1], r[2]) for r in self._sql(
            f"SELECT conversation_id, judge_version, catalog_version FROM {self._name('judged_conversation')} WHERE "
            "conversation_id IN (SELECT conversation_id FROM people_load_conversations)",
            label="idempotency: the already judged")}

    def log_access(self, row: dict) -> None:
        self._merge(ACCESS_LOG, [row])

    def accesses(self, person_id: str) -> list[dict]:
        return self._read(ACCESS_LOG, "portrait: the accesses",
                         "WHERE person_id = :p ORDER BY accessed_at, access_id", {"p": person_id})

    def read_individual(self, person_id: str, tables: list[str]) -> dict[str, list[dict]]:
        return {t: self._read(t, f"individual query: {t}", "WHERE person_id = :p", {"p": person_id})
                for t in query_tables(tables)}

    def write_cost(self, rows: list[dict]) -> None:
        self._merge("load_cost", rows)

    # ---- 3e

    def write_discovery_observations(self, rows: list[dict]) -> None:
        self._merge("new_behavior_observation", rows)

    def discovery_observations(self) -> list[dict]:
        return self._read("new_behavior_observation", "discovery: read the occurrences",
                         "ORDER BY variation_id, conversation_id")

    def publish_discovery(self, data: dict[str, list[dict]]) -> None:
        for logical in DISCOVERY:
            self._sql(f"DELETE FROM {self._name(logical)}", label=f"discovery: remove {logical}")
            self._merge(logical, data.get(logical, []))

    def discovery_for_enablement(self) -> dict[str, list[dict]]:
        return {l: self._read(l, f"discovery: read {l}", "ORDER BY " + ", ".join(TABLES[l][1])) for l in DISCOVERY}

    def apply_semantics(self, sem: dict) -> list[str]:
        """The comment of each table and column, the primary key and the foreign keys (informational constraints). If
        the mark of any table is not today's semantics version, reapplies on all: dropping one table's primary key
        (`CASCADE`) drops the foreign keys of the others that point to it."""
        version = sem["version"]
        if all({r[0]: r[1] for r in self._sql(f"SHOW TBLPROPERTIES {self._name(l)}",
                                              label=f"semantics: the mark of {l}")}.get(PROPERTY) == version
               for l in TABLES):
            return []
        for label, text in self.semantics_sql(sem, list(TABLES)):
            self._sql(text, label=label)
        for l in TABLES:
            self._sql(f"ALTER TABLE {self._name(l)} SET TBLPROPERTIES ('{PROPERTY}' = '{version}')",
                      label=f"semantics: mark {l}")
        return list(TABLES)

    def semantics_sql(self, sem: dict, logical_names: list[str]) -> list[tuple[str, str]]:
        """[(label, SQL)]: drop the old constraints, the comments, the NOT NULL and the primary key, and last the
        foreign keys. The label says which operation failed, on failure."""
        drops, keys, foreign = [], [], []
        for l in logical_names:
            p, full_name = sem["objects"][l], self._name(l)
            pk = valid_name(f"pk_{self.prefix}{l}")
            drops.append((f"semantics: drop the key of {l}",
                          f"ALTER TABLE {full_name} DROP CONSTRAINT IF EXISTS {pk} CASCADE"))
            keys.append((f"semantics: the comment of {l}",
                           f"COMMENT ON TABLE {full_name} IS '{semantics.object_comment(sem, l)}'"))
            for c in p["columns"]:
                keys.append((f"semantics: the comment of {l}.{c}", f"ALTER TABLE {full_name} ALTER COLUMN {c} "
                               f"COMMENT '{semantics.column_comment(sem, l, c)}'"))
            keys += [(f"semantics: NOT NULL on {l}.{c}", f"ALTER TABLE {full_name} ALTER COLUMN {c} SET NOT NULL")
                       for c in p["key"]]
            keys.append((f"semantics: the primary key of {l}",
                           f"ALTER TABLE {full_name} ADD CONSTRAINT {pk} PRIMARY KEY ({', '.join(p['key'])})"))
            for r in p.get("relations", []):
                fk = valid_name(f"fk_{self.prefix}{l}_{r['object']}")
                drops.insert(0, (f"semantics: drop the FK of {l} to {r['object']}",
                                 f"ALTER TABLE {full_name} DROP CONSTRAINT IF EXISTS {fk}"))
                if r.get("descriptive_only"):  # does not reference the target key: stays only in the comment
                    continue
                foreign.append((f"semantics: the FK of {l} to {r['object']}",
                                     f"ALTER TABLE {full_name} ADD CONSTRAINT {fk} FOREIGN KEY "
                                     f"({', '.join(r['columns'])}) REFERENCES {self._name(r['object'])} "
                                     f"({', '.join(r['object_columns'])})"))
        return drops + keys + foreign


def _value(kind: str, v):
    """The core ISO text in the Spark type: a date becomes `date`, a date-time becomes `datetime` in UTC; a decimal goes
    as `float` (`DOUBLE` does not accept `int`)."""
    if v is not None and kind == "decimal":
        return float(v)
    if v is None or kind not in ("date", "timestamp"):
        return v
    if kind == "date":
        return dt.date.fromisoformat(str(v)[:10])
    return dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))


class SparkExecutor:
    """The job executor: Databricks' own Spark session (the credential is the job's, never from a file)."""

    def __init__(self, spark):
        self.spark = spark

    def sql(self, text: str, params: dict | None = None) -> list:
        df = self.spark.sql(text, args=params) if params else self.spark.sql(text)
        return [tuple(r) for r in df.collect()]

    def temp_view(self, name: str, columns, rows: list[dict]) -> None:
        data = [tuple(_value(t, l.get(c)) for c, t in columns) for l in rows]
        self.spark.createDataFrame(data, schema=ddl(columns)).createOrReplaceTempView(name)

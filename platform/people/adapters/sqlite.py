"""Test adapter: the people tables in an SQLite file (`sqlite3`, from the standard library).

It serves the tests and anyone who wants to look at the tables without a data platform. Configuration: {"file",
"free_text" (only `no`)}. It writes each load in a transaction: it goes in whole or nothing goes in. Of the
semantics, SQLite keeps only the primary key (it has no comments); dates and date-times stay as ISO text, which
compares and sorts correctly.
"""

from __future__ import annotations

import sqlite3

from people_tables import (ACCESS_LOG, WITH_MONTH, COMPANY, PERSON_DERIVED, DISCOVERY, ERASABLE, PHASE_1_ORIGINS,
                             RETIRED, SESSION_RETRY, TABLES, TABLES_WITH_TEXT, Destination, DestinationError,
                             check_config,
                             from_previous_version, query_tables, retired)

TYPE = {"text": "TEXT", "integer": "INTEGER", "boolean": "INTEGER", "date": "TEXT", "timestamp": "TEXT",
        "decimal": "REAL"}
BOOLEANS = {name: [c for c, t in columns if t == "boolean"] for name, (columns, _) in TABLES.items()}


def _create(name: str, columns, key) -> str:
    cols = ", ".join(f"{c} {TYPE[t]}" for c, t in columns)
    return f"CREATE TABLE IF NOT EXISTS {name} ({cols}, PRIMARY KEY ({', '.join(key)}))"


def _merge(name: str, columns, key) -> str:
    names = [c for c, _ in columns]
    rest = [c for c in names if c not in key]
    return (f"INSERT INTO {name} ({', '.join(names)}) VALUES ({', '.join('?' for _ in names)}) "
            f"ON CONFLICT ({', '.join(key)}) DO UPDATE SET " + ", ".join(f"{c} = excluded.{c}" for c in rest))


def _rows(columns, data) -> list[tuple]:
    return [tuple(d.get(c) for c, _ in columns) for d in data]


class Adapter(Destination):
    name = "sqlite"

    def __init__(self, config: dict):
        check_config(config)
        self.path = str(config["file"])

    def connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def _read(self, name: str, where: str = "", params=()) -> list[dict]:
        columns = [c for c, _ in TABLES[name][0]]
        c = self.connect()
        try:
            rows = [dict(zip(columns, r)) for r in c.execute(f"SELECT {', '.join(columns)} FROM {name} {where}",
                                                               params)]
        finally:
            c.close()
        for l in rows:
            for col in BOOLEANS[name]:
                l[col] = None if l[col] is None else bool(l[col])
        return rows

    def _transaction(self, label: str, steps) -> None:
        c = self.connect()
        try:
            with c:
                steps(c)
        except (sqlite3.Error, OverflowError) as e:
            raise DestinationError(f"{label}: {type(e).__name__}") from None
        finally:
            c.close()

    def prepare(self) -> None:
        """Creates the tables that do not exist. One with the same name and other columns fails without deleting: it
        belongs to another owner, or to an earlier version of the load (recreate with the admin's OK). Checks all of
        them before creating any."""
        c = self.connect()
        try:
            with c:
                for name, (columns, _) in TABLES.items():
                    found = [r[1].lower() for r in c.execute(f"PRAGMA table_info({name})")]
                    if found and found != [n for n, _ in columns]:
                        if from_previous_version(name, found):
                            raise DestinationError(f"the table {name} is from an earlier load version, with other "
                                                "columns: recreate it with the admin's OK; nothing was deleted")
                        raise DestinationError(f"the table {name} already exists with other columns and is not from the load: "
                                            "nothing was deleted")
                for name in RETIRED:
                    if retired(name, [r[1].lower() for r in c.execute(f"PRAGMA table_info({name})")]):
                        raise DestinationError(f"the table {name} is from an earlier load version and the load no "
                                            "longer has it: drop it with the admin's OK; nothing was deleted")
                for name, (columns, key) in TABLES.items():
                    c.execute(_create(name, columns, key))
        finally:
            c.close()

    def last_mark(self, source: str) -> str | None:
        c = self.connect()
        try:
            r = c.execute("SELECT mark FROM load_state WHERE source = ?", (source,)).fetchone()
        finally:
            c.close()
        return r[0] if r else None

    def write(self, source: str, mark: str, loaded_at: str, data: dict[str, list[dict]],
               rejected: list[dict], replace: bool = True, retry: list[dict] | None = None) -> None:
        conversations = [(l["conversation_id"],) for l in data.get("judged_conversation", [])]
        replacing = replace and "judged_conversation" in data

        def steps(c):
            if replacing:  # the source replaces what it brought before (C1)
                c.execute("DELETE FROM person_behavior_observation WHERE conversation_id IN "
                          "(SELECT conversation_id FROM judged_conversation WHERE load_source = ?)", (source,))
                c.execute("DELETE FROM judged_conversation WHERE load_source = ?", (source,))
            c.executemany("DELETE FROM person_behavior_observation WHERE conversation_id = ?", conversations)
            c.execute("DELETE FROM load_rejected WHERE source = ?", (source,))
            for name in ("behavior_catalog", "person", "judged_conversation", "person_behavior_observation"):
                columns, key = TABLES[name]
                c.executemany(_merge(name, columns, key), _rows(columns, data.get(name, [])))
            columns, key = TABLES["load_rejected"]
            c.executemany(_merge("load_rejected", columns, key),
                          _rows(columns, [{**r, "source": source, "mark": mark, "loaded_at": loaded_at}
                                            for r in rejected]))
            if replacing:  # a person from phase 1 sources with no judged conversation is removed; one from the registry stays
                placeholders = ", ".join("?" for _ in PHASE_1_ORIGINS)
                c.execute(f"DELETE FROM person WHERE roster_origin IN ({placeholders}) AND person_id NOT IN "
                          "(SELECT person_id FROM judged_conversation)", PHASE_1_ORIGINS)
            if retry is not None:  # the retry state goes in with the marker, in the same transaction
                c.execute(f"DELETE FROM {SESSION_RETRY} WHERE source = ?", (source,))
                columns, key = TABLES[SESSION_RETRY]
                c.executemany(_merge(SESSION_RETRY, columns, key),
                              _rows(columns, [{**r, "source": source} for r in retry]))
            columns, key = TABLES["load_state"]
            c.execute(_merge("load_state", columns, key),
                      (source, mark, sum(len(data.get(n, [])) for n in ("judged_conversation",
                                                                          "person_behavior_observation")),
                       len(rejected), loaded_at))

        self._transaction("the write did not go in", steps)

    def retry_state(self, source: str) -> list[dict]:
        return self._read(SESSION_RETRY, "WHERE source = ? ORDER BY conversation_id", (source,))

    def clear_texts(self, before: str) -> int:
        changed = []
        self._transaction("text retention did not go in", lambda c: changed.extend(c.execute(
            f"UPDATE {t} SET evidence = NULL, rationale = NULL WHERE day < ? AND "
            "(evidence IS NOT NULL OR rationale IS NOT NULL)", (before,)).rowcount for t in TABLES_WITH_TEXT))
        return sum(changed)

    def _write_by_merge(self, name: str, rows: list[dict], label: str) -> None:
        columns, key = TABLES[name]
        self._transaction(label, lambda c: c.executemany(_merge(name, columns, key), _rows(columns, rows)))

    # ---- 3b

    def write_people(self, rows: list[dict]) -> None:
        self._write_by_merge("person", rows, "the roster people did not go in")

    def erase_people(self, requests: list[dict], executed_at: str) -> int:
        """No history: SQLite keeps no earlier version of the table; `purge_by` is the delete itself, and so is the
        confirmation. All in one transaction."""
        logged, to_clear = [], set()

        def steps(c):
            columns, key = TABLES["deletion_log"]
            for p in requests:
                pid = p["person_id"]
                affected = [t for t in ERASABLE
                            if c.execute(f"SELECT 1 FROM {t} WHERE person_id = ? LIMIT 1", (pid,)).fetchone()]
                if affected:
                    # phase 7: the derived ones (without `person_id`) go into the log and into the history cleanup
                    with_derived = affected + list(PERSON_DERIVED)
                    if not c.execute("SELECT 1 FROM deletion_log WHERE request_id = ?",
                                     (p["request_id"],)).fetchone():  # the log entry before deleting (N1)
                        row = {"request_id": p["request_id"], "requested_on": p["requested_on"],
                                 "executed_at": executed_at, "affected_tables": ",".join(with_derived),
                                 "rows_deleted_at": None,
                                 "purge_by": self.purge_by(executed_at, self.retention_hours(with_derived)),
                                 "purge_confirmed_at": None if self.keeps_history else executed_at}
                        c.execute(_merge("deletion_log", columns, key), _rows(columns, [row])[0])
                        logged.append(p["request_id"])
                    for t in affected:
                        if t == ACCESS_LOG:
                            c.execute(f"UPDATE {ACCESS_LOG} SET person_id = NULL WHERE person_id = ?", (pid,))
                        else:
                            c.execute(f"DELETE FROM {t} WHERE person_id = ?", (pid,))
                    to_clear.update(with_derived)
                # B5: the mark after all the DELETEs (and on the log entry left without it)
                c.execute("UPDATE deletion_log SET rows_deleted_at = ? WHERE request_id = ? "
                          "AND rows_deleted_at IS NULL", (executed_at, p["request_id"]))

        self._transaction("the erase did not go in", steps)
        if to_clear and self.keeps_history:
            self.clear_history(sorted(to_clear))
        return len(logged)

    def pending_purges(self) -> list[dict]:
        return self._read("deletion_log", "WHERE purge_confirmed_at IS NULL ORDER BY request_id")

    def confirm_purge(self, request_ids: list[str], at: str) -> None:
        self._transaction("the purge confirmation did not go in", lambda c: c.executemany(
            "UPDATE deletion_log SET purge_confirmed_at = ? WHERE request_id = ?",
            [(at, p) for p in request_ids]))

    def individual_tables(self) -> dict[str, list[dict]]:
        return {t: self._read(t) for t in ("person", "judged_conversation", "person_behavior_observation")}

    def write_aggregates(self, months: list[str], data: dict[str, list[dict]]) -> None:
        def steps(c):
            for name in COMPANY:
                if name not in data:
                    continue
                columns, key = TABLES[name]
                c.executemany(f"DELETE FROM {name} WHERE month = ?", [(m,) for m in months])
                c.executemany(_merge(name, columns, key), _rows(columns, data[name]))

        self._transaction("the aggregates did not go in", steps)

    def write_judge_audit(self, rows: list[dict]) -> None:
        columns, key = TABLES["judge_audit"]

        def steps(c):
            c.execute("DELETE FROM judge_audit")
            c.executemany(_merge("judge_audit", columns, key), _rows(columns, rows))

        self._transaction("the judge audit did not go in", steps)

    def write_action_effect(self, rows: list[dict]) -> None:
        columns, key = TABLES["enablement_action_effect"]

        def steps(c):
            c.execute("DELETE FROM enablement_action_effect")
            c.executemany(_merge("enablement_action_effect", columns, key), _rows(columns, rows))

        self._transaction("the action effect did not go in", steps)

    def aggregate_months(self) -> list[str]:
        c = self.connect()
        try:
            return sorted({str(r[0])[:10] for t in WITH_MONTH
                           for r in c.execute(f"SELECT DISTINCT month FROM {t}") if r[0] is not None})
        finally:
            c.close()

    def judged(self, conversation_ids: list[str]) -> dict[str, tuple]:
        c = self.connect()
        try:
            found = {}
            for cid in conversation_ids:
                r = c.execute("SELECT judge_version, catalog_version FROM judged_conversation "
                              "WHERE conversation_id = ?", (cid,)).fetchone()
                if r:
                    found[cid] = tuple(r)
            return found
        finally:
            c.close()

    def log_access(self, row: dict) -> None:
        self._write_by_merge(ACCESS_LOG, [row], "the access log row did not go in")

    def accesses(self, person_id: str) -> list[dict]:
        return self._read(ACCESS_LOG, "WHERE person_id = ? ORDER BY accessed_at, access_id", (person_id,))

    def read_individual(self, person_id: str, tables: list[str]) -> dict[str, list[dict]]:
        return {t: self._read(t, "WHERE person_id = ?", (person_id,)) for t in query_tables(tables)}

    def write_cost(self, rows: list[dict]) -> None:
        self._write_by_merge("load_cost", rows, "the cost did not go in")

    # ---- 3e

    def write_discovery_observations(self, rows: list[dict]) -> None:
        self._write_by_merge("new_behavior_observation", rows, "the discovery occurrences did not go in")

    def discovery_observations(self) -> list[dict]:
        return self._read("new_behavior_observation", "ORDER BY variation_id, conversation_id")

    def publish_discovery(self, data: dict[str, list[dict]]) -> None:
        def steps(c):
            for name in DISCOVERY:
                columns, key = TABLES[name]
                c.execute(f"DELETE FROM {name}")
                c.executemany(_merge(name, columns, key), _rows(columns, data.get(name, [])))

        self._transaction("the discovery was not published", steps)

    def discovery_for_enablement(self) -> dict[str, list[dict]]:
        return {name: self._read(name, "ORDER BY " + ", ".join(TABLES[name][1])) for name in DISCOVERY}

    def apply_semantics(self, semantics: dict) -> list[str]:
        """SQLite has no comments: the primary key is already in the creation. Nothing to apply."""
        return []

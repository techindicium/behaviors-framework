"""Exports sessions kept in a Delta table in the OTLP logs shape to OTLP JSON files, one per session, plus the roster
those sessions need, so the load job reads them through the `otlp_file` monitoring adapter. Example for an Installation
whose telemetry lands in a table instead of files; it runs on Databricks (a Python task), never in the core.

The table has one row per session: a session key column, a team column and a `resourceLogs` column (the OTLP
`resourceLogs` array: `resource.attributes`, `scopeLogs[].logRecords[]` with `attributes`, `body` and the times).

- **The sample:** sessions started in `[--start, --end)` that have at least one `user_prompt` event, in the order of
  the SHA-256 of the session key (deterministic, no date bias), up to `--limit`;
- **the files:** `<--out>/otlp/<first 16 hex of the SHA-256 of the session key>.json`, each `{"resourceLogs": [...]}`;
- **the roster:** `<--out>/roster.json`, one person per identity found in `--person-attribute` (the first value in
  the session's records), with the team from `--team-column`, lowercased and with anything outside `[a-z0-9_-]`
  turned into `-`. A person with sessions in more than one team keeps the first in sample order;
- **output:** counts only (sessions, people, teams, bytes). Never a key, an identity or any record text.

Writing goes only under `--out` (a restricted volume); the folder is emptied first so a rerun does not mix samples.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

_TEAM_OUT = re.compile(r"[^a-z0-9_-]+")
_NAME = re.compile(r"[A-Za-z0-9_]+(\.[A-Za-z0-9_]+){2}")
_COLUMN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def team_id(area) -> str | None:
    if not isinstance(area, str) or not area.strip():
        return None
    t = _TEAM_OUT.sub("-", area.strip().lower()).strip("-")[:64]
    return t if t and t[0].isalnum() else None


def file_name(session_key: str) -> str:
    return hashlib.sha256(session_key.encode("utf-8")).hexdigest()[:16] + ".json"


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Export OTLP-shaped table rows to OTLP JSON files and a roster.")
    p.add_argument("--table", required=True)
    p.add_argument("--session-column", default="session_key")
    p.add_argument("--team-column", default="area")
    p.add_argument("--time-column", default="session_started_at")
    p.add_argument("--person-attribute", default="user.email")
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--limit", type=int, required=True)
    p.add_argument("--out", required=True)
    a = p.parse_args(argv)
    if not _NAME.fullmatch(a.table):
        raise SystemExit("EXPORT: failed (--table: <catalog>.<schema>.<table>)")
    for c in (a.session_column, a.team_column, a.time_column):
        if not _COLUMN.fullmatch(c):
            raise SystemExit("EXPORT: failed (a column name outside [A-Za-z0-9_])")
    if not a.out.startswith("/Volumes/") or a.limit < 1:
        raise SystemExit("EXPORT: failed (--out must be a volume path and --limit at least 1)")
    return a


def main(argv=None) -> None:
    a = parse_args(argv)
    from pyspark.sql import SparkSession  # only exists on Databricks
    from pyspark.sql import functions as F
    spark = SparkSession.builder.getOrCreate()
    records = F.flatten(F.transform(F.col("resourceLogs"),
                                    lambda rl: F.flatten(F.transform(rl["scopeLogs"], lambda sl: sl["logRecords"]))))
    attrs = F.flatten(F.transform(records, lambda lr: lr["attributes"]))
    df = (spark.table(a.table)
          .where((F.col(a.time_column) >= F.lit(a.start).cast("timestamp"))
                 & (F.col(a.time_column) < F.lit(a.end).cast("timestamp")))
          .withColumn("_attrs", attrs)
          .where(F.exists("_attrs", lambda x: (x["key"] == "event.name")
                          & (x["value"]["stringValue"] == "user_prompt")))
          .withColumn("_person", F.filter("_attrs", lambda x: (x["key"] == a.person_attribute)
                                          & x["value"]["stringValue"].isNotNull())[0]["value"]["stringValue"])
          .where(F.col("_person").isNotNull())
          .withColumn("_order", F.sha2(F.col(a.session_column), 256))
          .orderBy("_order").limit(a.limit)
          .select(F.col(a.session_column).alias("k"), F.col(a.team_column).alias("team"),
                  F.col("_person").alias("person"), F.to_json(F.struct("resourceLogs")).alias("j")))
    rows = df.collect()
    out = Path(a.out)
    if out.exists():
        shutil.rmtree(out)
    (out / "otlp").mkdir(parents=True)
    people, total = {}, 0
    for r in rows:
        data = r["j"].encode("utf-8")
        (out / "otlp" / file_name(r["k"])).write_bytes(data)
        total += len(data)
        people.setdefault(r["person"], team_id(r["team"]))
    roster = [{"identity": p, "other_identities": [], "team_id": t, "since": None, "erase": None}
              for p, t in people.items()]
    (out / "roster.json").write_text(json.dumps(roster, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"sessions": len(rows), "people": len(people),
                      "teams": len({t for t in people.values() if t}), "bytes": total}))


if __name__ == "__main__":
    main(sys.argv[1:])

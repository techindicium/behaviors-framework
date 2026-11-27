"""The entry point of the judge's measurement on Databricks (`table_meter.measure`): the answer key goes through the
people load with the Databricks destination under its own table prefix (`meter_` by default, in the same schema as
the real load), the judge runs through the configured model (the Unity Gateway, for instance), and the score comes from
the tables.

The task runs this file with the deployed people code (`--code`, the bundle's `platform/people`) and the answer key
(`--answer-key`), both copied to the workspace next to it. From the secret scope (`--secret-store`): the pseudonym salt
(`--salt-key`) and the model credential (`--model-key`), which stays in the environment only during the load. Prints
the summary in JSON, counts only."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path


def _this_file() -> Path:
    """The task runs the file through `exec`, without `__file__`; there the path comes in `sys.argv[0]`."""
    try:
        return Path(__file__).resolve()
    except NameError:
        return Path(sys.argv[0]).resolve()


METER = _this_file().parents[1]
sys.path.append(str(METER))  # at the end: the people code's `adapters` package comes first

import table_meter  # noqa: E402


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="The people judge's measurement over the answer key, on Databricks.")
    p.add_argument("--catalog", required=True)
    p.add_argument("--schema", required=True)
    p.add_argument("--table-prefix", default="meter_")
    p.add_argument("--restricted", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--secret-store", required=True)
    p.add_argument("--model-key", required=True)
    p.add_argument("--salt-key", required=True)
    p.add_argument("--prices", default="")
    p.add_argument("--language", choices=("pt", "en"), default="pt")
    p.add_argument("--code", default="")
    p.add_argument("--answer-key", default="")
    p.add_argument("--as-of", default="")
    p.add_argument("--resume", choices=("yes", "no"), default="no",
                   help="continue an interrupted round: keep the staged conversations and the complete judge folders")
    return p.parse_args(argv)


def main(argv=None) -> int:
    a = parse_args(argv)
    table_meter.use_code(Path(a.code) if a.code else None)
    import model as model_mod
    from adapters import databricks
    from adapters import databricks_job
    from pyspark.dbutils import DBUtils
    from pyspark.sql import SparkSession
    spark = SparkSession.builder.getOrCreate()
    read_secret = DBUtils(spark).secrets.get
    folder = Path(a.answer_key) if a.answer_key else table_meter.ANSWER_KEY
    conf = model_mod.check_config(json.loads(Path(a.model).read_text(encoding="utf-8")))
    destination = databricks.Adapter({"catalog": a.catalog, "schema": a.schema, "free_text": "no",
                                      "table_prefix": a.table_prefix}, databricks.SparkExecutor(spark))

    def read_table(logical, columns):
        try:
            return [r.asDict() for r in spark.sql(f"SELECT {', '.join(columns)} FROM {destination._name(logical)}")
                    .collect()]
        except Exception:  # the table does not exist before the first load
            return []

    salt = databricks_job.clean_secret(read_secret(a.secret_store, a.salt_key)).encode("utf-8")
    os.environ[conf["credential_variable"]] = databricks_job.clean_secret(read_secret(a.secret_store, a.model_key))
    try:
        result = table_meter.measure(destination, read_table, table_meter.read_answer_key(folder), folder,
                                     Path(a.restricted), a.as_of or dt.datetime.now(dt.timezone.utc).date().isoformat(),
                                     salt, conf, databricks_job.read_prices(a.prices or None), a.language,
                                     resume=a.resume == "yes")
    finally:
        os.environ.pop(conf["credential_variable"], None)
    print(json.dumps(result, ensure_ascii=False, indent=1, default=str))
    return 0 if result["score"]["totals"]["cases"] else 2


if __name__ == "__main__":
    code = main()
    if code:
        raise SystemExit(code)

"""Phase 6: the c1 dashboard on Claude Data (`dashboard/`).

- each query only cites tables and columns that exist in the semantic layer, and runs (on a test database, with the
  test dialect) returning the columns the dashboard expects;
- no aggregate query reads an individual table, aggregates, or computes: the dashboard reads the cells as the table
  publishes them, and nothing sums bands or rebuilds a count from a suppressed cell;
- no query reads an old version of a table (the platform history);
- the individual queries read only the tables with excerpts, say they require the individual read group, do not
  return person, conversation, team, day or event, and only bring excerpts with 5 distinct people or more;
- each filter has a pattern that pins the value;
- the HTML uses no network and no `innerHTML`, is up to date with `build.py`, and the embedded fictitious data has the
  output columns of each query;
- every label of the HTML is in the texts file.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE, ROOT

DASHBOARD = ROOT / "dashboard"
SEMANTICS = PEOPLE / "semantics"
TEXTS = PEOPLE / "texts" / "pt.json"
EXAMPLE_DIALECT = ROOT / "installation" / "example-databricks" / "dashboard-dialect.json"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


build = _load("dashboard_build", DASHBOARD / "build.py")
if str(PEOPLE) not in sys.path:
    sys.path.insert(0, str(PEOPLE))
import people_tables  # noqa: E402

AGGREGATE_MAY_READ = set(people_tables.AGGREGATE) | set(people_tables.DISCOVERY) | {"load_cost"}
INDIVIDUAL = (set(people_tables.INDIVIDUAL) | set(people_tables.DISCOVERY_INDIVIDUAL)
              | {"individual_access_log"})
INDIVIDUAL_MAY_READ = set(people_tables.TABLES_WITH_TEXT)
NEVER_IN_INDIVIDUAL_OUTPUT = {"person_id", "conversation_id", "team_id_at_time", "day", "event_ref", "event_refs",
                              "variation_id", "loaded_at"}
AGGREGATION = re.compile(r"\b(SUM|AVG|COUNT|MIN|MAX|STDDEV\w*|VAR\w*|MEDIAN|PERCENTILE\w*|ANY_VALUE|FIRST_VALUE|"
                         r"LAST_VALUE|LAG|LEAD|COLLECT_\w+|ARRAY_AGG|STRING_AGG|LISTAGG|GROUP_CONCAT)\s*\(", re.I)
HISTORY = re.compile(r"VERSION\s+AS\s+OF|TIMESTAMP\s+AS\s+OF|FOR\s+SYSTEM_TIME|\bHISTORY\b|table_changes|"
                     r"\bCHANGES\b|@v\d|\bAT\s*\(\s*(?:TIMESTAMP|OFFSET|STATEMENT)", re.I)
PARAMETER = re.compile(r"\{\{([a-z_]+)\}\}")
TABLE_PREFIX = re.compile(r"\{catalog\}\.\{schema\}\.([a-z_]+)")
# the network source: only the SVG namespace, which is text and loads nothing
NETWORK = re.compile(r"https?://(?!www\.w3\.org/2000/svg\")|\bfetch\s*\(|XMLHttpRequest|WebSocket|EventSource|"
                     r"sendBeacon|\bimport\s*\(|<link\b|<iframe\b|<img\b|\ssrc\s*=|@import|url\s*\(|navigator\.", re.I)
RAW_HTML = re.compile(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\s*\(|new\s+Function", re.I)
REAL_DATA = re.compile(r"R\$\s*\d|\b[\w.+-]+@[\w-]+\.[\w.]+\b")
TOOLS = re.compile(r"Databricks|Airflow|Jira|Atlassian|GitHub|GitLab|DADOS-\d|Snowflake|BigQuery|Redshift|"
                   r"Spark|Unity Catalog", re.I)


def semantics() -> dict:
    pieces = {}
    for path in sorted(SEMANTICS.glob("*.json")):
        pieces.update(json.loads(path.read_bytes().decode("utf-8"))["objects"])
    return pieces


SEM = semantics()
QUERIES = build.read_queries()


def columns(table: str) -> set:
    return set(SEM[table]["columns"])


def clean(sql: str) -> str:
    """Without comments and without the content of quoted texts (it becomes `''`)."""
    return re.sub(r"'[^']*'", "''", build.strip_comments(sql))


# the numbers the behavior detail (`08_behavior_detail`) brings, all null in a suppressed cell
PRACTICE_NUMBERS = ("practice_frequency", "practice_rate", "situation_rate", "conversations_judged",
                    "conversations_with_situation", "conversations_practiced", "conversations_missed",
                    "eligible_people", "practicing_people", "people_practice_rate")


def bands() -> set:
    """The columns the table publishes as a band (text: <3, 3-9, 10-19, ...): they never enter a calculation."""
    return {c for p in SEM.values() for c, d in p["columns"].items()
            if re.search(r"faixa|<5|\(R5\)", d.get("format", "") + " " + (d.get("description", {}).get("pt") or ""))}


def analyze(sql: str) -> dict:
    """The tables (alias -> table), the CTEs (alias -> cte), the output names and the citation problems."""
    s = clean(sql)
    problems = []
    tables, ctes, cte_aliases = {}, set(), {}
    for m in re.finditer(r"\{catalog\}\.\{schema\}\.([a-z_]+)(\s+AS\s+([a-z_]+))?", s):
        if not m.group(3):
            problems.append(f"table without an AS alias: {m.group(1)}")
        else:
            tables[m.group(3)] = m.group(1)
    ctes = set(re.findall(r"(?:\bWITH|,)\s*([a-z_]+)\s+AS\s*\(", s))
    for m in re.finditer(r"\b(?:FROM|JOIN)\s+([a-z_]+)\s+AS\s+([a-z_]+)", s):
        if m.group(1) not in ctes:
            problems.append(f"FROM/JOIN of something that is neither a module table nor a CTE: {m.group(1)}")
        cte_aliases[m.group(2)] = m.group(1)
    for m in re.finditer(r"\b(?:FROM|JOIN)\s+(\S+)", s):
        target = m.group(1)
        if not (target.startswith("{catalog}.{schema}.") or target in ctes):
            problems.append(f"FROM/JOIN outside the prefix: {target}")
    outputs = set(re.findall(r"\bAS\s+([a-z_][a-z0-9_]*)", s))
    real = set(tables.values())
    all_columns = set().union(*(columns(t) for t in real)) if real else set()
    without_tables = TABLE_PREFIX.sub(" ", s)
    for m in re.finditer(r"\b([a-z_]+)\.([a-z_][a-z0-9_]*)", without_tables):
        alias, col = m.group(1), m.group(2)
        if alias in tables:
            if col not in columns(tables[alias]):
                problems.append(f"{tables[alias]}.{col} is not in the semantics")
        elif alias in cte_aliases:
            # a CTE column belongs to a table of the query or is computed in it, with a name (AS), like the order of
            # each person's excerpts
            if col not in all_columns and col not in outputs:
                problems.append(f"{alias}.{col}: a column no table of the query has")
        else:
            problems.append(f"unknown alias: {alias}")
    loose = re.sub(r"\b[a-z_]+\.[a-z_][a-z0-9_]*", " ", without_tables)
    for name in set(re.findall(r"\b[a-z_][a-z0-9_]*\b", loose)):
        if name not in tables and name not in cte_aliases and name not in ctes and name not in outputs \
                and name not in all_columns:
            problems.append(f"loose name that is not a column, alias or CTE: {name}")
    return {"tables": tables, "real": real, "ctes": ctes, "problems": problems, "clean": s}


class Manifest(unittest.TestCase):
    def test_every_query_is_in_the_manifest_and_vice_versa(self):
        in_files = {p.relative_to(DASHBOARD).as_posix() for p in (DASHBOARD / "queries").rglob("*.sql")}
        self.assertEqual(in_files, {c["file"] for c in QUERIES})
        ids = [c["id"] for c in QUERIES]
        self.assertEqual(len(ids), len(set(ids)))

    def test_the_header_says_the_id_and_the_access_and_the_folder_matches(self):
        for c in QUERIES:
            with self.subTest(c["id"]):
                self.assertIn(c["access"], ("aggregate", "individual"))
                self.assertTrue(c["file"].startswith(f"queries/{c['access']}/"))
                self.assertIn(f"-- query: {c['id']}\n", c["sql"])
                self.assertIn(f"-- access: {c['access']}\n", c["sql"])
                self.assertRegex(c["sql"], r"-- visual: \S")

    def test_the_parameters_are_the_manifest_s_and_each_has_a_pinning_pattern(self):
        man = build.manifest()["parameters"]
        for c in QUERIES:
            with self.subTest(c["id"]):
                used = set(PARAMETER.findall(c["sql"]))
                self.assertEqual(used, set(c["parameters"]))
                for p in used:
                    self.assertIn(p, man)
                    # the filter only appears between quotes, as text or a date
                    self.assertEqual(len(re.findall(r"\{\{" + p + r"\}\}", c["sql"])),
                                     len(re.findall(r"'\{\{" + p + r"\}\}'", c["sql"])))
        for name, rule in man.items():
            with self.subTest(name):
                pattern = re.compile(rule["pattern"])
                self.assertTrue(rule["pattern"].startswith("^") and rule["pattern"].endswith("$"))
                for bad in ("x' OR '1'='1", "a\\b", "a b", "a;b", "", "2026-11-30'--"):
                    self.assertIsNone(pattern.fullmatch(bad), bad)

    def test_the_patterns_accept_the_real_values(self):
        man = build.manifest()["parameters"]
        good = {"month": "2026-11-30", "month_before": "2026-08-31", "month_start": "2026-06-30",
                "cost_month_start": "2026-09-01", "group_code": "other_teams",
                "behavior": "person-protects-sensitive-data", "new_behavior_id": "g-0123456789abcdef"}
        self.assertEqual(set(good), set(man))
        for name, value in good.items():
            self.assertRegex(value, man[name]["pattern"])

    def test_month_is_only_the_end_of_the_month(self):
        """Phase 7 critique: the excerpts window is not a free filter. `month` only accepts the last day of a month
        (two runs do not differ by one day, and the difference does not isolate that day's excerpts), and the window
        start comes from it in the query, without a parameter."""
        import calendar
        pattern = re.compile(build.manifest()["parameters"]["month"]["pattern"])
        for year in (2025, 2026, 2028, 2030, 2032, 2096):
            for month in range(1, 13):
                last = calendar.monthrange(year, month)[1]
                for day in range(1, 32):
                    value = f"{year:04d}-{month:02d}-{day:02d}"
                    self.assertEqual(bool(pattern.fullmatch(value)), day == last, value)
        self.assertNotIn("window_start", build.manifest()["parameters"])
        for c in QUERIES:
            self.assertNotIn("{{window_start}}", c["sql"], c["id"])

    def test_each_query_has_a_title_and_description_in_the_texts_file(self):
        tx = json.loads(TEXTS.read_bytes().decode("utf-8"))["dashboard_queries"]
        for c in QUERIES:
            self.assertTrue(tx[c["id"]]["title"] and tx[c["id"]]["description"], c["id"])
        for c in QUERIES:
            if c["access"] == "individual":
                self.assertIn("grupo de leitura individual", tx[c["id"]]["description"])


class TablesAndColumns(unittest.TestCase):
    def test_only_cites_tables_and_columns_of_the_semantics(self):
        for c in QUERIES:
            with self.subTest(c["id"]):
                a = analyze(c["sql"])
                self.assertEqual(a["problems"], [])
                self.assertTrue(a["real"])
                for t in a["real"]:
                    self.assertIn(t, SEM)
                    self.assertIn(t, people_tables.TABLES)

    def test_the_semantics_of_the_read_tables_has_the_table_s_columns(self):
        read = set().union(*(analyze(c["sql"])["real"] for c in QUERIES))
        for t in read:
            self.assertEqual(columns(t), {n for n, _ in people_tables.TABLES[t][0]}, t)

    def test_the_guard_catches_a_made_up_column_and_an_outside_table(self):
        bad = ("SELECT p.taxa_exata, nota FROM {catalog}.{schema}.company_behavior_practice AS p "
               "JOIN outra_coisa AS o ON o.x = p.group_code")
        problems = analyze(bad)["problems"]
        self.assertTrue(any("taxa_exata" in x for x in problems))
        self.assertTrue(any("nota" in x for x in problems))
        self.assertTrue(any("outra_coisa" in x for x in problems))


class Suppression(unittest.TestCase):
    def aggregate(self):
        return [c for c in QUERIES if c["access"] == "aggregate"]

    def test_no_aggregate_query_reads_an_individual_table(self):
        for c in self.aggregate():
            with self.subTest(c["id"]):
                real = analyze(c["sql"])["real"]
                self.assertEqual(real & INDIVIDUAL, set())
                self.assertTrue(real <= AGGREGATE_MAY_READ, real - AGGREGATE_MAY_READ)

    def test_no_aggregate_query_aggregates_or_computes(self):
        """No aggregation function, window, GROUP BY or operator: the cell comes out as the table published it (the
        suppression is on write). This is what prevents summing bands or getting the hidden cell by the difference."""
        for c in self.aggregate():
            with self.subTest(c["id"]):
                s = analyze(c["sql"])["clean"]
                self.assertIsNone(AGGREGATION.search(s))
                self.assertNotRegex(s, r"\bGROUP\s+BY\b|\bHAVING\b|\bOVER\s*\(|\bUNION\b|\bEXCEPT\b|\bMINUS\b")
                self.assertNotRegex(s, r"[+*/%]|\s-\s|\|\|")

    def test_no_query_puts_a_band_in_a_calculation(self):
        bd = bands()
        self.assertTrue({"eligible_people", "practicing_people", "people_observed", "distinct_people",
                         "people"} <= bd)
        for c in QUERIES:
            s = analyze(c["sql"])["clean"]
            for m in AGGREGATION.finditer(s):
                inside = s[m.end():s.index(")", m.end())]
                self.assertEqual(set(re.findall(r"[a-z_]+", inside)) & bd - {"person_id"}, set(), c["id"])
            for col in bd:
                self.assertNotRegex(s, rf"[+*/-]\s*\w*\.?{col}\b|\b{col}\s*[+*/-]", c["id"])

    def test_no_query_reads_an_old_table_version(self):
        for c in QUERIES:
            self.assertIsNone(HISTORY.search(build.strip_comments(c["sql"])), c["id"])

    def test_the_calculation_guard_catches_the_sum_of_bands(self):
        s = clean("SELECT SUM(p.eligible_people) AS x FROM {catalog}.{schema}.company_behavior_practice AS p")
        self.assertIsNotNone(AGGREGATION.search(s))
        self.assertIsNotNone(HISTORY.search("SELECT * FROM t VERSION AS OF 3"))

    def test_the_suppressed_cell_comes_with_the_mark(self):
        """Whoever reads the rate also reads the suppression and the reason: the dashboard does not confuse hidden with
        zero."""
        for c in self.aggregate():
            output = build.output_columns(c["sql"])
            if {"practice_rate", "practice_frequency"} & set(output):
                self.assertTrue({"suppressed", "suppression_reason", "catalog_version"} <= set(output), c["id"])


class Individual(unittest.TestCase):
    def individual_tables(self):
        return [c for c in QUERIES if c["access"] == "individual"]

    def test_they_exist_and_read_only_the_tables_with_excerpts(self):
        self.assertEqual({c["id"] for c in self.individual_tables()}, {"10_behavior_excerpts", "11_shadow_excerpts"})
        for c in self.individual_tables():
            self.assertTrue(analyze(c["sql"])["real"] <= INDIVIDUAL_MAY_READ, c["id"])

    def test_they_say_they_require_the_individual_read_group(self):
        for c in self.individual_tables():
            self.assertIn("-- Requires the individual-read group", c["sql"], c["id"])
            self.assertIn("Never share this query live", c["sql"], c["id"])

    def test_they_say_why_they_stay_out_of_the_access_log(self):
        # the semantics of the read table states both reads; the query says why this one does not enter the log
        for c in self.individual_tables():
            self.assertIn("-- Out of the access log:", c["sql"], c["id"])
            self.assertIn("option c", c["sql"], c["id"])
            for table in analyze(c["sql"])["real"]:
                description = SEM[table]["description"]["pt"]
                self.assertIn("registro de acessos", description, table)
                self.assertIn("5 pessoas distintas ou mais com trecho", description, table)

    def test_they_return_no_person_conversation_team_day_or_event(self):
        for c in self.individual_tables():
            output = set(build.output_columns(c["sql"]))
            self.assertEqual(output & NEVER_IN_INDIVIDUAL_OUTPUT, set(), c["id"])
            self.assertTrue({"evidence", "rationale"} <= output, c["id"])

    def test_only_with_5_distinct_people_and_without_expired_text(self):
        for c in self.individual_tables():
            s = analyze(c["sql"])["clean"]
            self.assertRegex(s, r"HAVING\s+COUNT\(DISTINCT\s+\w+\.person_id\)\s*>=\s*5", c["id"])
            self.assertRegex(s, r"\w+\.evidence\s+IS\s+NOT\s+NULL", c["id"])
            self.assertRegex(s, r"FETCH\s+FIRST\s+\d+\s+ROWS\s+ONLY", c["id"])
            # the 5-people count is of those with an excerpt: the row without an excerpt leaves before the HAVING,
            # not after
            filter_at = re.search(r"\w+\.evidence\s+IS\s+NOT\s+NULL", s).start()
            self.assertLess(filter_at, re.search(r"\bHAVING\b", s).start(), c["id"])


# ------------------------------------------------------------------------------------------------ actually running

TEST_DIALECT = {"prefix": "main", "replacements": [{"from": r"DATE '([^']*)' - INTERVAL '(\d+)' DAY",
                                                    "to": r"date('\1', '-\2 days')"},
                                                   {"from": r"DATE '([^']*)'", "to": r"'\1'"},
                                                   {"from": r"FETCH FIRST (\d+) ROWS ONLY", "to": r"LIMIT \1"}]}
VALUES = {"month": "2026-11-30", "month_before": "2026-08-31", "month_start": "2026-06-30",
          "cost_month_start": "2026-09-01", "group_code": "company",
          "behavior": "person-protects-sensitive-data", "new_behavior_id": "g-0123456789abcdef"}
SQLITE_TYPE = {"text": "TEXT", "integer": "INTEGER", "boolean": "INTEGER", "date": "TEXT", "timestamp": "TEXT",
               "decimal": "REAL"}


def database() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    for name, (cols, _) in people_tables.TABLES.items():
        con.execute(f"CREATE TABLE {name} (" + ", ".join(f"{c} {SQLITE_TYPE[t]}" for c, t in cols) + ")")
    return con


def insert(con, table: str, row: dict) -> None:
    cols = [c for c, _ in people_tables.TABLES[table][0]]
    con.execute(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
                [row.get(c) for c in cols])


def run(con, qid: str, values=None) -> tuple[list[str], list[tuple]]:
    c = [x for x in QUERIES if x["id"] == qid][0]
    sql = build.render(c["sql"], "cat_teste", "sch_teste", TEST_DIALECT)
    for k, v in (values or VALUES).items():
        sql = sql.replace("{{" + k + "}}", v)
    cur = con.execute(sql)
    return [d[0] for d in cur.description], cur.fetchall()


def observation(num: int, person: str, **more) -> dict:
    base = {"conversation_id": f"{num:064x}", "behavior": "person-protects-sensitive-data", "n": 1, "person_id": person,
            "team_id_at_time": "fictitious-team-1", "day": "2026-11-10", "dimension": "delegate",
            "verdict": "practiced", "evidence": "Troquei o nome por [person-1] antes de colar.",
            "rationale": "Tirou o dado sensível antes de mandar.", "loaded_at": "2026-11-30T00:00:00Z"}
    base.update(more)
    return base


class Run(unittest.TestCase):
    def test_every_query_runs_and_returns_the_output_columns(self):
        con = database()
        for c in QUERIES:
            with self.subTest(c["id"]):
                names, _ = run(con, c["id"])
                self.assertEqual(names, build.output_columns(c["sql"]))

    def test_the_suppressed_cell_comes_out_without_a_number(self):
        con = database()
        common = {"group_type": "team", "item_type": "behavior", "item": "person-protects-sensitive-data",
                  "month": "2026-11-30", "catalog_version": "693704dcc6e4", "measurement_status": "measured"}
        insert(con, "company_behavior_practice", dict(common, group_code="fictitious-team-1", practice_rate=70,
                                                      practice_frequency=35, eligible_people="3-9", suppressed=0))
        insert(con, "company_behavior_practice", dict(common, group_code="other_teams", suppressed=1,
                                                      suppression_reason="protection"))
        names, rows = run(con, "08_behavior_detail")
        by_group = {l[names.index("group_code")]: dict(zip(names, l)) for l in rows}
        self.assertEqual((by_group["fictitious-team-1"]["practice_rate"],
                          by_group["fictitious-team-1"]["practice_frequency"]), (70, 35))
        hidden = by_group["other_teams"]
        self.assertEqual([hidden[k] for k in PRACTICE_NUMBERS], [None] * len(PRACTICE_NUMBERS))
        self.assertEqual((hidden["suppressed"], hidden["suppression_reason"]), (1, "protection"))

    def test_the_per_variation_count_reads_only_the_window_and_the_hidden_cell_without_a_number(self):
        con = database()
        common = {"new_behavior_id": "g-0123456789abcdef", "relation": "variation", "month": "2026-11-01"}
        insert(con, "new_behavior_variation", dict(common, variation_id="g-0123456789abcdef", relation="original",
                                                   slice="window", sampled_occurrences=12, pct_of_new_behavior=80,
                                                   distinct_people="5-9", suppressed=0))
        insert(con, "new_behavior_variation", dict(common, variation_id="g-0123456789abcdef", relation="original",
                                                   slice="month", sampled_occurrences=12, distinct_people="5-9",
                                                   suppressed=0))
        for n in (1, 2):
            insert(con, "new_behavior_variation", dict(common, variation_id=f"v-000000000000000{n}", slice="window",
                                                       suppressed=1, suppression_reason="protection"))
        names, rows = run(con, "07b_shadow_variation_counts")
        per_variation = [dict(zip(names, l)) for l in rows]
        self.assertEqual(len(per_variation), 3)  # only the window
        self.assertEqual(per_variation[0]["sampled_occurrences"], 12)
        for hidden in per_variation[1:]:
            self.assertEqual([hidden[k] for k in ("sampled_occurrences", "pct_of_new_behavior", "distinct_people")],
                             [None] * 3)
            self.assertEqual((hidden["suppressed"], hidden["suppression_reason"]), (1, "protection"))

    def test_excerpts_only_with_5_distinct_people(self):
        con = database()
        for i in range(4):
            insert(con, "person_behavior_observation", observation(i, f"{i:064x}"))
        insert(con, "person_behavior_observation", observation(9, f"{0:064x}", n=2))  # the same person again does not count
        self.assertEqual(run(con, "10_behavior_excerpts")[1], [])
        insert(con, "person_behavior_observation", observation(10, f"{10:064x}"))
        names, rows = run(con, "10_behavior_excerpts")
        self.assertEqual(len(rows), 6)
        self.assertEqual(set(names), {"behavior", "verdict", "clause_id", "evidence", "rationale"})

    def test_excerpts_without_the_expired_and_outside_the_window(self):
        con = database()
        for i in range(5):
            insert(con, "person_behavior_observation", observation(i, f"{i:064x}"))
        insert(con, "person_behavior_observation", observation(21, f"{21:064x}", evidence=None))
        insert(con, "person_behavior_observation", observation(22, f"{22:064x}", day="2026-05-01", evidence="antiga"))
        insert(con, "person_behavior_observation", observation(23, f"{23:064x}", verdict="na", evidence="na"))
        names, rows = run(con, "10_behavior_excerpts")
        texts = {l[names.index("evidence")] for l in rows}
        self.assertEqual(len(rows), 5)
        self.assertEqual(texts & {"antiga", "na", None}, set())

    def test_discovery_excerpts_only_with_5_people(self):
        con = database()
        for i in range(5):
            insert(con, "new_behavior_observation", {"variation_id": "g-0123456789abcdef", "conversation_id": f"{i:064x}",
                                                     "new_behavior_id": "g-0123456789abcdef", "person_id": f"{i % 4:064x}",
                                                     "reason": "sample", "day": "2026-11-01",
                                                     "evidence": "Me dá duas formas.", "rationale": "Opções."})
        self.assertEqual(run(con, "11_shadow_excerpts")[1], [])
        insert(con, "new_behavior_observation", {"variation_id": "v-0123456789abcdef", "conversation_id": f"{7:064x}",
                                                 "new_behavior_id": "g-0123456789abcdef", "person_id": f"{7:064x}",
                                                 "reason": "sample", "day": "2026-11-02",
                                                 "evidence": "Quais as alternativas?", "rationale": "Opções."})
        self.assertEqual(len(run(con, "11_shadow_excerpts")[1]), 6)

    def test_excerpts_count_only_the_people_with_an_excerpt(self):
        # 4 people with expired or voided text and 1 with two excerpts: the excerpts would be that person's alone
        con = database()
        for i in range(4):
            insert(con, "person_behavior_observation", observation(i, f"{i:064x}", evidence=None, rationale=None))
        insert(con, "person_behavior_observation", observation(10, f"{10:064x}"))
        insert(con, "person_behavior_observation", observation(11, f"{10:064x}", n=2))
        self.assertEqual(run(con, "10_behavior_excerpts")[1], [])
        for i in range(20, 24):
            insert(con, "person_behavior_observation", observation(i, f"{i:064x}"))
        self.assertEqual(len(run(con, "10_behavior_excerpts")[1]), 6)

    def test_the_excerpts_that_come_out_are_from_5_people_or_more(self):
        """Phase 7 critique: four people with one old excerpt and one with 45 recent ones. Before, the 40 rows were all
        that person's; now each person gives at most 2 excerpts, and the rows that come out are from 5 people or more.
        Each person's excerpt carries their mark (only in the test), to count how many people the rows come from."""
        def whose(rows, names):
            return [l[names.index("evidence")].split(":")[0] for l in rows]

        con = database()
        for i in range(4):
            insert(con, "person_behavior_observation", observation(i, f"{i:064x}", day="2026-09-15", evidence=f"p{i}: antigo"))
        for k in range(45):
            insert(con, "person_behavior_observation", observation(100 + k, f"{99:064x}", n=k + 1,
                                                                   day=f"2026-11-{(k % 28) + 1:02d}", evidence=f"p99: {k}"))
        names, rows = run(con, "10_behavior_excerpts")
        people = whose(rows, names)
        self.assertGreaterEqual(len(set(people)), 5, people)
        self.assertLessEqual(max(people.count(p) for p in set(people)), 2)
        self.assertEqual(len(rows), 6)
        # the same in discovery: one person with 25 recent excerpts in a group of 5
        for i in range(4):
            insert(con, "new_behavior_observation", {"variation_id": "g-0123456789abcdef", "conversation_id": f"{i:064x}",
                                                     "new_behavior_id": "g-0123456789abcdef", "person_id": f"{i:064x}",
                                                     "reason": "sample", "day": "2026-09-15",
                                                     "evidence": f"p{i}: antigo", "rationale": "Opções."})
        for k in range(25):
            insert(con, "new_behavior_observation", {"variation_id": "g-0123456789abcdef",
                                                     "conversation_id": f"{200 + k:064x}", "new_behavior_id": "g-0123456789abcdef",
                                                     "person_id": f"{99:064x}", "reason": "sample",
                                                     "day": f"2026-11-{k + 1:02d}", "evidence": f"p99: {k}",
                                                     "rationale": "Opções."})
        names, rows = run(con, "11_shadow_excerpts")
        people = whose(rows, names)
        self.assertGreaterEqual(len(set(people)), 5, people)
        self.assertLessEqual(max(people.count(p) for p in set(people)), 2)

    def test_full_excerpts_come_from_many_people(self):
        """With many people and many excerpts, the 40-row cut brings 20 people or more (2 per person)."""
        con = database()
        for p in range(30):
            for k in range(5):
                insert(con, "person_behavior_observation", observation(p * 10 + k, f"{p:064x}", n=k + 1,
                                                                       day=f"2026-11-{k + 1:02d}", evidence=f"p{p}: {k}"))
        names, rows = run(con, "10_behavior_excerpts")
        people = [l[names.index("evidence")].split(":")[0] for l in rows]
        self.assertEqual(len(rows), 40)
        self.assertGreaterEqual(len(set(people)), 20)

    def test_excerpts_window_comes_from_month(self):
        """The window start is 90 days before `month`, in the query: day 90 before stays out, the next one enters."""
        con = database()
        for i in range(5):
            insert(con, "person_behavior_observation", observation(i, f"{i:064x}", evidence=f"p{i}: dentro"))
        insert(con, "person_behavior_observation", observation(50, f"{50:064x}", day="2026-09-01", evidence="no limite"))
        insert(con, "person_behavior_observation", observation(51, f"{51:064x}", day="2026-09-02", evidence="um dia depois"))
        names, rows = run(con, "10_behavior_excerpts")
        texts = {l[names.index("evidence")] for l in rows}
        self.assertNotIn("no limite", texts)
        self.assertIn("um dia depois", texts)

    def test_discovery_excerpts_count_only_the_people_with_an_excerpt(self):
        # 4 people from the signal only, without both texts (a critical risk pattern, or expired), and 1 from the
        # sample with an excerpt
        con = database()

        def row(num: int, person: int, reason: str, with_text: bool) -> dict:
            return {"variation_id": "g-0123456789abcdef", "conversation_id": f"{num:064x}",
                    "new_behavior_id": "g-0123456789abcdef", "person_id": f"{person:064x}", "reason": reason,
                    "day": "2026-11-01", "evidence": "Me dá duas formas." if with_text else None,
                    "rationale": "Opções." if with_text else None}

        for i in range(4):
            insert(con, "new_behavior_observation", row(i, i, "signal", False))
        insert(con, "new_behavior_observation", row(9, 9, "sample", True))
        self.assertEqual(run(con, "11_shadow_excerpts")[1], [])
        for i in range(20, 24):
            insert(con, "new_behavior_observation", row(i, i, "sample", True))
        self.assertEqual(len(run(con, "11_shadow_excerpts")[1]), 5)


class Build(unittest.TestCase):
    def test_render_replaces_the_names_and_refuses_a_name_out_of_format(self):
        sql = build.render("SELECT 1 FROM {catalog}.{schema}.person AS p FETCH FIRST 3 ROWS ONLY", "c1", "s_1",
                           json.loads(EXAMPLE_DIALECT.read_bytes().decode("utf-8")))
        self.assertEqual(sql, "SELECT 1 FROM c1.s_1.person AS p LIMIT 3")
        for bad in ("c; DROP TABLE x", "c.d", "", "c-d"):
            with self.assertRaises(ValueError):
                build.render("SELECT 1", bad, "s")
            with self.assertRaises(ValueError):
                build.render("SELECT 1", "c", bad)

    def test_the_ready_queries_have_the_filters_and_no_leftover_prefix(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(build.main(["queries", "--catalog", "cat_x", "--schema", "sch_y", "--output", d,
                                         "--dialect", str(EXAMPLE_DIALECT)]), 0)
            listing = json.loads((Path(d) / "queries-to-certify.json").read_bytes().decode("utf-8"))
        self.assertEqual([c["id"] for c in listing], [c["id"] for c in QUERIES])
        for c in listing:
            self.assertNotIn("{catalog}", c["sql"])
            self.assertNotIn("FETCH FIRST", c["sql"])
            self.assertEqual(set(PARAMETER.findall(c["sql"])), set(c["filters"]))
            for f in c["filters"].values():
                self.assertIn(f["type"], ("text", "date", "number", "boolean"))

    def test_output_columns(self):
        self.assertEqual(build.output_columns("WITH a AS (SELECT x.y FROM t AS x) SELECT a.y, b.z AS w, "
                                              "CASE WHEN a.y IS NULL THEN 1 ELSE 0 END AS k FROM a"),
                         ["y", "w", "k"])


class Html(unittest.TestCase):
    def setUp(self):
        self.html = (DASHBOARD / "c1-behaviors.html").read_bytes().decode("utf-8").replace("\r\n", "\n")
        self.script = self.html.split("<script>")[-1]

    def test_no_network(self):
        without_blocks = build.embed(self.html, {"texts": "{}", "data": "{}"})
        self.assertEqual(NETWORK.findall(without_blocks), [])
        self.assertIn("http://www.w3.org/2000/svg", self.script)  # the namespace, which loads nothing

    def test_no_innerhtml_with_data(self):
        self.assertEqual(RAW_HTML.findall(build.embed(self.html, {"texts": "{}", "data": "{}"})), [])
        self.assertIn("textContent", self.script)

    def test_the_guards_catch(self):
        self.assertTrue(NETWORK.search('<link rel="stylesheet" href="https://fonts.exemplo.invalid/x">'))
        self.assertTrue(NETWORK.search("fetch('/x')"))
        self.assertTrue(RAW_HTML.search("el.innerHTML = linha.evidencia"))

    def test_the_blocks_are_up_to_date_with_build(self):
        self.assertEqual(build.embed(self.html, build.blocks("pt")), self.html,
                         "run: python -I dashboard/build.py html")

    def test_the_fictitious_data_has_each_query_s_columns(self):
        data = json.loads(build.read_block(self.html, "data"))
        self.assertIs(data["demo"], True)
        self.assertEqual(set(data["queries"]), {c["id"] for c in QUERIES})
        for c in QUERIES:
            block = data["queries"][c["id"]]
            with self.subTest(c["id"]):
                self.assertEqual(block["columns"], build.output_columns(c["sql"]))
                if "from" in block:
                    self.assertTrue(set(block["columns"]) <= set(data["queries"][block["from"]]["columns"]))
                else:
                    self.assertTrue(block["rows"])
                    self.assertTrue(all(len(l) == len(block["columns"]) for l in block["rows"]))

    def test_the_fictitious_data_respects_the_suppression(self):
        """In the demo's suppressed cell, no number; and there is a suppressed cell to show."""
        data = json.loads(build.read_block(self.html, "data"))["queries"]["08_behavior_detail"]
        rows = [dict(zip(data["columns"], l)) for l in data["rows"]]
        hidden = [l for l in rows if l["suppressed"]]
        self.assertTrue(hidden)
        self.assertTrue(all(l[k] is None for l in hidden for k in PRACTICE_NUMBERS))
        # the per-person columns have their own suppression: a visible row without them, and none with a number
        without_people = [l for l in rows if l["people_rate_suppressed"] and not l["suppressed"]]
        self.assertTrue(without_people)
        self.assertTrue(all(l[k] is None for l in without_people
                            for k in ("eligible_people", "practicing_people", "people_practice_rate")))
        self.assertTrue(all(l["practice_rate"] is not None for l in without_people))

    def test_the_fictitious_frequency_is_practiced_over_judged(self):
        """In the demo, `practice_frequency` is practiced over judged and `practice_rate` practiced over the
        conversations with the situation, rounded like the module (`aggregates.points`); the misses are few, as in real
        data, so the frequency varies more than the rate."""
        import aggregates  # PEOPLE is already on the path (above)
        data = json.loads(build.read_block(self.html, "data"))["queries"]["08_behavior_detail"]
        rows = [dict(zip(data["columns"], l)) for l in data["rows"] if not dict(zip(data["columns"], l))["suppressed"]]
        self.assertTrue(rows)
        for l in rows:
            self.assertEqual(l["practice_frequency"],
                             aggregates.points(l["conversations_practiced"], l["conversations_judged"]))
            self.assertEqual(l["practice_rate"],
                             aggregates.points(l["conversations_practiced"], l["conversations_with_situation"]))
            self.assertEqual(l["conversations_with_situation"],
                             l["conversations_practiced"] + l["conversations_missed"])
        self.assertGreater(min(l["practice_rate"] for l in rows), 85)
        frequencies = [l["practice_frequency"] for l in rows]
        self.assertGreater(max(frequencies) - min(frequencies), 30)

    def test_the_fictitious_variations_respect_the_suppression(self):
        """In the demo, the hidden variation has no number, and no new behavior has a single hidden one (the sum would
        reveal it)."""
        data = json.loads(build.read_block(self.html, "data"))["queries"]
        variations = [dict(zip(data["07b_shadow_variation_counts"]["columns"], l))
                      for l in data["07b_shadow_variation_counts"]["rows"]]
        hidden = [f for f in variations if f["suppressed"]]
        self.assertTrue(hidden)
        self.assertTrue(all(f[k] is None for f in hidden for k in ("sampled_occurrences", "pct_of_new_behavior",
                                                                   "distinct_people")))
        for g in {f["new_behavior_id"] for f in variations}:
            self.assertNotEqual(sum(f["suppressed"] for f in variations if f["new_behavior_id"] == g), 1, g)
        variation_ids = {l[0] for l in data["07_shadow_variations"]["rows"]}
        groups = {l[0] for l in data["06_shadow"]["rows"]}
        self.assertTrue(all(f["variation_id"] in variation_ids | groups for f in variations))
        self.assertIn("variationCount(f.count,false)", self.script)  # the ranking arrow
        self.assertIn("variationCount(f.count,true)", self.script)   # the detail's grouped variations

    def test_every_label_is_in_the_texts_file(self):
        tx = json.loads(TEXTS.read_bytes().decode("utf-8"))["dashboard"]
        used = set(re.findall(r'\bT\("([a-z0-9_]+)"[,)]', self.script))
        self.assertEqual(sorted(used - set(tx)), [])
        # the keys built by prefix: one per value the table may have
        values = {"dim_": ("delegate", "describe", "verify", "own"),
                  "risk_": SEM["new_behavior"]["columns"]["risk_level"]["values"],
                  "risk_type_": SEM["new_behavior"]["columns"]["risk_type"]["values"],
                  "looks_": SEM["new_behavior"]["columns"]["side"]["values"],
                  "relation_": SEM["new_behavior_variation"]["columns"]["relation"]["values"],
                  "reason_": SEM["new_behavior_observation"]["columns"]["reason"]["values"],
                  # the tip of each catalog behavior, in the "What to do now" block and in the area detail
                  "tip_": sorted(p.name for p in (PEOPLE / "catalog").iterdir() if (p / "BEHAVIOR.md").is_file()),
                  # where a part comes from: the program's count or the AI's judgment (`srcTag`)
                  "src_": ("count", "ai"),
                  # the verdicts in the human × AI agreement block (`judge_audit`'s disagreement columns)
                  "agr_v_": ("practiced", "missed", "na"),
                  # the statuses without a number in the actions block (`enablement_action_effect.status`)
                  "act_status_": [s for s in SEM["enablement_action_effect"]["columns"]["status"]["values"]
                                  if s != "measured"]}
        for prefix in re.findall(r'\bT\("([a-z_]+_)"\+', self.script):
            self.assertIn(prefix, values)
            for v in values[prefix]:
                self.assertIn(prefix + v, tx)
        for d in values["dim_"]:
            self.assertIn(f"dim_{d}_desc", tx)
        for k in values["src_"]:
            self.assertIn(f"src_{k}_help", tx)
        for s in values["act_status_"]:
            self.assertIn(f"act_status_{s}_help", tx)
        self.assertEqual(json.loads(build.read_block(self.html, "texts")), tx)

    def test_what_to_do_now_keys(self):
        """Every key of the "What to do now" block is in the texts file, and the (orphan) track suggestion is gone.
        The track exists in the module (the training focus type of the company dashboard); here the recommendation
        gives a concrete tip."""
        tx = json.loads(TEXTS.read_bytes().decode("utf-8"))["dashboard"]
        keys = set(re.findall(r'"(rec_[a-z_]+)"', self.script))
        self.assertTrue({"rec_alert", "rec_alert_company", "rec_drop", "rec_low", "rec_shadow",
                         "rec_shadow_company", "rec_strong", "rec_no_action", "rec_nothing"} <= keys, keys)
        self.assertEqual(sorted(keys - set(tx)), [])
        self.assertNotIn("sugestao_trilha", tx)
        self.assertNotIn("sugestao_trilha", self.html)
        self.assertNotIn("cada vez mais", tx["rec_shadow"])  # the shadow is chosen by volume, not by trend

    def _run_pure(self, function: str, cases: list, per_case: str) -> list:
        """Runs one of the HTML's pure functions in node, with the script's own thresholds; `per_case` is the JS
        expression over `c` (one case) whose value comes back for each case."""
        import shutil
        import subprocess
        import tempfile
        node = shutil.which("node")
        if not node:
            self.skipTest("no node on the machine: the dashboard's pure logic only runs with it")
        thresholds = re.search(r"var GAP_PP=[^;]+;", self.script).group(0)
        start = self.script.index(f"function {function}(")
        depth, end = 0, None
        for i in range(self.script.index("{", start), len(self.script)):
            depth += {"{": 1, "}": -1}.get(self.script[i], 0)
            if depth == 0:
                end = i + 1
                break
        js = (thresholds + "\n" + self.script[start:end] + "\nvar casos=" + json.dumps(cases) + ";\n"
              "process.stdout.write(JSON.stringify(casos.map(function(c){return " + per_case + "})));\n")
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "rec.js"
            path.write_bytes(js.encode("utf-8"))
            r = subprocess.run([node, str(path)], capture_output=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace"))
        return json.loads(r.stdout.decode("utf-8"))

    def _recommendations(self, cases: list) -> list:
        """`recommendations` for each case [rows, top, al, ofArea]: the list of keys of each case."""
        return self._run_pure("recommendations", cases,
                              "recommendations(c[0],c[1],c[2],c[3]).map(function(r){return r[0]})")

    def test_area_highlights_logic(self):
        """What stands out in an area, only against the company (GAP_PP, 8 points), never by an absolute level:
        - a behavior level with the company is neither a strength nor a point to improve, at 100% or at 20%;
        - a strength is 8 points or more above the company; a point to improve, 8 or more below;
        - without the company's number (not comparable), neither;
        - a protection or checking behavior 8 points or more below the company is a risk, not a point to improve;
        - a drop of 5 points that is nothing else is a point of attention."""
        def r(b, s, e=None, q=None):
            return {"b": b, "s": s, "e": e, "q": q}

        cases = [
            [r("a", 100, 100), r("b", 100, 100), r("c", 53, 78)],   # all level with the company but one, far below
            [r("a", 20, 22), r("b", 30, 40), r("c", 90, 80)],        # low but level; 10 below; 10 above
            [r("risk", 30, 50), r("a", 70, 74, -6)],                  # a risk item below the company; a slight drop
            [r("risk", 10, 12), r("a", 15, 15), r("x", 95)],          # low and level; no company number
            [r("a", 50, 42), r("b", 60, 45), r("c", 49, 42)],        # two strengths, the larger gap first; 7 is none
        ]
        out = self._run_pure(
            "areaHighlights", cases,
            "(function(h){var k=function(l){return l.map(function(r){return r.b})};"
            "return [k(h.risks),k(h.strengths),k(h.improve),k(h.attention)]})"
            "(areaHighlights(c,function(b){return b==='risk'}))")
        self.assertEqual(out[0], [[], [], ["c"], []])
        self.assertEqual(out[1], [[], ["c"], ["b"], []])
        self.assertEqual(out[2], [["risk"], [], [], ["a"]])
        self.assertEqual(out[3], [[], [], [], []])
        self.assertEqual(out[4], [[], ["b", "a"], [], []])

    def test_what_to_do_now_logic(self):
        """Phase 7 critique, with the company as the reference: the choice says whose each recommendation is and calls
        nothing good or bad by its absolute value.
        - the "to improve" (rec_low) only 8 points or more below the company, in an area view; the example
          (rec_strong) only 8 or more above. A single row at 20% is neither;
        - in the company view there is no area to compare: no rec_low nor rec_strong, and with nothing else to do,
          rec_no_action_company;
        - in an area view, the alert and the shadow say they are the company's;
        - the shadow does not vanish when there is no behavior row with a number;
        - no number, no alert and no shadow: rec_nothing; an area with a number and nothing to do: rec_no_action;
        - a drop of 8 p.p. or more comes first, and the same behavior does not come back as "to improve"."""
        def r(b, s, d=None, e=None):
            return {"b": b, "s": s, "d": d, "e": e}

        shadow = {"new_behavior_id": "g-0000000000000001"}
        cases = [
            [[r("a", 20)], None, 0, False],                                       # the company, a single row at 20%
            [[r("a", 15), r("b", 90), r("c", 95)], None, 0, False],               # the company, low and high
            [[r("a", 30, None, -10), r("b", 70, None, 12)], None, 0, True],       # an area: below and above
            [[r("a", 55, None, -7), r("b", 58, None, 7)], None, 0, True],         # an area, within 8 of the company
            [[], shadow, 0, False],                                               # no number, with shadow
            [[], None, 0, False],                                                 # nothing
            [[r("a", 30, None, -10), r("b", 70, None, 12)], shadow, 2, True],     # an area, with alert and shadow
            [[r("a", 40, -12, -10), r("b", 70, None, 12)], None, 0, True],        # the one below also dropped
            [[r("a", 40, -12), r("b", 70)], None, 0, False],                      # the company, with a drop
            [[r("a", 20, None, None), r("b", 90, None, None)], None, 0, True],    # an area, nothing comparable
        ]
        out = self._recommendations(cases)
        self.assertEqual(out[0], ["rec_no_action_company"])
        self.assertEqual(out[1], ["rec_no_action_company"])
        self.assertEqual(out[2], ["rec_low", "rec_strong"])
        self.assertEqual(out[3], ["rec_no_action"])
        self.assertEqual(out[4], ["rec_shadow"])
        self.assertEqual(out[5], ["rec_nothing"])
        self.assertEqual(out[6], ["rec_alert_company", "rec_low", "rec_shadow_company"])
        self.assertEqual(out[7], ["rec_drop", "rec_strong"])
        self.assertEqual(out[8], ["rec_drop"])
        self.assertEqual(out[9], ["rec_no_action"])
        self.assertTrue(all(len(x) <= 3 for x in out))
        # the gap goes with the text, as a positive number of points
        values = self._run_pure("recommendations", [cases[2]],
                                "recommendations(c[0],c[1],c[2],c[3]).map(function(r){return r[1]})")
        self.assertEqual(values[0], [{"b": "a", "d": 10}, {"b": "b", "d": 12}])

    def test_no_absolute_threshold_in_the_dashboard(self):
        """The dashboard compares with the company: no absolute cut-off, no "below 50%" text, and one accessor for the
        main measure (practice_frequency), never the column name repeated."""
        self.assertNotIn("THRESHOLD", self.script)
        self.assertNotRegex(self.script, r"<\s*50\b")
        self.assertIn("function measure(l){return l?l.practice_frequency:null}", self.script)
        self.assertEqual(re.sub(r"/\*.*?\*/", "", self.script, flags=re.S).count("practice_frequency"), 1)
        for language in ("pt", "en"):
            tx = json.loads((PEOPLE / "texts" / f"{language}.json").read_bytes().decode("utf-8"))
            for section in ("dashboard", "dashboard_queries"):
                self.assertNotIn("50%", json.dumps(tx[section], ensure_ascii=False), (language, section))

    def test_no_label_text_written_in_the_script(self):
        """The texts the person reads come from the texts file: the script has no loose Portuguese sentence."""
        without_comments = re.sub(r"/\*.*?\*/", "", self.script, flags=re.S)
        # excluded: the CSS classes (class:"card ins") and "use strict"
        without_classes = re.sub(r'\bclass:"[^"]*"', "", without_comments).replace('"use strict"', "")
        sentences = [t for t in re.findall(r'"([^"\\]*)"', without_classes)
                     if re.search(r"[A-Za-zÀ-ú]{3,}\s+[A-Za-zÀ-ú]{3,}", t)]
        self.assertEqual(sentences, [])


class Privacy(unittest.TestCase):
    def files(self):
        return [p for p in DASHBOARD.rglob("*") if p.is_file() and "__pycache__" not in p.parts] + [TEXTS]

    def test_no_real_data(self):
        found = [f"{p.name}: {m.group(0)[:3]}..." for p in self.files()
                 for m in REAL_DATA.finditer(p.read_bytes().decode("utf-8"))]
        self.assertEqual(found, [])

    def test_no_tool_name_outside_the_installation_example(self):
        found = [f"{p.name}: {m.group(0)}" for p in self.files()
                 for m in TOOLS.finditer(p.read_bytes().decode("utf-8"))]
        self.assertEqual(found, [])

    @unittest.skipIf(sys.version_info < (3, 12), "positions inside an f-string are only exact from 3.12 on")
    def test_build_runs_on_python_39(self):
        guard = _load("guard_py39", ROOT / "tests" / "test_python39_floor.py")
        self.assertEqual(guard.problems(DASHBOARD / "build.py"), [])


if __name__ == "__main__":
    unittest.main()

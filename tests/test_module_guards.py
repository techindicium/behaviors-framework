"""The privacy and tool-agnosticism guards of the people module (`platform/people/`).

- no tool name (including the model and telemetry vendors) in the module, in the monitoring core, in the dashboard, in
  the skills or in the meter, outside `adapters/`, `profiles/`, `installation/` and the exceptions with a reason
  ("Code" and "Cowork" are surfaces, and the mask's product list is data, not a mention);
- no name of the product owner nor the local user in the tree (by hash, without the name in the test);
- no network import outside `sources/` and `adapters/`;
- no e-mail nor value in reais (`REAL_DATA`) in the fixtures and in the module, outside `@exemplo.invalid`;
- the module and the meter import nothing from outside the repository: each import is the standard library, a module
  of the repository's platform or meter, or (only in `adapters/`) the runtime of the tool the adapter talks to;
- the code pieces of the embeddable package import only each other and the standard library, never the tables nor
  the job;
- the job bundle uploads only the module, the monitoring and the format validator (E2, revised in D119), paused and
  with free text off;
- no `print` with an identity.
"""

from __future__ import annotations

import ast
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import FIXTURES, METER, MONITORING, PEOPLE, PLATFORM, ROOT

BUNDLE = ROOT / "installation" / "example-databricks" / "databricks.yml"
# a value in reais or an e-mail address
REAL_DATA = re.compile(r"R\$\s*\d|\b[\w.+-]+@[\w-]+\.[\w.]+\b")
# what the embeddable package never imports: the tables and the job stay with the Platform
TABLES_AND_JOB = {"people_tables", "job", "aggregates", "adapters"}

# the model and telemetry vendors too ("Delta" only capitalized, so as not to catch `timedelta` nor a "delta" of a
# workstream) and the assistant products with a compound name ("Code" and "Cowork" alone are surfaces, which the
# profiles guard looks at)
TOOL_NAMES = re.compile(r"Databricks|Airflow|Jira|Atlassian|GitHub|GitLab|DADOS-\d|Snowflake|BigQuery|Redshift|"
                        r"Spark|Unity Catalog|Anthropic|Langfuse|OpenTelemetry|\bOTEL|\bOTLP\b|(?-i:\bDelta\b)|"
                        r"Claude Data|Claude Code|claude[-_]code", re.I)
NETWORK = {"urllib", "http", "socket", "ssl", "requests", "ftplib", "smtplib", "httpx", "aiohttp"}
FREE = ("sources", "adapters")  # only for the network import: the source reads the telemetry
# where the names guard looks
WHERE_TO_LOOK = (PEOPLE, MONITORING, ROOT / "dashboard", ROOT / "skills", METER)
SUFFIXES = (".py", ".md", ".json", ".jsonl", ".yml", ".yaml", ".html", ".sql", ".txt", ".js", ".css")
# the place of the names: the adapters (of each folder) and the assistant profile
FREE_NAMES = ("adapters", "profiles")
# (file, lowercase name) → the reason. What exists today and the design accepts; an exception that stops existing makes
# the test fail (the list hides nothing that is already gone)
EXCEPTIONS = {
    ("dashboard/README.md", "claude data"): "the destination of the c1 dashboard: the guide for whoever builds it in "
                                            "the data assistant of the test Installation",
    ("dashboard/c1-behaviors.html", "claude data"): "same, in the comment of the query() function",
    ("platform/monitoring/telemetry.py", "otel"): "assistant and telemetry name in the monitoring core: left for "
                                                  "later (noted)",
    ("platform/monitoring/telemetry.py", "claude-code"): "same",
    ("platform/monitoring/interface.py", "opentelemetry"): "same",
    ("platform/monitoring/interface.py", "claude_code"): "same",
    ("platform/people/FORMAT.md", "opentelemetry"): "the input contract describes today's telemetry sources (the "
                                                    "otlp_file adapter) and the text options; goes with the "
                                                    "monitoring names",
    ("platform/people/FORMAT.md", "otlp"): "same",
    ("platform/people/FORMAT.md", "otel"): "same",
    ("platform/people/FORMAT.md", "claude code"): "same",
}
# the code pieces the package carries (D76, readiness point 3); `texts` too: people_judge reads the requests and the
# fixed lines from it, and it goes with texts/*.json
PACKAGE_MODULES = ("catalog", "contract", "people_judge", "judge_common", "texts")
FROM_MODULE = {p.stem for p in PEOPLE.glob("*.py")} | {"sources", "adapters"}
STDLIB = {"__future__", "argparse", "ast", "collections", "contextlib", "copy", "dataclasses", "datetime",
          "functools", "hashlib", "hmac", "importlib", "io", "itertools", "json", "math", "os", "pathlib", "random",
          "re", "sqlite3", "string", "sys", "tempfile", "typing", "unicodedata"}
VALIDATOR = "references/agent-behavior/validator/validate_behaviors.py"
# the modules the repository itself has, for the module and the meter: each .py file and each package of the platform
# and of the meter
REPO_MODULES = ({p.stem for folder in (PLATFORM, METER) for p in folder.rglob("*.py") if "__pycache__" not in p.parts}
                | {p.name for folder in (PLATFORM, METER) for p in folder.rglob("*") if p.is_dir()})
# the runtime an adapter runs on, which only `adapters/` may import
ADAPTER_RUNTIME = {"pyspark"}


def is_stdlib(name: str) -> bool:
    """Whether the top-level module is in the standard library (by the interpreter's list, or by where it lives on 3.9)."""
    if hasattr(sys, "stdlib_module_names"):
        return name in sys.stdlib_module_names
    import importlib.util
    import sysconfig
    spec = importlib.util.find_spec(name)
    if spec is None:
        return False
    if spec.origin in ("built-in", "frozen"):
        return True
    where = str(Path(spec.origin or "").resolve())
    return where.startswith(str(Path(sysconfig.get_paths()["stdlib"]).resolve())) and "site-packages" not in where


def outside_imports(p: Path, source: str = None) -> list[str]:
    """The top-level imports of the file that are neither the standard library nor a module of the repository (nor, in
    an adapter, the adapter's runtime)."""
    in_adapter = "adapters" in p.parts
    return [m for m, level in (imports_of(source) if source is not None else imports(p))
            if level == 0 and m not in FROM_MODULE and m not in REPO_MODULES and not is_stdlib(m)
            and not (in_adapter and m in ADAPTER_RUNTIME)]


def files_in(folder: Path, suffixes=(".py", ".md", ".json", ".jsonl", ".yml")) -> list[Path]:
    return sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix in suffixes and "__pycache__" not in p.parts)


def text_of(p: Path) -> str:
    return p.read_bytes().decode("utf-8")


def is_free(p: Path) -> bool:
    return p.relative_to(PEOPLE).parts[0] in FREE


def imports(p: Path) -> list[tuple[str, int]]:
    """[(top-level module, level)] of each import in the file (level > 0: relative)."""
    return imports_of(text_of(p))


def imports_of(source: str) -> list[tuple[str, int]]:
    out = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            out += [(a.name.split(".")[0], 0) for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            out.append(((node.module or "").split(".")[0], node.level))
    return out


def constants(p: Path) -> list[str]:
    """The code's string constants, without the docstrings."""
    tree = ast.parse(text_of(p))
    docs = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(getattr(first, "value", None), ast.Constant):
                docs.add(id(first.value))
    return [node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs]


def tool_names_found() -> set[tuple[str, str]]:
    """{(file, lowercase name)} of each tool name outside the places for names."""
    found = set()
    for folder in WHERE_TO_LOOK:
        for p in files_in(folder, SUFFIXES):
            if any(part in FREE_NAMES for part in p.relative_to(folder).parts):
                continue
            t = text_of(p)
            if p.name == "mask.py":  # the product list is heuristic data, not a mention
                t = re.sub(r"PRODUCTS = \{.*?\}", "", t, flags=re.S)
            found |= {(p.relative_to(ROOT).as_posix(), m.group(0).lower()) for m in TOOL_NAMES.finditer(t)}
    return found


class ToolAgnosticism(unittest.TestCase):
    def test_no_tool_name_outside_the_adapters(self):
        """In `platform/people/` (with `sources/`, which is core), in the monitoring core, in the dashboard, in the
        skills and in the meter, in every text suffix; only the adapters, the profiles and the exceptions are out, each
        with its reason."""
        found = tool_names_found()
        self.assertEqual(sorted(f"{a}: {n}" for a, n in found - set(EXCEPTIONS)), [])
        self.assertEqual(sorted(set(EXCEPTIONS) - found), [], "exception that no longer exists")

    def test_the_guard_catches(self):
        self.assertTrue(TOOL_NAMES.search("grava no databricks"))
        self.assertFalse(TOOL_NAMES.search("no Code e no Cowork"))
        for bad in ("enviar ao Langfuse", "a conta da Anthropic", "o export OpenTelemetry",
                    "OTEL_EXPORTER_OTLP_ENDPOINT", "tabela Delta com VACUUM", "claude-code", "o Claude Data"):
            self.assertTrue(TOOL_NAMES.search(bad), bad)
        for good in ("timedelta(days=1)", "o delta do time", "deltas"):
            self.assertFalse(TOOL_NAMES.search(good), good)
        looked_at = {a for folder in WHERE_TO_LOOK for a in files_in(folder, SUFFIXES)}
        for target in ("platform/people/sources/telemetry.py", "platform/monitoring/interface.py",
                       "dashboard/c1-behaviors.html", "dashboard/queries/individual/10_behavior_excerpts.sql",
                       "meter/people_meter.py"):
            self.assertIn(ROOT / target, looked_at, target)

    def test_no_network_import_outside_sources_and_adapters(self):
        bad = [f"{p.relative_to(ROOT)}: {m}" for p in files_in(PEOPLE, (".py",)) if not is_free(p)
               for m, level in imports(p) if level == 0 and m in NETWORK]
        self.assertEqual(bad, [])


# the product owner's name and the local Windows user do not come back to the tree. The test keeps only the sha256 of
# each (the first name and the user, lowercase and without accents), so the name is not written here. The hash of a
# common name can be found by dictionary: it keeps the name out of the text and of search, and is not a secret
FIRST_NAME_HASH = {"1957b9981fc9cfa67abff7eb73045b55f99b9673f7637e138fd3f8c7a1313e94"}
LOCAL_USER_HASH = {"beb270b457e906c956fe3d7bdc378b05b7ab9472688f75b281cabdc9c9c94562",
                   "2d68204edb255644c5d3e33bf9553a9ba9ba6958449977a91a9eb3ce87061182"}
# the mask's list of first names is heuristic data (every common name is there), not a mention
NAMES_EXEMPT = ("platform/people/first_names.py",)


def _no_accents(t: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c)).lower()


def _hash(t: str) -> str:
    import hashlib
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


def forbidden_names_in(t: str) -> int:
    """How many words of the text are the first name or the local user (by hash)."""
    t = _no_accents(t)
    n = sum(1 for w in re.findall(r"[^\W\d_]+", t) if _hash(w) in FIRST_NAME_HASH)
    return n + sum(1 for w in re.findall(r"[\w.]+", t) if _hash(w.strip(".")) in LOCAL_USER_HASH)


def tree() -> list[Path]:
    """Every file in the tree, except `.git` (a folder or, in a worktree, the file that points to it) and the caches."""
    return sorted(p for p in ROOT.rglob("*") if p.is_file() and ".git" not in p.relative_to(ROOT).parts
                  and "__pycache__" not in p.parts)


class Privacy(unittest.TestCase):
    def test_no_product_owner_name_nor_local_user(self):
        found = []
        for p in tree():
            rel = p.relative_to(ROOT).as_posix()
            if rel in NAMES_EXEMPT or rel.startswith(".trabalho/"):
                continue  # .trabalho/ is local work state, outside git (.gitignore)
            try:
                t = p.read_bytes().decode("utf-8")
            except UnicodeDecodeError:
                continue  # binary
            if forbidden_names_in(rel + "\n" + t):
                found.append(rel)
        self.assertEqual(found, [], "product owner name or local user: use the role instead of the name")

    def test_the_name_guard_catches(self):
        """Without writing the name: the guard finds the word whose hash is in the list (here, swapping the list for a
        known hash), with accents and capitals, and the user inside a path."""
        global FIRST_NAME_HASH, LOCAL_USER_HASH
        before = FIRST_NAME_HASH, LOCAL_USER_HASH
        try:
            FIRST_NAME_HASH, LOCAL_USER_HASH = {_hash("fulano")}, {_hash("fulano.tal_empresa")}
            self.assertEqual(forbidden_names_in("aprovado pelo Fulano em 2026"), 1)
            self.assertEqual(forbidden_names_in("aprovado pelo FULÂNO"), 1)
            self.assertEqual(forbidden_names_in("C:\\Users\\fulano.tal_empresa\\Desktop"), 2)
            self.assertEqual(forbidden_names_in("fulanos e beltranos"), 0)
        finally:
            FIRST_NAME_HASH, LOCAL_USER_HASH = before
        self.assertTrue((ROOT / NAMES_EXEMPT[0]).is_file())
        self.assertIn(ROOT / "STATUS.md", tree())
    def test_no_real_data_in_the_fixtures_nor_in_the_module(self):
        found = []
        for p in files_in(FIXTURES) + files_in(PEOPLE):
            for m in re.finditer(REAL_DATA, text_of(p)):
                if not m.group(0).lower().endswith("@exemplo.invalid"):
                    found.append(f"{p.relative_to(ROOT)}: {m.group(0)[:3]}...")
        self.assertEqual(found, [])

    def test_only_the_job_imports_the_portrait(self):
        """N5: the portrait reads the individual data without logging access, because it is the person's own view. Only
        the job calls it, to publish on the person's channel; no other code (the dashboard, a team query) imports it."""
        bad = []
        for folder in (PLATFORM, METER):
            for p in files_in(folder, (".py",)):
                if p == PEOPLE / "job.py" or p == PEOPLE / "portrait.py":
                    continue
                if any(m == "portrait" for m, _ in imports(p)) or re.search(r"\bretrato_do_modulo\b", text_of(p)):
                    bad.append(p.relative_to(ROOT).as_posix())
        self.assertEqual(bad, [])

    def test_no_print_with_an_identity(self):
        bad = []
        for p in files_in(PEOPLE, (".py",)):
            for node in ast.walk(ast.parse(text_of(p))):
                if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "print":
                    excerpt = ast.get_source_segment(text_of(p), node) or ""
                    if re.search(r"pessoa_id|conversa_id|identificador|sessao|\bnome\b", excerpt):
                        bad.append(f"{p.relative_to(ROOT)}:{node.lineno}")
        self.assertEqual(bad, [])


class Package(unittest.TestCase):
    """The embeddable package: the pieces another product can carry next to the catalog run without the tables and
    without the job."""

    def test_nothing_from_outside_the_repository(self):
        """The module lives alone: no file of the module nor of the meter imports a piece from outside the
        repository."""
        bad = [f"{p.relative_to(ROOT)}: {m}" for p in files_in(PEOPLE, (".py",)) + files_in(METER, (".py",))
               for m in outside_imports(p)]
        self.assertEqual(bad, [])

    def test_the_guard_catches_an_outside_import(self):
        core, adapter = PEOPLE / "discovery.py", PEOPLE / "adapters" / "databricks_job.py"
        source = "import json\nimport catalog\nimport monitoring\nimport outside_piece\nimport pyspark\n"
        self.assertEqual(outside_imports(core, source), ["outside_piece", "pyspark"])
        self.assertEqual(outside_imports(adapter, source), ["outside_piece"])
        self.assertEqual(outside_imports(core, "def f():\n    import tables_of_another_product\n"),
                         ["tables_of_another_product"])
        self.assertTrue(is_stdlib("json"))
        self.assertFalse(is_stdlib("outside_piece"))

    def test_package_does_not_import_the_tables_nor_the_job(self):
        bad = []
        for name in PACKAGE_MODULES:
            p = PEOPLE / f"{name}.py"
            if p.is_file():
                bad += [f"{name}: {m}" for m, level in imports(p) if level == 0 and m in TABLES_AND_JOB]
        self.assertEqual(bad, [])

    def test_the_guard_catches_a_tables_import(self):
        self.assertIn("people_tables", TABLES_AND_JOB)
        self.assertEqual([m for m, _ in imports_of("import people_tables\nimport catalog\n") if m in TABLES_AND_JOB],
                         ["people_tables"])

    def test_package_modules_import_only_each_other_and_the_standard_library(self):
        allowed = set(PACKAGE_MODULES) | STDLIB
        seen = 0
        for name in PACKAGE_MODULES:
            p = PEOPLE / f"{name}.py"
            if not p.is_file():
                continue  # one not written yet
            seen += 1
            bad = [m for m, level in imports(p) if level == 0 and m not in allowed]
            self.assertEqual(bad, [], name)
        self.assertGreaterEqual(seen, 3)


class Bundle(unittest.TestCase):
    """E2, revised in D119: the job uploads only the module, the monitoring and the validator; it fails loudly if one is
    missing."""

    def sync(self) -> list[str]:
        lines, inside, paths = text_of(BUNDLE).splitlines(), False, []
        for l in lines:
            if l.strip() == "paths:":
                inside = True
                continue
            if inside:
                m = re.match(r"^\s+- (\S+)\s*$", l)
                if not m:
                    break
                paths.append(m.group(1))
        return paths

    def test_the_three_are_uploaded(self):
        """The module, the monitoring interface (the telemetry sources use it) and the format validator."""
        folder = BUNDLE.parent
        outside = set()
        for path in self.sync():
            target = (folder / path).resolve()
            self.assertTrue(target.exists(), f"the sync points to something that does not exist: {path}")
            if target == PEOPLE.resolve():
                continue
            found = [target] if target.is_file() else [p for p in target.rglob("*")
                                                       if p.is_file() and "__pycache__" not in p.parts]
            outside |= {p.relative_to(ROOT).as_posix() for p in found}
        self.assertIn(VALIDATOR, outside)
        rest = outside - {VALIDATOR}
        self.assertTrue(rest, "the monitoring interface is not uploaded")
        self.assertEqual([c for c in sorted(rest) if not c.startswith("platform/monitoring/")], [])
        self.assertIn("../../platform/people", self.sync())
        self.assertIn("../../platform/monitoring", self.sync())
        self.assertEqual(len(self.sync()), 3)

    def test_uploaded_monitoring_is_what_the_sources_use(self):
        used = {m for p in (PEOPLE / "sources").glob("*.py") for m, level in imports(p) if level == 0}
        self.assertIn("monitoring", used)

    def test_the_validator_exists(self):
        self.assertTrue((ROOT / VALIDATOR).is_file(), f"{VALIDATOR} is missing: the job does not run")

    # N1: the vault names (the salt and the model credential keys) are bundle variables, fixed at deployment, not run
    # parameters, and are uploaded with no value
    VAULT_VARIABLES = ("secret_store", "salt_key", "model_key")

    def test_secrets_only_in_the_vault_variables(self):
        t = text_of(BUNDLE).replace("\r\n", "\n")
        code = [l for l in t.splitlines() if not l.lstrip().startswith("#")]
        names = "|".join(p.replace("_", "[_-]") for p in self.VAULT_VARIABLES)
        of_vault = re.compile(r"^\s*(?:(?:- name: |- --|- \"\{\{job\.parameters\.|- \$\{var\.)(?:" + names
                              + r")(?:\}\}\"|\})?|(?:" + "|".join(self.VAULT_VARIABLES) + r"):)\s*$")
        bad = [l.strip() for l in code if re.search(r"registro|segredo|secret|token|repo|salt_key|model_key", l) and not of_vault.match(l)]
        self.assertEqual(bad, [])
        for v in self.VAULT_VARIABLES:
            self.assertRegex(t, rf"\n  {v}:\n\s+description: .+\n\s+default: \"\"\n")
            self.assertNotIn(f"job.parameters.{v}", t)
            self.assertNotIn(f"- name: {v}\n", t)
            self.assertIn(f"- ${{var.{v}}}\n", t)
        self.assertNotIn("registro.py", "\n".join(code))

    def test_paused_and_free_text_off(self):
        t = text_of(BUNDLE).replace("\r\n", "\n")  # the Windows checkout leaves it in CRLF
        self.assertRegex(t, r"pause_status:\n\s+description: .+\n\s+default: PAUSED")
        self.assertIn("pause_status: ${var.pause_status}", t)
        self.assertRegex(t, r"- --free-text\n\s+- \"no\"\n")
        self.assertIn("max_concurrent_runs: 1", t)
        self.assertIn("python_file: ../../platform/people/adapters/databricks_job.py", t)


if __name__ == "__main__":
    unittest.main()

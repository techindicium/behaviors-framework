"""The assistant profile (names kept out of the core).

- the default profile (`platform/people/profiles/`) gives the built-in values: the existing `person-consolidated/1`
  and `conversation/2` are accepted, and the judge reads the tool lists from it;
- another assistant changes the names without touching the code;
- a profile out of format is refused without saying the value;
- the guard: no tool name or product surface name in the constants of `contract.py` and `people_judge.py`.
Made-up data only.
"""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import MONITORING, PEOPLE, ROOT

sys.path.insert(0, str(PEOPLE))

import contract  # noqa: E402
import discovery  # noqa: E402
import judge_common  # noqa: E402
import people_judge  # noqa: E402

ASSISTANT = json.loads((PEOPLE / "profiles" / "assistant.json").read_bytes().decode("utf-8"))


def another_assistant(**override):
    return {"schema": "assistant-profile/1", "surfaces": ["terminal"],
            "tools": {"read": ["abrir"], "write": ["salvar"], "send": ["mandar"],
                      "delegation": ["chamar_ajudante"]},
            "send_by_name": {"prefix": "ext.", "contains": ["publica"]},
            "fields": {"file": ["alvo"], "content": ["corpo"]}, **override}


class WithProfiles(unittest.TestCase):
    def setUp(self):
        self.addCleanup(contract.default_profiles)


class Defaults(WithProfiles):
    def test_built_in_values(self):
        self.assertEqual(contract.surfaces(), ("code", "cowork", "chat", "api", "other", "synthetic"))
        self.assertEqual(people_judge._tools("write"), ("Write", "Edit", "MultiEdit", "NotebookEdit"))
        self.assertEqual(people_judge._tools("delegation"), ("Agent", "Task"))
        self.assertEqual(people_judge._fields("file"), ("file_path", "notebook_path", "path"))

    def test_built_in_effect(self):
        cases = {"Write": "write", "Agent": "delegation", "WebFetch": "send", "SendMessage": "send",
                 "mcp__board__create_item": "send", "mcp__board__list_items": "execution", "Read": "read",
                 "Bash": "execution", "desconhecida": "execution"}
        self.assertEqual({f: people_judge.effect(f) for f in cases}, cases)

    def test_unknown_name_does_not_exist(self):
        with self.assertRaises(AttributeError):
            contract.NOT_A_NAME  # noqa: B018
        with self.assertRaises(AttributeError):
            people_judge.NOT_A_NAME  # noqa: B018


class OtherProfiles(WithProfiles):
    def test_another_assistant(self):
        contract.use_profiles(assistant=another_assistant())
        self.assertEqual(contract.surfaces(), ("terminal", "other", "synthetic"))
        cases = {"salvar": "write", "chamar_ajudante": "delegation", "mandar": "send", "ext.publica_nota": "send",
                 "abrir": "read", "Write": "execution"}
        self.assertEqual({f: people_judge.effect(f) for f in cases}, cases)
        self.assertEqual(people_judge._file_of({"alvo": "/x/y/nota.txt", "file_path": "z.txt"}), "nota.txt")
        self.assertEqual(people_judge.pre_filter([{"type": "tool_call", "tool": "abrir"}])["own"], False)
        self.assertEqual(people_judge.pre_filter([{"type": "tool_call", "tool": "salvar"}])["own"], True)

    def test_profile_delegation_counts_in_the_judge_cap(self):
        """The request to the helper goes almost whole (the utterance cap), through the profile."""
        request = {"type": "tool_call", "tool": "chamar_ajudante"}
        self.assertEqual(judge_common._cap(request), judge_common.TOOL_CAP)  # the default does not know the name
        contract.use_profiles(assistant=another_assistant())
        self.assertEqual(judge_common._cap(request), judge_common.MESSAGE_CAP)
        self.assertEqual(judge_common._cap({"type": "tool_call", "tool": "Agent"}), judge_common.TOOL_CAP)

    def test_profile_read_counts_in_the_discovery(self):
        """The file the person asked to read counts as theirs, through the profile's read tool and file field."""
        lines = [{"schema": "conversation/2"},
                 {"type": "person_message", "text": "leia o notas.txt"},
                 {"type": "tool_call", "tool": "abrir", "tool_use_id": "t1", "input": {"alvo": "/x/notas.txt"}},
                 {"type": "tool_returned", "tool_use_id": "t1", "text": "conteúdo [email]"}]
        self.assertEqual(discovery.person_texts(lines), ["leia o notas.txt"])
        contract.use_profiles(assistant=another_assistant())
        self.assertEqual(discovery.person_texts(lines), ["leia o notas.txt", "conteúdo [email]"])
        self.assertEqual(discovery.signal(lines)["email"], 1)
        # a tool that writes is not a read, even with the file field
        lines[2]["tool"] = "salvar"
        self.assertEqual(discovery.person_texts(lines), ["leia o notas.txt"])

    def test_default_read_is_the_built_in_one(self):
        lines = [{"schema": "conversation/2"},
                 {"type": "person_message", "text": "leia o notas.txt"},
                 {"type": "tool_call", "tool": "Read", "tool_use_id": "t1",
                  "input": {"file_path": "/x/notas.txt"}},
                 {"type": "tool_returned", "tool_use_id": "t1", "text": "conteúdo"},
                 {"type": "tool_call", "tool": "Agent", "tool_use_id": "t2", "input": {"path": "notas.txt"}},
                 {"type": "tool_returned", "tool_use_id": "t2", "text": "do subagente"}]
        self.assertEqual(discovery.person_texts(lines), ["leia o notas.txt", "conteúdo"])
        self.assertIn("Read", discovery.reads())
        self.assertFalse({"Agent", "Task", "WebFetch"} & discovery.reads())

    def test_assistant_surface_counts_in_the_contract(self):
        contract.use_profiles(assistant=another_assistant())
        header = {"schema": "conversation/2", "type": "header", "key": {"surface": "code"}}
        self.assertIn("header: key.surface outside the list", contract.validate_conversation([header]))
        header["key"]["surface"] = "terminal"
        self.assertNotIn("header: key.surface outside the list", contract.validate_conversation([header]))

    def test_from_a_file(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "assistant.json"
            f.write_bytes(json.dumps(another_assistant()).encode("utf-8"))
            contract.use_profiles(assistant=f)
            self.assertEqual(people_judge.effect("salvar"), "write")

    def test_back_to_the_default(self):
        contract.use_profiles(assistant=another_assistant())
        contract.default_profiles()
        self.assertEqual(people_judge.effect("Write"), "write")


class Refused(WithProfiles):
    def test_out_of_format(self):
        bad_ones = {
            "assistant": [{}, another_assistant(schema="x"), another_assistant(surfaces=[]),
                          another_assistant(surfaces=["other"]), another_assistant(tools={"read": []}),
                          another_assistant(fields=[]), another_assistant(send_by_name={"contains": []}),
                          another_assistant(content_options={"person_text": {"code": ["x"]}}),
                          another_assistant(content_options={"outro_lado": {}}),
                          another_assistant(content_options={"assistant_text": {"terminal": []}})],
        }
        for which, items in bad_ones.items():
            for p in items:
                with self.subTest(which=which, profile=p):
                    contract.use_profiles(**{which: p})
                    with self.assertRaises(contract.ProfileRejected):
                        contract.profile(which)
                    contract.default_profiles()

    def test_missing_keys_named_in_english(self):
        cases = {"tools: the keys read, write, send, delegation": another_assistant(tools={"read": []}),
                 "content_options: the keys person_text, assistant_text":
                     another_assistant(content_options={"outro_lado": {}})}
        for message, p in cases.items():
            with self.subTest(message=message):
                with self.assertRaises(contract.ProfileRejected) as e:
                    contract.check_assistant_profile(p)
                self.assertEqual(str(e.exception), message)

    def test_unreadable_file_without_the_path(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "segredo-de-nome.json"
            f.write_bytes(b"nao e json")
            contract.use_profiles(assistant=f)
            with self.assertRaises(contract.ProfileRejected) as e:
                contract.profile("assistant")
            self.assertNotIn("segredo-de-nome", str(e.exception))

    def test_assistant_is_never_missing(self):
        with self.assertRaises(contract.ProfileRejected):
            contract.use_profiles(assistant=False)


class PackageCopy(unittest.TestCase):
    """A copy of the package pieces (the list in `test_module_guards.PACKAGE_MODULES`) only works with `profiles/`.
    Without the folder, it fails loudly naming the file, and the test proves both in a separate folder."""

    CODE = ("import sys; sys.stdout.reconfigure(encoding='utf-8'); sys.path.insert(0, sys.argv[1])\n"
            "import contract, people_judge\n"
            "try:\n"
            "    print(people_judge.effect('Write'), len(contract.surfaces()))\n"
            "except contract.ProfileRejected as e:\n"
            "    print('refused:', e)\n")

    def build(self, folder: Path, with_profiles: bool) -> None:
        from test_module_guards import PACKAGE_MODULES, VALIDATOR
        for name in PACKAGE_MODULES:
            if (PEOPLE / f"{name}.py").is_file():
                shutil.copy(PEOPLE / f"{name}.py", folder / f"{name}.py")
        shutil.copy(ROOT / VALIDATOR, folder / "validate_behaviors.py")
        shutil.copytree(PEOPLE / "catalog", folder / "catalog")
        shutil.copytree(PEOPLE / "texts", folder / "texts")  # texts.py reads texts/*.json
        if with_profiles:
            for f in contract.PROFILE_FILES:
                (folder / f).parent.mkdir(exist_ok=True)
                shutil.copy(PEOPLE / f, folder / f)

    def run_copy(self, with_profiles: bool) -> str:
        with tempfile.TemporaryDirectory() as d:
            self.build(Path(d), with_profiles)
            r = subprocess.run([sys.executable, "-I", "-c", self.CODE, d], capture_output=True, cwd=d, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace")[-400:])
            return r.stdout.decode("utf-8").strip()

    def test_copy_with_profiles_works(self):
        self.assertEqual(self.run_copy(True), "write 6")

    def test_copy_without_profiles_names_the_file(self):
        out = self.run_copy(False)
        self.assertTrue(out.startswith("refused:"), out)
        self.assertIn("profiles/assistant.json", out)

    def test_profile_files_exist(self):
        self.assertEqual(sorted(p.relative_to(PEOPLE).as_posix() for p in (PEOPLE / "profiles").glob("*.json")),
                         sorted(contract.PROFILE_FILES))


class Guard(unittest.TestCase):
    """No profile name in the core's string constants (outside docstrings and comments): every `.py` of
    `platform/people/`, including `sources/`, and of `platform/monitoring/`, except each one's `adapters/` (the place
    of tool names) and the exceptions below, each with its reason. A letters-only name also counts inside a sentence
    ("no Cowork")."""

    EXCLUDED = ("adapters",)
    # (file, constant) → the reason. An exception that stops existing in the code makes the test fail (the list hides
    # nothing that is already gone)
    EXCEPTIONS = {
        ("mask.py", "cowork"): "the mask's PRODUCTS list is heuristic data (capitalized words that are not a person's "
                               "name), not the name of a surface used to decide",
        ("sources/synthetic.py", "code"): "the synthetic source imitates the test Installation with made-up data; with "
                                          "another profile, a surface outside it comes out as `other`",
        ("sources/synthetic.py", "cowork"): "same",
        ("run.py", "code"): "the Code reader (STATUS.md, TO_CONFIRM)",
        ("run.py", "the folder of Code transcripts (one subfolder per project)"): "same (the Code reader's help)",
    }
    # the guard also looks at the monitoring core: its tool names, surfaces and service names come from the profile's
    # `telemetry` section (`monitoring/vocabulary.py`). The only hit there is a homonym
    EXCEPTIONS[("../monitoring/telemetry.py", "code")] = "the key of a `missing` item ({code, count, of, detail}), " \
                                                         "not the surface"

    def names(self) -> set[str]:
        f = ASSISTANT["tools"]
        names = {n for k in f for n in f[k]} | set(ASSISTANT["fields"]["file"])
        names |= {ASSISTANT["send_by_name"]["prefix"]}
        t = ASSISTANT["telemetry"]  # the monitoring names: tools by concept, generic names, service names
        names |= {n for k in t["tools"] for n in t["tools"][k]} | set(t["generic_names"])
        names |= {n for rule in t["surfaces"].values() for k in rule for n in rule[k]}
        names |= {t["external_tool_name"].split("{")[0]}
        names |= {s for s in ASSISTANT["surfaces"] if s not in ("chat", "api")}
        names |= self.options()
        # "path" and "text" are too common; what matters are the proper names
        return names - {"path"}

    @staticmethod
    def options() -> set[str]:
        """The telemetry content options (the name of the variable or key, before the first space or `=`): searched
        inside any text."""
        return {o.split()[0].split("=")[0] for side in ("person_text", "assistant_text")
                for ops in ASSISTANT["content_options"][side].values() for o in ops}

    def core(self) -> list[Path]:
        """The core of `platform/people/` and of `platform/monitoring/` (each one's `adapters/` folder is left out),
        with the path relative to `platform/people/` (`../monitoring/x`)."""
        out = []
        for root in (PEOPLE, MONITORING):
            out += [p for p in root.rglob("*.py") if "__pycache__" not in p.parts
                    and p.relative_to(root).parts[0] not in self.EXCLUDED]
        return sorted(out)

    @staticmethod
    def _label(p: Path) -> str:
        return Path(os.path.relpath(p, PEOPLE)).as_posix()

    def _found_in(self, file: str, constants) -> set[tuple[str, str]]:
        names, options = self.names(), self.options()
        inside = {n for n in names if (len(n) > 3 and not n.isalpha()) or n in options}
        # a letters-only name ("cowork", "Skill") also counts inside a sentence, as a whole word, with the profile's
        # spelling or with the first letter capitalized ("no Cowork", "chamou pelo Skill")
        words = [re.compile(rf"(?<![\w-]){re.escape(v)}(?![\w-])")
                 for n in names if n.isalpha() and n not in options for v in {n, n[:1].upper() + n[1:]}]
        return {(file, c) for c in constants
                if c in names or any(n in c for n in inside) or any(p.search(c) for p in words)}

    def found(self) -> set[tuple[str, str]]:
        return {a for p in self.core() for a in self._found_in(self._label(p), self.constants(p))}

    def constants(self, p: Path) -> list[str]:
        tree = ast.parse(p.read_bytes().decode("utf-8"))
        docs = {id(node.body[0].value) for node in ast.walk(tree)
                if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef)) and node.body
                and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant)}
        return [node.value for node in ast.walk(tree)
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs]

    def test_no_profile_name_in_the_core(self):
        found = self.found()
        self.assertEqual(sorted(f"{a}: {c!r}" for a, c in found - set(self.EXCEPTIONS)), [])
        self.assertEqual(sorted(set(self.EXCEPTIONS) - found), [], "exception that no longer exists in the code")

    def test_the_guard_catches(self):
        self.assertIn("Write", self.names())
        self.assertIn("file_path", self.names())
        self.assertIn("mcp__", self.names())
        self.assertIn("OTEL_LOG_USER_PROMPTS", self.names())
        self.assertIn("otlpContentCapture", self.names())
        self.assertIn(("x.py", "otlpContentCapture com userPrompts"), self._found_in("x.py", (
            "otlpContentCapture com userPrompts", "Read", "ler", "OTEL_LOG_ASSISTANT_RESPONSES=1")))
        self.assertEqual(len(self._found_in("x.py", ("otlpContentCapture com userPrompts", "Read", "ler",
                                                     "OTEL_LOG_ASSISTANT_RESPONSES=1"))), 3)
        core = {self._label(p) for p in self.core()}
        self.assertTrue({"contract.py", "people_judge.py", "judge_common.py", "discovery.py", "sources/probe.py",
                         "../monitoring/interface.py", "../monitoring/telemetry.py"} <= core)
        self.assertFalse(any(n.startswith("adapters/") or n.startswith("../monitoring/adapters/")
                             for n in core))

    def test_the_guard_catches_the_name_inside_a_sentence(self):
        """A letters-only name inside a sentence, with the profile's spelling or capitalized."""
        sentences = ("no Cowork", "chamou pelo Skill", "rodou no cowork ontem", "abriu o Agent", "veio do code")
        self.assertEqual(self._found_in("x.py", sentences), {("x.py", f) for f in sentences})
        # whole word: inside another word or a hyphenated name, no
        self.assertEqual(self._found_in("x.py", ("coworking", "Skills", "barcode", "a-cowork-b")), set())

    def test_the_guard_catches_the_monitoring_names(self):
        """The telemetry section's names count too: the tools by concept, the generic names and the service names."""
        for n in ("AskUserQuestion", "Skill", "Task", "Bash", "mcp_tool", "third-party", "claude-code-desktop"):
            self.assertIn(n, self.names(), n)
        self.assertEqual(self._found_in("x.py", ('mcp_tool', 'claude-code', 'PowerShell')),
                         {("x.py", "mcp_tool"), ("x.py", "claude-code"), ("x.py", "PowerShell")})


if __name__ == "__main__":
    unittest.main()

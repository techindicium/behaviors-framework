"""The Agent Behavior format validator (`references/agent-behavior/validator/validate_behaviors.py`).

It came from the BEP with its history (M07, M08; D119): the `Validator` class is the one from there, which checks each
violation of the specification with the official CLI's code. `CatalogPasses` is from here: every behavior of the people
catalog passes the validator.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE, ROOT

sys.path.insert(0, str(ROOT / "references" / "agent-behavior" / "validator"))
import validate_behaviors as vb  # noqa: E402

CATALOG = PEOPLE / "catalog"
# the people catalog does not live in .agents/behaviors/; this is the only diagnosis that does not apply to it
FOLDER_LOCATION = "behavior-directory-location-invalid"


class CatalogPasses(unittest.TestCase):
    def test_every_catalog_behavior_passes(self):
        folders = sorted(p for p in CATALOG.iterdir() if (p / vb.BEHAVIOR_FILE).is_file())
        self.assertEqual(len(folders), 10)
        for d in folders:
            with self.subTest(d.name):
                self.assertEqual([c for c, _ in vb.validate_directory(d) if c != FOLDER_LOCATION], [])


class Validator(unittest.TestCase):
    """The structural validator catches each violation of the specification, with the official CLI's code."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / ".agents" / "behaviors"
        self.root.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def spec(self, folder: str, content: str | None, file: str = "BEHAVIOR.md", base: Path | None = None) -> Path:
        d = (base or self.root) / folder
        d.mkdir(parents=True, exist_ok=True)
        if content is not None:
            (d / file).write_text(content, encoding="utf-8")
        return d

    def codes(self, d: Path) -> list[str]:
        return [c for c, _ in vb.validate_directory(d)]

    def test_valid(self):
        d = self.spec("x-y", "---\nname: x-y\ndescription: algo\nmetadata:\n  dono: z\n---\n# X\n")
        self.assertEqual(self.codes(d), [])

    def test_invalid_cases(self):
        cases = {
            "frontmatter-missing": ("a", "# sem frontmatter\n"),
            "frontmatter-unclosed": ("a", "---\nname: a\ndescription: d\n# corpo\n"),
            "frontmatter-parse-error": ("a", "---\nname: a\ndescription: [d]\n---\n"),
            "frontmatter-not-mapping": ("a", "---\n# só comentário\n---\n"),
            "name-required": ("a", "---\ndescription: d\n---\n"),
            "name-invalid": ("A-b", "---\nname: A-b\ndescription: d\n---\n"),
            "name-directory-mismatch": ("a", "---\nname: b\ndescription: d\n---\n"),
            "name-too-long": ("a" * 65, "---\nname: " + "a" * 65 + "\ndescription: d\n---\n"),
            "description-required": ("a", "---\nname: a\n---\n"),
            "description-too-long": ("a", "---\nname: a\ndescription: " + "d" * 1025 + "\n---\n"),
            "metadata-invalid": ("a", "---\nname: a\ndescription: d\nmetadata: texto\n---\n"),
        }
        # m1 of M07: edge cases the Installation may produce, with the result of the reference YAML.
        edges = [
            ("name-required", "a", "---\nname: 123\ndescription: d\n---\n"),
            ("description-required", "a", "---\nname: a\ndescription: true\n---\n"),
            ("description-required", "a", "---\nname: a\ndescription: null\n---\n"),
            ("metadata-invalid", "a", "---\nname: a\ndescription: d\nmetadata:\n---\n"),
        ]
        for code, folder, content in edges:
            with self.subTest(f"edge {code}: {content!r}"):
                self.tearDown()
                self.setUp()
                self.assertIn(code, self.codes(self.spec(folder, content)))
        for code, (folder, content) in cases.items():
            with self.subTest(code):
                self.tearDown()
                self.setUp()
                self.assertIn(code, self.codes(self.spec(folder, content)))

    def test_hyphen_at_the_ends(self):
        for name in ("-a", "a-", "a--b"):
            with self.subTest(name):
                d = self.spec(name, f"---\nname: {name}\ndescription: d\n---\n")
                self.assertIn("name-invalid", self.codes(d))

    def test_missing_file_and_variant(self):
        self.assertIn("behavior-file-missing", self.codes(self.spec("a", None)))
        d = self.spec("b", "---\nname: b\ndescription: d\n---\n", file="behavior.md")
        diag = vb.validate_directory(d)
        self.assertEqual(diag[0][0], "behavior-file-missing")
        self.assertIn("behavior.md", diag[0][1])

    def test_comment_in_the_value(self):
        # m1 of M07: " #" in an unquoted value is a comment (as in YAML); between quotes, it is text.
        d = self.spec("x-y", "---\nname: x-y # id\ndescription: viram # no registro\n---\n")
        self.assertEqual(self.codes(d), [])
        fm, _ = vb.read_spec(d)
        self.assertEqual(fm["name"], "x-y")
        self.assertEqual(fm["description"], "viram")
        d = self.spec("z", '---\nname: z\ndescription: "viram # no registro"\n---\n')
        self.assertEqual(vb.read_spec(d)[0]["description"], "viram # no registro")
        # N4 of cycle 2: quotes followed by a comment.
        d = self.spec("q-r", "---\nname: \"q-r\" # id\ndescription: 'texto' # nota\n---\n")
        self.assertEqual(self.codes(d), [])
        self.assertEqual(vb.read_spec(d)[0], {"name": "q-r", "description": "texto"})

    def test_read_spec_without_final_newline(self):
        # I6 of M07: a file ending in "---" without a final newline is valid and read_spec does not break.
        d = self.spec("a", "---\nname: a\ndescription: d\n---")
        self.assertEqual(self.codes(d), [])
        fm, body = vb.read_spec(d)
        self.assertEqual((fm["name"], body), ("a", ""))
        with self.assertRaises(ValueError):
            vb.read_spec(self.spec("b", "---\nname: b\ndescription: d\n# sem fechamento\n"))

    def test_missing_folder(self):
        # m1 of M07: a diagnosis, not a traceback.
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(vb.main([str(self.root / "nao-existe")]), 1)
        self.assertIn("behaviors-directory-missing", buf.getvalue())

    def test_outside_agents_behaviors(self):
        other = Path(self.tmp.name) / "outra"
        d = self.spec("a", "---\nname: a\ndescription: d\n---\n", base=other)
        self.assertIn("behavior-directory-location-invalid", self.codes(d))

    def test_command_line(self):
        import io
        from contextlib import redirect_stdout
        self.spec("x-y", "---\nname: x-y\ndescription: d\n---\n")
        self.spec("z", "---\nname: z\ndescription: d\n---\n")
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(vb.main([str(self.root)]), 0)
        self.assertEqual(buf.getvalue().count(": ok"), 2)


if __name__ == "__main__":
    unittest.main()

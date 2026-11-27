"""Guard of the Python floor (3.9): the f-string that 3.12 accepts and older versions refuse.

The practice load broke on the data platform's serverless (Python below 3.12) with "f-string expression part
cannot include a backslash", and the local suite, on 3.12 or newer, did not catch it. This test reads every `.py` of
platform/, meter/ and references/ (D119: this repository's folders) with `ast` and refuses, in an f-string
expression:
- the backslash;
- the f-string's own quote (the nested f-string with the same quote);
- the comment (`#`) and the line break in a single-quoted f-string.
"""

from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import ROOT

FOLDERS = ("platform", "meter", "references", "skills")


def _quote(segment: str) -> tuple[str, bool]:
    """(the quote, whether it is triple) of an f-string, from its text (the prefix comes before the quote)."""
    rest = segment.lstrip("rRfFbBuU")
    triple = rest[:3] in ('"""', "'''")
    return (rest[:3] if triple else rest[:1]), triple


def problems(path: Path) -> list[str]:
    source = path.read_bytes().decode("utf-8")
    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        return [f"{path.relative_to(ROOT).as_posix()}:{e.lineno}: does not compile ({e.msg})"]
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.JoinedStr):
            continue
        whole = ast.get_source_segment(source, node)
        if not whole or whole[0] not in "rRfFbBuU\"'":
            continue  # part of an implicit concatenation: the segment does not start at the f-string
        quote, triple = _quote(whole)
        for value in (v for v in ast.walk(node) if isinstance(v, ast.FormattedValue)):
            expr = ast.get_source_segment(source, value.value) or ""
            where = f"{path.relative_to(ROOT).as_posix()}:{value.value.lineno}"
            if "\\" in expr:
                found.append(f"{where}: backslash in the f-string expression")
            if quote in expr:
                found.append(f"{where}: the f-string's quote inside the expression")
            if "#" in expr and not any(q in expr for q in "\"'"):
                found.append(f"{where}: comment in the f-string expression")
            if not triple and "\n" in expr:
                found.append(f"{where}: line break in the expression of a single-quoted f-string")
    return found


class PythonFloor(unittest.TestCase):
    @unittest.skipIf(sys.version_info < (3, 12), "positions inside the f-string are exact only from 3.12 on")
    def test_no_f_string_that_only_312_accepts(self):
        found = []
        for folder in FOLDERS:
            for path in sorted((ROOT / folder).rglob("*.py")):
                if "__pycache__" not in path.parts:
                    found += problems(path)
        self.assertEqual(found, [])

    @unittest.skipIf(sys.version_info < (3, 12), "positions inside the f-string are exact only from 3.12 on")
    def test_guard_catches_the_cases(self):
        """The other side: each refused form is found, and the right form passes."""
        import tempfile
        cases = {
            "backslash": 'x = 1\ny = f"{chr(92) + str(x)}"\nz = rf"{x.replace(chr(92), r\'\\s\')}"\n',
            "quote": 'x = {"a": 1}\ny = f"{x["a"]}"\n',
            "right": 'x = 1\nspace = r"\\s+"\ny = rf"(?<![\\w]){x}{space}"\n',
        }
        with tempfile.TemporaryDirectory(dir=ROOT / "tests") as d:
            found = {}
            for name, text in cases.items():
                p = Path(d) / f"{name}.py"
                p.write_bytes(text.encode("utf-8"))
                found[name] = problems(p)
        self.assertTrue(any("backslash" in a for a in found["backslash"]), found["backslash"])
        self.assertTrue(any("f-string's quote" in a for a in found["quote"]), found["quote"])
        self.assertEqual(found["right"], [])


if __name__ == "__main__":
    unittest.main()

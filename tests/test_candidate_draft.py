"""The `status: candidate` draft in the Agent Behavior format.

What this proves: the validator's candidate mode (accepts `TO_CONFIRM`, requires the catalog's skeleton); the empty
template the observer receives is the catalog's skeleton; `catalog.STATUSES` accepts `candidate`, and a candidate never
enters judging (neither `load` nor the versions). Made-up data only."""

from __future__ import annotations

import io
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE, ROOT
sys.path.insert(0, str(PEOPLE))
sys.path.insert(0, str(ROOT / "references" / "agent-behavior" / "validator"))

import catalog  # noqa: E402
import validate_behaviors as vb  # noqa: E402

TEMPLATE = PEOPLE / "agents" / "behavior-template.md"
NAME = "person-asks-for-the-open-account"


def draft(**replace) -> str:
    """The empty template filled in with a made-up pattern; `replace` swaps passages of the finished text."""
    t = TEMPLATE.read_bytes().decode("utf-8").replace("\r\n", "\n")
    values = {
        "person-<name-in-kebab-case>": NAME,
        "<when the pattern applies and what the person does, in one or two sentences, in your own words>":
            "Quando recebe um total calculado, a pessoa pede os passos da conta antes de seguir.",
        "<good | risky>": "good",
        "<one from the request's list>": "none",
        "<Short title>": "Asks for the worked calculation",
        "<the reason it matters at work, in one sentence>": "Um total errado passa adiante sem que ninguém veja",
        "<When the pattern fires: the trigger, the situation in which the person chooses>":
            "Dispara quando chega um total",
        "<the conversation's event types that show the act (the person's message, the assistant's answer, the "
        "tool), never their text>": "a resposta com o total e a mensagem seguinte da pessoa",
        "<the work situation, generic, and the person's act the pattern looks at>": "Um fechamento; o pedido dos passos",
        "<what, in the conversation, shows the practice>": "pede os passos antes de usar o total",
        "<the visible contrary act; the lack of something is not enough>": "adota o total e pede o próximo passo",
        "<when the pattern does not apply to the conversation>": "não há total na conversa",
        "<the failure or success mode, in one sentence that stands on its own>": "Segue com o total sem ver a conta",
        "<what in the log shows it>": "a adoção logo depois do total",
        "<when the pattern does not apply>": "conversa sem cálculo",
    }
    for old, new in {**values, **replace}.items():
        t = t.replace(old, new)
    return t


def folder_with(text: str, name: str = NAME) -> Path:
    base = Path(tempfile.mkdtemp())
    (base / name).mkdir()
    (base / name / "BEHAVIOR.md").write_bytes(text.encode("utf-8"))
    return base


class CandidateMode(unittest.TestCase):
    def codes(self, text, **k):
        return [c for c, _ in vb.validate_text(text, candidate=True, **k)]

    def test_filled_in_draft_passes(self):
        self.assertEqual(self.codes(draft(), folder_name=NAME), [])
        self.assertEqual(catalog.candidate_errors(draft(), NAME), [])

    def test_empty_template_has_the_skeleton(self):
        """The template the observer receives already has the sections; only the texts are missing."""
        t = TEMPLATE.read_bytes().decode("utf-8")
        for section in vb.SKELETON_SECTIONS + vb.LOG_DECISION_LINES + (vb.PROOF, "status: candidate"):
            self.assertIn(section, t)

    def test_skeleton_is_the_catalogs(self):
        """Every catalog behavior passes candidate mode except for its status: the draft has the same skeleton."""
        for c in catalog.load():
            with self.subTest(c["name"]):
                text = Path(c["file"]).read_bytes().decode("utf-8")
                self.assertEqual(self.codes(text), ["candidate-state-required"])

    def test_open_values_allowed_only_for_candidate(self):
        self.assertNotIn("layer-invalid", self.codes(draft()))
        self.assertIn("layer-invalid", [c for c, _ in vb.validate_text(draft())])

    def test_what_candidate_mode_requires(self):
        cases = {
            "candidate-state-required": {"  status: candidate\n": "  status: calibrating\n"},
            "candidate-section-missing": {"**Evidence:**": "**Proofs:**"},
            "candidate-decision-incomplete": {"- **`na`:**": "- **talvez:**"},
            "candidate-failure-mode-without-proof": {". Proof: a adoção": ". See: a adoção"},
            "candidate-limits-empty": {"- **Out of scope (`na`):** conversa sem cálculo": "None."},
        }
        for code, replace in cases.items():
            with self.subTest(code):
                self.assertIn(code, self.codes(draft(**replace)))

    def test_nothing_outside_the_skeleton(self):
        """A top-level key other than `name`, `description` and `metadata`, and a heading other than the title and the
        skeleton, are refused, and the message does not carry their text."""
        cases = {
            "candidate-key-unknown": {"metadata:\n": "notas: \"um texto solto\"\nmetadata:\n"},
            "candidate-heading-unknown": {"## Calibration": "## Um cabeçalho solto\n\n## Calibration"},
        }
        for code, replace in cases.items():
            with self.subTest(code):
                diag = vb.validate_text(draft(**replace), candidate=True)
                self.assertIn(code, [c for c, _ in diag])
                self.assertFalse(any("solto" in m for _, m in diag))
                self.assertTrue(catalog.candidate_errors(draft(**replace)))
        others = {
            "subheading": {"**Evidence:**": "### Mais um\n\n**Evidence:**"},
            "second title": {"**Intent:**": "# Outro título\n\n**Intent:**"},
            "title after the sections": {"## Limits": "# Tarde demais\n\n## Limits"},
            "catalog section before calibration": {"## Calibration": "## Design notes\n\nx\n\n## Calibration"},
            "empty heading": {"## Calibration": "##\n\n## Calibration"},
        }
        for case, replace in others.items():
            with self.subTest(case):
                self.assertIn("candidate-heading-unknown", self.codes(draft(**replace)))
        # what comes after calibration, in the catalog's order, and the variations-found section pass
        after = draft() + "\n## Link to the study\n\nx\n\n## Variations found\n\nNone.\n"
        self.assertEqual(self.codes(after), [])
        # outside candidate mode, nothing changes
        self.assertNotIn("candidate-key-unknown", [c for c, _ in vb.validate_text(
            draft(**cases["candidate-key-unknown"]))])

    def test_section_order_is_enforced(self):
        t = draft()
        start, end = t.index("**Evidence:**"), t.index("**Decision:**")
        block = t[start:end]
        swapped = t[:start] + t[end:t.index("**Failure modes:**")] + block + t[t.index("**Failure modes:**"):]
        self.assertIn("candidate-section-order", self.codes(swapped))

    def test_candidate_folder_location_is_not_required(self):
        base = folder_with(draft())
        self.addCleanup(shutil.rmtree, base, True)
        self.assertEqual(vb.validate_directory(base / NAME, candidate=True), [])
        self.assertEqual([c for c, _ in vb.validate_directory(base / NAME)][:1], ["behavior-directory-location-invalid"])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(vb.main(["--candidate", str(base)]), 0)
            self.assertEqual(vb.main([str(base)]), 1)

    def test_catalog_values_checked_when_filled_in(self):
        self.assertEqual(catalog.candidate_errors(draft(**{"  dimension: TO_CONFIRM": "  dimension: verify"})),
                         [])
        errors = {
            "dimension": {"  dimension: TO_CONFIRM": "  dimension: conferir"},
            "expected_level": {"  expected_level: TO_CONFIRM": "  expected_level: 7"},
            "answer_key": {"  status: candidate\n": "  status: candidate\n  answer_key: validated\n"},
            "name": {f"name: {NAME}": "name: asks-for-the-open-account"},
        }
        for field, replace in errors.items():
            with self.subTest(field):
                self.assertTrue(any(field in e for e in catalog.candidate_errors(draft(**replace))))


class InTheCatalog(unittest.TestCase):
    """A candidate that lands in the catalog folder is checked by its own rules and never enters judging."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp()) / "catalog"
        shutil.copytree(catalog.find_dir(), self.folder)
        self.addCleanup(shutil.rmtree, self.folder.parent, True)

    def test_candidate_is_a_status_but_not_judged(self):
        self.assertIn("candidate", catalog.STATUSES)
        self.assertNotIn("candidate", catalog.JUDGED_STATUSES)
        before = (catalog.catalog_version(self.folder), catalog.discovery_version(self.folder),
                  [c["name"] for c in catalog.load(self.folder)])
        (self.folder / NAME).mkdir()
        (self.folder / NAME / "BEHAVIOR.md").write_bytes(draft().encode("utf-8"))
        self.assertEqual(catalog.validate(self.folder), [])
        after = (catalog.catalog_version(self.folder), catalog.discovery_version(self.folder),
                 [c["name"] for c in catalog.load(self.folder)])
        self.assertEqual(after, before)
        self.assertNotIn(NAME, [l["behavior"] for l in catalog.behavior_catalog_rows(self.folder)])

    def test_malformed_candidate_is_reported(self):
        (self.folder / NAME).mkdir()
        (self.folder / NAME / "BEHAVIOR.md").write_bytes(draft(**{"## Limits": "## Boundaries"}).encode("utf-8"))
        self.assertTrue(any(e.startswith(NAME) for e in catalog.validate(self.folder)))

    def test_calibrating_status_keeps_its_rules(self):
        """`calibrating` without the catalog's fields is still an error: candidate mode does not loosen the catalog."""
        text = draft(**{"  status: candidate\n": "  status: calibrating\n"})
        (self.folder / NAME).mkdir()
        (self.folder / NAME / "BEHAVIOR.md").write_bytes(text.encode("utf-8"))
        errors = catalog.validate(self.folder)
        self.assertTrue(any(e.startswith(NAME) for e in errors))


if __name__ == "__main__":
    unittest.main()

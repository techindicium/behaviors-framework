"""The human audit of the judge (`audit.py`, `job._audit_part`): the blind sample is deterministic, stratified and
stable between loads, and carries no verdict, reason, person, team, day nor conversation; the answers file is checked
whole and refused with a fixed message; the `judge_audit` numbers are counted from the closed values; it is off with
the individual texts off, follows retention and deletion, and uses neither the network nor the clock."""

from __future__ import annotations

import json
import shutil
import socket
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE
sys.path.insert(0, str(PEOPLE))

import audit  # noqa: E402
import job  # noqa: E402
import people_tables as tp  # noqa: E402
import restricted_layout as layout  # noqa: E402
from adapters import sqlite  # noqa: E402

AS_OF = "2026-11-30"
NOW = "2026-11-30T09:00:00Z"
MONTH = "2026-09"  # with the synthetic 7:20 and NOW, the months due are 2026-09 and 2026-10


def no_network(*a, **k):
    raise AssertionError("the load tried to use the network")


def obs(cid, behavior, n, verdict, day="2026-09-10", evidence="an excerpt"):
    return {"conversation_id": cid, "behavior": behavior, "n": n, "verdict": verdict, "day": day,
            "evidence": evidence, "person_id": "p" * 64, "team_id_at_time": "team-x", "rationale": "because 7"}


class Draw(unittest.TestCase):
    ROWS = [obs(f"c{i}", f"person-b{i % 3}", 1, ("practiced", "missed", "na")[i % 2]) for i in range(40)]

    def test_deterministic_and_independent_of_the_order(self):
        a = audit.draw(self.ROWS, MONTH, 10)
        b = audit.draw(list(reversed(self.ROWS)), MONTH, 10)
        self.assertEqual(a, b)
        self.assertEqual(len(a), 10)

    def test_stratified_by_behavior_and_verdict(self):
        chosen = audit.draw(self.ROWS, MONTH, 6)
        strata = {(o["behavior"], o["verdict"]) for o in self.ROWS}
        self.assertEqual(len(strata), 6)
        self.assertEqual({(o["behavior"], o["verdict"]) for o in chosen}, strata)  # one from each before any second

    def test_the_count_per_behavior_does_not_tell_its_verdicts(self):
        """A behavior with one verdict gets as many items as one with three (review finding: the share per stratum
        gave it a third)."""
        rows = ([obs(f"a{i}", "person-a", 1, "practiced") for i in range(20)]
                + [obs(f"b{i}", "person-b", 1, ("practiced", "missed", "na")[i % 3]) for i in range(30)]
                + [obs(f"c{i}", "person-c", 1, ("practiced", "missed")[i % 2]) for i in range(20)])
        for size in (3, 6, 12, 24):
            with self.subTest(size=size):
                counts = {}
                for o in audit.draw(rows, MONTH, size):
                    counts[o["behavior"]] = counts.get(o["behavior"], 0) + 1
                self.assertEqual(sorted(counts.values()), [size // 3] * 3)
        b = [o["verdict"] for o in audit.draw(rows, MONTH, 9) if o["behavior"] == "person-b"]
        self.assertEqual(sorted(b), ["missed", "na", "practiced"])  # stratified by verdict inside the behavior

    def test_only_rows_of_the_month_with_an_excerpt(self):
        rows = [obs("a", "person-b", 1, "practiced"), obs("b", "person-b", 1, "practiced", evidence=None),
                obs("c", "person-b", 1, "missed", day="2026-10-01"), obs("d", "person-b", 1, "missed", evidence=" ")]
        self.assertEqual([o["conversation_id"] for o in audit.draw(rows, MONTH, 50)], ["a"])

    def test_the_item_carries_nothing_but_the_behavior_and_the_excerpt(self):
        cat = [{"name": "person-b0", "title_pt": "T", "title_en": "T-en", "description": "D"}]
        items = audit.sample_items(audit.draw(self.ROWS, MONTH, 50), MONTH, cat, "en")
        for i in items:
            self.assertEqual(set(i), {"item", "behavior", "title", "definition", "excerpt"})
            self.assertRegex(i["item"], r"^[0-9a-f]{16}$")
        self.assertEqual(items[0 if items[0]["behavior"] == "person-b0" else
                               [x["behavior"] for x in items].index("person-b0")]["title"], "T-en")

    def test_the_order_is_the_hash_not_the_stratum(self):
        ids = [audit.item_id(MONTH, o) for o in audit.draw(self.ROWS, MONTH, 50)]
        self.assertEqual(ids, sorted(ids))

    def test_the_id_does_not_use_the_salt_nor_the_clock(self):
        o = self.ROWS[0]
        with mock.patch("datetime.datetime") as clock:
            clock.now.side_effect = AssertionError("clock")
            self.assertEqual(audit.item_id(MONTH, o), audit.item_id(MONTH, dict(o)))
        self.assertNotEqual(audit.item_id(MONTH, o), audit.item_id("2026-10", o))


class Config(unittest.TestCase):
    def test_size(self):
        self.assertEqual(job._config({})["audit_sample_size"], 50)
        self.assertEqual(job._config({"audit_sample_size": 0})["audit_sample_size"], 0)
        for bad in (-1, True, "5", 2.0):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                job._config({"audit_sample_size": bad})

    def test_the_folder_name_is_in_the_layout(self):
        self.assertEqual(layout.AUDIT, "audit")
        self.assertIn("judge_audit", tp.TABLES)
        self.assertIn("judge_audit", tp.PERSON_DERIVED)
        self.assertNotIn("person_id", [c for c, _ in tp.TABLES["judge_audit"][0]])


class InTheLoad(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.db_file = self.folder / "t.db"
        self.restricted = self.folder / "r"
        self.network = mock.patch.object(socket, "socket", no_network)
        self.network.start()

    def tearDown(self):
        self.network.stop()
        shutil.rmtree(self.folder, ignore_errors=True)

    def destination(self):
        return sqlite.Adapter({"file": self.db_file, "free_text": "no"})

    def run_job(self, now=NOW, **k):
        return job.run(self.destination(), synthetic_spec="7:20", as_of=now[:10], loaded_at=now,
                       restricted=self.restricted, **k)

    def table(self):
        c = sqlite3.connect(str(self.db_file))
        c.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in c.execute("SELECT * FROM judge_audit ORDER BY month, behavior")]
        finally:
            c.close()

    def observations(self):
        return self.destination().individual_tables()["person_behavior_observation"]

    def sample_path(self, month=MONTH):
        return self.restricted / layout.AUDIT / month / audit.SAMPLE

    def sample(self, month=MONTH):
        return json.loads(self.sample_path(month).read_bytes().decode("utf-8"))

    def answer(self, answers, month=MONTH):
        (self.restricted / layout.AUDIT / month / audit.ANSWERS).write_bytes(
            json.dumps(answers).encode("utf-8"))

    def verdict_of(self, month=MONTH):
        return {audit.item_id(month, o): o for o in self.observations() if o["day"][:7] == month}

    def test_sample_is_blind_and_stable(self):
        r = self.run_job()
        self.assertEqual(r["audit"]["samples_built"], 2)
        first = self.sample_path().read_bytes()
        s = self.sample()
        self.assertEqual(len(s["items"]), 50)
        self.assertEqual(s["format"], audit.FORMAT)
        self.assertEqual(s["month"], "2026-09-30")
        text = first.decode("utf-8")
        rows = self.observations()
        for o in rows:  # no pseudonym, conversation, team nor reason in the file
            for field in ("person_id", "conversation_id", "rationale"):
                if o[field]:
                    self.assertNotIn(o[field], text)
            if o["team_id_at_time"]:
                self.assertNotIn(o["team_id_at_time"], text)
        for word in ("practiced", "missed", "verdict", "na_reason", "day", "person", "team"):
            self.assertNotIn(f'"{word}"', text)
        self.run_job(now="2026-12-01T09:00:00Z")
        self.assertEqual(self.sample_path().read_bytes(), first)

    def test_agreement_counted_from_the_closed_values(self):
        self.run_job()
        judge = self.verdict_of()
        items = [i["item"] for i in self.sample()["items"]]
        flip = {"practiced": "missed", "missed": "na", "na": "practiced"}
        answers = {i: (flip[judge[i]["verdict"]] if n % 4 == 0 else judge[i]["verdict"]) for n, i in enumerate(items)}
        self.answer(answers)
        r = self.run_job()
        self.assertNotIn("failures", r)
        got = self.table()
        expected: dict = {}
        for i, h in answers.items():
            b, j = judge[i]["behavior"], judge[i]["verdict"]
            e = expected.setdefault(b, {"items_audited": 0, "agreements": 0})
            e["items_audited"] += 1
            e["agreements"] += j == h
            if j != h:
                e[f"judge_{j}_human_{h}"] = e.get(f"judge_{j}_human_{h}", 0) + 1
        self.assertEqual({l["behavior"] for l in got}, set(expected))
        for l in got:
            e = expected[l["behavior"]]
            self.assertEqual(l["month"], "2026-09-30")
            self.assertEqual(l["items_audited"], e["items_audited"])
            self.assertEqual(l["agreements"], e["agreements"])
            for col in audit.DISAGREEMENT.values():
                self.assertEqual(l[col], e.get(col, 0), col)
            self.assertEqual(l["items_audited"], l["agreements"] + sum(l[c] for c in audit.DISAGREEMENT.values()))
            if l["items_audited"] < 3:
                self.assertIsNone(l["agreement_pct"])
                self.assertEqual(l["suppression_reason"], "few_items")
            else:
                self.assertEqual(l["agreement_pct"], round(100 * l["agreements"] / l["items_audited"] + 1e-9))
                self.assertIsNone(l["suppression_reason"])

    def test_few_items_have_no_rate(self):
        self.run_job()
        judge = self.verdict_of()
        one = self.sample()["items"][0]["item"]
        self.answer({one: judge[one]["verdict"]})
        self.run_job()
        [l] = self.table()
        self.assertEqual((l["items_audited"], l["agreements"], l["agreement_pct"], l["suppression_reason"]),
                         (1, 1, None, "few_items"))

    def test_invalid_answers_are_refused_with_the_fixed_message(self):
        self.run_job()
        judge = self.verdict_of()
        items = [i["item"] for i in self.sample()["items"]]
        self.answer({i: judge[i]["verdict"] for i in items})
        self.run_job()
        before = self.table()
        self.assertTrue(before)
        message = audit.REFUSED.format(months=MONTH)
        for bad in ({items[0]: "yes"}, {"0" * 16: "practiced"}, {items[0]: 1}, {items[0]: "Practiced"}):
            with self.subTest(bad=bad):
                self.answer(bad)
                r = self.run_job()
                self.assertEqual(r["failures"]["audit"], message)
                self.assertNotIn("yes", message)
                self.assertEqual(self.table(), before)  # nothing of the audit written
        repeated = ('{"%s": "practiced", "%s": "missed"}' % (items[0], items[0])).encode("utf-8")
        (self.restricted / layout.AUDIT / MONTH / audit.ANSWERS).write_bytes(repeated)
        self.assertEqual(self.run_job()["failures"]["audit"], audit.INVALID_JSON.format(months=MONTH))
        (self.restricted / layout.AUDIT / MONTH / audit.ANSWERS).write_bytes(b"[1, 2]")
        self.assertEqual(self.run_job()["failures"]["audit"], audit.INVALID_JSON.format(months=MONTH))
        (self.restricted / layout.AUDIT / MONTH / audit.ANSWERS).write_bytes(b"{not json")
        self.assertEqual(self.run_job()["failures"]["audit"], audit.INVALID_JSON.format(months=MONTH))
        self.assertEqual(self.table(), before)

    def test_answers_saved_with_the_utf8_mark_are_read(self):
        self.run_job()
        judge = self.verdict_of()
        items = [i["item"] for i in self.sample()["items"]]
        (self.restricted / layout.AUDIT / MONTH / audit.ANSWERS).write_bytes(
            b"\xef\xbb\xbf" + json.dumps({i: judge[i]["verdict"] for i in items}).encode("utf-8"))
        r = self.run_job()
        self.assertNotIn("failures", r)
        self.assertEqual(sum(l["items_audited"] for l in self.table()), len(items))

    def test_a_rejudged_verdict_under_the_same_key_leaves_the_sample(self):
        """Review finding: a re-judgment keeps (conversation_id, behavior, n); the answer was given on what the judge
        said before, so it must not be compared with the new verdict."""
        self.run_job()
        judge = self.verdict_of()
        items = [i["item"] for i in self.sample()["items"]]
        self.answer({i: judge[i]["verdict"] for i in items})
        self.run_job()
        before = sum(l["agreements"] for l in self.table())
        row = judge[items[0]]
        new = "missed" if row["verdict"] == "practiced" else "practiced"
        c = sqlite3.connect(str(self.db_file))
        with c:
            c.execute("UPDATE person_behavior_observation SET verdict = ? WHERE conversation_id = ? AND behavior = ? "
                      "AND n = ?", (new, row["conversation_id"], row["behavior"], row["n"]))
        c.close()
        r = self.run_job()
        self.assertNotIn("failures", r)
        s = self.sample()
        self.assertIn(items[0], s["removed"])
        self.assertNotIn(items[0], [i["item"] for i in s["items"]])
        got = self.table()
        self.assertEqual(sum(l["agreements"] for l in got), before - 1)
        self.assertEqual(sum(l[c] for l in got for c in audit.DISAGREEMENT.values()), 0)

    def test_the_key_stays_out_of_the_sample(self):
        self.run_job()
        key = json.loads((self.restricted / layout.AUDIT / MONTH / audit.KEY).read_bytes().decode("utf-8"))
        self.assertEqual(set(key), {i["item"] for i in self.sample()["items"]})
        text = self.sample_path().read_bytes().decode("utf-8")
        for v in key.values():
            self.assertNotIn(v, text)

    def test_a_folder_that_is_not_a_month_is_left_alone(self):
        for name in ("2026-13", "2026-00"):
            (self.restricted / layout.AUDIT / name).mkdir(parents=True)
            (self.restricted / layout.AUDIT / name / audit.ANSWERS).write_bytes(b"{}")
        r = self.run_job()
        self.assertNotIn("failures", r)
        self.assertTrue((self.restricted / layout.AUDIT / "2026-13").is_dir())

    def test_texts_off_turns_the_audit_off(self):
        self.run_job()
        judge = self.verdict_of()
        items = [i["item"] for i in self.sample()["items"]]
        self.answer({i: judge[i]["verdict"] for i in items})
        self.run_job()
        self.assertTrue(self.table())
        r = self.run_job(config={"individual_texts": False})
        self.assertEqual(r["audit"]["warning"], audit.TEXTS_OFF)
        self.assertFalse(self.sample_path().exists())
        self.assertFalse(self.sample_path("2026-10").exists())
        self.assertEqual(self.table(), [])

    def test_size_zero_draws_nothing(self):
        r = self.run_job(config={"audit_sample_size": 0})
        self.assertEqual(r["audit"]["samples_built"], 0)
        self.assertFalse((self.restricted / layout.AUDIT).exists())

    def test_a_month_not_yet_frozen_has_no_sample(self):
        self.run_job()
        self.assertFalse(self.sample_path("2026-11").exists())  # November ends today: its judgments may still come

    def test_retention_deletes_the_month_and_its_rows(self):
        self.run_job()
        judge = self.verdict_of()
        self.answer({i["item"]: judge[i["item"]]["verdict"] for i in self.sample()["items"]})
        self.run_job()
        self.assertTrue(self.table())
        r = self.run_job(config={"retention": {"texts_days": 60}})
        self.assertFalse((self.restricted / layout.AUDIT / MONTH).exists())
        self.assertGreaterEqual(r["audit"]["months_expired"], 1)
        self.assertNotIn("2026-09-30", {l["month"] for l in self.table()})

    def test_a_row_that_leaves_takes_its_item_and_its_answer(self):
        self.run_job()
        judge = self.verdict_of()
        items = [i["item"] for i in self.sample()["items"]]
        self.answer({i: judge[i]["verdict"] for i in items})
        self.run_job()
        gone = judge[items[0]]
        c = sqlite3.connect(str(self.db_file))
        with c:
            c.execute("DELETE FROM person_behavior_observation WHERE conversation_id = ? AND behavior = ? AND n = ?",
                      (gone["conversation_id"], gone["behavior"], gone["n"]))
        c.close()
        total_before = sum(l["items_audited"] for l in self.table())
        with mock.patch.object(job, "_aggregates_part", return_value={}):  # only the audit sees the deleted row
            r = self.run_job(reread=False)
        s = self.sample()
        self.assertNotIn(items[0], [i["item"] for i in s["items"]])
        self.assertIn(items[0], s["removed"])
        self.assertNotIn("failures", r)  # its answer is ignored, not refused
        self.assertEqual(sum(l["items_audited"] for l in self.table()), total_before - 1)

    def test_an_expired_excerpt_leaves_the_item(self):
        rows = [obs("a", "person-b", 1, "practiced", day="2026-09-02")]
        restricted = self.folder / "u"
        audit.build_samples(restricted, rows, [], "2026-11-30", 50, 7, 180, "pt")
        self.assertEqual(audit.prune(restricted, [dict(rows[0], evidence=None)]), 1)
        s = json.loads((restricted / layout.AUDIT / MONTH / audit.SAMPLE).read_bytes().decode("utf-8"))
        self.assertIsNone(s["items"][0]["excerpt"])

    def test_no_audit_without_the_restricted_storage(self):
        r = job.run(self.destination(), synthetic_spec="7:20", as_of=AS_OF, loaded_at=NOW)
        self.assertNotIn("audit", r)


if __name__ == "__main__":
    unittest.main()

"""The discovery (D108) wired into `job.run`. In manual mode, each load moves the open run forward until an answer is
missing, and the session answers between one load and the next; in automatic mode, everything in one load, with the
usage in the cost (stage `discovery`). A conversation already sampled does not come back; erasure drops the open run; a
run stopped beyond the retention period is removed. Made-up data only (e-mails in `@exemplo.invalid`), no network and no
clock."""

from __future__ import annotations

import json
import os
import shutil
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
import test_discovery as td  # the discovery stubs (conversations, patterns and the three agents' answers)
from test_job import SALT, Roster, no_network, person

import contract  # noqa: E402  (test_job already put platform/people on the path)
import discovery as d  # noqa: E402
import job  # noqa: E402
import model  # noqa: E402
from adapters import sqlite  # noqa: E402

AS_OF = "2026-11-30"
NOW = "2026-11-30T09:00:00Z"
DAY = "2026-11-29"
PEOPLE = [f"pessoa-desc-{i}@exemplo.invalid" for i in range(5)]


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.restricted = self.folder / "restrito"
        p = mock.patch.object(socket, "socket", no_network)
        p.start()
        self.addCleanup(p.stop)
        self.pids = [contract.person_id(i, SALT) for i in PEOPLE]
        # four conversations the hash draws (judged, with 4 utterances) and one that enters by the mask's signal
        drawn = td.seeds(True, 4, "job")
        self.conversations = [self.store(s, self.pids[i], td.events(*td.UTTERANCES, assistant=("Pronto.",)))
                              for i, s in enumerate(drawn)]
        self.conversations.append(self.store("job-sinal", self.pids[4], td.events("Use [credential] e mande direto.")))
        self.judged = {c for c in self.conversations[:4]}
        judged = self.judged
        p = mock.patch.object(sqlite.Adapter, "judged",
                              lambda self, ids: {i: ("people-2.0", "x") for i in ids if i in judged})
        p.start()
        self.addCleanup(p.stop)

    def store(self, seed, pid, evs, day=DAY) -> str:
        """A masked conversation in the restricted storage, where collection keeps it for the judge."""
        cid = td.hex_digest(f"conversa-{seed}")
        folder = self.restricted / "conversations" / day / pid
        folder.mkdir(parents=True, exist_ok=True)
        header = {"schema": "conversation/2", "type": "header", "person_id": pid,
                  "mask": {"version": "4", "applied": True, "types": [], "counts": {}}}
        (folder / f"{cid}.jsonl").write_bytes(b"".join(json.dumps(l).encode("utf-8") + b"\n" for l in [header] + evs))
        return cid

    def destination(self):
        return sqlite.Adapter({"file": self.folder / "t.db", "free_text": "no"})

    def run_job(self, roster=None, **k):
        k.setdefault("loaded_at", NOW)
        roster = roster or Roster(*(person(p) for p in PEOPLE))
        return job.run(self.destination(), as_of=AS_OF, salt=SALT, restricted=self.restricted, roster=roster, **k)

    def run_folder(self) -> Path:
        return d.run_dir(self.restricted, NOW)

    def answer(self, stage):
        """The session: reads the stage's requests and writes the answers."""
        listing = (self.run_folder() / f"requests-{stage}.txt").read_bytes().decode("utf-8").splitlines()
        for line in listing:
            path = Path(line.split("\t")[1])
            d.write_answer(self.run_folder(), stage, path.stem,
                           td.EndToEnd.answer(stage, path.read_bytes().decode("utf-8")))


class TurnInTheSample(Base):
    """The real order (collect, open the run, judge, run again), with the `judged` stub changing between loads the way
    the judge would change the table."""

    def seen(self) -> list[str]:
        return sorted((self.restricted / "discovery" / job.DISCOVERY_SEEN).read_bytes().decode("utf-8").split())

    def test_conversation_not_yet_judged_comes_back_after_it_is_judged(self):
        self.judged.clear()  # day 1: none judged; only the signal one enters, and only it is marked seen
        r = self.run_job()
        self.assertEqual((r["discovery"]["sample"]["by_draw"], r["discovery"]["sample"]["by_signal"]), (0, 1))
        self.assertEqual(self.seen(), [self.conversations[4]])
        shutil.rmtree(self.run_folder())
        self.judged.update(self.conversations[:4])  # the judge judged the four
        r = self.run_job(loaded_at="2026-12-01T09:00:00Z")
        self.assertEqual((r["discovery"]["sample"]["by_draw"], r["discovery"]["sample"]["by_signal"]), (4, 0))
        self.assertEqual(self.seen(), sorted(self.conversations))
        # the other side: one that already had its turn does not come back
        shutil.rmtree(d.run_dir(self.restricted, "2026-12-01T09:00:00Z"))
        self.assertEqual(self.run_job(loaded_at="2026-12-02T09:00:00Z")["discovery"], {"step": "no_new_conversation"})

    def test_second_load_of_the_same_day_sees_the_new_conversation(self):
        self.run_job()
        shutil.rmtree(self.run_folder())
        new = self.store("job-sinal-2", self.pids[0], td.events("Cole [credential] no campo."))
        r = self.run_job()
        self.assertEqual((r["discovery"]["sample"]["collected"], r["discovery"]["sample"]["by_signal"]), (1, 1))
        self.assertIn(new, self.seen())

    def test_legacy_per_day_mark_becomes_a_list(self):
        """What the legacy mark covered is marked seen, and the mark is removed."""
        base = self.restricted / "discovery"
        base.mkdir(parents=True)
        (base / job.LEGACY_DISCOVERY_MARK).write_bytes(DAY.encode("utf-8"))
        self.assertEqual(self.run_job()["discovery"], {"step": "no_new_conversation"})
        new = self.store("job-sinal-3", self.pids[0], td.events("Cole [credential] aqui."), day="2026-11-30")
        r = self.run_job()
        self.assertEqual(r["discovery"]["sample"]["collected"], 1)
        self.assertEqual(self.seen(), sorted(self.conversations + [new]))
        self.assertFalse((base / job.LEGACY_DISCOVERY_MARK).exists())


class ErasureDoesNotRepublish(Base):
    def consolidate(self):
        self.run_job()
        for stage in d.STAGES:
            self.answer(stage)
            if self.run_job()["discovery"]["step"] == "consolidated":
                return
        self.fail("the round did not consolidate")

    def test_erasure_removes_the_occurrences_but_does_not_republish_the_discovery(self):
        """The erasure request removes the requester's `new_behavior_observation` (the individual table) at once, but
        does not republish the discovery: the difference between the two publications would single the person out.
        The count without her goes out at the next consolidation (`publish` recounting from the occurrences, in
        `test_discovery_variation_counts`), and the derived tables' history is purged on erasure and on every run
        (`test_job.Purge`)."""
        self.consolidate()
        before = self.destination().discovery_for_enablement()
        self.assertTrue(before["new_behavior"])
        self.assertTrue(self.destination().discovery_observations())
        r = self.run_job(loaded_at="2026-12-01T09:00:00Z")
        self.assertEqual(self.destination().discovery_for_enablement(), before)
        everyone = Roster(*(person(p, erase="2026-12-01") for p in PEOPLE))
        r = self.run_job(roster=everyone, loaded_at="2026-12-02T09:00:00Z")
        self.assertEqual(r["roster"]["erase_requests_done"], len(PEOPLE))
        self.assertNotIn("descoberta_republicada", r)
        self.assertEqual(self.destination().discovery_observations(), [])
        self.assertEqual(self.destination().discovery_for_enablement(), before)


class ConsolidatesOnce(Base):
    def test_run_left_over_after_the_state_does_not_add_again(self):
        """A failure between the state and the rmtree leaves the folder. The next load only deletes it: the sample does
        not return to the alerts, which an alert may have reset."""
        from unittest import mock
        real, run_folder = shutil.rmtree, self.run_folder()

        def fail_on_the_run(p, *a, **k):
            if Path(p) == run_folder:
                raise OSError("disco")
            return real(p, *a, **k)
        self.run_job()
        for stage in d.STAGES:
            self.answer(stage)
            with mock.patch.object(d.shutil, "rmtree", fail_on_the_run):
                r = self.run_job()
            if not str((r.get("discovery") or {}).get("step", "")).startswith("waiting"):
                break
        self.assertEqual(r["failures"]["discovery"], "OSError")
        self.assertTrue(run_folder.is_dir())  # the folder was left over
        path = d.state_file(self.restricted)
        state = d.read_state(path)
        self.assertEqual(state["consolidated_runs"], [d._run_id(run_folder)])
        self.assertTrue(state["new_behaviors"])
        r = self.run_job()
        self.assertEqual(r["discovery"]["consolidated"], {"already_consolidated": True})
        self.assertFalse(run_folder.exists())
        # nothing from the run adds again: not the groups, not the variations, not the alerts' sample
        self.assertEqual(d.read_state(path), {**state, "consolidated_runs": []})

    def test_without_failure_the_run_adds_and_leaves(self):
        run_folder = self.run_folder()
        self.run_job()
        for stage in d.STAGES:
            self.answer(stage)
            if self.run_job()["discovery"]["step"] == "consolidated":
                break
        self.assertFalse(run_folder.exists())
        state = d.read_state(d.state_file(self.restricted))
        self.assertTrue(state["new_behaviors"])
        self.assertEqual(state["consolidated_runs"], [])  # the id leaves right after the rmtree

    def test_second_run_of_the_same_day_consolidates(self):
        """A new run on the same path as an already consolidated one is not taken for a leftover, not even when the
        previous one's id stayed in the state (the second write failed)."""
        self.test_without_failure_the_run_adds_and_leaves()
        path = d.state_file(self.restricted)
        state = d.read_state(path)
        state["consolidated_runs"] = ["id-que-ficou"]
        d.write_state(path, state)
        self.store("job-sinal-2", self.pids[0], td.events("Cole [credential] no campo."))
        r = self.run_job()
        self.assertEqual(r["discovery"]["sample"]["collected"], 1)
        run_folder = self.run_folder()
        self.assertTrue(d._run_id(run_folder))
        for stage in d.STAGES:
            self.answer(stage)
            r = self.run_job()
            if r["discovery"]["step"] == "consolidated":
                break
        self.assertNotIn("already_consolidated", r["discovery"]["consolidated"])
        self.assertIn("classes", r["discovery"]["consolidated"])
        self.assertFalse(run_folder.exists())
        self.assertEqual(d.read_state(path)["consolidated_runs"], [])  # the old id left through pruning


class Manual(Base):
    def test_each_load_advances_until_an_answer_is_missing_and_the_last_consolidates(self):
        r = self.run_job()
        self.assertNotIn("failures", r)
        self.assertEqual(r["discovery"]["sample"], {"collected": 5, "sampled": 5, "by_draw": 4,
                                                    "by_signal": 1})
        self.assertEqual((r["discovery"]["step"], r["discovery"]["pending_requests"]), ("waiting observer", 5))
        seen = (self.restricted / "discovery" / job.DISCOVERY_SEEN).read_bytes().decode("utf-8").split()
        self.assertEqual(sorted(seen), sorted(self.conversations))
        steps = []
        for stage in d.STAGES:
            self.assertEqual(self.run_job()["discovery"]["step"], f"waiting {stage}")  # without an answer, no progress
            self.answer(stage)
            r = self.run_job()
            steps.append(r["discovery"]["step"])
            if r["discovery"]["step"] == "consolidated":
                break
        self.assertEqual(steps, ["waiting skeptic", "waiting classifier", "waiting merge", "consolidated"])
        consolidated = r["discovery"]["consolidated"]
        self.assertEqual((consolidated["classes"]["new"], consolidated["merged_in_run"]), (2, 3))
        self.assertFalse(self.run_folder().exists())  # the run (masked text) is removed
        candidates = self.destination().discovery_for_enablement()["new_behavior"]
        self.assertTrue(candidates)
        # a conversation that already went to the sample does not come back
        self.assertEqual(self.run_job(loaded_at="2026-12-07T09:00:00Z")["discovery"], {"step": "no_new_conversation"})
        # and the summary has only counts: no pseudonym nor conversation
        text = json.dumps(r)
        for x in self.pids + self.conversations:
            self.assertNotIn(x, text)

    def test_long_reason_goes_back_to_the_session_once(self):
        """A classifier answer that only exceeds the reason limit comes back as a pending request, with the error; if it
        comes back long again, the load goes on and the candidate keeps the fixed reason."""
        for stage in ("observer", "skeptic"):
            self.run_job()
            self.answer(stage)
        self.assertEqual(self.run_job()["discovery"]["step"], "waiting classifier")
        listing = (self.run_folder() / "requests-classifier.txt").read_bytes().decode("utf-8").splitlines()
        long = json.dumps({"class": "new", "target": None, "reason": "longo " * 60})

        def answer_long():
            for line in listing:
                key = Path(line.split("\t")[1]).stem
                if not (self.run_folder() / "responses" / "classifier" / f"{key}.json").is_file():
                    d.write_answer(self.run_folder(), "classifier", key, long)
        answer_long()
        r = self.run_job()
        self.assertEqual((r["discovery"]["step"], r["discovery"]["pending_requests"]),
                         ("waiting classifier", len(listing)))
        self.assertIn(d.LONG_REASON_ERROR, Path(listing[0].split("\t")[1]).read_bytes().decode("utf-8"))
        answer_long()
        r = self.run_job()
        self.assertEqual(r["discovery"]["step"], "waiting merge")  # it does not come back a third time
        self.answer("merge")
        consolidated = self.run_job()["discovery"]["consolidated"]
        self.assertEqual(consolidated["unclassified"], 0)
        self.assertGreater(consolidated["reasons_too_long"], 0)

    def test_erasure_drops_the_open_run(self):
        self.run_job()
        self.assertTrue(self.run_folder().exists())
        request = Roster(*(person(p) for p in PEOPLE[1:]),
                         person(PEOPLE[0], erase="2026-11-30"))
        r = self.run_job(roster=request, loaded_at="2026-12-01T09:00:00Z")
        self.assertEqual(r["roster"]["discovery_runs_dropped"], 1)
        self.assertFalse(self.run_folder().exists())
        state = d.read_state(d.state_file(self.restricted))
        self.assertEqual(state["runs_dropped_by_erase"], 1)

    def test_run_stopped_beyond_retention_is_removed(self):
        self.run_job()
        r = self.run_job(loaded_at="2027-01-05T09:00:00Z")  # more than 30 days later
        self.assertEqual(r["retention"]["discovery_runs"], 1)
        self.assertFalse(self.run_folder().exists())

    def test_run_without_a_readable_sample_expires_at_once(self):
        """Without knowing how old the run's text is, the run is removed (failing closed), even if opened today."""
        for content in (None, b"{nao e json", b'[{"dia": "2026-11-29"}]', b"{}", b"[]", b"[1]"):
            with self.subTest(content=content):
                self.run_job()
                sample = self.run_folder() / "sample.json"
                if content is None:
                    sample.unlink()
                else:
                    sample.write_bytes(content)
                r = job.apply_retention(self.restricted, AS_OF, {"conversations_days": 30, "queries_days": 7})
                self.assertEqual(r["discovery_runs"], 1)
                self.assertFalse(self.run_folder().exists())
                (self.restricted / "discovery" / job.DISCOVERY_SEEN).unlink()  # the next loop reopens it

    def test_with_the_roster_closed_the_old_run_leaves_through_retention(self):
        """The discovery does not run with an unreadable roster, and the expired run is removed anyway."""
        self.run_job()
        self.assertTrue(self.run_folder().exists())

        class Broken(job.roster_mod.Roster):
            def read(self):
                raise OSError("sem acesso")
        r = self.run_job(roster=Broken(), loaded_at="2027-01-05T09:00:00Z")
        self.assertEqual(r["failures"]["roster"], "OSError")
        self.assertNotIn("discovery", r)
        self.assertEqual(r["retention"]["discovery_runs"], 1)
        self.assertFalse(self.run_folder().exists())

    def test_run_opened_late_expires_with_its_oldest_conversation(self):
        """A run's masked text does not outlive its source conversation. A run opened on 11/25 over conversations
        collected on 11/01 expires with them (30 days), not 30 days after it opened."""
        (self.restricted / "conversations" / DAY).rename(self.restricted / "conversations" / "2026-11-01")
        opened = d.run_dir(self.restricted, "2026-11-25T09:00:00Z")
        self.assertEqual(self.run_job(loaded_at="2026-11-25T09:00:00Z")["discovery"]["step"],
                         "waiting observer")
        r = self.run_job(loaded_at="2026-12-01T09:00:00Z")  # 30 days from the conversation: still valid
        self.assertEqual(r["retention"]["discovery_runs"], 0)
        self.assertEqual(r["discovery"]["step"], "waiting observer")
        r = self.run_job(loaded_at="2026-12-02T09:00:00Z")  # 31 days from the conversation, 7 from the run
        self.assertEqual(r["retention"]["discovery_runs"], 1)
        self.assertFalse(opened.exists())

    def test_without_roster_or_restricted_storage_it_does_not_run(self):
        r = job.run(self.destination(), as_of=AS_OF, salt=SALT, restricted=self.restricted, loaded_at=NOW)
        self.assertNotIn("discovery", r)
        r = job.run(self.destination(), as_of=AS_OF, salt=SALT, restricted=None, loaded_at=NOW,
                    roster=Roster(*(person(p) for p in PEOPLE)))
        self.assertNotIn("discovery", r)
        self.assertFalse((self.restricted / "discovery").exists())


class Automatic(Base):
    def test_one_load_only_and_the_usage_goes_to_the_cost_in_the_discovery_stage(self):
        transport = mock.Mock()

        def send(_c, _s, request, schema=None):  # one model for all four stages: the stage comes from the path
            for stage in d.STAGES:
                if f"/{stage}/" in self._last.replace("\\", "/"):
                    break
            return {"text": td.EndToEnd.answer(stage, request), "model": "modelo-ficticio",
                    "input_tokens": 100, "output_tokens": 10}
        original = d.model_mod.judge_dossiers

        def judge(dossiers, *a, **k):  # keeps the request's path so the stub knows the stage
            self._last = dossiers[0][1]
            return original(dossiers, *a, **k)
        transport.send.side_effect = send
        with mock.patch.dict(os.environ, {model.CREDENTIAL_VARIABLE: "credencial-de-teste"}), \
                mock.patch.object(d.model_mod, "judge_dossiers", judge):
            r = self.run_job(model=model.Model(transport))
        self.assertEqual(r["discovery"]["step"], "consolidated")
        self.assertNotIn("credencial-de-teste", json.dumps(r))
        total = json.loads((self.restricted / "cost" / "2026-11.json").read_bytes())
        self.assertEqual(list(total["usage"]), ["discovery|modelo-ficticio"])
        self.assertGreater(total["usage"]["discovery|modelo-ficticio"]["input_tokens"], 0)
        self.assertEqual(r["cost"]["accumulated_in"], "2026-11-01")

    def test_discovery_budget_is_checked(self):
        for bad in (0, -1, True, "10"):
            with self.assertRaisesRegex(ValueError, "discovery_token_budget"):
                job._config({"discovery_token_budget": bad})
        self.assertEqual(job._config({"discovery_token_budget": 5000})["discovery_token_budget"], 5000)


if __name__ == "__main__":
    unittest.main()

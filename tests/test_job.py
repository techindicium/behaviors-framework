"""The job's parts (`job.py`) on the SQLite stub, with made-up data.

- the roster owns `person`, and the conversation of someone outside it stays out (`not_in_roster`);
- collection: only conversations closed 24 hours ago, the mark moves, idempotence by the pair of versions, a failing
  source (fixed text, no identity, and the mark does not move), the cap and the budget;
- erasure: the tables, the restricted storage and the way back through the input two runs after the request;
- the aggregates recomputed from what the table holds, without whoever left the roster or asked to be erased;
- retention by folder name; the individual query (the log before the read, failing closed); manual mode;
- a restricted storage folder under an earlier name stops the job before any write, naming the rename.
Nothing uses the network or the clock."""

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

import aggregates  # noqa: E402
import audit  # noqa: E402
import roster as roster_mod  # noqa: E402
import catalog  # noqa: E402
import contract  # noqa: E402
import job  # noqa: E402
import people_tables as tp  # noqa: E402
from adapters import sqlite  # noqa: E402
from sources import interface  # noqa: E402
from sources import synthetic  # noqa: E402

SALT = b"sal-de-teste-do-job"
AS_OF = "2026-11-30"
NOW = "2026-11-30T09:00:00Z"  # closed_until = 2026-11-29T09:00:00Z
A = "pessoa-a@exemplo.invalid"
B = "pessoa-b@exemplo.invalid"
PA, PB = contract.person_id(A, SALT), contract.person_id(B, SALT)


def person(identity, erase=None, team_id="time-1", since="2026-10-01T12:00:00Z"):
    return {"identity": identity, "other_identities": [], "team_id": team_id, "since": since, "erase": erase}


class Roster(roster_mod.Roster):
    def __init__(self, *people):
        self.people = list(people)

    def read(self):
        return [dict(a) for a in self.people]


class Source(interface.Source):
    NAME = "duble"
    TYPE = "ready_conversation"
    FILTERS_BY_USER = "yes"

    def __init__(self, sessions, error=None):
        self.sessions, self.error = sessions, error

    def list_sessions(self, window, identities):
        if self.error:
            raise self.error
        listed = {i.lower() for i in identities}
        return [{k: s[k] for k in ("session", "identity", "surface", "start", "end")} for s in self.sessions
                if s["identity"].lower() in listed]

    def fetch_conversation(self, session):
        s = next(s for s in self.sessions if s["session"] == session)
        return [{"schema": "conversation/1", "key": {"window": {"start": s["start"]}}, "warnings": []},
                {"id": "E0001", "type": "person_message", "at": s["start"], "text": "Quero um resumo semanal."}]


def session(n, identity, end="2026-11-28T10:00:00Z"):
    return {"session": f"sessao-{n}", "identity": identity, "surface": "code", "start": "2026-11-28T09:00:00Z",
            "end": end}


def consolidated_a_and_b():
    """A synthetic consolidated input of two people, with A's and B's pseudonyms in place of the synthetic ones."""
    rows = synthetic.generate(5, 2)
    p1, p2 = sorted({l["person_id"] for l in rows})
    swap = {p1: PA, p2: PB}
    for l in rows:
        l["person_id"] = swap[l["person_id"]]
    return rows


def no_network(*a, **k):
    raise AssertionError("the job tried to use the network")


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.db_file = self.folder / "t.db"
        self.restricted = self.folder / "restrito"
        p = mock.patch.object(socket, "socket", no_network)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(shutil.rmtree, self.folder, True)

    def destination(self):
        return sqlite.Adapter({"file": self.db_file, "free_text": "no"})

    def run_job(self, **k):
        k.setdefault("loaded_at", NOW)
        return job.run(self.destination(), as_of=AS_OF, salt=SALT, restricted=self.restricted, **k)

    def query(self, sql, params=()):
        c = sqlite3.connect(str(self.db_file))
        try:
            return c.execute(sql, params).fetchall()
        finally:
            c.close()

    def input_file(self, rows, name="e.jsonl"):
        return contract.write_jsonl(rows, self.folder / name)


class RosterOwnsThePerson(Base):
    def test_roster_writes_the_person_and_refuses_whoever_is_outside(self):
        r = self.run_job(roster=Roster(person(A)), input_path=self.input_file(consolidated_a_and_b()))
        self.assertEqual(self.query("SELECT person_id, roster_origin, observed_since, team_id FROM person"),
                         [(PA, "installation", "2026-10-01", "time-1")])
        self.assertEqual({p for (p,) in self.query("SELECT DISTINCT person_id FROM judged_conversation")}, {PA})
        self.assertEqual({t for (t,) in self.query("SELECT DISTINCT team_id_at_time FROM judged_conversation")},
                         {"time-1"})
        reasons = r["sources"]["input"]["reasons"]
        self.assertGreater(reasons["not_in_roster"], 0)
        self.assertNotIn(PB, json.dumps(r))
        self.assertEqual(r["roster"]["in_scope"], 1)

    def test_unreadable_roster_lets_nothing_in(self):
        class Broken(roster_mod.Roster):
            def read(self):
                raise roster_mod.RosterRejected(f"{A} sem time")

        r = self.run_job(roster=Broken(), input_path=self.input_file(consolidated_a_and_b()), sources=[Source([])])
        self.assertEqual(r["failures"]["roster"], "RosterRejected")
        self.assertNotIn("input", r["sources"])
        self.assertNotIn("collection", r)
        self.assertEqual(self.query("SELECT COUNT(*) FROM judged_conversation"), [(0,)])
        self.assertNotIn(A, json.dumps(r))

    def test_no_salt_in_the_environment_fails_closed(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            r = job.run(self.destination(), as_of=AS_OF, loaded_at=NOW, roster=Roster(person(A)),
                        input_path=self.input_file(consolidated_a_and_b()))
        self.assertEqual(r["failures"]["roster"], "RosterRejected")
        self.assertEqual(self.query("SELECT COUNT(*) FROM person"), [(0,)])


class Collection(Base):
    def test_only_conversations_closed_24_hours_ago_and_the_mark_moves(self):
        f = Source([session(1, A), session(2, A, end="2026-11-29T20:00:00Z"), session(3, B)])
        r = self.run_job(roster=Roster(person(A)), sources=[f])
        summary = r["collection"]["sources"]["collection:duble"]
        self.assertEqual((summary["open"], r["collection"]["to_judge"]), (1, 1))
        self.assertEqual(self.destination().last_mark("collection:duble"), "2026-11-29T09:00:00Z")
        files = sorted(p.relative_to(self.restricted).as_posix() for p in self.restricted.rglob("*.jsonl"))
        self.assertEqual(files, [f"conversations/2026-11-30/{PA}/{contract.conversation_id('sessao-1', SALT)}.jsonl"])
        content = (self.restricted / files[0]).read_bytes()
        self.assertNotIn(b"\r\n", content)
        self.assertNotIn(A.encode(), content)
        # no row per run; the usage goes to the month's total, in the restricted storage
        self.assertEqual(self.query("SELECT COUNT(*) FROM load_cost"), [(0,)])
        self.assertEqual(r["cost"]["accumulated_in"], "2026-11-01")

    def test_conversation_already_judged_with_the_same_versions_does_not_come_back(self):
        cid = contract.conversation_id("sessao-1", SALT)
        data, _ = tp.load_rows(synthetic.generate(5, 1), NOW, catalog.load(None), "x")
        row = dict(data["judged_conversation"][0], conversation_id=cid, person_id=PA, judge_version=job.JUDGE_VERSION)
        self.destination().prepare()
        self.destination().write("x", "m", NOW, {"judged_conversation": [row]}, [])
        r = self.run_job(roster=Roster(person(A)), sources=[Source([session(1, A)])])
        self.assertEqual((r["collection"]["sources"]["collection:duble"]["already_judged"], r["collection"]["to_judge"]), (1, 0))
        r = self.run_job(roster=Roster(person(A)), sources=[Source([session(1, A)])], rejudge=True)
        self.assertEqual(r["collection"]["to_judge"], 1)

    def test_rejudge_takes_collection_back_to_the_whole_window(self):
        # without rejudge, collection starts at the mark; with it, at the start of the whole window
        class Recording(Source):
            def list_sessions(self, window, identities):
                self.windows.append(window["start"])
                return super().list_sessions(window, identities)
        self.destination().prepare()
        self.destination().write("collection:duble", "2026-11-29T09:00:00Z", NOW, {}, [])
        normal = Recording([session(1, A)])
        normal.windows = []
        self.run_job(roster=Roster(person(A)), sources=[normal])
        self.assertEqual(normal.windows, ["2026-11-29T09:00:00Z"])
        again = Recording([session(1, A)])
        again.windows = []
        self.run_job(roster=Roster(person(A)), sources=[again], rejudge=True)
        self.assertEqual(again.windows, ["2026-10-30T09:00:00Z"])  # 30 days before the closed ones

    def test_failing_source_does_not_move_and_does_not_show_the_message(self):
        class Other(Source):
            NAME = "outra"
        broken = Source([session(1, A)], error=RuntimeError(f"timeout ao ler {A} na sessao-1"))
        r = self.run_job(roster=Roster(person(A)), sources=[broken, Other([session(2, A)])])
        failure = r["collection"]["sources"]["collection:duble"]
        self.assertEqual(failure, {"failure": "RuntimeError", "detail": job.SOURCE_FAILURE})
        self.assertEqual(r["source_failures"], ["collection:duble"])
        self.assertNotIn(A, json.dumps(r, ensure_ascii=False))
        self.assertNotIn("sessao-1", json.dumps(r, ensure_ascii=False))
        self.assertIsNone(self.destination().last_mark("collection:duble"))
        self.assertEqual(self.destination().last_mark("collection:outra"), "2026-11-29T09:00:00Z")
        self.assertEqual(r["collection"]["to_judge"], 1)

    def test_without_roster_collection_does_not_run(self):
        r = self.run_job(sources=[Source([session(1, A)])])
        self.assertIn("collection", r["failures"])
        self.assertFalse(self.restricted.exists())


FIVE_PEOPLE = [f"pessoa-{i}@exemplo.invalid" for i in range(5)]
PRICES = {"schema": "prices/1", "version": 2, "valid_from": "2026-11-01", "origem": "api", "currency": "USD",
          "exchange_rate_brl": 5.0, "models": {"modelo-a": {"input": 3, "output": 15, "cache_read": 0.3,
                                                            "cache_write_5m": 3.75, "cache_write_1h": 6}}}
USAGE = [{"dimension": "d1", "model": "modelo-a", "calls": 5, "input_tokens": 1_000_000, "output_tokens": 0,
          "cache_read_tokens": 0, "cache_write_5m_tokens": 0, "cache_write_1h_tokens": 0}]


class Cost(Base):
    """No row per run (D106); the month goes out closed, with the minimum group (3 people by default), and freezes."""

    def run_five(self, **k):
        f = Source([session(i, p) for i, p in enumerate(FIVE_PEOPLE)])
        return self.run_job(roster=Roster(*(person(p) for p in FIVE_PEOPLE)), sources=[f], **k)

    def rows(self, where="1 = 1"):
        cols = "month, stage, usage_origin, people, conversations, model, input_tokens, cost_usd"
        return self.query(f"SELECT {cols} FROM load_cost WHERE {where} ORDER BY stage, usage_origin")

    def test_run_writes_no_row_only_adds_to_the_month(self):
        r = self.run_five()
        self.assertEqual(self.rows(), [])
        self.assertEqual(r["cost"]["accumulated_in"], "2026-11-01")
        self.run_job(loaded_at="2026-12-08T09:00:00Z")
        self.assertEqual(self.rows(), [("2026-11-01", "collection", "count", "3-9", 5, "none", None, None),
                                       ("2026-11-01", "judge", "no_usage", "3-9", None, "unknown", None, None)])

    def test_a_raised_minimum_group_hides_the_month(self):
        self.run_five()
        self.run_job(loaded_at="2026-12-08T09:00:00Z", config={"min_group_size": 6})
        self.assertEqual(self.rows(), [("2026-11-01", "collection", "count", "<6", None, "none", None, None),
                                       ("2026-11-01", "judge", "no_usage", "<6", None, "unknown", None, None)])

    def test_no_combination_of_rows_gives_back_the_held_run(self):
        """The attack: many big runs and one run of a single person in the same month. Only the total goes out."""
        import run_cost
        usage = [{"dimension": "d1", "model": "modelo-a", "input_tokens": 70_000}]
        for day in range(1, 21):
            run_cost.accumulate(self.restricted, f"2026-11-{day:02d}T09:00:00Z", [f"g{i}" for i in range(6)],
                                {"conversations": 6}, usage)
        run_cost.accumulate(self.restricted, "2026-11-25T09:00:00Z", ["sozinha"], {"conversations": 1}, usage)
        self.run_job(loaded_at="2026-12-08T09:00:00Z")
        rows = self.query("SELECT loaded_at, stage, conversations, input_tokens FROM load_cost "
                          "ORDER BY stage")
        self.assertEqual(rows, [("2026-12-08T09:00:00Z", "collection", 121, None),
                                ("2026-12-08T09:00:00Z", "judge", None, 21 * 70_000)])

    def test_month_with_fewer_than_k_people_suppresses_everything_including_the_count(self):
        import run_cost
        run_cost.accumulate(self.restricted, "2026-11-10T09:00:00Z", ["p1", "p2"], {"conversations": 3},
                            [{"dimension": "d1", "model": "modelo-a", "input_tokens": 100}])
        self.run_job(loaded_at="2026-12-08T09:00:00Z")
        self.assertEqual(self.rows(), [("2026-11-01", "collection", "count", "<3", None, "none", None, None),
                                       ("2026-11-01", "judge", "model", "<3", None, "modelo-a", None, None)])

    def test_without_restricted_storage_there_is_no_cost(self):
        f = Source([session(i, p) for i, p in enumerate(FIVE_PEOPLE)])
        r = job.run(self.destination(), as_of=AS_OF, salt=SALT, loaded_at=NOW, restricted=None,
                    roster=Roster(*(person(p) for p in FIVE_PEOPLE)), sources=[f])
        self.assertTrue(r["cost"]["no_restricted"])
        self.assertEqual(self.rows(), [])

    def test_month_goes_out_closed_once_and_without_who(self):
        from monitoring import cost
        prices = cost.check_prices(PRICES)
        self.run_five(model_usage=USAGE, prices=prices)
        self.run_job(loaded_at="2026-12-07T09:00:00Z", prices=prices)  # before the grace period: the month stays
        self.assertEqual(self.rows(), [])
        self.run_job(loaded_at="2026-12-08T09:00:00Z", prices=prices)
        month = self.rows()
        self.assertEqual([m[1:] for m in month], [("collection", "count", "3-9", 5, "none", None, None),
                                                  ("judge", "model", "3-9", None, "modelo-a", 1_000_000, 3.0)])
        self.run_job(loaded_at="2026-12-09T09:00:00Z", prices=prices)  # frozen: it does not go out again
        self.assertEqual(self.rows(), month)
        kept = (self.restricted / "cost" / "2026-11.json").read_bytes().decode("utf-8")
        self.assertNotIn(contract.person_id(FIVE_PEOPLE[0], SALT), kept)
        # a run that falls in an already published month goes to the next one, marked
        self.run_five(loaded_at="2026-11-30T10:00:00Z", rejudge=True)
        self.assertEqual(json.loads((self.restricted / "cost" / "2026-12.json").read_bytes())["late"], True)

    def test_erasure_removes_the_person_from_the_open_total(self):
        import run_cost
        self.run_five()
        pid = contract.person_id(FIVE_PEOPLE[0], SALT)
        self.assertEqual(run_cost.remove_people(self.restricted, {pid}), 1)
        self.assertNotIn(pid, (self.restricted / "cost" / "2026-11.json").read_bytes().decode("utf-8"))

    def test_no_cost_per_person_conversation_or_day(self):
        columns = {c for c, _ in tp.TABLES["load_cost"][0]}
        self.assertFalse(columns & {"person_id", "conversation_id", "team_id", "team_id_at_time", "day", "dimension",
                                    "period"})
        judged = {c for c, _ in tp.TABLES["judged_conversation"][0]}
        self.assertFalse({c for c in judged if "tokens" in c or "cost" in c})
        for t, (cols, _) in tp.TABLES.items():
            if t != "load_cost":
                self.assertFalse({c for c, _ in cols if "cost" in c}, t)

    def test_every_table_with_person_id_is_erasable(self):
        with_person = {t for t, (cols, _) in tp.TABLES.items() if "person_id" in {c for c, _ in cols}}
        self.assertEqual(with_person, set(tp.ERASABLE))


class CapAndBudget(Base):
    def test_cap_per_person_and_budget_by_id_order(self):
        cs = [{"person_id": p, "conversation_id": f"{p}-{i}"} for p in ("p1", "p2") for i in range(3)]
        kept, cap, budget = job.apply_cap(list(reversed(cs)), 2, None)
        self.assertEqual([c["conversation_id"] for c in kept], ["p1-0", "p1-1", "p2-0", "p2-1"])
        self.assertEqual((cap, budget), (2, 0))
        kept, cap, budget = job.apply_cap(cs, 2, 3)
        self.assertEqual(([c["conversation_id"] for c in kept], cap, budget), (["p1-0", "p1-1", "p2-0"], 2, 1))

    def test_job_counts_what_was_left_out(self):
        f = Source([session(i, A) for i in range(4)] + [session(9, B)])
        r = self.run_job(roster=Roster(person(A), person(B, team_id="time-2")), sources=[f],
                         config={"cap_per_person": 2, "conversation_budget": 2})
        self.assertEqual((r["collection"]["to_judge"], r["collection"]["over_cap"], r["collection"]["over_budget"]),
                         (2, 2, 1))
        # two people; the counts go only to the month's total, and go out when it closes (suppressed, < 3)
        self.assertEqual(self.query("SELECT COUNT(*) FROM load_cost"), [(0,)])
        self.run_job(loaded_at="2026-12-08T09:00:00Z")
        self.assertEqual(self.query("SELECT month, people, conversations, excluded_by_cap FROM "
                                    "load_cost WHERE usage_origin = 'count'"),
                         [("2026-11-01", "<3", None, None)])

    def test_bad_configuration_fails_before_writing(self):
        for wrong in ({"cap_per_person": 0}, {"conversation_budget": -1}, {"retention": {"conversations_days": 0}}):
            with self.subTest(wrong), self.assertRaises(ValueError):
                self.run_job(config=wrong)
        self.assertFalse(self.db_file.exists())


class Erasure(Base):
    def files_in_restricted(self, person_id):
        for part, name in (("conversations", "c.jsonl"), ("queries", "a.json")):
            folder = self.restricted / part / "2026-11-29" / person_id
            folder.mkdir(parents=True)
            (folder / name).write_bytes(b"{}\n")

    def test_erasure_removes_everything_and_the_person_does_not_come_back_through_the_input(self):
        input_path = self.input_file(consolidated_a_and_b())
        self.run_job(input_path=input_path)  # without a roster: both enter
        self.assertEqual(len(self.query("SELECT * FROM judged_conversation WHERE person_id = ?", (PB,))) > 0, True)
        self.files_in_restricted(PA)
        self.files_in_restricted(PB)
        request = Roster(person(A), person(B, erase="2026-11-29"))
        for i, (when, reread) in enumerate((("2026-12-01T09:00:00Z", False), ("2026-12-02T09:00:00Z", True))):
            r = self.run_job(roster=request, input_path=input_path, loaded_at=when, reread=reread)
            for t in tp.INDIVIDUAL:
                self.assertEqual(self.query(f"SELECT COUNT(*) FROM {t} WHERE person_id = ?", (PB,)), [(0,)], t)
            self.assertEqual(r["roster"]["erase_requests_done"], 1 - i)
        left = sorted(p.relative_to(self.restricted).as_posix() for p in self.restricted.rglob("*") if p.is_file()
                      and not p.relative_to(self.restricted).as_posix().startswith("audit/"))
        # the audit samples keep no item of the erased person: every item left is a row still in the tables (A's)
        rows = self.destination().individual_tables()["person_behavior_observation"]
        self.assertTrue(rows)
        self.assertFalse([o for o in rows if o["person_id"] == PB])
        samples = sorted(self.restricted.glob("audit/*/sample.json"))
        self.assertTrue(samples)
        removed = []
        for s in samples:
            month = s.parent.name
            present = {audit.item_id(month, o) for o in rows}
            doc = json.loads(s.read_bytes().decode("utf-8"))
            removed += doc["removed"]
            self.assertLessEqual({i["item"] for i in doc["items"]}, present)
        self.assertTrue(removed)  # B's items were in a sample and went
        # the discovery list keeps only the conversations that already had their turn and are still in the restricted
        # storage, without a person; `c` was not judged and has no signal, so it stays a candidate (the list is empty)
        self.assertEqual(left, [f"conversations/2026-11-29/{PA}/c.jsonl", "discovery/seen.txt",
                                f"queries/2026-11-29/{PA}/a.json"])
        self.assertEqual((self.restricted / "discovery" / "seen.txt").read_bytes(), b"")
        log = self.query("SELECT requested_on, executed_at, purge_by FROM deletion_log")
        self.assertEqual(log, [("2026-11-29", "2026-12-01T09:00:00Z", "2026-12-01T09:00:00Z")])
        self.assertNotEqual(self.query("SELECT COUNT(*) FROM judged_conversation WHERE person_id = ?", (PA,)), [(0,)])


class WithHistory(sqlite.Adapter):
    """The SQLite stub pretending to be a platform with 168 h of history: records each purge."""
    keeps_history = True
    history_retention_hours = 168

    def __init__(self, config, purges):
        super().__init__(config)
        self.purges = purges

    def clear_history(self, tables):
        self.purges.append(list(tables))


class Purge(Base):
    """The purge follows the erasure log, not the roster; confirmation only after the retention period."""

    def setUp(self):
        super().setUp()
        self.purges = []

    def destination(self):
        return WithHistory({"file": self.db_file, "free_text": "no"}, self.purges)

    def erase_b(self):
        self.run_job(input_path=self.input_file(consolidated_a_and_b()))
        request = Roster(person(A), person(B, erase="2026-11-29"))
        r = self.run_job(roster=request, loaded_at="2026-12-01T09:00:00Z")
        self.assertEqual(r["roster"]["erase_requests_done"], 1)
        (until, confirmed), = self.query("SELECT purge_by, purge_confirmed_at FROM "
                                         "deletion_log")
        self.assertEqual((until, confirmed), ("2026-12-09T09:00:00Z", None))
        self.assertEqual(r["purge"], {"pending": 1, "confirmed": 0, "retention_hours": 168})
        return len(self.from_the_log())

    def from_the_log(self):
        """The purges that follow the erasure log (with an individual table); the derived tables' purge is every run's."""
        return [l for l in self.purges if set(l) & set(tp.INDIVIDUAL)]

    def test_person_removed_from_the_roster_is_still_purged_until_confirmation(self):
        before = self.erase_b()
        without_b = Roster(person(A))  # the admin took the person out of the roster
        r = self.run_job(roster=without_b, loaded_at="2026-12-05T09:00:00Z")
        self.assertEqual(r["purge"]["pending"], 1)
        self.assertEqual(len(self.from_the_log()), before + 1)
        r = self.run_job(roster=without_b, loaded_at="2026-12-08T09:00:00Z")  # 168 h after the erasure
        self.assertEqual(r["purge"]["confirmed"], 1)
        self.assertEqual(self.query("SELECT purge_confirmed_at FROM deletion_log"),
                         [("2026-12-08T09:00:00Z",)])
        after = len(self.from_the_log())
        r = self.run_job(roster=without_b, loaded_at="2026-12-09T09:00:00Z")
        self.assertEqual((r["purge"], len(self.from_the_log())), ({"pending": 0, "confirmed": 0}, after))

    def test_erasure_purges_the_derived_tables_history_and_so_does_every_run(self):
        """The discovery and the aggregates with a month have no `person_id`, but their count included the person.
        Erasure puts them in the log and in the purge; and every run purges their history, so the version from before
        each publication disappears with the retention."""
        self.erase_b()
        (affected,), = self.query("SELECT affected_tables FROM deletion_log")
        for t in tp.PERSON_DERIVED:
            self.assertIn(t, affected.split(","))
        # the erasure's own purge already takes the derived tables
        self.assertTrue(any(set(tp.INDIVIDUAL) & set(l) and set(tp.PERSON_DERIVED) <= set(l)
                            for l in self.purges))
        # the run after confirmation, with no pending request, still purges the derived tables
        self.run_job(loaded_at="2027-01-02T09:00:00Z")
        n = len(self.purges)
        r = self.run_job(loaded_at="2027-01-03T09:00:00Z")
        self.assertEqual(r["purge"], {"pending": 0, "confirmed": 0})
        self.assertEqual(self.purges[n:], [list(tp.PERSON_DERIVED)])
        self.assertEqual(r["derived_history"], len(tp.PERSON_DERIVED))

    def test_paused_load_confirms_when_it_comes_back(self):
        self.erase_b()
        # the load stopped for a month: the confirmation is the first purge after it comes back, not the estimate
        r = self.run_job(loaded_at="2027-01-02T09:00:00Z")
        self.assertEqual(r["purge"]["confirmed"], 1)
        self.assertEqual(self.query("SELECT purge_by, purge_confirmed_at FROM deletion_log"),
                         [("2026-12-09T09:00:00Z", "2027-01-02T09:00:00Z")])

    def without_the_mark(self):
        """Pretends a run that fell between the log and the end of the DELETEs: the log is left without
        `rows_deleted_at`."""
        c = sqlite3.connect(str(self.db_file))
        try:
            c.execute("UPDATE deletion_log SET rows_deleted_at = NULL")
            c.commit()
        finally:
            c.close()

    def test_erasure_marks_the_deleted_rows(self):
        self.erase_b()
        self.assertEqual(self.query("SELECT rows_deleted_at FROM deletion_log"),
                         [("2026-12-01T09:00:00Z",)])

    def test_outside_the_roster_without_the_mark_does_not_confirm_and_fails(self):
        """Without `rows_deleted_at` and outside the roster, the proof does not go out, and the job ends failed."""
        self.erase_b()
        self.without_the_mark()
        without_b = Roster(person(A))
        for when in ("2026-12-08T09:00:00Z", "2027-01-02T09:00:00Z"):
            r = self.run_job(roster=without_b, loaded_at=when)
            self.assertEqual(r["purge"]["confirmed"], 0)
            self.assertEqual(r["purge"][tp.INCOMPLETE_DELETION], 1)
            self.assertIn(tp.INCOMPLETE_DELETION, r["failure"])
        self.assertEqual(self.query("SELECT purge_confirmed_at FROM deletion_log"), [(None,)])

    def test_with_the_request_in_the_roster_the_next_run_finishes(self):
        self.erase_b()
        self.without_the_mark()
        request = Roster(person(A), person(B, erase="2026-11-29"))
        r = self.run_job(roster=request, loaded_at="2026-12-02T09:00:00Z")
        self.assertNotIn(tp.INCOMPLETE_DELETION, r["purge"])
        self.assertNotIn("failure", r)
        self.assertEqual(self.query("SELECT rows_deleted_at FROM deletion_log"),
                         [("2026-12-02T09:00:00Z",)])
        # the retention counts from the mark, not from the log
        self.assertEqual(self.run_job(roster=request, loaded_at="2026-12-08T09:00:00Z")["purge"]["confirmed"], 0)
        self.assertEqual(self.run_job(roster=request, loaded_at="2026-12-09T09:00:00Z")["purge"]["confirmed"], 1)

    def test_unreadable_roster_does_not_count_as_incomplete(self):
        self.erase_b()
        self.without_the_mark()

        class Broken(roster_mod.Roster):
            def read(self):
                raise OSError("sem acesso")
        r = self.run_job(roster=Broken(), loaded_at="2026-12-08T09:00:00Z")
        self.assertNotIn(tp.INCOMPLETE_DELETION, r["purge"])
        self.assertEqual(r["purge"]["confirmed"], 0)

    def test_request_id_is_the_same_for_the_same_request(self):
        self.assertEqual(job.request_id(PB, "2026-11-29", SALT), job.request_id(PB, "2026-11-29", SALT))
        self.assertNotEqual(job.request_id(PB, "2026-11-29", SALT), job.request_id(PB, "2026-11-30", SALT))
        self.assertNotEqual(job.request_id(PB, "2026-11-29", SALT), job.request_id(PB, "2026-11-29", b"outro-sal"))
        self.assertRegex(job.request_id(PB, "2026-11-29", SALT), r"^[0-9a-f]{32}$")
        self.erase_b()
        (logged,), = self.query("SELECT request_id FROM deletion_log")
        self.assertEqual(logged, job.request_id(PB, "2026-11-29", SALT))


class Aggregates(Base):
    def test_both_months_recomputed_from_the_table_without_who_left_the_roster(self):
        """Whoever is not in `person` (left the roster or asked to be erased) leaves the count, even with rows that have
        not yet left the other individual tables."""
        rows = synthetic.generate(7, 40)
        r = self.run_job(input_path=self.input_file(rows))
        self.assertEqual(r["aggregates"]["months"], ["2026-09-30", "2026-10-31", "2026-11-30"])
        months = {m for (m,) in self.query("SELECT DISTINCT month FROM company_coverage")}
        self.assertEqual(months, {"2026-09-30", "2026-10-31", "2026-11-30"})
        ind = self.destination().individual_tables()
        cat = catalog.load(None)
        one = ind["person"][0]["person_id"]
        not_in_roster = {**ind, "person": [p for p in ind["person"] if p["person_id"] != one]}
        without_her = roster_mod.without_people(ind, [one])
        self.assertEqual(aggregates.compute(not_in_roster, cat, "2026-11", NOW),
                         aggregates.compute(without_her, cat, "2026-11", NOW))
        self.assertNotEqual(aggregates.compute(ind, cat, "2026-11", NOW)["company_coverage"],
                            aggregates.compute(without_her, cat, "2026-11", NOW)["company_coverage"])

    def test_every_month_with_a_conversation_and_every_published_one(self):
        """Each load recomputes every month that has a judged conversation, plus the months the company tables already
        have (a month whose conversations left comes out without them)."""
        conversations = [{"day": d} for d in ("2026-11-03", "2026-09-30", "2026-11-28", "2026-07-01")]
        self.assertEqual(job.months_to_publish({"judged_conversation": conversations}, []),
                         ["2026-07-31", "2026-09-30", "2026-11-30"])
        self.assertEqual(job.months_to_publish({"judged_conversation": conversations}, ["2026-08-31", "2026-11-30"]),
                         ["2026-07-31", "2026-08-31", "2026-09-30", "2026-11-30"])
        self.assertEqual(job.months_to_publish({}, ["2026-10-31"]), ["2026-10-31"])
        self.assertEqual(job.months_to_publish({}, []), [])

    def test_erasure_is_reflected_at_the_same_load(self):
        """Every load recomputes every month: the load that erases the person publishes the company tables without
        her, and two loads over the same tables give the same rows."""
        self.run_job(input_path=self.input_file(consolidated_a_and_b()))
        sql = ("SELECT group_type, group_code, month, people_in_roster, people_observed, judged_coverage, suppressed "
               "FROM company_coverage ORDER BY month, group_type, group_code")
        published = sorted({m for (_, _, m, *_) in self.query(sql)})
        self.assertTrue(published)
        request = Roster(person(A), person(B, erase="2026-11-29"))
        r = self.run_job(roster=request, loaded_at="2026-12-01T09:00:00Z")
        self.assertEqual(r["roster"]["erase_requests_done"], 1)
        self.assertEqual(self.query("SELECT COUNT(*) FROM judged_conversation WHERE person_id = ?", (PB,)), [(0,)])
        self.assertEqual(r["aggregates"]["months"], published)
        ind = self.destination().individual_tables()
        self.assertNotIn(PB, {p["person_id"] for p in ind["person"]})
        after = self.query(sql)
        r = self.run_job(roster=request, loaded_at="2026-12-02T09:00:00Z")
        self.assertEqual(r["aggregates"]["months"], published)
        self.assertEqual(self.query(sql), after)

    def test_freeze_configuration(self):
        self.assertEqual(job._config(None)["month_freeze_days"], 7)
        self.assertEqual(job._config({"month_freeze_days": 0})["month_freeze_days"], 0)
        for wrong in (-1, True, "7", 1.5, None):
            with self.subTest(wrong), self.assertRaises(ValueError):
                job._config({"month_freeze_days": wrong})

    def test_aggregate_configuration(self):
        """`aggregate_window_days` (90 by default, an integer from 1 up) and `min_group_size` (3 by default; it may be
        raised, never lowered)."""
        c = job._config(None)
        self.assertEqual((c["aggregate_window_days"], c["min_group_size"]), (90, 3))
        c = job._config({"aggregate_window_days": 30, "min_group_size": 5})
        self.assertEqual((c["aggregate_window_days"], c["min_group_size"]), (30, 5))
        for wrong in ({"aggregate_window_days": 0}, {"aggregate_window_days": "90"}, {"aggregate_window_days": True},
                      {"min_group_size": 2}, {"min_group_size": 3.0}, {"min_group_size": None}):
            with self.subTest(wrong), self.assertRaises(ValueError):
                job._config(wrong)

    def test_the_window_and_the_group_reach_the_tables(self):
        self.run_job(input_path=self.input_file(synthetic.generate(7, 40)),
                     config={"aggregate_window_days": 30, "min_group_size": 4})
        starts = {(m, s) for (m, s) in self.query("SELECT DISTINCT month, window_start FROM company_coverage")}
        self.assertIn(("2026-11-30", "2026-10-31"), starts)
        bands = {b for (b,) in self.query("SELECT people_observed FROM company_coverage") if b}
        self.assertFalse(bands & {"<3", "3-9"})


class Retention(Base):
    def test_date_comes_from_the_folder_name(self):
        for part, day in (("conversations", "2026-10-30"), ("conversations", "2026-10-31"), ("queries", "2026-11-22"),
                          ("queries", "2026-11-23"), ("conversations", "nao-e-dia")):
            (self.restricted / part / day).mkdir(parents=True)
        deleted = job.apply_retention(self.restricted, AS_OF, {"conversations_days": 30, "queries_days": 7})
        self.assertEqual(deleted, {"discovery_runs": 0, "conversations": 1, "queries": 1, "judgments": 0})
        left = sorted(p.relative_to(self.restricted).as_posix() for p in self.restricted.glob("*/*"))
        self.assertEqual(left, ["conversations/2026-10-31", "conversations/nao-e-dia", "queries/2026-11-23"])

    def test_judge_folder_has_the_conversations_period_and_leaves_on_erasure(self):
        """`judgments/<day>/<person_id>/` (the manual mode's dossier and finding)."""
        for day, pid in (("2026-10-30", PA), ("2026-10-31", PA), ("2026-10-31", PB)):
            p = self.restricted / "judgments" / day / pid
            p.mkdir(parents=True)
            (p / "achado.json").write_bytes(b"{}")
        deleted = job.apply_retention(self.restricted, AS_OF, {"conversations_days": 30, "queries_days": 7})
        self.assertEqual(deleted["judgments"], 1)
        self.assertEqual(job.erase_from_restricted(self.restricted, {PB}), 1)
        left = sorted(p.relative_to(self.restricted).as_posix() for p in self.restricted.rglob("*.json"))
        self.assertEqual(left, [f"judgments/2026-10-31/{PA}/achado.json"])

    def test_job_applies_retention(self):
        (self.restricted / "conversations" / "2026-01-01").mkdir(parents=True)
        r = self.run_job(synthetic_spec="1:1")
        self.assertEqual(r["retention"], {"discovery_runs": 0, "conversations": 1, "queries": 0,
                                          "judgments": 0})


class EarlierFolderNames(Base):
    """A restricted storage with a folder or file under an earlier name: the job stops before any write, with a fixed
    message naming each one to rename, and renames nothing."""

    EVERY = ("the restricted storage has folders or files under names this job does not read; nothing was written. "
             "Rename each one, in this order (in every folder the placeholder stands for), and run the job again: "
             "descoberta/rodadas/<day>/pedidos -> requests; descoberta/rodadas/<day>/respostas -> responses; "
             "descoberta/vistas.txt -> seen.txt; descoberta/rodadas -> runs; "
             "descoberta/candidatos -> candidates; conversas -> conversations; julgamentos -> judgments; "
             "consultas -> queries; custo -> cost; descoberta -> discovery.")

    def write(self, relative, content=b"{}\n"):
        p = self.restricted / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)

    def tree(self):
        return {p.relative_to(self.restricted).as_posix(): (p.read_bytes() if p.is_file() else None)
                for p in self.restricted.rglob("*")}

    def test_every_earlier_folder_stops_the_load_before_any_write(self):
        self.write(f"conversas/2026-11-29/{PA}/c.jsonl")
        self.write(f"julgamentos/2026-11-29/{PA}/achado.json")
        self.write(f"consultas/2026-11-29/{PA}/a.json")
        self.write("custo/2026-11.json")
        self.write("descoberta/vistas.txt", b"c\n")
        self.write("descoberta/rodadas/2026-11-20/pedidos/observer/c.md", b"texto mascarado\n")
        self.write("descoberta/rodadas/2026-11-20/respostas/observer/c.json")
        self.write("descoberta/candidatos/g-1/BEHAVIOR.md", b"rascunho\n")
        before = self.tree()
        with self.assertRaises(job.layout.LayoutError) as e:
            self.run_job(roster=Roster(person(A)), sources=[Source([session(1, A)])],
                         input_path=self.input_file(consolidated_a_and_b()))
        self.assertEqual(str(e.exception), self.EVERY)
        self.assertEqual(self.tree(), before)  # nothing renamed, nothing written
        self.assertFalse(self.db_file.exists())  # not even the tables were prepared
        for value in (PA, "2026-11-20", "2026-11-29", "texto", "rascunho", "g-1"):
            self.assertNotIn(value, str(e.exception))

    def test_each_earlier_folder_alone_is_named(self):
        cases = {"conversas": "conversas -> conversations", "julgamentos": "julgamentos -> judgments",
                 "consultas": "consultas -> queries", "custo": "custo -> cost", "descoberta": "descoberta -> discovery",
                 "discovery/rodadas": "discovery/rodadas -> runs",
                 "discovery/candidatos": "discovery/candidatos -> candidates",
                 "discovery/runs/2026-11-20/pedidos": "discovery/runs/<day>/pedidos -> requests",
                 "discovery/runs/2026-11-20/respostas": "discovery/runs/<day>/respostas -> responses"}
        for folder, pair in cases.items():
            with self.subTest(folder=folder):
                shutil.rmtree(self.restricted, ignore_errors=True)
                (self.restricted / folder).mkdir(parents=True)
                before = self.tree()
                with self.assertRaises(job.layout.LayoutError) as e:
                    self.run_job(synthetic_spec="1:1")
                self.assertEqual(str(e.exception), job.layout.MESSAGE + pair + ".")
                self.assertEqual(self.tree(), before)
                self.assertFalse(self.db_file.exists())

    def test_each_earlier_file_alone_is_named(self):
        P = f"judgments/2026-11-29/{PA}/{'c' * 64}"
        p = "judgments/<day>/<person_id>/<conversation_id>"
        cases = {
            "discovery/estado.json": "discovery/estado.json -> state.json",
            "discovery/vistas.txt": "discovery/vistas.txt -> seen.txt",
            "discovery/ultimo_dia.txt": "discovery/ultimo_dia.txt -> last_day.txt",
            "discovery/runs/2026-11-20/amostra.json": "discovery/runs/<day>/amostra.json -> sample.json",
            "discovery/runs/2026-11-20/pedidos-observer.txt":
                "discovery/runs/<day>/pedidos-observer.txt -> requests-observer.txt",
            "discovery/runs/2026-11-20/pedidos-merge.txt": "discovery/runs/<day>/pedidos-merge.txt -> requests-merge.txt",
            "discovery/runs/2026-11-20/candidatos.json": "discovery/runs/<day>/candidatos.json -> candidates.json",
            "discovery/runs/2026-11-20/contagens.json": "discovery/runs/<day>/contagens.json -> counts.json",
            "discovery/runs/2026-11-20/juntar.json": "discovery/runs/<day>/juntar.json -> merge.json",
            "discovery/runs/2026-11-20/de-novo.json": "discovery/runs/<day>/de-novo.json -> asked_again.json",
            "discovery/runs/2026-11-20/versao_descoberta.txt":
                "discovery/runs/<day>/versao_descoberta.txt -> discovery_version.txt",
            f"{P}/contexto.json": f"{p}/contexto.json -> context.json",
            f"{P}/eventos.jsonl": f"{p}/eventos.jsonl -> events.jsonl",
            f"{P}/eventos-resto.jsonl": f"{p}/eventos-resto.jsonl -> events-rest.jsonl",
            f"{P}/eventos-trechos.jsonl": f"{p}/eventos-trechos.jsonl -> events-excerpts.jsonl",
            f"{P}/eventos-trechos-resto.jsonl": f"{p}/eventos-trechos-resto.jsonl -> events-excerpts-rest.jsonl",
            f"{P}/codigo-eventos.jsonl": f"{p}/codigo-eventos.jsonl -> code-events.jsonl",
            f"{P}/volta.json": f"{p}/volta.json -> retry.json",
            f"{P}/resultado.json": f"{p}/resultado.json -> result.json",
            f"{P}/nao_terminou.txt": f"{p}/nao_terminou.txt -> unfinished.txt",
            f"{P}/verify/dossie.json": f"{p}/<dimension>/dossie.json -> dossier.json",
            f"{P}/all/julgamento.json": f"{p}/<dimension>/julgamento.json -> judgment.json",
            f"{P}/own/second/dossie.json": f"{p}/<dimension>/second/dossie.json -> dossier.json",
            f"{P}/own/second/julgamento.json": f"{p}/<dimension>/second/julgamento.json -> judgment.json",
        }
        for file, pair in cases.items():
            with self.subTest(file=file):
                shutil.rmtree(self.restricted, ignore_errors=True)
                self.write(file, b"conteudo-mascarado\n")
                before = self.tree()
                with self.assertRaises(job.layout.LayoutError) as e:
                    self.run_job(synthetic_spec="1:1")
                self.assertEqual(str(e.exception), job.layout.MESSAGE + pair + ".")
                self.assertEqual(self.tree(), before)
                self.assertFalse(self.db_file.exists())
                for value in (PA, "c" * 64, "2026-11-20", "2026-11-29", "conteudo-mascarado"):
                    self.assertNotIn(value, str(e.exception))

    def test_earlier_files_in_many_folders_are_named_once_the_deepest_first(self):
        for day, person in (("2026-11-28", PA), ("2026-11-29", "b" * 64)):
            for conversation in ("c" * 64, "d" * 64):
                base = f"julgamentos/{day}/{person}/{conversation}"
                self.write(f"{base}/eventos.jsonl")
                self.write(f"{base}/verify/dossie.json")
                self.write(f"{base}/verify/second/julgamento.json")
        self.write("discovery/runs/2026-11-20/amostra.json")
        self.write("discovery/runs/2026-11-21/amostra.json")
        self.write("discovery/estado.json")
        before = self.tree()
        with self.assertRaises(job.layout.LayoutError) as e:
            self.run_job(synthetic_spec="1:1")
        p = "julgamentos/<day>/<person_id>/<conversation_id>"
        self.assertEqual(str(e.exception), job.layout.MESSAGE + "; ".join([
            "discovery/runs/<day>/amostra.json -> sample.json", "discovery/estado.json -> state.json",
            f"{p}/<dimension>/second/julgamento.json -> judgment.json", f"{p}/<dimension>/dossie.json -> dossier.json",
            f"{p}/eventos.jsonl -> events.jsonl", "julgamentos -> judgments"]) + ".")
        self.assertEqual(self.tree(), before)

    def test_the_current_file_beside_the_earlier_one_does_not_stop(self):
        P = f"judgments/2026-11-29/{PA}/{'c' * 64}"
        for old, new in (("discovery/estado.json", "discovery/state.json"),
                         ("discovery/runs/2026-11-20/pedidos-observer.txt",
                          "discovery/runs/2026-11-20/requests-observer.txt"),
                         (f"{P}/volta.json", f"{P}/retry.json"),
                         (f"{P}/verify/dossie.json", f"{P}/verify/dossier.json")):
            self.write(old)
            self.write(new)
        self.assertEqual(job.layout.renames(self.restricted), [])

    def test_the_current_folder_beside_the_earlier_one_does_not_stop(self):
        (self.restricted / "conversas").mkdir(parents=True)
        (self.restricted / "conversations").mkdir()
        self.assertIn("retention", self.run_job(synthetic_spec="1:1"))

    def test_the_individual_query_stops_before_logging(self):
        (self.restricted / "consultas").mkdir(parents=True)
        d = mock.Mock()
        with self.assertRaises(job.layout.LayoutError):
            job.individual_query(d, {"person_id": PA, "reason": tp.QUERY_REASON, "request_ref": "contestacao-1",
                                     "tables_read": ["person"], "reader_ref": "leitor-1"},
                                 self.restricted, "2026-11-30T10:00:00Z")
        d.log_access.assert_not_called()
        d.read_individual.assert_not_called()
        self.assertEqual(sorted(p.name for p in self.restricted.iterdir()), ["consultas"])

    def test_command_line_prints_the_fixed_message(self):
        (self.restricted / "custo").mkdir(parents=True)
        err = []
        with mock.patch.object(sys, "stderr", mock.Mock(write=err.append)):
            code = job.main(["--destination", f"sqlite:{self.db_file}", "--restricted", str(self.restricted),
                             "--as-of", AS_OF])
        self.assertEqual(code, 2)
        self.assertIn(job.layout.MESSAGE + "custo -> cost.", "".join(err))
        self.assertFalse(self.db_file.exists())


class IndividualQuery(Base):
    def request(self, **replace):
        return {"person_id": PA, "reason": tp.QUERY_REASON, "request_ref": "contestacao-1",
                "tables_read": ["person", "judged_conversation"], "reader_ref": "leitor-1", **replace}

    def test_logs_before_reading_and_writes_to_restricted(self):
        self.run_job(roster=Roster(person(A)), input_path=self.input_file(consolidated_a_and_b()))
        order = []
        d = self.destination()
        log, read = d.log_access, d.read_individual
        d.log_access = lambda l: (order.append("log"), log(l))[1]
        d.read_individual = lambda p, t: (order.append("read"), read(p, t))[1]
        r = job.individual_query(d, self.request(), self.restricted, "2026-11-30T10:00:00Z")
        self.assertEqual(order, ["log", "read"])
        self.assertEqual(Path(r["file"]).relative_to(self.restricted).as_posix(),
                         f"queries/2026-11-30/{PA}/{r['access_id']}.json")
        self.assertEqual(r["rows"]["person"], 1)
        access, = self.destination().accesses(PA)
        self.assertEqual((access["tables_read"], access["reader_role"]), ("person,judged_conversation", "enablement"))

    def test_incomplete_or_extra_request_does_not_read(self):
        d = self.destination()
        d.prepare()
        no_reader = self.request()
        del no_reader["reader_ref"]
        for wrong in (no_reader, self.request(reason="curiosidade"), self.request(tables_read=[]),
                      self.request(tables_read=["individual_access_log"]),
                      self.request(tables_read=["person", "person"]), self.request(person_id="abc"),
                      self.request(extra="x"), self.request(request_ref="tem espaço"), None):
            with self.subTest(wrong), self.assertRaises(job.QueryRejected):
                job.individual_query(d, wrong, self.restricted, "2026-11-30T10:00:00Z")
        with self.assertRaises(job.QueryRejected):
            job.individual_query(d, self.request(), None, "2026-11-30T10:00:00Z")
        self.assertEqual(self.query("SELECT COUNT(*) FROM individual_access_log"), [(0,)])
        self.assertFalse(self.restricted.exists())

    def test_failed_log_means_no_read(self):
        d = self.destination()
        d.prepare()

        def failure(_l):
            raise tp.DestinationError("the access log did not go in")
        d.log_access = failure
        d.read_individual = lambda *a: self.fail("read without logging")
        with self.assertRaises(tp.DestinationError):
            job.individual_query(d, self.request(), self.restricted, "2026-11-30T10:00:00Z")


class Manual(Base):
    def test_manual_is_incremental_and_skips_the_same_folder(self):
        rows = consolidated_a_and_b()
        one = self.folder / "manual-1"
        one.mkdir()
        contract.write_jsonl(rows, one / "a.jsonl")
        r = self.run_job(roster=Roster(person(A), person(B, team_id="time-2")), manual_dir=one)
        before = self.query("SELECT COUNT(*) FROM judged_conversation")[0][0]
        self.assertGreater(before, 0)
        self.assertEqual(r["sources"]["manual"]["skipped"], False)
        # a new folder with a single conversation: nothing leaves (incremental), and the repeated one does not return
        first = next(l for l in rows if l["type"] == "conversation")
        two = self.folder / "manual-2"
        two.mkdir()
        contract.write_jsonl([first], two / "b.jsonl")
        r = self.run_job(roster=Roster(person(A), person(B, team_id="time-2")), manual_dir=two)
        self.assertEqual(self.query("SELECT COUNT(*) FROM judged_conversation")[0][0], before)
        self.assertEqual(r["sources"]["manual"]["rows"], 0)
        r = self.run_job(roster=Roster(person(A), person(B, team_id="time-2")), manual_dir=two)
        self.assertTrue(r["sources"]["manual"]["skipped"])

    def test_without_roster_manual_fails_before_reading(self):
        """Six real people in an exported folder, without a roster. A `consent_ref` a consumer may still send in the
        consolidated input is ignored and does not open the door."""
        rows = synthetic.generate(3, 6)
        for l in rows:
            if l["type"] == "conversation":
                l["consent_ref"] = "T1-2026-10-01"
        folder = self.folder / "manual"
        folder.mkdir()
        contract.write_jsonl(rows, folder / "a.jsonl")
        with mock.patch.object(job, "read_manual", side_effect=AssertionError("leu a pasta")), \
                self.assertRaises(ValueError):
            self.run_job(manual_dir=folder)
        self.assertFalse(self.db_file.exists())

    def test_who_asked_to_be_erased_does_not_come_back_through_manual(self):
        folder = self.folder / "manual"
        folder.mkdir()
        contract.write_jsonl(consolidated_a_and_b(), folder / "a.jsonl")
        request = Roster(person(A), person(B, erase="2026-11-29"))
        r = self.run_job(roster=request, manual_dir=folder)
        self.assertEqual({p for (p,) in self.query("SELECT DISTINCT person_id FROM judged_conversation")}, {PA})
        self.assertGreater(r["sources"]["manual"]["reasons"]["not_in_roster"], 0)

    def test_empty_folder_fails(self):
        empty = self.folder / "vazia"
        empty.mkdir()
        with self.assertRaises(ValueError):
            job.read_manual(empty)


if __name__ == "__main__":
    unittest.main()

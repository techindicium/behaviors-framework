"""A session the source cannot deliver (`session_retry`; `sources.interface.SessionUnavailable`), on the SQLite stub.

- it does not stop its source: the others come, the marker moves, and it waits in `session_retry`, in the same write;
- each run lists its window again and fetches only the waiting ones; it comes later, or after `session_retry_runs`
  failed runs it is rejected, with `session_unavailable` in that run's `load_rejected`; the admin asks for it again;
- a run where every fetch fails reads as the source being down: nothing counts, the marker stays;
- the marker never skips a session that was neither delivered nor rejected with a reason;
- deletion reaches the retry state; counts and type names only, never a message; with nothing failing, today's load.
Made-up data; no network, no clock."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE
sys.path.insert(0, str(PEOPLE))

import contract  # noqa: E402
import job  # noqa: E402
import people_tables as tp  # noqa: E402
import test_job as tj  # noqa: E402
import test_sources as ts  # noqa: E402
from adapters import databricks  # noqa: E402
from sources import interface, telemetry  # noqa: E402

A, B, SALT = tj.A, tj.B, tj.SALT
PA, PB = tj.PA, tj.PB
SOURCE = "collection:duble"
# one run a day; each run's closed_until is the day before at 09:00
DAYS = ["2026-11-30T09:00:00Z", "2026-12-01T09:00:00Z", "2026-12-02T09:00:00Z", "2026-12-03T09:00:00Z",
        "2026-12-04T09:00:00Z", "2026-12-05T09:00:00Z"]
CLOSED = ["2026-11-29T09:00:00Z", "2026-11-30T09:00:00Z", "2026-12-01T09:00:00Z", "2026-12-02T09:00:00Z",
          "2026-12-03T09:00:00Z", "2026-12-04T09:00:00Z"]
SECRET_LOOKING = f"HTTP 503 ao ler {A} na sessao-2"  # what an adapter message might carry; must never be stored


def cid(n) -> str:
    return contract.conversation_id(f"sessao-{n}", SALT)


def session(n, identity, end="2026-11-28T10:00:00Z"):
    start = end[:11] + "09:00:00Z"
    return {"session": f"sessao-{n}", "identity": identity, "surface": "code", "start": start, "end": end}


class Windowed(tj.Source):
    """The test-double source, listing by window (a session ends inside it) and failing the sessions in `failing`;
    `gone` leaves sessions out of every listing. Records each window and each fetch."""

    def __init__(self, sessions, failing=(), gone=()):
        super().__init__(sessions)
        self.failing, self.gone, self.windows, self.fetched = set(failing), set(gone), [], []

    def list_sessions(self, window, identities):
        self.windows.append((window["start"], window["end"]))
        listed = {i.lower() for i in identities}
        return [{k: s[k] for k in ("session", "identity", "surface", "start", "end")} for s in self.sessions
                if s["identity"].lower() in listed and s["session"] not in self.gone
                and window["start"] < s["end"] <= window["end"]]

    def fetch_conversation(self, session):
        self.fetched.append(session)
        if session in self.failing:
            raise interface.SessionUnavailable("SourceError")
        return super().fetch_conversation(session)


class Base(tj.Base):
    roster = tj.Roster(tj.person(A), tj.person(B))

    def run_day(self, day, source, **k):
        k.setdefault("roster", self.roster)
        return self.run_job(sources=[source], loaded_at=DAYS[day], **k)

    def retry_rows(self):
        return {r["conversation_id"]: r for r in self.destination().retry_state(SOURCE)}

    def stored(self) -> set:
        return {p.stem for p in self.restricted.rglob("*.jsonl") if p.parts[-4] == "conversations"}

    def rejected(self):
        return self.query("SELECT line, reason FROM load_rejected WHERE source = ? ORDER BY line", (SOURCE,))


class OneSessionDoesNotHoldTheRest(Base):
    def test_the_others_come_the_marker_moves_and_the_session_waits(self):
        f = Windowed([session(1, A), session(2, A), session(3, B)], failing={"sessao-2"})
        r = self.run_day(0, f)
        self.assertEqual(self.destination().last_mark(SOURCE), "2026-11-29T09:00:00Z")
        self.assertEqual(self.stored(), {cid(1), cid(3)})
        row = self.retry_rows()[cid(2)]
        self.assertEqual({k: row[k] for k in ("person_id", "status", "failed_runs", "error_type", "window_start",
                                              "window_end", "first_failed_at", "last_failed_at")},
                         {"person_id": PA, "status": "waiting", "failed_runs": 1, "error_type": "SourceError",
                          "window_start": "2026-10-30T09:00:00Z", "window_end": "2026-11-29T09:00:00Z",
                          "first_failed_at": DAYS[0], "last_failed_at": DAYS[0]})
        summary = r["collection"]["sources"][SOURCE]
        self.assertEqual(summary["retry"], {"unavailable": 1, "recovered": 0, "waiting": 1,
                                            "rejected_unavailable": 0})
        self.assertEqual((summary["collected"], summary["rejected"]), (2, 0))
        self.assertNotIn("source_failures", [k for k, v in r.items() if v])
        self.assertEqual(self.rejected(), [])

    def test_it_comes_on_a_later_run_and_leaves_the_state(self):
        f = Windowed([session(1, A), session(2, A)], failing={"sessao-2"})
        self.run_day(0, f)
        f.failing.clear()
        f.windows.clear()
        r = self.run_day(1, f)
        # the main window from the marker, then the waiting session's own window, fetching only it
        self.assertEqual(f.windows, [("2026-11-29T09:00:00Z", "2026-11-30T09:00:00Z"),
                                     ("2026-10-30T09:00:00Z", "2026-11-29T09:00:00Z")])
        self.assertEqual(f.fetched[-1:], ["sessao-2"])
        self.assertEqual(f.fetched.count("sessao-1"), 1)
        self.assertEqual(self.retry_rows(), {})
        self.assertIn(cid(2), self.stored())
        summary = r["collection"]["sources"][SOURCE]
        self.assertEqual(summary["retry"], {"unavailable": 0, "recovered": 1, "waiting": 0, "rejected_unavailable": 0})
        # the retry pass's counts join the run's: the recovered one is listed and collected
        self.assertEqual((summary["listed"], summary["collected"]), (1, 1))
        r = self.run_day(2, f)  # nothing left: the write and the summary are today's again
        self.assertNotIn("retry", r["collection"]["sources"][SOURCE])

    def test_after_the_runs_it_is_rejected_with_a_reason_and_no_longer_fetched(self):
        f = Windowed([session(1, A), session(2, A)], failing={"sessao-2"})
        for day in range(3):
            if day:
                f.sessions.append(session(10 + day, B, end=DAYS[day - 1][:11] + "05:00:00Z"))
            r = self.run_day(day, f)
        row = self.retry_rows()[cid(2)]
        self.assertEqual((row["status"], row["failed_runs"], row["last_failed_at"]), ("rejected", 3, DAYS[2]))
        self.assertEqual(r["collection"]["sources"][SOURCE]["retry"]["rejected_unavailable"], 1)
        # the main window of day 2 listed one session (line 1); the retry listing's lines come after it
        self.assertEqual(self.rejected(), [(3, "session_unavailable")])
        self.assertEqual(f.fetched.count("sessao-2"), 3)
        self.run_day(3, f)
        self.assertEqual(f.fetched.count("sessao-2"), 3)  # rejected: not fetched again
        self.assertEqual(self.retry_rows()[cid(2)]["status"], "rejected")
        self.assertEqual(self.rejected(), [])  # `load_rejected` keeps the last run; the state keeps the rejection

    def test_the_admin_asks_again(self):
        f = Windowed([session(1, A), session(2, A)], failing={"sessao-2"})
        self.run_job(sources=[f], roster=self.roster, loaded_at=DAYS[0], config={"session_retry_runs": 1})
        self.assertEqual(self.retry_rows()[cid(2)]["status"], "rejected")
        self.assertEqual(self.rejected(), [(2, "session_unavailable")])  # its own line in the listing
        r = self.run_day(1, f, retry_rejected=True)  # still failing: back to waiting, from zero runs
        row = self.retry_rows()[cid(2)]
        self.assertEqual((row["status"], row["failed_runs"]), ("waiting", 1))
        self.assertEqual(r["collection"]["sources"][SOURCE]["retry"]["reopened"], 1)
        f.failing.clear()
        self.run_day(2, f)
        self.assertEqual(self.retry_rows(), {})
        self.assertIn(cid(2), self.stored())

    def test_a_waiting_session_the_listing_no_longer_returns_counts_and_is_rejected(self):
        f = Windowed([session(1, A), session(2, A)], failing={"sessao-2"})
        self.run_day(0, f)
        f.gone.add("sessao-2")
        f.sessions.append(session(5, A, end="2026-11-29T20:00:00Z"))
        self.run_day(1, f)
        self.assertEqual({k: self.retry_rows()[cid(2)][k] for k in ("failed_runs", "error_type", "status")},
                         {"failed_runs": 2, "error_type": tp.NOT_LISTED, "status": "waiting"})
        self.run_day(2, f)
        self.assertEqual(self.retry_rows()[cid(2)]["status"], "rejected")
        # in no listing of the run: a line after them (the retry listing had one session, sessao-1)
        self.assertEqual(self.rejected(), [(2, "session_unavailable")])

    def test_a_lone_failing_session_still_counts(self):
        """One fetch that fails is not an outage: it cannot be told apart from one bad session."""
        f = Windowed([session(2, A)], failing={"sessao-2"})
        self.run_day(0, f)
        self.assertEqual(self.retry_rows()[cid(2)]["failed_runs"], 1)
        self.assertEqual(self.destination().last_mark(SOURCE), "2026-11-29T09:00:00Z")


class SourceDown(Base):
    def test_every_fetch_failing_is_the_source_down_and_no_run_counts(self):
        f = Windowed([session(1, A), session(2, B)], failing={"sessao-1", "sessao-2"})
        r = self.run_day(0, f)
        summary = r["collection"]["sources"][SOURCE]
        self.assertEqual((summary["failure"], summary["detail"]), ("SessionUnavailable", job.SOURCE_DOWN))
        self.assertEqual(r["source_failures"], [SOURCE])
        # shown as down, but nothing is skipped and nothing blocks: both wait, with no run counted, and the marker moves
        self.assertEqual(self.destination().last_mark(SOURCE), "2026-11-29T09:00:00Z")
        self.assertEqual({c: (row["status"], row["failed_runs"]) for c, row in self.retry_rows().items()},
                         {cid(1): ("waiting", 0), cid(2): ("waiting", 0)})
        f.failing.clear()
        self.run_day(1, f)
        self.assertEqual(self.retry_rows(), {})
        self.assertEqual(self.stored(), {cid(1), cid(2)})

    def test_two_sessions_that_always_fail_do_not_block_the_source(self):
        f = Windowed([session(1, A), session(2, B)], failing={"sessao-1", "sessao-2"})
        for day in range(5):
            if day:
                f.sessions.append(session(10 + day, A, end=DAYS[day - 1][:11] + "05:00:00Z"))
            r = self.run_day(day, f)
            self.assertEqual(self.destination().last_mark(SOURCE), CLOSED[day])
        # the new sessions of each day came; the two bad ones count only in runs where something else came
        self.assertEqual(self.stored(), {cid(10 + d) for d in range(1, 5)})
        self.assertEqual({row["status"] for row in self.retry_rows().values()}, {"rejected"})
        self.assertNotIn("failure", r["collection"]["sources"][SOURCE])

    def test_down_while_sessions_wait_adds_no_run(self):
        f = Windowed([session(1, A), session(2, A)], failing={"sessao-2"})
        self.run_day(0, f)
        f.sessions.append(session(3, B, end="2026-11-29T20:00:00Z"))
        f.failing.update({"sessao-3"})
        self.run_day(1, f)  # the new one and the waiting one both fail: down
        self.assertEqual({c: r["failed_runs"] for c, r in self.retry_rows().items()}, {cid(2): 1, cid(3): 0})
        self.assertEqual(self.destination().last_mark(SOURCE), "2026-11-30T09:00:00Z")
        f.failing.clear()
        self.run_day(2, f)  # back up: the retry brings both
        self.assertEqual(self.retry_rows(), {})
        self.assertEqual(self.stored(), {cid(1), cid(2), cid(3)})

    def test_a_failing_retry_listing_counts_against_the_waiting_ones_not_the_source(self):
        class OldWindowRefused(Windowed):
            refuse = False

            def list_sessions(self, window, identities):
                if self.refuse and window["start"] < "2026-11-01":
                    raise RuntimeError(SECRET_LOOKING)
                return super().list_sessions(window, identities)
        f = OldWindowRefused([session(1, A), session(2, A)], failing={"sessao-2"})
        self.run_day(0, f)
        f.refuse = True  # from now on, the source refuses the old window the retry lists
        f.sessions.append(session(3, B, end="2026-11-29T20:00:00Z"))
        r = self.run_day(1, f)
        self.assertNotIn("failure", r["collection"]["sources"][SOURCE])
        self.assertEqual(self.destination().last_mark(SOURCE), "2026-11-30T09:00:00Z")
        self.assertIn(cid(3), self.stored())
        row = self.retry_rows()[cid(2)]
        self.assertEqual((row["failed_runs"], row["error_type"]), (2, "RuntimeError"))
        self.assertNotIn(A, json.dumps([r, row]))

    def test_a_failure_of_the_whole_source_is_still_todays(self):
        class Broken(Windowed):
            def fetch_conversation(self, session):
                raise RuntimeError(SECRET_LOOKING)
        r = self.run_day(0, Broken([session(1, A), session(2, A)]))
        self.assertEqual(r["collection"]["sources"][SOURCE], {"failure": "RuntimeError", "detail": job.SOURCE_FAILURE})
        self.assertIsNone(self.destination().last_mark(SOURCE))

    def test_the_admin_request_lost_to_a_source_failure_says_so(self):
        f = Windowed([session(1, A), session(2, A)], failing={"sessao-2"})
        self.run_job(sources=[f], roster=self.roster, loaded_at=DAYS[0], config={"session_retry_runs": 1})

        class Down(Windowed):
            def list_sessions(self, window, identities):
                raise RuntimeError(SECRET_LOOKING)
        r = self.run_day(1, Down(f.sessions), retry_rejected=True)
        self.assertEqual(r["collection"]["sources"][SOURCE]["retry_rejected"], "not_applied")
        self.assertEqual(self.retry_rows()[cid(2)]["status"], "rejected")


class TheMarkerNeverSkips(Base):
    def test_every_closed_session_is_delivered_waiting_or_rejected_with_a_reason(self):
        """Over six runs with sessions arriving every day and changing failures, each session up to the marker is
        stored, waiting in the state, or rejected there (with the reason in the run that rejected it)."""
        sessions = [session(n, (A, B)[n % 2], end=f"2026-11-{20 + n:02d}T10:00:00Z") for n in range(1, 9)]
        failing_by_day = [{"sessao-2", "sessao-5"}, {"sessao-5"}, {"sessao-5", "sessao-7"}, {"sessao-5"}, set(),
                          {"sessao-7"}]
        f = Windowed(sessions)
        rejected_reasons = set()
        for day, failing in enumerate(failing_by_day):
            f.failing = set(failing)
            self.run_day(day, f)
            rejected_reasons |= {reason for _, reason in self.rejected()}
            mark = self.destination().last_mark(SOURCE)
            state = self.retry_rows()
            for s in sessions:
                if s["end"] <= mark:
                    c = cid(s["session"].split("-")[1])
                    self.assertTrue(c in self.stored() or c in state, (day, s["session"]))
        state = self.retry_rows()
        self.assertEqual({c: r["status"] for c, r in state.items()}, {cid(5): "rejected"})
        self.assertEqual(rejected_reasons, {"session_unavailable"})
        self.assertEqual(self.stored(), {cid(n) for n in range(1, 9)} - {cid(5)})


class Deletion(Base):
    def test_deleting_the_person_reaches_the_retry_state(self):
        f = Windowed([session(1, A), session(2, B)], failing={"sessao-2"})
        self.run_day(0, f)
        self.assertEqual(self.retry_rows()[cid(2)]["person_id"], PB)
        f.windows.clear()
        self.run_day(1, f, roster=tj.Roster(tj.person(A), tj.person(B, erase="2026-11-30")))
        self.assertEqual(self.retry_rows(), {})
        self.assertEqual(self.query("SELECT COUNT(*) FROM session_retry WHERE person_id = ?", (PB,)), [(0,)])
        (affected,), = self.query("SELECT affected_tables FROM deletion_log")
        self.assertIn("session_retry", affected.split(","))
        self.assertNotIn("sessao-2", f.fetched[2:])  # nor fetched again
        self.assertIn(tp.SESSION_RETRY, tp.ERASABLE)


class CountsOnly(Base):
    def test_no_message_identity_or_text_in_the_state_the_rejections_or_the_summary(self):
        class Leaky(Windowed):
            def fetch_conversation(self, session):
                if session in self.failing:
                    raise interface.SessionUnavailable("MalformedResponse")
                return super().fetch_conversation(session)
        f = Leaky([session(1, A), session(2, A)], failing={"sessao-2"})
        r = None
        for day in range(3):
            r = self.run_day(day, f)
        dump = json.dumps([r, self.query("SELECT * FROM session_retry"), self.query("SELECT * FROM load_rejected")],
                          ensure_ascii=False)
        for secret in (A, "sessao-2", "Quero um resumo"):
            self.assertNotIn(secret, dump)
        self.assertEqual([c for c, _ in tp.TABLES[tp.SESSION_RETRY][0]],
                         ["source", "conversation_id", "person_id", "status", "failed_runs", "error_type",
                          "window_start", "window_end", "first_failed_at", "last_failed_at"])

    def test_the_telemetry_source_keeps_the_type_and_drops_the_message(self):
        mon = telemetry._monitoring()

        class Failing(ts.Monitor):
            def fetch_records(self, claude_session, start, end, surface):
                raise mon.SourceError(SECRET_LOOKING)

        class Locked(ts.Monitor):
            def fetch_records(self, claude_session, start, end, surface):
                raise mon.AuthenticationError("missing credential")

        source = telemetry.Adapter(Failing())
        source.list_sessions(ts.WINDOW, [ts.IN_ROSTER])
        with self.assertRaises(interface.SessionUnavailable) as e:
            source.fetch_conversation(ts.S)
        self.assertEqual((e.exception.error_type, str(e.exception)), ("SourceError", "SourceError"))
        self.assertIsNone(e.exception.__cause__)
        self.assertTrue(e.exception.__suppress_context__)
        # an adapter that passes a message instead of a type name: it is not kept
        for given in (SECRET_LOOKING, "", None, "x" * 65):
            self.assertEqual(interface.SessionUnavailable(given).error_type, "other")
        source = telemetry.Adapter(Locked())
        source.list_sessions(ts.WINDOW, [ts.IN_ROSTER])
        with self.assertRaises(mon.AuthenticationError):  # the credential reaches every session: the source stops
            source.fetch_conversation(ts.S)


class TodayUnchanged(Base):
    def test_nothing_failing_writes_as_before(self):
        f = Windowed([session(1, A), session(2, B)])
        calls = []
        original = tj.sqlite.Adapter.write

        def spy(self_, *a, **k):
            calls.append(k)
            return original(self_, *a, **k)
        with mock.patch.object(tj.sqlite.Adapter, "write", spy):
            r = self.run_day(0, f)
        self.assertTrue(calls)
        self.assertFalse([k for k in calls if "retry" in k])
        self.assertNotIn("retry", r["collection"]["sources"][SOURCE])
        self.assertEqual(f.windows, [("2026-10-30T09:00:00Z", "2026-11-29T09:00:00Z")])  # no second listing
        self.assertEqual(self.query("SELECT COUNT(*) FROM session_retry"), [(0,)])

    def test_collect_without_retry_lets_the_error_through(self):
        f = Windowed([session(1, A)], failing={"sessao-1"})
        with self.assertRaises(interface.SessionUnavailable):
            interface.collect(f, {"start": "2026-11-01T00:00:00Z", "end": "2026-11-29T09:00:00Z"},
                              tj.roster_mod.IdentityLink([tj.person(A)]), SALT, None, "2026-11-29T09:00:00Z")

    def test_the_setting_is_checked(self):
        for wrong in (0, -1, True, "3", 1.5):
            with self.assertRaises(ValueError, msg=repr(wrong)):
                job._config({"session_retry_runs": wrong})
        self.assertEqual(job._config(None)["session_retry_runs"], 3)


class Platform(unittest.TestCase):
    """The Databricks destination: no transaction, so the new retry rows go in before the marker and the removal of
    the ones that left after it (a failure midway leaves one too many, never one too few)."""

    def adapter(self, present=()):
        class Answers(tj_recorder()):
            def sql(self, text, params=None):
                super().sql(text, params)
                if text.startswith("SELECT conversation_id FROM") and "`session_retry`" in text:
                    return [(c,) for c in present]
                return []
        ex = Answers()
        return databricks.Adapter({"catalog": "cat_teste", "schema": "sch_teste"}, ex), ex

    def test_merge_before_the_marker_and_delete_after_it(self):
        d, ex = self.adapter(present=("c-old", "c-keep"))
        d.write(SOURCE, "m", DAYS[0], {}, [], retry=[{"conversation_id": "c-keep", "person_id": "p",
                                                       "status": "waiting", "failed_runs": 1}])
        texts = [t for t, _ in ex.sql_done]
        merge = next(i for i, t in enumerate(texts) if t.startswith("MERGE INTO") and "`session_retry`" in t)
        delete = next(i for i, t in enumerate(texts) if t.startswith("DELETE FROM") and "`session_retry`" in t)
        state = next(i for i, t in enumerate(texts) if t.startswith("MERGE INTO") and "`load_state`" in t)
        self.assertLess(merge, state)
        self.assertLess(state, delete)
        self.assertEqual(ex.sql_done[delete][1], {"source": SOURCE, "c": "c-old"})
        self.assertEqual(len([t for t in texts if t.startswith("DELETE FROM") and "`session_retry`" in t]), 1)

    def test_a_marker_that_fails_drops_no_retry_row(self):
        """A session that came leaves the state only after its marker is in: if the marker write fails, its row stays
        and it is tried again."""
        class FailingState(tj_recorder()):
            def sql(self, text, params=None):
                super().sql(text, params)
                if text.startswith("MERGE INTO") and "`load_state`" in text:
                    raise RuntimeError("platform error")
                return [("c-came",)] if text.startswith("SELECT conversation_id FROM") else []
        ex = FailingState()
        d = databricks.Adapter({"catalog": "cat_teste", "schema": "sch_teste"}, ex)
        with self.assertRaises(Exception):
            d.write(SOURCE, "m", DAYS[0], {}, [], retry=[])
        self.assertFalse([t for t, _ in ex.sql_done if t.startswith("DELETE") and "session_retry" in t])

    def test_empty_retry_clears_the_source_and_none_touches_nothing(self):
        d, ex = self.adapter()
        d.write(SOURCE, "m", DAYS[0], {}, [], retry=[])
        self.assertIn(("DELETE FROM `cat_teste`.`sch_teste`.`session_retry` WHERE source = :source",
                       {"source": SOURCE}), ex.sql_done)
        texts = [t for t, _ in ex.sql_done]
        self.assertLess(next(i for i, t in enumerate(texts) if "`load_state`" in t),
                        next(i for i, t in enumerate(texts) if t.startswith("DELETE") and "`session_retry`" in t))
        d, ex = self.adapter()
        d.write(SOURCE, "m", DAYS[0], {}, [])
        self.assertFalse([t for t, _ in ex.sql_done if "session_retry" in t])


def tj_recorder():
    import test_people_tables
    return test_people_tables.Recorder


if __name__ == "__main__":
    unittest.main()

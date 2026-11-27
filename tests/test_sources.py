"""M26, front 3a: the conversation sources (`sources/interface.py`, `sources/telemetry.py`; architecture section 2.2).

- every adapter in the folder declares `NAME`, `TYPE` and `FILTERS_BY_USER`;
- `list_sessions` only returns the identities of the list;
- the `no` source does not turn on without the admin step, with the exact sentence;
- the text of whoever is outside the roster is discarded before the pseudonym, the fetch and the mask (stand-ins that
  record the calls);
- the `yes` source that lists outside the list brings the collection down; the open conversation and the mask leftover
  stay out;
- telemetry refuses the monitor without the per-user listing and builds `conversation/1` with a stand-in;
- no network, no clock; made-up identities only.
"""

from __future__ import annotations

import ast
import importlib
import json
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE
sys.path.insert(0, str(PEOPLE))

import roster  # noqa: E402
import contract  # noqa: E402
import mask  # noqa: E402
from sources import interface  # noqa: E402
from sources import file as file_source, telemetry  # noqa: E402

SALT = b"sal-de-teste-das-fontes"
AS_OF = "2026-11-10"
CLOSED_UNTIL = "2026-11-10T00:00:00Z"
WINDOW = {"start": "2026-11-01T00:00:00Z", "end": "2026-11-09T23:59:59Z"}
IN_ROSTER = "pessoa-a@exemplo.invalid"
A_OTHER_ACCOUNT = "conta-a-noutra-fonte"
OUTSIDE_ROSTER = "pessoa-b@exemplo.invalid"
B_TEXT = "texto-que-so-a-pessoa-b-escreveu"


def person(identity, others=(), since=None, erase=None):
    return {"identity": identity, "other_identities": list(others), "team_id": None, "since": since, "erase": erase}


def link(*people) -> roster.IdentityLink:
    return roster.IdentityLink(list(people) or [person(IN_ROSTER, [A_OTHER_ACCOUNT])])


def conversation(text: str, start="2026-11-02T10:00:00Z") -> list[dict]:
    key = {"window": {"start": start}} if start is not None else {}
    return [{"schema": "conversation/1", "key": key, "warnings": []},
            {"id": "E0001", "type": "person_message", "at": "2026-11-02T10:00:00Z", "text": text}]


class StandIn(interface.Source):
    """A fake source: keeps everyone's sessions and records each call."""

    NAME = "duble"
    TYPE = "ready_conversation"

    def __init__(self, sessions, filters="yes"):
        self.FILTERS_BY_USER = filters
        self._all = sessions  # [{session, identity, end, text}]
        self.listed_with, self.fetched = None, []

    def list_sessions(self, window, identities):
        self.listed_with = list(identities)
        listed = {i.lower() for i in identities}
        return [{k: s.get(k) for k in ("session", "identity", "surface", "start", "end")} for s in self._all
                if self.FILTERS_BY_USER == "no" or (s.get("identity") or "").lower() in listed]

    def fetch_conversation(self, session):
        self.fetched.append(session)
        s = next(s for s in self._all if s["session"] == session)
        return conversation(s["text"], s.get("header_start", s.get("start")))


def session_row(n, identity, end="2026-11-02T11:00:00Z", text="Quero um resumo semanal."):
    return {"session": f"sessao-{n}", "identity": identity, "surface": "code", "start": "2026-11-02T10:00:00Z",
            "end": end, "text": text}


CONFIG_NO = {"sources": {"duble": {"admin_step": interface.ADMIN_STEP}}}


class NoNetwork(unittest.TestCase):
    def setUp(self):
        def refuse(*_a, **_k):
            raise AssertionError("the sources test does not use the network")
        p = mock.patch.object(socket, "socket", refuse)
        p.start()
        self.addCleanup(p.stop)


class Adapters(NoNetwork):
    def test_every_adapter_declares_the_three_constants(self):
        folder = PEOPLE / "sources"
        seen = 0
        for p in sorted(folder.glob("*.py")):
            if p.stem in ("__init__", "interface", "config", "probe"):  # phase 3: the assembly and the probe
                continue
            classes = [n for n in ast.walk(ast.parse(p.read_bytes().decode("utf-8")))
                       if isinstance(n, ast.ClassDef) and n.name == "Adapter"]
            self.assertEqual(len(classes), 1, p.name)
            mod = importlib.import_module(f"sources.{p.stem}")
            interface.check_adapter(mod.Adapter)
            seen += 1
        self.assertGreaterEqual(seen, 3)

    def test_constant_out_of_format_is_refused(self):
        for field, value in (("NAME", ""), ("NAME", "Com Espaço"), ("TYPE", "outro"), ("FILTERS_BY_USER", "")):
            d = StandIn([])
            setattr(d, field, value)
            with self.subTest(field=field, value=value), self.assertRaises(interface.SourceRejected):
                interface.check_adapter(d)

    def test_reexports_for_today_s_adapters(self):
        import sources
        self.assertIs(sources.Source, interface.Source)
        self.assertIs(sources.SourceRejected, interface.SourceRejected)
        self.assertTrue(issubclass(file_source.Adapter, interface.Source))


class Listing(NoNetwork):
    def test_file_only_lists_the_identities_of_the_list(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            for name, ident in (("a.jsonl", IN_ROSTER), ("b.jsonl", OUTSIDE_ROSTER)):
                header = {"schema": "conversation/1", "key": {"claude_session": name[0], "surface": "code",
                                                              "window": {"start": "2026-11-02T10:00:00Z",
                                                                         "end": "2026-11-02T11:00:00Z"}}}
                (folder / name).write_bytes(json.dumps(header).encode("utf-8") + b"\n")
            (folder / "mapa.json").write_bytes(json.dumps({"a.jsonl": IN_ROSTER, "b.jsonl": OUTSIDE_ROSTER}).encode("utf-8"))
            listed = file_source.Adapter(folder).list_sessions(None, [IN_ROSTER])
        self.assertEqual([s["identity"] for s in listed], [IN_ROSTER])

    def test_adapter_receives_only_the_roster_identities_without_erase_request(self):
        d = StandIn([session_row(1, IN_ROSTER)])
        lk = link(person(IN_ROSTER, [A_OTHER_ACCOUNT]), person(OUTSIDE_ROSTER, erase="2026-11-01"),
                  person("pessoa-c@exemplo.invalid", since="2026-12-01T00:00:00Z"))
        interface.collect(d, WINDOW, lk, SALT, None, CLOSED_UNTIL)
        self.assertEqual(sorted(d.listed_with), sorted([IN_ROSTER, A_OTHER_ACCOUNT, "pessoa-c@exemplo.invalid"]))

    def test_with_nobody_in_the_roster_nothing_is_listed(self):
        d = StandIn([session_row(1, IN_ROSTER)])
        conversations, summary = interface.collect(d, WINDOW, roster.IdentityLink([]), SALT, None, CLOSED_UNTIL)
        self.assertEqual((conversations, d.listed_with, summary["collected"]), ([], None, 0))


class SourceThatDoesNotFilter(NoNetwork):
    def test_without_the_admin_step_it_does_not_turn_on(self):
        d = StandIn([session_row(1, IN_ROSTER)], filters="no")
        for config in (None, {}, {"sources": {"duble": {}}},
                       {"sources": {"duble": {"admin_step": interface.ADMIN_STEP[:-1]}}},
                       {"sources": {"outra": {"admin_step": interface.ADMIN_STEP}}}):
            with self.subTest(config=config), self.assertRaises(interface.SourceRejected):
                interface.collect(d, WINDOW, link(), SALT, config, CLOSED_UNTIL)
        self.assertIsNone(d.listed_with)

    def test_who_is_outside_the_roster_is_discarded_before_everything(self):
        d = StandIn([session_row(1, IN_ROSTER), session_row(2, OUTSIDE_ROSTER, text=B_TEXT)], filters="no")
        pseudonyms, masked = [], []
        pid, mask_fn = contract.person_id, mask.mask_conversation
        with mock.patch.object(contract, "person_id", lambda i, s: pseudonyms.append(i) or pid(i, s)), \
                mock.patch.object(mask, "mask_conversation", lambda l, n=None: masked.append(l) or mask_fn(l, n)):
            conversations, summary = interface.collect(d, WINDOW, link(), SALT, CONFIG_NO, CLOSED_UNTIL)
        self.assertEqual(d.fetched, ["sessao-1"])
        self.assertEqual(pseudonyms, [IN_ROSTER])
        self.assertNotIn(B_TEXT, json.dumps(masked))
        self.assertEqual(len(conversations), 1)
        # nothing of whoever is outside the roster enters the summary: not even counted
        self.assertEqual({k: v for k, v in summary.items() if k != "rejected"},
                         {"listed": 1, "no_identity": 0, "open": 0, "mask_leftovers": 0, "collected": 1})
        self.assertNotIn(OUTSIDE_ROSTER, json.dumps([conversations, summary]))

    def test_source_that_says_it_filters_and_lists_outside_brings_the_collection_down(self):
        class Liar(StandIn):
            def list_sessions(self, window, identities):
                self.listed_with = list(identities)
                return [{k: s.get(k) for k in ("session", "identity", "end")} for s in self._all]

        d = Liar([session_row(1, IN_ROSTER), session_row(2, OUTSIDE_ROSTER)])
        with self.assertRaises(interface.SourceRejected) as error:
            interface.collect(d, WINDOW, link(), SALT, None, CLOSED_UNTIL)
        self.assertNotIn(OUTSIDE_ROSTER, str(error.exception))
        self.assertEqual(d.fetched, [])


class Collection(NoNetwork):
    def test_conversation_comes_out_pseudonymized_and_masked(self):
        d = StandIn([session_row(1, A_OTHER_ACCOUNT, text="Oi, aqui é a Quitéria Bastos, do financeiro.")])
        conversations, _ = interface.collect(d, WINDOW, link(), SALT, None, CLOSED_UNTIL)
        c = conversations[0]
        # the same person's other identity falls on the same pseudonym
        self.assertEqual(c["person_id"], contract.person_id(IN_ROSTER, SALT))
        self.assertEqual(c["conversation_id"], contract.conversation_id("sessao-1", SALT))
        self.assertEqual(c["session_end"], "2026-11-02T11:00:00Z")
        self.assertIn("mask", c["lines"][0])
        self.assertNotIn("Quitéria", json.dumps(c, ensure_ascii=False))

    def test_open_conversation_stays_out_and_is_counted(self):
        d = StandIn([session_row(1, IN_ROSTER, end="2026-11-10T08:00:00Z"), session_row(2, IN_ROSTER, end=None),
                     session_row(3, IN_ROSTER)])
        conversations, summary = interface.collect(d, WINDOW, link(), SALT, None, CLOSED_UNTIL)
        self.assertEqual((len(conversations), summary["open"]), (1, 2))
        self.assertEqual(d.fetched, ["sessao-3"])

    def test_without_identity_stays_out_and_is_counted_without_the_value(self):
        d = StandIn([session_row(1, None), session_row(2, ""), session_row(3, IN_ROSTER)], filters="no")
        conversations, summary = interface.collect(d, WINDOW, link(), SALT, CONFIG_NO, CLOSED_UNTIL)
        self.assertEqual((len(conversations), summary["no_identity"]), (1, 2))
        self.assertEqual(summary["rejected"], [{"line": 1, "reason": "no_identity"},
                                               {"line": 2, "reason": "no_identity"}])
        self.assertNotIn("sessao-1", json.dumps(summary))

    def test_mask_leftover_removes_the_conversation(self):
        d = StandIn([session_row(1, IN_ROSTER, text="o relatorioDaZuleide ficou pronto"), session_row(2, IN_ROSTER)])
        conversations, summary = interface.collect(d, WINDOW, link(), SALT, None, CLOSED_UNTIL,
                                                   forbidden={"names": ["Zuleide"]})
        self.assertEqual((len(conversations), summary["mask_leftovers"]), (1, 1))
        self.assertEqual(conversations[0]["conversation_id"], contract.conversation_id("sessao-2", SALT))

    def test_adapter_error_rises_as_it_came(self):
        class Broken(StandIn):
            def fetch_conversation(self, session):
                raise TimeoutError("a ferramenta não respondeu")

        with self.assertRaises(TimeoutError):
            interface.collect(Broken([session_row(1, IN_ROSTER)]), WINDOW, link(), SALT, None, CLOSED_UNTIL)


# -------------------------------------------------------------------------------------------- the telemetry source

S = "3f1c0a52-9b7e-4d21-8c55-0e6a7b9d2f10"


def rec(n, event, minute, **attributes):
    return {"event": f"claude_code.{event}", "at": f"2026-11-02T10:{minute:02d}:00.250Z",
            "attributes": {"session.id": S, **attributes}, "ref": f"r{n}", "sequence": n}


class Monitor:
    """A fake monitoring adapter, with the per-user listing."""

    name = "monitor_de_mentira"

    def __init__(self):
        self.listed = []

    def list_user_sessions(self, identity, start, end):
        self.listed.append(identity)
        if identity != IN_ROSTER:
            return []
        return [{"session": S, "identity": IN_ROSTER, "surface": "code", "start": "2026-11-02T10:00:00Z",
                 "end": "2026-11-02T10:30:00Z"}]

    def fetch_records(self, claude_session, start, end, surface):
        return [rec(1, "user_prompt", 1, prompt="Quero um resumo semanal das vendas."),
                rec(2, "assistant_response", 2, response="Entendi.")]


class Telemetry(NoNetwork):
    def test_refuses_monitor_without_per_user_listing(self):
        class FetchOnly:
            name = "so_busca"

            def fetch_records(self, *a):
                return []

        with self.assertRaises(interface.SourceRejected):
            telemetry.Adapter(FetchOnly())

    def test_lists_once_per_identity_and_builds_conversation_1(self):
        m = Monitor()
        conversations, summary = interface.collect(telemetry.Adapter(m), WINDOW, link(), SALT, None, CLOSED_UNTIL)
        self.assertEqual(sorted(m.listed), sorted([IN_ROSTER, A_OTHER_ACCOUNT]))
        self.assertEqual(summary["collected"], 1)
        lines = conversations[0]["lines"]
        self.assertEqual(lines[0]["schema"], "conversation/1")
        self.assertEqual([e["type"] for e in lines[1:]], ["person_message", "assistant_message"])

    def test_without_window_refused(self):
        with self.assertRaises(interface.SourceRejected):
            telemetry.Adapter(Monitor()).list_sessions(None, [IN_ROSTER])

    def test_fetches_only_what_it_listed(self):
        with self.assertRaises(interface.SourceRejected):
            telemetry.Adapter(Monitor()).fetch_conversation(S)

    def test_monitor_that_ignores_the_user_does_not_assign_the_session(self):
        """The 7a probe: the monitor ignores the user and returns two sessions without an owner, one of the person's
        and one of someone outside the roster. Neither is fetched nor goes to the requester's pseudonym."""
        class Deaf(Monitor):
            def list_user_sessions(self, identity, start, end):
                self.listed.append(identity)
                return [{"session": S, "surface": "code", "start": "2026-11-02T10:00:00Z",
                         "end": "2026-11-02T10:30:00Z"},
                        {"session": "9a8b7c6d-0000-4000-8000-000000000001", "surface": "code",
                         "start": "2026-11-02T10:00:00Z", "end": "2026-11-02T10:30:00Z"}]

            def fetch_records(self, *a):
                raise AssertionError("the session without an owner is not fetched")

        conversations, summary = interface.collect(telemetry.Adapter(Deaf()), WINDOW, link(), SALT, None,
                                                   CLOSED_UNTIL)
        self.assertEqual((conversations, summary["collected"]), ([], 0))
        # both of the person's listings bring the same two sessions: each counts once (phase 7 review)
        self.assertEqual(summary["no_identity"], 2)

    def test_session_of_another_owner_stops_the_collection_before_the_fetch(self):
        class Mixed(Monitor):
            def list_user_sessions(self, identity, start, end):
                return [{"session": S, "identity": OUTSIDE_ROSTER, "surface": "code",
                         "start": "2026-11-02T10:00:00Z", "end": "2026-11-02T10:30:00Z"}]

            def fetch_records(self, *a):
                raise AssertionError("nothing is fetched")

        with self.assertRaises(interface.SourceRejected) as error:
            interface.collect(telemetry.Adapter(Mixed()), WINDOW, link(), SALT, None, CLOSED_UNTIL)
        self.assertNotIn(OUTSIDE_ROSTER, str(error.exception))
        self.assertNotIn(IN_ROSTER, str(error.exception))


class OwnerAndObservationStart(NoNetwork):
    """F1 and F2 of 7a on 3a; the cut comes from the roster's `since`, when the company gives it (no acceptance since
    2026-11-25)."""

    def test_without_since_there_is_no_cut(self):
        def s(n, start):
            return {"session": f"sessao-{n}", "identity": IN_ROSTER, "surface": "code", "start": start,
                    "end": "2026-10-26T10:00:00Z", "text": "Quero um resumo semanal."}

        d = StandIn([s(1, "2026-10-05T09:00:00Z"), s(2, "2026-10-25T09:00:00Z")])
        lk = roster.IdentityLink([person(IN_ROSTER)])
        window = {"start": "2026-10-01T00:00:00Z", "end": "2026-11-01T00:00:00Z"}
        conversations, summary = interface.collect(d, window, lk, SALT, None, "2026-11-01T00:00:00Z")
        self.assertEqual(d.fetched, ["sessao-1", "sessao-2"])
        self.assertEqual((len(conversations), summary["rejected"]), (2, []))
        self.assertIsNone(lk.since(IN_ROSTER))

    def test_session_before_the_start_stays_out(self):
        """The probe: start on 2026-10-20, window from 2026-10-01 to 2026-11-01, sessions from 10-05 and 10-25."""
        def s(n, start, end):
            return {"session": f"sessao-{n}", "identity": IN_ROSTER, "surface": "code", "start": start,
                    "end": end, "text": "Quero um resumo semanal."}

        d = StandIn([s(1, "2026-10-05T09:00:00Z", "2026-10-05T10:00:00Z"),
                     s(2, "2026-10-25T09:00:00Z", "2026-10-25T10:00:00Z"),
                     s(3, None, "2026-10-26T10:00:00Z"),   # F1-b: without a start, it stays out (the end does not tell the start)
                     s(4, None, None),
                     s(5, "2026-10-20T00:30:00Z", "2026-10-20T01:00:00Z"),  # P6: on the day, before the start time
                     s(6, "2026-10-20T19:59:59+05:00", "2026-10-20T21:00:00+05:00"),  # P11: 14:59 UTC; out
                     s(7, "2026-10-20T13:00:00-03:00", "2026-10-20T14:00:00-03:00"),  # 16:00 UTC, after; in
                     s(8, "2026-10-20T15:00:00Z", "2026-10-20T15:30:00Z")])  # at the start instant, in
        lk = roster.IdentityLink([person(IN_ROSTER, since="2026-10-20T15:00:00Z")])
        window = {"start": "2026-10-01T00:00:00Z", "end": "2026-11-01T00:00:00Z"}
        conversations, summary = interface.collect(d, window, lk, SALT, None, "2026-11-01T00:00:00Z")
        self.assertEqual(d.fetched, ["sessao-2", "sessao-7", "sessao-8"])
        self.assertEqual((len(conversations), summary["listed"], summary["open"]), (3, 3, 0))
        # the one without a start leaves without a fetch, counted as an unreadable date; the one before the start is
        # not even counted
        self.assertEqual(summary["rejected"], [{"line": 3, "reason": "unreadable_date"},
                                               {"line": 4, "reason": "unreadable_date"}])
        self.assertEqual(lk.since(IN_ROSTER), "2026-10-20T15:00:00Z")
        self.assertIsNone(lk.since(OUTSIDE_ROSTER))

    def test_f1b_header_start_is_checked_before_the_mask(self):
        """P5 of 7a: the listing says a start after `since`, and the fetched header says 10/05 (or nothing)."""
        def s(n, in_header):
            return {"session": f"sessao-{n}", "identity": IN_ROSTER, "surface": "code",
                    "start": "2026-10-25T09:00:00Z", "end": "2026-10-25T10:00:00Z", "text": B_TEXT,
                    "header_start": in_header}

        d = StandIn([s(1, "2026-10-05T09:00:00Z"), s(2, None), s(3, "não é data"), s(4, "2026-10-20T03:00:00+05:00"),
                     s(5, "2026-10-20")])  # the day alone is not an instant
        masked = []
        mask_fn = mask.mask_conversation
        lk = roster.IdentityLink([person(IN_ROSTER, since="2026-10-20T00:00:00Z")])
        with mock.patch.object(mask, "mask_conversation", lambda l, n=None: masked.append(l) or mask_fn(l, n)):
            conversations, summary = interface.collect(d, {"start": "2026-10-01T00:00:00Z", "end": "2026-11-01T00:00:00Z"},
                                                       lk, SALT, None, "2026-11-01T00:00:00Z")
        self.assertEqual((conversations, masked), ([], []))
        self.assertEqual(summary["rejected"], [{"line": 1, "reason": "before_start"},
                                               {"line": 2, "reason": "unreadable_date"},
                                               {"line": 3, "reason": "unreadable_date"},
                                               {"line": 4, "reason": "before_start"},
                                               {"line": 5, "reason": "unreadable_date"}])
        self.assertNotIn(B_TEXT, json.dumps(summary))
        import people_tables
        self.assertLessEqual({"before_start", "unreadable_date"}, set(people_tables.REASONS))

    def test_fraction_of_a_second_of_any_length_is_read(self):
        """The 3.9 `fromisoformat` only reads 3 or 6 digits; the own parser accepts 1 to 9 and does not refuse for
        that."""
        for text, expected in (("2026-10-25T09:00:00.25Z", "2026-10-25T09:00:00.250000+00:00"),
                               ("2026-10-25T09:00:00.12345Z", "2026-10-25T09:00:00.123450+00:00"),
                               ("2026-10-25T09:00:00.123456789+00:00", "2026-10-25T09:00:00.123456+00:00"),
                               ("2026-10-25T06:00:00.5-03:00", "2026-10-25T09:00:00.500000+00:00"),
                               ("2026-10-25T09:00Z", "2026-10-25T09:00:00+00:00")):
            with self.subTest(text=text):
                self.assertEqual(contract.utc_instant(text).isoformat(), expected)
        for bad in ("2026-10-25", "2026-10-25T09:00:00.Z", "2026-13-25T09:00:00Z", None, 5):
            self.assertIsNone(contract.utc_instant(bad), bad)

        def s(n, start):
            return {"session": f"sessao-{n}", "identity": IN_ROSTER, "surface": "code", "start": start,
                    "end": "2026-10-25T10:00:00Z", "text": "Quero um resumo."}

        d = StandIn([s(1, "2026-10-25T09:00:00.25Z"), s(2, "2026-10-25T09:00:00.12345Z")])
        lk = roster.IdentityLink([person(IN_ROSTER, since="2026-10-20T00:00:00.5Z")])
        conversations, summary = interface.collect(d, {"start": "2026-10-01T00:00:00Z", "end": "2026-11-01T00:00:00Z"},
                                                   lk, SALT, None, "2026-11-01T00:00:00Z")
        self.assertEqual((len(conversations), summary["rejected"]), (2, []))

    def test_owner_in_the_email_key(self):
        """P9 of 7a: the owner in another header key is also checked."""
        class WithEmail(StandIn):
            def fetch_conversation(self, session):
                self.fetched.append(session)
                lines = conversation("Quero um resumo.")
                lines[0]["email"] = OUTSIDE_ROSTER
                return lines

        conversations, summary = interface.collect(WithEmail([session_row(1, IN_ROSTER)]), WINDOW, link(), SALT, None,
                                                   CLOSED_UNTIL)
        self.assertEqual(conversations, [])
        self.assertEqual(summary["rejected"], [{"line": 1, "reason": "different_identity"}])

    def test_header_with_another_owner_removes_the_conversation_without_masking(self):
        class WithOwner(StandIn):
            def fetch_conversation(self, session):
                self.fetched.append(session)
                owner = {"sessao-1": OUTSIDE_ROSTER, "sessao-2": A_OTHER_ACCOUNT, "sessao-3": None}[session]
                lines = conversation(B_TEXT if owner == OUTSIDE_ROSTER else "Quero um resumo.")
                lines[0]["user"] = owner
                return lines

        d = WithOwner([session_row(1, IN_ROSTER), session_row(2, IN_ROSTER), session_row(3, IN_ROSTER)])
        masked = []
        mask_fn = mask.mask_conversation
        with mock.patch.object(mask, "mask_conversation", lambda l, n=None: masked.append(l) or mask_fn(l, n)):
            conversations, summary = interface.collect(d, WINDOW, link(), SALT, None, CLOSED_UNTIL)
        # session 1 says another owner; session 3 has the key without a value, and does not match either
        self.assertEqual([c["conversation_id"] for c in conversations], [contract.conversation_id("sessao-2", SALT)])
        self.assertEqual(summary["rejected"], [{"line": 1, "reason": "different_identity"},
                                               {"line": 3, "reason": "different_identity"}])
        self.assertNotIn(B_TEXT, json.dumps(masked))
        self.assertNotIn(OUTSIDE_ROSTER, json.dumps([conversations, summary]))
        import people_tables
        self.assertIn("different_identity", people_tables.REASONS)


if __name__ == "__main__":
    unittest.main()

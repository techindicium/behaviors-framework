"""M26, front 3a: the people roster (`roster.py`; architecture sections 5.2, 6.1 and 9; no acceptance since 2026-11-25).

- the interface accepts the synthetic adapter and the single-person one;
- `person_id` is a stable HMAC, and the person's other identities fall on the same one;
- the raw identifier does not appear in the rows, the summaries nor the errors;
- `person` only has who is in the roster without an erase request; whoever asked to be erased does not enter the link;
- `since` cuts the collection only when the company gives it; without it, there is no cut;
- `erase_requests` carries the request day, and `without_people` erases from the three individual tables;
- the salt comes from the environment, and without it the failure has a fixed text.
Made-up identities only; no network nor clock.
"""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE
sys.path.insert(0, str(PEOPLE))

import roster  # noqa: E402
import contract  # noqa: E402
import people_tables as tp  # noqa: E402
from sources import interface, synthetic  # noqa: E402

SALT = b"sal-de-teste-do-cadastro"
NOW = "2026-11-10T06:00:00Z"
A, B, C = "pessoa-a@exemplo.invalid", "pessoa-b@exemplo.invalid", "pessoa-c@exemplo.invalid"
D = "pessoa-d@exemplo.invalid"


def person(identity, others=(), since=None, erase=None, team_id=None):
    return {"identity": identity, "other_identities": list(others), "team_id": team_id, "since": since, "erase": erase}


PEOPLE_ROWS = [person(A, ["Conta-A-Noutra-Fonte"], team_id="time-1"),
               person(B),
               person(C, erase="2026-11-02"),
               person(D, since="2026-12-01T09:30:00-03:00")]
RAW = [A, B, C, D, "Conta-A-Noutra-Fonte"]


class Interface(unittest.TestCase):
    def test_synthetic_adapter(self):
        read = roster.check(roster.SyntheticRoster(7, 12).read())
        self.assertEqual(len(read), 12)
        # the same identities as `sources.synthetic`: the same pseudonym
        self.assertEqual(roster.person_rows(read, SALT, NOW)[0]["person_id"],
                         min(contract.person_id(synthetic.identifier(7, n), SALT) for n in range(1, 13)))
        teams = {a["team_id"] for a in read}
        self.assertLessEqual(teams, {t for t, _ in tp.FICTITIOUS_TEAMS})

    def test_single_person_adapter(self):
        ros = roster.SinglePersonRoster(A, "2026-10-01T15:00:00Z", other_identities=["conta-a"])
        link = roster.IdentityLink(ros.read())
        self.assertEqual(link.identities(), {A, "conta-a"})
        self.assertEqual(link.since(A), "2026-10-01T15:00:00Z")
        self.assertNotIn(A, repr(ros) + repr(link))
        self.assertEqual(len(roster.person_rows(ros.read(), SALT, NOW)), 1)
        # without the start, the person enters with no cut
        self.assertIsNone(roster.IdentityLink(roster.SinglePersonRoster(A).read()).since(A))

    def test_person_out_of_format_is_refused_without_the_value(self):
        bad = [dict(person(A), since="ontem"),
               dict(person(A), since="2026-10-01"),  # the day alone does not do; the start is an instant
               dict(person(A), erase=True), dict(person(A), erase="02/11/2026"), dict(person(A), other_identities=A),
               dict(person(A), team_id="Time Um"), {"identity": A},
               dict(person(A), estado="ativo")]  # the old acceptance field no longer belongs to the roster
        for r in bad:
            with self.subTest(r=r), self.assertRaises(roster.RosterRejected) as e:
                roster.check([r])
            self.assertNotIn("pessoa-a", str(e.exception))
        with self.assertRaises(roster.RosterRejected) as e:
            roster.check([person(A), person(B, [A.upper()])])
        self.assertNotIn("pessoa-a", str(e.exception).lower())


class Pseudonym(unittest.TestCase):
    def test_stable_hmac_and_the_others_on_the_same(self):
        link = roster.IdentityLink(PEOPLE_ROWS)
        self.assertEqual(link.canonical("  CONTA-a-noutra-fonte "), A)
        self.assertEqual(contract.person_id(link.canonical("Conta-A-Noutra-Fonte"), SALT), contract.person_id(A, SALT))
        self.assertEqual(contract.person_id(A, SALT), contract.person_id(A, SALT))
        self.assertNotEqual(contract.person_id(A, SALT), contract.person_id(A, b"outro-sal"))
        self.assertRegex(contract.person_id(A, SALT), r"^[0-9a-f]{64}$")

    def test_raw_appears_nowhere(self):
        output = json.dumps([roster.person_rows(PEOPLE_ROWS, SALT, NOW), roster.erase_requests(PEOPLE_ROWS, SALT),
                             repr(roster.IdentityLink(PEOPLE_ROWS))]).lower()
        for raw in RAW:
            self.assertNotIn(raw.lower(), output)
            self.assertNotIn(raw.split("@")[0].lower(), output)


class Link(unittest.TestCase):
    def test_who_is_in_the_roster_enters_and_who_asked_to_be_erased_does_not(self):
        link = roster.IdentityLink(PEOPLE_ROWS)
        self.assertEqual(link.identities(), {A, "conta-a-noutra-fonte", B, D})
        self.assertIsNone(link.canonical(C))  # asked to be erased
        self.assertIsNone(link.canonical("pessoa-x@exemplo.invalid"))  # outside the roster
        self.assertIsNone(link.canonical(None))

    def test_since_only_when_the_company_gives_it(self):
        link = roster.IdentityLink(PEOPLE_ROWS)
        self.assertIsNone(link.since(A))
        self.assertIsNone(link.since(B))
        # the start holds from the instant, in UTC: 09:30 at -03:00 is 12:30 UTC
        self.assertEqual(link.since(D), "2026-12-01T12:30:00Z")

    def test_without_roster_nothing_is_collected(self):
        self.assertEqual(roster.IdentityLink([]).identities(), set())


class PersonTable(unittest.TestCase):
    def test_only_who_is_in_the_roster_without_an_erase_request(self):
        rows = roster.person_rows(PEOPLE_ROWS, SALT, NOW)
        ids = {l["person_id"] for l in rows}
        self.assertEqual(ids, {contract.person_id(x, SALT) for x in (A, B, D)})  # C asked to be erased
        for l in rows:
            self.assertEqual(list(l), [c for c, _ in tp.TABLES["person"][0]])
            self.assertEqual((l["roster_origin"], l["updated_at"]), ("installation", NOW))
            self.assertIn(l["roster_origin"], tp.ROSTER_ORIGINS)
        by_id = {l["person_id"]: l for l in rows}
        a, d = by_id[contract.person_id(A, SALT)], by_id[contract.person_id(D, SALT)]
        # in the table, only the start day; the instant stays in the roster
        self.assertEqual((a["team_id"], a["observed_since"]), ("time-1", None))
        self.assertEqual(d["observed_since"], "2026-12-01")
        for old in ("aceite_estado", "aceite_versao_termo", "aceite_ref", "aceite_em", "revogado_em"):
            self.assertNotIn(old, a)
        with self.assertRaises(ValueError):
            roster.person_rows(PEOPLE_ROWS, SALT, NOW, origin="synthetic")


class Erase(unittest.TestCase):
    def test_request_carries_the_day(self):
        self.assertEqual(roster.erase_requests(PEOPLE_ROWS, SALT),
                         [{"person_id": contract.person_id(C, SALT), "requested_on": "2026-11-02"}])
        self.assertEqual(roster.erase_requests([person(A)], SALT), [])

    def test_without_people_erases_from_the_three_individual_tables(self):
        c = contract.person_id(C, SALT)
        a = contract.person_id(A, SALT)
        individual = {t: [{"person_id": c}, {"person_id": a}] for t in tp.INDIVIDUAL}
        individual["behavior_catalog"] = [{"behavior": "x"}]
        out = [p["person_id"] for p in roster.erase_requests(PEOPLE_ROWS, SALT)]
        after = roster.without_people(individual, out)
        for t in tp.INDIVIDUAL:
            self.assertEqual(after[t], [{"person_id": a}], t)
        self.assertEqual(after["behavior_catalog"], [{"behavior": "x"}])
        self.assertEqual(len(tp.INDIVIDUAL), 3)


class ConversationWithoutIdentity(unittest.TestCase):
    def test_stays_out_counted_in_no_identity(self):
        class Source(interface.Source):
            NAME, TYPE, FILTERS_BY_USER = "duble", "ready_conversation", "yes"

            def list_sessions(self, window, identities):
                return [{"session": "s-1", "identity": None, "end": "2026-11-02T10:00:00Z"}]

        conversations, summary = interface.collect(Source(), None, roster.IdentityLink(PEOPLE_ROWS), SALT, None,
                                                   "2026-11-10T00:00:00Z")
        self.assertEqual((conversations, summary["no_identity"]), ([], 1))
        self.assertIn("no_identity", tp.REASONS)
        self.assertEqual(summary["rejected"], [{"line": 1, "reason": "no_identity"}])


class Salt(unittest.TestCase):
    def test_from_the_environment_on_each_call(self):
        with mock.patch.dict(os.environ, {roster.SALT_VARIABLE: "sal-um"}):
            self.assertEqual(roster.read_salt(), b"sal-um")
            os.environ[roster.SALT_VARIABLE] = "sal-dois"
            self.assertEqual(roster.read_salt(), b"sal-dois")

    def test_without_salt_fails_with_a_fixed_text(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(roster.RosterRejected) as e:
                roster.read_salt()
        self.assertEqual(str(e.exception), "the pseudonym salt is not in the environment: without it, the load does not run")


if __name__ == "__main__":
    unittest.main()

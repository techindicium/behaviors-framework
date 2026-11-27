"""D116 (2), the Platform side and the file check: the closing discovery that the session uploads in
descoberta/<project>/<conversation>.jsonl (`descoberta-registro/1`), in the same request as the practice, which the
job takes to the classifier with the reason `closing`. With the SQLite stub and the in-memory origin of
`test_practice_record`. Made-up data.

- the check: the pratica/ + descoberta/ pair of the same conversation, or the discovery alone; only the paraphrase
  (no quote, excerpt or ref); the count first and the candidates in order; both sides agree;
- the job: the closing waits in the restricted storage, per person, and enters the next run with no observer nor
  skeptic; the mask and the roster terms are checked again; a new tip does not bring the same conversation again;
- the count: the closing apart from the sample (`closing_occurrences`), outside `side`, and added only for the K
  people;
- erasure and retention: a person who asked to be erased does not get in, and their run is removed;
- the tables: since the 2026-11-25 merge, in English and with no previous version; the earlier
  `descoberta_candidato` has another name and does not mix with `new_behavior`.
"""

from __future__ import annotations

import json
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
import test_practice_record as tr  # the in-memory origin, the roster and the base (puts platform/people on the path)

import contract  # noqa: E402
import discovery as d  # noqa: E402
import job  # noqa: E402
import practice  # noqa: E402
import people_tables as tp  # noqa: E402
from adapters import sqlite  # noqa: E402

from paths import ROOT

SALT, NOW = tr.SALT, tr.NOW
VERSION = "0123456789ab"
PEOPLE = [f"pessoa-fecho-{i}@exemplo.invalid" for i in range(3)]
ACCOUNTS = [f"conta-fecho-{i}" for i in range(3)]
PROJECTS = ["resumo-semanal-aa11", "aviso-de-estoque-bb22", "fila-de-pedidos-cc33"]
PARAPHRASE = {"name": "pede-conferencia-antes-de-enviar", "intent": "Quer que a resposta seja conferida antes de ir.",
              "trigger": "Antes de mandar um relatório para fora.", "action": "Pede uma segunda leitura dos números.",
              "situation": "Fechamento de uma rotina semanal.", "mode": "Pede em uma frase curta, sem modelo pronto."}


def count_line(project, conversation, candidates=1, **override):
    l = {"schema": "discovery-record/1", "type": "count", "project": project, "conversation": conversation,
         "day": "2026-11-20", "session_version": VERSION, "patterns": candidates, "discarded_by_skeptic": 0,
         "rejected_by_evidence": 0, "rejected_by_data": 0, "rejected_by_term": 0, "rejected_by_copy": 0,
         "held_by_risk": 0, "candidates": candidates}
    l.update(override)
    return l


def candidate_line(project, conversation, order=1, **override):
    l = {"schema": "discovery-record/1", "type": "candidate", "project": project, "conversation": conversation,
         "day": "2026-11-20", "session_version": VERSION, "order": order, **PARAPHRASE, "side": "good",
         "risk_type": "none"}
    l.update(override)
    return l


def conversation_file(project, conversation, *cands):
    """The file of one conversation: the count and the candidates (each one a dictionary of overrides)."""
    cands = cands or ({},)
    return tr.jsonl_bytes(count_line(project, conversation, len(cands)),
                          *(candidate_line(project, conversation, i, **t) for i, t in enumerate(cands, 1)))


class Load(unittest.TestCase):
    """The half of the `descoberta-registro/1` contract that lives here (D119): the load accepts the valid file and
    refuses the invalid one, and the module's lists match this repository's schema. The check in the record and the
    owner's authorship belong to the BEP and are tested there, against this schema and these same lines."""

    def test_valid_file_gets_in(self):
        p, s = PROJECTS[0], "s1"
        text = conversation_file(p, s, {}, {"name": "outro-padrao", "side": "risky",
                                            "risk_type": "unchecked_irreversible_action"})
        e = practice.to_closing(text, p, s, "x" * 64, SALT)
        self.assertEqual((e["conversation_id"], len(e["candidates"]), e["count"]["candidates"]),
                         (contract.conversation_id(s, SALT), 2, 2))
        self.assertNotIn(s, json.dumps(e))  # the raw conversation id does not pass

    def test_load_refuses(self):
        p, s = PROJECTS[0], "s1"
        for name, text in {"extra field": tr.jsonl_bytes(count_line(p, s), candidate_line(p, s, ref="E0001")),
                           "count does not match": tr.jsonl_bytes(count_line(p, s, 2), candidate_line(p, s)),
                           "e-mail": tr.jsonl_bytes(count_line(p, s), candidate_line(p, s, mode="a@b.com")),
                           "empty": ""}.items():
            with self.subTest(name):
                with self.assertRaises(ValueError):
                    practice.to_closing(text, p, s, "x" * 64, SALT)

    def test_lists_match_the_schema(self):
        sch = json.loads((ROOT / "schemas" / "discovery-record" / "1.schema.json").read_text(
            encoding="utf-8"))["$defs"]
        # S2: the Core's critical types are not uploaded; the critical lists match the Core's table
        self.assertEqual(set(practice.CORE_CRITICAL_TYPES), set(d.critical_types()))
        self.assertEqual(tuple(sch["candidate"]["properties"]["risk_type"]["enum"]),
                         tuple(t for t in d.RISK_TYPES if t not in d.critical_types()))
        self.assertEqual(tuple(sch["candidate"]["properties"]["side"]["enum"]), d.SIDES)
        self.assertEqual((practice.RISK_TYPES, practice.SIDES, practice.PARAPHRASE, practice.COUNTS),
                         (d.RISK_TYPES, d.SIDES, d.PARAPHRASE_FIELDS, d.CLOSING_COUNTS))
        self.assertEqual(set(sch["count"]["required"]) - set(practice.LINE_FIELDS), set(d.CLOSING_COUNTS))


class Count(unittest.TestCase):
    def entry(self, pid, conversation, **override):
        return {"conversation_id": conversation, "person_id": pid, "day": "2026-11-20",
                "count": {k: 0 for k in d.CLOSING_COUNTS} | {"candidates": 1},
                "candidates": [{"order": 1, **PARAPHRASE, "side": "good", "risk_type": "none", **override}]}

    def test_mask_and_term_are_checked_again(self):
        terms = d.forbidden_terms(["time-ficticio-2"])
        cands, count = d.closing_candidates(
            [self.entry("p1", "c1"), self.entry("p2", "c2", action="Pede ao time ficticio 2 uma leitura."),
             self.entry("p3", "c3", action="Escreve para fulano@exemplo.invalid.")], terms, SALT)
        self.assertEqual((count["candidates"], count["rejected_by_term"], count["rejected_by_data"]), (1, 1, 1))
        self.assertEqual((cands[0]["reason"], cands[0]["event_refs"]), ("closing", []))
        # the id comes from its own label: the same conversation and the same order of the sample give another candidate
        self.assertNotEqual(cands[0]["candidate_id"], "c-" + d._id(SALT, "candidate", "c1", "1"))

    def test_closing_counts_apart_and_k_adds_up(self):
        """One from the sample and two from the closing, three people: the group shows up, and the closing counts
        apart and outside the side."""
        state = d.new_state()
        state["new_behaviors"]["g1"] = {"title": "t", "description": "x", "side": "good", "risk_type": "none",
                                        "first_month": "2026-11-01", "skeleton": None, "status": "new",
                                        "catalog_behavior": None, "decision_reason": None, "decided_on": None,
                                        "in_review_since": None}
        occ = [{"variation_id": "g1", "conversation_id": c, "person_id": p, "reason": m, "day": "2026-11-20"}
               for c, p, m in (("c1", "p1", "sample"), ("c2", "p2", "closing"), ("c3", "p3", "closing"),
                               ("c1", "p1", "closing"))]  # c1 also came from the closing: it counts only in the sample
        c = d.recount(state, occ, {}, d.RISK_LEVEL)["g1"]
        self.assertEqual((c["sampled_occurrences"], c["closing_occurrences"], c["closing_good"], c["good"], c["people"],
                          c["closing_people"]), (1, 2, 2, 1, 3, 2))

        class Destination:
            def __init__(self, occ):
                self.occ = [d.to_table(o, d.OBSERVATION_COLUMNS) for o in occ]

            def discovery_observations(self):
                return self.occ

            def publish_discovery(self, data):
                self.data = data
        dest = Destination(occ)
        d.publish(dest, state, {"p1": None, "p2": None, "p3": None})
        raw = dest.data["new_behavior"][0]
        self.assertEqual(list(raw), [c for c, _ in d.NEW_BEHAVIOR_COLUMNS])
        self.assertEqual((raw["published_as"], raw["closing_occurrences"], raw["distinct_people"]),
                         ("visible", None, "3-4"))
        row = d.from_table(raw, d.NEW_BEHAVIOR_COLUMNS)
        # N1 of the D116 review: the group shows up (3 people, adding up the origins), but the closing has only 2: null
        self.assertEqual((row["published_as"], row["closing_occurrences"], row["closing_good_occurrences"],
                          row["closing_risky_occurrences"], row["distinct_people"]),
                         ("visible", None, None, None, "3-4"))
        # with a third person in the closing, its counts show up
        dest = Destination(occ + [{"variation_id": "g1", "conversation_id": "c4", "person_id": "p4",
                                   "reason": "closing", "day": "2026-11-20"}])
        d.publish(dest, state, {"p1": None, "p2": None, "p3": None, "p4": None})
        row = dest.data["new_behavior"][0]
        self.assertEqual((row["closing_occurrences"], row["closing_good_occurrences"],
                          row["closing_risky_occurrences"]), (3, 3, 0))
        queue = d.queue(dest.data, "2026-11-30T09:00:00Z")
        self.assertEqual(queue["patterns"][0]["closing_occurrences"], 3)


class Job(tr.Base):
    """The path in the job: store, open the run with the closing alone, classify, merge and publish."""

    def setUp(self):
        super().setUp()
        self.restricted = self.folder / "restrito"
        self.origin = tr.Origin({"projeto/" + p: [c] for p, c in zip(PROJECTS, ACCOUNTS)})
        self.pids = [contract.person_id(p, SALT) for p in PEOPLE]

    def roster(self, erase=()):
        return tr.Roster(*(tr.person(p, others=[c], erase="2026-11-29" if p in erase else None)
                           for p, c in zip(PEOPLE, ACCOUNTS)))

    def publish_three(self, **override):
        self.origin.publish({f"descoberta/{p}/s{i}.jsonl": conversation_file(p, f"s{i}", override)
                             for i, p in enumerate(PROJECTS)}
                            | {f"pratica/{p}/s{i}.jsonl": tr.jsonl_bytes(tr.practice_line(p, f"s{i}"))
                               for i, p in enumerate(PROJECTS)})

    def run_job(self, roster=None, **k):
        k.setdefault("restricted", self.restricted)
        return super().run_job(roster=roster or self.roster(), **k)

    def run_folder(self, at=NOW) -> Path:
        return d.run_dir(self.restricted, at)

    def answer(self, stage, at=NOW):
        run = self.run_folder(at)
        for l in (run / f"pedidos-{stage}.txt").read_bytes().decode("utf-8").splitlines():
            key = Path(l.split("\t")[1]).stem
            if stage == "classifier":
                r = {"class": "new", "target": None, "reason": "Nenhum behavior cobre a conferência pedida."}
            else:
                r = {"class": "duplicate_of", "target": json.loads((run / "juntar.json").read_bytes())[key][0],
                     "reason": "É o mesmo pedido de conferência."}
            d.write_answer(run, stage, key, json.dumps(r, ensure_ascii=False))

    def test_from_request_to_publication(self):
        self.publish_three()
        r = self.run_job()
        self.assertEqual(r["closing"], {"read": 3, "stored": 3, "rejected": 0, "reasons": {},
                                        "held_by_risk": 0})
        self.assertEqual((r["discovery"]["step"], r["discovery"]["closing"]), ("waiting classifier", 3))
        self.assertEqual(list((self.restricted / "fecho").glob("*/*/*.json")), [])  # they went to the run
        self.assertEqual(d.read_closing(self.run_folder())[0]["arrived"], "2026-11-20")  # S3: the conversation's day
        self.answer("classifier")
        self.assertEqual(self.run_job(loaded_at="2026-11-30T10:00:00Z")["discovery"]["step"], "waiting merge")
        self.answer("merge")
        r = self.run_job(loaded_at="2026-11-30T11:00:00Z")
        cons = r["discovery"]["consolidated"]
        self.assertEqual((r["discovery"]["step"], cons["closing"]["candidates"], cons["published"]),
                         ("consolidated", 3, 1))
        self.assertEqual(self.query("SELECT sampled_occurrences, closing_occurrences, closing_good_occurrences, "
                                    "side, distinct_people FROM new_behavior"),
                         [(0, 3, 3, None, "3-4")])
        self.assertEqual(self.query("SELECT reason, event_refs FROM new_behavior_observation"),
                         [("closing", "")] * 3)
        text = json.dumps(r, ensure_ascii=False)
        for raw in ACCOUNTS + PEOPLE + PROJECTS + ["s0", PARAPHRASE["action"]]:
            self.assertNotIn(raw, text)
        # a new tip reads the branch again, but a conversation already stored does not come back
        self.origin.publish({"outra/coisa.txt": "nada"})
        r = self.run_job(loaded_at="2026-11-30T12:00:00Z")
        self.assertEqual((r["closing"]["stored"], r["discovery"]["step"]), (0, "no_new_conversation"))

    def test_roster_term_is_refused_in_the_job(self):
        self.publish_three(action="Pede ao time 1 uma segunda leitura.")  # "time-1" is the roster's team
        self.assertEqual(self.run_job()["discovery"]["step"], "consolidated")  # no candidate: nothing to classify
        self.assertEqual(self.query("SELECT COUNT(*) FROM new_behavior_observation"), [(0,)])

    def test_whoever_asked_to_be_erased_does_not_get_in_and_the_run_is_removed(self):
        self.publish_three()
        r = self.run_job(roster=self.roster(erase=PEOPLE[:1]))
        self.assertNotIn("failures", r)
        self.assertEqual(r["closing"]["stored"], 2)
        self.assertEqual({e["person_id"] for e in d.read_closing(self.run_folder())}, set(self.pids[1:]))
        r = self.run_job(roster=self.roster(erase=PEOPLE[:2]), loaded_at="2026-11-30T10:00:00Z")
        self.assertEqual(r["roster"]["discovery_runs_dropped"], 1)
        self.assertFalse(self.run_folder().exists())

    def test_waiting_closing_is_removed_by_erasure_and_by_retention(self):
        self.publish_three()
        self.run_job()
        self.assertTrue(self.run_folder().is_dir())
        # without the discovery (an open run waiting for the session), the new closing waits in fecho/<day>/<person>/
        self.origin.publish({f"descoberta/{PROJECTS[0]}/s9.jsonl": conversation_file(PROJECTS[0], "s9")})
        self.run_job(loaded_at="2026-11-30T10:00:00Z")
        folder = self.restricted / "fecho" / "2026-11-20" / self.pids[0]  # S3: the folder is the conversation's day
        self.assertTrue(folder.is_dir())
        self.run_job(roster=self.roster(erase=PEOPLE[:1]), loaded_at="2026-11-30T11:00:00Z")
        self.assertFalse(folder.exists())
        self.assertIn("fecho", job.RESTRICTED_PARTS)
        removed = job.apply_retention(self.restricted, "2027-01-30", job.DEFAULTS["retention"])
        self.assertEqual(removed["discovery_runs"], 0)  # the erased one is already gone
        self.assertIn("fecho", removed)

    def test_closing_before_the_start_stays_out(self):
        # C2 (D115): the same practice rule holds for the closing; the conversation is from 2026-11-20. Only the first
        # person has `since`; the others, without it, have no cut
        self.publish_three()
        roster = tr.Roster(*(tr.person(p, others=[c], since="2026-11-21T08:00:00Z" if i == 0 else None)
                             for i, (p, c) in enumerate(zip(PEOPLE, ACCOUNTS))))
        r = self.run_job(roster=roster)
        self.assertEqual((r["closing"]["stored"], r["closing"]["reasons"]), (2, {"before_start": 1}))
        self.assertEqual(r["sources"]["practice"]["reasons"], {"before_start": 1})
        self.assertEqual({e["person_id"] for e in d.read_closing(self.run_folder())}, set(self.pids[1:]))

    def test_without_roster_the_closing_is_not_stored(self):
        self.publish_three()
        r = tr.Base.run_job(self, accounts={ACCOUNTS[0]: PEOPLE[0]}, restricted=self.restricted)  # the list, no roster
        self.assertNotIn("closing", r)
        self.assertFalse((self.restricted / "fecho").exists())


class Tables(unittest.TestCase):
    def test_english_names_start_without_previous_version(self):
        """The 2026-11-25 merge: the discovery tables changed names, so there is no previous version of them. The
        earlier `descoberta_candidato` (the D116 design) stays as it is: prepare neither drops nor uses it (recreating
        and dropping the earlier ones is in phase 8, with the product owner's OK)."""
        import tempfile
        import shutil
        for name in tp.DISCOVERY + tp.DISCOVERY_INDIVIDUAL:
            self.assertNotIn(name, tp.PREVIOUS_VERSIONS)
            self.assertNotIn(name, tp.OLDER_VERSIONS)
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        db_file = folder / "antes.db"
        c = sqlite3.connect(str(db_file))
        with c:
            c.execute("CREATE TABLE descoberta_candidato (grupo_id, publicado_como, ocorrencias_fecho)")
            c.execute("INSERT INTO descoberta_candidato VALUES ('g-1', 'visivel', 3)")
        c.close()
        sqlite.Adapter({"file": db_file}).prepare()
        c = sqlite3.connect(str(db_file))
        try:
            self.assertEqual(c.execute("SELECT * FROM descoberta_candidato").fetchall(), [("g-1", "visivel", 3)])
            self.assertEqual(c.execute("SELECT COUNT(*) FROM new_behavior").fetchall(), [(0,)])
        finally:
            c.close()

    def test_new_columns_in_both_lists(self):
        cols = [c for c, _ in tp.TABLES["new_behavior"][0]]
        self.assertEqual(cols, [c for c, _ in d.NEW_BEHAVIOR_COLUMNS])
        self.assertTrue({"closing_occurrences", "closing_good_occurrences", "closing_risky_occurrences"} <= set(cols))
        self.assertIn("closing", d.REASONS)
        self.assertEqual(d.REASONS, ("sample", "signal", "closing"))


class CriticalRiskHeld(tr.Base):
    """S2 of the D116 scope review: a critical-risk candidate does not go to the record with the paraphrase; it stays
    only in the conversation's count, with no type (`held_by_risk`). The load refuses the line (so does the BEP check,
    tested there); the job removes what the Installation hardened to critical before storing. Declared limit: the
    critical alert is not born from the closing."""

    def test_load_refuses_the_critical_with_the_paraphrase(self):
        p, s = PROJECTS[0], "s1"
        for risk_type in d.critical_types():
            with self.subTest(risk_type):
                text = conversation_file(p, s, {"risk_type": risk_type})
                with self.assertRaises(ValueError):
                    practice.to_closing(text, p, s, "x" * 64, SALT)
        # what the session uploads: only the count, with the held one and no type
        text = tr.jsonl_bytes(count_line(p, s, 0, patterns=1, held_by_risk=1))
        self.assertEqual(practice.to_closing(text, p, s, "x" * 64, SALT)["count"]["held_by_risk"], 1)
        self.assertNotIn("credential", text)

    def test_job_holds_what_the_installation_hardened(self):
        restricted = self.folder / "restrito"
        self.origin = tr.Origin({"projeto/" + PROJECTS[0]: [ACCOUNTS[0]]})
        irreversible = {"name": "apaga-sem-conferir", "action": "Apaga a planilha antiga sem abrir.",
                        "side": "risky", "risk_type": "unchecked_irreversible_action"}
        self.origin.publish({f"descoberta/{PROJECTS[0]}/s1.jsonl": conversation_file(PROJECTS[0], "s1", {},
                                                                                      irreversible)})
        r = self.run_job(roster=tr.Roster(tr.person(PEOPLE[0], others=[ACCOUNTS[0]])), restricted=restricted,
                         config={"discovery": {"risk": {"unchecked_irreversible_action": "critical"}}})
        self.assertEqual(r["closing"]["held_by_risk"], 1)
        entries = d.read_closing(d.run_dir(restricted, NOW))
        self.assertEqual([c["risk_type"] for c in entries[0]["candidates"]], ["none"])
        self.assertEqual((entries[0]["count"]["held_by_risk"], entries[0]["count"]["candidates"]), (1, 1))
        stored = json.dumps(entries, ensure_ascii=False)
        for raw in (irreversible["name"], irreversible["action"], "unchecked_irreversible_action"):
            self.assertNotIn(raw, stored)
        # and in the classifier: the critical one does not become a candidate (neither the critical variation nor the
        # alert is born from the closing)
        cands, count = d.closing_candidates(
            [{**entries[0], "candidates": entries[0]["candidates"]
              + [{"order": 2, **PARAPHRASE, "side": "risky", "risk_type": "credential"}]}], (), SALT)
        self.assertEqual((len(cands), count["held_by_risk"], count["session_held_by_risk"]), (1, 1, 1))


class ClosingDay(tr.Base):
    """S3 of the D116 scope review: the day of a closing conversation is the file's `day`; a run that only has the
    closing survives `retain` within the period and is removed after it (`_oldest_day` used to give `date.min`)."""

    def test_closing_run_lives_the_period_and_is_removed_after(self):
        restricted = self.folder / "restrito"
        self.origin = tr.Origin({"projeto/" + PROJECTS[0]: [ACCOUNTS[0]]})
        self.origin.publish({f"descoberta/{PROJECTS[0]}/s1.jsonl": conversation_file(PROJECTS[0], "s1")})
        self.run_job(roster=tr.Roster(tr.person(PEOPLE[0], others=[ACCOUNTS[0]])), restricted=restricted)
        run = d.run_dir(restricted, NOW)
        self.assertTrue(run.is_dir())
        self.assertEqual(job._oldest_day(run, restricted).isoformat(), "2026-11-20")  # the file's day
        period = job.DEFAULTS["retention"]
        self.assertEqual(job.apply_retention(restricted, "2026-12-20", period)["discovery_runs"], 0)  # 30 days: stays
        self.assertTrue(run.is_dir())
        self.assertEqual(job.apply_retention(restricted, "2026-12-21", period)["discovery_runs"], 1)  # 31: removed
        self.assertFalse(run.exists())

    def test_day_in_the_future_does_not_stretch_the_period(self):
        self.assertEqual(job._closing_day({"day": "2027-05-01"}, NOW), NOW[:10])
        self.assertEqual(job._closing_day({"day": "2026-11-20"}, NOW), "2026-11-20")
        self.assertEqual(job._closing_day({"day": "x"}, NOW), NOW[:10])


if __name__ == "__main__":
    unittest.main()

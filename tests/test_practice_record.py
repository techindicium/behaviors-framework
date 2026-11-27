"""D115, the practice test bridge: what the plugin publishes in pratica/<project>/<conversation>.jsonl, on the
practice branch of the record, loaded into the people tables by the job (`platform/people/practice.py`), with the
SQLite stub and an in-memory origin (the shape of the conduct's `Origin`). Made-up data.

- the file becomes `person-consolidated/1` with a null `ref` and the conversation through the HMAC; proficiency stays out;
- the owner is the account of the first author of the project branch; with no author, outside the roster (or the list)
  or outside the format, the file is refused with the code only, and the rest gets in;
- incremental: the same tip is not read again; a new tip only adds what is missing; `reread` reads everything again;
- closed: with no roster and no account list, nothing is read; the closed list is the test bridge without a roster;
- with a roster, an account in the person's `other_identities` leads to the pseudonym of the main identity;
- whoever asked to be erased does not get in through the practice.

D119: the record side (the check of the request, `conferir_pedido_da_conduta`) belongs to the BEP and is tested there,
against this repository's `pratica-registro/1` schema.
"""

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
from paths import PEOPLE, ROOT
sys.path.insert(0, str(PEOPLE))

import roster as roster_mod  # noqa: E402
import catalog  # noqa: E402
import contract  # noqa: E402
import job  # noqa: E402
import practice  # noqa: E402
from adapters import sqlite  # noqa: E402

SALT = b"sal-de-teste-da-pratica"
AS_OF = "2026-11-30"
NOW = "2026-11-30T09:00:00Z"
A = "pessoa-a@exemplo.invalid"
ACCOUNT_A, ACCOUNT_B = "conta-a", "conta-b"
PA = contract.person_id(A, SALT)
PROJ_A, PROJ_B = "resumo-semanal-ab12", "aviso-de-estoque-cd34"
CAT = catalog.load(None)



def practice_line(project, conversation, behavior=None, n=1, verdict="true", **override):
    comp = next(c for c in CAT if c["name"] == behavior) if behavior else CAT[0]
    l = {"schema": "practice-record/1", "project": project, "conversation": conversation,
         "judged_at": "2026-11-20T10:00:00Z", "day": "2026-11-20", "surface": "cowork",
         "source_type": "ready_verdicts", "bep_context": "yes", "rung": 2, "source_level": "N2", "language": "pt",
         "events": 40, "triggered_dimensions": [comp["dimension"]], "behavior": comp["name"],
         "dimension": comp["dimension"], "n": n, "verdict": verdict, "na_reason": "no_trigger" if verdict == "na"
         else None, "clause_id": None, "step": 2, "guided": True, "confirmed": True, "judged_by": "model",
         "catalog_version": comp["catalog_version"], "judge_version": "people-2.0", "judges": 1}
    l.update(override)
    return l


def jsonl_bytes(*lines):
    return "".join(json.dumps(l, ensure_ascii=False) + "\n" for l in lines)


class Origin:
    """The practice branch in memory: {commit: {path: text}} and the authors of each project branch."""

    def __init__(self, authors=None):
        self.commits, self.current, self.authors_of, self.read_paths = {}, None, dict(authors or {}), []

    def publish(self, files: dict) -> str:
        previous = dict(self.commits.get(self.current, {}))
        previous.update(files)
        self.current = f"{len(self.commits) + 1:040x}"
        self.commits[self.current] = previous
        return self.current

    def tip(self):
        return self.current

    def files(self, commit):
        return {c: f"blob-{c}" for c in self.commits[commit]}

    def read(self, commit, paths):
        self.read_paths += list(paths)
        return {c: self.commits[commit][c] for c in paths}

    def authors(self, branch):
        return [{"login": l, "name": "Alguém"} for l in self.authors_of.get(branch, [])]


class Roster(roster_mod.Roster):
    def __init__(self, *people):
        self.people = list(people)

    def read(self):
        return [dict(a) for a in self.people]


def person(identity, others=(), erase=None, since=None):
    return {"identity": identity, "other_identities": list(others), "team_id": "time-1", "since": since, "erase": erase}


def no_network(*a, **k):
    raise AssertionError("the job tried to use the network")


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.db = self.folder / "t.db"
        p = mock.patch.object(socket, "socket", no_network)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.origin = Origin({"projeto/" + PROJ_A: [ACCOUNT_A], "projeto/" + PROJ_B: [ACCOUNT_B, ACCOUNT_A]})

    def run_job(self, accounts=None, **k):
        k.setdefault("loaded_at", NOW)
        p = {"origin": self.origin}
        if accounts is not None:
            p["accounts"] = accounts
        return job.run(sqlite.Adapter({"file": self.db, "free_text": "no"}), as_of=AS_OF, salt=SALT, practice=p, **k)

    def query(self, sql):
        c = sqlite3.connect(str(self.db))
        try:
            return c.execute(sql).fetchall()
        finally:
            c.close()


class Conversion(unittest.TestCase):
    def test_file_becomes_consolidated_with_null_ref(self):
        text = jsonl_bytes(practice_line(PROJ_A, "s1"), practice_line(PROJ_A, "s1", n=2, verdict="na"))
        out = practice.to_consolidated(text, PROJ_A, "s1", PA, SALT)
        self.assertEqual(contract.validate_consolidated(out), [])
        self.assertEqual([l["type"] for l in out], ["conversation", "occurrence", "occurrence"])
        self.assertEqual(out[0]["conversation_id"], contract.conversation_id("s1", SALT))
        self.assertTrue(all(l.get("ref", None) is None for l in out[1:]))
        self.assertNotIn("proficiencia", json.dumps(out))
        self.assertNotIn("s1", json.dumps(out))  # the raw conversation id does not pass

    def test_proficiency_is_not_uploaded(self):
        # C4: proficiency left pratica-registro/1; a line carrying it is outside the schema and the file
        schema = (ROOT / "schemas" / "practice-record" / "1.schema.json").read_text(encoding="utf-8")
        self.assertNotIn("proficiencia", schema)
        text = jsonl_bytes(practice_line(PROJ_A, "s1", proficiencia=2))
        with self.assertRaises(ValueError):
            practice.to_consolidated(text, PROJ_A, "s1", PA, SALT)

    def test_out_of_format_fails_without_the_value(self):
        cases = {
            "extra field": jsonl_bytes(practice_line(PROJ_A, "s1", conta="alguem")),
            "another project": jsonl_bytes(practice_line(PROJ_B, "s1")),
            "conversation fields change": jsonl_bytes(practice_line(PROJ_A, "s1"),
                                                      practice_line(PROJ_A, "s1", n=2, day="2026-11-21")),
            "not json": "{ruim\n",
            "empty": "",
            "judge version out": jsonl_bytes(practice_line(PROJ_A, "s1", judge_version="outro-1")),
        }
        for name, text in cases.items():
            with self.subTest(name), self.assertRaises(ValueError) as e:
                practice.to_consolidated(text, PROJ_A, "s1", PA, SALT)
            self.assertNotIn("alguem", str(e.exception))

    def test_owner_is_the_first_author(self):
        self.assertEqual(practice.owner([{"login": "x"}, {"login": "y"}]), "x")
        self.assertIsNone(practice.owner([{"login": None, "name": "Sem conta"}]))
        self.assertIsNone(practice.owner([]))


class Load(Base):
    def test_closed_list_lets_in_and_refuses_by_code(self):
        self.origin.publish({
            f"pratica/{PROJ_A}/s1.jsonl": jsonl_bytes(practice_line(PROJ_A, "s1"),
                                                     practice_line(PROJ_A, "s1", n=2, verdict="na")),
            f"pratica/{PROJ_B}/s2.jsonl": jsonl_bytes(practice_line(PROJ_B, "s2")),  # owner B outside the list
            "pratica/sem-projeto/s3.jsonl": jsonl_bytes(practice_line(PROJ_A, "s3")),  # path outside the format
            f"pratica/{PROJ_A}/s4.jsonl": jsonl_bytes(practice_line(PROJ_B, "s4")),  # the path's project does not match
            "outra/coisa.txt": "nada",
        })
        r = self.run_job(accounts={ACCOUNT_A: A})
        f = r["sources"]["practice"]
        self.assertEqual(f["reasons"], {"outside_path": 1, "not_in_roster": 1, "outside_contract": 1})
        self.assertEqual(self.query("SELECT person_id, load_source, adapter FROM judged_conversation"),
                         [(PA, "practice", None)])
        self.assertEqual(self.query("SELECT COUNT(*), COUNT(event_ref) FROM person_behavior_observation"), [(2, 0)])
        text = json.dumps(r, ensure_ascii=False)
        for raw in (ACCOUNT_A, ACCOUNT_B, A, "s1", PROJ_A):
            self.assertNotIn(raw, text)

    def test_no_author_is_refused(self):
        self.origin.authors_of["projeto/" + PROJ_A] = []
        self.origin.publish({f"pratica/{PROJ_A}/s1.jsonl": jsonl_bytes(practice_line(PROJ_A, "s1"))})
        r = self.run_job(accounts={ACCOUNT_A: A})
        self.assertEqual(r["sources"]["practice"]["reasons"], {"no_author": 1})

    def test_incremental_by_the_tip(self):
        self.origin.publish({f"pratica/{PROJ_A}/s1.jsonl": jsonl_bytes(practice_line(PROJ_A, "s1"))})
        self.run_job(accounts={ACCOUNT_A: A})
        self.origin.read_paths.clear()
        r = self.run_job(accounts={ACCOUNT_A: A}, loaded_at="2026-11-30T10:00:00Z")
        self.assertTrue(r["sources"]["practice"]["skipped"])
        self.assertEqual(self.origin.read_paths, [])  # the same tip is not even read
        self.origin.publish({f"pratica/{PROJ_A}/s5.jsonl": jsonl_bytes(practice_line(PROJ_A, "s5"))})
        r = self.run_job(accounts={ACCOUNT_A: A}, loaded_at="2026-11-30T11:00:00Z")
        self.assertFalse(r["sources"]["practice"]["skipped"])
        self.assertEqual(self.query("SELECT COUNT(*) FROM judged_conversation"), [(2,)])
        r = self.run_job(accounts={ACCOUNT_A: A}, loaded_at="2026-11-30T12:00:00Z", reread=True)
        self.assertFalse(r["sources"]["practice"]["skipped"])
        self.assertEqual(self.query("SELECT COUNT(*) FROM judged_conversation"), [(2,)])

    def test_closed_without_roster_and_without_list(self):
        self.origin.publish({f"pratica/{PROJ_A}/s1.jsonl": jsonl_bytes(practice_line(PROJ_A, "s1"))})
        for accounts in (None, {}):
            with self.subTest(accounts=accounts), self.assertRaises(ValueError):
                self.run_job(accounts=accounts)
        self.assertEqual(self.origin.read_paths, [])

    def test_with_roster_the_account_in_other_identities(self):
        self.origin.publish({f"pratica/{PROJ_A}/s1.jsonl": jsonl_bytes(practice_line(PROJ_A, "s1"))})
        self.run_job(roster=Roster(person(A, others=[ACCOUNT_A])))
        self.assertEqual(self.query("SELECT person_id FROM judged_conversation"), [(PA,)])

    def test_conversation_before_the_start_stays_out(self):
        # C2 (D115), the module side: with the roster's `since`, a conversation day before its day is refused; the
        # same day gets in
        self.origin.publish({f"pratica/{PROJ_A}/s1.jsonl": jsonl_bytes(practice_line(PROJ_A, "s1")),
                             f"pratica/{PROJ_A}/s2.jsonl": jsonl_bytes(practice_line(PROJ_A, "s2", day="2026-11-21"))})
        r = self.run_job(roster=Roster(person(A, others=[ACCOUNT_A], since="2026-11-21T15:00:00Z")))
        self.assertEqual(r["sources"]["practice"]["reasons"], {"before_start": 1})
        self.assertEqual(self.query("SELECT COUNT(*) FROM judged_conversation"), [(1,)])
        self.assertIn("before_start", practice.REASONS)

    def test_without_since_both_get_in(self):
        self.origin.publish({f"pratica/{PROJ_A}/s1.jsonl": jsonl_bytes(practice_line(PROJ_A, "s1")),
                             f"pratica/{PROJ_A}/s2.jsonl": jsonl_bytes(practice_line(PROJ_A, "s2", day="2026-11-21"))})
        r = self.run_job(roster=Roster(person(A, others=[ACCOUNT_A])))
        self.assertEqual(r["sources"]["practice"]["reasons"], {})
        self.assertEqual(self.query("SELECT COUNT(*) FROM judged_conversation"), [(2,)])

    def test_day_rule(self):
        since = {"x": "2026-11-21T15:00:00Z"}.get
        self.assertTrue(practice.before_start("2026-11-20", "x", since))
        self.assertFalse(practice.before_start("2026-11-21", "x", since))
        self.assertFalse(practice.before_start("2026-11-20", "y", since))  # without the person's `since`, no cut
        self.assertTrue(practice.before_start("ruim", "x", since))
        self.assertFalse(practice.before_start("2026-11-20", "x", None))  # the closed list: no cut

    def test_whoever_asked_to_be_erased_does_not_get_in(self):
        self.origin.publish({f"pratica/{PROJ_A}/s1.jsonl": jsonl_bytes(practice_line(PROJ_A, "s1"))})
        r = self.run_job(roster=Roster(person(A, others=[ACCOUNT_A], erase="2026-11-29")))
        self.assertNotIn("failures", r)  # the roster ran: "nothing got in" is due to the erasure, not to a refusal of it
        self.assertEqual(r["sources"]["practice"]["reasons"], {"not_in_roster": 1})
        self.assertEqual(self.query("SELECT COUNT(*) FROM judged_conversation"), [(0,)])

    def test_origin_failure_becomes_only_the_type(self):
        class Broken(Origin):
            def tip(self):
                raise OSError(f"falhou em {ACCOUNT_A}")
        self.origin = Broken()
        r = self.run_job(accounts={ACCOUNT_A: A})
        self.assertEqual(r["failures"]["practice"], "OSError")
        self.assertNotIn(ACCOUNT_A, json.dumps(r))


class ServiceOrigin(unittest.TestCase):
    """`origin_github.py` with the fake transport: the reads, the authors and the failures, without the token in the
    message."""

    def setUp(self):
        from adapters import origin_github
        self.og = origin_github
        p = mock.patch.dict("os.environ", {"BEHAVIORS_TEST_TOKEN": "tok-secreto"})
        p.start()
        self.addCleanup(p.stop)
        text = jsonl_bytes(practice_line(PROJ_A, "s1"))
        import base64
        self.responses = {
            "": (200, b"{}"),
            "git/ref/heads/ramo-da-pratica": (200, json.dumps({"object": {"sha": "a" * 40}}).encode()),
            f"git/commits/{'a' * 40}": (200, json.dumps({"tree": {"sha": "b" * 40}}).encode()),
            f"git/trees/{'b' * 40}?recursive=1": (200, json.dumps({"tree": [
                {"path": f"pratica/{PROJ_A}/s1.jsonl", "type": "blob", "mode": "100644", "sha": "c" * 40}]}).encode()),
            f"git/blobs/{'c' * 40}": (200, json.dumps({"content": base64.b64encode(text.encode()).decode()}).encode()),
            f"commits?sha=projeto%2F{PROJ_A}&per_page=100&page=1": (200, json.dumps([
                {"author": {"login": ACCOUNT_B}, "commit": {"author": {"name": "B"}}},
                {"author": {"login": ACCOUNT_A}, "commit": {"author": {"name": "A"}}}]).encode()),
        }
        self.requests = []

    def transport(self, url, headers):
        self.requests.append(headers["Authorization"])
        path = url.split(f"/repos/dono/registro", 1)[1].lstrip("/")
        return self.responses.get(path, (404, b"{}"))

    def origin(self):
        return self.og.Origin("dono/registro", "ramo-da-pratica", "BEHAVIORS_TEST_TOKEN", transport=self.transport)

    def test_reads_the_branch_and_the_owner(self):
        o = self.origin()
        tip = o.tip()
        self.assertEqual(list(o.files(tip)), [f"pratica/{PROJ_A}/s1.jsonl"])
        lines, refusals = practice.read(o, practice.identities_from_list({ACCOUNT_A: A}), SALT)
        self.assertEqual((len(lines), refusals), (2, []))
        self.assertEqual(o.authors("projeto/outro-proj-zz99"), [])  # a branch that does not exist: no author
        self.assertTrue(all(a == "Bearer tok-secreto" for a in self.requests))

    def test_failures_without_the_token(self):
        cases = {"no access": ("", (403, b"{}")), "truncated tree": (f"git/trees/{'b' * 40}?recursive=1",
                                                                      (200, b'{"truncated": true, "tree": []}'))}
        for name, (path, response) in cases.items():
            with self.subTest(name):
                self.responses[path] = response
                with self.assertRaises(self.og.OriginError) as e:
                    o = self.origin()
                    o.files(o.tip())
                self.assertNotIn("tok-secreto", str(e.exception))
                self.setUp()

    def test_refused_formats(self):
        for repo, ref, var in (("sem-barra", "r", "V"), ("d/n", "-r", "V"), ("d/n", "r", "minuscula")):
            with self.subTest(repo=repo, ref=ref, var=var), self.assertRaises(ValueError):
                self.og.Origin(repo, ref, var)


class PlatformJob(unittest.TestCase):
    """The job's entry point: the practice only turns on with everything; the token stays in the environment only
    during the load."""

    def setUp(self):
        from adapters import databricks_job
        self.dj = databricks_job
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.accounts = self.folder / "contas.json"
        self.accounts.write_bytes(json.dumps({ACCOUNT_A: A}).encode("utf-8"))

    def args(self, *extra):
        return self.dj.parse_args(["--catalog", "c", "--schema", "s", *extra])

    def complete(self):
        return self.args("--practice-repo", "dono/registro", "--practice-branch", "ramo", "--practice-accounts",
                         str(self.accounts), "--secret-store", "cofre",
                         "--token-key", "chave-t", "--salt-key", "chave-s")

    @staticmethod
    def vault(scope, key):
        return {"chave-t": " tok-secreto\n", "chave-s": "sal-secreto"}[key]

    def test_off_without_repo(self):
        self.assertEqual(self.dj.connect_practice(self.args(), None), (None, None, None))

    def test_one_missing_parameter_does_not_turn_on(self):
        a = self.complete()
        a.salt_key = ""
        with self.assertRaisesRegex(ValueError, "salt_key"):
            self.dj.connect_practice(a, self.vault)
        with self.assertRaisesRegex(ValueError, "cofre"):
            self.dj.connect_practice(self.complete(), None)

    def test_token_only_during_the_load(self):
        seen = {}

        def load(destination, **k):
            seen["token"] = __import__("os").environ.get(self.dj.TOKEN_VARIABLE)
            seen["salt"], seen["accounts"] = k["salt"], k["practice"]["accounts"]
            raise RuntimeError("tok-secreto")
        with mock.patch.object(self.dj.job, "run", load), \
                mock.patch.object(self.dj.databricks, "Adapter", lambda *a, **k: object()):
            r = self.dj.run(self.complete(), object(), self.vault)
        self.assertEqual(seen, {"token": "tok-secreto", "salt": b"sal-secreto", "accounts": {ACCOUNT_A: A}})
        self.assertEqual(r, {"failure": "load: RuntimeError"})
        self.assertNotIn(self.dj.TOKEN_VARIABLE, __import__("os").environ)

    def test_secret_with_control_characters_is_refused(self):
        for bad in ("", "  ", "a\x01b", None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.dj.clean_secret(bad)


class ValidFile(unittest.TestCase):
    """The half of the contract that lives here (D119): the file the BEP record accepts becomes consolidated with no
    refusal. The other half, the check in the record, is tested in the BEP with these same lines."""

    def test_valid_file_becomes_consolidated(self):
        text = jsonl_bytes(practice_line(PROJ_A, "s1"), practice_line(PROJ_A, "s1", n=2, verdict="na"),
                           practice_line(PROJ_A, "s1", n=3, verdict="false", clause_id="modos:1"))
        self.assertEqual(len(practice.to_consolidated(text, PROJ_A, "s1", PA, SALT)), 4)


if __name__ == "__main__":
    unittest.main()

"""The job builds the source from the configuration and reads the salt whenever there is a person to pseudonymize.

- `job.run` with no `sources` and with `config["telemetry"]` collects through the configured adapter, only for people
  in the roster (made-up events in the documented format of Claude's telemetry:
  https://code.claude.com/docs/en/monitoring-usage);
- a telemetry configuration out of format fails only the collection (`failures.collection`): the roster, erasure and
  purge run; a language outside the list refuses the run;
- the salt: read from the environment with the roster or the practice; without it, the roster fails closed;
- the platform entry point: `--roster` and `--telemetry` turn on the collection, the salt comes from the vault, and
  telemetry without the roster does not turn on.
No network, no clock, made-up identities only.
"""

from __future__ import annotations

import json
import shutil
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE, ROOT
sys.path.insert(0, str(PEOPLE))
sys.path.insert(0, str(ROOT / "tests"))

import roster as roster_module  # noqa: E402
import contract  # noqa: E402
import job  # noqa: E402
from adapters import sqlite  # noqa: E402
from sources import config  # noqa: E402
from test_monitoring_files import A, B, B_UTTERANCE, S1, S3, conversation_with_text  # noqa: E402

SALT = b"sal-de-teste-do-job-da-telemetria"
AS_OF = "2026-11-30"
NOW = "2026-11-30T09:00:00Z"


def person(identity):
    return {"identity": identity, "other_identities": [], "team_id": "time-1", "since": None, "erase": None}


class Roster(roster_module.Roster):
    def __init__(self, *people):
        self.people = list(people)

    def read(self):
        return [dict(p) for p in self.people]


def no_network(*a, **k):
    raise AssertionError("the job tried to use the network")


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)
        p = mock.patch.object(socket, "socket", no_network)
        p.start()
        self.addCleanup(p.stop)
        self.events = self.folder / "eventos"
        self.events.mkdir()
        (self.events / "logs.json").write_bytes(b"".join(
            json.dumps(l).encode("utf-8") + b"\n"
            for l in conversation_with_text(S1, A) + conversation_with_text(S3, B, 5, B_UTTERANCE)))
        self.restricted = self.folder / "restrito"
        self.db_file = self.folder / "t.db"
        self.conf = {"adapter": "otlp_file", "params": {"folder": str(self.events)}}

    def destination(self):
        return sqlite.Adapter({"file": self.db_file, "free_text": "no"})


class SourceFromConfiguration(Base):
    def test_collects_only_people_in_the_roster(self):
        r = job.run(self.destination(), as_of=AS_OF, loaded_at=NOW, salt=SALT, restricted=self.restricted,
                    roster=Roster(person(A)), config={"telemetry": self.conf})
        summary = r["collection"]["sources"]["collection:telemetry"]
        self.assertEqual((summary["collected"], r["collection"]["to_judge"]), (1, 1))
        files = list(self.restricted.rglob("*.jsonl"))
        self.assertEqual([a.stem for a in files], [contract.conversation_id(S1, SALT)])
        content = files[0].read_bytes().decode("utf-8")
        self.assertNotIn(B_UTTERANCE, content)
        self.assertNotIn(A, content)
        self.assertIn("assistant_message", content)
        self.assertNotIn(A, json.dumps(r))

    def test_given_sources_prevail_over_the_configuration(self):
        r = job.run(self.destination(), as_of=AS_OF, loaded_at=NOW, salt=SALT, restricted=self.restricted,
                    roster=Roster(person(A)), sources=[], config={"telemetry": self.conf})
        # empty = no sources given: the configuration holds
        self.assertIn("collection:telemetry", r["collection"]["sources"])

    def test_configuration_out_of_format_fails_only_the_collection(self):
        """A refused telemetry does not bring the run down; the roster, erasure and purge run."""
        for conf in ({"adapter": "nao_existe"}, {"adapter": "otlp_file", "fora": 1},
                     {"adapter": "generic", "mapping": str(self.folder / "nao-existe.json")}):
            with self.subTest(conf=conf):
                r = job.run(self.destination(), as_of=AS_OF, loaded_at=NOW, salt=SALT, roster=Roster(person(A)),
                            config={"telemetry": conf})
                self.assertIn(r["failures"]["collection"], ("ConfigRejected", "FileNotFoundError"))
                self.assertNotIn("collection", r)
                self.assertEqual(r["roster"]["in_scope"], 1)
                self.assertIn("purge", r)
                self.assertNotIn(str(self.folder), json.dumps(r))

    def test_erasure_runs_with_the_telemetry_refused(self):
        job.run(self.destination(), as_of=AS_OF, loaded_at=NOW, salt=SALT, restricted=self.restricted,
                roster=Roster(person(A)), config={"telemetry": self.conf})
        folder_of_a = self.restricted / "conversas" / AS_OF / contract.person_id(A, SALT)
        self.assertTrue(folder_of_a.is_dir())
        r = job.run(self.destination(), as_of=AS_OF, loaded_at="2026-11-30T10:00:00Z", salt=SALT,
                    restricted=self.restricted, roster=Roster(dict(person(A), erase="2026-11-30")),
                    config={"telemetry": {"adapter": "nao_existe"}})
        self.assertEqual(r["failures"]["collection"], "ConfigRejected")
        self.assertEqual(r["roster"]["erase_requests"], 1)
        self.assertGreaterEqual(r["roster"]["restricted_folders_erased"], 1)
        self.assertFalse(folder_of_a.exists())

    def test_unknown_language_is_refused(self):
        with self.assertRaises(ValueError):
            job.run(self.destination(), as_of=AS_OF, loaded_at=NOW, salt=SALT, roster=Roster(person(A)),
                    config={"telemetry": self.conf, "language": "fr"})


class Salt(Base):
    def test_needs_salt(self):
        self.assertTrue(job.needs_salt(Roster(), None))
        self.assertTrue(job.needs_salt(None, {"origin": object()}))
        self.assertFalse(job.needs_salt(None, None))

    def test_salt_from_the_environment_with_the_roster(self):
        with mock.patch.dict("os.environ", {roster_module.SALT_VARIABLE: SALT.decode()}, clear=True):
            r = job.run(self.destination(), as_of=AS_OF, loaded_at=NOW, restricted=self.restricted,
                        roster=Roster(person(A)), config={"telemetry": self.conf})
        self.assertEqual(r["collection"]["sources"]["collection:telemetry"]["collected"], 1)
        self.assertTrue((self.restricted / "conversas" / AS_OF / contract.person_id(A, SALT)).is_dir())

    def test_without_salt_the_roster_fails_closed_and_nothing_is_collected(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            r = job.run(self.destination(), as_of=AS_OF, loaded_at=NOW, restricted=self.restricted,
                        roster=Roster(person(A)), config={"telemetry": self.conf})
        self.assertEqual(r["failures"]["roster"], "RosterRejected")
        self.assertNotIn("collection", r)
        self.assertFalse(list(self.restricted.rglob("*.jsonl")))

    def test_without_a_person_the_salt_is_not_read(self):
        with mock.patch.object(roster_module, "read_salt", side_effect=AssertionError("should not read the salt")):
            r = job.run(self.destination(), as_of=AS_OF, loaded_at=NOW, synthetic_spec="7:3")
        self.assertNotIn("failures", r)


class PlatformEntryPoint(Base):
    def setUp(self):
        super().setUp()
        from adapters import databricks_job
        self.dj = databricks_job
        self.roster_file = self.folder / "cadastro.json"
        self.roster_file.write_bytes(json.dumps([person(A)]).encode("utf-8"))
        self.telemetry_file = self.folder / "telemetria.json"
        self.telemetry_file.write_bytes(json.dumps({"telemetry": self.conf}).encode("utf-8"))

    def args(self, *extra):
        return self.dj.parse_args(["--catalog", "c", "--schema", "s", *extra])

    @staticmethod
    def vault(scope, key):
        return {"chave-s": "sal-do-cofre"}[key]

    def test_empty_arguments_leave_the_collection_out(self):
        self.assertEqual(self.dj.connect_collection(self.args()), (None, None))

    def test_telemetry_without_roster_does_not_turn_on(self):
        with self.assertRaises(ValueError):
            self.dj.connect_collection(self.args("--telemetry", str(self.telemetry_file)))

    def test_relative_mapping_starts_from_the_file_s_folder(self):
        self.telemetry_file.write_bytes(json.dumps({"adapter": "generic", "mapping": "mapa.json"}).encode("utf-8"))
        conf = config.read(self.telemetry_file)
        self.assertEqual(Path(conf["mapping"]), self.folder / "mapa.json")

    def test_roster_and_telemetry_reach_the_job_with_the_vault_salt(self):
        seen = {}

        def load(destination, **k):
            seen.update(salt=k["salt"], roster=k["roster"].read(), telemetry=k["config"]["telemetry"])
            return {"ok": True}
        a = self.args("--roster", str(self.roster_file), "--telemetry", str(self.telemetry_file),
                      "--secret-store", "cofre", "--salt-key", "chave-s")
        with mock.patch.object(self.dj.job, "run", load), \
                mock.patch.object(self.dj.databricks, "Adapter", lambda *x, **y: object()):
            r = self.dj.run(a, object(), self.vault)
        self.assertEqual(r, {"ok": True})
        self.assertEqual(seen, {"salt": b"sal-do-cofre", "roster": [person(A)], "telemetry": self.conf})
        self.assertNotIn("cadastro.json", repr(self.dj.roster_mod.FileRoster(str(self.roster_file))))

    def test_roster_without_the_vault_fails_before_reading(self):
        a = self.args("--roster", str(self.roster_file))
        with mock.patch.object(self.dj.job, "run", side_effect=AssertionError("should not run")), \
                mock.patch.object(self.dj.databricks, "Adapter", lambda *x, **y: object()):
            r = self.dj.run(a, object(), None)
        self.assertEqual(r, {"failure": "connect collection: ValueError"})

    def test_unreadable_roster_is_refused_without_the_path(self):
        self.roster_file.write_bytes(b"nao e json")
        with self.assertRaises(roster_module.RosterRejected) as e:
            roster_module.FileRoster(str(self.roster_file)).read()
        self.assertNotIn(str(self.folder), str(e.exception))


if __name__ == "__main__":
    unittest.main()

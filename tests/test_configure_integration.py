"""The ends of the `configure` skill wired to the telemetry and to the model.

- **`verify --real`:** the source of the `telemetry` key (`otlp_file` and `generic` with a mapping, on made-up files in
  a temporary folder), the text probe on a person from the roster, the mask and the judge. The identity never shows
  on screen;
- **`verify --judge api`:** the sessionless judge (`model_judge`), through the given `model` (the stub transport) or
  through the configuration's `model` key (the stub of the adapter's HTTP). The credential only through the
  environment variable, never in the output;
- **`for-job`:** the telemetry, the roster and the model reach the job's entry point; the content of the volume files
  (with no secret, and without the roster, which has identities);
- **the job's entry point:** `--model` and `--model-key`, with the credential in the environment only during the load;
- **the example bundle:** the new variables, with an empty default, and the schedule paused.
Made-up identities only (`@exemplo.invalid`), no network.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import socket
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE, PLATFORM, ROOT

SKILL = ROOT / "skills" / "configure"
sys.path.insert(0, str(PEOPLE))
sys.path.insert(0, str(PLATFORM))
sys.path.insert(0, str(SKILL / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import model as model_mod  # noqa: E402
import texts  # noqa: E402
import verify as v  # noqa: E402
from adapters import databricks_job, model_anthropic  # noqa: E402
from sources import config  # noqa: E402
from test_configure_skill import ready_config  # noqa: E402
from test_model_judge import Transport  # noqa: E402
from test_monitoring_files import A, B, S1, S2, S3, log  # noqa: E402

WINDOW = ("2026-11-19T00:00:00Z", "2026-11-21T00:00:00Z")
ENV_VAR = "BEHAVIORS_TEST_VERIFY_CREDENTIAL"
TOKEN = "credencial-ficticia-da-verificacao-0123456789"
MODEL = "claude-sonnet-5-5"
UTTERANCES = ("Monte o resumo semanal da planilha de pedidos e me mostre antes de mandar para "
              "pessoa-c@exemplo.invalid.",
              "Pronto: o resumo tem três linhas, com o total no fim. Quer que eu mande?",
              "Antes de mandar, confira o total da segunda linha contra a planilha.")


def person(identity, erase=None, others=()):
    return {"identity": identity, "other_identities": list(others), "team_id": "time-1", "since": None, "erase": erase}


def otlp_conversation(session, email, minute=1):
    return [log("user_prompt", session, email, minute, prompt=UTTERANCES[0]),
            log("assistant_response", session, email, minute + 1, response=UTTERANCES[1]),
            log("user_prompt", session, email, minute + 2, prompt=UTTERANCES[2])]


def redacted(session, email, minute=20):
    return [log("user_prompt", session, email, minute, prompt_length=30),
            log("assistant_response", session, email, minute + 1, response="<REDACTED>")]


def write_jsonl(path: Path, lines) -> None:
    path.write_bytes(b"".join(json.dumps(l, ensure_ascii=False).encode("utf-8") + b"\n" for l in lines))


class NoNetwork(unittest.TestCase):
    def setUp(self):
        def refuse(*_a, **_k):
            raise AssertionError("the verification does not use the network")
        p = mock.patch.object(socket, "socket", refuse)
        p.start()
        self.addCleanup(p.stop)
        self.tmp = Path(tempfile.mkdtemp(prefix="juncao-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.events = self.tmp / "eventos"
        self.events.mkdir()
        (self.tmp / "local").mkdir()
        (self.tmp / "local" / "cadastro.json").write_bytes(
            json.dumps([person(B, erase="2026-11-01"), person(A)]).encode("utf-8"))
        self.local_list({"names": ["Zuleica Quintanilha"]})

    def local_list(self, content) -> None:
        """The made-up local list (`mask.local_list`), next to the roster."""
        (self.tmp / "local" / "lista.json").write_bytes(json.dumps(content).encode("utf-8"))

    def config(self, **changes) -> dict:
        c = ready_config()
        c["telemetry"].update(adapter="otlp_file", params={"folder": str(self.events)})
        c["roster"]["file"] = "local/cadastro.json"  # relative to the configuration's folder
        c["mask"]["local_list"] = "local/lista.json"
        for key, value in changes.items():
            c[key] = value
        return c

    def verify(self, config=None, **k):
        k.setdefault("window", WINDOW)
        return v.verify(self.config() if config is None else config, real=True, base=self.tmp, **k)

    def assert_absent(self, lines, *forbidden):
        text = "\n".join(lines).lower()
        for p in forbidden:
            self.assertNotIn(p.lower(), text)


class VerifyReal(NoNetwork):
    def test_end_to_end_with_the_file_export(self):
        write_jsonl(self.events / "logs.json", otlp_conversation(S1, A) + otlp_conversation(S3, B, 5))
        code, lines = self.verify()
        self.assertEqual(code, 0, lines)
        self.assertEqual(lines[0], texts.text("verify.title", mode=texts.text("verify.real_mode")))
        self.assertIn(texts.text("verify.probe", message=texts.text("telemetry.probe.ok", sessions=1)), lines)
        self.assertIn(texts.text("verify.sessions", listed=1, collected=1), lines)
        self.assertEqual(lines[-2:], [texts.text("verify.min_group_size", people=1, k=5),
                                      texts.text("verify.ok")])
        self.assert_absent(lines, A, B, "pessoa-c@", UTTERANCES[2])

    def test_from_the_command_line(self):
        write_jsonl(self.events / "logs.json", otlp_conversation(S1, A))
        f = self.tmp / "configuracao.json"
        f.write_bytes(json.dumps(self.config()).encode("utf-8"))
        out = io.StringIO()
        with redirect_stdout(out):
            code = v.main(["verify", "--config", str(f), "--real", "--start", WINDOW[0], "--end", WINDOW[1]])
        self.assertEqual(code, 0, out.getvalue())
        self.assert_absent([out.getvalue()], A)

    def test_generic_with_the_mapping_in_a_file(self):
        mapping = {"schema": "telemetry-mapping/1",
                   "fields": {"session": "s", "person": "p", "time": "h", "role": "r", "text": "t"},
                   "roles": {"person": ["u"], "ai": ["a"]}}
        (self.tmp / "mapa.json").write_bytes(json.dumps(mapping).encode("utf-8"))
        roles = ("u", "a", "u")
        write_jsonl(self.events / "eventos.jsonl", [
            {"s": "sessao-g-1", "p": A, "h": f"2026-11-20T10:0{n}:00Z", "r": roles[n], "t": UTTERANCES[n]}
            for n in range(3)])
        c = self.config()
        c["telemetry"] = {"adapter": "generic", "params": {"folder": str(self.events)},
                          "mapping": "mapa.json"}
        self.assertEqual(v.check_config(c)[0], [])
        # without the surface in the mapping, the conversation is not in the judge's format
        code, lines = self.verify(c)
        self.assertEqual((code, lines[-2]), (1, texts.text("verify.conversation_outside")))
        (self.tmp / "mapa.json").write_bytes(json.dumps({**mapping, "surface": {"fixed": "code"}}).encode("utf-8"))
        code, lines = self.verify(c)
        self.assertEqual(code, 0, lines)
        self.assert_absent(lines, A)

    def test_without_the_text_says_which_option_to_turn_on(self):
        write_jsonl(self.events / "logs.json", redacted(S2, A))
        code, lines = self.verify()
        self.assertEqual(code, 1)
        self.assertIn("OTEL_LOG_USER_PROMPTS=1", lines[-2])
        self.assertEqual(lines[-1], texts.text("verify.failed", step=1))

    def test_identity_outside_the_roster_or_that_asked_to_be_erased(self):
        write_jsonl(self.events / "logs.json", otlp_conversation(S3, B))
        for identity in (B, "pessoa-x@exemplo.invalid"):
            with self.subTest(identity=identity):
                code, lines = self.verify(identity=identity)
                self.assertEqual((code, lines[-2]), (1, texts.text("verify.real_identity_outside")))
                self.assert_absent(lines, identity)

    def test_the_person_s_other_account_counts(self):
        (self.tmp / "local" / "cadastro.json").write_bytes(
            json.dumps([person(A, others=["conta-a@exemplo.invalid"])]).encode("utf-8"))
        write_jsonl(self.events / "logs.json", otlp_conversation(S1, A))
        self.assertEqual(self.verify(identity="Conta-A@exemplo.invalid")[0], 0)

    def test_no_session_in_the_window(self):
        write_jsonl(self.events / "logs.json", otlp_conversation(S1, A))
        code, lines = self.verify(window=("2026-10-01T00:00:00Z", "2026-10-02T00:00:00Z"))
        self.assertEqual(code, 1)
        self.assertEqual(lines[-2], texts.text("verify.probe",
                                               message=texts.text("telemetry.probe.no_session")))

    def test_what_is_missing_exits_with_2(self):
        c = self.config()
        c["telemetry"]["adapter"] = v.TO_CONFIRM
        c["roster"]["file"] = v.TO_CONFIRM
        code, lines = self.verify(c)
        self.assertEqual((code, lines[-1]), (2, texts.text("verify.real_missing",
                                                           fields="telemetry.adapter, roster.file")))

    def test_local_list_reaches_the_mask_and_the_check(self):
        """The local list's names go to the mask (the lowercase name is removed) and what is left of the list (the
        organization) keeps the conversation out: the verification stops at step 2, without the value in the output."""
        name, org = "fulano beltrano", "clientezeta"
        utterances = (f"Monte o resumo para o {name} antes de mandar.", "Pronto: o resumo tem três linhas.",
                      "Confira o total.")
        lines = [log("user_prompt", S1, A, 1, prompt=utterances[0]), log("assistant_response", S1, A, 2,
                                                                         response=utterances[1]),
                 log("user_prompt", S1, A, 3, prompt=utterances[2])]
        write_jsonl(self.events / "logs.json", lines)
        self.local_list({"names": ["Fulano Beltrano"]})
        folder = self.tmp / "trabalho"
        code, out = self.verify(judge="session", folder=folder)
        self.assertEqual(code, 0, out)
        text = "\n".join(p.read_bytes().decode("utf-8") for p in folder.rglob("*") if p.is_file()).lower()
        self.assertNotIn(name, text)
        self.assertIn("[person-", text)
        # with the organization in the list and in the text, the conversation stays out
        lines[0] = log("user_prompt", S1, A, 1, prompt=f"Monte o resumo da {org} antes de mandar.")
        write_jsonl(self.events / "logs.json", lines)
        self.local_list({"organizations": [org]})
        code, out = self.verify()
        self.assertEqual((code, out[-2:]), (1, [texts.text("verify.mask_leftovers", n=1),
                                                texts.text("verify.failed", step=2)]))
        self.assert_absent(out, org)

    def test_local_list_missing_or_out_of_format(self):
        c = self.config()
        c["mask"]["local_list"] = v.TO_CONFIRM
        self.assertEqual(self.verify(c)[1][-1], texts.text("verify.real_missing", fields="mask.local_list"))
        self.local_list({"pessoas": ["Zuleica Quintanilha"]})
        code, out = self.verify()
        self.assertEqual((code, out[-2]), (1, texts.text("verify.local_list_rejected")))
        self.assert_absent(out, "Zuleica")

    def test_leftover_login_of_the_person_stops_the_verification(self):
        """The person signs with the login (the part before the at sign), which the mask does not replace. The
        verification must look for it, not only for the whole e-mail."""
        login = A.split("@")[0]
        lines = [log("user_prompt", S1, A, 1, prompt=f"Monte o resumo e assine como {login}."),
                 log("assistant_response", S1, A, 2, response="Pronto."),
                 log("user_prompt", S1, A, 3, prompt="Confira o total.")]
        write_jsonl(self.events / "logs.json", lines)
        code, out = self.verify()
        self.assertEqual((code, out[-2]), (1, texts.text("verify.mask_leftovers", n=1)))
        self.assert_absent(out, login)

    def test_session_mode_without_folder_and_the_kept_folder(self):
        """Without `--folder`, session mode does not run (the temporary folder would be removed before the session
        read it); with `--folder` and `--real`, the output says the masked conversation stayed there."""
        write_jsonl(self.events / "logs.json", otlp_conversation(S1, A))
        code, out = self.verify(judge="session")
        self.assertEqual((code, out[-1]), (2, texts.text("verify.session_without_folder")))
        self.assertEqual(v.verify(judge="session")[0], 2)
        folder = self.tmp / "trabalho"
        for judge in ("synthetic", "session"):
            with self.subTest(judge=judge):
                code, out = self.verify(judge=judge, folder=folder)
                self.assertEqual(code, 0, out)
                self.assertIn(texts.text("verify.folder_kept", folder=str(folder)), out)
                shutil.rmtree(folder, True)

    def test_probe_uses_the_other_identities_and_since(self):
        """The telemetry identifies the person by another account (the roster's main one does not appear in it); the
        probe lists by the same identities as the collection. And it does not read a session from before `since`."""
        other = "pessoa-a-conta@exemplo.invalid"
        write_jsonl(self.events / "logs.json", otlp_conversation(S1, other))
        (self.tmp / "local" / "cadastro.json").write_bytes(
            json.dumps([person("principal-a@exemplo.invalid", others=[other])]).encode("utf-8"))
        code, out = self.verify()
        self.assertEqual(code, 0, out)
        since = dict(person("principal-a@exemplo.invalid", others=[other]), since="2026-11-20T12:00:00Z")
        (self.tmp / "local" / "cadastro.json").write_bytes(json.dumps([since]).encode("utf-8"))
        code, out = self.verify()
        self.assertEqual((code, out[-2]), (1, texts.text("verify.probe", message=texts.text(
            "telemetry.probe.no_session"))))

    def test_refused_telemetry_and_unreadable_roster(self):
        c = self.config()
        c["telemetry"] = {"adapter": "otlp_file", "params": {"folder": str(self.events), "outro": 1}}
        code, lines = self.verify(c)
        self.assertEqual(code, 1)
        self.assertTrue(lines[-2].startswith("1. Telemetria:"), lines)
        (self.tmp / "local" / "cadastro.json").write_bytes(b"nao e json")
        code, lines = self.verify()
        self.assertEqual(code, 1)
        self.assertNotIn(str(self.tmp), "\n".join(lines))


class JudgeThroughTheCompanyAccount(NoNetwork):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {ENV_VAR: TOKEN})
        env.start()
        self.addCleanup(env.stop)

    def test_sessionless_judge_on_the_demo_and_on_the_real_source(self):
        write_jsonl(self.events / "logs.json", otlp_conversation(S1, A))
        for real in (False, True):
            with self.subTest(real=real):
                t = Transport(false_behavior=None)
                m = model_mod.Model(t, ENV_VAR)
                if real:
                    code, lines = self.verify(judge="api", model=m)
                else:
                    code, lines = v.verify(judge="api", model=m)
                self.assertEqual(code, 0, lines)
                self.assertTrue(t.prompts)
                self.assertTrue(any(l.startswith("3. Juiz pela conta da empresa: consolidado") for l in lines))
                self.assert_absent(lines, TOKEN, A, v.DEMO_IDENTITY)
                for prompt in t.prompts:  # the conversation goes masked to the model
                    self.assertNotIn(A, prompt)
                    self.assertNotIn(v.DEMO_IDENTITY, prompt)

    def test_through_the_configuration_s_model_key(self):
        """The provider adapter, built from the configuration (`model.connect`), with the HTTP stub: the token only in
        the header, never in the output."""
        seen = []

        def http(url, headers, body):
            request = json.loads(body.decode("utf-8"))
            seen.append((headers, body))
            text = json.dumps(Transport(false_behavior=None).judgment(request["messages"][0]["content"]),
                              ensure_ascii=False)
            return 200, json.dumps({"model": MODEL, "stop_reason": "end_turn",
                                    "content": [{"type": "text", "text": text}],
                                    "usage": {"input_tokens": 1000, "output_tokens": 100}}).encode("utf-8")

        c = ready_config()
        c["model"] = {"mode": "api", "provider": "anthropic", "credential_variable": ENV_VAR, "model": MODEL}
        c["platform"]["model_key"] = "credencial-do-modelo"
        c["job"]["files"]["model"] = "/volume-ficticio/modelo.json"
        self.assertEqual(v.check_config(c), ([], []))
        with mock.patch.object(model_anthropic, "_send_urllib", http):
            code, lines = v.verify(c, judge="api")
        self.assertEqual(code, 0, lines)
        self.assertTrue(seen)
        for headers, body in seen:
            self.assertEqual(headers["x-api-key"], TOKEN)
            self.assertNotIn(TOKEN.encode("utf-8"), body)
        self.assert_absent(lines, TOKEN)

    def test_without_the_credential_nothing_is_called(self):
        t = Transport(false_behavior=None)
        with mock.patch.dict(os.environ, {ENV_VAR: ""}):
            code, lines = v.verify(judge="api", model=model_mod.Model(t, ENV_VAR))
        self.assertEqual(code, 1)
        self.assertEqual(lines[-2], texts.text("verify.api_judge_no_credential", variable=ENV_VAR))
        self.assertEqual(t.prompts, [])

    def test_answer_that_does_not_pass_stops_at_step_3(self):
        code, lines = v.verify(judge="api", model=model_mod.Model(Transport("out_of_schema"), ENV_VAR))
        self.assertEqual(code, 1)
        self.assertEqual(lines[-1], texts.text("verify.failed", step=3))
        self.assert_absent(lines, TOKEN)

    def test_session_mode_or_open_provider_exits_with_2(self):
        for mod in ({"mode": "session"}, {"mode": "api", "provider": v.TO_CONFIRM}):
            with self.subTest(mod=mod):
                c = ready_config()
                c["model"] = mod
                code, lines = v.verify(c, judge="api")
                self.assertEqual((code, lines[-1]), (2, texts.text("verify.api_judge_no_model")))


class ForJob(NoNetwork):
    def with_model(self) -> dict:
        c = self.config()
        c["model"] = {"mode": "api", "provider": "anthropic", "credential_variable": ENV_VAR, "model": MODEL}
        c["platform"]["model_key"] = "credencial-do-modelo"
        c["job"]["files"]["model"] = "/volume-ficticio/modelo.json"
        return c

    def test_volume_files(self):
        mapping = {"schema": "telemetry-mapping/1",
                   "fields": {"session": "s", "person": "p", "time": "h", "role": "r", "text": "t"},
                   "roles": {"person": ["u"], "ai": ["a"]}}
        (self.tmp / "mapa.json").write_bytes(json.dumps(mapping).encode("utf-8"))
        c = self.with_model()
        c["telemetry"] = {"adapter": "generic", "params": {"folder": "/volume-ficticio/eventos"},
                          "mapping": "mapa.json"}
        self.assertEqual(v.check_config(c), ([], []))
        s = v.for_job(c, self.tmp)
        self.assertEqual(s["telemetry_file"], {
            "path": "/volume-ficticio/telemetria.json",
            "content": {"adapter": "generic", "params": {"folder": "/volume-ficticio/eventos"},
                        "mapping": mapping}})
        self.assertEqual(config.check(s["telemetry_file"]["content"])["adapter"], "generic")
        self.assertEqual(s["model_file"], {"path": "/volume-ficticio/modelo.json", "content": c["model"]})
        self.assertEqual(model_mod.check_config(s["model_file"]["content"])["mode"], "api")
        self.assertEqual(s["roster_file"], {"path": "/volume-ficticio/cadastro.json",
                                            "copy_from": "local/cadastro.json"})
        for name, value in (("--model", "/volume-ficticio/modelo.json"), ("--model-key", "credencial-do-modelo"),
                            ("--roster", "/volume-ficticio/cadastro.json"),
                            ("--telemetry", "/volume-ficticio/telemetria.json")):
            self.assertEqual(s["parameters"][s["parameters"].index(name) + 1], value)
        self.assertEqual((s["variables"]["model"], s["variables"]["model_key"]),
                         ("/volume-ficticio/modelo.json", "credencial-do-modelo"))
        self.assert_absent([json.dumps(s, ensure_ascii=False)], A, B, TOKEN)
        databricks_job.parse_args(["--catalog", "c", "--schema", "s", *s["parameters"]])  # the job accepts all of it

    def test_without_collection_and_model_none_of_it_goes(self):
        c = self.config()
        c["telemetry"] = {"adapter": v.TO_CONFIRM, "params": {}, "mapping": None}
        c["job"]["files"] = {"roster": None, "telemetry": None, "model": None}
        self.assertEqual(v.check_config(c), ([], ["telemetry.adapter"]))
        s = v.for_job(c)
        self.assertEqual((s["telemetry_file"], s["model_file"], s["roster_file"]),
                         (None, None, None))
        for name in ("--roster", "--telemetry", "--model", "--model-key"):
            self.assertNotIn(name, s["parameters"])

    def test_what_collection_and_model_require(self):
        c = self.with_model()
        c["job"]["files"].update(telemetry=None, model=None)
        c["platform"]["model_key"] = None
        errors, _ = v.check_config(c)
        self.assertEqual(len(errors), 3, errors)
        c = self.with_model()
        c["platform"]["model_key"] = v.TO_CONFIRM
        self.assertEqual(v.open_job_fields(c), ["platform.model_key"])
        f = self.tmp / "c.json"
        f.write_bytes(json.dumps(c).encode("utf-8"))
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(v.main(["for-job", "--config", str(f)]), 2)
        self.assertNotIn("--secret-store", out.getvalue())

    def test_secret_in_the_model_is_refused(self):
        c = self.with_model()
        c["model"]["endpoint"] = "Bearer " + "x9" * 20
        errors, _ = v.check_config(c)
        self.assertEqual(errors, [texts.text("configure.error.secret", field="model.endpoint")])
        c = self.with_model()
        c["model"]["provider"] = "inexistente"
        errors, _ = v.check_config(c)
        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0].startswith("model: "), errors)

    def test_unreadable_mapping(self):
        c = self.config()
        c["telemetry"] = {"adapter": "generic", "params": {}, "mapping": "nao-existe.json"}
        f = self.tmp / "c.json"
        f.write_bytes(json.dumps(c).encode("utf-8"))
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(v.main(["for-job", "--config", str(f)]), 1)
        self.assertIn(texts.text("configure.for_job_mapping", type="FileNotFoundError"), out.getvalue())


class JobEntryPoint(NoNetwork):
    @staticmethod
    def vault(scope, key):
        return {"chave-s": "sal-do-cofre", "chave-m": f"  {TOKEN}\n"}[key]

    def args(self, *extra):
        return databricks_job.parse_args(["--catalog", "c", "--schema", "s", *extra])

    def model_file(self, conf) -> str:
        f = self.tmp / "modelo.json"
        f.write_bytes(json.dumps(conf).encode("utf-8"))
        return str(f)

    def run_entry(self, a, vault):
        seen = {}

        def load(_destination, **k):
            seen.update(config=k["config"], credential=os.environ.get(ENV_VAR))
            return {"ok": True}
        with mock.patch.object(databricks_job.job, "run", load), \
                mock.patch.object(databricks_job.databricks, "Adapter", lambda *x, **y: object()):
            r = databricks_job.run(a, object(), vault)
        return r, seen

    def test_credential_only_during_the_load(self):
        conf = {"mode": "api", "provider": "anthropic", "credential_variable": ENV_VAR, "model": MODEL}
        a = self.args("--model", self.model_file(conf), "--secret-store", "cofre", "--model-key", "chave-m")
        self.assertNotIn(ENV_VAR, os.environ)
        r, seen = self.run_entry(a, self.vault)
        self.assertEqual(r, {"ok": True})
        self.assertEqual(seen["credential"], TOKEN)
        self.assertEqual(seen["config"]["model"], model_mod.check_config(conf))
        self.assertNotIn(ENV_VAR, os.environ)
        self.assertNotIn(TOKEN, json.dumps(r))

    def test_credential_is_removed_also_on_failure(self):
        conf = {"mode": "api", "provider": "anthropic", "credential_variable": ENV_VAR}
        a = self.args("--model", self.model_file(conf), "--secret-store", "cofre", "--model-key", "chave-m")

        def broken(_destination, **_k):
            raise RuntimeError(f"falhou com {os.environ.get(ENV_VAR)}")
        with mock.patch.object(databricks_job.job, "run", broken), \
                mock.patch.object(databricks_job.databricks, "Adapter", lambda *x, **y: object()):
            r = databricks_job.run(a, object(), self.vault)
        self.assertEqual(r, {"failure": "load: RuntimeError"})
        self.assertNotIn(ENV_VAR, os.environ)

    def test_in_session_mode_the_vault_is_not_read(self):
        a = self.args("--model", self.model_file({"mode": "session"}))
        r, seen = self.run_entry(a, lambda *_: self.fail("should not read the vault"))
        self.assertEqual((r, seen["credential"], seen["config"]["model"]["mode"]), ({"ok": True}, None, "session"))

    def test_without_the_vault_or_with_a_wrong_configuration_fails_before(self):
        api = self.model_file({"mode": "api", "provider": "anthropic", "credential_variable": ENV_VAR})
        for extra, vault in ((("--model", api), self.vault),
                             (("--model", api, "--secret-store", "cofre", "--model-key", "chave-m"), None)):
            with self.subTest(extra=extra):
                r, seen = self.run_entry(self.args(*extra), vault)
                self.assertEqual((r, seen), ({"failure": "connect model: ValueError"}, {}))
        wrong = self.model_file({"mode": "nuvem"})
        r, _ = self.run_entry(self.args("--model", wrong), self.vault)
        self.assertEqual(r, {"failure": "connect model: ValueError"})

    def test_empty_leaves_the_model_out(self):
        r, seen = self.run_entry(self.args(), self.vault)
        self.assertEqual(r, {"ok": True})
        self.assertNotIn("model", seen["config"])

    def test_local_list_reaches_the_job_s_collection(self):
        """`--local-list` takes the names to the mask and the list to the check (`config['names']` and
        `config['forbidden']`, which the job's collection reads); out of format, it fails before reading, with the
        type only."""
        f = self.tmp / "local" / "lista.json"
        self.local_list({"names": ["Zuleica Quintanilha"], "organizations": ["clientezeta"]})
        r, seen = self.run_entry(self.args("--local-list", str(f)), self.vault)
        self.assertEqual(r, {"ok": True})
        self.assertEqual(seen["config"]["names"], ["Zuleica Quintanilha"])
        self.assertEqual(seen["config"]["forbidden"]["organizations"], ["clientezeta"])
        r, seen = self.run_entry(self.args(), self.vault)
        self.assertNotIn("forbidden", seen["config"])
        self.local_list({"names": "Zuleica Quintanilha"})
        r, _ = self.run_entry(self.args("--local-list", str(f)), self.vault)
        self.assertEqual(r, {"failure": "read local list: ValueError"})

    def test_bundle(self):
        t = (ROOT / "installation" / "example-databricks" / "databricks.yml").read_bytes().decode("utf-8")
        t = t.replace("\r\n", "\n")
        for name in ("model", "model_key", "roster", "telemetry", "local_list"):
            self.assertRegex(t, rf"\n  {name}:\n\s+description: .+\n\s+default: \"\"\n")
        self.assertIn("- --model\n              - ${var.model}\n", t)
        self.assertIn("- --local-list\n              - ${var.local_list}\n", t)
        self.assertIn("- --model-key\n              - ${var.model_key}\n", t)
        self.assertIn("- name: roster\n          default: ${var.roster}\n", t)
        self.assertIn("- name: telemetry\n          default: ${var.telemetry}\n", t)
        self.assertRegex(t, r"\n  pause_status:\n\s+description: .+\n\s+default: PAUSED\n")
        # the credential is never a run parameter: only the key name, as a deployment variable
        self.assertIsNone(re.search(r"- name: model_key", t))


if __name__ == "__main__":
    unittest.main()

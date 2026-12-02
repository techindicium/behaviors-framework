"""The `configure` skill and the configuration and verification script (`skills/configure/scripts/verify.py`).

What this proves: the skill file is in format (the header YAML reads, with the eight steps and the verification); the
configuration checker (the example passes with open fields; the secret, the model mode, the generic mapping, the
minimum group, the terms, the texts key and the schedule are enforced); the job configuration it produces passes
`job._config`; the synthetic end-to-end verification (the sessions, the probe, the mask and the judge), also in session
mode; and every output comes from the texts file. Made-up data only; no network."""

from __future__ import annotations

import copy
import io
import json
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
from paths import PEOPLE, ROOT

SKILL = ROOT / "skills" / "configure"
sys.path.insert(0, str(PEOPLE))
sys.path.insert(0, str(SKILL / "scripts"))
sys.path.insert(0, str(ROOT / "references" / "agent-behavior" / "validator"))

import aggregates  # noqa: E402
import job  # noqa: E402
import texts  # noqa: E402
import validate_behaviors as vb  # noqa: E402
import verify as v  # noqa: E402

EXAMPLE = SKILL / "assets" / "config.example.json"
TOOL_NAMES = re.compile(r"Databricks|Airflow|Jira|Atlassian|GitHub|GitLab|Snowflake|BigQuery|Redshift|Spark|"
                        r"Unity Catalog|Langfuse", re.I)
REAL_DATA = re.compile(r"R\$\s*\d|\b[\w.+-]+@[\w-]+\.[\w.]+\b")


def example() -> dict:
    return json.loads(EXAMPLE.read_bytes().decode("utf-8"))


def ready_config() -> dict:
    c = example()
    c["platform"].update(profile="perfil-ficticio", service_identity="servico-ficticio",
                         schema="catalogo_ficticio.pessoas", secret_store="cofre-ficticio", salt_key="sal-pessoas")
    c["telemetry_origin"].update(where="monitor-ficticio", access="liberado pelo admin em 2026-11-20")
    c["telemetry"].update(adapter="otlp_file", params={"folder": "/volume-ficticio/telemetria"})
    c["roster"].update(origin="arquivo fora do git", file="instalacao/local/cadastro.json")
    c["job"]["files"].update(roster="/volume-ficticio/cadastro.json", telemetry="/volume-ficticio/telemetria.json")
    c["mask"].update(local_list="instalacao/local/proibidos.json", forbidden_terms=["sistema de folha"],
                     terms_file_in_job="/volume-ficticio/termos.json", local_list_in_job="/volume-ficticio/lista.json")
    c["job"]["schedule"] = "diaria"
    c["dashboard"]["where"] = "assistente de dados"
    return c


class NoNetwork(unittest.TestCase):
    def setUp(self):
        def refuse(*_a, **_k):
            raise AssertionError("the configuration does not use the network")
        p = mock.patch.object(socket, "socket", refuse)
        p.start()
        self.addCleanup(p.stop)


class SkillFile(unittest.TestCase):
    def test_header_reads_as_yaml_and_has_name_and_description(self):
        text = (SKILL / "SKILL.md").read_bytes().decode("utf-8")
        m = vb.FRONTMATTER.match(text)
        fm = vb.read_yaml(m.group(1))
        self.assertEqual(fm["name"], "configure")
        self.assertTrue(isinstance(fm["description"], str) and 50 < len(fm["description"]) <= 1024)
        for line in m.group(1).splitlines():  # ": " only inside the quotes
            key, _, value = line.partition(": ")
            self.assertTrue(value.startswith('"') or ": " not in value, line)

    def test_eight_steps_and_the_verification(self):
        text = (SKILL / "SKILL.md").read_bytes().decode("utf-8")
        for n in range(1, 9):
            self.assertIn(f"### {n}. ", text)
        self.assertIn("## The verification", text)
        for rule in ("never choose", "in a separate terminal", "No consent", "TO_CONFIRM"):
            self.assertIn(rule, text)
        for ref in ("references/telemetry.md", "assets/config.example.json", "scripts/verify.py"):
            self.assertTrue((SKILL / ref).is_file(), ref)

    def test_tool_agnostic_and_no_real_data(self):
        for p in sorted(SKILL.rglob("*")):
            if p.is_file() and p.suffix in (".md", ".json", ".py"):
                t = p.read_bytes().decode("utf-8")
                self.assertIsNone(TOOL_NAMES.search(t), p.name)
                for m in REAL_DATA.finditer(t):
                    self.assertTrue(m.group(0).endswith("@exemplo.invalid"), p.name)


class Check(NoNetwork):
    def test_example_passes_with_open_fields(self):
        errors, open_fields = v.check_config(example())
        self.assertEqual(errors, [])
        self.assertIn("platform.profile", open_fields)
        self.assertIn("telemetry.adapter", open_fields)

    def test_ready_config_passes_with_nothing_open(self):
        self.assertEqual(v.check_config(ready_config()), ([], []))

    def test_what_is_enforced(self):
        def with_(**changes):
            c = ready_config()
            for path, value in changes.items():
                target = c
                parts = path.split("__")
                for p in parts[:-1]:
                    target = target[p]
                target[parts[-1]] = value
            return c
        token = "Bearer " + "x9" * 20
        cases = {
            "schema": with_(schema="outro/1"),
            "language": with_(language="fr"),
            "section": with_(dashboard="nenhum"),
            "text": with_(platform__schema=""),
            "secret": with_(platform__salt_key=token),
            "model_mode": with_(model__mode="local"),
            "model_provider": with_(model__mode="api", model__provider=None,
                                    platform__model_key="TO_CONFIRM", job__files__model="TO_CONFIRM"),
            "mapping": with_(telemetry__adapter="generic"),
            "min_group_size": with_(roster__min_group_size=2),
            "terms": with_(mask__forbidden_terms="sistema"),
            "individual_texts": with_(individual_texts="yes"),
            "pause_status": with_(job__pause_status="ligado"),
        }
        for case, c in cases.items():
            with self.subTest(case):
                errors, _ = v.check_config(c)
                self.assertEqual(len(errors), 1, errors)
                self.assertNotIn("x9x9", errors[0])  # the secret never comes back in the message

    def test_raw_secret_nested_and_in_a_list(self):
        """A raw token (without `Bearer`), at any level and in a list, and a key with a secret name inside a nested
        value (`cabecalhos`) are refused; the message never carries the value. The tokens are made up, built here."""
        raw = {"dapi": "dapi" + "0a1b" * 8, "DAPI": "DAPI" + "0A1B" * 8, "pat": "git" + "hub_pat_" + "x9Y8" * 6,
               "sk": "sk-ant-" + "q7w8" * 6, "hex40": "a1" * 20}
        for name, token in raw.items():
            with self.subTest(name=name):
                c = ready_config()
                c["platform"]["secret_store"] = token
                errors, _ = v.check_config(c)
                self.assertEqual(errors, [texts.text("configure.error.secret", field="platform.secret_store")])
        token = raw["sk"]

        def api(**more):
            c = ready_config()
            c["model"] = {"mode": "api", "provider": "anthropic", "credential_variable": "VAR_FICTICIA", **more}
            c["platform"]["model_key"] = "chave-do-modelo"
            c["job"]["files"]["model"] = "/volume-ficticio/modelo.json"
            return c
        cases = {
            "nested telemetry": (lambda c: c["telemetry"]["params"].update(
                conexao={"extra": {"valor": raw["dapi"]}}), "telemetry.params.conexao.extra.valor"),
            "telemetry in a list": (lambda c: c["telemetry"]["params"].update(extras=["ok", token]),
                                    "telemetry.params.extras[1]"),
        }
        for case, (change, field) in cases.items():
            with self.subTest(case):
                c = ready_config()
                change(c)
                errors, _ = v.check_config(c)
                self.assertIn(texts.text("configure.error.secret", field=field), errors)
        for case, c, field in (("header with the token", api(cabecalhos={"x-api-key": token}),
                                "model.cabecalhos.x-api-key"),
                               ("header with a secret name", api(cabecalhos={"x-api-key": "curto"}),
                                "model.cabecalhos.x-api-key"),
                               ("list in the model", api(extras=[token]), "model.extras[0]"),
                               ("hex in the model", api(endpoint_extra=raw["hex40"]), "model.endpoint_extra")):
            with self.subTest(case):
                errors, _ = v.check_config(c)
                self.assertIn(texts.text("configure.error.secret", field=field), errors)
                self.assertFalse(any(token in e or "curto" in e or raw["hex40"] in e for e in errors))
        # a key that looks like a secret is named by a placeholder in the configuration's language, never by itself
        for language, placeholder in (("pt", "<chave>"), ("en", "<key>")):
            with self.subTest(language=language):
                c = ready_config()
                c["language"] = language
                c["telemetry"]["params"].update({token: "x"})
                errors, _ = v.check_config(c)
                self.assertIn(texts.text("configure.error.secret", language, field=f"telemetry.params.{placeholder}"),
                              errors)
                self.assertFalse(any(token in e for e in errors))
        # what is a name passes: the credential variable and the token budget at the first level
        self.assertEqual(v.check_config(api(judge_token_budget=1000))[0], [])

    def test_for_job_does_not_print_the_secret_of_the_mapping_it_read(self):
        """A secret in the mapping file stops `for-job` (the file is read and checked like a whole mapping), and the
        output never carries it."""
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        token = "dapi" + "0a1b" * 8
        mapping = {"schema": "telemetry-mapping/1",
                   "fields": {"session": "s", "person": "p", "time": "h", "role": "r", "text": "t",
                              "extras": {"x": token}},
                   "roles": {"person": ["u"], "ai": ["a"]}, "surface": {"fixed": "code"}}
        (tmp / "map.json").write_bytes(json.dumps(mapping).encode("utf-8"))
        c = ready_config()
        c["telemetry"].update(adapter="generic", mapping="map.json")
        f = tmp / "configuracao.json"
        f.write_bytes(json.dumps(c).encode("utf-8"))
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(v.main(["for-job", "--config", str(f)]), 1)
        self.assertNotIn(token, out.getvalue())
        self.assertNotIn("--secret-store", out.getvalue())

    def test_generic_with_the_mapping(self):
        """The `telemetry` section is the one the job reads, and the mapping is `telemetry-mapping/1` (whole, or the
        path of its file)."""
        mapping = {"schema": "telemetry-mapping/1",
                   "fields": {"session": "sessao_id", "person": "usuario", "time": "instante", "role": "quem",
                              "text": "conteudo"},
                   "roles": {"person": ["humano"], "ai": ["assistente"]}, "surface": {"fixed": "code"}}
        for m in (mapping, "telemetry-map.json"):
            with self.subTest(m=m):
                c = ready_config()
                c["telemetry"].update(adapter="generic", mapping=m)
                self.assertEqual(v.check_config(c), ([], []))
        no_surface = {k: x for k, x in mapping.items() if k != "surface"}
        for bad in ({"eventos": "eventos_ficticios"}, no_surface):
            with self.subTest(bad=bad):
                c = ready_config()
                c["telemetry"].update(adapter="generic", mapping=bad)
                errors, _ = v.check_config(c)
                self.assertEqual(len(errors), 1, errors)
                self.assertTrue(errors[0].startswith("telemetry.mapping:"), errors)

    def test_mapping_file_checked_like_a_whole_mapping(self):
        """A mapping given as a file path, relative to the configuration's folder, goes through the same checks: the
        missing surface is refused, by `check_config` with the folder and by the `check` command."""
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        mapping = {"schema": "telemetry-mapping/1",
                   "fields": {"session": "sessao_id", "person": "usuario", "time": "instante", "role": "quem",
                              "text": "conteudo"},
                   "roles": {"person": ["humano"], "ai": ["assistente"]}, "surface": {"fixed": "code"}}
        no_surface = {k: x for k, x in mapping.items() if k != "surface"}
        without = texts.text("configure.error.mapping",
                             reason=texts.text("configure.error.mapping_without_surface"))
        c = ready_config()
        c["telemetry"].update(adapter="generic", mapping="map.json")
        (tmp / "map.json").write_bytes(json.dumps(mapping).encode("utf-8"))
        self.assertEqual(v.check_config(c, tmp), ([], []))
        (tmp / "map.json").write_bytes(json.dumps(no_surface).encode("utf-8"))
        self.assertEqual(v.check_config(c, tmp), ([without], []))
        self.assertEqual(v.check_config(c), ([], []))  # without the folder, the file's place is unknown: not read
        f = tmp / "configuracao.json"
        f.write_bytes(json.dumps(c).encode("utf-8"))
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(v.main(["check", "--config", str(f)]), 1)
        self.assertIn(without, out.getvalue())
        (tmp / "map.json").unlink()
        errors, _ = v.check_config(c, tmp)
        self.assertEqual(errors, [texts.text("configure.for_job_mapping", type="FileNotFoundError")])

    def test_api_mode_leaves_the_provider_open(self):
        c = ready_config()
        c["model"].update(mode="api", provider="TO_CONFIRM")
        c["platform"]["model_key"] = "TO_CONFIRM"
        c["job"]["files"]["model"] = "TO_CONFIRM"
        self.assertEqual(v.check_config(c), (
            [], ["job.files.model", "model.provider", "platform.model_key"]))

    def test_minimum_group_may_be_raised_never_lowered(self):
        """The job suppresses below the Installation's minimum (`--min-group-size`): `aggregates.K` or more. A smaller
        one, or one out of format, is an error; a larger one goes to the job."""
        for k in (aggregates.K - 1, 0, True, "5", 3.0):
            with self.subTest(k=k):
                c = ready_config()
                c["roster"]["min_group_size"] = k
                errors, _ = v.check_config(c)
                self.assertEqual(errors, [texts.text("configure.error.min_group_size", k=aggregates.K)])
        for k in (aggregates.K, aggregates.K + 1, 10):
            with self.subTest(k=k):
                c = ready_config()
                c["roster"]["min_group_size"] = k
                self.assertEqual(v.check_config(c), ([], []))
                out = v.for_job(c)
                self.assertEqual(job._config(out["config"])["min_group_size"], k)
                self.assertEqual(out["variables"]["min_group_size"], str(k))
        self.assertEqual(v.check_config(ready_config()), ([], []))
        self.assertFalse(hasattr(v, "avisos"))

    def test_aggregate_window_is_optional_and_reaches_the_job(self):
        c = ready_config()
        c.pop("aggregate_window_days", None)
        self.assertEqual(v.check_config(c), ([], []))
        self.assertEqual(v.for_job(c)["config"]["aggregate_window_days"], aggregates.WINDOW_DAYS)
        c["aggregate_window_days"] = 30
        self.assertEqual(v.check_config(c), ([], []))
        out = v.for_job(c)
        self.assertEqual(job._config(out["config"])["aggregate_window_days"], 30)
        self.assertEqual(out["parameters"][-2:], ["--aggregate-window-days", "30"])
        for days in (0, -1, "90", True, 1.5, None):
            with self.subTest(days=days):
                c["aggregate_window_days"] = days
                errors, _ = v.check_config(c)
                self.assertEqual(errors, [texts.text("configure.error.aggregate_window_days",
                                                     days=aggregates.WINDOW_DAYS)])

    def test_job_accepts_what_comes_out_of_the_configuration(self):
        for on in (True, False):
            c = ready_config()
            c["individual_texts"] = on
            out = v.for_job(c)
            cfg = job._config(out["config"])
            self.assertEqual((cfg["individual_texts"], cfg["language"]), (on, "pt"))
            self.assertEqual(cfg["discovery"], {"forbidden_terms": ["sistema de folha"]})
            yes_no = "yes" if on else "no"
            self.assertEqual(out["parameters"], [
                "--catalog", "catalogo_ficticio", "--schema", "pessoas", "--secret-store", "cofre-ficticio",
                "--salt-key", "sal-pessoas", "--forbidden-terms", "/volume-ficticio/termos.json",
                "--roster", "/volume-ficticio/cadastro.json", "--telemetry", "/volume-ficticio/telemetria.json",
                "--local-list", "/volume-ficticio/lista.json", "--individual-texts", yes_no, "--language", "pt",
                "--min-group-size", "3", "--aggregate-window-days", "90"])
            self.assertEqual(out["variables"], {
                "catalog": "catalogo_ficticio", "schema": "pessoas", "secret_store": "cofre-ficticio",
                "salt_key": "sal-pessoas", "forbidden_terms": "/volume-ficticio/termos.json",
                "roster": "/volume-ficticio/cadastro.json", "telemetry": "/volume-ficticio/telemetria.json",
                "local_list": "/volume-ficticio/lista.json", "model": "", "model_key": "",
                "individual_texts": yes_no, "language": "pt", "min_group_size": "3",
                "aggregate_window_days": "90", "pause_status": "PAUSED"})
            # the local list goes like the roster: only the path in the volume and where to copy from, never the content
            self.assertEqual(out["local_list_file"], {"path": "/volume-ficticio/lista.json",
                                                      "copy_from": "instalacao/local/proibidos.json"})
            self.assertEqual(out["terms_file"], {
                "path": "/volume-ficticio/termos.json",
                "content": {"schema": "forbidden-terms/1", "terms": ["sistema de folha"]}})
            self.assertEqual(out["pause_status"], "PAUSED")

    def test_no_terms_means_no_file(self):
        c = ready_config()
        c["mask"].update(forbidden_terms=[], terms_file_in_job=None)
        self.assertEqual(v.check_config(c), ([], []))
        out = v.for_job(c)
        self.assertNotIn("discovery", out["config"])
        self.assertIsNone(out["terms_file"])
        self.assertEqual(out["variables"]["forbidden_terms"], "")
        c["platform"]["schema"] = "pessoas"  # a single-level platform
        self.assertNotIn("--catalog", v.for_job(c)["parameters"])

    def test_with_terms_the_file_is_required(self):
        for value, expected in ((None, 1), ("", 1), (v.TO_CONFIRM, 0)):
            with self.subTest(value=value):
                c = ready_config()
                c["mask"]["terms_file_in_job"] = value
                errors, open_fields = v.check_config(c)
                self.assertEqual(len(errors), expected, errors)
                self.assertEqual("mask.terms_file_in_job" in open_fields, value == v.TO_CONFIRM)

    def test_terms_reach_the_job(self):
        """The terms of step 6 reach the job's discovery, through the file that `for-job` builds."""
        from adapters import databricks_job
        import discovery
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        out = v.for_job(ready_config())
        terms_file = tmp / "termos.json"
        terms_file.write_bytes(json.dumps(out["terms_file"]["content"]).encode("utf-8"))
        params = list(out["parameters"])
        params[params.index("--forbidden-terms") + 1] = str(terms_file)
        for left_out in ("--roster", "--telemetry", "--local-list"):  # collection has its own test (`test_configure_integration`)
            i = params.index(left_out)
            del params[i:i + 2]
        a = databricks_job.parse_args(params)
        seen = {}

        def fake_run(_destination, **k):
            seen.update(k)
            return {"ok": True}
        with mock.patch.object(databricks_job.databricks, "Adapter", lambda *_a, **_k: object()), \
                mock.patch.object(databricks_job.job, "run", fake_run):
            self.assertEqual(databricks_job.run(a, executor=None), {"ok": True})
        cfg = job._config(seen["config"])
        self.assertEqual(cfg["discovery"], {"forbidden_terms": ["sistema de folha"]})
        self.assertIn(("sistema", "de", "folha"), discovery.forbidden_terms(["fictitious-team-1"], cfg["discovery"]))
        # a file out of format makes the job fail before running, without the term in the message
        terms_file.write_bytes(json.dumps({"termos": ["sistema de folha"]}).encode("utf-8"))
        r = databricks_job.run(a, executor=None)
        self.assertEqual(r, {"failure": "read terms: ValueError"})

    def test_for_job_with_open_fields(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        dashboard_only = ready_config()
        dashboard_only["dashboard"]["where"] = v.TO_CONFIRM
        no_vault = ready_config()
        no_vault["platform"]["secret_store"] = v.TO_CONFIRM
        for name, c, code, builds in (("ready", ready_config(), 0, True), ("dashboard", dashboard_only, 2, True),
                                      ("vault", no_vault, 2, False), ("example", example(), 2, False)):
            with self.subTest(name):
                f = tmp / f"{name}.json"
                f.write_bytes(json.dumps(c).encode("utf-8"))
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(v.main(["for-job", "--config", str(f)]), code)
                self.assertEqual("--secret-store" in out.getvalue(), builds)

    def test_command_line(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        for name, c, code in (("open", example(), 2), ("ready", ready_config(), 0),
                              ("wrong", {**ready_config(), "individual_texts": 1}, 1)):
            with self.subTest(name):
                f = tmp / f"{name}.json"
                f.write_bytes(json.dumps(c).encode("utf-8"))
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(v.main(["check", "--config", str(f)]), code)
                self.assertTrue(out.getvalue().strip())


class Verification(NoNetwork):
    def test_demo_conversation_is_a_conversation_2(self):
        import contract
        self.assertEqual(contract.validate_conversation(v.demo_conversation()), [])

    def test_synthetic_end_to_end_verification(self):
        code, lines = v.verify()
        self.assertEqual(code, 0, lines)
        self.assertEqual(lines[-1], texts.text("verify.ok"))
        text = "\n".join(lines)
        self.assertIn(texts.text("verify.probe_ok"), text)
        self.assertNotIn(v.DEMO_IDENTITY, text)
        self.assertTrue(any(l.startswith("3. ") for l in lines))

    def test_session_mode_stops_at_the_dossier_and_close_consolidates(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        code, lines = v.verify(judge="session", folder=folder)
        self.assertEqual(code, 0, lines)
        (dossier_file,) = sorted(folder.rglob("dossier.json"))
        dossier = json.loads(dossier_file.read_bytes().decode("utf-8"))
        self.assertNotIn(v.DEMO_IDENTITY, (folder / "events.jsonl").read_bytes().decode("utf-8"))
        # the session writes the judgment (here, the demo one) and closes
        out = folder / dossier["output"]
        out.write_bytes(json.dumps(v.synthetic_judgment(folder, dossier, "pt")).encode("utf-8"))
        self.assertEqual(v.close(folder)[0], 0)

    def test_what_is_still_open(self):
        """The judge through the company account and the real source turn on; without their configuration, the
        verification says what is missing and exits with 2 (the tests for when they turn on are in
        `test_configure_integration`)."""
        code, lines = v.verify(judge="api")
        self.assertEqual((code, lines[-1]), (2, texts.text("verify.api_judge_no_model")))
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(v.main(["verify", "--real"]), 2)
        self.assertIn(texts.text("verify.real_missing", fields="--config"), out.getvalue())

    def test_failing_mask_stops_the_verification(self):
        with mock.patch.object(v.mask, "mask_conversation", lambda lines, names=None: copy.deepcopy(lines)):
            code, lines = v.verify()
        self.assertEqual(code, 1)
        self.assertEqual(lines[-2:], [texts.text("verify.mask_failed"),
                                      texts.text("verify.failed", step=2)])

    def test_every_output_comes_from_the_texts(self):
        """No loose message in the script: the `print` calls only print texts or the job's JSON."""
        source = (SKILL / "scripts" / "verify.py").read_bytes().decode("utf-8")
        for m in re.finditer(r"print\((.+)\)", source):
            self.assertRegex(m.group(1), r"texts\.text|line|aviso|json\.dumps|f\"- \{e\}\"")
        keys = set(re.findall(r"\"((?:verify|configure)\.[a-z_.]+)\"", source))
        self.assertTrue(keys)
        self.assertEqual(keys - set(texts.load("pt")), set())


if __name__ == "__main__":
    unittest.main()

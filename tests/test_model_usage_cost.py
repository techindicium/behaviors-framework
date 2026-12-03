"""The usage the service charged never disappears, and what always fails does not come back paid.

- an answer cut at the token limit or refused (in both adapters) carries the usage in the exception: it goes to the
  cost, counts against the budget, and the conversation gets the mark (`no_end`), without coming back paid every load;
- an answer with an unexpected type (a list in place of text) is refused by the check, without a TypeError;
- a load that stops on an exception after the judge, or a discovery that fails at a step, keeps the usage already spent;
- a conversation that does not fit the run's whole budget is marked (`larger_than_budget`) and does not block the
  queue; it comes back when the budget grows;
- `credential_variable` cannot be a reserved name nor one that already exists in the job's environment;
- `discovery_token_budget` reaches the job through the entry point and the model file, and holds for the discovery's
  whole load; when it runs out, the run continues in the next load without paying again for what already has an answer.
Made-up data only, no network.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
import test_discovery as td
import test_job_judge as tj
from test_job import FIVE_PEOPLE, Base, Roster, person, session
from test_job_discovery import Base as DiscoveryBase

import discovery as d  # noqa: E402
import job  # noqa: E402
import people_judge as jp  # noqa: E402
import model as model_mod  # noqa: E402
import model_judge  # noqa: E402
import people_tables  # noqa: E402
from adapters import databricks_job, model_anthropic, model_databricks  # noqa: E402

from paths import ROOT

ENDPOINT = "https://exemplo.invalid/serving-endpoints/juiz/invocations"


def one_token_estimate():
    """Each call's estimate becomes one token plus the output cap, if any, so a budget counts the calls by their fixed
    usage: these tests are about what the budget does when it has no room, not about the estimate."""
    return mock.patch.object(model_mod, "CHARS_PER_TOKEN", 10 ** 12)


def anthropic_answer(stop: str, text: str = "{\"esquema\": ") -> bytes:
    return json.dumps({"model": tj.MODEL, "stop_reason": stop, "content": [{"type": "text", "text": text}],
                       "usage": {"input_tokens": 1000, "output_tokens": 16000}}).encode("utf-8")


def databricks_answer(finish: str) -> bytes:
    return json.dumps({"choices": [{"message": {"content": "{"}, "finish_reason": finish}],
                       "usage": {"prompt_tokens": 1000, "completion_tokens": 16000}}).encode("utf-8")


class Transport:
    """The transport stub: raises the exception the adapter would raise, with the usage."""

    def __init__(self, error=None, text=None):
        self.calls, self.error, self.text = 0, error, text

    def send(self, credential, system, request, schema=None):
        self.calls += 1
        if self.error:
            raise self.error
        return {"text": self.text, "model": tj.MODEL, **tj.USAGE}


# ------------------------------------------------------------------------------------------------ the adapters

class AdaptersCarryTheUsage(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, {tj.ENV_VAR: tj.TOKEN})
        p.start()
        self.addCleanup(p.stop)

    def test_anthropic_truncated_and_refused_carry_the_usage_and_the_reason(self):
        for stop, reason in (("max_tokens", "truncated"), ("refusal", "refused")):
            with self.subTest(stop=stop):
                a = model_anthropic.Adapter({"model": tj.MODEL},
                                            send_http=lambda u, c, b, p=stop: (200, anthropic_answer(p)))
                with self.assertRaises(model_mod.ModelFailed) as e:
                    model_mod.Model(a, tj.ENV_VAR).call("s", "p")
                self.assertEqual(e.exception.reason, reason)
                self.assertEqual((e.exception.usage["model"], e.exception.usage["input_tokens"],
                                  e.exception.usage["output_tokens"]), (tj.MODEL, 1000, 16000))
                self.assertNotIn("text", e.exception.usage)
                self.assertNotIn(tj.TOKEN, str(e.exception))

    def test_databricks_cut_and_filter_carry_the_usage_and_the_reason(self):
        for finish, reason in (("length", "truncated"), ("content_filter", "refused")):
            with self.subTest(finish=finish):
                a = model_databricks.Adapter({"endpoint": ENDPOINT},
                                             send_http=lambda u, c, b, f=finish: (200, databricks_answer(f)))
                with self.assertRaises(model_mod.ModelFailed) as e:
                    model_mod.Model(a, tj.ENV_VAR).call("s", "p")
                self.assertEqual((e.exception.reason, e.exception.usage["input_tokens"],
                                  e.exception.usage["output_tokens"]), (reason, 1000, 16000))

    def test_failure_without_an_answer_does_not_invent_usage(self):
        a = model_anthropic.Adapter({"model": tj.MODEL}, send_http=lambda u, c, b: (500, b""))
        with self.assertRaises(model_mod.ModelFailed) as e:
            model_mod.Model(a, tj.ENV_VAR).call("s", "p")
        self.assertEqual((e.exception.usage, e.exception.reason), (None, None))


class JudgeDossiers(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, {tj.ENV_VAR: tj.TOKEN})
        p.start()
        self.addCleanup(p.stop)

    def test_truncated_adds_the_usage_counts_against_the_budget_and_counts_as_no_end(self):
        usage = {"model": tj.MODEL, "input_tokens": 1000, "output_tokens": 16000}
        t = Transport(error=model_anthropic.ServiceError("truncated", usage, "truncated"))
        with one_token_estimate():  # the first call fits a budget of 1; its charged usage leaves no room
            r = model_mod.judge_dossiers([("a", "x"), ("b", "y")], model_mod.Model(t, tj.ENV_VAR), lambda _t: [],
                                         1, "s", read=lambda _c: "pedido")
        self.assertEqual(t.calls, 1)  # the second was left out: the budget was already spent
        self.assertEqual({k: r["summary"][k] for k in ("no_end", "failures", "over_budget", "tokens")},
                         {"no_end": 1, "failures": 0, "over_budget": 1, "tokens": 17000})
        self.assertEqual([(u["calls"], u["output_tokens"]) for u in r["usage"]], [(1, 16000)])

    def test_validator_that_trips_refuses_without_losing_the_usage(self):
        t = Transport(text="{}")

        def trips(_text):
            raise TypeError("unhashable type: 'list'")
        r = model_mod.judge_dossiers([("a", "x")], model_mod.Model(t, tj.ENV_VAR), trips, None, "s",
                                     read=lambda _c: "pedido")
        self.assertEqual((r["summary"]["rejected"], r["summary"]["tokens"], t.calls), (1, 2200, 2))
        self.assertEqual(r["usage"][0]["calls"], 2)

    def test_judge_check_refuses_a_list_in_place_of_text(self):
        comp = {"name": "b-um", "failure_modes": [], "limits": []}
        events = [{"id": "e1", "ref": "e1", "text": "uma fala"}]
        oc = {"responsible": "person", "verdict": ["na"], "ref": ["e1"], "act_ref": ["e1"], "clause": None,
              "na_reason": ["gap"], "quotes": [{"ref": ["e1"], "literal_excerpt": "uma fala"}]}
        errors = jp.validate_item({"behavior": "b-um", "finding": "a", "occurrences": [oc]}, comp, events)
        self.assertIn("b-um, occurrence 1: ref outside the conversation", errors)
        self.assertIn("b-um, occurrence 1: quote with ref outside the conversation", errors)
        errors = jp.validate_file({"judgments": [{"behavior": ["b-um"]}]}, [comp], events, "d", "l", "v")
        self.assertTrue(any(e.startswith("behavior outside the dossier") for e in errors))


# ------------------------------------------------------------------------------------------------ the judge in the job

class JudgeInTheJob(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, {tj.ENV_VAR: tj.TOKEN})
        p.start()
        self.addCleanup(p.stop)

    def run_five(self, config=None, **k):
        f = tj.FullSource([session(i, p) for i, p in enumerate(FIVE_PEOPLE)])
        return self.run_job(roster=Roster(*(person(p) for p in FIVE_PEOPLE)), sources=[f], config=config, **k)

    def month_usage(self, stage="judge"):
        file = self.restricted / "cost" / "2026-11.json"
        if not file.is_file():
            return None
        return json.loads(file.read_bytes()).get("usage", {}).get(f"{stage}|{tj.MODEL}")

    def judged(self) -> int:
        return len(self.query("SELECT conversation_id FROM judged_conversation"))

    def marks(self) -> list[dict]:
        return [json.loads(m.read_bytes()) for m in
                sorted((self.restricted / "judgments").rglob(model_judge.UNFINISHED_MARK))]

    def test_truncated_goes_to_the_cost_and_does_not_come_back_paid(self):
        calls = []

        def http(url, headers, body):
            calls.append(1)
            return 200, anthropic_answer("max_tokens")
        with mock.patch.object(model_anthropic, "_send_urllib", http):
            r = self.run_five({"model": tj.API})
        self.assertEqual((r["judge"]["no_end"], r["judge"]["failed"]), (5, 0))
        self.assertEqual(r["judge"]["tokens"], 17000 * len(calls))
        self.assertEqual(self.month_usage()["output_tokens"], 16000 * len(calls))
        self.assertEqual({m["status"] for m in self.marks()}, {"no_end"})
        before = len(calls)
        with mock.patch.object(model_anthropic, "_send_urllib", http):
            r = self.run_five({"model": tj.API}, loaded_at="2026-11-30T10:00:00Z")
        self.assertEqual((r["judge"]["marked"], len(calls) - before), (5, 0))

    def test_truncated_counts_against_the_budget(self):
        calls = []

        def http(url, headers, body):
            calls.append(1)
            return 200, anthropic_answer("refusal")
        # the estimate is the adapter's output cap plus one token: a budget of that fits the first call only
        budget = model_anthropic.MAX_TOKENS + 1
        with mock.patch.object(model_anthropic, "_send_urllib", http), one_token_estimate():
            r = self.run_five({"model": {**tj.API, "judge_token_budget": budget}})
        self.assertEqual(len(calls), 1)
        self.assertEqual((r["judge"]["no_end"], r["judge"]["over_budget"]), (1, 4))

    def test_list_in_place_of_text_is_refused_and_the_usage_stays(self):
        class T(tj.Transport):
            def send(self, credential, system, request, schema=None):
                self.calls += 1
                j = tj.judgment(request)
                j["judgments"][0]["occurrences"][0]["ref"] = ["x"]
                return {"text": json.dumps(j), "model": tj.MODEL, **tj.USAGE}
        t = T()
        r = self.run_five({"model": tj.API}, model=model_mod.Model(t, tj.ENV_VAR))
        self.assertEqual((r["judge"]["errors"], r["judge"]["rejected"]), (0, 5))
        self.assertEqual(r["judge"]["tokens"], 1100 * t.calls)
        self.assertEqual(self.month_usage()["input_tokens"], 1000 * t.calls)
        before = t.calls
        r = self.run_five({"model": tj.API}, model=model_mod.Model(t, tj.ENV_VAR),
                          loaded_at="2026-11-30T10:00:00Z")
        self.assertEqual((r["judge"]["marked"], t.calls), (5, before))

    def test_destination_error_after_the_judge_keeps_the_usage(self):
        t = tj.Transport()

        def explode(*a, **k):
            raise people_tables.DestinationError("gravar_agregados: falha de teste")
        with mock.patch.object(job, "_aggregates_part", explode):
            with self.assertRaises(people_tables.DestinationError):
                self.run_five({"model": tj.API}, model=model_mod.Model(t, tj.ENV_VAR))
        self.assertGreater(t.calls, 0)
        self.assertEqual(self.month_usage()["input_tokens"], 1000 * t.calls)
        # the next run does not pay again and does not add the same usage again
        t2 = tj.Transport()
        r = self.run_five({"model": tj.API}, model=model_mod.Model(t2, tj.ENV_VAR),
                          loaded_at="2026-11-30T10:00:00Z")
        self.assertEqual((r["judge"]["already_judged"], t2.calls), (5, 0))
        self.assertEqual(self.month_usage()["input_tokens"], 1000 * t.calls)

    def test_error_in_the_cost_table_does_not_add_twice(self):
        t = tj.Transport()
        with mock.patch.object(job.run_cost, "publish",
                               mock.Mock(side_effect=people_tables.DestinationError("gravar_custo: falha de teste"))):
            with self.assertRaises(people_tables.DestinationError):
                self.run_five({"model": tj.API}, model=model_mod.Model(t, tj.ENV_VAR))
        self.assertEqual(self.month_usage()["input_tokens"], 1000 * t.calls)

    def test_conversation_larger_than_the_budget_does_not_block_the_queue(self):
        api = {**tj.API, "judge_token_budget": 1100}  # one call per load (each costs 1100; the estimate is one token)
        moved = []
        for i in range(6):
            t = tj.Transport()
            with one_token_estimate():
                r = self.run_five({"model": api}, model=model_mod.Model(t, tj.ENV_VAR),
                                  loaded_at=f"2026-11-29T1{i}:00:00Z")
            moved.append(r["judge"]["consolidated"] + r["judge"]["larger_than_budget"])
            self.assertLessEqual(t.calls, 1)
        self.assertEqual(moved[:5], [1] * 5, "each load judges or marks one new conversation; none comes back paid")
        self.assertEqual(self.judged() + len(self.marks()), 5)
        larger = [m for m in self.marks() if m["status"] == "larger_than_budget"]
        self.assertTrue(larger)
        self.assertEqual({m["budget"] for m in larger}, {1100})
        # with a larger budget (here, no cap), the marked ones come back and are judged
        r = self.run_five({"model": tj.API}, model=model_mod.Model(tj.Transport(), tj.ENV_VAR),
                          loaded_at="2026-11-29T20:00:00Z")
        self.assertEqual(r["judge"]["consolidated"], len(larger))
        self.assertEqual(self.judged(), 5)


# ------------------------------------------------------------------------------------------------ the discovery

class DiscoveryInTheJob(DiscoveryBase):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, {model_mod.CREDENTIAL_VARIABLE: "credencial-de-teste"})
        p.start()
        self.addCleanup(p.stop)
        self.sent: list[str] = []
        original = d.model_mod.judge_dossiers

        def judge(dossiers, *a, **k):  # keeps the request's path so the stub knows the stage
            self._last = dossiers[0][1]
            return original(dossiers, *a, **k)
        p = mock.patch.object(d.model_mod, "judge_dossiers", judge)
        p.start()
        self.addCleanup(p.stop)

    def model(self):
        transport = mock.Mock()
        transport.max_tokens = 110  # with the one-token estimate, each call reserves 111, above its usage of 110

        def send(_c, _s, request, schema=None):
            for stage in d.STAGES:
                if f"/{stage}/" in self._last.replace("\\", "/"):
                    break
            self.sent.append(self._last)
            return {"text": td.EndToEnd.answer(stage, request), "model": "modelo-ficticio",
                    "input_tokens": 100, "output_tokens": 10}
        transport.send.side_effect = send
        return model_mod.Model(transport)

    def total(self):
        file = self.restricted / "cost" / "2026-11.json"
        return json.loads(file.read_bytes())["usage"].get("discovery|modelo-ficticio") if file.is_file() else None

    def test_failing_step_does_not_lose_the_earlier_steps_usage(self):
        with mock.patch.object(d, "prepare_classifier", mock.Mock(side_effect=RuntimeError("de teste"))):
            r = self.run_job(model=self.model())
        self.assertEqual(r["failures"], {"discovery": "RuntimeError"})
        self.assertTrue(self.sent)
        self.assertEqual(self.total()["input_tokens"], 100 * len(self.sent))

    def test_budget_holds_for_the_load_and_the_run_continues_without_paying_again(self):
        with one_token_estimate():
            r = self.run_job(model=self.model(), config={"discovery_token_budget": 250})
        self.assertTrue(r["discovery"]["step"].startswith("budget "), r["discovery"])
        first = list(self.sent)
        self.assertEqual(len(first), 2)  # 2 × 111 reserved fit in 250; a third does not
        self.assertLessEqual(110 * len(first), 250)  # the budget is a ceiling
        self.assertEqual(self.total()["input_tokens"], 100 * len(first))
        self.sent.clear()
        r = self.run_job(model=self.model(), loaded_at="2026-11-30T10:00:00Z")
        self.assertEqual(r["discovery"]["step"], "consolidated")
        self.assertFalse(set(first) & set(self.sent), "a request that already has an answer is not paid again")

    def test_budget_comes_from_the_model_file(self):
        c = job._config({"model": {"discovery_token_budget": 7000}})
        self.assertEqual(c["discovery_token_budget"], 7000)
        c = job._config({"discovery_token_budget": 500, "model": {"discovery_token_budget": 7000}})
        self.assertEqual(c["discovery_token_budget"], 500)
        for bad in (0, True, "10"):
            with self.assertRaises(ValueError):
                model_mod.check_config({"discovery_token_budget": bad})


# ------------------------------------------------------------------------------------------------ the entry point

class EntryPoint(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def args(self, conf, *extra):
        file = self.tmp / "modelo.json"
        file.write_bytes(json.dumps(conf).encode("utf-8"))
        return databricks_job.parse_args(["--catalog", "c", "--schema", "s", "--model", str(file),
                                          "--secret-store", "cofre", "--model-key", "chave-m", *extra])

    def test_reserved_variable_is_refused_in_the_configuration(self):
        for name in ("PATH", "TMPDIR", "PYTHONPATH", "LC_ALL", "HOME"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError) as e:
                    model_mod.check_config({"credential_variable": name})
                self.assertEqual(str(e.exception), model_mod.text("model.config.reserved_variable"))

    def test_existing_or_platform_variable_fails_before_the_secret_store(self):
        store = mock.Mock(return_value="credencial")
        existing = "BEHAVIORS_TEST_ALREADY_SET"
        with mock.patch.dict(os.environ, {existing: "valor-de-antes"}):
            for name in (existing, "DATABRICKS_HOST", "SPARK_HOME"):
                with self.subTest(name=name):
                    conf = {"mode": "api", "provider": "anthropic", "credential_variable": name}
                    with self.assertRaises(ValueError):
                        databricks_job.connect_model(self.args(conf), store)
            self.assertEqual(os.environ[existing], "valor-de-antes")
        store.assert_not_called()
        conf = {"mode": "api", "provider": "anthropic", "credential_variable": "BEHAVIORS_TEST_FREE"}
        self.assertEqual(databricks_job.connect_model(self.args(conf), store)[2], "BEHAVIORS_TEST_FREE")

    def test_discovery_budget_reaches_the_job(self):
        conf = {"mode": "session"}
        self.assertEqual(databricks_job._config(self.args(conf, "--discovery-budget", "5000"))
                         ["discovery_token_budget"], 5000)
        self.assertNotIn("discovery_token_budget", databricks_job._config(self.args(conf)))
        self.assertNotIn("discovery_token_budget",
                         databricks_job._config(self.args(conf, "--discovery-budget", "")))
        t = (ROOT / "installation" / "example-databricks" / "databricks.yml").read_bytes().decode("utf-8")
        t = t.replace("\r\n", "\n")
        self.assertRegex(t, r"\n  discovery_budget:\n\s+description: .+\n\s+default: \"\"\n")
        self.assertIn("- --discovery-budget\n              - ${var.discovery_budget}\n", t)


if __name__ == "__main__":
    unittest.main()

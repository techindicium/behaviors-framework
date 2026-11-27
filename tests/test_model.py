"""M26, front 3b, step 3: the model call (`model.py`) and the service adapter, with stand-ins only.

- the injected transport; the fake credential comes from the environment on each call and never appears in an error;
- the two rounds, the dossiers of `dossies.txt` and the token budget that stops without error;
- the usage per dimension x model, with the cache written in both durations;
- the adapter: the body with the prefix cache, the API version, the usage read from the answer and the fixed-text
  errors;
- no network."""

from __future__ import annotations

import json
import os
import socket
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE
sys.path.insert(0, str(PEOPLE))

import model  # noqa: E402
from adapters import model_anthropic  # noqa: E402

CREDENTIAL = "credencial-falsa-de-teste-0000"
SYSTEM = "Instruções fixas do juiz de pessoas (inventadas)."


class Transport:
    """Answers with fixed tokens and records each call. `answers` are the texts, in order."""

    def __init__(self, answers=("ok",), tokens=None, model_id="modelo-a"):
        self.answers, self.calls = list(answers), []
        self.tokens = tokens or {"input_tokens": 60, "output_tokens": 20, "cache_read_tokens": 15,
                                 "cache_write_5m_tokens": 5}
        self.model_id = model_id

    def send(self, credential, system, request):
        self.calls.append((credential, system, request))
        text = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return {"text": text, "model": self.model_id, **self.tokens}


class Base(unittest.TestCase):
    def setUp(self):
        def refuse(*_a, **_k):
            raise AssertionError("the model test does not use the network")
        for target in (mock.patch.object(socket, "socket", refuse),
                       mock.patch.dict(os.environ, {model.CREDENTIAL_VARIABLE: CREDENTIAL})):
            target.start()
            self.addCleanup(target.stop)


class Call(Base):
    def test_transport_receives_the_credential_from_the_environment(self):
        t = Transport()
        r = model.Model(t).call(SYSTEM, "o dossiê")
        self.assertEqual(t.calls, [(CREDENTIAL, SYSTEM, "o dossiê")])
        self.assertEqual(r, {"text": "ok", "model": "modelo-a", "input_tokens": 60, "output_tokens": 20,
                             "cache_read_tokens": 15, "cache_write_5m_tokens": 5, "cache_write_1h_tokens": 0})

    def test_credential_is_read_on_each_call(self):
        t = Transport()
        m = model.Model(t)
        m.call(SYSTEM, "um")
        with mock.patch.dict(os.environ, {model.CREDENTIAL_VARIABLE: "outra-falsa"}):
            m.call(SYSTEM, "dois")
        self.assertEqual([c[0] for c in t.calls], [CREDENTIAL, "outra-falsa"])

    def test_without_credential_nothing_is_called(self):
        t = Transport()
        with mock.patch.dict(os.environ, {}, clear=True), self.assertRaises(model.ModelMissingCredential) as e:
            model.Model(t).call(SYSTEM, "o dossiê")
        self.assertEqual(str(e.exception), model.NO_CREDENTIAL)
        self.assertEqual(t.calls, [])

    def test_transport_error_does_not_carry_the_credential(self):
        class Leaks:
            def send(self, credential, system, request):
                raise RuntimeError(f"falhou com a chave {credential} no pedido {request}")

        with self.assertRaises(model.ModelFailed) as e:
            model.Model(Leaks()).call(SYSTEM, "texto-do-dossie")
        self.assertEqual(str(e.exception), "a chamada ao modelo falhou (RuntimeError)")
        self.assertIsNone(e.exception.__cause__)
        self.assertTrue(e.exception.__suppress_context__)

    def test_answer_out_of_format(self):
        for bad in ({"text": "x"}, {"text": "x", "model": "m", "output_tokens": -1},
                    {"text": "x", "model": "m", "input_tokens": True}, None):
            with self.subTest(bad), self.assertRaises(model.ModelFailed):
                model.normalize(bad)
        # without the split by duration, the written cache goes entirely into the 5-minute one
        r = model.normalize({"text": "x", "model": "m", "cache_write_tokens": 40})
        self.assertEqual((r["cache_write_5m_tokens"], r["cache_write_1h_tokens"], r["input_tokens"]), (40, 0, 0))


DOSSIERS = "comunicacao\tR/P/a.md\n\nlinha-sem-tab\nautonomia\tR/P/b.md\n"
TEXTS = {"R/P/a.md": "dossiê A", "R/P/b.md": "dossiê B"}


class Dossiers(Base):
    def judge(self, transport, validate=lambda t: [], budget=None, dossiers=DOSSIERS):
        return model.judge_dossiers(dossiers, model.Model(transport), validate, budget, SYSTEM,
                                    read=TEXTS.__getitem__)

    def test_one_per_line_of_dossies_txt(self):
        t = Transport()
        r = self.judge(t)
        self.assertEqual([c[2] for c in t.calls], ["dossiê A", "dossiê B"])
        self.assertEqual([(j["dimension"], j["rounds"]) for j in r["judged"]], [("comunicacao", 1), ("autonomia", 1)])
        self.assertEqual((r["summary"]["dossiers"], r["summary"]["malformed"], r["summary"]["judged"]), (2, 1, 2))

    def test_two_rounds_at_most(self):
        t = Transport(answers=("ruim", "boa", "ruim"))
        r = self.judge(t, validate=lambda text: [] if text == "boa" else ["falta o campo veredito"])
        self.assertEqual(len(t.calls), 4)  # A: bad, good; B: bad, bad
        self.assertIn(model.SECOND_ROUND_NOTE, t.calls[1][2])
        self.assertIn("- falta o campo veredito", t.calls[1][2])
        self.assertTrue(t.calls[1][2].startswith("dossiê A"))
        summary = r["summary"]
        self.assertEqual((summary["judged"], summary["second_round"], summary["rejected"]), (1, 1, 1))
        self.assertEqual(r["judged"][0]["rounds"], 2)

    def test_budget_stops_without_error_and_counts_what_was_left(self):
        five = "".join(f"d{i}\tR/P/a.md\n" for i in range(5))
        t = Transport()  # 100 tokens per call
        r = self.judge(t, budget=250, dossiers=five)
        self.assertEqual(len(t.calls), 3)
        self.assertEqual((r["summary"]["judged"], r["summary"]["over_budget"], r["summary"]["tokens"]),
                         (3, 2, 300))
        r = self.judge(Transport(), budget=0, dossiers=five)
        self.assertEqual((r["summary"]["judged"], r["summary"]["over_budget"]), (0, 5))
        with self.assertRaises(ValueError):
            self.judge(Transport(), budget=-1)

    def test_budget_that_runs_out_between_rounds(self):
        t = Transport(answers=("ruim",))
        r = self.judge(t, validate=lambda text: ["errado"], budget=100)
        self.assertEqual(len(t.calls), 1)
        self.assertEqual((r["summary"]["rejected"], r["summary"]["over_budget"]), (0, 2))

    def test_one_dossier_failure_does_not_stop_the_others(self):
        class One(Transport):
            def send(self, credential, system, request):
                if request == "dossiê A":
                    raise TimeoutError("sem resposta")
                return super().send(credential, system, request)

        r = self.judge(One())
        self.assertEqual((r["summary"]["failures"], r["summary"]["judged"]), (1, 1))

    def test_without_credential_the_round_stops(self):
        with mock.patch.dict(os.environ, {}, clear=True), self.assertRaises(model.ModelMissingCredential):
            self.judge(Transport())

    def test_usage_comes_out_per_dimension_and_model_without_person(self):
        r = self.judge(Transport(tokens={"input_tokens": 10, "output_tokens": 2, "cache_write_1h_tokens": 7}))
        self.assertEqual(r["usage"], [
            {"dimension": "autonomia", "model": "modelo-a", "calls": 1, "input_tokens": 10, "output_tokens": 2,
             "cache_read_tokens": 0, "cache_write_5m_tokens": 0, "cache_write_1h_tokens": 7},
            {"dimension": "comunicacao", "model": "modelo-a", "calls": 1, "input_tokens": 10, "output_tokens": 2,
             "cache_read_tokens": 0, "cache_write_5m_tokens": 0, "cache_write_1h_tokens": 7}])


def answer(usage, stop="end_turn", model_id="claude-sonnet-5-5"):
    return json.dumps({"model": model_id, "stop_reason": stop, "usage": usage,
                       "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "veredito"}]}
                      ).encode("utf-8")


class Http:
    def __init__(self, status=200, body=b""):
        self.status, self.body, self.requests = status, body, []

    def __call__(self, url, headers, body):
        self.requests.append((url, headers, json.loads(body.decode("utf-8"))))
        return self.status, self.body


class ServiceAdapter(Base):
    def test_body_has_the_prefix_cache_and_the_version(self):
        http = Http(body=answer({"input_tokens": 30, "output_tokens": 9, "cache_read_input_tokens": 1200,
                                 "cache_creation_input_tokens": 80,
                                 "cache_creation": {"ephemeral_5m_input_tokens": 50,
                                                    "ephemeral_1h_input_tokens": 30}}))
        r = model.Model(model_anthropic.Adapter({}, send_http=http)).call(SYSTEM, "o dossiê")
        url, headers, body = http.requests[0]
        self.assertEqual(url, model_anthropic.URL)
        self.assertEqual((headers["x-api-key"], headers["anthropic-version"], headers["anthropic-beta"]),
                         (CREDENTIAL, "2026-10-21", model_anthropic.BETA_FALLBACK))
        self.assertEqual(body["system"], [{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}])
        self.assertEqual(body["messages"], [{"role": "user", "content": "o dossiê"}])
        self.assertEqual((body["model"], body["fallbacks"]), ("claude-sonnet-5-5", "default"))
        for forbidden in ("temperature", "top_p", "top_k"):
            self.assertNotIn(forbidden, body)
        self.assertEqual(r, {"text": "veredito", "model": "claude-sonnet-5-5", "input_tokens": 30,
                             "output_tokens": 9, "cache_read_tokens": 1200, "cache_write_5m_tokens": 50,
                             "cache_write_1h_tokens": 30})

    def test_without_duration_in_the_answer_goes_to_5_minutes(self):
        http = Http(body=answer({"input_tokens": 1, "output_tokens": 1, "cache_creation_input_tokens": 80}))
        r = model.Model(model_anthropic.Adapter({"cache_ttl": "1h", "fallbacks": None},
                                                send_http=http)).call(SYSTEM, "x")
        self.assertEqual((r["cache_write_5m_tokens"], r["cache_write_1h_tokens"]), (80, 0))
        _, headers, body = http.requests[0]
        self.assertEqual(body["system"][0]["cache_control"], {"type": "ephemeral", "ttl": "1h"})
        self.assertNotIn("fallbacks", body)
        self.assertNotIn("anthropic-beta", headers)

    def test_model_that_answered_is_the_answer_s(self):
        http = Http(body=answer({"input_tokens": 1, "output_tokens": 1}, model_id="outro-modelo"))
        r = model.Model(model_anthropic.Adapter({}, send_http=http)).call(SYSTEM, "x")
        self.assertEqual(r["model"], "outro-modelo")

    def test_errors_with_fixed_text(self):
        cases = ((Http(status=401, body=CREDENTIAL.encode()), "a chamada ao modelo falhou (ServiceError)"),
                 (Http(body=answer({"input_tokens": 1, "output_tokens": 1}, stop="refusal")), None),
                 (Http(body=answer({"input_tokens": 1, "output_tokens": 1}, stop="max_tokens")), None),
                 (Http(body=b"nao-e-json " + CREDENTIAL.encode()), None))
        for http, text in cases:
            with self.subTest(http.status), self.assertRaises(model.ModelFailed) as e:
                model.Model(model_anthropic.Adapter({}, send_http=http)).call(SYSTEM, "x")
            self.assertNotIn(CREDENTIAL, str(e.exception))
            if text:
                self.assertEqual(str(e.exception), text)
        with self.assertRaises(model_anthropic.ServiceError) as e:
            model_anthropic.Adapter({}, send_http=Http(status=500, body=b"corpo-secreto")).send(
                CREDENTIAL, SYSTEM, "x")
        self.assertEqual(str(e.exception), "o serviço respondeu HTTP 500")

    def test_without_system_the_body_has_no_empty_block(self):
        """The discovery calls without a system prompt (the instruction goes in the request): the service refuses the
        empty text block."""
        http = Http(body=answer({"input_tokens": 1, "output_tokens": 1}))
        model.Model(model_anthropic.Adapter({}, send_http=http)).call("", "x")
        self.assertNotIn("system", http.requests[0][2])

    def test_configuration(self):
        for bad in ({"model": "Modelo Com Espaço"}, {"cache_ttl": "2h"}, {"max_tokens": 0},
                    {"fallbacks": ["um"]}, {"structured_output": "sim"}, {"effort": "altissimo"}):
            with self.subTest(bad), self.assertRaises(ValueError):
                model_anthropic.Adapter(bad, send_http=Http())

    def test_schema_goes_as_structured_output(self):
        """Phase 4: the call's JSON Schema goes in `output_config.format`, with the effort when configured; without a
        schema or with structured output off, no `format`."""
        schema = {"type": "object", "additionalProperties": False, "required": ["a"],
                  "properties": {"a": {"type": "string"}}}
        http = Http(body=answer({"input_tokens": 1, "output_tokens": 1}))
        model.Model(model_anthropic.Adapter({"effort": "medium"}, send_http=http)).call(
            SYSTEM, "x", schema)
        self.assertEqual(http.requests[0][2]["output_config"],
                         {"format": {"type": "json_schema", "schema": schema}, "effort": "medium"})
        http = Http(body=answer({"input_tokens": 1, "output_tokens": 1}))
        model.Model(model_anthropic.Adapter({}, send_http=http)).call(SYSTEM, "x")
        self.assertNotIn("output_config", http.requests[0][2])
        http = Http(body=answer({"input_tokens": 1, "output_tokens": 1}))
        model.Model(model_anthropic.Adapter({"structured_output": False}, send_http=http)).call(
            SYSTEM, "x", schema)
        self.assertNotIn("output_config", http.requests[0][2])


ENDPOINT = "https://workspace-ficticio.exemplo.invalid/serving-endpoints/claude-ficticio/invocations"


def chat_answer(content="veredito", finish="stop", usage=None):
    return json.dumps({"model": "claude-ficticio", "choices": [
        {"index": 0, "finish_reason": finish, "message": {"role": "assistant", "content": content}}],
        "usage": usage if usage is not None else {"prompt_tokens": 120, "completion_tokens": 30,
                                                  "prompt_tokens_details": {"cached_tokens": 100}}}).encode("utf-8")


class DataPlatformAdapter(Base):
    """Phase 4: Claude served by the data platform, over HTTP with the token in the header, no network in the test."""

    def adapter(self, http, **config):
        from adapters import model_databricks
        return model_databricks.Adapter({"endpoint": ENDPOINT, **config}, send_http=http)

    def test_body_token_and_usage(self):
        http = Http(body=chat_answer())
        r = model.Model(self.adapter(http)).call(SYSTEM, "o dossiê", {"type": "object"})
        url, headers, body = http.requests[0]
        self.assertEqual(url, ENDPOINT)
        self.assertEqual(headers["Authorization"], f"Bearer {CREDENTIAL}")
        self.assertEqual(body["messages"], [{"role": "system", "content": SYSTEM},
                                            {"role": "user", "content": "o dossiê"}])
        self.assertNotIn("response_format", body)  # off by default until phase 8 confirms
        # the model is the price table's id, and the cache read comes out of the input
        self.assertEqual(r, {"text": "veredito", "model": "claude-sonnet-5-5", "input_tokens": 20,
                             "output_tokens": 30, "cache_read_tokens": 100, "cache_write_5m_tokens": 0,
                             "cache_write_1h_tokens": 0})

    def test_without_system_only_the_person_s_message(self):
        http = Http(body=chat_answer())
        model.Model(self.adapter(http)).call("", "o pedido")
        self.assertEqual(http.requests[0][2]["messages"], [{"role": "user", "content": "o pedido"}])

    def test_structured_output_on_and_content_in_blocks(self):
        http = Http(body=chat_answer(content=[{"type": "text", "text": "{\"a\": "}, {"type": "text", "text": "1}"}],
                                     usage={"prompt_tokens": 5, "completion_tokens": 2}))
        r = model.Model(self.adapter(http, structured_output=True, model="claude-opus-5-5")).call(
            SYSTEM, "x", {"type": "object"})
        self.assertEqual(http.requests[0][2]["response_format"]["json_schema"]["schema"], {"type": "object"})
        self.assertEqual((r["text"], r["model"], r["input_tokens"], r["cache_read_tokens"]),
                         ('{"a": 1}', "claude-opus-5-5", 5, 0))

    def test_errors_with_fixed_text_and_without_the_token(self):
        from adapters import model_databricks
        cases = (Http(status=403, body=CREDENTIAL.encode()), Http(body=chat_answer(finish="length")),
                 Http(body=chat_answer(finish="content_filter")), Http(body=b"<html>" + CREDENTIAL.encode()),
                 Http(body=json.dumps({"choices": []}).encode()))
        for http in cases:
            with self.subTest(http.status), self.assertRaises(model.ModelFailed) as e:
                model.Model(self.adapter(http)).call(SYSTEM, "x")
            self.assertEqual(str(e.exception), "a chamada ao modelo falhou (ServiceError)")
        with self.assertRaises(model_databricks.ServiceError) as e:
            self.adapter(Http(status=401, body=CREDENTIAL.encode())).send(CREDENTIAL, SYSTEM, "x")
        self.assertEqual(str(e.exception), "o serviço respondeu HTTP 401")

    def test_configuration(self):
        from adapters import model_databricks
        for bad in ({}, {"endpoint": "http://sem-tls/serving-endpoints/x/invocations"},
                    {"endpoint": ENDPOINT + "?token=x"}, {"endpoint": ENDPOINT, "max_tokens": True},
                    {"endpoint": ENDPOINT, "structured_output": 1}, {"endpoint": ENDPOINT, "model": "A B"}):
            with self.subTest(bad), self.assertRaises(ValueError):
                model_databricks.Adapter(bad, send_http=Http())


class Configuration(Base):
    """Phase 4: the `mode` key chooses `api` or `session`; the provider is the adapter's name; the credential only by
    the variable's name; the errors come from the texts file, without the value."""

    def test_default_is_the_session(self):
        self.assertIsNone(model.connect(None))
        self.assertIsNone(model.connect({"mode": "session"}))
        self.assertEqual(model.check_config({})["judges"], 1)

    def test_api_turns_on_the_provider_s_adapter(self):
        m = model.connect({"mode": "api", "provider": "anthropic", "model": "claude-sonnet-5-5", "cache_ttl": "1h"})
        self.assertIsInstance(m.transport, model_anthropic.Adapter)
        self.assertEqual((m.transport.cache_ttl, m.variable), ("1h", model.CREDENTIAL_VARIABLE))
        m = model.connect({"mode": "api", "provider": "databricks", "endpoint": ENDPOINT,
                           "credential_variable": "OUTRA_VARIAVEL"})
        self.assertEqual((type(m.transport).__name__, m.variable), ("Adapter", "OUTRA_VARIAVEL"))
        self.assertEqual(m.transport.endpoint, ENDPOINT)

    def test_wrong_configuration_with_fixed_text(self):
        cases = (([], "model.config.not_an_object"), ({"mode": "auto"}, "model.config.mode"),
                 ({"mode": "api"}, "model.config.provider"), ({"mode": "api", "provider": "../fora"},
                                                              "model.config.provider"),
                 ({"mode": "api", "provider": "nenhum_assim"}, "model.config.provider_without_adapter"),
                 ({"credential_variable": "chave-em-texto"}, "model.config.credential_variable"),
                 ({"judges": 2}, "model.config.judges"), ({"judges": True}, "model.config.judges"),
                 ({"judge_token_budget": 0}, "model.config.budget"))
        for config, key in cases:
            with self.subTest(config), self.assertRaises(ValueError) as e:
                model.connect(config)
            self.assertEqual(str(e.exception), model.text(key))

    def test_texts_fall_back_to_portuguese(self):
        self.assertEqual(model.text("model.config.mode", "en"), "model.mode: api or session")
        self.assertEqual(model.text("model.config.mode"), "model.mode: api ou session")
        with self.assertRaises(KeyError):
            model.text("modelo.nao_existe")

    def test_sum_usage_per_model_in_the_stage(self):
        usages = [{"dimension": "all", "model": "m", "calls": 2, "input_tokens": 10, "output_tokens": 1},
                  {"dimension": "all", "model": "m", "calls": 1, "input_tokens": 5, "cache_read_tokens": 7},
                  {"dimension": "x", "model": "n", "calls": 1, "output_tokens": 3}]
        self.assertEqual(model.sum_usage(usages, "judge"), [
            {"stage": "judge", "model": "m", "calls": 3, "input_tokens": 15, "output_tokens": 1,
             "cache_read_tokens": 7, "cache_write_5m_tokens": 0, "cache_write_1h_tokens": 0},
            {"stage": "judge", "model": "n", "calls": 1, "input_tokens": 0, "output_tokens": 3,
             "cache_read_tokens": 0, "cache_write_5m_tokens": 0, "cache_write_1h_tokens": 0}])


if __name__ == "__main__":
    unittest.main()

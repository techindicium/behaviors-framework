"""The Databricks model adapter through the Unity Gateway chat address, only with doubles.

- the gateway address takes the model service's three-part name (`gateway_model`), which goes in the body's `model`;
- the price id (`model`) stays the one in the usage;
- `gateway_model` is required with the gateway and refused with the serving endpoint;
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
from adapters import model_databricks  # noqa: E402

CREDENTIAL = "fake-test-credential-0000"
SYSTEM = "Fixed judge instructions (made up)."
GATEWAY = "https://fictitious-workspace.example.invalid/ai-gateway/mlflow/v1/chat/completions"
SERVING = "https://fictitious-workspace.example.invalid/serving-endpoints/fictitious-claude/invocations"
SERVICE = "fictitious_catalog.models.fictitious-claude"


def chat_response(content="verdict", finish="stop", usage=None):
    return json.dumps({"model": "fictitious", "choices": [
        {"index": 0, "finish_reason": finish, "message": {"role": "assistant", "content": content}}],
        "usage": usage if usage is not None else {"prompt_tokens": 120, "completion_tokens": 30,
                                                  "prompt_tokens_details": {"cached_tokens": 100}}}).encode("utf-8")


class Http:
    def __init__(self, status=200, body=b""):
        self.status, self.body, self.requests = status, body, []

    def __call__(self, url, headers, body):
        self.requests.append((url, headers, json.loads(body.decode("utf-8"))))
        return self.status, self.body


class Gateway(unittest.TestCase):
    def setUp(self):
        def refuse(*_a, **_k):
            raise AssertionError("the model test does not use the network")
        for target in (mock.patch.object(socket, "socket", refuse),
                       mock.patch.dict(os.environ, {model.CREDENTIAL_VARIABLE: CREDENTIAL})):
            target.start()
            self.addCleanup(target.stop)

    def test_the_service_name_goes_in_the_body_and_the_price_id_in_the_usage(self):
        http = Http(body=chat_response())
        adapter = model_databricks.Adapter({"endpoint": GATEWAY, "gateway_model": SERVICE}, send_http=http)
        r = model.Model(adapter).call(SYSTEM, "the dossier")
        url, headers, body = http.requests[0]
        self.assertEqual(url, GATEWAY)
        self.assertEqual(headers["Authorization"], f"Bearer {CREDENTIAL}")
        self.assertEqual(body["model"], SERVICE)
        # with the gateway, the system goes marked for the prompt cache
        self.assertEqual(body["messages"], [
            {"role": "system", "content": [{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}]},
            {"role": "user", "content": "the dossier"}])
        self.assertEqual(r, {"text": "verdict", "model": model_databricks.DEFAULT_MODEL, "input_tokens": 20,
                             "output_tokens": 30, "cache_read_tokens": 100, "cache_write_5m_tokens": 0,
                             "cache_write_1h_tokens": 0})

    def test_the_serving_endpoint_body_has_no_model_and_no_cache_mark(self):
        http = Http(body=chat_response())
        model.Model(model_databricks.Adapter({"endpoint": SERVING}, send_http=http)).call(SYSTEM, "x")
        self.assertNotIn("model", http.requests[0][2])
        self.assertEqual(http.requests[0][2]["messages"][0], {"role": "system", "content": SYSTEM})

    def test_the_cache_mark_can_be_turned_off(self):
        http = Http(body=chat_response())
        adapter = model_databricks.Adapter({"endpoint": GATEWAY, "gateway_model": SERVICE, "prompt_cache": False},
                                           send_http=http)
        model.Model(adapter).call(SYSTEM, "x")
        self.assertEqual(http.requests[0][2]["messages"][0], {"role": "system", "content": SYSTEM})

    def test_the_gateway_cache_fields_come_out_of_the_input(self):
        """The gateway's usage (as it came on 2026-11-27): the cache read and the cache written are inside
        `prompt_tokens`; they come out of the input and go to their own fields, with the 1-hour part apart."""
        cases = (({"prompt_tokens": 3789, "completion_tokens": 16, "cache_read_input_tokens": 0,
                   "cache_creation_input_tokens": 3776,
                   "cache_creation": {"ephemeral_5m_input_tokens": 3776, "ephemeral_1h_input_tokens": 0}},
                  (13, 16, 0, 3776, 0)),
                 ({"prompt_tokens": 3780, "completion_tokens": 16, "cache_read_input_tokens": 3767,
                   "cache_creation_input_tokens": 0}, (13, 16, 3767, 0, 0)),
                 ({"prompt_tokens": 500, "completion_tokens": 5, "cache_creation_input_tokens": 300,
                   "cache_creation": {"ephemeral_5m_input_tokens": 100, "ephemeral_1h_input_tokens": 200}},
                  (200, 5, 0, 100, 200)))
        for usage, expected in cases:
            with self.subTest(usage=usage):
                http = Http(body=chat_response(usage=usage))
                adapter = model_databricks.Adapter({"endpoint": GATEWAY, "gateway_model": SERVICE}, send_http=http)
                r = model.Model(adapter).call(SYSTEM, "x")
                self.assertEqual(tuple(r[k] for k in ("input_tokens", "output_tokens", "cache_read_tokens",
                                                      "cache_write_5m_tokens", "cache_write_1h_tokens")), expected)

    def test_retries_on_429_5xx_and_network_with_a_growing_wait(self):
        waits = []

        class Sequence(Http):
            def __init__(self, statuses):
                super().__init__()
                self.statuses = list(statuses)

            def __call__(self, url, headers, body):
                super().__call__(url, headers, body)
                status = self.statuses.pop(0)
                return status, (chat_response() if status == 200 else b"")
        http = Sequence([429, 0, 503, 200])
        adapter = model_databricks.Adapter({"endpoint": GATEWAY, "gateway_model": SERVICE}, send_http=http,
                                           sleep=waits.append)
        r = model.Model(adapter).call(SYSTEM, "x")
        self.assertEqual((r["text"], len(http.requests), waits), ("verdict", 4, [2, 4, 8]))
        # another status fails at once; too many failures stop at the limit, with the fixed text
        for statuses, calls in (([403], 1), ([500] * 3, 3)):
            waits.clear()
            http = Sequence(statuses)
            adapter = model_databricks.Adapter({"endpoint": GATEWAY, "gateway_model": SERVICE, "retries": 2},
                                               send_http=http, sleep=waits.append)
            with self.subTest(statuses=statuses), self.assertRaises(model.ModelFailed) as e:
                model.Model(adapter).call(SYSTEM, "x")
            self.assertEqual((len(http.requests), str(e.exception)),
                             (calls, "a chamada ao modelo falhou (ServiceError)"))
        self.assertEqual(model_databricks.Adapter({"endpoint": GATEWAY, "gateway_model": SERVICE}).retries, 4)

    def test_errors_keep_the_fixed_text(self):
        for http in (Http(status=429, body=CREDENTIAL.encode()), Http(body=chat_response(finish="length"))):
            adapter = model_databricks.Adapter({"endpoint": GATEWAY, "gateway_model": SERVICE}, send_http=http,
                                               sleep=lambda _s: None)
            with self.subTest(http.status), self.assertRaises(model.ModelFailed) as e:
                model.Model(adapter).call(SYSTEM, "x")
            self.assertEqual(str(e.exception), "a chamada ao modelo falhou (ServiceError)")

    def test_configuration(self):
        for bad in ({"endpoint": GATEWAY},
                    {"endpoint": GATEWAY, "gateway_model": "two.parts"},
                    {"endpoint": GATEWAY, "gateway_model": "a.b.c d"},
                    {"endpoint": GATEWAY, "gateway_model": 3},
                    {"endpoint": SERVING, "gateway_model": SERVICE},
                    {"endpoint": GATEWAY + "?x=1", "gateway_model": SERVICE},
                    {"endpoint": GATEWAY, "gateway_model": SERVICE, "prompt_cache": "yes"},
                    {"endpoint": GATEWAY, "gateway_model": SERVICE, "retries": 11},
                    {"endpoint": GATEWAY, "gateway_model": SERVICE, "retries": True},
                    {"endpoint": "http://no-tls/ai-gateway/mlflow/v1/chat/completions", "gateway_model": SERVICE}):
            with self.subTest(bad), self.assertRaises(ValueError):
                model_databricks.Adapter(bad, send_http=Http())


if __name__ == "__main__":
    unittest.main()

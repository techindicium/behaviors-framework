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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "platform" / "people"))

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
        self.assertEqual(body["messages"], [{"role": "system", "content": SYSTEM},
                                            {"role": "user", "content": "the dossier"}])
        self.assertEqual(r, {"text": "verdict", "model": model_databricks.DEFAULT_MODEL, "input_tokens": 20,
                             "output_tokens": 30, "cache_read_tokens": 100, "cache_write_5m_tokens": 0,
                             "cache_write_1h_tokens": 0})

    def test_the_serving_endpoint_body_has_no_model(self):
        http = Http(body=chat_response())
        model.Model(model_databricks.Adapter({"endpoint": SERVING}, send_http=http)).call(SYSTEM, "x")
        self.assertNotIn("model", http.requests[0][2])

    def test_errors_keep_the_fixed_text(self):
        for http in (Http(status=429, body=CREDENTIAL.encode()), Http(body=chat_response(finish="length"))):
            adapter = model_databricks.Adapter({"endpoint": GATEWAY, "gateway_model": SERVICE}, send_http=http)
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
                    {"endpoint": "http://no-tls/ai-gateway/mlflow/v1/chat/completions", "gateway_model": SERVICE}):
            with self.subTest(bad), self.assertRaises(ValueError):
                model_databricks.Adapter(bad, send_http=Http())


if __name__ == "__main__":
    unittest.main()

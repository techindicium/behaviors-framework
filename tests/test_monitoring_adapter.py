"""F3 of the new judge (D55): the example adapter (`platform/monitoring/adapters/langfuse.py`) against a local stand-in
server (`http.server` in a thread, on 127.0.0.1). No real tool; the credential is fake and comes from the environment
through variable names of the test's own.

The format of the stand-in's answers imitates the public read API of the example's tool, as the adapter describes it;
that it answers like this is NOT CONFIRMED (session 2 checks it).
"""

from __future__ import annotations

import base64
import contextlib
import io
import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
import traceback
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import MONITORING, PLATFORM

sys.path.insert(0, str(PLATFORM))
from monitoring import fetch_conversation, to_jsonl  # noqa: E402
from monitoring.adapters import langfuse  # noqa: E402
from monitoring.interface import AuthenticationError, MalformedResponse, SourceError  # noqa: E402
CLAUDE = json.loads((PLATFORM / "people" / "profiles" / "assistant.json").read_text(encoding="utf-8"))  # the assistant profile (tool names)

S = "7d2e9c41-5a3b-4f80-9e16-2b4c8d0a6e73"
START, END = "2026-11-21T10:00:00Z", "2026-11-21T12:00:00Z"
PUB, SEC = "pk-dubleteste", "sk-segredo-que-nao-pode-vazar-qx"
VARS = {"var_public_key": "BEHAVIORS_TEST_MON_PUB", "var_secret_key": "BEHAVIORS_TEST_MON_SEC",
        "var_host": "BEHAVIORS_TEST_MON_END"}


def obs(oid: str, event: str, minute: int, seq: int, **attributes) -> dict:
    return {"id": oid, "name": f"claude_code.{event}", "startTime": f"2026-11-21T11:{minute:02d}:00.000Z",
            "metadata": {"attributes": {"session.id": S, "service.name": "claude-code", "event.name": event,
                                        "event.sequence": str(seq), **attributes}},
            "input": None, "output": None}


WITH_CONTENT = {
    "t1": [obs("o1", "user_prompt", 1, 1, prompt="Preciso do resumo das vendas."),
           obs("o2", "assistant_response", 2, 2, response="Vou ler a planilha e te mostro."),
           obs("o3", "tool_result", 3, 3, tool_name="Read", success="true", tool_use_id="tu3",
               tool_input=json.dumps({"file_path": "vendas.csv"}), tool_output="loja;total")],
    "t2": [obs("o4", "assistant_response", 4, 4, response="Aqui está o resumo: ..."),
           obs("o5", "api_request", 4, 5, model="m")],
}
WITHOUT_CONTENT = {"t9": [obs("o9", "user_prompt", 1, 1, prompt_length="31"),
                          obs("o10", "tool_result", 2, 2, tool_name="Read", success="true")]}


class StandIn:
    """The stand-in server. `mode`: normal | auth | junk | no_data | obs_no_id | obs_no_time | other_session |
    no_meta | no_session | redirect (302 to `self.target`)."""

    def __init__(self, traces: dict):
        self.traces, self.mode, self.requests, self.target = traces, "normal", [], None
        stand_in = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                url = urlparse(self.path)
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                stand_in.requests.append((url.path, q, self.headers.get("Authorization")))
                if stand_in.mode == "redirect":
                    self.send_response(302)
                    self.send_header("Location", stand_in.target + self.path)
                    self.end_headers()
                    return
                status, body = stand_in.respond(url.path, q, self.headers.get("Authorization"))
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def respond(self, path, q, auth):
        expected = "Basic " + base64.b64encode(f"{PUB}:{SEC}".encode()).decode()
        if self.mode == "auth" or auth != expected:
            return 401, json.dumps({"message": "Invalid credentials"}).encode()
        if self.mode == "junk":
            return 200, b"<html>erro</html>"
        if self.mode == "no_data":
            return 200, json.dumps({"items": []}).encode()
        page = int(q.get("page", "1"))
        if path == "/api/public/traces":
            ids = list(self.traces) if q.get("sessionId") == S else []
            session = "outra" if self.mode == "other_session" else S
            data = [{"id": t, "sessionId": session} for t in ids]
            if self.mode == "no_session":
                data = [{"id": t} for t in self.traces]  # the tool ignored the filter and does not say the session
            return 200, json.dumps({"data": data, "meta": {"page": 1, "totalPages": 1}}).encode()
        if path == "/api/public/observations":
            everything = [json.loads(json.dumps(o)) for o in self.traces.get(q.get("traceId"), [])]
            if self.mode == "obs_no_id" and everything:
                everything[0].pop("id")
            if self.mode == "obs_no_time" and everything:
                everything[0]["startTime"] = None
                everything[0]["metadata"] = {"attributes": {"event.name": "user_prompt"}}
            if self.mode == "no_session":
                for o in everything:
                    o["metadata"]["attributes"].pop("session.id")
            # two observations per page, so the test goes through pagination
            pages = [everything[i:i + 2] for i in range(0, len(everything), 2)] or [[]]
            body = {"data": pages[page - 1] if page <= len(pages) else [],
                    "meta": {"page": page, "totalPages": len(pages)}}
            if self.mode == "no_meta":
                body.pop("meta")
            return 200, json.dumps(body).encode()
        return 404, b"{}"


class WithStandIn(unittest.TestCase):
    traces = WITH_CONTENT

    def setUp(self):
        self.stand_in = StandIn(self.traces)
        self.addCleanup(self.stand_in.close)
        env = {VARS["var_public_key"]: PUB, VARS["var_secret_key"]: SEC,
               VARS["var_host"]: self.stand_in.address}
        p = mock.patch.dict(os.environ, env)
        p.start()
        self.addCleanup(p.stop)
        self.adapter = langfuse.Adapter(**VARS, timeout=5)

    def fetch(self, surface="code"):
        return fetch_conversation(self.adapter, S, START, END, surface, profile=CLAUDE)


class SessionFound(WithStandIn):
    def test_events_in_order_with_pagination(self):
        r = self.fetch()
        self.assertEqual([e["type"] for e in r["events"]], [
            "person_message", "assistant_message", "tool_call", "tool_returned", "assistant_message"])
        self.assertEqual(r["level"], "N3", "with no subagent requested, the conversation is complete (FORMAT.md)")
        self.assertEqual(r["missing"], [])
        self.assertEqual(r["events"][0]["source"], {"line": None, "uuid": "t1/o1"})
        self.assertEqual(r["header"]["origin"]["reader"], "monitoring:langfuse")
        self.assertEqual(r["records"]["ignored"], {"api_request": 1})
        obs_t1 = [q for c, q, _ in self.stand_in.requests if c == "/api/public/observations" and q["traceId"] == "t1"]
        self.assertEqual([q["page"] for q in obs_t1], ["1", "2"])
        self.assertTrue(to_jsonl(r).startswith(b'{"schema": "conversation/1"'))

    def test_request_carries_session_window_and_credential(self):
        self.fetch()
        path, q, auth = self.stand_in.requests[0]
        self.assertEqual(path, "/api/public/traces")
        self.assertEqual((q["sessionId"], q["fromTimestamp"], q["toTimestamp"]), (S, START, END))
        self.assertEqual(auth, "Basic " + base64.b64encode(f"{PUB}:{SEC}".encode()).decode())

    def test_trace_of_another_session_fails_loudly(self):
        self.stand_in.mode = "other_session"
        with self.assertRaises(MalformedResponse):
            self.fetch()

    def test_without_session_confirmation_fails_loudly(self):
        # I5: the tool ignored the filter, the trace does not say the session and neither do the records.
        self.stand_in.mode = "no_session"
        with self.assertRaises(MalformedResponse):
            self.fetch()

    def test_pagination_without_metadata_fails_loudly(self):
        # I6: without meta.totalPages, there is no way to know whether the list ended.
        self.stand_in.mode = "no_meta"
        with self.assertRaises(MalformedResponse):
            self.fetch()

    def test_empty_page_before_the_end_fails_loudly(self):
        answers = iter([b'{"data": [{"id": "t1", "sessionId": "%s"}], "meta": {"totalPages": 1}}' % S.encode(),
                        b'{"data": [], "meta": {"totalPages": 3}}'])
        a = langfuse.Adapter(**VARS, transport=lambda url, c, t: (200, next(answers)))
        with self.assertRaises(MalformedResponse):
            fetch_conversation(a, S, START, END, profile=CLAUDE)


class Redirect(WithStandIn):
    """I4: the credential never leaves the configured address."""

    def test_does_not_follow_the_redirect(self):
        other = StandIn(WITH_CONTENT)
        self.addCleanup(other.close)
        self.stand_in.mode, self.stand_in.target = "redirect", other.address
        with self.assertRaises(SourceError) as ctx:
            self.fetch()
        self.assertIn("redirect refused", str(ctx.exception))
        self.assertEqual(other.requests, [], "the other address received nothing, not even the credential")

    def test_http_outside_the_machine_refused_without_network(self):
        calls = []
        a = langfuse.Adapter(**VARS, transport=lambda url, c, t: calls.append(url) or (200, b"{}"))
        for address in ("http://monitor.invalid", "http://10.0.0.5:3000", "ftp://127.0.0.1"):
            with self.subTest(address=address), mock.patch.dict(os.environ, {VARS["var_host"]: address}):
                with self.assertRaises(SourceError):
                    fetch_conversation(a, S, START, END, profile=CLAUDE)
        self.assertEqual(calls, [])

    def test_https_outside_the_machine_and_local_http_accepted(self):
        calls = []
        answer = b'{"data": [], "meta": {"totalPages": 0}}'
        a = langfuse.Adapter(**VARS, transport=lambda url, c, t: calls.append(url) or (200, answer))
        for address in ("https://monitor.invalid", "http://localhost:3000"):
            with mock.patch.dict(os.environ, {VARS["var_host"]: address}):
                self.assertIsNone(fetch_conversation(a, S, START, END, profile=CLAUDE)["level"])
        self.assertEqual([u.split("/api")[0] for u in calls], ["https://monitor.invalid", "http://localhost:3000"])


class WithoutContent(WithStandIn):
    traces = WITHOUT_CONTENT

    def test_n1_and_what_was_missing(self):
        r = self.fetch()
        self.assertEqual(r["level"], "N1")
        self.assertEqual([e["type"] for e in r["events"]], ["tool_call"])
        self.assertEqual(r["missing"][0]["code"], "no_content")


class EmptyWindow(WithStandIn):
    traces = {}

    def test_nothing_in_the_window(self):
        r = self.fetch(surface=None)
        self.assertIsNone(r["level"])
        self.assertEqual(r["events"], [])
        self.assertEqual([f["code"] for f in r["missing"]], ["nothing_in_window"])
        self.assertEqual([c for c, _, _ in self.stand_in.requests], ["/api/public/traces"])


class Credential(WithStandIn):
    def without_leak(self, action):
        log, output, error = io.StringIO(), io.StringIO(), io.StringIO()
        handler = logging.StreamHandler(log)
        root = logging.getLogger()
        level = root.level
        root.addHandler(handler)
        root.setLevel(logging.DEBUG)
        try:
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(error):
                try:
                    action()
                except SourceError as e:
                    caught = e
                else:
                    self.fail("should have failed")
        finally:
            root.removeHandler(handler)
            root.setLevel(level)
        trace = "".join(traceback.format_exception(type(caught), caught, caught.__traceback__))
        for text in (str(caught), repr(caught), trace, repr(self.adapter), str(vars(self.adapter)), log.getvalue(),
                     output.getvalue(), error.getvalue()):
            self.assertNotIn(SEC, text)
            self.assertNotIn(base64.b64encode(f"{PUB}:{SEC}".encode()).decode(), text)
        return caught

    def test_credential_refused(self):
        self.stand_in.mode = "auth"
        e = self.without_leak(self.fetch)
        self.assertIsInstance(e, AuthenticationError)
        self.assertIn("HTTP 401", str(e))

    def test_missing_credential_does_not_even_call_the_network(self):
        with mock.patch.dict(os.environ, {VARS["var_secret_key"]: ""}):
            e = self.without_leak(self.fetch)
        self.assertIsInstance(e, AuthenticationError)
        self.assertIn(VARS["var_secret_key"], str(e), "says the variable name, never the value")
        self.assertEqual(self.stand_in.requests, [])

    def test_address_outside_http(self):
        with mock.patch.dict(os.environ, {VARS["var_host"]: "file:///etc/passwd"}):
            self.without_leak(self.fetch)
        self.assertEqual(self.stand_in.requests, [])

    def test_credential_does_not_stay_in_the_object(self):
        self.fetch()
        self.assertNotIn(SEC, str(vars(self.adapter)))


class OutOfFormat(WithStandIn):
    def test_fails_loudly(self):
        for mode in ("junk", "no_data", "obs_no_id", "obs_no_time"):
            with self.subTest(mode=mode):
                self.stand_in.mode = mode
                with self.assertRaises(MalformedResponse):
                    self.fetch()

    def test_injected_transport(self):
        calls = []

        def transport(url, headers, timeout):
            calls.append(url)
            return 200, b'{"data": "nao e lista"}'

        a = langfuse.Adapter(**VARS, transport=transport)
        with self.assertRaises(MalformedResponse):
            fetch_conversation(a, S, START, END, profile=CLAUDE)
        self.assertEqual(len(calls), 1)

    def test_server_error(self):
        a = langfuse.Adapter(**VARS, transport=lambda url, c, t: (500, b""))
        with self.assertRaises(SourceError) as ctx:
            fetch_conversation(a, S, START, END, profile=CLAUDE)
        self.assertNotIsInstance(ctx.exception, (AuthenticationError, MalformedResponse))


class CommandLine(WithStandIn):
    SCRIPT = MONITORING / "fetch.py"

    def run_cli(self, *args, **env_extra):
        env = {**os.environ, "LANGFUSE_PUBLIC_KEY": PUB, "LANGFUSE_SECRET_KEY": SEC,
               "LANGFUSE_HOST": self.stand_in.address, **env_extra}
        profile = () if "--profile" in args else ("--profile", str(PLATFORM / "people" / "profiles" / "assistant.json"))
        return subprocess.run([sys.executable, "-I", str(self.SCRIPT), *profile, *args], capture_output=True, env=env,
                              timeout=60)

    def test_the_profile_is_required(self):
        """No default profile: without `--profile`, argparse stops; with a profile without the telemetry section, the
        core stops."""
        p = subprocess.run([sys.executable, "-I", str(self.SCRIPT), "--adapter", "langfuse", "--session", S, "--start",
                            START, "--end", END], capture_output=True, timeout=60)
        self.assertEqual(p.returncode, 2)
        self.assertIn(b"--profile", p.stderr)
        with tempfile.TemporaryDirectory() as d:
            bare = Path(d) / "profile.json"
            bare.write_text(json.dumps({"schema": "assistant-profile/1"}), encoding="utf-8")
            p = self.run_cli("--profile", str(bare), "--adapter", "langfuse", "--session", S, "--start", START,
                             "--end", END)
        self.assertEqual(p.returncode, 2)
        self.assertIn(b"telemetry", p.stderr)

    def test_old_adapter_name_stops_naming_the_new_one(self):
        for old, new in (("otlp_arquivo", b"otlp_file"), ("generico", b"generic")):
            p = self.run_cli("--adapter", old, "--session", S, "--start", START, "--end", END)
            self.assertEqual(p.returncode, 2, old)
            self.assertIn(new, p.stderr)

    def test_jsonl(self):
        p = self.run_cli("--adapter", "langfuse", "--session", S, "--start", START, "--end", END, "--surface",
                         "code", "--jsonl")
        self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace"))
        lines = p.stdout.decode("utf-8").split("\n")
        self.assertEqual(json.loads(lines[0])["key"]["source_level"], "N3")
        self.assertEqual(len([x for x in lines[1:] if x]), 5)

    def test_refuses_without_leaking(self):
        self.stand_in.mode = "auth"
        p = self.run_cli("--adapter", "langfuse", "--session", S, "--start", START, "--end", END)
        self.assertEqual(p.returncode, 3)
        self.assertNotIn(SEC.encode(), p.stderr + p.stdout)

    def test_nonexistent_adapter(self):
        for name in ("nao_existe", "../x"):
            p = self.run_cli("--adapter", name, "--session", S, "--start", START, "--end", END)
            self.assertEqual(p.returncode, 2, name)


if __name__ == "__main__":
    unittest.main()

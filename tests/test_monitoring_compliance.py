"""The Compliance API adapter (`platform/monitoring/adapters/compliance_api.py`) with a fake transport: made-up
responses with the shape the official documentation gives (read on 2026-12-02), no network, no real key. The waits go
through a recorded `sleep`, so no test depends on the clock.

That the real API answers like this is NOT CONFIRMED (there is no Enterprise access to test it).
"""

from __future__ import annotations

import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qsl, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PLATFORM

sys.path.insert(0, str(PLATFORM))
from monitoring import fetch_conversation  # noqa: E402
from monitoring.adapters import compliance_api  # noqa: E402
from monitoring.interface import AuthenticationError, MalformedResponse, SourceError  # noqa: E402
CLAUDE = json.loads((PLATFORM / "people" / "profiles" / "assistant.json").read_text(encoding="utf-8"))  # the assistant profile (tool names)

VAR = "BEHAVIORS_TEST_COMPLIANCE_KEY"
KEY = "sk-fake-compliance-key-that-must-not-leak-zq"
ORG = "org-0001"
START, END = "2026-11-21T00:00:00Z", "2026-11-22T00:00:00Z"
ANA, ANA_ID, BIA_ID = "pessoa-a@exemplo.invalid", "user_ana", "user_bia"
CHAT_ID, LOCAL_ID, REMOTE_ID = "claude_chat_0001", "clls_0001", "cse_0001"


def at(minute: int) -> str:
    return f"2026-11-21T10:{minute:02d}:00Z"


def text(t: str, **extra) -> dict:
    return {"type": "text", "text": t, **extra}


def tool_use(tid: str, name: str, tool_input: dict, **extra) -> dict:
    return {"type": "tool_use", "id": tid, "name": name, "input": json.dumps(tool_input), **extra}


def tool_result(tid: str, name: str, out: str, is_error: bool = False, **extra) -> dict:
    return {"type": "tool_result", "tool_use_id": tid, "name": name, "is_error": is_error,
            "content": [{"type": "text", "text": out}], **extra}


def ok(body) -> tuple:
    return 200, {"Content-Type": "application/json"}, json.dumps(body).encode("utf-8")


def error(status: int, kind: str, code: str | None = None, headers: dict | None = None) -> tuple:
    body = {"error": {"type": kind, "message": f"echo of the request with {KEY}"}}
    if code:
        body["error"]["details"] = {"error_code": code}
    return status, headers or {}, json.dumps(body).encode("utf-8")


class Fake:
    """The transport double: answers each path (and the page/cursor) from a table, recording each call."""

    def __init__(self, routes: dict):
        self.routes = {k: list(v) if isinstance(v, list) else v for k, v in routes.items()}
        self.calls = []

    def __call__(self, url, headers, timeout):
        parts = urlparse(url)
        query = parse_qsl(parts.query)
        self.calls.append({"path": parts.path, "query": query, "headers": dict(headers), "host": parts.netloc})
        cursor = dict(query).get("page") or dict(query).get("after_id")
        route = self.routes.get((parts.path, cursor), self.routes.get(parts.path))
        if route is None:
            return error(404, "not_found_error")
        if isinstance(route, list):  # a sequence of answers, one per call (the retries)
            return route.pop(0) if len(route) > 1 else route[0]
        return route


P = "/v1/compliance"
USERS = f"{P}/organizations/{ORG}/users"


def base_routes() -> dict:
    """A person with a chat, a local session (Code) and a remote one (Cowork), in two pages where the API pages."""
    return {
        (USERS, None): ok({"data": [{"id": BIA_ID, "full_name": "Pessoa B", "email": "pessoa-b@exemplo.invalid"}],
                           "has_more": True, "next_page": "u2"}),
        (USERS, "u2"): ok({"data": [{"id": ANA_ID, "full_name": "Pessoa A", "email": " Pessoa-A@Exemplo.invalid "}],
                           "has_more": False, "next_page": None}),
        f"{P}/apps/chats": ok({"data": [{"id": CHAT_ID, "name": "Vendas", "created_at": at(0), "updated_at": at(9),
                                         "deleted_at": None, "user": {"id": ANA_ID, "email_address": ANA}}],
                               "has_more": False, "first_id": CHAT_ID, "last_id": CHAT_ID}),
        (f"{P}/apps/sessions/local", None): ok({"data": [
            {"type": "compliance_local_session", "id": "clls_bia", "user": {"id": BIA_ID, "email_address": None},
             "product_surface": "claude_code", "created_at": at(1), "updated_at": at(2)}], "next_page": "l2"}),
        (f"{P}/apps/sessions/local", "l2"): ok({"data": [
            {"type": "compliance_local_session", "id": LOCAL_ID, "user": {"id": ANA_ID, "email_address": None},
             "product_surface": "claude_code", "created_at": at(10), "updated_at": at(20)}], "next_page": None}),
        f"{P}/apps/sessions/remote": ok({"data": [
            {"id": REMOTE_ID, "user": {"id": ANA_ID, "email_address": ANA}, "status": "idle",
             "product_surface": "cowork_remote", "created_at": at(30), "updated_at": at(40)}], "next_page": None}),
    }


def adapter(routes: dict, **kw) -> tuple:
    """The adapter over the fake transport, with the three kinds (the remote sessions are off by default)."""
    kw.setdefault("kinds", ("chat", "local", "remote"))
    fake, waits = Fake(routes), []
    return compliance_api.Adapter(ORG, var_api_key=VAR, transport=fake, sleep=waits.append, **kw), fake, waits


@mock.patch.dict(os.environ, {VAR: KEY})
class Listing(unittest.TestCase):
    def test_lists_the_persons_chats_and_sessions_across_pages(self):
        a, fake, _ = adapter(base_routes())
        sessions = a.list_user_sessions("PESSOA-A@exemplo.invalid", START, END)
        self.assertEqual([s["session"] for s in sessions], [CHAT_ID, LOCAL_ID, REMOTE_ID])
        by = {s["session"]: s for s in sessions}
        self.assertEqual(by[CHAT_ID]["surface"], ["claude_chat"])
        self.assertEqual(by[LOCAL_ID]["surface"], ["claude_code"])
        self.assertEqual(by[REMOTE_ID]["surface"], ["cowork_remote"])
        # the local session states no e-mail: the owner is its user id's e-mail in the users list, as the API states it
        self.assertEqual(by[LOCAL_ID]["identity"], "Pessoa-A@Exemplo.invalid")
        self.assertEqual((by[LOCAL_ID]["start"], by[LOCAL_ID]["end"]), (at(10), at(20)))
        chats = [c for c in fake.calls if c["path"] == f"{P}/apps/chats"][0]
        self.assertIn(("user_ids[]", ANA_ID), chats["query"])
        self.assertIn(("created_at.gte", START), chats["query"])
        self.assertIn(("created_at.lte", "2026-11-22T00:00:00Z"), chats["query"])
        local_pages = [dict(c["query"]).get("page") for c in fake.calls if c["path"] == f"{P}/apps/sessions/local"]
        self.assertEqual(local_pages, [None, "l2"])

    def test_the_sessions_of_the_profile_turn_into_surfaces(self):
        from monitoring.vocabulary import vocabulary
        v = vocabulary(CLAUDE)
        self.assertEqual(v.listing_surface(["claude_code"]), "code")
        self.assertEqual(v.listing_surface(["cowork_remote"]), "cowork")
        self.assertEqual(v.listing_surface(["claude_chat"]), "chat")
        self.assertIsNone(v.listing_surface(["claude_science"]))

    def test_headers_carry_the_key_and_the_version(self):
        a, fake, _ = adapter(base_routes())
        a.list_user_sessions(ANA, START, END)
        h = fake.calls[0]["headers"]
        self.assertEqual(h["x-api-key"], KEY)
        self.assertEqual(h["anthropic-version"], "2026-10-21")
        self.assertEqual(fake.calls[0]["host"], "api.anthropic.com")

    def test_unknown_person_or_empty_identity_lists_nothing(self):
        a, fake, _ = adapter(base_routes())
        self.assertEqual(a.list_user_sessions("ninguem@exemplo.invalid", START, END), [])
        self.assertEqual({c["path"] for c in fake.calls}, {USERS})
        self.assertEqual(a.list_user_sessions("  ", START, END), [])

    def test_a_session_of_another_user_or_without_user_is_never_listed(self):
        routes = base_routes()
        routes[f"{P}/apps/sessions/remote"] = ok({"data": [
            {"id": "cse_other", "user": {"id": BIA_ID}, "product_surface": "cowork_remote", "created_at": at(1)},
            {"id": "cse_none", "user": None, "product_surface": None, "created_at": at(1)}], "next_page": None})
        a, _, _ = adapter(routes)
        self.assertNotIn("cse_other", [s["session"] for s in a.list_user_sessions(ANA, START, END)])
        self.assertNotIn("cse_none", [s["session"] for s in a.list_user_sessions(ANA, START, END)])

    def test_missing_fields_in_the_listing(self):
        routes = base_routes()
        routes[f"{P}/apps/sessions/remote"] = ok({"data": [
            {"id": REMOTE_ID, "user": {"id": ANA_ID, "email_address": None}, "product_surface": None,
             "created_at": at(30)}], "next_page": None})
        a, _, _ = adapter(routes)
        remote = [s for s in a.list_user_sessions(ANA, START, END) if s["session"] == REMOTE_ID][0]
        self.assertIsNone(remote["surface"])  # no product: no surface, never a guess
        self.assertEqual(remote["identity"], "Pessoa-A@Exemplo.invalid")
        self.assertEqual(remote["end"], at(30))  # no updated_at: the creation

    def test_remote_sessions_are_off_by_default(self):
        """The API says the remote list also returns the sessions a chat continues in: with both, the work twice."""
        fake = Fake(base_routes())
        a = compliance_api.Adapter(ORG, var_api_key=VAR, transport=fake, sleep=lambda s: None)
        self.assertEqual([s["session"] for s in a.list_user_sessions(ANA, START, END)], [CHAT_ID, LOCAL_ID])
        self.assertNotIn(f"{P}/apps/sessions/remote", {c["path"] for c in fake.calls})

    def test_pending_or_failed_remote_sessions_are_left_out(self):
        routes = base_routes()
        routes[f"{P}/apps/sessions/remote"] = ok({"data": [
            {"id": "cse_pending", "user": {"id": ANA_ID}, "status": "pending", "created_at": at(1)},
            {"id": "cse_failed", "user": {"id": ANA_ID}, "status": "failed", "created_at": at(1)},
            {"id": REMOTE_ID, "user": {"id": ANA_ID}, "status": "idle", "created_at": at(1)}], "next_page": None})
        a, _, _ = adapter(routes)
        listed = [s["session"] for s in a.list_user_sessions(ANA, START, END)]
        self.assertIn(REMOTE_ID, listed)
        self.assertNotIn("cse_pending", listed)
        self.assertNotIn("cse_failed", listed)

    def test_users_and_local_listing_are_read_once_per_window(self):
        a, fake, _ = adapter(base_routes())
        a.list_user_sessions(ANA, START, END)
        bia = a.list_user_sessions("pessoa-b@exemplo.invalid", START, END)
        self.assertEqual([s["session"] for s in bia], ["clls_bia"])
        self.assertEqual(sum(c["path"] == USERS for c in fake.calls), 2)  # two pages, once
        self.assertEqual(sum(c["path"] == f"{P}/apps/sessions/local" for c in fake.calls), 2)
        a.list_user_sessions(ANA, START, "2026-11-23T00:00:00Z")  # another window: read again
        self.assertEqual(sum(c["path"] == f"{P}/apps/sessions/local" for c in fake.calls), 4)

    def test_kinds_narrow_the_endpoints(self):
        a, fake, _ = adapter(base_routes(), kinds=("chat",))
        self.assertEqual([s["session"] for s in a.list_user_sessions(ANA, START, END)], [CHAT_ID])
        self.assertNotIn(f"{P}/apps/sessions/local", {c["path"] for c in fake.calls})

    def test_chat_cursor_pages(self):
        routes = base_routes()
        routes[(f"{P}/apps/chats", None)] = ok({"data": [{"id": CHAT_ID, "created_at": at(0), "user": {"id": ANA_ID}}],
                                                "has_more": True, "first_id": CHAT_ID, "last_id": CHAT_ID})
        routes[(f"{P}/apps/chats", CHAT_ID)] = ok({"data": [{"id": "claude_chat_0002", "created_at": at(5),
                                                             "user": {"id": ANA_ID}}],
                                                   "has_more": False, "first_id": "claude_chat_0002",
                                                   "last_id": "claude_chat_0002"})
        del routes[f"{P}/apps/chats"]
        a, fake, _ = adapter(routes, kinds=("chat",))
        self.assertEqual([s["session"] for s in a.list_user_sessions(ANA, START, END)], [CHAT_ID, "claude_chat_0002"])
        afters = [dict(c["query"]).get("after_id") for c in fake.calls if c["path"] == f"{P}/apps/chats"]
        self.assertEqual(afters, [None, CHAT_ID])

    def test_pagination_out_of_format_fails_loudly(self):
        for body in ({"data": [], "has_more": True, "next_page": None},  # more without a token
                     {"data": [], "next_page": 7},  # a token that is not text
                     {"items": []}):  # no data list
            routes = base_routes()
            routes[(USERS, None)] = ok(body)
            a, _, _ = adapter(routes)
            with self.assertRaises(MalformedResponse):
                a.list_user_sessions(ANA, START, END)
        routes = base_routes()
        routes[f"{P}/apps/chats"] = ok({"data": [], "has_more": True, "last_id": None})
        a, _, _ = adapter(routes)
        with self.assertRaises(MalformedResponse):
            a.list_user_sessions(ANA, START, END)

    def test_endless_pages_stop(self):
        routes = base_routes()
        routes[USERS] = ok({"data": [], "next_page": "again"})
        del routes[(USERS, None)], routes[(USERS, "u2")]
        a, _, _ = adapter(routes)
        with mock.patch.object(compliance_api, "MAX_PAGES", 3), self.assertRaises(SourceError):
            a.list_user_sessions(ANA, START, END)


@mock.patch.dict(os.environ, {VAR: KEY})
class RetriesAndErrors(unittest.TestCase):
    def routes_with_users(self, *answers) -> dict:
        routes = base_routes()
        routes[(USERS, None)] = list(answers)
        return routes

    def test_429_waits_the_retry_after_and_resends_the_same_page(self):
        first = base_routes()[(USERS, None)]
        a, fake, waits = adapter(self.routes_with_users(error(429, "rate_limit_error", headers={"Retry-After": "7"}),
                                                        first))
        a.list_user_sessions(ANA, START, END)
        self.assertEqual(waits, [7.0])
        users_calls = [c for c in fake.calls if c["path"] == USERS]
        self.assertEqual([dict(c["query"]).get("page") for c in users_calls], [None, None, "u2"])

    def test_without_retry_after_the_wait_doubles_up_to_the_cap(self):
        busy = error(503, "api_error")
        first = base_routes()[(USERS, None)]
        a, _, waits = adapter(self.routes_with_users(*([busy] * 8), first), max_retries=8)
        a.list_user_sessions(ANA, START, END)
        self.assertEqual(waits, [1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 60.0, 60.0])

    def test_transcript_busy_is_tried_again(self):
        routes = base_routes()
        routes[f"{P}/apps/chats/{CHAT_ID}/messages"] = [
            error(429, "rate_limit_error", "transcript_read_server_busy", {"retry-after": "2"}),
            ok({"id": CHAT_ID, "chat_messages": [{"id": "m1", "role": "user", "created_at": at(1),
                                                  "content": [text("Oi")]}], "has_more": False})]
        a, _, waits = adapter(routes)
        self.assertEqual(len(a.fetch_records(CHAT_ID, START, END, None)), 1)
        self.assertEqual(waits, [2.0])

    def test_gives_up_after_max_retries(self):
        a, fake, waits = adapter(self.routes_with_users(error(529, "overloaded_error")), max_retries=2)
        with self.assertRaises(SourceError) as e:
            a.list_user_sessions(ANA, START, END)
        self.assertIn("529", str(e.exception))
        self.assertIn("3 tries", str(e.exception))
        self.assertEqual(len(waits), 2)
        self.assertEqual(len(fake.calls), 3)

    def test_should_retry_false_is_not_retried_on_any_status(self):
        for status in (500, 503):
            a, fake, waits = adapter(self.routes_with_users(error(status, "api_error",
                                                                  headers={"x-should-retry": "false"})))
            with self.assertRaises(SourceError):
                a.list_user_sessions(ANA, START, END)
            self.assertEqual((waits, len(fake.calls)), ([], 1))

    def test_a_repeated_retry_after_of_one_second_still_backs_off(self):
        limited = error(429, "rate_limit_error", headers={"retry-after": "1"})
        first = base_routes()[(USERS, None)]
        a, _, waits = adapter(self.routes_with_users(*([limited] * 4), first))
        a.list_user_sessions(ANA, START, END)
        self.assertEqual(waits, [1.0, 2.0, 4.0, 8.0])

    def test_400_and_404_are_not_retried_and_carry_only_the_type(self):
        for status, kind, code in ((400, "invalid_request_error", "transcript_page_read_limit_exceeded"),
                                   (404, "not_found_error", None)):
            a, fake, waits = adapter(self.routes_with_users(error(status, kind, code)))
            with self.assertRaises(SourceError) as e:
                a.list_user_sessions(ANA, START, END)
            self.assertNotIsInstance(e.exception, AuthenticationError)
            self.assertIn(kind, str(e.exception))
            self.assertNotIn("echo", str(e.exception))
            self.assertEqual((waits, len(fake.calls)), ([], 1))

    def test_401_and_403_are_authentication_errors(self):
        for status, kind in ((401, "authentication_error"), (403, "permission_error")):
            a, _, waits = adapter(self.routes_with_users(error(status, kind)))
            with self.assertRaises(AuthenticationError):
                a.list_user_sessions(ANA, START, END)
            self.assertEqual(waits, [])

    def test_redirect_is_refused(self):
        a, _, _ = adapter(self.routes_with_users((302, {"location": "https://outro.exemplo.invalid"}, b"")))
        with self.assertRaises(SourceError):
            a.list_user_sessions(ANA, START, END)

    def test_not_json_is_malformed(self):
        a, _, _ = adapter(self.routes_with_users((200, {}, b"<html>")))
        with self.assertRaises(MalformedResponse):
            a.list_user_sessions(ANA, START, END)

    def test_the_key_never_appears_in_any_error(self):
        cases = [error(401, "authentication_error"), error(400, "invalid_request_error"), error(503, "api_error"),
                 (302, {}, b""), (200, {}, b"not json")]
        for answer in cases:
            a, _, _ = adapter(self.routes_with_users(answer), max_retries=0)
            with self.assertRaises(SourceError) as e:
                a.list_user_sessions(ANA, START, END)
            self.assertNotIn(KEY, str(e.exception))
            self.assertNotIn(KEY, repr(a))
            self.assertNotIn(KEY, repr(vars(a)))

    def test_missing_key_and_insecure_address(self):
        a, fake, _ = adapter(base_routes())
        with mock.patch.dict(os.environ, {VAR: ""}), self.assertRaises(AuthenticationError) as e:
            a.list_user_sessions(ANA, START, END)
        self.assertIn(VAR, str(e.exception))
        self.assertEqual(fake.calls, [])
        a, fake, _ = adapter(base_routes(), base_url="http://compliance.exemplo.invalid")
        with self.assertRaises(SourceError):
            a.list_user_sessions(ANA, START, END)
        self.assertEqual(fake.calls, [])

    def test_constructor_checks(self):
        for kw in ({"organization": ""}, {"organization": ORG, "kinds": ("email",)},
                   {"organization": ORG, "max_retries": -1}):
            with self.assertRaises(ValueError):
                compliance_api.Adapter(**kw)


def chat_routes(messages: list, **extra) -> dict:
    routes = base_routes()
    routes[f"{P}/apps/chats/{CHAT_ID}/messages"] = ok({"id": CHAT_ID, "name": "Vendas", "chat_messages": messages,
                                                       "has_more": False, **extra})
    return routes


@mock.patch.dict(os.environ, {VAR: KEY})
class Transcript(unittest.TestCase):
    def test_a_chat_becomes_a_conversation(self):
        messages = [
            {"id": "m1", "role": "user", "created_at": at(1), "content": [text("Preciso do resumo das vendas.")]},
            {"id": "m2", "role": "assistant", "created_at": at(2), "content": [
                text("Vou buscar os dados."),
                tool_use("tu1", "web_search", {"query": "vendas"}),
                tool_result("tu1", "web_search", "três resultados"),
                text("Aqui está o resumo.")]},
            {"id": "m3", "role": "assistant", "created_at": at(3), "content": [
                tool_use("tu2", "web_fetch", {"url": "https://site.exemplo.invalid"}),
                tool_result("tu2", "web_fetch", "falhou", is_error=True)]},
        ]
        a, _, _ = adapter(chat_routes(messages))
        result = fetch_conversation(a, CHAT_ID, START, END, profile=CLAUDE)
        # the blocks keep their order: the answer that relies on the search comes after it
        self.assertEqual([(e["type"], e.get("tool") or e.get("text")) for e in result["events"]],
                         [("person_message", "Preciso do resumo das vendas."),
                          ("assistant_message", "Vou buscar os dados."),
                          ("tool_call", "web_search"), ("tool_returned", "web_search"),
                          ("assistant_message", "Aqui está o resumo."),
                          ("tool_failed", "web_fetch")])
        self.assertEqual(result["header"]["key"]["surface"], "chat")
        self.assertEqual(result["adapter"], "compliance_api")
        self.assertEqual(result["level"], "N3")

    def test_text_nobody_wrote_is_left_out(self):
        messages = [
            {"id": "m1", "role": "user", "created_at": at(1), "content": [
                text("Resumo do arquivo anexo.", added_as_context=True), text("[image content not shown]", truncated=True),
                text("O que diz o anexo?")]},
            {"id": "m2", "role": "assistant", "created_at": at(2), "content": [tool_use("tu1", "Read", {"file_path": "a.txt"})]},
            {"id": "m3", "role": "user", "created_at": at(3), "content": [
                tool_result("tu1", "Read", "conteúdo"), text("<lembrete do cliente>")]},
            {"id": "m4", "role": "assistant", "created_at": at(4), "provenance": {"type": "client_asserted"},
             "content": [text("[authorship not verified]"), text("Diz que o prazo é sexta.")]},
            {"id": "m5", "role": "assistant", "created_at": at(5), "content": [text("O prazo é sexta.")]},
        ]
        a, _, _ = adapter(chat_routes(messages))
        records = a.fetch_records(CHAT_ID, None, None, None)
        typed = [r for r in records if r["event"] != "tool_result" and "not_person_text" not in r["attributes"]]
        words = [(r["event"], r["attributes"].get("prompt") or r["attributes"].get("response")) for r in typed]
        self.assertEqual(words, [("user_prompt", "O que diz o anexo?"), ("assistant_response", None),
                                 ("assistant_response", "O prazo é sexta.")])
        self.assertNotIn("prompt_truncated", typed[0]["attributes"])  # the cut stand-in does not count as a cut text
        marks = [r for r in records if "not_person_text" in r["attributes"]]
        self.assertEqual([r["ref"] for r in marks], ["m1#0-1", "m3#1-1"])  # the added context; the reminder
        self.assertTrue(all(set(r["attributes"]) == {"session.id", "service.name", "not_person_text"} for r in marks))

    def test_the_api_order_is_kept_when_times_invert(self):
        routes = base_routes()
        routes[f"{P}/apps/sessions/remote/{REMOTE_ID}/messages"] = ok({
            "session": {"id": REMOTE_ID, "product_surface": "cowork_remote"},
            "data": [{"id": "r1", "role": "user", "created_at": "2026-11-21T10:00:05Z", "content": [text("Pergunta")]},
                     {"id": "r2", "role": "assistant", "created_at": "2026-11-21T10:00:04Z",
                      "content": [text("Resposta")]}],
            "next_page": None})
        a, _, _ = adapter(routes)
        result = fetch_conversation(a, REMOTE_ID, START, END, profile=CLAUDE)
        self.assertEqual([e["text"] for e in result["events"]], ["Pergunta", "Resposta"])

    def test_a_repeated_call_id_keeps_both_calls(self):
        messages = [{"id": "m1", "role": "assistant", "created_at": at(1), "content": [
            tool_use("tu1", "Read", {"file_path": "a.txt"}), tool_use("tu1", "Read", {"file_path": "b.txt"}),
            tool_result("tu1", "Read", "b")]}]
        a, _, _ = adapter(chat_routes(messages))
        records = a.fetch_records(CHAT_ID, None, None, None)
        self.assertEqual([(json.loads(r["attributes"]["tool_input"])["file_path"], r["attributes"].get("output"))
                          for r in records], [("a.txt", None), ("b.txt", "b")])
        self.assertEqual(len({r["ref"] for r in records}), 2)

    def test_records_carry_the_session_the_api_states(self):
        a, _, _ = adapter(chat_routes([{"id": "m1", "role": "user", "created_at": at(1), "content": [text("Oi")]}],
                                      id="claude_chat_other"))
        with self.assertRaises(MalformedResponse):  # the core refuses a session it did not ask for
            fetch_conversation(a, CHAT_ID, START, END, profile=CLAUDE)

    def test_a_local_session_with_provenance_and_truncation(self):
        routes = base_routes()
        routes[(f"{P}/apps/sessions/local/{LOCAL_ID}/messages", None)] = ok({
            "session": {"id": LOCAL_ID, "product_surface": "claude_code", "user": {"id": ANA_ID, "email_address": None}},
            "data": [
                {"type": "compliance_local_session_message", "id": "clsm_0", "role": "user", "created_at": at(10),
                 "provenance": {"type": "synthetic_marker"},
                 "content": [text("[system prompt content not shown]")]},
                {"id": "clsm_1", "role": "user", "created_at": at(11), "provenance": None,
                 "content": [text("Corrija o teste que falha.", truncated=True)]},
                {"id": "clsm_2", "role": "assistant", "created_at": at(12), "provenance": None, "content": [
                    tool_use("tu1", "Read", {"file_path": "tests/test_x.py"}),
                    tool_use("tu2", "Bash", {"command": "pytest"}, truncated=True)]}],
            "next_page": "p2"})
        routes[(f"{P}/apps/sessions/local/{LOCAL_ID}/messages", "p2")] = ok({
            "session": {"id": LOCAL_ID, "product_surface": "claude_code"},
            "data": [
                {"id": "clsm_3", "role": "user", "created_at": at(13), "provenance": None,
                 "content": [tool_result("tu1", "Read", "def test_x(): ...")]},
                {"id": "clsm_4", "role": "assistant", "created_at": at(14),
                 "provenance": {"type": "content_unavailable", "reason": "retention_elapsed"}, "content": []}],
            "next_page": None})
        a, fake, _ = adapter(routes)
        records = a.fetch_records(LOCAL_ID, None, None, None)
        self.assertNotIn("[system prompt content not shown]", json.dumps(records))
        self.assertEqual([r["sequence"] for r in records], sorted(r["sequence"] for r in records))
        prompt = [r for r in records if r["event"] == "user_prompt"][0]
        self.assertTrue(prompt["attributes"]["prompt_truncated"])
        read = [r for r in records if r["attributes"].get("tool_use_id") == "tu1"][0]
        self.assertEqual((read["attributes"]["output"], read["attributes"]["success"]), ("def test_x(): ...", "true"))
        self.assertEqual(read["at"], at(13))  # the result's time
        bash = [r for r in records if r["attributes"].get("tool_use_id") == "tu2"][0]
        self.assertNotIn("output", bash["attributes"])  # a call without result: without output
        self.assertTrue(bash["attributes"]["tool_truncated"])
        unavailable = [r for r in records if r["ref"] == "clsm_4"][0]
        self.assertEqual((unavailable["event"], set(unavailable["attributes"])),
                         ("assistant_response", {"session.id", "service.name"}))
        self.assertEqual([dict(c["query"]).get("page") for c in fake.calls], [None, "p2"])

        result = fetch_conversation(a, LOCAL_ID, START, END, profile=CLAUDE)
        self.assertEqual(result["header"]["key"]["surface"], "code")
        codes = {m["code"]: m["count"] for m in result["missing"]}
        self.assertEqual(codes.get("truncated_message"), 1)
        self.assertEqual(codes.get("responses_without_text"), 1)  # the answer whose content was not kept
        self.assertEqual(codes.get("no_tool_return"), 1)
        self.assertEqual(result["level"], "N1")

    def test_a_remote_session(self):
        routes = base_routes()
        routes[f"{P}/apps/sessions/remote/{REMOTE_ID}/messages"] = ok({
            "session": {"id": REMOTE_ID, "product_surface": "cowork_remote"},
            "data": [{"id": "r1", "role": "user", "created_at": at(31), "content": [text("Monte a planilha.")],
                      "sent_by_user_id": ANA_ID},
                     {"id": "r2", "role": "assistant", "created_at": at(32), "content_unavailable": True},
                     {"id": "r3", "role": "assistant", "created_at": at(33), "content": [text("Pronto.")]}],
            "next_page": None})
        a, fake, _ = adapter(routes)
        result = fetch_conversation(a, REMOTE_ID, START, END, profile=CLAUDE)
        self.assertEqual(result["header"]["key"]["surface"], "cowork")
        self.assertEqual([e["type"] for e in result["events"]], ["person_message", "assistant_message"])
        self.assertEqual(fake.calls[0]["path"], f"{P}/apps/sessions/remote/{REMOTE_ID}/messages")

    def test_the_listing_tells_the_kind_of_an_id_without_prefix(self):
        routes = base_routes()
        routes[f"{P}/apps/sessions/remote"] = ok({"data": [
            {"id": "odd_0001", "user": {"id": ANA_ID}, "product_surface": "cowork_remote", "created_at": at(30)}],
            "next_page": None})
        routes[f"{P}/apps/sessions/remote/odd_0001/messages"] = ok({
            "session": {"id": "odd_0001", "product_surface": "cowork_remote"},
            "data": [{"id": "r1", "role": "user", "created_at": at(31), "content": [text("Oi")]}], "next_page": None})
        a, fake, _ = adapter(routes)
        a.list_user_sessions(ANA, START, END)
        self.assertEqual(len(a.fetch_records("odd_0001", None, None, None)), 1)
        self.assertEqual(fake.calls[-1]["path"], f"{P}/apps/sessions/remote/odd_0001/messages")

    def test_a_deleted_chat_has_no_words(self):
        messages = [{"id": "m1", "role": "user", "created_at": at(1), "content": []},
                    {"id": "m2", "role": "assistant", "created_at": at(2), "content": []}]
        a, _, _ = adapter(chat_routes(messages, name="", deleted_at=at(5)))
        result = fetch_conversation(a, CHAT_ID, START, END, profile=CLAUDE)
        self.assertEqual(result["events"], [])
        codes = {m["code"] for m in result["missing"]}
        self.assertIn("no_content", codes)  # two messages, neither with text
        self.assertEqual(result["level"], "N1")

    def test_chat_messages_cursor_pages(self):
        routes = base_routes()
        path = f"{P}/apps/chats/{CHAT_ID}/messages"
        routes[(path, None)] = ok({"id": CHAT_ID, "chat_messages": [
            {"id": "m1", "role": "user", "created_at": at(1), "content": [text("Um")]}],
            "has_more": True, "first_id": "m1", "last_id": "m1"})
        routes[(path, "m1")] = ok({"id": CHAT_ID, "chat_messages": [
            {"id": "m2", "role": "assistant", "created_at": at(2), "content": [text("Dois")]}],
            "has_more": False, "first_id": "m2", "last_id": "m2"})
        a, fake, _ = adapter(routes)
        records = a.fetch_records(CHAT_ID, None, None, None)
        self.assertEqual([r["ref"] for r in records], ["m1", "m2"])
        self.assertEqual([dict(c["query"]).get("after_id") for c in fake.calls], [None, "m1"])

    def test_messages_out_of_format(self):
        for messages in ([{"id": "m1", "role": "user", "content": [text("sem hora")]}],
                         [{"id": "m1", "role": "assistant", "created_at": at(1),
                           "content": [{"type": "tool_use", "input": "{}"}]}],
                         ["not an object"]):
            a, _, _ = adapter(chat_routes(messages))
            with self.assertRaises(MalformedResponse):
                a.fetch_records(CHAT_ID, None, None, None)
        routes = base_routes()
        routes[f"{P}/apps/chats/{CHAT_ID}/messages"] = ok({"chat_messages": [], "has_more": False})
        a, _, _ = adapter(routes)
        with self.assertRaises(MalformedResponse):  # the response does not state its id
            a.fetch_records(CHAT_ID, None, None, None)

    def test_a_result_without_its_call_keeps_the_name_it_carries(self):
        messages = [{"id": "m1", "role": "user", "created_at": at(1),
                     "content": [tool_result("tu9", "Grep", "nada")]}]
        a, _, _ = adapter(chat_routes(messages))
        [r] = a.fetch_records(CHAT_ID, None, None, None)
        self.assertEqual((r["attributes"]["tool_name"], r["attributes"].get("tool_input")), ("Grep", None))


REMINDER_EN = ("<system-reminder>\nContents of /repo/CLAUDE.md (project instructions):\n# Rules\nAlways answer in "
               "English.\n</system-reminder>")
REMINDER_PT = ("<system-reminder>\nConteúdo de /repo/CLAUDE.md (instruções do projeto):\n# Regras\nResponda sempre em "
               "português.\n</system-reminder>")


def local_routes(messages: list) -> dict:
    routes = base_routes()
    routes[(f"{P}/apps/sessions/local/{LOCAL_ID}/messages", None)] = ok({
        "session": {"id": LOCAL_ID, "product_surface": "claude_code", "user": {"id": ANA_ID, "email_address": None}},
        "data": messages, "next_page": None})
    return routes


@mock.patch.dict(os.environ, {VAR: KEY})
class NotThePersonsWords(unittest.TestCase):
    """Person-side text the person did not type never reaches the judge as their words; it is counted."""

    def fetch(self, messages: list) -> dict:
        a, _, _ = adapter(local_routes(messages))
        return fetch_conversation(a, LOCAL_ID, START, END, profile=CLAUDE)

    def answer(self, minute: int) -> dict:
        return {"id": f"a{minute}", "role": "assistant", "created_at": at(minute), "provenance": None,
                "content": [text("Feito.")]}

    def test_a_wrapped_instruction_file_before_the_typed_prompt(self):
        for reminder, typed in ((REMINDER_EN, "Fix the failing test."), (REMINDER_PT, "Corrija o teste que falha.")):
            with self.subTest(typed=typed):
                for content in ([text(reminder), text(typed)], [text(f"{reminder}\n{typed}")],
                                [text(f"{typed}\n\n{reminder}")]):
                    r = self.fetch([{"id": "u1", "role": "user", "created_at": at(11), "provenance": None,
                                     "content": content}, self.answer(12)])
                    persons = [e["text"] for e in r["events"] if e["type"] == "person_message"]
                    self.assertEqual(persons, [typed])
                    self.assertNotIn("CLAUDE.md", json.dumps(r["events"], ensure_ascii=False))
                    missing = {m["code"]: m["count"] for m in r["missing"]}
                    self.assertEqual(missing.get("text_not_from_person"), 1)
                    self.assertEqual(r["level"], "N3")  # it only counts

    def test_a_message_that_is_only_client_wrappers_is_not_a_person_message(self):
        r = self.fetch([{"id": "u1", "role": "user", "created_at": at(11), "provenance": None,
                         "content": [text("Gere o relatório.")]}, self.answer(12),
                        {"id": "u3", "role": "user", "created_at": at(15), "provenance": None,
                         "content": [text(REMINDER_EN), text(REMINDER_PT)]}, self.answer(16)])
        self.assertEqual([e["text"] for e in r["events"] if e["type"] == "person_message"], ["Gere o relatório."])
        missing = {m["code"]: m["count"] for m in r["missing"]}
        self.assertEqual(missing.get("text_not_from_person"), 2)
        self.assertNotIn("person_messages_without_text", missing)  # not the person's: never counted as their message
        self.assertEqual(r["level"], "N3")

    def test_the_command_the_person_typed_stays_theirs(self):
        """The command and its arguments are the person's act; only the client's "is running" note goes."""
        for args in ("check the auth module please", "do mês"):
            with self.subTest(args=args):
                typed = f"<command-name>/relatorio</command-name>\n<command-args>{args}</command-args>"
                r = self.fetch([{"id": "u1", "role": "user", "created_at": at(11), "provenance": None,
                                 "content": [text(f"<command-message>relatorio is running…</command-message>\n{typed}")]},
                                self.answer(12),
                                {"id": "u2", "role": "user", "created_at": at(13), "provenance": None,
                                 "content": [text("<bash-input>git status</bash-input>")]}, self.answer(14)])
                self.assertEqual([e["text"] for e in r["events"] if e["type"] == "person_message"],
                                 [typed, "<bash-input>git status</bash-input>"])
                self.assertEqual({m["code"]: m["count"] for m in r["missing"]}.get("text_not_from_person"), 1)

    def test_documents_and_examples_the_person_tags_stay_theirs(self):
        for typed in ("Summarize this for the board.\n<document>Q3 revenue grew</document>",
                      '<div class="x">hello</div> why does this not center?', "Traduza: <p>Olá</p>"):
            with self.subTest(typed=typed):
                r = self.fetch([{"id": "u1", "role": "user", "created_at": at(11), "provenance": None,
                                 "content": [text(typed)]}, self.answer(12)])
                self.assertEqual([e["text"] for e in r["events"] if e["type"] == "person_message"], [typed])
                self.assertNotIn("text_not_from_person", {m["code"] for m in r["missing"]})

    def test_wrappers_are_not_read_in_a_chat(self):
        a, _, _ = adapter(chat_routes([{"id": "m1", "role": "user", "created_at": at(1), "content": [text(REMINDER_EN)]},
                                       {"id": "m2", "role": "assistant", "created_at": at(2),
                                        "content": [text("Ok.")]}]))
        r = fetch_conversation(a, CHAT_ID, START, END, profile=CLAUDE)
        self.assertEqual([e["text"] for e in r["events"] if e["type"] == "person_message"], [REMINDER_EN])

    def test_another_users_message_in_a_remote_session(self):
        routes = base_routes()
        routes[f"{P}/apps/sessions/remote/{REMOTE_ID}/messages"] = ok({
            "session": {"id": REMOTE_ID, "product_surface": "cowork_remote", "user": {"id": ANA_ID}},
            "data": [{"id": "r1", "role": "user", "created_at": at(31), "content": [text("Monte a planilha.")],
                      "sent_by_user_id": ANA_ID},
                     {"id": "r2", "role": "user", "created_at": at(32), "content": [text("Inclua março.")],
                      "sent_by_user_id": BIA_ID},
                     {"id": "r3", "role": "user", "created_at": at(33), "content": [text("E abril.")],
                      "sent_by_user_id": None},
                     {"id": "r4", "role": "assistant", "created_at": at(34), "content": [text("Pronto.")]}],
            "next_page": None})
        a, _, _ = adapter(routes)
        r = fetch_conversation(a, REMOTE_ID, START, END, profile=CLAUDE)
        self.assertEqual([e["text"] for e in r["events"] if e["type"] == "person_message"],
                         ["Monte a planilha.", "E abril."])
        self.assertEqual({m["code"]: m["count"] for m in r["missing"]}.get("text_not_from_person"), 1)

    def test_a_wrapper_cut_by_the_api_takes_the_block(self):
        r = self.fetch([{"id": "u1", "role": "user", "created_at": at(11), "provenance": None,
                         "content": [text("<system-reminder>\nContents of /repo/CLAUDE.md…[truncated", truncated=True),
                                     text("Typed after.")]}, self.answer(12)])
        self.assertEqual([e["text"] for e in r["events"] if e["type"] == "person_message"], ["Typed after."])
        self.assertNotIn("CLAUDE.md", json.dumps(r["events"]))

    def test_a_stand_in_left_after_a_wrapper_is_not_the_persons(self):
        r = self.fetch([{"id": "u1", "role": "user", "created_at": at(11), "provenance": None,
                         "content": [text(f"{REMINDER_EN}\n[image content not shown]"), text("Veja a imagem.")]},
                        self.answer(12)])
        self.assertEqual([e["text"] for e in r["events"] if e["type"] == "person_message"], ["Veja a imagem."])

    def test_pasted_markup_is_read_in_linear_time(self):
        from monitoring.adapters.compliance_api import client_markup
        pasted = "<row>a</row>" * 20000
        self.assertEqual(client_markup(pasted), (pasted, 0))  # not a wrapper: untouched
        many = "<system-reminder>r</system-reminder>" * 2000 + "typed"
        kept, taken = client_markup(many)  # at most MAX_WRAPPERS per edge, the rest stays
        self.assertEqual(taken, 8)
        self.assertTrue(kept.endswith("typed"))

    def test_text_beside_a_tool_result_is_not_the_persons(self):
        r = self.fetch([{"id": "u1", "role": "user", "created_at": at(11), "provenance": None,
                         "content": [text("Leia o arquivo.")]},
                        {"id": "a1", "role": "assistant", "created_at": at(12), "provenance": None,
                         "content": [tool_use("tu1", "Read", {"file_path": "a.txt"})]},
                        {"id": "u2", "role": "user", "created_at": at(13), "provenance": None,
                         "content": [tool_result("tu1", "Read", "linha"),
                                     text("Base directory for this skill: /skills/x\n# Skill body")]},
                        self.answer(14)])
        self.assertEqual([e["text"] for e in r["events"] if e["type"] == "person_message"], ["Leia o arquivo."])
        self.assertEqual({m["code"]: m["count"] for m in r["missing"]}.get("text_not_from_person"), 1)

    def test_text_between_tags_and_tags_inside_a_sentence_stay(self):
        typed = "Why does <b>bold</b> not render? E por que <i> sozinho quebra?"
        r = self.fetch([{"id": "u1", "role": "user", "created_at": at(11), "provenance": None,
                         "content": [text(typed)]}, self.answer(12)])
        self.assertEqual([e["text"] for e in r["events"] if e["type"] == "person_message"], [typed])
        self.assertNotIn("text_not_from_person", {m["code"] for m in r["missing"]})

    def test_unbalanced_or_nested_markup(self):
        from monitoring.adapters.compliance_api import client_markup
        r, c = "system-reminder", "local-command-stdout"
        self.assertEqual(client_markup(f"<{r}>open only, no close"), ("", 1))  # cut by the API: all the client's
        self.assertEqual(client_markup(f"<{r}><{r}>in</{r}> out</{r}>\nTexto digitado"), ("Texto digitado", 1))
        self.assertEqual(client_markup(f"Texto <{r}>meio</{r}> fim"), (f"Texto <{r}>meio</{r}> fim", 0))
        self.assertEqual(client_markup(f"<{r}>1</{r}><{c}>2</{c}> typed <{r}>3</{r}>"), ("typed", 3))
        self.assertEqual(client_markup(f"<{r}>1</{r}> <{r}>2</{r}>"), ("", 2))
        self.assertEqual(client_markup(f'<{r} kind="x">1</{r}>Digitado'), ("Digitado", 1))
        self.assertEqual(client_markup(f"Digitado</{r}>"), (f"Digitado</{r}>", 0))  # a close with no open stays

    def test_the_assistants_markup_is_its_own(self):
        r = self.fetch([{"id": "u1", "role": "user", "created_at": at(11), "provenance": None,
                         "content": [text("Mostre um exemplo.")]},
                        {"id": "a1", "role": "assistant", "created_at": at(12), "provenance": None,
                         "content": [text("<example>x</example>")]}])
        self.assertEqual([e["text"] for e in r["events"] if e["type"] == "assistant_message"], ["<example>x</example>"])

    def test_the_core_never_shows_marked_text(self):
        """A mark that still carries text (another adapter, say) does not become the person's words."""
        a, _, _ = adapter(local_routes([{"id": "u1", "role": "user", "created_at": at(11), "provenance": None,
                                         "content": [text("Typed.")]}, self.answer(12)]))
        records = a.fetch_records(LOCAL_ID, None, None, None)
        records.append({**records[0], "ref": "extra", "sequence": 99,
                        "attributes": {**records[0]["attributes"], "prompt": "injected", "not_person_text": True}})
        with mock.patch.object(a, "fetch_records", return_value=records):
            r = fetch_conversation(a, LOCAL_ID, START, END, profile=CLAUDE)
        self.assertNotIn("injected", json.dumps(r["events"]))


class Configuration(unittest.TestCase):
    """The people source builds the adapter from the Installation's telemetry configuration."""

    def test_built_from_the_configuration(self):
        sys.path.insert(0, str(PLATFORM / "people"))
        from sources import config
        a = config.monitor({"adapter": "compliance_api",
                            "params": {"organization": ORG, "var_api_key": VAR, "kinds": ["chat", "local"]}})
        self.assertIsInstance(a, compliance_api.Adapter)
        self.assertEqual(a.kinds, ("chat", "local"))
        for params in ({"var_api_key": VAR}, {"organization": ORG, "kinds": ["email"]},
                       {"organization": ORG, "api_key": "x"}):
            with self.assertRaises(config.ConfigRejected):
                config.monitor({"adapter": "compliance_api", "params": params})


class _Server(BaseHTTPRequestHandler):
    answers: list = []

    def do_GET(self):  # noqa: N802
        status, headers, body = self.answers.pop(0)
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@mock.patch.dict(os.environ, {VAR: KEY})
class RealTransport(unittest.TestCase):
    """`urllib_transport` against a local stand-in: the headers of an error come through, a redirect is not followed."""

    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Server)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_retry_after_and_redirect_through_urllib(self):
        _Server.answers = [error(429, "rate_limit_error", headers={"Retry-After": "3"}),
                           ok({"data": [], "next_page": None})]
        waits = []
        a = compliance_api.Adapter(ORG, var_api_key=VAR, base_url=self.base, sleep=waits.append, kinds=("chat",))
        self.assertEqual(a.list_user_sessions(ANA, START, END), [])
        self.assertEqual(waits, [3.0])
        _Server.answers = [(302, {"Location": "https://outro.exemplo.invalid/"}, b"")]
        a = compliance_api.Adapter(ORG, var_api_key=VAR, base_url=self.base, sleep=waits.append, kinds=("chat",))
        with self.assertRaises(SourceError):  # a new object: the users list is read once per object
            a.list_user_sessions(ANA, START, END)


if __name__ == "__main__":
    unittest.main()

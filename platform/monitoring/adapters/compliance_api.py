"""Adapter for the Anthropic Compliance API (Enterprise plan): the chats and the local and remote sessions, with the
person's words, the assistant's answers and the tool calls with their results. The tool name only here (D4).

Sources, read on 2026-12-02: https://platform.claude.com/docs/en/manage-claude/compliance-api,
`.../compliance-api-access`, `.../compliance-content-data`, `.../compliance-sessions`, `.../compliance-org-data`,
`.../compliance-errors` and https://platform.claude.com/docs/en/api/compliance/apps/chats/messages/list.
NOT CONFIRMED against the real API (there is no Enterprise access to test it): every path, parameter and field below
comes from those pages; the tests use made-up responses with the documented shape.

**The path.** Base `https://api.anthropic.com`, header `x-api-key` (a Compliance Access Key with the scope
`read:compliance_user_data`) and `anthropic-version: 2026-10-21`.
1. The person: `GET /v1/compliance/organizations/{organization}/users` (`page`, `limit`; `data`, `has_more`,
   `next_page`) lists the users; the API has no filter by e-mail, so the adapter compares the `email` itself (ignoring
   case and spaces at the ends) and keeps the `id` of each match;
2. their conversations, created in the window (`created_at.gte` and `created_at.lte`, RFC 3339):
   - the chats: `GET /v1/compliance/apps/chats?user_ids[]=...` (cursor: `after_id` from `last_id` while `has_more`);
   - the local sessions (Cowork, Claude Code...): `GET /v1/compliance/apps/sessions/local`, which has **no user
     filter**: the adapter reads the window and keeps those of the person's `user.id` (page token: `page` from
     `next_page`, to null);
   - the remote sessions: `GET /v1/compliance/apps/sessions/remote?user_ids[]=...` (page token), only when `kinds`
     asks for them: the API says this list also returns the sessions a chat continues in, so with the chats most of
     that work would come twice (no field links the two). A `pending` or `failed` one has no transcript and is left
     out;
   the users list and the local listing of a window are read once per adapter object (the job asks person by person);
3. the transcript: `GET /v1/compliance/apps/chats/{id}/messages` (cursor) and
   `GET /v1/compliance/apps/sessions/{local|remote}/{id}/messages` (page token), each message with `role` (`user`
   or `assistant`), `created_at` and the `content` blocks: `text`, `tool_use` (`id`, `name`, `input` as JSON text) and
   `tool_result` (`tool_use_id`, `name`, `is_error`, `content` with the text).

**What becomes a record** (the core contract, `interface.check_record`; the core events and attributes):
- the blocks of a message are read in their order: each run of consecutive `text` blocks of the person (`role: user`)
  becomes one `user_prompt` (`prompt`), of the answer (`role: assistant`) one `assistant_response` (`response`), at its
  place between the tools. A message that only carries tools does not become words (it would count as words without
  text);
- person-side text the person did not type should not become their words. The API marks none of it in the sessions
  ("Project instruction files such as `CLAUDE.md` appear as ordinary user-role content"; skill content "is not
  distinguished from other user text"), so the adapter leaves out, and has the core count, only these:
  1. a block the client added as context (`added_as_context: true`, documented for the chats);
  2. in a remote session, a person-side message whose `sent_by_user_id` (documented) is another user than the
     session's owner; a null one says nothing and the message stays;
  3. the text of a person-side message that carries a tool result: taken as the tool's return (a reminder or a skill
     body the client adds there). A choice, not a certainty: text typed in the same turn would go with it, counted;
  4. in the sessions only (never the chats), a whole element of the client's own wrappers (`CLIENT_WRAPPERS`:
     `<system-reminder>`, which carries the instruction files, a command's output and caveat, the command's "is
     running" note) at the start or the end of a block; what is around stays, so a prompt typed after a wrapped
     instruction file stays the person's. A wrapper opened and never closed (the API cut the block) takes the whole
     block. These are the client's names, NOT CONFIRMED by the Compliance documentation. Any other tag (`<document>`,
     `<div>`) is the person's, and so are the command they typed and its arguments (`command-name`, `command-args`)
     and the shell input (`bash-input`), which stay as text.
  Each piece left out becomes a `user_prompt` without the text and with `not_person_text`, which the core counts as
  `text_not_from_person` (it does not lower the level) and never shows. What none of these catches stays the
  person's: an instruction file or a skill body the client sends untagged, in a message of its own, cannot be told
  apart. The API's stand-ins for content it does not carry (`[image content not shown]`...) are left out without a
  count;
- each `tool_use` with its `tool_result` (by `tool_use_id`) becomes one `tool_result` (`tool_name`, `tool_input`,
  `output`, `success`, `tool_use_id`) at the result's place; a call without a result comes without `output`, at the
  call's place;
- a message whose content was not kept (`provenance.type: content_unavailable`, or `content_unavailable` in the
  remote ones) or whose authorship was not verified (`client_asserted`) comes without text, and the core counts it;
  the system prompt stand-in (`synthetic_marker`) is left out; a block cut by the API (`truncated: true`) carries the
  mark, which the core counts;
- the session is the one the API states in the response (the chat `id`, or `session.id`), never the requested one
  copied; `service.name` is the `product_surface` (`claude_code`, `cowork`, `cowork_remote`...) and, in a chat,
  `claude_chat`. The assistant profile turns it into the surface (`telemetry.surfaces`); a product outside it comes
  with no surface;
- the order is the API's: `sequence` is the position, and a message whose time goes back from the one before takes
  that earlier message's time (the API says the times may share a second or slightly invert, and the core orders by
  time first).

**What the API does not give** (the core counts or leaves it out): the subagent of each message (no `agent_id`), the
thinking (never in the transcript), the tokens and the cost (`usage` comes out empty), the Claude Code cloud sessions
(neither family returns them) and the listing of one event across all sessions (`skill_calls` comes out `no_data`).
A chat created before the window and continued in it does not come: the per-user chat filter only takes `created_at`.
A tool input cut by the API is not valid JSON, so its fields (a subagent's request, for example) are not read. A
session the API cannot return (a page read limit, a transcript not ready) stops the fetch with `SourceError`. The job then
fails that source's collection and does not move its marker, so the next run reads the window again; skipping the
session and going on would move the marker past it, and it would never be read. The other side: a session that always
fails (a transcript page the API will never serve, more than `MAX_PAGES` pages) stops that source's collection on
every run, for everyone, until someone acts on it.

**Credential and network.** The key is read from the environment on each call, by the variable name (`var_api_key`;
the Installation puts the secret store's value there), never from a file, never stored in the object, never in an error
message; this module writes no log and prints nothing. Network only through `urllib`, without following redirects,
with `http://` only for a local address. The error body is read only for its `error.type` and
`error.details.error_code`, never for the message, which may echo the request.

**Limits and errors.** 429 (rate limit, or `transcript_read_server_busy`), 500, 502, 503, 504 and 529 are tried
again, unless the response says `x-should-retry: false`, after the larger of `retry-after` and a backoff of 1 s
doubling up to 60 s, up to `max_retries` times, with the same cursor; then `SourceError`. 401 and 403 are `AuthenticationError`; 404 and the rest,
`SourceError` with the status and the `error.type`; a response out of format, `MalformedResponse`. The waiting goes
through `sleep`, which the tests replace.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from ..interface import (AuthenticationError, MalformedResponse, MonitoringSource, SourceError, identity_key, iso_time,
                         parse_time)

BASE_URL = "https://api.anthropic.com"
API_VERSION = "2026-10-21"
PREFIX = "/v1/compliance"
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")
USERS_PAGE = 500
LIST_PAGE = 500
MESSAGES_PAGE = 1000
MAX_PAGES = 200
RETRY_STATUSES = (429, 500, 502, 503, 504, 529)
MAX_WAIT = 60.0
CHAT, LOCAL, REMOTE = "chat", "local", "remote"
CHAT_SERVICE = "claude_chat"  # the chats have no `product_surface`; the profile maps this name to their surface
NOT_SHOWN = "synthetic_marker"
UNAVAILABLE = "content_unavailable"
UNVERIFIED = "client_asserted"  # the authorship was not verified: the text does not count as the person's or the AI's
NOT_READY = ("pending", "failed")  # remote sessions whose transcript does not exist (yet)
# the API's stand-in for content it does not carry ("[image content not shown]"...): not words anyone wrote
PLACEHOLDER = re.compile(r"\[[^\[\]]{1,80} not shown\]")
# The client's own wrappers, which carry text it adds to the person's turn: reminders (instruction files such as
# CLAUDE.md come inside one), a command's output and its caveat, and the "is running" note of a command. A closed list,
# only in the sessions: any other tag (`<document>`, `<div>`) is the person's, and so are the command they typed and
# its arguments (`command-name`, `command-args`) and the shell input (`bash-input`), which stay as text. NOT
# CONFIRMED by the Compliance documentation, which describes no wrapper: these are the client's names.
CLIENT_WRAPPERS = ("system-reminder", "local-command-stdout", "local-command-stderr", "local-command-caveat",
                   "command-message")
MAX_WRAPPERS = 8  # per edge of a block: the walk stays linear, whatever the person pasted
_WRAPPER_TAGS = re.compile(r"<(/?)(" + "|".join(map(re.escape, CLIENT_WRAPPERS)) + r")(?:\s[^<>]*)?>")
_WRAPPER_OPEN_AT_START = re.compile(r"\s*<(" + "|".join(map(re.escape, CLIENT_WRAPPERS)) + r")(?:\s[^<>]*)?>")
_WRAPPER_CLOSE_AT_END = re.compile(r"</(" + "|".join(map(re.escape, CLIENT_WRAPPERS)) + r")>\s*\Z")


def _matching_close(text: str, start: int, name: str) -> int | None:
    """The end of the element `name` whose opening tag is at `start` (same-name nesting counted), or None."""
    depth = 0
    for m in _WRAPPER_TAGS.finditer(text, start):
        if m.group(2) != name:
            continue
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return m.end()
    return None


def _matching_open(text: str, close: int, name: str) -> int | None:
    """The start of the element `name` whose closing tag is at `close`, or None."""
    depth = 0
    for m in reversed([m for m in _WRAPPER_TAGS.finditer(text, 0, close + len(name) + 3) if m.group(2) == name]):
        depth += 1 if m.group(1) else -1
        if depth == 0:
            return m.start()
    return None


def client_markup(text: str) -> tuple:
    """(the text without the client's wrappers at its edges, how many were taken). A wrapper is a whole element of
    `CLIENT_WRAPPERS` at the start or the end of the block; what is around or between stays. A block that opens with a
    wrapper never closed (cut by the API's size limit) is all the client's."""
    taken = 0
    for _ in range(MAX_WRAPPERS):
        m = _WRAPPER_OPEN_AT_START.match(text)
        if not m:
            break
        end = _matching_close(text, m.start(1) - 1, m.group(1))
        if end is None:
            return "", taken + 1
        text, taken = text[end:], taken + 1
    for _ in range(MAX_WRAPPERS):
        m = _WRAPPER_CLOSE_AT_END.search(text)
        if not m:
            break
        start = _matching_open(text, m.start(), m.group(1))
        if start is None:
            break
        text, taken = text[:start], taken + 1
    return text.strip(), taken


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Does not follow redirects: `urllib` would resend the key to the new address."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def urllib_transport(url: str, headers: dict, timeout: float) -> tuple:
    """GET through the standard library, without following redirects: (status, headers in lowercase, body)."""
    request = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            return response.status, {k.lower(): v for k, v in response.headers.items()}, response.read()
    except urllib.error.HTTPError as e:
        try:
            return e.code, {k.lower(): v for k, v in (e.headers or {}).items()}, e.read()
        finally:
            e.close()
    except (urllib.error.URLError, OSError) as e:
        reason = getattr(e, "reason", None) or type(e).__name__
        raise SourceError(f"the API did not answer ({reason})") from None


def _error_kind(body: bytes) -> tuple:
    """(`error.type`, `error.details.error_code`) of an error body, or (None, None). Never the message."""
    try:
        error = json.loads(body.decode("utf-8")).get("error") or {}
    except (UnicodeDecodeError, ValueError, AttributeError):
        return None, None
    if not isinstance(error, dict):
        return None, None
    details = error.get("details") if isinstance(error.get("details"), dict) else {}
    kind, code = error.get("type"), details.get("error_code")
    return (kind if isinstance(kind, str) else None), (code if isinstance(code, str) else None)


def _text_of(blocks) -> str | None:
    """The text of a list of `{type: text, text}` blocks, joined by a line; None without text."""
    if isinstance(blocks, str):
        return blocks
    if not isinstance(blocks, list):
        return None
    parts = [b["text"] for b in blocks if isinstance(b, dict) and b.get("type") == "text"
             and isinstance(b.get("text"), str)]
    return "\n".join(parts) if parts else None


class Adapter(MonitoringSource):
    name = "compliance_api"

    def __init__(self, organization: str, var_api_key: str = "COMPLIANCE_API_KEY", base_url: str = BASE_URL,
                 kinds=(CHAT, LOCAL), transport=None, sleep=None, timeout: float = 60.0,
                 max_retries: int = 5):
        if not isinstance(organization, str) or not organization.strip():
            raise ValueError("organization: the organization uuid (GET /v1/compliance/organizations)")
        if not isinstance(kinds, (list, tuple)) or not kinds or set(kinds) - {CHAT, LOCAL, REMOTE}:
            raise ValueError(f"kinds: some of {CHAT}, {LOCAL}, {REMOTE}")
        if isinstance(max_retries, bool) or not isinstance(max_retries, int) or max_retries < 0:
            raise ValueError("max_retries: an integer, zero or more")
        self.organization = organization.strip()
        self.var_api_key = var_api_key
        self.base_url = base_url
        self.kinds = tuple(kinds)
        self.transport = transport or urllib_transport
        self.sleep = sleep or time.sleep
        self.timeout = timeout
        self.max_retries = max_retries
        self._kind_of: dict = {}
        # read once per object (the job asks person by person): the users list and the local listing of each window
        self._users: dict | None = None
        self._local: dict = {}

    def __repr__(self) -> str:
        return f"Adapter({self.name}, key in ${self.var_api_key})"

    # ------------------------------------------------------------------------------------------ the requests

    def _base(self) -> str:
        base = str(self.base_url or "").rstrip("/")
        parts = urllib.parse.urlsplit(base)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise SourceError("the base_url does not start with http:// or https://")
        if parts.scheme == "http" and parts.hostname not in LOCAL_HOSTS:
            raise SourceError("the base_url uses http:// outside the machine: the key would go in the clear; use https://")
        return base

    def _get(self, path: str, params: list) -> dict:
        """One GET, tried again on the limits and on the passing failures. `params` is a list of pairs (a key may
        repeat, as `user_ids[]`)."""
        url = f"{self._base()}{PREFIX}{path}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        wait = 1.0
        for attempt in range(self.max_retries + 1):
            key = os.environ.get(self.var_api_key, "")
            if not key:
                raise AuthenticationError(f"missing credential: set the environment variable {self.var_api_key}")
            headers = {"x-api-key": key, "anthropic-version": API_VERSION, "Accept": "application/json"}
            status, response_headers, body = self.transport(url, headers, self.timeout)
            del headers, key
            response_headers = {str(k).lower(): v for k, v in (response_headers or {}).items()}
            if status == 200:
                try:
                    data = json.loads(body.decode("utf-8"))
                except (UnicodeDecodeError, ValueError, AttributeError):
                    raise MalformedResponse(f"{path}: the response is not JSON") from None
                if not isinstance(data, dict):
                    raise MalformedResponse(f"{path}: the response is not an object")
                return data
            kind, code = _error_kind(body or b"")
            if status in (401, 403):
                raise AuthenticationError(f"the API refused the key (HTTP {status}, {kind or 'no error type'}): "
                                          "a Compliance Access Key with read:compliance_user_data is needed")
            if 300 <= status < 400:
                raise SourceError(f"HTTP {status} at {path}: redirect refused (the key does not leave the base_url)")
            retry = (status in RETRY_STATUSES
                     and str(response_headers.get("x-should-retry", "")).strip().lower() != "false")
            if not retry or attempt == self.max_retries:
                detail = ", ".join(x for x in (kind, code) if x) or "no error type"
                tries = f" after {attempt + 1} tries" if retry else ""
                raise SourceError(f"HTTP {status} at {path} ({detail}){tries}")
            self.sleep(self._wait(response_headers.get("retry-after"), wait))
            wait = min(wait * 2, MAX_WAIT)
        raise SourceError(f"{path}: no answer")  # not reached

    @staticmethod
    def _wait(retry_after, backoff: float) -> float:
        """The seconds to wait: the larger of the `retry-after` (seconds) and the backoff, which doubles while the
        limit repeats (an endpoint may always answer `retry-after: 1`)."""
        try:
            seconds = float(retry_after)
        except (TypeError, ValueError):
            seconds = 0.0
        return min(max(seconds, backoff, 0.0), MAX_WAIT)

    def _by_page(self, path: str, params: list, size: int) -> list:
        """A page-token walk (`page` from `next_page`, to null): the users, the sessions and their messages. Returns
        the responses, in order."""
        pages, token = [], None
        for _ in range(MAX_PAGES):
            data = self._get(path, params + [("limit", size)] + ([("page", token)] if token else []))
            if not isinstance(data.get("data"), list):
                raise MalformedResponse(f"{path}: the response has no `data` list")
            pages.append(data)
            token = data.get("next_page")
            if token is None:
                if data.get("has_more") is True:
                    raise MalformedResponse(f"{path}: has_more without next_page")
                return pages
            if not isinstance(token, str) or not token:
                raise MalformedResponse(f"{path}: next_page is not a page token")
        raise SourceError(f"{path}: more than {MAX_PAGES} pages; narrow the window")

    def _by_cursor(self, path: str, params: list, items_key: str, size: int | None) -> list:
        """A cursor walk (`after_id` from `last_id` while `has_more`): the chats and their messages."""
        pages, after = [], None
        for _ in range(MAX_PAGES):
            data = self._get(path, params + ([("limit", size)] if size else []) + ([("after_id", after)] if after else []))
            if not isinstance(data.get(items_key), list):
                raise MalformedResponse(f"{path}: the response has no `{items_key}` list")
            pages.append(data)
            if data.get("has_more") is not True:
                return pages
            after = data.get("last_id")
            if not isinstance(after, str) or not after:
                raise MalformedResponse(f"{path}: has_more without last_id")
        raise SourceError(f"{path}: more than {MAX_PAGES} pages; narrow the window")

    # ------------------------------------------------------------------------------------------ the listing

    def _user_ids(self, target: str) -> dict:
        """{user id: e-mail as the API states it} of the users whose e-mail is the identity. The list is read once
        per object."""
        if self._users is None:
            users = {}
            for page in self._by_page(f"/organizations/{urllib.parse.quote(self.organization, safe='')}/users", [],
                                      USERS_PAGE):
                for u in page["data"]:
                    if not isinstance(u, dict) or not isinstance(u.get("id"), str):
                        raise MalformedResponse("user without id")
                    if identity_key(u.get("email")) is not None:
                        users.setdefault(identity_key(u["email"]), {})[u["id"]] = u["email"].strip()
            self._users = users
        return dict(self._users.get(target, {}))

    def _local_sessions(self, window: list) -> list:
        """Every local session created in the window (the API has no user filter), read once per window."""
        key = tuple(window)
        if key not in self._local:
            self._local[key] = [s for page in self._by_page("/apps/sessions/local", window, LIST_PAGE)
                                for s in page["data"]]
        return self._local[key]

    @staticmethod
    def _window(start, end) -> list:
        return [("created_at.gte", iso_time(start)), ("created_at.lte", iso_time(end))]

    def list_user_sessions(self, identity, start, end) -> list:
        """The person's chats and sessions created in the window. The owner is the user the API states for each one:
        its `user.email_address` or, without it (left the organization, or the session envelope), the e-mail of its
        `user.id` in the users list; a conversation of another user is never listed."""
        target = identity_key(identity)
        if target is None:
            return []
        start_utc, end_utc = parse_time(start, "window start"), parse_time(end, "window end")
        users = self._user_ids(target)
        if not users:
            return []
        ids = [("user_ids[]", u) for u in sorted(users)][:10]  # the API takes up to 10 ids
        window = self._window(start_utc, end_utc)
        found = []
        if CHAT in self.kinds:
            for page in self._by_cursor("/apps/chats", ids + window, "data", LIST_PAGE):
                found += [(CHAT, c) for c in page["data"]]
        if LOCAL in self.kinds:  # no user filter in the API: the whole window, then the person's
            found += [(LOCAL, s) for s in self._local_sessions(window)
                      if isinstance(s, dict) and isinstance(s.get("user"), dict) and s["user"].get("id") in users]
        if REMOTE in self.kinds:  # a pending or failed one has no transcript to fetch: left out
            for page in self._by_page("/apps/sessions/remote", ids + window, LIST_PAGE):
                found += [(REMOTE, s) for s in page["data"]
                          if not (isinstance(s, dict) and s.get("status") in NOT_READY)]
        output = []
        for kind, c in found:
            if not isinstance(c, dict) or not isinstance(c.get("id"), str) or not c["id"]:
                raise MalformedResponse(f"{kind} without id")
            user = c.get("user") if isinstance(c.get("user"), dict) else {}
            if user.get("id") not in users:
                continue  # another user's (or with no user): never listed under this person
            stated = user.get("email_address")
            owner = stated.strip() if isinstance(stated, str) and stated.strip() else users[user["id"]]
            service = CHAT_SERVICE if kind == CHAT else c.get("product_surface")
            self._kind_of[c["id"]] = kind
            output.append({"session": c["id"], "identity": owner,
                           "surface": [service] if isinstance(service, str) and service else None,
                           "start": c.get("created_at"), "end": c.get("updated_at") or c.get("created_at")})
        return sorted(output, key=lambda s: s["session"])

    # ------------------------------------------------------------------------------------------ the transcript

    def _kind(self, session: str) -> str:
        if session in self._kind_of:
            return self._kind_of[session]
        if session.startswith("claude_chat_"):
            return CHAT
        if session.startswith("cse_"):
            return REMOTE
        return LOCAL

    def fetch_records(self, claude_session, start, end, surface) -> list:
        """The records of one chat or session (the core checks the window and the session of each one)."""
        kind, quoted = self._kind(claude_session), urllib.parse.quote(claude_session, safe="")
        if kind == CHAT:
            pages = self._by_cursor(f"/apps/chats/{quoted}/messages", [], "chat_messages", MESSAGES_PAGE)
            first = pages[0]
            session, service = first.get("id"), CHAT_SERVICE
            messages = [m for p in pages for m in p["chat_messages"]]
        else:
            pages = self._by_page(f"/apps/sessions/{kind}/{quoted}/messages", [], MESSAGES_PAGE)
            envelope = pages[0].get("session") if isinstance(pages[0].get("session"), dict) else {}
            session, service = envelope.get("id"), envelope.get("product_surface")
            messages = [m for p in pages for m in p["data"]]
        if not isinstance(session, str) or not session:
            raise MalformedResponse(f"{kind} {claude_session}: the response does not state its id")
        owner = None
        if kind != CHAT and isinstance(pages[0].get("session"), dict):
            user = pages[0]["session"].get("user")
            owner = user.get("id") if isinstance(user, dict) and isinstance(user.get("id"), str) else None
        return _Transcript(session, service, wrappers=kind != CHAT, owner=owner).records(messages)


class _Transcript:
    """The messages of one conversation to the core records, in the API's order: the blocks of each message in their
    own order, and a time that never goes back (the core orders by time first, and the API may return two messages
    with the times slightly inverted)."""

    def __init__(self, session: str, service, wrappers: bool = False, owner: str | None = None):
        self.session, self.service = session, service
        self.wrappers = wrappers  # the client's wrappers are read only in the sessions (`CLIENT_WRAPPERS`)
        self.owner = owner  # the session owner's user id: a person-side message sent by another user is not theirs
        self.out, self.calls, self.position = [], {}, 1
        self.last, self.last_at = None, None

    def _record(self, event: str, at: str, ref: str, sequence: int | None = None, **attributes) -> None:
        a = {"session.id": self.session}
        if isinstance(self.service, str) and self.service:
            a["service.name"] = self.service
        a.update({k: v for k, v in attributes.items() if v is not None})
        if sequence is None:
            sequence, self.position = self.position, self.position + 1
        self.out.append({"event": event, "at": at, "attributes": a, "ref": ref, "session": self.session,
                         "sequence": sequence})

    def _time(self, at, ref: str) -> str:
        """The message time, or the previous one when the API's time goes back: the API's order is kept."""
        try:
            moment = parse_time(at, f"message {ref}")
        except ValueError:
            raise MalformedResponse(f"message {ref}: no created_at with a time zone") from None
        if self.last is not None and moment < self.last:
            return self.last_at
        self.last, self.last_at = moment, at
        return at

    @staticmethod
    def _words(event_of_role: str) -> str:
        return "user_prompt" if event_of_role == "user" else "assistant_response"

    def records(self, messages: list) -> list:
        for n, m in enumerate(messages, 1):
            if not isinstance(m, dict):
                raise MalformedResponse(f"message {n}: not an object")
            ref, role = m.get("id") or f"message-{n}", m.get("role")
            at = self._time(m.get("created_at"), ref)
            provenance = m.get("provenance") if isinstance(m.get("provenance"), dict) else {}
            if provenance.get("type") == NOT_SHOWN:
                continue  # the stand-in for the system prompt: not the conversation
            if provenance.get("type") in (UNAVAILABLE, UNVERIFIED) or m.get(UNAVAILABLE) is True:
                # not kept, or its authorship not verified: words without text, which the core counts
                if role in ("user", "assistant"):
                    self._record(self._words(role), at, ref)
                continue
            content = m.get("content") if isinstance(m.get("content"), list) else []
            if not content:
                if role in ("user", "assistant"):  # a deleted chat comes this way
                    self._record(self._words(role), at, ref)
                continue
            # a person-side message that carries a tool result is taken as the tool's return: its text (a reminder or
            # a skill body the client adds) is left out and counted. A choice, not a certainty: text the person typed
            # in the same turn would go with it, and it is preferred to lose that, counted, than to give the judge
            # the client's text as the person's
            returns = role == "user" and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content)
            # a person-side message another user sent (`sent_by_user_id`, documented for the remote sessions)
            sender = m.get("sent_by_user_id")
            foreign = (role == "user" and isinstance(sender, str) and sender and self.owner is not None
                       and sender != self.owner)
            run, runs = [], 0
            for i, b in enumerate(content):
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "text":
                    t = b.get("text")
                    if not isinstance(t, str) or PLACEHOLDER.fullmatch(t.strip()):
                        continue  # the API's stand-in for content it does not carry (an image the person sent...)
                    if role != "user":
                        run.append((i, b))
                        continue
                    if returns or foreign or b.get("added_as_context") is True:
                        # the tool's return, another user's message, or context the client added
                        self._not_person(at, f"{ref}#{i}-1")
                        continue
                    kept, taken = client_markup(t) if self.wrappers else (t, 0)
                    for k in range(taken):
                        self._not_person(at, f"{ref}#{i}-{k + 1}")
                    if kept and not PLACEHOLDER.fullmatch(kept.strip()):
                        run.append((i, {**b, "text": kept} if taken else b))
                    continue
                runs += self._flush(run, role, at, ref, runs)
                run = []
                if b.get("type") == "tool_use":
                    self._call(b, at, f"{ref}#{i}")
                elif b.get("type") == "tool_result":
                    self._result(b, at, f"{ref}#{i}")
            self._flush(run, role, at, ref, runs)
        for tool_use_id in list(self.calls):  # a call with no result: without output, at its own place
            self._unanswered(tool_use_id)
        self.out.sort(key=lambda r: r["sequence"])
        return self.out

    def _not_person(self, at: str, ref: str) -> None:
        """Person-side text the person did not type: a mark without the text, which the core counts
        (`text_not_from_person`) and never shows."""
        self._record("user_prompt", at, ref, not_person_text="true")

    def _flush(self, run: list, role, at: str, ref: str, runs: int) -> int:
        """One record for a run of consecutive text blocks `[(index, block)]`, at its place: the first run of the
        message keeps the message id as its ref, a later one the id with its first block. Returns 1 if it wrote one."""
        if not run or role not in ("user", "assistant"):
            return 0
        ref = ref if not runs else f"{ref}#{run[0][0]}"
        text = "\n".join(b["text"] for _, b in run)
        cut = any(b.get("truncated") is True for _, b in run) or None
        if role == "user":
            self._record("user_prompt", at, ref, prompt=text, prompt_truncated=cut)
        else:
            self._record("assistant_response", at, ref, response=text, response_truncated=cut)
        return 1

    def _call(self, b: dict, at: str, ref: str) -> None:
        if not isinstance(b.get("id"), str) or not isinstance(b.get("name"), str) or not b["name"]:
            raise MalformedResponse(f"{ref}: tool_use without id or name")
        if b["id"] in self.calls:  # the same id again: the earlier one stays without a result
            self._unanswered(b["id"])
        self.calls[b["id"]] = {"name": b["name"], "input": b.get("input"), "at": at, "ref": ref,
                               "cut": b.get("truncated") is True or None, "sequence": self.position}
        self.position += 1  # the call holds its place: a call with no result comes there, without output

    def _unanswered(self, tool_use_id: str) -> None:
        call = self.calls.pop(tool_use_id)
        self._record("tool_result", call["at"], call["ref"], call["sequence"], tool_name=call["name"],
                     tool_input=call["input"], tool_use_id=tool_use_id, tool_truncated=call["cut"])

    def _result(self, b: dict, at: str, ref: str) -> None:
        tool_use_id = b.get("tool_use_id") if isinstance(b.get("tool_use_id"), str) else None
        call = self.calls.pop(tool_use_id, None) if tool_use_id else None
        name = call["name"] if call else b.get("name")
        if not isinstance(name, str) or not name:
            raise MalformedResponse(f"{ref}: tool_result without the tool name")
        cut = (b.get("truncated") is True) or bool(call and call["cut"]) or None
        self._record("tool_result", at, ref, tool_name=name, tool_input=call["input"] if call else None,
                     output=_text_of(b.get("content")), success="false" if b.get("is_error") is True else "true",
                     tool_use_id=tool_use_id, tool_truncated=cut)

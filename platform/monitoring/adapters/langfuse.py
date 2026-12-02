"""Example adapter: Langfuse, through the public read API (D55; the tool name only here, D4).

The events and attributes are those of the Claude telemetry: https://code.claude.com/docs/en/monitoring-usage and
https://claude.com/docs/cowork/monitoring.md (read on 2026-11-25). The text of the person's words and of the answer
only comes with the content options turned on (in Code, `OTEL_LOG_USER_PROMPTS` and `OTEL_LOG_ASSISTANT_RESPONSES`;
in Cowork, `otlpContentCapture`).

The two operations: `fetch_records` (a session's events) and `list_user_sessions` (a person's sessions,
through the traces with their `userId`).

The path, NOT CONFIRMED against a real instance (session 2 checks it):
1. `GET <endereço>/api/public/traces?sessionId=<sessão>&fromTimestamp=<início>&toTimestamp=<fim>&page=<n>&limit=<n>`
   returns `{"data": [traces], "meta": {"page", "totalPages"}}`; each trace has `id` and `sessionId`;
2. `GET <endereço>/api/public/observations?traceId=<id>&page=<n>&limit=<n>` returns the trace observations, each
   with `id`, `name`, `startTime`, `metadata` (the telemetry attributes, in `metadata.attributes` or directly in
   `metadata`), `input` and `output`;
3. each observation becomes an interface record: the event is `event.name` or the observation `name`; the time is
   `event.timestamp` or `startTime`; the sequence is `event.sequence`.
Also NOT CONFIRMED: that the Claude telemetry `session.id` arrives as the trace `sessionId`, and that the telemetry
log events (not only the spans) arrive as observations.

Credential: basic authentication with the public and the secret key, read from the environment on each call, by the
variable names (default: LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY and LANGFUSE_HOST). Never read from a file, never
stored in the object, never in an error message; this module writes no log and prints nothing. Network only through
`urllib`, without following redirects and with `http://` only for a local address. Pagination up to
`meta.totalPages`; without it, fails loudly. Each record carries the trace session (`sessionId`), which the core uses
as confirmation; the adapter does not copy it from the request.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.parse
import urllib.request

from ..interface import AuthenticationError, MalformedResponse, MonitoringSource, SourceError, iso_time

PAGE_SIZE = 100
MAX_PAGES = 50
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Does not follow redirects: `urllib` would resend the `Authorization` to the new address (I4 of the review). The
    3xx comes back as a status and becomes `SourceError`."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def urllib_transport(url: str, headers: dict, timeout: float) -> tuple:
    """GET through the standard library, without following redirects. Returns (status, body in bytes). The error body
    is not read: it may echo the request."""
    request = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as e:
        e.close()
        return e.code, b""
    except (urllib.error.URLError, OSError) as e:
        reason = getattr(e, "reason", None) or type(e).__name__
        raise SourceError(f"the tool did not answer ({reason})") from None


class Adapter(MonitoringSource):
    name = "langfuse"

    def __init__(self, var_public_key: str = "LANGFUSE_PUBLIC_KEY", var_secret_key: str = "LANGFUSE_SECRET_KEY",
                 var_host: str = "LANGFUSE_HOST", transport=None, timeout: float = 30.0):
        self.var_public_key = var_public_key
        self.var_secret_key = var_secret_key
        self.var_host = var_host
        self.transport = transport or urllib_transport
        self.timeout = timeout

    def __repr__(self) -> str:
        return f"Adapter({self.name}, credencial em ${self.var_public_key} e ${self.var_secret_key})"

    def _env(self, var: str) -> str:
        value = os.environ.get(var, "")
        if not value:
            raise AuthenticationError(f"missing credential: set the environment variable {var}")
        return value

    def _get(self, path: str, params: dict) -> dict:
        host = self._env(self.var_host).rstrip("/")
        parts = urllib.parse.urlsplit(host)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise SourceError(f"the address in {self.var_host} does not start with http:// or https://")
        if parts.scheme == "http" and parts.hostname not in LOCAL_HOSTS:
            raise SourceError(f"the address in {self.var_host} uses http:// outside the machine: the credential would go in "
                              "the clear; use https://")
        pair = f"{self._env(self.var_public_key)}:{self._env(self.var_secret_key)}"
        headers = {"Authorization": "Basic " + base64.b64encode(pair.encode("utf-8")).decode("ascii"),
                   "Accept": "application/json"}
        url = f"{host}{path}?{urllib.parse.urlencode(params)}"
        status, body = self.transport(url, headers, self.timeout)
        del headers, pair
        if status in (401, 403):
            raise AuthenticationError(f"the tool refused the credential (HTTP {status})")
        if 300 <= status < 400:
            raise SourceError(f"HTTP {status} at {path}: redirect refused (the credential does not leave the "
                              "configured address)")
        if status != 200:
            raise SourceError(f"HTTP {status} at {path}")
        try:
            data = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise MalformedResponse(f"{path}: the response is not JSON") from None
        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            raise MalformedResponse(f"{path}: the response has no `data` list")
        return data

    def _all_pages(self, path: str, params: dict) -> list:
        """All pages, up to `meta.totalPages` (I6 of the review): without that number, fails loudly, because there is
        no way to know whether the list ended; an empty page before the end also fails loudly."""
        items, page, total = [], 1, None
        while True:
            data = self._get(path, {**params, "page": page, "limit": PAGE_SIZE})
            t = (data.get("meta") or {}).get("totalPages") if isinstance(data.get("meta"), dict) else None
            if isinstance(t, bool) or not isinstance(t, int) or t < 0:
                raise MalformedResponse(f"{path}: the response does not give the total of pages (meta.totalPages)")
            total = t if total is None else total
            if t != total:
                raise MalformedResponse(f"{path}: the total of pages changed in the middle of the read")
            if not data["data"] and page < total:
                raise MalformedResponse(f"{path}: page {page} empty before the last one ({total})")
            items.extend(data["data"])
            if page >= total:
                return items
            page += 1
            if page > MAX_PAGES:
                raise SourceError(f"{path}: more than {MAX_PAGES} pages; narrow the window")

    def fetch_records(self, claude_session, start, end, surface) -> list:
        traces = self._all_pages("/api/public/traces", {"sessionId": claude_session, "fromTimestamp": iso_time(start),
                                                        "toTimestamp": iso_time(end)})
        records = []
        for t in traces:
            if not isinstance(t, dict) or not isinstance(t.get("id"), str) or not t["id"]:
                raise MalformedResponse("trace without id")
            session = t.get("sessionId") if isinstance(t.get("sessionId"), str) else None
            for o in self._all_pages("/api/public/observations", {"traceId": t["id"]}):
                records.append(self._record(o, t["id"], session))
        return records

    def list_user_sessions(self, identity, start, end) -> list:
        """A person's sessions: `GET /api/public/traces?userId=<identity>&fromTimestamp&toTimestamp`, with
        pagination to the end, grouped by each trace's `sessionId`. The owner is the `userId` the tool returns in the
        trace (never the requested identity); a session with traces from two owners comes out without an owner. NOT
        CONFIRMED against a real instance: that the Claude telemetry identity arrives as the trace `userId` (it
        depends on how the collector stores it; the configuration checks it with the probe)."""
        traces = self._all_pages("/api/public/traces", {"userId": identity, "fromTimestamp": iso_time(start),
                                                        "toTimestamp": iso_time(end)})
        by_session: dict = {}
        for t in traces:
            if not isinstance(t, dict):
                raise MalformedResponse("trace out of format")
            session = t.get("sessionId")
            if not isinstance(session, str) or not session:
                continue  # trace without a session: it is not a conversation to fetch
            by_session.setdefault(session, []).append(t)
        output = []
        for session, ts in sorted(by_session.items()):
            owners = {t["userId"].strip() for t in ts if isinstance(t.get("userId"), str) and t["userId"].strip()}
            times = sorted(t["timestamp"] for t in ts if isinstance(t.get("timestamp"), str))
            output.append({"session": session, "identity": next(iter(owners)) if len(owners) == 1 else None,
                           "surface": None, "start": times[0] if times else None,
                           "end": times[-1] if times else None})
        return output

    @staticmethod
    def _record(o, trace_id: str, session) -> dict:
        if not isinstance(o, dict) or not isinstance(o.get("id"), str) or not o["id"]:
            raise MalformedResponse(f"trace {trace_id}: observation without id")
        meta = o.get("metadata")
        meta = {} if meta is None else meta
        if not isinstance(meta, dict):
            raise MalformedResponse(f"observation {o['id']}: metadata is not an object")
        attributes = meta.get("attributes") if isinstance(meta.get("attributes"), dict) else meta
        attributes = dict(attributes)
        for field in ("input", "output"):
            if o.get(field) is not None and field not in attributes:
                attributes[field] = o[field]
        event = attributes.get("event.name") or o.get("name")
        seq = attributes.get("event.sequence")
        if isinstance(seq, str) and seq.isdigit():
            seq = int(seq)
        return {"event": event, "at": attributes.get("event.timestamp") or o.get("startTime"),
                "attributes": attributes, "ref": f"{trace_id}/{o['id']}", "session": session,
                "sequence": seq if isinstance(seq, int) and not isinstance(seq, bool) else None}

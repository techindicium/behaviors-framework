"""Monitoring connection module (D55, front F3 of the new judge): the agnostic interface.

A **Platform** piece, outside the plugin: it runs with no open session, with the company credential (an accepted
exception to D42). It does not go into `bep/` nor into the package. It only reads; it writes nothing to disk nor to
the tool.

What it does: it receives the Claude session id, the time window and, if known, the surface; it asks the monitoring
tool, through an adapter, for the telemetry records of that conversation; and it returns the conversation events in
the F1 `conversation/1` format (`ferramentas/juiz_medidor/FORMATO.md`, branch `juiz-medidor`), the source level (N1 to
N3, as there) and what was missing. It never invents an event: each event carries in `fonte.uuid` the `ref` of the
record it came from.

How to write a new adapter (D4: the tool name only appears in the adapter and in the examples):
1. a file in `adaptadores/<name>.py`, with an `Adapter(MonitoringSource)` class;
2. `fetch_records(claude_session, start, end, surface)` returns a list of records, each a dict
   `{"event", "at", "attributes", "ref", "sequence", "session"}` (see `check_record`):
   - `event`: the event name in the Claude telemetry (`user_prompt`, `claude_code.tool_result` etc.);
   - `at`: the event time, ISO 8601 with time zone;
   - `attributes`: the event attributes as the tool stored them (dict);
   - `ref`: the record id in the tool, so the citation leads back to the place;
   - `sequence`: the `event.sequence`, or None;
   - `session` (optional): the session the tool gives the record (the trace session id, for example), never the
     requested session copied. The core only accepts the record with a positive confirmation: the `session.id` in the
     attributes or this one; with none, or with another, the record stays out, and if only that is left the fetch
     fails loudly;
   - `received_at` (optional): when the tool received the record, ISO 8601 with time zone, if it stores it. The usage
     (`uso.py`) carries it, so an already published month recognizes usage that arrived later (X2 of 7a);
3. the credential comes from the environment, by variable name, read on each call; never from a file, never stored
   in the object, never in an error message nor in a log;
4. network only through the standard library (`urllib`), with an injectable transport for the test with a double;
   without following redirects (the credential would go to another address) and with `http://` only for a local
   address;
5. pagination to the end: without the page metadata, it fails loudly; it never returns only the first page;
6. a credential error becomes `AuthenticationError`; a response without the expected format becomes
   `MalformedResponse` (fails loudly, never returns a partial list); the rest, `SourceError`;
7. optional (D107): `list_records_by_event(event, start, end)` returns the records of one event from **all**
   sessions in the window, in the same contract, for `uso.skill_calls`. Without it, the operation comes out as
   `sem_dado`;
8. the second operation of every adapter (framework phase 3): `list_user_sessions(identity, start, end)`
   returns the sessions of **one** person that have records in the window, `[{session, identity, surface, start,
   end}]`, without content. The `identity` of each session is the owner the tool states (never the requested
   identity copied); a session with two owners comes out with a null `identity`, and the core leaves it out. It is
   the registry filter: the people source (`plataforma/pessoas/fontes/telemetria.py`) only asks for the sessions of
   those in the registry.

Today's adapters: one for an LLM tracing tool (through the API), `otlp_arquivo` (the OpenTelemetry export in JSON, in
files) and `generico` (JSON or JSONL files guided by a mapping; a new destination is solved with configuration).
The file ones read only the folder the configuration gives them, and no credential; the core still reads no file.

The usage operations (`uso.py`): `usage` (a session's requests to the model, D106) and `skill_calls` (D107).
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

SCHEMA = "monitoring-conversation/1"
SURFACES = ("code", "cowork")
VALID_SESSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?(Z|[+-]\d{2}:?\d{2})?")


class SourceError(Exception):
    """The tool did not respond as it should. The message never carries a credential."""


class AuthenticationError(SourceError):
    """Credential missing from the environment, or refused by the tool."""


class MalformedResponse(SourceError):
    """The response does not have the format the adapter or the core expect. Fails loudly: nothing is returned."""


class MonitoringSource:
    """Base of the adapters. `name` identifies the adapter in the output; the core does not interpret it."""

    name = ""

    def fetch_records(self, claude_session: str, start: datetime, end: datetime,
                      surface: str | None) -> list:
        raise NotImplementedError

    def list_user_sessions(self, identity: str, start: datetime, end: datetime) -> list:
        """A person's sessions in the window, without content (rule 8 above)."""
        raise NotImplementedError


def lists_by_user(source) -> bool:
    """Whether the adapter actually has the per-person listing: the method exists and is not the base one, which only
    refuses."""
    method = getattr(source if isinstance(source, type) else type(source), "list_user_sessions", None)
    return callable(method) and method is not MonitoringSource.list_user_sessions


def identity_key(value) -> str | None:
    """The comparable identity: no spaces at the ends and in lowercase (the same rule as the registry); empty becomes
    None."""
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip().lower()


def parse_time(value, where: str = "hora") -> datetime:
    """ISO 8601 (with `Z`, with a time zone or with a fraction of up to 9 digits) to datetime in UTC. Without a time
    zone, refuses: a time without a zone cannot be placed in the window. Works on Python 3.9, whose `fromisoformat`
    does not parse `Z`."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise ValueError(f"{where}: hora sem fuso")
        return value.astimezone(timezone.utc)
    m = _ISO.fullmatch(str(value).strip()) if isinstance(value, str) else None
    if not m or not m.group(8):
        raise ValueError(f"{where}: hora fora do formato ISO 8601 com fuso ({value!r})")
    year, month, day, hour, minute, second = (int(m.group(i)) for i in range(1, 7))
    micro = int((m.group(7) or "0")[:6].ljust(6, "0"))
    offset = m.group(8)
    if offset == "Z":
        tz = timezone.utc
    else:
        sign = -1 if offset[0] == "-" else 1
        hh, mm = int(offset[1:3]), int(offset[-2:])
        tz = timezone(sign * timedelta(hours=hh, minutes=mm))
    return datetime(year, month, day, hour, minute, second, micro, tzinfo=tz).astimezone(timezone.utc)


def iso_time(d: datetime) -> str:
    """The single time form in the output: UTC, seconds, `Z` (the same as the `date-time` of the registry schemas)."""
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def check_record(r, i: int) -> None:
    """The contract between the adapter and the core. Outside it, fails loudly."""
    where = f"registro {i}"
    if not isinstance(r, dict):
        raise MalformedResponse(f"{where}: não é um objeto")
    missing = [c for c in ("event", "at", "attributes", "ref") if c not in r]
    if missing:
        raise MalformedResponse(f"{where}: falta {', '.join(missing)}")
    if not isinstance(r["event"], str) or not r["event"].strip():
        raise MalformedResponse(f"{where}: evento sem nome")
    if not isinstance(r["attributes"], dict):
        raise MalformedResponse(f"{where}: atributos não são um objeto")
    if not isinstance(r["ref"], str) or not r["ref"]:
        raise MalformedResponse(f"{where}: sem ref")
    if r.get("session") is not None and not isinstance(r["session"], str):
        raise MalformedResponse(f"{where}: sessão não é texto")
    if r.get("received_at") is not None:
        try:
            parse_time(r["received_at"], f"{where}: received_at")
        except ValueError as e:
            raise MalformedResponse(str(e)) from None
    seq = r.get("sequence")
    if seq is not None and (isinstance(seq, bool) or not isinstance(seq, int)):
        raise MalformedResponse(f"{where}: sequência não é inteira")
    try:
        parse_time(r["at"], where)
    except ValueError as e:
        raise MalformedResponse(str(e)) from None


def fetch_conversation(source: MonitoringSource, claude_session: str, start, end, surface: str | None = None) -> dict:
    """The interface: the events of a Claude conversation, through the monitoring tool.

    Input: the adapter (`MonitoringSource`), the Claude session id (the telemetry `session.id`), the start and the end
    of the window (ISO 8601 with time zone, or datetime with time zone) and, optionally, the surface (`code` or
    `cowork`).

    Output (dict, schema `monitoring-conversation/1`):
      - `header`: line 1 of the F1 `conversation/1` (`ferramentas/juiz_medidor/FORMATO.md`), with the D53 key;
      - `events`: the `conversation/1` events, in conversation order;
      - `level`: None (nothing found), "N1", "N2" or "N3" (the same as `header.chave.nivel_fonte`);
      - `missing`: the same `header.faltou`, `[{codigo, quantos, de, detalhe}]`, with the codes from the closed list
        of the FORMATO (`sem_conteudo`, `sem_subagentes`, `resposta_do_widget_ausente`, `fala_cortada`...); the level
        comes only from them (`telemetria.level_from_missing`). Outside the FORMATO, only here: `nada_na_janela`,
        with level None;
      - `requested_window` {start, end}, `adapter` and `records` {read, used, outside_window, ignored}.
    `to_jsonl` writes this as the `conversation/1` file.
    """
    if not isinstance(claude_session, str) or not VALID_SESSION.fullmatch(claude_session):
        raise ValueError("id da sessão do Claude vazio ou fora do formato")
    if surface is not None and surface not in SURFACES:
        raise ValueError(f"superfície {surface!r} fora de {SURFACES}")
    start_utc, end_utc = parse_time(start, "início da janela"), parse_time(end, "fim da janela")
    if end_utc <= start_utc:
        raise ValueError("a janela termina antes de começar")
    records = source.fetch_records(claude_session, start_utc, end_utc, surface)
    if not isinstance(records, list):
        raise MalformedResponse("o adaptador não devolveu uma lista de registros")
    for i, r in enumerate(records, 1):
        check_record(r, i)
    from . import telemetria
    name = str(source.name or "")
    body = telemetria.build(records, claude_session, start_utc, end_utc, surface, name)
    return {"schema": SCHEMA, "header": body["header"], "events": body["events"],
            "level": body["header"]["key"]["source_level"], "missing": body["missing"],
            "requested_window": {"start": iso_time(start_utc), "end": iso_time(end_utc)}, "adapter": name,
            "records": body["records"]}


def to_jsonl(result: dict) -> bytes:
    """The `conversation/1` file: the header on line 1 and one event per line, UTF-8, LF line endings (bytes, so the line
    ending does not depend on the system). Without a level (nothing found) or without a surface, refuses: `conversation/1`
    requires both in the key, and an empty file would pass for a conversation with nothing to judge."""
    key = result["header"]["key"]
    if key.get("source_level") is None or not result["events"]:
        raise ValueError("nada achado na janela, ou nenhum evento: conversa sem eventos não é conversation/1")
    if key.get("surface") not in SURFACES:
        raise ValueError("superfície desconhecida: diga a superfície na busca")
    import json
    lines = [result["header"], *result["events"]]
    return b"".join(json.dumps(x, ensure_ascii=False).encode("utf-8") + b"\n" for x in lines)

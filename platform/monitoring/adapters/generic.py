"""Generic adapter guided by a mapping: the telemetry in JSON or JSONL files in a folder (framework phase 3).

A new destination is solved with configuration, with no new program. The mapping (`telemetry-mapping/1`, a JSON
that the Installation configuration gives; the format is in `platform/people/FORMAT.md`, "`telemetry-mapping/1`:
the generic adapter mapping") states:
- **where the events are:** the folder (`origin.folder`, or the `folder` parameter) and the file pattern
  (`origin.files`, default `*.jsonl`); `.jsonl` and `.ndjson` are one object per line, `.json` is a single value (or
  one object per line, as a collector's file exporter writes). With `list`, the list of events is at that path inside
  each object;
- **which field is what** (`fields`), each a path with `/` between the keys (`attributes/session.id`):
  - `session`, `time` and `person` (a path or a list; the first one present is the record's) are required;
  - either `role` (with `roles`: `{person: [...], ai: [...], tool: [...]}`, the field values for each role)
    or `event` (the event name: a core event, `user_prompt`, `assistant_response`..., or the tool's own, which the
    assistant profile renames);
  - optional: `text`, `tool`, `input`, `output`, `success`, `sequence`, `surface`, `attributes` (an object
    passed whole to the record attributes) and `extras` (`{attribute: path}`, for example `tool_use_id`);
- **the time** (`time`): `iso` (ISO 8601 with time zone; the default), `unix_s`, `unix_ms` or `unix_ns`;
- **the surface** (`surface`): `{fixed: <surface>}` or `{values: {<field value>: <surface>}}`, with the surfaces of
  the assistant profile (the core checks them, and stops on one outside it); with `fields.surface` and neither, the
  listing carries the list of the session's field values as they came (service names), and the core turns them into
  the surface by the profile (`Vocabulary.listing_surface`).

The role becomes the event the core (`telemetry.build`) understands: the person is `user_prompt` (the text in
`prompt`), the AI is `assistant_response` (in `response`), the tool is `tool_result` (the name in `tool_name`, the
input in `tool_input`, the output in `output`, the success in `success`). A role outside the list becomes `other`,
which the core counts and leaves out.

Rules:
- it only reads the given folder, and only its files with the extensions above (anything pointing outside the folder
  brings the reading down); it reads no credential, writes nothing, prints nothing;
- the files are read once per object (one load) and stay in its memory: the listing returns only the sessions of the
  requested identity (the registry filter), and the fetch only the requested session;
- a record without a session belongs to another signal and stays out; a record with a session and no readable time
  fails loudly;
- no error message carries a field value: only the file and the line.
"""

from __future__ import annotations

import fnmatch
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from ..interface import MalformedResponse, MonitoringSource, SourceError, identity_key, iso_time, parse_time

SCHEMA = "telemetry-mapping/1"
EXTENSIONS = (".jsonl", ".ndjson", ".json")
TIME_FORMATS = ("iso", "unix_s", "unix_ms", "unix_ns")
ROLES = ("person", "ai", "tool")
KEYS = ("schema", "description", "origin", "list", "fields", "roles", "time", "surface")
FIELDS = ("session", "person", "time", "role", "event", "text", "tool", "input", "output", "success",
          "sequence", "surface", "attributes", "extras")
REQUIRED = ("session", "person", "time")
# the role → (the core event, the text attribute)
EVENT_BY_ROLE = {"person": ("user_prompt", "prompt"), "ai": ("assistant_response", "response"),
                 "tool": ("tool_result", "output")}
OTHER = "other"
_ATTRIBUTE = re.compile(r"[A-Za-z_][A-Za-z0-9_.]{0,63}")
_SURFACE = re.compile(r"[a-z][a-z0-9_-]{0,31}")
_DIVISOR = {"unix_s": 1, "unix_ms": 1_000, "unix_ns": 1_000_000_000}


class MappingRejected(ValueError):
    """The mapping cannot be used as it is. The message states the key, never an event value."""


def _path(value, where: str) -> tuple:
    if isinstance(value, str) and value.strip():
        parts = tuple(value.split("/"))
    elif isinstance(value, list) and value and all(isinstance(p, str) for p in value):
        parts = tuple(value)
    else:
        raise MappingRejected(f"{where}: the path is a text with / between the keys, or a list of keys")
    if any(not p for p in parts):
        raise MappingRejected(f"{where}: path with an empty key")
    return parts


def check_mapping(m) -> dict:
    """The checked and normalized mapping (the paths as tuples). Outside the format, `MappingRejected`."""
    if not isinstance(m, dict) or m.get("schema") != SCHEMA:
        raise MappingRejected(f"the mapping needs schema {SCHEMA}")
    unknown = sorted(set(m) - set(KEYS))
    if unknown:
        raise MappingRejected(f"key out of format: {', '.join(unknown)}")
    origin = m.get("origin") or {}
    if not isinstance(origin, dict) or set(origin) - {"folder", "files"}:
        raise MappingRejected("origin: only folder and files")
    pattern = origin.get("files", "*.jsonl")
    if not isinstance(pattern, str) or not pattern or ".." in pattern or pattern.startswith(("/", "\\")) \
            or ":" in pattern:
        raise MappingRejected("origin.files: a pattern relative to the folder, without ..")
    if origin.get("folder") is not None and not (isinstance(origin["folder"], str) and origin["folder"].strip()):
        raise MappingRejected("origin.folder: a path")
    fields = m.get("fields")
    if not isinstance(fields, dict):
        raise MappingRejected("missing fields")
    unknown = sorted(set(fields) - set(FIELDS))
    if unknown:
        raise MappingRejected(f"fields out of format: {', '.join(unknown)}")
    missing = [c for c in REQUIRED if not fields.get(c)]
    if missing:
        raise MappingRejected(f"fields: missing {', '.join(missing)}")
    if bool(fields.get("role")) == bool(fields.get("event")):
        raise MappingRejected("fields: give the role (with roles) or the event, one of the two")
    norm = {}
    for c in FIELDS:
        v = fields.get(c)
        if v is None or c == "extras":
            continue
        if c == "person":  # one path, or a list of paths (each with / between the keys)
            paths = v if isinstance(v, list) else [v]
            if not paths or not all(isinstance(x, str) for x in paths):
                raise MappingRejected("fields.person: a path, or a list of paths")
            norm[c] = tuple(_path(x, f"fields.person[{i}]") for i, x in enumerate(paths))
        else:
            norm[c] = _path(v, f"fields.{c}")
    extras = fields.get("extras") or {}
    if not isinstance(extras, dict) or not all(isinstance(k, str) and _ATTRIBUTE.fullmatch(k) for k in extras):
        raise MappingRejected("fields.extras: {attribute: path}")
    norm["extras"] = {k: _path(v, f"fields.extras.{k}") for k, v in extras.items()}
    roles = {}
    if fields.get("role"):
        raw = m.get("roles")
        if not isinstance(raw, dict) or not raw or set(raw) - set(ROLES):
            raise MappingRejected(f"roles: {{{', '.join(ROLES)}}}, each a list of values of the field")
        for role, values in raw.items():
            if not isinstance(values, list) or not values or not all(isinstance(x, str) for x in values):
                raise MappingRejected(f"roles.{role}: a list of texts")
            for x in values:
                if x in roles:
                    raise MappingRejected("roles: the same value in two roles")
                roles[x] = role
    time_format = m.get("time", "iso")
    if time_format not in TIME_FORMATS:
        raise MappingRejected(f"time: one of {', '.join(TIME_FORMATS)}")
    surf = m.get("surface") or {}
    if not isinstance(surf, dict) or set(surf) - {"fixed", "values"} or (surf.get("fixed") is not None
                                                                       and not _SURFACE.fullmatch(str(surf["fixed"]))):
        raise MappingRejected("surface: {fixed} or {values}, with short surface names (those of the assistant profile)")
    values = surf.get("values") or {}
    if not isinstance(values, dict) or any(not isinstance(v, str) or not _SURFACE.fullmatch(v)
                                           for v in values.values()):
        raise MappingRejected("surface.values: each value a short surface name (one of the assistant profile)")
    if values and "surface" not in norm:
        raise MappingRejected("surface.values needs fields.surface")
    list_path = _path(m["list"], "list") if m.get("list") is not None else None
    return {"folder": origin.get("folder"), "files": pattern, "list": list_path, "fields": norm, "roles": roles,
            "time": time_format, "fixed_surface": surf.get("fixed"), "surface_values": dict(values)}


def get_path(obj, path: tuple):
    """The value at the path, or None. A numeric key at a level that is a list is the index."""
    current = obj
    for part in path:
        if isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, list) and part.isdigit() and int(part) < len(current):
            current = current[int(part)]
        else:
            return None
        if current is None:
            return None
    return current


def time_of(value, time_format: str, where: str) -> datetime:
    """The record time, in UTC. Outside the format, `MalformedResponse` (without the value)."""
    try:
        if time_format == "iso":
            return parse_time(value, where)
        if isinstance(value, bool):
            raise ValueError
        number = int(value) if isinstance(value, str) and value.strip().isdigit() else value
        if not isinstance(number, (int, float)):
            raise ValueError
        return datetime.fromtimestamp(number / _DIVISOR[time_format], tz=timezone.utc)
    except (ValueError, OverflowError, OSError):
        raise MalformedResponse(f"{where}: time outside the format {time_format}") from None


def _text_of(v):
    if v is None or isinstance(v, str):
        return v
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


class Adapter(MonitoringSource):
    name = "generic"

    def __init__(self, mapping, folder=None):
        self.mapping = check_mapping(mapping)
        folder = folder or self.mapping["folder"]
        if not isinstance(folder, str) and not isinstance(folder, Path):
            raise MappingRejected("missing the events folder (origin.folder, or the folder parameter)")
        self.folder = Path(folder)
        self._loaded = None

    def __repr__(self) -> str:
        return f"Adapter({self.name})"

    # ------------------------------------------------------------------------------------------ reading

    def _files(self) -> list:
        if not self.folder.is_dir():
            raise SourceError("the events folder does not exist or is not a folder")
        root = self.folder.resolve()
        found = []
        for p in sorted(self.folder.rglob("*") if "/" in self.mapping["files"] else self.folder.iterdir()):
            rel = p.relative_to(self.folder).as_posix()
            if not fnmatch.fnmatch(rel, self.mapping["files"]) or not p.is_file() \
                    or p.suffix.lower() not in EXTENSIONS:
                continue
            if root not in p.resolve().parents:
                raise SourceError("a file of the events folder points outside it")
            found.append((p, rel))
        return found

    @staticmethod
    def _file_values(p: Path, rel: str):
        """(object, ref) of each JSON value in the file."""
        try:
            text = p.read_bytes().decode("utf-8-sig")
        except UnicodeDecodeError:
            raise MalformedResponse(f"{rel}: not UTF-8") from None
        if p.suffix.lower() == ".json":
            try:
                yield json.loads(text), f"{rel}:1"
                return
            except ValueError:
                pass  # one object per line, as the file exporter writes
        for n, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                yield json.loads(line), f"{rel}:{n}"
            except ValueError:
                raise MalformedResponse(f"{rel}:{n}: the line is not JSON") from None

    def items(self, obj, ref: str):
        """(event, ref) of each event in a JSON value of the file. The adapter for a format of its own replaces this."""
        if self.mapping["list"] is not None:
            obj = get_path(obj, self.mapping["list"])
            if obj is None:
                return
            if not isinstance(obj, list):
                raise MalformedResponse(f"{ref}: the list path is not a list")
        if isinstance(obj, list):
            for i, item in enumerate(obj, 1):
                yield item, f"{ref}:{i}"
        else:
            yield obj, ref

    def _all(self) -> list:
        if self._loaded is None:
            loaded = []
            for p, rel in self._files():
                for obj, ref in self._file_values(p, rel):
                    for item, r in self.items(obj, ref):
                        if isinstance(item, dict):
                            normal = self._normalize(item, r)
                            if normal is not None:
                                loaded.append(normal)
            self._loaded = loaded
        return self._loaded

    def _normalize(self, item: dict, ref: str):
        c = self.mapping["fields"]
        session = get_path(item, c["session"])
        if session is None or (isinstance(session, str) and not session.strip()):
            return None  # another signal (metric, log without a session): stays out
        if not isinstance(session, (str, int)) or isinstance(session, bool):
            raise MalformedResponse(f"{ref}: the session is not a text")
        session = str(session).strip()
        at = time_of(get_path(item, c["time"]), self.mapping["time"], ref)
        identities = tuple(v if isinstance(v, str) and v.strip() else None
                           for v in (get_path(item, cp) for cp in c["person"]))
        attributes = {}
        if "attributes" in c:
            base = get_path(item, c["attributes"])
            if base is not None and not isinstance(base, dict):
                raise MalformedResponse(f"{ref}: the attributes are not an object")
            attributes.update(base or {})
        text = get_path(item, c["text"]) if "text" in c else None
        if "role" in c:
            role = self.mapping["roles"].get(_text_of(get_path(item, c["role"])) or "")
            event, text_attribute = EVENT_BY_ROLE[role] if role else (OTHER, None)
        else:
            event = get_path(item, c["event"])
            if not isinstance(event, str) or not event.strip():
                event = OTHER
            name = event.rsplit(".", 1)[-1]
            text_attribute = dict((e, a) for e, a in EVENT_BY_ROLE.values()).get(name)
        if text is not None and text_attribute:
            attributes[text_attribute] = _text_of(text)
        if event.rsplit(".", 1)[-1] == "tool_result":
            for field, attribute in (("tool", "tool_name"), ("input", "tool_input"), ("output", "output"),
                                     ("success", "success")):
                if field in c:
                    v = get_path(item, c[field])
                    if v is not None:
                        attributes[attribute] = (str(v).lower() if isinstance(v, bool) else
                                                 v if field == "success" else _text_of(v))
        for attribute, cp in c["extras"].items():
            v = get_path(item, cp)
            if v is not None:
                attributes[attribute] = v
        seq = get_path(item, c["sequence"]) if "sequence" in c else None
        if isinstance(seq, str) and seq.strip().isdigit():
            seq = int(seq.strip())
        if isinstance(seq, bool) or not isinstance(seq, int):
            seq = None
        surf = self.mapping["fixed_surface"]
        if surf is None and "surface" in c:
            raw = _text_of(get_path(item, c["surface"])) or ""
            # with `values`, the mapped surface (None outside it); without them, the field value as it came (a service
            # name, which the core turns into the surface by the assistant profile, `Vocabulary.listing_surface`)
            surf = (raw or None) if self._raw_surface() else self.mapping["surface_values"].get(raw)
        record = {"event": event, "at": iso_time_ms(at), "attributes": attributes, "ref": ref, "session": session,
                  "sequence": seq}
        return {"session": session, "at": at, "identities": identities, "surface": surf, "record": record}

    # ------------------------------------------------------------------------------------------ the operations

    @staticmethod
    def _single_owner(rs: list) -> bool:
        """Whether the session records belong to a single person, looking at all person fields together (phase 7
        review; before, field by field):
        - each field has at most one value;
        - the records with a person are linked by a value in common in the same field (the e-mail in one, the e-mail
          and the account in another): two groups with no link (person A in `user.email` and B only in `enduser.id`)
          are two people;
        - the person's words with no person field at all cannot be attributed: the session does not have a single owner.
        A record with no person that is not the person's words (the AI answer, the tool, the cost) stays in the
        session: that is how most exports write the answer, and it does not carry another person's text."""
        by_field: dict = {}
        groups: list[set] = []  # each group: the (field, key) pairs that are linked
        for r in rs:
            nodes = {(i, identity_key(v)) for i, v in enumerate(r["identities"]) if v is not None}
            if not nodes:
                if r["record"]["event"].rsplit(".", 1)[-1] == EVENT_BY_ROLE["person"][0]:
                    return False
                continue
            for i, k in nodes:
                by_field.setdefault(i, set()).add(k)
            joined = [g for g in groups if g & nodes]
            for g in joined:
                groups.remove(g)
                nodes |= g
            groups.append(nodes)
        return all(len(v) <= 1 for v in by_field.values()) and len(groups) <= 1

    def _raw_surface(self) -> bool:
        """Whether the surface field goes as it came (`fields.surface` with neither `fixed` nor `values`)."""
        m = self.mapping
        return "surface" in m["fields"] and m["fixed_surface"] is None and not m["surface_values"]

    def list_user_sessions(self, identity, start, end) -> list:
        """The sessions of the identity with records in the window. The owner is the record value; a session that does
        not belong to a single person (`_single_owner`: two values in a field, two people in different fields with no
        link, or the person's words with no person field) comes out with a null `identity` (the core leaves it out)."""
        target = identity_key(identity)
        if target is None:
            return []
        start_utc, end_utc = parse_time(start, "window start"), parse_time(end, "window end")
        by_session: dict = {}
        for r in self._all():
            by_session.setdefault(r["session"], []).append(r)
        output = []
        for session, rs in sorted(by_session.items()):
            owners = [dict() for _ in self.mapping["fields"]["person"]]  # field → {key: value as it came}
            for r in rs:
                for i, v in enumerate(r["identities"]):
                    if v is not None:
                        owners[i].setdefault(identity_key(v), v.strip())
            matched = [i for i, d in enumerate(owners) if target in d]
            if not matched or not any(start_utc <= r["at"] <= end_utc for r in rs):
                continue
            owner = owners[matched[0]][target] if self._single_owner(rs) else None
            surfaces = {r["surface"] for r in rs if r["surface"]}
            if self._raw_surface():  # the service names as they came, all of them: the profile picks the surface
                surface = sorted(surfaces) or None
            else:
                surface = next(iter(surfaces)) if len(surfaces) == 1 else None
            times = [r["at"] for r in rs]
            output.append({"session": session, "identity": owner, "surface": surface,
                           "start": iso_time(min(times)), "end": iso_time(max(times))})
        return output

    def fetch_records(self, claude_session, start, end, surface) -> list:
        """The records of the requested session (the core checks the window and the session of each one)."""
        return [dict(r["record"]) for r in self._all() if r["session"] == claude_session]

    def list_records_by_event(self, event, start, end) -> list:
        """The records of one event, from all sessions, in the window (for `usage.skill_calls`)."""
        start_utc, end_utc = parse_time(start, "window start"), parse_time(end, "window end")
        name = str(event).rsplit(".", 1)[-1]
        return [dict(r["record"]) for r in self._all()
                if r["record"]["event"].rsplit(".", 1)[-1] == name and start_utc <= r["at"] <= end_utc]


def iso_time_ms(d: datetime) -> str:
    """ISO 8601 in UTC with milliseconds: the order of events within the same second is not lost."""
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{d.microsecond // 1000:03d}Z"

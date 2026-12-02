"""The contracts of the people enablement module (M26, front 1b; D81, D84, D98). The detail is in `FORMAT.md`.

  - `conversation/2`: the superset of `conversation/1`, with the identity as a pseudonym, the source, the mask and the
    language. The `1 → 2` converter does not lose any event.
  - `person-consolidated/1`: what the job loads. Only numbers, codes and pseudonyms: the validator refuses every key
    outside the list and every value outside the format, so that no conversation text gets in through an allowed field.
  - the pseudonym: the HMAC-SHA256 of the canonical identifier with the salt. The core computes it, never the adapter.

No error message carries a raw value (only the field name and the line). It is one of the six pieces a package
that embeds the catalog carries (D76): it only imports the standard library.
"""

from __future__ import annotations

import copy
import datetime as dt
import hashlib
import hmac
import json
import re
from pathlib import Path

SCHEMA = "conversation/2"
SCHEMA_1 = "conversation/1"
CONSOLIDATED_SCHEMA = "person-consolidated/1"
ASSISTANT = "assistant"  # the main agent, in `conversation/1` and `conversation/2`

CORE_SURFACES = ("other", "synthetic")  # the assistant's come from the profile (`surfaces()`)
SOURCE_TYPES = ("telemetry", "ready_conversation", "ready_verdicts", "synthetic")
LANGUAGES = ("pt", "en", "other")
SOURCE_LEVELS = ("N0", "N1", "N2", "N3")
DIMENSIONS = ("delegate", "describe", "verify", "own")
VERDICTS = ("true", "false", "na")
NA_REASONS = ("out_of_scope", "no_trigger", "gap", "not_judgeable", "disagreement")  # disagreement: the second reading disagrees
CONVERSATION_STATUSES = ("judged", "unreliable", "error")
JUDGED_BY = ("rule", "model")  # who gave the verdict: the program's fixed rule or the model
PERMISSION_DECISIONS = ("accepted", "rejected", "automatic")
ATTACHMENT_TYPES = ("document", "image", "spreadsheet", "other")

# ------------------------------------------------------------------------------------------------ the profile
#
# No tool or product surface name in the core. They come from the assistant's profile (`assistant-profile/1`, format
# in `FORMAT.md`, "The profiles"): its surfaces and the effect of each tool, by name, read the first time it is used.
# Whoever reads it uses `profile("assistant")` and `surfaces()`.

PROFILES_DIR = Path(__file__).resolve().parent / "profiles"
# What goes along with `contract.py` in every copy (a package that embeds the module too): without a built-in default,
# on purpose (the names would come back to the core); the absence fails loudly, naming the file
PROFILE_FILES = ("profiles/assistant.json",)
ASSISTANT_PROFILE_SCHEMA = "assistant-profile/1"
EFFECTS = ("read", "write", "send", "delegation")
_PROFILE_FILE_NAMES = {"assistant": "assistant.json"}
_PROFILE_ORIGINS: dict = {k: PROFILES_DIR / v for k, v in _PROFILE_FILE_NAMES.items()}
_LOADED_PROFILES: dict = {}
_SKILL_NAME = re.compile(r"[a-z][a-z0-9-]*")


class ProfileRejected(ValueError):
    """The assistant's profile out of format. The message names the field, never the value."""


def _texts(v, field: str, empty_ok: bool = False) -> list:
    if not isinstance(v, list) or not all(isinstance(x, str) and x for x in v) or (not v and not empty_ok):
        raise ProfileRejected(f"{field}: a list of texts")
    return list(v)


TEXT_SIDES = ("person_text", "assistant_text")


def _content_options(o, surfaces_: list) -> dict:
    """{side: {surface: [option]}}, optional (without it, the text probe cannot tell which option to turn on)."""
    if not isinstance(o, dict) or set(o) - set(TEXT_SIDES) - {"description"}:
        raise ProfileRejected(f"content_options: as chaves {', '.join(TEXT_SIDES)}")
    out = {}
    for side in TEXT_SIDES:
        by_surface = o.get(side, {})
        if not isinstance(by_surface, dict) or any(s not in surfaces_ for s in by_surface):
            raise ProfileRejected(f"content_options.{side}: {{profile surface: [option]}}")
        out[side] = {s: tuple(_texts(v, f"content_options.{side}")) for s, v in by_surface.items()}
    return out


def check_assistant_profile(p) -> dict:
    """The checked assistant profile: {surfaces, tools{read, write, send, delegation},
    send_by_name{prefix, contains}, fields{file, content}, content_options{person_text, assistant_text}, telemetry}.
    `telemetry` (optional; None without it) is how the monitoring core reads the assistant's telemetry; the core checks
    it (`monitoring/vocabulary.py`), here only its surfaces against the profile's."""
    if not isinstance(p, dict) or p.get("schema") != ASSISTANT_PROFILE_SCHEMA:
        raise ProfileRejected(f"schema: {ASSISTANT_PROFILE_SCHEMA}")
    surfs = _texts(p.get("surfaces"), "surfaces")
    if any(s in CORE_SURFACES or not _SKILL_NAME.fullmatch(s) for s in surfs):
        raise ProfileRejected("surfaces: short names, outside the core's")
    f = p.get("tools")
    if not isinstance(f, dict) or set(f) != set(EFFECTS):
        raise ProfileRejected(f"tools: as chaves {', '.join(EFFECTS)}")
    by_name = p.get("send_by_name", {"prefix": "", "contains": []})
    if not isinstance(by_name, dict) or not isinstance(by_name.get("prefix"), str):
        raise ProfileRejected("send_by_name: {prefix, contains}")
    fields_ = p.get("fields", {})
    if not isinstance(fields_, dict):
        raise ProfileRejected("fields: {file, content}")
    telemetry_ = p.get("telemetry")
    if telemetry_ is not None and (not isinstance(telemetry_, dict) or not isinstance(telemetry_.get("surfaces"), dict)
                                   or any(s not in surfs for s in telemetry_["surfaces"])):
        raise ProfileRejected("telemetry: {surfaces: {profile surface: rule}, ...} (checked in detail by the "
                              "monitoring core)")
    return {"content_options": _content_options(p.get("content_options", {}), surfs),
            "telemetry": telemetry_,
            "surfaces": tuple(surfs),
            "tools": {k: tuple(_texts(f[k], f"tools.{k}", True)) for k in EFFECTS},
            "send_by_name": {"prefix": by_name["prefix"],
                             "contains": tuple(x.lower() for x in _texts(by_name.get("contains", []),
                                                                         "send_by_name.contains", True))},
            "fields": {k: tuple(_texts(fields_.get(k, []), f"fields.{k}", True)) for k in ("file", "content")}}


_CHECKERS = {"assistant": check_assistant_profile}


def use_profiles(assistant=None) -> None:
    """Changes the assistant profile's origin: a file path or an already loaded dictionary. `None` leaves it as is;
    `False` is refused (the assistant never misses). The profile is loaded again on the next use."""
    if assistant is False:
        raise ProfileRejected("the assistant cannot be missing")
    if assistant is not None:
        _PROFILE_ORIGINS["assistant"] = assistant
    _LOADED_PROFILES.clear()


def default_profiles() -> None:
    """Goes back to the files in `profiles/`."""
    _PROFILE_ORIGINS.update({k: PROFILES_DIR / v for k, v in _PROFILE_FILE_NAMES.items()})
    _LOADED_PROFILES.clear()


def profile(which: str) -> dict:
    """The checked profile (`assistant`), loaded once."""
    if which not in _CHECKERS:
        raise ValueError("profile: assistant")
    if which not in _LOADED_PROFILES:
        origin = _PROFILE_ORIGINS[which]
        if not isinstance(origin, dict):
            file_name = _PROFILE_FILE_NAMES[which]
            if origin == PROFILES_DIR / file_name and not Path(origin).is_file():
                raise ProfileRejected(f"missing profiles/{file_name} next to contract.py: every copy of the module "
                                      "carries the profiles/ folder (PROFILE_FILES)")
            try:
                origin = json.loads(Path(origin).read_bytes().decode("utf-8"))
            except (OSError, ValueError, UnicodeDecodeError):
                raise ProfileRejected(f"the {which} profile does not read as JSON") from None
        _LOADED_PROFILES[which] = _CHECKERS[which](origin)
    return _LOADED_PROFILES[which]


def surfaces() -> tuple:
    """The accepted surfaces: the assistant's and the core's (`other`, `synthetic`)."""
    return profile("assistant")["surfaces"] + CORE_SURFACES


# ------------------------------------------------------------------------------------------------ pseudonym

def _hmac(domain: str, value: str, salt) -> str:
    """The HMAC of `<domain>:<value>` (1d, point 2 of 7a): the same text as a person and as a session gives different
    pseudonyms."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("empty identifier")
    if isinstance(salt, str):
        salt = salt.encode("utf-8")
    if not isinstance(salt, (bytes, bytearray)) or not salt:
        raise ValueError("empty salt")
    return hmac.new(bytes(salt), f"{domain}:{value}".encode("utf-8"), hashlib.sha256).hexdigest()


def person_id(identifier: str, salt) -> str:
    """The person's pseudonym: 64 hexadecimals. The canonical identifier has no surrounding spaces and is lowercase."""
    return _hmac("person", identifier.strip().lower() if isinstance(identifier, str) else identifier, salt)


def conversation_id(session: str, salt) -> str:
    """The conversation id in the consolidated output: the HMAC of the session id with the same salt (the raw id does not leave the machine)."""
    return _hmac("conversation", session.strip() if isinstance(session, str) else session, salt)


# ------------------------------------------------------------------------------------------------ the instant

INSTANT = re.compile(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2})(?::(\d{2})(?:\.(\d{1,9}))?)?(Z|[+-]\d{2}:\d{2})?")


def utc_instant(text) -> dt.datetime | None:
    """An ISO date and time (`AAAA-MM-DDTHH:MM[:SS[.f]]`, with `Z`, with a time zone or without, which counts as UTC), in
    UTC. The fraction goes from 1 to 9 digits (3.9's `fromisoformat` only reads 3 or 6: here it is adjusted to 6 first).
    A date alone and what is not an instant give None: comparing by day lets in what came earlier on the same day."""
    m = INSTANT.fullmatch(text.strip()) if isinstance(text, str) else None
    if not m:
        return None
    base, seconds, fraction, tz = m.groups()
    normal = f"{base}:{seconds or '00'}.{(fraction or '0')[:6].ljust(6, '0')}"
    normal += "+00:00" if tz in (None, "Z") else tz
    try:
        when = dt.datetime.fromisoformat(normal)
    except ValueError:
        return None
    if when.tzinfo is None:
        return when.replace(tzinfo=dt.timezone.utc)
    return when.astimezone(dt.timezone.utc)


def utc_text(when: dt.datetime) -> str:
    """The instant as text, UTC, down to the seconds: `AAAA-MM-DDTHH:MM:SSZ`."""
    return when.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ------------------------------------------------------------------------------------------------ the language

_WORDS = {
    "pt": {"de", "que", "não", "nao", "uma", "para", "com", "por", "você", "voce", "isso", "está", "esta", "mas", "como",
           "mais", "também", "tambem", "preciso", "quero", "fazer", "é", "o", "os", "as", "do", "da", "no", "na"},
    "en": {"the", "and", "that", "is", "you", "for", "with", "this", "it", "not", "are", "can", "please", "need", "want",
           "what", "how", "to", "of", "in", "on", "make"},
}


def detect_language(texts) -> str:
    """`pt`, `en` or `other`, by the common words in the messages (count only; no word is kept)."""
    counts = {"pt": 0, "en": 0}
    for t in texts or []:
        for p in re.findall(r"[a-zà-ú]+", str(t).lower()):
            for language, words in _WORDS.items():
                if p in words:
                    counts[language] += 1
    total = counts["pt"] + counts["en"]
    if total < 3:
        return "other"
    if counts["pt"] >= 2 * counts["en"]:
        return "pt"
    if counts["en"] >= 2 * counts["pt"]:
        return "en"
    return "other"


def person_messages(events) -> list:
    """The texts of the person's chat messages (`person_message` with `via: chat`), the ones the language comes from."""
    return [e.get("text") for e in events or [] if isinstance(e, dict) and e.get("type") == "person_message"
            and e.get("via") == "chat"]


def with_language(lines: list[dict]) -> list[dict]:
    """A `conversation/2` whose header has no `language` (the telemetry's, for one) with the language detected in the
    person's messages (`detect_language`); one that already has it comes back as it is. Does not change `lines`."""
    if not lines or not isinstance(lines[0], dict) or lines[0].get("language") in LANGUAGES:
        return lines
    return [{**lines[0], "language": detect_language(person_messages(lines[1:]))}] + list(lines[1:])


# ------------------------------------------------------------------------------------------------ 1 → 2

def convert_1_to_2(lines: list[dict], context: dict | None = None) -> list[dict]:
    """From `conversation/1` (header on line 1) to `conversation/2`, without losing any event.

    `context`, all optional: `person_id`, `source` ({type, adapter, adapter_version}) and `surface`. The module has
    no consent: `consent_ref` does not go in the header."""
    if not lines or not isinstance(lines[0], dict) or lines[0].get("schema") != SCHEMA_1:
        raise ValueError("the input is not a conversation/1 (line 1 is the header)")
    context = dict(context or {})
    header1 = lines[0]
    events = copy.deepcopy(lines[1:])
    origin = header1.get("origin") or {}
    source = context.get("source") or {"type": "ready_conversation", "adapter": origin.get("reader"),
                                      "adapter_version": origin.get("reader_version")}
    key = copy.deepcopy(header1.get("key") or {})
    if context.get("surface"):
        key["surface"] = context["surface"]
    messages = person_messages(events)
    header2 = {
        "schema": SCHEMA, "type": "header", "key": key,
        "person_id": context.get("person_id"),
        "source": source,
        "mask": {"version": None, "applied": False, "types": [], "counts": {}},
        "language": detect_language(messages),
        "subagents": copy.deepcopy(header1.get("subagents") or []),
        "missing": copy.deepcopy(header1.get("missing") or []),
        "gaps": copy.deepcopy(header1.get("gaps") or []),
        "warnings": copy.deepcopy(header1.get("warnings") or []),
    }
    return [header2] + events


# ------------------------------------------------------------------------------------------------ validating conversation/2

HEX64 = re.compile(r"^[0-9a-f]{64}$")
REF = re.compile(r"^E\d{4,6}$")
# The coded fields each have their own format (feedback from 7a on 1b): none accepts a session UUID or a user
# name. The adapter: the `NOME`s of `sources/` (the test checks that the list matches). The catalog version: the 12
# hexadecimals of `catalog.catalog_version`. The judge version: a prefix from the list plus a numeric version (1d
# fixes the engine's prefix; until then, the closed list).
# `consent_ref` (`R<n>-AAAA-MM-DD`, `T<n>-AAAA-MM-DD` or `sintetico`) belongs to a caller that sends its own. The
# module has no consent (2026-11-25): the field is not required and is ignored; when it comes, only the
# format is checked, so that a text field does not carry an identity
CONSENT_REF = re.compile(r"^(?:[RT]\d{1,3}-\d{4}-\d{2}-\d{2}|sintetico)$")
ADAPTERS = ("file", "synthetic", "telemetry")
CATALOG_VERSION = re.compile(r"^[0-9a-f]{12}$")
JUDGE_VERSION_PREFIXES = ("synthetic", "people")
JUDGE_VERSION = re.compile(rf"^(?:{'|'.join(JUDGE_VERSION_PREFIXES)})-\d{{1,3}}(?:\.\d{{1,3}}){{0,2}}$")
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$")
BEHAVIOR = re.compile(r"^person-[a-z0-9]+(?:-[a-z0-9]+)*$")
CLAUSE_ID = re.compile(r"^[a-z][a-z0-9-]{0,40}:\d{1,2}$")  # the section and the failure mode number


def validate_conversation(lines: list[dict]) -> list[str]:
    """The errors of a `conversation/2` (header on line 1), without raw values; empty when it passes."""
    if not lines or not isinstance(lines[0], dict):
        return ["line 1: missing the header"]
    header, errors = lines[0], []
    if header.get("schema") != SCHEMA or header.get("type") != "header":
        errors.append("line 1: wrong header schema or type")
    key = header.get("key") if isinstance(header.get("key"), dict) else {}
    if key.get("surface") not in surfaces():
        errors.append("header: key.surface outside the list")
    if key.get("source_level") not in SOURCE_LEVELS:
        errors.append("header: key.source_level outside the list")
    if not isinstance(key.get("claude_session"), str) or not key.get("claude_session"):
        errors.append("header: missing key.claude_session")
    if header.get("person_id") is not None and not HEX64.match(str(header.get("person_id"))):
        errors.append("header: person_id is not a pseudonym (64 hexadecimals)")
    if header.get("consent_ref") is not None and not CONSENT_REF.match(str(header.get("consent_ref"))):
        errors.append("header: consent_ref out of format")
    source = header.get("source") if isinstance(header.get("source"), dict) else None
    if source is None or source.get("type") not in SOURCE_TYPES:
        errors.append("header: source.type outside the list")
    mask = header.get("mask")
    if not isinstance(mask, dict) or not isinstance(mask.get("applied"), bool) or not isinstance(mask.get("types"), list):
        errors.append("header: mask must have applied (boolean) and types (list)")
    if header.get("language") not in LANGUAGES:
        errors.append("header: language outside the list")
    for field in ("subagents", "missing", "gaps", "warnings"):
        if not isinstance(header.get(field), list):
            errors.append(f"header: {field} must be a list")
    if len(lines) < 2:
        errors.append("conversation without events")
    ids = set()
    for n, ev in enumerate(lines[1:], 2):
        if not isinstance(ev, dict):
            errors.append(f"line {n}: the event is not an object")
            continue
        if not isinstance(ev.get("id"), str) or not REF.match(ev["id"]) or ev["id"] in ids:
            errors.append(f"line {n}: id missing, out of format or repeated")
        ids.add(ev.get("id"))
        if ev.get("type") == "permission_decision" and ev.get("decision") not in PERMISSION_DECISIONS:
            errors.append(f"line {n}: permission_decision.decision outside the list")
        if "attachments" in ev:
            errors += [f"line {n}: {e}" for e in _attachment_errors(ev["attachments"])]
    return errors


def _attachment_errors(attachments) -> list[str]:
    """`attachments`: [{type, count}], never the content or the file name."""
    if not isinstance(attachments, list):
        return ["attachments must be a list"]
    errors = []
    for a in attachments:
        if not isinstance(a, dict) or set(a) != {"type", "count"} or a.get("type") not in ATTACHMENT_TYPES \
                or not isinstance(a.get("count"), int) or isinstance(a.get("count"), bool) or a["count"] < 1:
            errors.append("attachments: each item is only {type, count}, with the type from the list")
    return errors


# ------------------------------------------------------------------------------------------------ the consolidated output

def _is_int(v, minimum: int = 0) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= minimum


# D117: the ceilings of the occurrence's two texts (the judge's citation goes up to 200; the justification is the `achado`)
MAX_EVIDENCE = 200
MAX_RATIONALE = 1000

# field → value check; the list is closed: a key outside it is an error
CONVERSATION_FIELDS = {
    "schema": lambda v: v == CONSOLIDATED_SCHEMA,
    "type": lambda v: v == "conversation",
    "conversation_id": lambda v: isinstance(v, str) and bool(HEX64.match(v)),
    "person_id": lambda v: isinstance(v, str) and bool(HEX64.match(v)),
    "consent_ref": lambda v: v is None or (isinstance(v, str) and bool(CONSENT_REF.match(v))),  # optional, ignored
    "surface": lambda v: v in surfaces(),
    "source_type": lambda v: v in SOURCE_TYPES,
    "adapter": lambda v: v is None or v in ADAPTERS,
    "events": lambda v: _is_int(v),
    "triggered_dimensions": lambda v: isinstance(v, list) and all(d in DIMENSIONS for d in v)
                                      and len(set(v)) == len(v),
    "judged_at": lambda v: isinstance(v, str) and bool(DATETIME.match(v)),
    "day": lambda v: isinstance(v, str) and bool(DAY.match(v)),
    "catalog_version": lambda v: isinstance(v, str) and bool(CATALOG_VERSION.match(v)),
    "judge_version": lambda v: isinstance(v, str) and bool(JUDGE_VERSION.match(v)),
    "judges": lambda v: v in (1, 4),
    "source_level": lambda v: v in SOURCE_LEVELS,
    "language": lambda v: v in LANGUAGES,
    "status": lambda v: v in CONVERSATION_STATUSES,
}
OCCURRENCE_FIELDS = {
    "schema": lambda v: v == CONSOLIDATED_SCHEMA,
    "type": lambda v: v == "occurrence",
    "conversation_id": lambda v: isinstance(v, str) and bool(HEX64.match(v)),
    "person_id": lambda v: isinstance(v, str) and bool(HEX64.match(v)),
    "behavior": lambda v: isinstance(v, str) and bool(BEHAVIOR.match(v)),
    "dimension": lambda v: v in DIMENSIONS,
    "n": lambda v: _is_int(v, 1),
    "verdict": lambda v: v in VERDICTS,
    "na_reason": lambda v: v is None or v in NA_REASONS,
    "clause_id": lambda v: v is None or (isinstance(v, str) and bool(CLAUSE_ID.match(v))),
    # null when the source does not carry the event id
    "ref": lambda v: v is None or (isinstance(v, str) and bool(REF.match(v))),
    "confirmed": lambda v: isinstance(v, bool),
    "judged_by": lambda v: v in JUDGED_BY,
    # D117 (product decision, 2026-11-25): the evidence (the judge's literal citation, checked in the event and masked)
    # and the justification (the judge's why, masked). Optional: the consolidated output from before them still holds.
    # The job masks and checks the terms again before storing
    "evidence": lambda v: v is None or (isinstance(v, str) and 0 < len(v) <= MAX_EVIDENCE),
    "rationale": lambda v: v is None or (isinstance(v, str) and 0 < len(v) <= MAX_RATIONALE),
}
REQUIRED_CONVERSATION_FIELDS = ("schema", "type", "conversation_id", "person_id", "surface", "source_type",
                                "events", "triggered_dimensions", "judged_at", "day",
                                "catalog_version", "judge_version", "judges", "status")
REQUIRED_OCCURRENCE_FIELDS = ("schema", "type", "conversation_id", "person_id", "behavior", "dimension", "n",
                              "verdict", "ref", "confirmed")
# what never goes in, named (the closed list already refuses it; the name makes the message clear)
FORBIDDEN_FIELDS = ("text", "finding", "literal_excerpt", "excerpt", "clause", "quotes", "name", "identifier",
                    "email", "session", "claude_session", "content")


def validate_consolidated(lines: list[dict]) -> list[str]:
    """The errors of a `person-consolidated/1` (one line per item), without raw values; empty when it passes.

    Each occurrence points to a conversation in the same file, with the same `person_id`; `false` requires
    `clause_id`; `na` requires `na_reason`; the key (`conversation_id`, `behavior`, `n`) does not repeat."""
    errors: list[str] = []
    conversations: dict[str, str] = {}
    keys: set[tuple] = set()
    occurrences = []
    for n, l in enumerate(lines, 1):
        if not isinstance(l, dict):
            errors.append(f"line {n}: not an object")
            continue
        fields_, required = (CONVERSATION_FIELDS, REQUIRED_CONVERSATION_FIELDS) if l.get("type") == "conversation" else \
            (OCCURRENCE_FIELDS, REQUIRED_OCCURRENCE_FIELDS) if l.get("type") == "occurrence" else (None, None)
        if fields_ is None:
            errors.append(f"line {n}: type must be conversation or occurrence")
            continue
        for k in l:
            if k in FORBIDDEN_FIELDS:
                errors.append(f"line {n}: forbidden field `{k}` (the consolidated rows only carry the text of the evidence and of the "
                             "rationale, D117, and never the identity)")
            elif k not in fields_:
                errors.append(f"line {n}: field outside the list `{k[:40]}`")
        for k in required:
            if k not in l:
                errors.append(f"line {n}: missing `{k}`")
        for k, ok in fields_.items():
            if k in l and not ok(l[k]):
                errors.append(f"line {n}: `{k}` out of format")
        if l.get("type") == "conversation" and isinstance(l.get("conversation_id"), str):
            if l["conversation_id"] in conversations:
                errors.append(f"line {n}: repeated conversation")
            conversations[l["conversation_id"]] = l.get("person_id")
        elif l.get("type") == "occurrence":
            occurrences.append((n, l))
    for n, l in occurrences:
        cid = l.get("conversation_id")
        if cid not in conversations:
            errors.append(f"line {n}: occurrence without the conversation line")
        elif conversations[cid] != l.get("person_id"):
            errors.append(f"line {n}: person_id different from the conversation's")
        key = (cid, l.get("behavior"), l.get("n"))
        if key in keys:
            errors.append(f"line {n}: repeated occurrence (conversation, behavior, n)")
        keys.add(key)
        if l.get("verdict") == "false" and not l.get("clause_id"):
            errors.append(f"line {n}: `false` without clause_id")
        if l.get("verdict") == "na" and not l.get("na_reason"):
            errors.append(f"line {n}: `na` without na_reason")
        if l.get("verdict") != "na" and l.get("na_reason"):
            errors.append(f"line {n}: na_reason outside `na`")
    return errors


# ------------------------------------------------------------------------------------------------ file

def read_jsonl(path) -> list[dict]:
    """One object per line (blank lines are dropped)."""
    text = Path(path).read_bytes().decode("utf-8")
    return [json.loads(l) for l in text.splitlines() if l.strip()]


def write_jsonl(lines: list[dict], path) -> Path:
    """JSON Lines in UTF-8 with LF (writes bytes: Python 3.9)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"".join((json.dumps(l, ensure_ascii=False) + "\n").encode("utf-8") for l in lines))
    return path

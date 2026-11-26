"""The contracts of the people enablement module (M26, front 1b; D81, D84, D98). The detail is in `FORMAT.md`.

  - `conversation/2`: the superset of `conversation/1`, with the identity as a pseudonym, the BEP context, the stage in each
    event, the mask and the language. The `1 → 2` converter does not lose any event.
  - `person-consolidated/1`: what the job loads. Only numbers, codes and pseudonyms: the validator refuses every key
    outside the list and every value outside the format, so that no conversation text gets in through an allowed field.
  - the pseudonym: the HMAC-SHA256 of the canonical identifier with the salt. The core computes it, never the adapter.

No error message carries a raw value (only the field name and the line). It is one of the six pieces the package
carries (D76): it only imports the standard library.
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
ASSISTANT = "assistente"  # the main agent in `conversation/2`
CONDUCTOR = "condutor"  # the main agent in `conversation/1`

CORE_SURFACES = ("outra", "sintetico")  # the assistant's come from the profile (`surfaces()`)
SOURCE_TYPES = ("telemetria", "conversa_pronta", "vereditos_prontos", "sintetico")
BEP_CONTEXTS = ("sim", "nao", "desconhecido")
LANGUAGES = ("pt", "en", "outro")
SOURCE_LEVELS = ("N0", "N1", "N2", "N3")
DIMENSIONS = ("delegar", "descrever", "verificar", "responder")
VERDICTS = ("true", "false", "na")
NA_REASONS = ("escopo", "sem_gatilho", "lacuna", "nao_julgavel", "desacordo")  # desacordo: the second reading disagrees
CONVERSATION_STATUSES = ("julgada", "nao_confiavel", "erro")
PERMISSION_DECISIONS = ("aceitou", "recusou", "automatica")
ATTACHMENT_TYPES = ("documento", "imagem", "planilha", "outro")

# ------------------------------------------------------------------------------------------------ the profiles
#
# Phase 3 of the framework: no tool, product surface or plugin name in the core. They come from two files
# (format in `FORMAT.md`, "Os perfis"), read the first time they are used:
#   - the assistant's (`assistant-profile/1`): its surfaces and the effect of each tool, by name;
#   - the consumer's (`consumer-profile/1`): the plugin that guides in stages (D84): the skills' prefix, the stage of
#     each one, the one that resets the stage and the agent that judges in session mode. Without a consumer, no stage.
# Whoever reads them uses `profile("assistant")`, `profile("consumer")`, `surfaces()`, `consumer_prefix()` and
# `consumer_command()`.

PROFILES_DIR = Path(__file__).resolve().parent / "profiles"
# What goes along with `contract.py` in every copy (the consumer plugin's package too): without a built-in default, on
# purpose (the names would come back to the core); the absence fails loudly, naming the file (phase 3 critique)
PROFILE_FILES = ("profiles/assistant.json", "profiles/consumer.json")
ASSISTANT_PROFILE_SCHEMA = "assistant-profile/1"
CONSUMER_PROFILE_SCHEMA = "consumer-profile/1"
EFFECTS = ("leitura", "gravacao", "envio", "delegacao")
_PROFILE_FILE_NAMES = {"assistant": "assistant.json", "consumer": "consumer.json"}
_PROFILE_ORIGINS: dict = {k: PROFILES_DIR / v for k, v in _PROFILE_FILE_NAMES.items()}
_LOADED_PROFILES: dict = {}
_SKILL_NAME = re.compile(r"[a-z][a-z0-9-]*")
_PREFIX = re.compile(r"[a-z][a-z0-9-]*:")


class ProfileRejected(ValueError):
    """The assistant's or the consumer's profile out of format. The message names the field, never the value."""


def _texts(v, field: str, empty_ok: bool = False) -> list:
    if not isinstance(v, list) or not all(isinstance(x, str) and x for x in v) or (not v and not empty_ok):
        raise ProfileRejected(f"{field}: uma lista de textos")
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
            raise ProfileRejected(f"content_options.{side}: {{superfície do perfil: [opção]}}")
        out[side] = {s: tuple(_texts(v, f"content_options.{side}")) for s, v in by_surface.items()}
    return out


def check_assistant_profile(p) -> dict:
    """The checked assistant profile: {surfaces, tools{leitura, gravacao, envio, delegacao},
    send_by_name{prefix, contains}, fields{file, content}, content_options{person_text, assistant_text}}."""
    if not isinstance(p, dict) or p.get("schema") != ASSISTANT_PROFILE_SCHEMA:
        raise ProfileRejected(f"schema: {ASSISTANT_PROFILE_SCHEMA}")
    surfs = _texts(p.get("surfaces"), "surfaces")
    if any(s in CORE_SURFACES or not _SKILL_NAME.fullmatch(s) for s in surfs):
        raise ProfileRejected("surfaces: nomes curtos, fora das do núcleo")
    f = p.get("tools")
    if not isinstance(f, dict) or set(f) != set(EFFECTS):
        raise ProfileRejected(f"tools: as chaves {', '.join(EFFECTS)}")
    by_name = p.get("send_by_name", {"prefix": "", "contains": []})
    if not isinstance(by_name, dict) or not isinstance(by_name.get("prefix"), str):
        raise ProfileRejected("send_by_name: {prefix, contains}")
    fields_ = p.get("fields", {})
    if not isinstance(fields_, dict):
        raise ProfileRejected("fields: {file, content}")
    return {"content_options": _content_options(p.get("content_options", {}), surfs),
            "surfaces": tuple(surfs),
            "tools": {k: tuple(_texts(f[k], f"tools.{k}", True)) for k in EFFECTS},
            "send_by_name": {"prefix": by_name["prefix"],
                             "contains": tuple(x.lower() for x in _texts(by_name.get("contains", []),
                                                                         "send_by_name.contains", True))},
            "fields": {k: tuple(_texts(fields_.get(k, []), f"fields.{k}", True)) for k in ("file", "content")}}


def check_consumer_profile(p) -> dict:
    """The checked consumer profile: {prefix, steps, resume_skill, judge_agent}."""
    if not isinstance(p, dict) or p.get("schema") != CONSUMER_PROFILE_SCHEMA:
        raise ProfileRejected(f"schema: {CONSUMER_PROFILE_SCHEMA}")
    if not isinstance(p.get("prefix"), str) or not _PREFIX.fullmatch(p["prefix"]):
        raise ProfileRejected("prefix: o nome do plugin e dois-pontos")
    steps = p.get("steps")
    if not isinstance(steps, dict) or not steps or not all(
            isinstance(k, str) and _SKILL_NAME.fullmatch(k) and isinstance(v, int) and not isinstance(v, bool)
            and 1 <= v <= 6 for k, v in steps.items()):
        raise ProfileRejected("steps: {skill: etapa de 1 a 6}")
    resume = p.get("resume_skill")
    if resume is not None and (not isinstance(resume, str) or not _SKILL_NAME.fullmatch(resume)
                               or resume in steps):
        raise ProfileRejected("resume_skill: o nome de uma skill fora das etapas, ou nulo")
    judge = p.get("judge_agent")
    if judge is not None and not (isinstance(judge, str) and judge.strip()):
        raise ProfileRejected("judge_agent: um texto, ou nulo")
    return {"prefix": p["prefix"], "steps": dict(steps), "resume_skill": resume, "judge_agent": judge}


_CHECKERS = {"assistant": check_assistant_profile, "consumer": check_consumer_profile}


def use_profiles(assistant=None, consumer=None) -> None:
    """Changes the profiles' origin: a file path, an already loaded dictionary or, for the consumer, `False` (no
    consumer). `None` leaves it as is. The profiles are loaded again on the next use."""
    for which, origin in (("assistant", assistant), ("consumer", consumer)):
        if origin is None:
            continue
        if origin is False and which == "assistant":
            raise ProfileRejected("o assistente não pode faltar")
        _PROFILE_ORIGINS[which] = origin
    _LOADED_PROFILES.clear()


def default_profiles() -> None:
    """Goes back to the two files in `profiles/`."""
    _PROFILE_ORIGINS.update({k: PROFILES_DIR / v for k, v in _PROFILE_FILE_NAMES.items()})
    _LOADED_PROFILES.clear()


def profile(which: str) -> dict | None:
    """The checked profile (`assistant` or `consumer`), loaded once. The consumer may be None (no consumer)."""
    if which not in _CHECKERS:
        raise ValueError("profile: assistant ou consumer")
    if which not in _LOADED_PROFILES:
        origin = _PROFILE_ORIGINS[which]
        if origin is False:
            _LOADED_PROFILES[which] = None
        else:
            if not isinstance(origin, dict):
                file_name = _PROFILE_FILE_NAMES[which]
                if origin == PROFILES_DIR / file_name and not Path(origin).is_file():
                    raise ProfileRejected(f"falta profiles/{file_name} ao lado do contract.py: toda cópia do módulo "
                                          "leva a pasta profiles/ (PROFILE_FILES)")
                try:
                    origin = json.loads(Path(origin).read_bytes().decode("utf-8"))
                except (OSError, ValueError, UnicodeDecodeError):
                    raise ProfileRejected(f"o perfil do {which} não se lê como JSON") from None
            _LOADED_PROFILES[which] = _CHECKERS[which](origin)
    return _LOADED_PROFILES[which]


def surfaces() -> tuple:
    """The accepted surfaces: the assistant's and the core's (`outra`, `sintetico`)."""
    return profile("assistant")["surfaces"] + CORE_SURFACES


def _consumer() -> dict:
    return profile("consumer") or {"prefix": None, "steps": {}, "resume_skill": None, "judge_agent": None}


def consumer_prefix() -> str | None:
    """The prefix of the consumer plugin's skills (`<plugin>:`), or None without a consumer."""
    return _consumer()["prefix"]


def consumer_command():
    """The typed command `/<plugin>:<skill>`, as a pattern (group 1 is the skill), or None without a consumer."""
    prefix = _consumer()["prefix"]
    return re.compile(r"^\s*/" + re.escape(prefix) + r"([a-z][a-z0-9-]*)\b") if prefix else None


# ------------------------------------------------------------------------------------------------ pseudonym

def _hmac(domain: str, value: str, salt) -> str:
    """The HMAC of `<dominio>:<valor>` (1d, point 2 of 7a): the same text as a person and as a session gives different
    pseudonyms."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("identificador vazio")
    if isinstance(salt, str):
        salt = salt.encode("utf-8")
    if not isinstance(salt, (bytes, bytearray)) or not salt:
        raise ValueError("sal vazio")
    return hmac.new(bytes(salt), f"{domain}:{value}".encode("utf-8"), hashlib.sha256).hexdigest()


def person_id(identifier: str, salt) -> str:
    """The person's pseudonym: 64 hexadecimals. The canonical identifier has no surrounding spaces and is lowercase."""
    return _hmac("pessoa", identifier.strip().lower() if isinstance(identifier, str) else identifier, salt)


def conversation_id(session: str, salt) -> str:
    """The conversation id in the consolidated output: the HMAC of the session id with the same salt (the raw id does not leave the machine)."""
    return _hmac("conversa", session.strip() if isinstance(session, str) else session, salt)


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


# ------------------------------------------------------------------------------------------------ the stage (D84)

def skill_step(name) -> int | str | None:
    """The stage of a consumer skill by name (`<plugin>:planejar` or `planejar`): 1 to 6, the name of the skill that
    resets (`"retomar"` in the BEP), or None (another skill, another prefix, no consumer)."""
    c = _consumer()
    if not isinstance(name, str) or not c["prefix"]:
        return None
    n = name.strip()
    if ":" in n:
        if not n.startswith(c["prefix"]):
            return None
        n = n[len(c["prefix"]):]
    n = n.split()[0] if n.split() else ""
    if c["resume_skill"] and n == c["resume_skill"]:
        return c["resume_skill"]
    return c["steps"].get(n)


def _step_call(ev: dict, command=None):
    """The stage an event calls (1 to 6, the skill that resets) or None. Counts the main assistant's skill and the
    `/<plugin>:<skill>` command typed by the person (in Code, the typed command does not generate a `skill` event)."""
    if ev.get("type") == "skill" and not ev.get("agent_id"):
        return skill_step(ev.get("name"))
    if ev.get("type") == "mensagem_pessoa" and ev.get("via") == "chat" and not ev.get("agent_id"):
        command = command or consumer_command()
        m = command.match(str(ev.get("text") or "")) if command else None
        if m:
            return skill_step(m.group(1))
    return None


def mark_steps(events: list[dict], bep: str) -> None:
    """Stores `etapa` in each event (in place): that of the last stage skill called up to it, including that of the
    calling event itself; `retomar` resets; without the BEP (`bep` other than `sim`), none."""
    current = None
    resume, command = _consumer()["resume_skill"], consumer_command()
    for ev in events:
        if bep == "sim":
            call = _step_call(ev, command)
            if call is not None and call == resume:
                current = None
            elif call is not None:
                current = call
        ev["step"] = current if bep == "sim" else None


# ------------------------------------------------------------------------------------------------ the language

_WORDS = {
    "pt": {"de", "que", "não", "nao", "uma", "para", "com", "por", "você", "voce", "isso", "está", "esta", "mas", "como",
           "mais", "também", "tambem", "preciso", "quero", "fazer", "é", "o", "os", "as", "do", "da", "no", "na"},
    "en": {"the", "and", "that", "is", "you", "for", "with", "this", "it", "not", "are", "can", "please", "need", "want",
           "what", "how", "to", "of", "in", "on", "make"},
}


def detect_language(texts) -> str:
    """`pt`, `en` or `outro`, by the common words in the messages (count only; no word is kept)."""
    counts = {"pt": 0, "en": 0}
    for t in texts or []:
        for p in re.findall(r"[a-zà-ú]+", str(t).lower()):
            for language, words in _WORDS.items():
                if p in words:
                    counts[language] += 1
    total = counts["pt"] + counts["en"]
    if total < 3:
        return "outro"
    if counts["pt"] >= 2 * counts["en"]:
        return "pt"
    if counts["en"] >= 2 * counts["pt"]:
        return "en"
    return "outro"


# ------------------------------------------------------------------------------------------------ 1 → 2

def convert_1_to_2(lines: list[dict], context: dict) -> list[dict]:
    """From `conversation/1` (header on line 1) to `conversation/2`, without losing any event.

    `context`: `bep` (`sim`, `nao`, `desconhecido`; default `sim`, the annotator's conversation) and `rung` (int or
    None); optional: `person_id`, `source` ({type, adapter, adapter_version}) and `surface`. The module has no
    consent: `consent_ref` does not go in the header."""
    if not lines or not isinstance(lines[0], dict) or lines[0].get("schema") != SCHEMA_1:
        raise ValueError("a entrada não é um conversation/1 (a linha 1 é o cabeçalho)")
    context = dict(context or {})
    bep = context.get("bep", "sim")
    if bep not in BEP_CONTEXTS:
        raise ValueError("contexto.bep fora da lista")
    rung = context.get("rung")
    if rung is not None and (isinstance(rung, bool) or not isinstance(rung, int)):
        raise ValueError("contexto.degrau deve ser inteiro ou nulo")
    header1 = lines[0]
    events = copy.deepcopy(lines[1:])
    for ev in events:
        if ev.get("agent") == CONDUCTOR:
            ev["agent"] = ASSISTANT
    mark_steps(events, bep)
    origin = header1.get("origin") or {}
    source = context.get("source") or {"type": "conversa_pronta", "adapter": origin.get("reader"),
                                      "adapter_version": origin.get("reader_version")}
    key = copy.deepcopy(header1.get("key") or {})
    if context.get("surface"):
        key["surface"] = context["surface"]
    messages = [e.get("text") for e in events if e.get("type") == "mensagem_pessoa" and e.get("via") == "chat"]
    header2 = {
        "schema": SCHEMA, "type": "cabecalho", "key": key,
        "person_id": context.get("person_id"),
        "source": source, "context": {"bep": bep, "rung": rung},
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
# `aceite_ref` (`R<n>-AAAA-MM-DD`, `T<n>-AAAA-MM-DD` or `sintetico`) belongs to the consumer plugin (the BEP sends its
# own). The module has no consent (2026-11-25): the field is not required and is ignored; when it comes, only the
# format is checked, so that a text field does not carry an identity
CONSENT_REF = re.compile(r"^(?:[RT]\d{1,3}-\d{4}-\d{2}-\d{2}|sintetico)$")
ADAPTERS = ("arquivo", "sintetico", "telemetria")
CATALOG_VERSION = re.compile(r"^[0-9a-f]{12}$")
JUDGE_VERSION_PREFIXES = ("sintetico", "pessoas")
JUDGE_VERSION = re.compile(rf"^(?:{'|'.join(JUDGE_VERSION_PREFIXES)})-\d{{1,3}}(?:\.\d{{1,3}}){{0,2}}$")
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$")
BEHAVIOR = re.compile(r"^pessoa-[a-z0-9]+(?:-[a-z0-9]+)*$")
CLAUSE_ID = re.compile(r"^[a-z][a-z0-9-]{0,40}:\d{1,2}$")  # the section and the failure mode number


def _step_ok(v) -> bool:
    return v is None or (isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 6)


def validate_conversation(lines: list[dict]) -> list[str]:
    """The errors of a `conversation/2` (header on line 1), without raw values; empty when it passes."""
    if not lines or not isinstance(lines[0], dict):
        return ["linha 1: falta o cabeçalho"]
    header, errors = lines[0], []
    if header.get("schema") != SCHEMA or header.get("type") != "cabecalho":
        errors.append("linha 1: esquema ou tipo do cabeçalho errado")
    key = header.get("key") if isinstance(header.get("key"), dict) else {}
    if key.get("surface") not in surfaces():
        errors.append("cabeçalho: chave.superficie fora da lista")
    if key.get("source_level") not in SOURCE_LEVELS:
        errors.append("cabeçalho: chave.nivel_fonte fora da lista")
    if not isinstance(key.get("claude_session"), str) or not key.get("claude_session"):
        errors.append("cabeçalho: falta chave.sessao_claude")
    if header.get("person_id") is not None and not HEX64.match(str(header.get("person_id"))):
        errors.append("cabeçalho: pessoa_id não é um pseudônimo (64 hexadecimais)")
    if header.get("consent_ref") is not None and not CONSENT_REF.match(str(header.get("consent_ref"))):
        errors.append("cabeçalho: aceite_ref fora do formato")
    source = header.get("source") if isinstance(header.get("source"), dict) else None
    if source is None or source.get("type") not in SOURCE_TYPES:
        errors.append("cabeçalho: fonte.tipo fora da lista")
    ctx = header.get("context") if isinstance(header.get("context"), dict) else None
    if ctx is None or set(ctx) != {"bep", "rung"}:
        errors.append("cabeçalho: context deve ter só bep e rung (a etapa vai em cada evento)")
    else:
        if ctx.get("bep") not in BEP_CONTEXTS:
            errors.append("cabeçalho: contexto.bep fora da lista")
        if ctx.get("rung") is not None and (isinstance(ctx["rung"], bool) or not isinstance(ctx["rung"], int)):
            errors.append("cabeçalho: contexto.degrau deve ser inteiro ou nulo")
    mask = header.get("mask")
    if not isinstance(mask, dict) or not isinstance(mask.get("applied"), bool) or not isinstance(mask.get("types"), list):
        errors.append("cabeçalho: mascara deve ter aplicada (lógico) e tipos (lista)")
    if header.get("language") not in LANGUAGES:
        errors.append("cabeçalho: idioma fora da lista")
    for field in ("subagents", "missing", "gaps", "warnings"):
        if not isinstance(header.get(field), list):
            errors.append(f"cabeçalho: {field} deve ser lista")
    if len(lines) < 2:
        errors.append("conversa sem evento")
    ids = set()
    bep = ctx.get("bep") if isinstance(ctx, dict) else None
    for n, ev in enumerate(lines[1:], 2):
        if not isinstance(ev, dict):
            errors.append(f"linha {n}: o evento não é um objeto")
            continue
        if not isinstance(ev.get("id"), str) or not REF.match(ev["id"]) or ev["id"] in ids:
            errors.append(f"linha {n}: id ausente, fora do formato ou repetido")
        ids.add(ev.get("id"))
        if ev.get("agent") == CONDUCTOR:
            errors.append(f"linha {n}: agente `condutor` no conversation/2 (é `assistente`)")
        if "step" not in ev or not _step_ok(ev.get("step")):
            errors.append(f"linha {n}: etapa ausente ou fora de 1 a 6")
        elif bep != "sim" and ev.get("step") is not None:
            errors.append(f"linha {n}: etapa sem o BEP")
        if ev.get("type") == "decisao_permissao" and ev.get("decision") not in PERMISSION_DECISIONS:
            errors.append(f"linha {n}: decisao_permissao.decisao fora da lista")
        if "attachments" in ev:
            errors += [f"linha {n}: {e}" for e in _attachment_errors(ev["attachments"])]
    return errors


def _attachment_errors(attachments) -> list[str]:
    """`attachments`: [{type, count}], never the content or the file name."""
    if not isinstance(attachments, list):
        return ["anexos deve ser lista"]
    errors = []
    for a in attachments:
        if not isinstance(a, dict) or set(a) != {"type", "count"} or a.get("type") not in ATTACHMENT_TYPES \
                or not isinstance(a.get("count"), int) or isinstance(a.get("count"), bool) or a["count"] < 1:
            errors.append("anexos: cada item é só {tipo, quantos}, com o tipo da lista")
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
    "type": lambda v: v == "conversa",
    "conversation_id": lambda v: isinstance(v, str) and bool(HEX64.match(v)),
    "person_id": lambda v: isinstance(v, str) and bool(HEX64.match(v)),
    "consent_ref": lambda v: v is None or (isinstance(v, str) and bool(CONSENT_REF.match(v))),  # optional, ignored
    "surface": lambda v: v in surfaces(),
    "source_type": lambda v: v in SOURCE_TYPES,
    "adapter": lambda v: v is None or v in ADAPTERS,
    "bep_context": lambda v: v in BEP_CONTEXTS,
    "rung": lambda v: v is None or _is_int(v, 1),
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
    "type": lambda v: v == "ocorrencia",
    "conversation_id": lambda v: isinstance(v, str) and bool(HEX64.match(v)),
    "person_id": lambda v: isinstance(v, str) and bool(HEX64.match(v)),
    "behavior": lambda v: isinstance(v, str) and bool(BEHAVIOR.match(v)),
    "dimension": lambda v: v in DIMENSIONS,
    "n": lambda v: _is_int(v, 1),
    "verdict": lambda v: v in VERDICTS,
    "na_reason": lambda v: v is None or v in NA_REASONS,
    "clause_id": lambda v: v is None or (isinstance(v, str) and bool(CLAUSE_ID.match(v))),
    # D115: null in the practice that goes up through the registry (`pratica-registro/1` does not carry the event id)
    "ref": lambda v: v is None or (isinstance(v, str) and bool(REF.match(v))),
    "step": _step_ok,
    "guided": lambda v: isinstance(v, bool),
    "confirmed": lambda v: isinstance(v, bool),
    "judged_by": lambda v: v in ("codigo", "modelo"),
    # D117 (product decision, 2026-11-25): the evidence (the judge's literal citation, checked in the event and masked)
    # and the justification (the judge's why, masked). Optional: the consolidated output from before them still holds.
    # The job masks and checks the terms again before storing
    "evidence": lambda v: v is None or (isinstance(v, str) and 0 < len(v) <= MAX_EVIDENCE),
    "rationale": lambda v: v is None or (isinstance(v, str) and 0 < len(v) <= MAX_RATIONALE),
}
REQUIRED_CONVERSATION_FIELDS = ("schema", "type", "conversation_id", "person_id", "surface", "source_type",
                                "bep_context", "rung", "events", "triggered_dimensions", "judged_at", "day",
                                "catalog_version", "judge_version", "judges", "status")
REQUIRED_OCCURRENCE_FIELDS = ("schema", "type", "conversation_id", "person_id", "behavior", "dimension", "n",
                              "verdict", "ref", "step", "guided", "confirmed")
# what never goes in, named (the closed list already refuses it; the name makes the message clear)
FORBIDDEN_FIELDS = ("text", "finding", "literal_excerpt", "excerpt", "clause", "quotes", "name", "identifier",
                    "email", "session", "claude_session", "content")


def validate_consolidated(lines: list[dict]) -> list[str]:
    """The errors of a `person-consolidated/1` (one line per item), without raw values; empty when it passes.

    Each occurrence points to a conversation in the same file, with the same `pessoa_id`; `false` requires
    `clausula_id`; `na` requires `motivo_na`; the key (`conversa_id`, `behavior`, `n`) does not repeat."""
    errors: list[str] = []
    conversations: dict[str, str] = {}
    keys: set[tuple] = set()
    occurrences = []
    for n, l in enumerate(lines, 1):
        if not isinstance(l, dict):
            errors.append(f"linha {n}: não é um objeto")
            continue
        fields_, required = (CONVERSATION_FIELDS, REQUIRED_CONVERSATION_FIELDS) if l.get("type") == "conversa" else \
            (OCCURRENCE_FIELDS, REQUIRED_OCCURRENCE_FIELDS) if l.get("type") == "ocorrencia" else (None, None)
        if fields_ is None:
            errors.append(f"linha {n}: tipo deve ser conversa ou ocorrencia")
            continue
        for k in l:
            if k in FORBIDDEN_FIELDS:
                errors.append(f"linha {n}: campo proibido `{k}` (o consolidado só leva o texto da evidência e da "
                             "justificativa, D117, e nunca a identidade)")
            elif k not in fields_:
                errors.append(f"linha {n}: campo fora da lista `{k[:40]}`")
        for k in required:
            if k not in l:
                errors.append(f"linha {n}: falta `{k}`")
        for k, ok in fields_.items():
            if k in l and not ok(l[k]):
                errors.append(f"linha {n}: `{k}` fora do formato")
        if l.get("type") == "conversa" and isinstance(l.get("conversation_id"), str):
            if l["conversation_id"] in conversations:
                errors.append(f"linha {n}: conversa repetida")
            conversations[l["conversation_id"]] = l.get("person_id")
        elif l.get("type") == "ocorrencia":
            occurrences.append((n, l))
    for n, l in occurrences:
        cid = l.get("conversation_id")
        if cid not in conversations:
            errors.append(f"linha {n}: ocorrência sem a linha da conversa")
        elif conversations[cid] != l.get("person_id"):
            errors.append(f"linha {n}: pessoa_id diferente do da conversa")
        key = (cid, l.get("behavior"), l.get("n"))
        if key in keys:
            errors.append(f"linha {n}: ocorrência repetida (conversa, behavior, n)")
        keys.add(key)
        if l.get("verdict") == "false" and not l.get("clause_id"):
            errors.append(f"linha {n}: `false` sem clausula_id")
        if l.get("verdict") == "na" and not l.get("na_reason"):
            errors.append(f"linha {n}: `na` sem motivo_na")
        if l.get("verdict") != "na" and l.get("na_reason"):
            errors.append(f"linha {n}: motivo_na fora de `na`")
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

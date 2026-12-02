"""Configuration and verification of the people module (skill `configure`, phase 5; tied to phases 3 and 4 at the merge).

Four commands, none with secrets in the output:
- `check --config <file>`: checks the configuration file (`people-config/1`; the example is in
  `assets/config.example.json`, and the real one stays outside git, in `installation/local/`). Says what is wrong and
  what is still open (`TO_CONFIRM`). A value that looks like a secret is refused: the secret goes to the vault, saved
  by the admin in a separate terminal, and the configuration keeps only the key's name. The `telemetry` section is the
  one the job reads (`{adapter, params, mapping}`, `sources/config.py`), and `model` is the one for
  `model.check_config`;
- `for-job --config <file>`: the job's configuration (`job._config`), the deployment's variables and parameters and
  the content of the files the admin saves to the volume the job reads (the forbidden terms, the telemetry and the
  model; the registry of people, which has identities, the admin copies from its own place, without going through the
  conversation). With a job field open, it builds nothing and exits with 2; with another field open, it builds and
  exits with 2;
- `verify [--config <file>] [--judge synthetic|session|api] [--folder <dir>] [--real [--identity <id>]
  [--start <iso> --end <iso>]]`: the end of the configuration. Lists a person's sessions, runs the text probe,
  masks a conversation and judges it. Without `--real`, the source, the person (`@exemplo.invalid`) and the
  conversation are demo ones. With `--real`, the source is the one from the `telemetry` key and the person is one from
  the registry (`roster.file`, outside git): the identity never shows on screen. The judge is the demo one
  (`synthetic`), the operator's session (`session`: stops after the dossier, and `close --folder <dir>` consolidates)
  or the model through the company account (`api`: the `model` key, with the credential in the environment variable it
  names);
- `close --folder <dir>`: the end of the `session` mode.

All output comes from `platform/people/texts/<idioma>.json`, by the configuration's `language` key. Exits with 0 when
it passes, 1 when there is an error and 2 when something that is still `TO_CONFIRM` is missing.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PEOPLE = ROOT / "platform" / "people"
for _p in (PEOPLE, ROOT / "platform"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import aggregates  # noqa: E402
import roster as roster_mod  # noqa: E402
import contract  # noqa: E402
import people_judge as jp  # noqa: E402
import mask  # noqa: E402
import model as model_mod  # noqa: E402
import model_judge as mj  # noqa: E402
import texts  # noqa: E402
from sources import config as config_source  # noqa: E402
from sources import interface, probe  # noqa: E402
from sources import telemetry as telemetry_source  # noqa: E402

SCHEMA = "people-config/1"
TO_CONFIRM = "TO_CONFIRM"
PAUSE_STATUSES = ("PAUSED", "UNPAUSED")
GENERIC = config_source.GENERIC
# the text fields of each section; `TO_CONFIRM` is accepted and goes to the list of what is open. `telemetry` and
# `model` have the format of the pieces the job reads and are checked by them
SECTION_TEXT_FIELDS = {
    "platform": ("profile", "service_identity", "schema", "secret_store", "salt_key"),
    "telemetry": (),
    "telemetry_origin": ("where", "access"),
    "model": (),
    "roster": ("origin",),
    "mask": ("local_list",),
    "job": ("schedule",),
    "dashboard": ("where",),
}
JOB_FILES = ("roster", "telemetry", "model")
JUDGES = ("synthetic", "session", "api")
# the fields without which the job cannot be deployed (`for-job` does not build the parameters with one of them open).
# Those of the registry, the telemetry and the model are only required when collection or the `api` mode is on
JOB_FIELDS = ("platform.schema", "platform.secret_store", "platform.salt_key", "mask.terms_file_in_job",
              "mask.local_list_in_job", "platform.model_key", "model.provider", "telemetry.mapping",
              *(f"job.files.{a}" for a in JOB_FILES))
# the forbidden-terms file the job reads (`--forbidden-terms`); the same schema as the job's entry point
TERMS_SCHEMA = "forbidden-terms/1"

# the demo: none of this is anyone's data
DEMO_IDENTITY = "pessoa-demo@exemplo.invalid"
DEMO_SESSION = "demo-session-1"
DEMO_SALT = b"sal-de-demonstracao-da-verificacao"
CLOSED_UNTIL = "2026-11-03T00:00:00Z"
NO_SECOND_READING = "verification"
# the real verification's window without `--start`/`--end`: the last days up to now
WINDOW_DAYS = 30


# ------------------------------------------------------------------------------------------------ the configuration

def read(path) -> dict:
    return json.loads(Path(path).read_bytes().decode("utf-8"))


def language_of(config) -> str:
    v = config.get("language", texts.DEFAULT) if isinstance(config, dict) else texts.DEFAULT
    return v if v in texts.LANGUAGES else texts.DEFAULT


# phase 7 critique: the token formats the mask does not mark as a credential (the fine-grained token of the source
# repository, `<prefixo>_pat_…`; the data platform's one in uppercase, `DAPI…`) and the long hexadecimal key (40 or more)
RAW_SECRET = re.compile(r"(?i)(?<![A-Za-z0-9])(?:[a-z]+_pat_|dapi)[A-Za-z0-9_-]{16,}"
                        r"|(?<![0-9A-Fa-f])[0-9A-Fa-f]{40,}(?![0-9A-Fa-f])")
# a key name that signals a secret, inside a nested value (`model.cabecalhos.x-api-key`); `var_*` and
# `variavel_*` are environment variable names, and pass
SECRET_NAME = re.compile(r"(?i)token|senha|segredo|secret|password|passwd|pwd|chave|key|credencia|credential|"
                         r"auth|cookie|bearer")


def _looks_secret(value: str) -> bool:
    """A value the mask replaces with `[credential]` (a key, a token, a password) or that has the format of a raw
    token (`RAW_SECRET`): the secret never stays here."""
    return "[credential]" in mask.Mask().text(value) or bool(RAW_SECRET.search(value))


def _check_text(value, field: str, language: str, errors: list, open_fields: list) -> None:
    if value == TO_CONFIRM:
        open_fields.append(field)
    elif not isinstance(value, str) or not value.strip():
        errors.append(texts.text("configure.error.text", language, field=field))
    elif _looks_secret(value):
        errors.append(texts.text("configure.error.secret", language, field=field))


def telemetry_on(config) -> bool:
    """Collection through telemetry is chosen: the adapter is stated (and not open)."""
    tel = config.get("telemetry") if isinstance(config, dict) else None
    return isinstance(tel, dict) and tel.get("adapter") not in (None, TO_CONFIRM)


def api_mode(config) -> bool:
    mod = config.get("model") if isinstance(config, dict) else None
    return isinstance(mod, dict) and mod.get("mode") == "api"


def _secrets_in(value, field: str, language: str, errors: list, check_names: bool = True,
                nested: bool = False) -> None:
    """Checks the whole value, at any level (phase 7 critique: before, only the first-level texts): text that looks
    like a secret, a key that looks like a secret (reported as `<key>`, without the value) and, with `check_names`,
    below the first level, a key with a secret's name and a text as its value (`cabecalhos.x-api-key`). The first level
    has the name check of its own piece."""
    flag = lambda c: errors.append(texts.text("configure.error.secret", language, field=c))  # noqa: E731
    if isinstance(value, str):
        if _looks_secret(value):
            flag(field)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _secrets_in(v, f"{field}[{i}]", language, errors, check_names, nested)
    elif isinstance(value, dict):
        for k in sorted(value, key=str):
            v, key = value[k], str(k)
            if _looks_secret(key):
                flag(f"{field}.{texts.text('configure.secret_key', language)}")
                continue
            sub = f"{field}.{key}"
            if check_names and nested and isinstance(v, str) and v.strip() and SECRET_NAME.search(key) \
                    and not key.lower().startswith(("var_", "variavel_")):
                flag(sub)
                continue
            _secrets_in(v, sub, language, errors, check_names, True)


def _check_mapping(mapping: dict, language: str, errors: list) -> None:
    """A whole `telemetry-mapping/1`, inline or read from its file: its values (its names are field names), its format
    and its surface."""
    _secrets_in(mapping, "telemetry.mapping", language, errors, check_names=False)
    from monitoring.adapters import generic
    try:
        generic.check_mapping(mapping)
    except generic.MappingRejected as e:  # the message names the key, never a value
        errors.append(texts.text("configure.error.mapping", language, reason=str(e)))
    else:
        # merge finding: without the surface, the conversation is not in the judge's format and silently drops out of the load
        if not mapping.get("surface"):
            errors.append(texts.text("configure.error.mapping", language,
                                     reason=texts.text("configure.error.mapping_without_surface", language)))


def _check_telemetry(tel: dict, language: str, errors: list, open_fields: list, base=None) -> None:
    """The `telemetry` section in the format the job reads (`sources/config.check`); the generic adapter's
    mapping by `telemetry-mapping/1` when it comes whole, or the path of its file (relative to the configuration's
    folder, `base`). The file is read and checked like a whole mapping when its place is known: an absolute path, or
    a relative one with `base`."""
    if tel.get("adapter") == TO_CONFIRM:
        open_fields.append("telemetry.adapter")
        return
    try:
        c = config_source.check(tel, language)
    except config_source.ConfigRejected as e:
        errors.append(texts.text("configure.error.telemetry", language, reason=str(e)))
        return
    _secrets_in(c["params"], "telemetry.params", language, errors)
    if c["adapter"] != GENERIC:
        return
    mapping = c["mapping"]
    if mapping == TO_CONFIRM:
        open_fields.append("telemetry.mapping")
    elif isinstance(mapping, dict):
        _check_mapping(mapping, language, errors)
    elif not isinstance(mapping, str) or not mapping.strip():
        errors.append(texts.text("configure.error.mapping", language,
                                   reason=texts.text("configure.error.mapping_object_or_file", language)))
    elif base is not None or Path(mapping).is_absolute():
        try:
            read_mapping = config_source._read_mapping(mapping, base)
        except (OSError, ValueError) as e:  # only the error type, never the path's content
            errors.append(texts.text("configure.for_job_mapping", language, type=type(e).__name__))
            return
        if not isinstance(read_mapping, dict):
            errors.append(texts.text("configure.error.mapping", language,
                                       reason=texts.text("configure.error.mapping_object_or_file", language)))
            return
        _check_mapping(read_mapping, language, errors)


def _check_model(mod: dict, language: str, errors: list, open_fields: list) -> None:
    """The `model` section via `model.check_config` and, in `api` mode, via the provider's adapter (built without
    calling anything)."""
    if mod.get("mode") not in model_mod.MODES:
        errors.append(texts.text("configure.error.model_mode", language))
        return
    if mod["mode"] == "api":
        if mod.get("provider") == TO_CONFIRM:
            open_fields.append("model.provider")
            return
        if not isinstance(mod.get("provider"), str) or not mod["provider"].strip():
            errors.append(texts.text("configure.error.model_provider", language))
            return
    _secrets_in({k: v for k, v in mod.items() if k not in ("mode", "provider")}, "model", language, errors)
    try:
        c = model_mod.check_config(mod)
        if c["mode"] == "api":
            model_mod.load_adapter(c["provider"], c)
    except ValueError as e:  # the texts of the model and of the adapters never carry a value
        errors.append(texts.text("configure.error.model", language, reason=str(e)))


def _check_job_files(config: dict, job: dict, language: str, errors: list, open_fields: list) -> None:
    """The paths, in the place the job reads and outside git, of the files the admin saves: the registry and the
    telemetry with collection on, the model in `api` mode. Null when not used."""
    files = job.get("files")
    if not isinstance(files, dict) or set(files) != set(JOB_FILES):
        errors.append(texts.text("configure.error.job_files", language, fields=", ".join(JOB_FILES)))
        return
    required = {"roster": telemetry_on(config), "telemetry": telemetry_on(config),
                "model": api_mode(config)}
    for name in JOB_FILES:
        field = f"job.files.{name}"
        if files[name] is None:
            if required[name]:
                errors.append(texts.text("configure.error.job_file", language, field=field))
        else:
            _check_text(files[name], field, language, errors, open_fields)


def check_config(config, base=None) -> tuple[list[str], list[str]]:
    """(errors, open). The errors already come in the configuration's language; the open fields are the names, in order.
    `base` is the configuration file's folder, where a relative mapping path starts."""
    language = language_of(config)
    if not isinstance(config, dict) or config.get("schema") != SCHEMA:
        return [texts.text("configure.error.schema", language, schema=SCHEMA)], []
    errors: list[str] = []
    open_fields: list[str] = []
    if config.get("language", texts.DEFAULT) not in texts.LANGUAGES:
        errors.append(texts.text("configure.error.language", language))
    sections = {}
    for section, fields in SECTION_TEXT_FIELDS.items():
        s = config.get(section)
        if not isinstance(s, dict):
            errors.append(texts.text("configure.error.section", language, field=section))
            continue
        sections[section] = s
        for field in fields:
            _check_text(s.get(field), f"{section}.{field}", language, errors, open_fields)
    if "telemetry" in sections:
        _check_telemetry(sections["telemetry"], language, errors, open_fields, base)
    if "model" in sections:
        _check_model(sections["model"], language, errors, open_fields)
        if api_mode(config) and "platform" in sections:  # the model's credential comes from the vault, by the key's name
            _check_text(sections["platform"].get("model_key"), "platform.model_key", language, errors,
                        open_fields)
    roster = sections.get("roster")
    if roster is not None:
        # the job suppresses the company numbers below this minimum (`--min-group-size`); an Installation may raise it
        # above `aggregates.K`, never lower it
        try:
            aggregates.check_k(roster.get("min_group_size"))
        except ValueError:
            errors.append(texts.text("configure.error.min_group_size", language, k=aggregates.K))
        if roster.get("file") is not None:  # the registry on the configurer's machine, for the real verification
            _check_text(roster["file"], "roster.file", language, errors, open_fields)
    mask_cfg = sections.get("mask")
    if mask_cfg is not None:
        terms = mask_cfg.get("forbidden_terms")
        if not isinstance(terms, list) or not all(isinstance(t, str) and t.strip() for t in terms):
            errors.append(texts.text("configure.error.terms", language))
        elif terms:  # phase 5 critique: the terms reach the job through a file outside git, in the place it reads
            terms_file = mask_cfg.get("terms_file_in_job")
            if terms_file != TO_CONFIRM and (not isinstance(terms_file, str) or not terms_file.strip()):
                errors.append(texts.text("configure.error.terms_file", language,
                                           field="mask.terms_file_in_job"))
            else:
                _check_text(terms_file, "mask.terms_file_in_job", language, errors, open_fields)
        # phase 7 critique: the local list reaches the job through a copy in the volume it reads (`--local-list`); with
        # collection on, the path is required. The content has names and does not go through the conversation
        local_list = mask_cfg.get("local_list_in_job")
        if local_list is None:
            if telemetry_on(config):
                errors.append(texts.text("configure.error.local_list_in_job", language, field="mask.local_list_in_job"))
        else:
            _check_text(local_list, "mask.local_list_in_job", language, errors, open_fields)
    if not isinstance(config.get("individual_texts"), bool):
        errors.append(texts.text("configure.error.individual_texts", language))
    try:
        aggregate_window_days(config)
    except ValueError:
        errors.append(texts.text("configure.error.aggregate_window_days", language,
                                 days=aggregates.WINDOW_DAYS))
    job = sections.get("job")
    if job is not None:
        if job.get("pause_status") not in PAUSE_STATUSES:
            errors.append(texts.text("configure.error.pause_status", language))
        _check_job_files(config, job, language, errors, open_fields)
    return errors, sorted(open_fields)


def min_group_size(config) -> int:
    """The Installation's minimum group (`roster.min_group_size`), or `aggregates.K` when it is missing or invalid."""
    k = ((config or {}).get("roster") or {}).get("min_group_size") if isinstance(config, dict) else None
    try:
        return aggregates.check_k(k)
    except ValueError:
        return aggregates.K


def aggregate_window_days(config) -> int:
    """The company aggregates' window in days (`aggregate_window_days`, optional; `aggregates.WINDOW_DAYS` when it is
    missing). Out of format, ValueError."""
    if not isinstance(config, dict) or "aggregate_window_days" not in config:
        return aggregates.WINDOW_DAYS
    return aggregates.check_window(config["aggregate_window_days"])


def open_job_fields(config) -> list[str]:
    """The open fields without which the job cannot be deployed: the schema, the vault, the salt key, the terms file
    and, with collection or `api` mode on, what they require. With one of them open, `for-job` does not build the
    parameters."""
    _, open_fields = check_config(config)
    return [c for c in open_fields if c in JOB_FIELDS]


def _schema_name(schema: str) -> tuple[str | None, str]:
    """(the top level, the schema): the two-level platform has the name `<top level>.<schema>`."""
    top, dot, bottom = schema.partition(".")
    return (top, bottom) if dot else (None, schema)


def job_telemetry(config: dict, base=None) -> dict:
    """The content of the telemetry file the job reads (`--telemetry`): `{adapter, params, mapping}`, with
    the generic adapter's mapping already inside (its file read from `base`, the configuration folder), so the admin
    saves a single file. If it cannot be read, `ValueError` (the message only has the type)."""
    tel = config["telemetry"]
    mapping = tel.get("mapping")
    if isinstance(mapping, str):
        path = Path(mapping)
        if not path.is_absolute() and base is not None:
            path = Path(base) / path
        try:
            mapping = json.loads(path.read_bytes().decode("utf-8"))
        except (OSError, ValueError) as e:
            raise ValueError(type(e).__name__) from None
    return {"adapter": tel["adapter"], "params": dict(tel.get("params") or {}), "mapping": mapping}


def for_job(config, base=None) -> dict:
    """From a configuration that passed `check_config`, with no job field open (`open_job_fields`):
    - `config`: the keys of `job._config` (the language, the individual texts, the minimum group, the aggregates'
      window and the discovery terms);
    - `variables`: the deployment's ones, fixed in it (the schema, the names of the vault and of the salt and model
      keys, the paths of the files in the volume, the individual texts, the language, the minimum group, the
      aggregates' window and the schedule). Empty leaves the piece out;
    - `parameters`: the same values, as the job's entry point receives them;
    - `pause_status`: the job's schedule state;
    - `terms_file`, `telemetry_file` and `model_file`: `{path, content}`, what the admin saves
      in the place the job reads, outside git; null when the piece is out. None carries a secret;
    - `roster_file`: only the path in the volume and where to copy from (`roster.file`, in `copy_from`); the content has
      identities and does not go through the conversation;
    - `local_list_file` (with collection on; phase 7 critique): likewise, only the path in the volume
      (`mask.local_list_in_job`, the `local_list` variable) and where to copy from (`mask.local_list`). In the job,
      the list goes to the mask (the names) and to the leftover check.
    `base` is the configuration folder (the mapping's relative path starts from it)."""
    plat, mask_cfg, files = config["platform"], config["mask"], config["job"]["files"]
    terms = list(mask_cfg["forbidden_terms"])
    job = {"language": config.get("language", texts.DEFAULT), "individual_texts": config["individual_texts"],
           "min_group_size": min_group_size(config), "aggregate_window_days": aggregate_window_days(config)}
    if terms:
        job["discovery"] = {"forbidden_terms": terms}
    collecting, api = telemetry_on(config), api_mode(config)
    top, schema = _schema_name(plat["schema"])
    terms_file = mask_cfg["terms_file_in_job"] if terms else ""
    local_list = mask_cfg.get("local_list_in_job") if collecting else None
    variables = {**({"catalog": top} if top else {}), "schema": schema, "secret_store": plat["secret_store"],
                 "salt_key": plat["salt_key"], "forbidden_terms": terms_file,
                 "roster": files["roster"] or "", "telemetry": files["telemetry"] if collecting else "",
                 "local_list": local_list or "",
                 "model": files["model"] if api else "", "model_key": plat["model_key"] if api else "",
                 "individual_texts": "yes" if config["individual_texts"] else "no", "language": job["language"],
                 "min_group_size": str(job["min_group_size"]),
                 "aggregate_window_days": str(job["aggregate_window_days"]),
                 "pause_status": config["job"]["pause_status"]}
    parameters = []
    for name in ("catalog", "schema", "secret_store", "salt_key", "forbidden_terms", "roster", "telemetry",
                 "local_list", "model", "model_key", "individual_texts", "language", "min_group_size",
                 "aggregate_window_days"):
        if name in variables and (variables[name] or name == "forbidden_terms"):
            parameters += ["--" + name.replace("_", "-"), variables[name]]
    return {"config": job, "variables": variables, "parameters": parameters,
            "pause_status": config["job"]["pause_status"],
            "terms_file": {"path": terms_file, "content": {"schema": TERMS_SCHEMA, "terms": terms}}
            if terms else None,
            "telemetry_file": {"path": files["telemetry"], "content": job_telemetry(config, base)}
            if collecting else None,
            "model_file": {"path": files["model"], "content": dict(config["model"])} if api else None,
            "roster_file": {"path": files["roster"], "copy_from": config["roster"].get("file")}
            if files["roster"] else None,
            "local_list_file": {"path": local_list, "copy_from": mask_cfg.get("local_list")} if local_list else None}


# ------------------------------------------------------------------------------------------------ the demo

def demo_conversation() -> list[dict]:
    """A fictitious conversation, in `conversation/2`, unmasked: the person asks for a summary, the assistant delivers it
    and she asks for a check. The demo e-mail is in the text for the mask to replace."""
    header = {"schema": contract.SCHEMA_1, "type": "header",
              "key": {"claude_session": DEMO_SESSION, "surface": "code", "source_level": "N2",
                      "window": {"start": "2026-11-02T10:00:00Z", "end": "2026-11-02T10:30:00Z"}},
              "subagents": [], "missing": [], "gaps": [], "warnings": []}
    turns = [("person_message", "Monte o resumo semanal da planilha de pedidos e me mostre antes de mandar para "
                                 f"{DEMO_IDENTITY}."),
             ("assistant_message", "Pronto: o resumo tem três linhas, com o total no fim. Quer que eu mande?"),
             ("person_message", "Antes de mandar, confira o total da segunda linha contra a planilha.")]
    events = []
    for n, (kind, text) in enumerate(turns, 1):
        ev = {"id": f"E{n:04d}", "type": kind, "at": f"2026-11-02T10:{n:02d}:00Z", "text": text}
        if kind == "person_message":
            ev["via"] = "chat"
        events.append(ev)
    return contract.convert_1_to_2([header] + events, {
        "surface": "code",
        "source": {"type": "synthetic", "adapter": "synthetic", "adapter_version": "1"}})


class DemoSource(interface.Source):
    """The demo source: a closed session of the demo person."""

    NAME = "demo"
    TYPE = "synthetic"
    FILTERS_BY_USER = "yes"

    def list_sessions(self, window, identities):
        if DEMO_IDENTITY not in {i.lower() for i in identities}:
            return []
        return [{"session": DEMO_SESSION, "identity": DEMO_IDENTITY, "surface": "code",
                 "start": "2026-11-02T10:00:00Z", "end": "2026-11-02T10:30:00Z"}]

    def fetch_conversation(self, session):
        return demo_conversation()


def synthetic_judgment(folder: Path, dossier: dict, language: str) -> dict:
    """The demo judgment of a dossier: every behavior `na` (`not_judgeable`), quoting the person's first speech in
    full. Passes the judge's validator; does not count as a measurement."""
    events = jp.read_events(folder)
    ev = next(e for e in events if jp.is_person_message(e))
    excerpt = jp.common.visible_text(ev)
    return {"schema": jp.JUDGMENT_SCHEMA, "conversation": dossier["conversation"], "dimension": dossier["dimension"],
            "reading": dossier["reading"], "catalog_version": dossier["catalog_version"],
            "judge_version": dossier["judge_version"],
            "judgments": [{"behavior": c["name"], "finding": texts.text("verify.synthetic_finding", language),
                           "occurrences": [{"responsible": jp.RESPONSIBLE, "verdict": "na", "ref": ev["id"],
                                            "na_reason": "not_judgeable",
                                            "quotes": [{"ref": ev["id"], "literal_excerpt": excerpt}]}]}
                          for c in dossier["behaviors"]]}


def _close(folder: Path, language: str, output: list[str]) -> bool:
    r = jp.consolidate(folder, no_second_reading=NO_SECOND_READING)
    if r["status"] != jp.CONSOLIDATED:
        output.append(texts.text("verify.close_failed", language, status=r["status"]))
        return False
    return True


# ------------------------------------------------------------------------------------------------ the verification

class _Stopped(Exception):
    """The verification stopped: the exit status and the remaining lines."""

    def __init__(self, code: int, *lines: str):
        super().__init__(code)
        self.code, self.lines = code, list(lines)


def _window(window) -> tuple[str, str]:
    """(start, end) of the real verification; without a window, the last `WINDOW_DAYS` days up to now, in UTC."""
    if window:
        return window
    end = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    return (contract.utc_text(end - dt.timedelta(days=WINDOW_DAYS)), contract.utc_text(end))


def _roster_person(config: dict, base, identity, t) -> tuple[dict, int]:
    """(the registry row of the verification's person, how many people are in scope): the one for the given
    `identity`, or the first without a deletion request. The identity never goes into a message."""
    path = Path(config["roster"]["file"])
    if not path.is_absolute() and base is not None:
        path = Path(base) / path
    try:
        people = roster_mod.check(roster_mod.FileRoster(str(path)).read())
    except roster_mod.RosterRejected as e:  # the message says only the person's position
        raise _Stopped(1, t("verify.real_roster_rejected", reason=str(e)), t("verify.failed", step=1))
    in_scope = [p for p in people if p["erase"] is None]
    if identity is None:
        if not in_scope:
            raise _Stopped(1, t("verify.real_roster_empty"), t("verify.failed", step=1))
        return in_scope[0], len(in_scope)
    key = identity.strip().lower()
    for p in in_scope:
        if key in {x.strip().lower() for x in [p["identity"], *p["other_identities"]]}:
            return p, len(in_scope)
    raise _Stopped(1, t("verify.real_identity_outside"), t("verify.failed", step=1))


def _real_collection(config: dict, base, identity, window, salt: bytes, output: list[str], t, language: str) -> tuple:
    """Step 1 with the real source: the source from the `telemetry` key, the text probe on the person and the
    collection of one of her closed conversations. Returns (the conversations, the summary, the registry row, how many
    people in scope)."""
    missing = [c for c, lacking in (("telemetry.adapter", not telemetry_on(config)),
                                  ("roster.file", config["roster"].get("file") in (None, TO_CONFIRM)),
                                  ("mask.local_list", (config.get("mask") or {}).get("local_list")
                                   in (None, TO_CONFIRM)))
               if lacking]
    if missing:
        raise _Stopped(2, t("verify.real_missing", fields=", ".join(missing)))
    # phase 7 critique: the local list goes to the mask (the names) and to the leftover check, as in the job; without
    # it, the real conversation would go to the judge with only the default mask
    path = Path(config["mask"]["local_list"])
    if not path.is_absolute() and base is not None:
        path = Path(base) / path
    try:
        local_list = config_source.read_local_list(path)
    except ValueError:
        raise _Stopped(1, t("verify.local_list_rejected"), t("verify.failed", step=2))
    try:
        monitor = config_source.monitor(config["telemetry"], base, language)
    except config_source.ConfigRejected as e:
        raise _Stopped(1, t("verify.real_telemetry_rejected", reason=str(e)), t("verify.failed", step=1))
    except Exception as e:  # a mapping or folder that cannot be read: only the type, never a value
        raise _Stopped(1, t("verify.real_telemetry_rejected", reason=type(e).__name__),
                       t("verify.failed", step=1))
    person, in_scope = _roster_person(config, base, identity, t)
    start, end = _window(window)
    forbidden = _with_person(local_list, person)
    try:
        # phase 7 critique: the probe uses the same identities and the same observation start as the collection
        r = probe.probe(monitor, [person["identity"], *person["other_identities"]], start, end, language,
                        since=person.get("since"))
        if not r["ok"]:
            raise _Stopped(1, t("verify.probe", message=r["message"]), t("verify.failed", step=1))
        source = telemetry_source.Adapter(monitor)
        conversations, summary = interface.collect(source, {"start": start, "end": end},
                                                   roster_mod.IdentityLink([person]), salt, None, end,
                                                   local_list["names"], forbidden)
    except _Stopped:
        raise
    except Exception as e:  # the source's error may carry an event value: only the type
        raise _Stopped(1, t("verify.real_source_failed", type=type(e).__name__), t("verify.failed", step=1))
    output.append(t("verify.probe", message=r["message"]))
    if not conversations and summary["mask_leftovers"]:
        raise _Stopped(1, t("verify.mask_leftovers", n=summary["mask_leftovers"]), t("verify.failed", step=2))
    return conversations, summary, person, forbidden, in_scope


def _with_person(local_list: dict, person: dict) -> dict:
    """The local list plus the identities of the verification's person (phase 7 critique): the whole e-mail and the
    part before the at sign (`mask.check` looks for both), and her other identities, as a user. In memory only."""
    ids = [i for i in [person["identity"], *person["other_identities"]] if isinstance(i, str) and i.strip()]
    return {**local_list, "emails": local_list["emails"] + [i for i in ids if "@" in i],
            "users": local_list["users"] + [i for i in ids if "@" not in i]}


def _api_judge(config, model, conversation: list[dict], folder: Path, cid: str, language: str, t) -> list[str]:
    """Step 3 through the company account's model (the sessionless judge of phase 4), on the masked conversation."""
    if model is None:
        mod = (config or {}).get("model") if isinstance(config, dict) else None
        if not isinstance(mod, dict) or mod.get("mode") != "api" or mod.get("provider") in (None, TO_CONFIRM):
            raise _Stopped(2, t("verify.api_judge_no_model"))
        try:
            model = model_mod.connect(mod)
        except ValueError as e:
            raise _Stopped(1, t("verify.api_judge_config", reason=str(e)), t("verify.failed", step=3))
    cm = model_mod.check_config((config or {}).get("model") if isinstance(config, dict) else None)
    try:
        r = mj.judge_conversation(conversation, folder / cid, cid, model, cm["judge_token_budget"], 1,
                               mj.judge_system_prompt(language))
    except model_mod.ModelMissingCredential:
        raise _Stopped(1, t("verify.api_judge_no_credential", variable=model.variable),
                       t("verify.failed", step=3))
    if r["status"] != jp.CONSOLIDATED:
        raise _Stopped(1, t("verify.api_judge_stopped", status=r["status"], calls=r["calls"]),
                       t("verify.failed", step=3))
    result = json.loads((folder / cid / jp.RESULT_FILE).read_bytes().decode("utf-8"))
    return [t("verify.api_judge", calls=r["calls"], tokens=r["tokens"],
              occurrences=len(result["occurrences"]))]


def verify(config: dict | None = None, judge: str = "synthetic", folder: Path | None = None, *, real: bool = False,
           base=None, identity: str | None = None, window: tuple[str, str] | None = None,
           model=None) -> tuple[int, list[str]]:
    """(exit status, lines). The sessions, the text probe, the mask and the judge, end to end.

    - `real`: the source from the `telemetry` key and a person from `roster.file` (the `identity`, or the first
      without a deletion request), in the `window` (start, end; without it, the last 30 days). `base` is the
      configuration folder. The salt is new on each verification and never leaves here: the verification's pseudonym
      does not match the tables' one;
    - `judge`: `synthetic` (the demo one), `session` (stops at the dossier; requires `folder`, which the session
      reads) or `api` (the model from the `model` key; in the tests, the given `model`, with the stub transport).
    Without `folder`, nothing remains: the temporary working folder is removed at the end. With it, the folder remains,
    and, in the real run, the output says the masked conversation is there and that the operator deletes it when done."""
    if judge not in JUDGES:
        raise ValueError(f"judge: one of {', '.join(JUDGES)}")
    language = language_of(config or {})
    t = lambda key, **v: texts.text(key, language, **v)  # noqa: E731
    output = [t("verify.title", mode=t("verify.real_mode" if real else "verify.synthetic_mode"))]
    try:
        if judge == "session" and folder is None:  # phase 7 critique: the temporary folder would be removed before the session reads it
            raise _Stopped(2, t("verify.session_without_folder"))
        if real:
            if not isinstance(config, dict):
                raise _Stopped(2, t("verify.real_missing", fields="--config"))
            salt = os.urandom(32)
            conversations, summary, person, forbidden, n_people = _real_collection(config, base, identity, window,
                                                                                   salt, output, t, language)
        else:
            people = roster_mod.SinglePersonRoster(DEMO_IDENTITY).read()
            salt = DEMO_SALT
            conversations, summary = interface.collect(DemoSource(), None, roster_mod.IdentityLink(people), salt, None,
                                                       CLOSED_UNTIL)
            forbidden, n_people = {"emails": [DEMO_IDENTITY]}, len(people)
        if not conversations:
            raise _Stopped(1, t("verify.no_session"), t("verify.failed", step=1))
        output.append(t("verify.sessions", listed=summary["listed"], collected=summary["collected"]))
        c = conversations[0]
        lines = c["lines"]
        missing = [t(side) for side, ok in
                   (("verify.person_side", any(jp.is_person_message(e) for e in lines[1:])),
                    ("verify.ai_side", any(jp.is_assistant_message(e) for e in lines[1:])))
                   if not ok]
        if missing:
            raise _Stopped(1, t("verify.probe_missing", side=t("verify.probe_and").join(missing)), t("verify.failed", step=1))
        if not real:
            output.append(t("verify.probe_ok"))
        replacements = sum((lines[0].get("mask") or {}).get("counts", {}).values())
        # the demo has the e-mail in the text: with no replacement, the mask did not run. In the real run, it suffices that
        # nothing from the local list or the person remains: the whole e-mail, the part before the at sign and the other
        # identities (phase 7 critique)
        if mask.check(lines, forbidden) or (not real and not replacements):
            raise _Stopped(1, t("verify.mask_failed"), t("verify.failed", step=2))
        output.append(t("verify.mask_ok", replacements=replacements))
        conversation = mj.to_conversation_2(lines, c["person_id"])
        if conversation is None:
            raise _Stopped(1, t("verify.conversation_outside"), t("verify.failed", step=3))
        temporary = folder is None
        folder = Path(tempfile.mkdtemp(prefix="verification-")) if temporary else Path(folder)
        if real and not temporary:  # phase 7 critique: the masked real conversation stays on disk; says where and what to do
            output.append(t("verify.folder_kept", folder=str(folder)))
        try:
            if judge == "api":
                output += _api_judge(config, model, conversation, folder, c["conversation_id"], language, t)
            else:
                dossiers = jp.prepare(conversation, folder, 1, c["conversation_id"])
                if not dossiers:
                    raise _Stopped(1, t("verify.judge_no_trigger"), t("verify.failed", step=3))
                if judge == "session":
                    return 0, output + [t("verify.session_judge", dossiers=len(dossiers)),
                                        t("verify.work_folder", folder=str(folder))]
                for dossier_path in dossiers:
                    dossier = json.loads(dossier_path.read_bytes().decode("utf-8"))
                    target = folder / dossier["output"]
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(json.dumps(synthetic_judgment(folder, dossier, language), ensure_ascii=False,
                                                  indent=1).encode("utf-8"))
                if not _close(folder, language, output):
                    raise _Stopped(1, t("verify.failed", step=3))
                result = json.loads((folder / jp.RESULT_FILE).read_bytes().decode("utf-8"))
                output.append(t("verify.synthetic_judge", dossiers=len(dossiers),
                                occurrences=len(result["occurrences"])))
        finally:
            if temporary:
                shutil.rmtree(folder, ignore_errors=True)
    except _Stopped as p:
        return p.code, output + p.lines
    output += [t("verify.min_group_size", people=n_people, k=min_group_size(config)), t("verify.ok")]
    return 0, output


def close(folder: Path, config: dict | None = None) -> tuple[int, list[str]]:
    """The end of `session` mode: consolidates what the session wrote in the working folder."""
    language = language_of(config or {})
    output: list[str] = []
    if not _close(Path(folder), language, output):
        return 1, output + [texts.text("verify.failed", language, step=3)]
    result = json.loads((Path(folder) / jp.RESULT_FILE).read_bytes().decode("utf-8"))
    ctx = json.loads((Path(folder) / jp.CONTEXT_FILE).read_bytes().decode("utf-8"))
    return 0, [texts.text("verify.synthetic_judge", language, dossiers=len(ctx["dossiers"]),
                            occurrences=len(result["occurrences"])), texts.text("verify.ok", language)]


# ------------------------------------------------------------------------------------------------ the command line

def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # the output is read by the session: UTF-8 in any terminal
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="The configuration and the verification of the people module.")
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check")
    c.add_argument("--config", required=True)
    j = sub.add_parser("for-job")
    j.add_argument("--config", required=True)
    v = sub.add_parser("verify")
    v.add_argument("--config")
    v.add_argument("--judge", choices=JUDGES, default="synthetic")
    v.add_argument("--folder")
    v.add_argument("--real", action="store_true")
    v.add_argument("--identity")
    v.add_argument("--start")
    v.add_argument("--end")
    f = sub.add_parser("close")
    f.add_argument("--folder", required=True)
    f.add_argument("--config")
    a = p.parse_args(argv)
    config = read(a.config) if getattr(a, "config", None) else None
    base = Path(a.config).resolve().parent if getattr(a, "config", None) else None
    language = language_of(config or {})
    if a.command in ("check", "for-job"):
        errors, open_fields = check_config(config, base)
        if errors:
            print(texts.text("configure.config_errors", language, n=len(errors)))
            for e in errors:
                print(f"- {e}")
            return 1
        if a.command == "for-job":  # phase 5 critique: with an open field, exits with 2
            missing = open_job_fields(config)
            if missing:
                print(texts.text("configure.for_job_missing", language, fields=", ".join(missing)))
                return 2
            try:
                output = for_job(config, base)
            except ValueError as e:  # a mapping that cannot be read: only the type
                print(texts.text("configure.for_job_mapping", language, type=str(e)))
                return 1
            # phase 7 critique: the last guard before printing, over what goes into the volume files (the mapping
            # read from the file did not go through `check`)
            found: list[str] = []
            for name in ("telemetry_file", "model_file"):
                if output[name] is not None:
                    _secrets_in(output[name]["content"], name, language, found, check_names=False)
            if found:
                print(texts.text("configure.for_job_secret", language, field=found[0].split(":", 1)[0]))
                return 1
            print(texts.text("configure.for_job", language))
            print(json.dumps(output, ensure_ascii=False, indent=1))
            if open_fields:
                print(texts.text("configure.to_confirm", language, fields=", ".join(open_fields)))
            return 2 if open_fields else 0
        print(texts.text("configure.config_ok", language))
        print(texts.text("configure.to_confirm", language, fields=", ".join(open_fields)) if open_fields
              else texts.text("configure.nothing_to_confirm", language))
        return 2 if open_fields else 0
    if a.command == "verify":
        window = (a.start, a.end) if a.start and a.end else None
        code, lines = verify(config, a.judge, Path(a.folder) if a.folder else None, real=a.real, base=base,
                             identity=a.identity, window=window)
    else:
        code, lines = close(Path(a.folder), config)
    for line in lines:
        print(line)
    return code


if __name__ == "__main__":
    sys.exit(main())

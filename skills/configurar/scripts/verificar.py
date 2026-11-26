"""Configuration and verification of the people module (skill `configurar`, phase 5; tied to phases 3 and 4 at the merge).

Four commands, none with secrets in the output:
- `check --config <file>`: checks the configuration file (`people-config/1`; the example is in
  `assets/configuracao.exemplo.json`, and the real one stays outside git, in `instalacao/local/`). Says what is wrong and
  what is still open (`A_CONFIRMAR`). A value that looks like a secret is refused: the secret goes to the vault, saved
  by the admin in a separate terminal, and the configuration keeps only the key's name. The `telemetry` section is the
  one the job reads (`{adapter, params, mapping}`, `fontes/configuracao.py`), and `model` is the one for
  `modelo.check_config`;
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

All output comes from `plataforma/pessoas/textos/<idioma>.json`, by the configuration's `language` key. Exits with 0 when
it passes, 1 when there is an error and 2 when something that is still `A_CONFIRMAR` is missing.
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
PEOPLE = ROOT / "plataforma" / "pessoas"
for _p in (PEOPLE, ROOT / "plataforma"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import agregados  # noqa: E402
import cadastro  # noqa: E402
import contrato  # noqa: E402
import juiz_pessoas as jp  # noqa: E402
import mascara  # noqa: E402
import modelo as modelo_mod  # noqa: E402
import modelo_juiz as mj  # noqa: E402
import textos  # noqa: E402
from fontes import configuracao as fontes_configuracao  # noqa: E402
from fontes import interface, sonda  # noqa: E402
from fontes import telemetria as fonte_telemetria  # noqa: E402

SCHEMA = "people-config/1"
TO_CONFIRM = "A_CONFIRMAR"
PAUSE_STATUSES = ("PAUSED", "UNPAUSED")
GENERIC = fontes_configuracao.GENERIC
# the text fields of each section; `A_CONFIRMAR` is accepted and goes to the list of what is open. `telemetry` and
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
DEMO_SESSION = "sessao-demo-1"
DEMO_SALT = b"sal-de-demonstracao-da-verificacao"
CLOSED_UNTIL = "2026-11-03T00:00:00Z"
NO_SECOND_READING = "verificacao"
# the real verification's window without `--start`/`--end`: the last days up to now
WINDOW_DAYS = 30


# ------------------------------------------------------------------------------------------------ the configuration

def read(path) -> dict:
    return json.loads(Path(path).read_bytes().decode("utf-8"))


def language_of(config) -> str:
    v = config.get("language", textos.DEFAULT) if isinstance(config, dict) else textos.DEFAULT
    return v if v in textos.LANGUAGES else textos.DEFAULT


# phase 7 critique: the token formats the mask does not mark as a credential (the fine-grained token of the source
# repository, `<prefixo>_pat_…`; the data platform's one in uppercase, `DAPI…`) and the long hexadecimal key (40 or more)
RAW_SECRET = re.compile(r"(?i)(?<![A-Za-z0-9])(?:[a-z]+_pat_|dapi)[A-Za-z0-9_-]{16,}"
                        r"|(?<![0-9A-Fa-f])[0-9A-Fa-f]{40,}(?![0-9A-Fa-f])")
# a key name that signals a secret, inside a nested value (`modelo.cabecalhos.x-api-key`); `var_*` and
# `variavel_*` are environment variable names, and pass
SECRET_NAME = re.compile(r"(?i)token|senha|segredo|secret|password|passwd|pwd|chave|key|credencia|credential|"
                         r"auth|cookie|bearer")


def _looks_secret(value: str) -> bool:
    """A value the mask replaces with `[credencial]` (a key, a token, a password) or that has the format of a raw
    token (`RAW_SECRET`): the secret never stays here."""
    return "[credencial]" in mascara.Mask().text(value) or bool(RAW_SECRET.search(value))


def _check_text(value, field: str, language: str, errors: list, open_fields: list) -> None:
    if value == TO_CONFIRM:
        open_fields.append(field)
    elif not isinstance(value, str) or not value.strip():
        errors.append(textos.text("configurar.erro.texto", language, campo=field))
    elif _looks_secret(value):
        errors.append(textos.text("configurar.erro.segredo", language, campo=field))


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
    like a secret, a key that looks like a secret (reported as `<chave>`, without the value) and, with `check_names`,
    below the first level, a key with a secret's name and a text as its value (`cabecalhos.x-api-key`). The first level
    has the name check of its own piece."""
    flag = lambda c: errors.append(textos.text("configurar.erro.segredo", language, campo=c))  # noqa: E731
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
                flag(f"{field}.<chave>")
                continue
            sub = f"{field}.{key}"
            if check_names and nested and isinstance(v, str) and v.strip() and SECRET_NAME.search(key) \
                    and not key.lower().startswith(("var_", "variavel_")):
                flag(sub)
                continue
            _secrets_in(v, sub, language, errors, check_names, True)


def _check_telemetry(tel: dict, language: str, errors: list, open_fields: list) -> None:
    """The `telemetry` section in the format the job reads (`fontes/configuracao.check`); the generic adapter's
    mapping by `telemetry-mapping/1` when it comes whole, or the path of its file (relative to the configuration)."""
    if tel.get("adapter") == TO_CONFIRM:
        open_fields.append("telemetry.adapter")
        return
    try:
        c = fontes_configuracao.check(tel, language)
    except fontes_configuracao.ConfigRejected as e:
        errors.append(textos.text("configurar.erro.telemetria", language, motivo=str(e)))
        return
    _secrets_in(c["params"], "telemetry.params", language, errors)
    if c["adapter"] != GENERIC:
        return
    mapping = c["mapping"]
    if mapping == TO_CONFIRM:
        open_fields.append("telemetry.mapping")
    elif isinstance(mapping, dict):
        # the mapping goes whole into the telemetry file: the values are checked (its names are field names)
        _secrets_in(mapping, "telemetry.mapping", language, errors, check_names=False)
        from monitoramento.adaptadores import generico
        try:
            generico.check_mapping(mapping)
        except generico.MappingRejected as e:  # the message names the key, never a value
            errors.append(textos.text("configurar.erro.mapeamento", language, motivo=str(e)))
        else:
            # merge finding: without the surface, the conversation is not in the judge's format and silently drops out of the load
            if not mapping.get("surface"):
                errors.append(textos.text("configurar.erro.mapeamento", language,
                                           motivo=textos.text("configurar.erro.mapeamento_sem_superficie", language)))
    elif not isinstance(mapping, str) or not mapping.strip():
        errors.append(textos.text("configurar.erro.mapeamento", language,
                                   motivo=textos.text("configurar.erro.mapeamento_objeto_ou_arquivo", language)))


def _check_model(mod: dict, language: str, errors: list, open_fields: list) -> None:
    """The `model` section via `modelo.check_config` and, in `api` mode, via the provider's adapter (built without
    calling anything)."""
    if mod.get("mode") not in modelo_mod.MODES:
        errors.append(textos.text("configurar.erro.modelo_modo", language))
        return
    if mod["mode"] == "api":
        if mod.get("provider") == TO_CONFIRM:
            open_fields.append("model.provider")
            return
        if not isinstance(mod.get("provider"), str) or not mod["provider"].strip():
            errors.append(textos.text("configurar.erro.modelo_provedor", language))
            return
    _secrets_in({k: v for k, v in mod.items() if k not in ("mode", "provider")}, "model", language, errors)
    try:
        c = modelo_mod.check_config(mod)
        if c["mode"] == "api":
            modelo_mod.load_adapter(c["provider"], c)
    except ValueError as e:  # the texts of the model and of the adapters never carry a value
        errors.append(textos.text("configurar.erro.modelo", language, motivo=str(e)))


def _check_job_files(config: dict, job: dict, language: str, errors: list, open_fields: list) -> None:
    """The paths, in the place the job reads and outside git, of the files the admin saves: the registry and the
    telemetry with collection on, the model in `api` mode. Null when not used."""
    files = job.get("files")
    if not isinstance(files, dict) or set(files) != set(JOB_FILES):
        errors.append(textos.text("configurar.erro.arquivos_do_job", language, campos=", ".join(JOB_FILES)))
        return
    required = {"roster": telemetry_on(config), "telemetry": telemetry_on(config),
                "model": api_mode(config)}
    for name in JOB_FILES:
        field = f"job.files.{name}"
        if files[name] is None:
            if required[name]:
                errors.append(textos.text("configurar.erro.arquivo_no_job", language, campo=field))
        else:
            _check_text(files[name], field, language, errors, open_fields)


def check_config(config) -> tuple[list[str], list[str]]:
    """(errors, open). The errors already come in the configuration's language; the open fields are the names, in order."""
    language = language_of(config)
    if not isinstance(config, dict) or config.get("schema") != SCHEMA:
        return [textos.text("configurar.erro.esquema", language, esquema=SCHEMA)], []
    errors: list[str] = []
    open_fields: list[str] = []
    if config.get("language", textos.DEFAULT) not in textos.LANGUAGES:
        errors.append(textos.text("configurar.erro.idioma", language))
    sections = {}
    for section, fields in SECTION_TEXT_FIELDS.items():
        s = config.get(section)
        if not isinstance(s, dict):
            errors.append(textos.text("configurar.erro.secao", language, campo=section))
            continue
        sections[section] = s
        for field in fields:
            _check_text(s.get(field), f"{section}.{field}", language, errors, open_fields)
    if "telemetry" in sections:
        _check_telemetry(sections["telemetry"], language, errors, open_fields)
    if "model" in sections:
        _check_model(sections["model"], language, errors, open_fields)
        if api_mode(config) and "platform" in sections:  # the model's credential comes from the vault, by the key's name
            _check_text(sections["platform"].get("model_key"), "platform.model_key", language, errors,
                        open_fields)
    roster = sections.get("roster")
    if roster is not None:
        # phase 5 critique: the job suppresses only below `agregados.K`; a larger minimum would be a promise it does not
        # keep. Until the job reads the value (phase 8), only K passes
        k = roster.get("min_group_size")
        if isinstance(k, bool) or not isinstance(k, int) or k != agregados.K:
            errors.append(textos.text("configurar.erro.grupo_minimo", language, k=agregados.K))
        if roster.get("file") is not None:  # the registry on the configurer's machine, for the real verification
            _check_text(roster["file"], "roster.file", language, errors, open_fields)
    mask_cfg = sections.get("mask")
    if mask_cfg is not None:
        terms = mask_cfg.get("forbidden_terms")
        if not isinstance(terms, list) or not all(isinstance(t, str) and t.strip() for t in terms):
            errors.append(textos.text("configurar.erro.termos", language))
        elif terms:  # phase 5 critique: the terms reach the job through a file outside git, in the place it reads
            terms_file = mask_cfg.get("terms_file_in_job")
            if terms_file != TO_CONFIRM and (not isinstance(terms_file, str) or not terms_file.strip()):
                errors.append(textos.text("configurar.erro.arquivo_dos_termos", language,
                                           campo="mask.terms_file_in_job"))
            else:
                _check_text(terms_file, "mask.terms_file_in_job", language, errors, open_fields)
        # phase 7 critique: the local list reaches the job through a copy in the volume it reads (`--local-list`); with
        # collection on, the path is required. The content has names and does not go through the conversation
        local_list = mask_cfg.get("local_list_in_job")
        if local_list is None:
            if telemetry_on(config):
                errors.append(textos.text("configurar.erro.lista_no_job", language, campo="mask.local_list_in_job"))
        else:
            _check_text(local_list, "mask.local_list_in_job", language, errors, open_fields)
    if not isinstance(config.get("individual_texts"), bool):
        errors.append(textos.text("configurar.erro.textos_individuais", language))
    job = sections.get("job")
    if job is not None:
        if job.get("pause_status") not in PAUSE_STATUSES:
            errors.append(textos.text("configurar.erro.horario", language))
        _check_job_files(config, job, language, errors, open_fields)
    return errors, sorted(open_fields)


def open_job_fields(config) -> list[str]:
    """The open fields without which the job cannot be deployed: the schema, the vault, the salt key, the terms file
    and, with collection or `api` mode on, what they require. With one of them open, `for-job` does not build the
    parameters."""
    _, open_fields = check_config(config)
    return [c for c in open_fields if c in JOB_FIELDS]


def _schema_name(schema: str) -> tuple[str | None, str]:
    """(the top level, the schema): the two-level platform has the name `<nível de cima>.<schema>`."""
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
    - `config`: the keys of `job._config` (the language, the individual texts and the discovery terms);
    - `variables`: the deployment's ones, fixed in it (the schema, the names of the vault and of the salt and model
      keys, the paths of the files in the volume, the individual texts, the language and the schedule). Empty leaves
      the piece out;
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
    job = {"language": config.get("language", textos.DEFAULT), "individual_texts": config["individual_texts"]}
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
                 "individual_texts": "sim" if config["individual_texts"] else "nao", "language": job["language"],
                 "pause_status": config["job"]["pause_status"]}
    parameters = []
    for name in ("catalog", "schema", "secret_store", "salt_key", "forbidden_terms", "roster", "telemetry",
                 "local_list", "model", "model_key", "individual_texts", "language"):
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
    header = {"schema": contrato.SCHEMA_1, "type": "cabecalho",
              "key": {"claude_session": DEMO_SESSION, "surface": "code", "source_level": "N2",
                      "window": {"start": "2026-11-02T10:00:00Z", "end": "2026-11-02T10:30:00Z"}},
              "subagents": [], "missing": [], "gaps": [], "warnings": []}
    turns = [("mensagem_pessoa", "Monte o resumo semanal da planilha de pedidos e me mostre antes de mandar para "
                                 f"{DEMO_IDENTITY}."),
             ("mensagem_condutor", "Pronto: o resumo tem três linhas, com o total no fim. Quer que eu mande?"),
             ("mensagem_pessoa", "Antes de mandar, confira o total da segunda linha contra a planilha.")]
    events = []
    for n, (kind, text) in enumerate(turns, 1):
        ev = {"id": f"E{n:04d}", "type": kind, "at": f"2026-11-02T10:{n:02d}:00Z", "text": text}
        if kind == "mensagem_pessoa":
            ev["via"] = "chat"
        events.append(ev)
    return contrato.convert_1_to_2([header] + events, {
        "bep": "nao", "rung": None, "surface": "code",
        "source": {"type": "sintetico", "adapter": "sintetico", "adapter_version": "1"}})


class DemoSource(interface.Source):
    """The demo source: a closed session of the demo person."""

    NAME = "demo"
    TYPE = "sintetico"
    FILTERS_BY_USER = "sim"

    def list_sessions(self, window, identities):
        if DEMO_IDENTITY not in {i.lower() for i in identities}:
            return []
        return [{"session": DEMO_SESSION, "identity": DEMO_IDENTITY, "surface": "code",
                 "start": "2026-11-02T10:00:00Z", "end": "2026-11-02T10:30:00Z"}]

    def fetch_conversation(self, session):
        return demo_conversation()


def synthetic_judgment(folder: Path, dossier: dict, language: str) -> dict:
    """The demo judgment of a dossier: every behavior `na` (`nao_julgavel`), quoting the person's first speech in
    full. Passes the judge's validator; does not count as a measurement."""
    events = jp.read_events(folder)
    ev = next(e for e in events if jp.is_person_message(jp.from_dossier(e)))
    excerpt = jp.common.visible_text(ev)
    return {"schema": jp.JUDGMENT_SCHEMA, "conversation": dossier["conversation"], "dimension": dossier["dimension"],
            "reading": dossier["reading"], "catalog_version": dossier["catalog_version"],
            "judge_version": dossier["judge_version"],
            "judgments": [{"behavior": c["name"], "finding": textos.text("verificar.achado_sintetico", language),
                           "occurrences": [{"responsible": "pessoa", "verdict": "na", "ref": ev["id"],
                                            "na_reason": "nao_julgavel",
                                            "quotes": [{"ref": ev["id"], "literal_excerpt": excerpt}]}]}
                          for c in dossier["behaviors"]]}


def _close(folder: Path, language: str, output: list[str]) -> bool:
    r = jp.consolidate(folder, no_second_reading=NO_SECOND_READING)
    if r["status"] != "consolidado":
        output.append(textos.text("verificar.fechar_falhou", language, situacao=r["status"]))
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
    return (contrato.utc_text(end - dt.timedelta(days=WINDOW_DAYS)), contrato.utc_text(end))


def _roster_person(config: dict, base, identity, t) -> tuple[dict, int]:
    """(the registry row of the verification's person, how many people are in scope): the one for the given
    `identity`, or the first without a deletion request. The identity never goes into a message."""
    path = Path(config["roster"]["file"])
    if not path.is_absolute() and base is not None:
        path = Path(base) / path
    try:
        people = cadastro.check(cadastro.FileRoster(str(path)).read())
    except cadastro.RosterRejected as e:  # the message says only the person's position
        raise _Stopped(1, t("verificar.real_cadastro_recusado", motivo=str(e)), t("verificar.falhou", passo=1))
    in_scope = [p for p in people if p["erase"] is None]
    if identity is None:
        if not in_scope:
            raise _Stopped(1, t("verificar.real_cadastro_vazio"), t("verificar.falhou", passo=1))
        return in_scope[0], len(in_scope)
    key = identity.strip().lower()
    for p in in_scope:
        if key in {x.strip().lower() for x in [p["identity"], *p["other_identities"]]}:
            return p, len(in_scope)
    raise _Stopped(1, t("verificar.real_identidade_fora"), t("verificar.falhou", passo=1))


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
        raise _Stopped(2, t("verificar.real_falta", campos=", ".join(missing)))
    # phase 7 critique: the local list goes to the mask (the names) and to the leftover check, as in the job; without
    # it, the real conversation would go to the judge with only the default mask
    path = Path(config["mask"]["local_list"])
    if not path.is_absolute() and base is not None:
        path = Path(base) / path
    try:
        local_list = fontes_configuracao.read_local_list(path)
    except ValueError:
        raise _Stopped(1, t("verificar.lista_local_recusada"), t("verificar.falhou", passo=2))
    try:
        monitor = fontes_configuracao.monitor(config["telemetry"], base, language)
    except fontes_configuracao.ConfigRejected as e:
        raise _Stopped(1, t("verificar.real_telemetria_recusada", motivo=str(e)), t("verificar.falhou", passo=1))
    except Exception as e:  # a mapping or folder that cannot be read: only the type, never a value
        raise _Stopped(1, t("verificar.real_telemetria_recusada", motivo=type(e).__name__),
                       t("verificar.falhou", passo=1))
    person, in_scope = _roster_person(config, base, identity, t)
    start, end = _window(window)
    forbidden = _with_person(local_list, person)
    try:
        # phase 7 critique: the probe uses the same identities and the same observation start as the collection
        r = sonda.probe(monitor, [person["identity"], *person["other_identities"]], start, end, language,
                        since=person.get("since"))
        if not r["ok"]:
            raise _Stopped(1, t("verificar.sonda", mensagem=r["message"]), t("verificar.falhou", passo=1))
        source = fonte_telemetria.Adapter(monitor)
        conversations, summary = interface.collect(source, {"start": start, "end": end},
                                                   cadastro.IdentityLink([person]), salt, None, end,
                                                   local_list["names"], forbidden)
    except _Stopped:
        raise
    except Exception as e:  # the source's error may carry an event value: only the type
        raise _Stopped(1, t("verificar.real_fonte_falhou", tipo=type(e).__name__), t("verificar.falhou", passo=1))
    output.append(t("verificar.sonda", mensagem=r["message"]))
    if not conversations and summary["mask_leftovers"]:
        raise _Stopped(1, t("verificar.mascara_sobras", n=summary["mask_leftovers"]), t("verificar.falhou", passo=2))
    return conversations, summary, person, forbidden, in_scope


def _with_person(local_list: dict, person: dict) -> dict:
    """The local list plus the identities of the verification's person (phase 7 critique): the whole e-mail and the
    part before the at sign (`mascara.check` looks for both), and her other identities, as a user. In memory only."""
    ids = [i for i in [person["identity"], *person["other_identities"]] if isinstance(i, str) and i.strip()]
    return {**local_list, "emails": local_list["emails"] + [i for i in ids if "@" in i],
            "users": local_list["users"] + [i for i in ids if "@" not in i]}


def _api_judge(config, model, conversation: list[dict], folder: Path, cid: str, language: str, t) -> list[str]:
    """Step 3 through the company account's model (the sessionless judge of phase 4), on the masked conversation."""
    if model is None:
        mod = (config or {}).get("model") if isinstance(config, dict) else None
        if not isinstance(mod, dict) or mod.get("mode") != "api" or mod.get("provider") in (None, TO_CONFIRM):
            raise _Stopped(2, t("verificar.juiz_api_sem_modelo"))
        try:
            model = modelo_mod.connect(mod)
        except ValueError as e:
            raise _Stopped(1, t("verificar.juiz_api_config", motivo=str(e)), t("verificar.falhou", passo=3))
    cm = modelo_mod.check_config((config or {}).get("model") if isinstance(config, dict) else None)
    try:
        r = mj.judge_conversation(conversation, folder / cid, cid, model, cm["judge_token_budget"], 1,
                               mj.judge_system_prompt(language))
    except modelo_mod.ModelMissingCredential:
        raise _Stopped(1, t("verificar.juiz_api_sem_credencial", variavel=model.variable),
                       t("verificar.falhou", passo=3))
    if r["status"] != "consolidado":
        raise _Stopped(1, t("verificar.juiz_api_parou", situacao=r["status"], chamadas=r["calls"]),
                       t("verificar.falhou", passo=3))
    result = json.loads((folder / cid / jp.RESULT_FILE).read_bytes().decode("utf-8"))
    return [t("verificar.juiz_api", chamadas=r["calls"], tokens=r["tokens"],
              ocorrencias=len(result["occurrences"]))]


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
        raise ValueError(f"judge: um de {', '.join(JUDGES)}")
    language = language_of(config or {})
    t = lambda key, **v: textos.text(key, language, **v)  # noqa: E731
    output = [t("verificar.titulo", modo=t("verificar.modo_real" if real else "verificar.modo_sintetico"))]
    try:
        if judge == "session" and folder is None:  # phase 7 critique: the temporary folder would be removed before the session reads it
            raise _Stopped(2, t("verificar.sessao_sem_pasta"))
        if real:
            if not isinstance(config, dict):
                raise _Stopped(2, t("verificar.real_falta", campos="--config"))
            salt = os.urandom(32)
            conversations, summary, person, forbidden, n_people = _real_collection(config, base, identity, window,
                                                                                   salt, output, t, language)
        else:
            people = cadastro.SinglePersonRoster(DEMO_IDENTITY).read()
            salt = DEMO_SALT
            conversations, summary = interface.collect(DemoSource(), None, cadastro.IdentityLink(people), salt, None,
                                                       CLOSED_UNTIL)
            forbidden, n_people = {"emails": [DEMO_IDENTITY]}, len(people)
        if not conversations:
            raise _Stopped(1, t("verificar.sem_sessao"), t("verificar.falhou", passo=1))
        output.append(t("verificar.sessoes", listadas=summary["listed"], coletadas=summary["collected"]))
        c = conversations[0]
        lines = c["lines"]
        missing = [t(side) for side, ok in
                   (("verificar.lado_pessoa", any(jp.is_person_message(e) for e in lines[1:])),
                    ("verificar.lado_ia", any(jp.is_assistant_message(e) for e in lines[1:])))
                   if not ok]
        if missing:
            raise _Stopped(1, t("verificar.sonda_falta", lado=" e ".join(missing)), t("verificar.falhou", passo=1))
        if not real:
            output.append(t("verificar.sonda_ok"))
        replacements = sum((lines[0].get("mask") or {}).get("counts", {}).values())
        # the demo has the e-mail in the text: with no replacement, the mask did not run. In the real run, it suffices that
        # nothing from the local list or the person remains: the whole e-mail, the part before the at sign and the other
        # identities (phase 7 critique)
        if mascara.check(lines, forbidden) or (not real and not replacements):
            raise _Stopped(1, t("verificar.mascara_falhou"), t("verificar.falhou", passo=2))
        output.append(t("verificar.mascara_ok", trocas=replacements))
        conversation = mj.to_conversation_2(lines, c["person_id"])
        if conversation is None:
            raise _Stopped(1, t("verificar.conversa_fora"), t("verificar.falhou", passo=3))
        temporary = folder is None
        folder = Path(tempfile.mkdtemp(prefix="verificacao-")) if temporary else Path(folder)
        if real and not temporary:  # phase 7 critique: the masked real conversation stays on disk; says where and what to do
            output.append(t("verificar.pasta_fica", pasta=str(folder)))
        try:
            if judge == "api":
                output += _api_judge(config, model, conversation, folder, c["conversation_id"], language, t)
            else:
                dossiers = jp.prepare(conversation, folder, 1, c["conversation_id"])
                if not dossiers:
                    raise _Stopped(1, t("verificar.juiz_sem_gatilho"), t("verificar.falhou", passo=3))
                if judge == "session":
                    return 0, output + [t("verificar.juiz_sessao", dossies=len(dossiers)),
                                        t("verificar.pasta_de_trabalho", pasta=str(folder))]
                for dossier_path in dossiers:
                    dossier = json.loads(dossier_path.read_bytes().decode("utf-8"))
                    target = folder / dossier["output"]
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(json.dumps(synthetic_judgment(folder, dossier, language), ensure_ascii=False,
                                                  indent=1).encode("utf-8"))
                if not _close(folder, language, output):
                    raise _Stopped(1, t("verificar.falhou", passo=3))
                result = json.loads((folder / jp.RESULT_FILE).read_bytes().decode("utf-8"))
                output.append(t("verificar.juiz_sintetico", dossies=len(dossiers),
                                ocorrencias=len(result["occurrences"])))
        finally:
            if temporary:
                shutil.rmtree(folder, ignore_errors=True)
    except _Stopped as p:
        return p.code, output + p.lines
    output += [t("verificar.grupo_minimo", pessoas=n_people, k=agregados.K), t("verificar.ok")]
    return 0, output


def close(folder: Path, config: dict | None = None) -> tuple[int, list[str]]:
    """The end of `session` mode: consolidates what the session wrote in the working folder."""
    language = language_of(config or {})
    output: list[str] = []
    if not _close(Path(folder), language, output):
        return 1, output + [textos.text("verificar.falhou", language, passo=3)]
    result = json.loads((Path(folder) / jp.RESULT_FILE).read_bytes().decode("utf-8"))
    ctx = json.loads((Path(folder) / jp.CONTEXT_FILE).read_bytes().decode("utf-8"))
    return 0, [textos.text("verificar.juiz_sintetico", language, dossies=len(ctx["dossiers"]),
                            ocorrencias=len(result["occurrences"])), textos.text("verificar.ok", language)]


# ------------------------------------------------------------------------------------------------ the command line

def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # the output is read by the session: UTF-8 in any terminal
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="A configuração e a verificação do módulo de pessoas.")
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
        errors, open_fields = check_config(config)
        if errors:
            print(textos.text("configurar.config_erros", language, n=len(errors)))
            for e in errors:
                print(f"- {e}")
            return 1
        if a.command == "for-job":  # phase 5 critique: with an open field, exits with 2
            missing = open_job_fields(config)
            if missing:
                print(textos.text("configurar.para_job_falta", language, campos=", ".join(missing)))
                return 2
            try:
                output = for_job(config, base)
            except ValueError as e:  # a mapping that cannot be read: only the type
                print(textos.text("configurar.para_job_mapeamento", language, tipo=str(e)))
                return 1
            # phase 7 critique: the last guard before printing, over what goes into the volume files (the mapping
            # read from the file did not go through `check`)
            found: list[str] = []
            for name in ("telemetry_file", "model_file"):
                if output[name] is not None:
                    _secrets_in(output[name]["content"], name, language, found, check_names=False)
            if found:
                print(textos.text("configurar.para_job_segredo", language, campo=found[0].split(":", 1)[0]))
                return 1
            print(textos.text("configurar.para_job", language))
            print(json.dumps(output, ensure_ascii=False, indent=1))
            if open_fields:
                print(textos.text("configurar.em_aberto", language, campos=", ".join(open_fields)))
            return 2 if open_fields else 0
        print(textos.text("configurar.config_ok", language))
        print(textos.text("configurar.em_aberto", language, campos=", ".join(open_fields)) if open_fields
              else textos.text("configurar.nada_em_aberto", language))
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

"""The conversation source assembled from the configuration (framework phase 3): the telemetry adapter and the mapping.

The Installation configuration says where the telemetry is, in a `telemetry` key (the format is in `FORMAT.md`, "The
telemetry configuration"):

    {"adapter": "otlp_file" | "generic" | <another from platform/monitoring/adapters/>,
     "params": {...},               # the adapter arguments (the `folder`, the NAMES of the credential variables)
     "mapping": "<file>.json" | {...}}      # generic only: the `telemetry-mapping/1`

From here comes the `telemetry` source (`sources/telemetry.py`) over the chosen adapter: the job lists the sessions of
those in the registry, one identity at a time, and fetches only those. A new destination is a new mapping, with no
new program.

What does not go in: secrets. The credential comes from the environment, by the variable name (the `var_*`
parameters); a parameter that looks like a secret (token, password, key...) makes the configuration be refused,
without stating the value.
"""

from __future__ import annotations

import importlib
import json
import re
import sys
from pathlib import Path

from . import SourceRejected

_PEOPLE = Path(__file__).resolve().parents[1]
_PLATFORM = _PEOPLE.parent
for _p in (_PEOPLE, _PLATFORM):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import texts  # noqa: E402

KEYS = ("adapter", "params", "mapping")
GENERIC = "generic"
_NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")
# phase 7 review: also credential, auth, bearer, pwd, pass, dsn, connection_string, salt, cookie, private and pat
_SECRET = re.compile(r"token|senha|segredo|secret|password|passwd|chave|key|credencia|credential|auth|bearer|pwd|"
                      r"(?<![a-z])pass(?![a-z])|(?<![a-z])dsn(?![a-z])|connection_?string|sal\b|salt|cookie|private|"
                      r"(?<![a-z])pat(?![a-z])", re.I)
# the value of a `var_*` is the NAME of an environment variable, never the secret
_VARIABLE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")
_LOOKS_LIKE_TOKEN = re.compile(r"(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]{20,}")


class ConfigRejected(SourceRejected):
    """The telemetry configuration cannot be used. The message comes from the texts and never carries a value."""


def monitoring_adapters() -> list[str]:
    """The adapters that exist in `platform/monitoring/adapters/`."""
    folder = _PLATFORM / "monitoring" / "adapters"
    return sorted(p.stem for p in folder.glob("*.py") if _NAME.fullmatch(p.stem))


def check(conf, language: str = texts.DEFAULT) -> dict:
    """The checked telemetry configuration: {adapter, params, mapping}."""
    if not isinstance(conf, dict) or not conf.get("adapter"):
        raise ConfigRejected(texts.text("telemetry.config.no_adapter", language,
                                         adapters=", ".join(monitoring_adapters())))
    outside = sorted(set(conf) - set(KEYS))
    if outside:
        raise ConfigRejected(texts.text("telemetry.config.unknown_key", language, keys=", ".join(outside)))
    name = conf["adapter"]
    from monitoring.adapters import RENAMED
    if isinstance(name, str) and name in RENAMED:  # an old name stops, naming the new one; never accepted silently
        raise ConfigRejected(texts.text("telemetry.config.renamed_adapter", language, adapter=name,
                                         new=RENAMED[name]))
    if not isinstance(name, str) or name not in monitoring_adapters():
        raise ConfigRejected(texts.text("telemetry.config.unknown_adapter", language,
                                         adapter=str(name)[:40]))
    params = conf.get("params") or {}
    if not isinstance(params, dict) or not all(isinstance(k, str) for k in params):
        raise ConfigRejected(texts.text("telemetry.config.params_rejected", language,
                                         adapter=name))
    secrets = sorted(k for k in params if _SECRET.search(k) and not k.startswith("var_"))
    if secrets:
        raise ConfigRejected(texts.text("telemetry.config.secret_in_params", language,
                                         keys=", ".join(secrets)))
    variables = sorted(k for k, v in params.items() if k.startswith("var_") and (
        not isinstance(v, str) or not _VARIABLE_NAME.fullmatch(v) or _LOOKS_LIKE_TOKEN.fullmatch(v)))
    if variables:  # the message states the key, never the value
        raise ConfigRejected(texts.text("telemetry.config.variable_rejected", language,
                                         keys=", ".join(variables)))
    mapping = conf.get("mapping")
    if name == GENERIC and mapping is None:
        raise ConfigRejected(texts.text("telemetry.config.no_mapping", language))
    if name != GENERIC and mapping is not None:
        raise ConfigRejected(texts.text("telemetry.config.mapping_only_for_generic", language))
    return {"adapter": name, "params": dict(params), "mapping": mapping}


def _read_mapping(mapping, base) -> dict:
    if isinstance(mapping, dict):
        return mapping
    path = Path(mapping)
    if not path.is_absolute() and base is not None:
        path = Path(base) / path
    return json.loads(path.read_bytes().decode("utf-8"))


def monitor(conf, base=None, language: str = texts.DEFAULT):
    """The monitoring adapter from the configuration. `base` is the folder the relative mapping path starts
    from (that of the configuration file)."""
    c = check(conf, language)
    module = importlib.import_module(f"monitoring.adapters.{c['adapter']}")
    kwargs = dict(c["params"])
    if c["mapping"] is not None:
        kwargs["mapping"] = _read_mapping(c["mapping"], base)
    try:
        return module.Adapter(**kwargs)
    except (TypeError, ValueError):  # a missing, unknown or invalid argument; the message never carries the value
        raise ConfigRejected(texts.text("telemetry.config.params_rejected", language,
                                         adapter=c["adapter"])) from None


def build(conf, base=None, language: str = texts.DEFAULT) -> list:
    """The conversation sources from the configuration: today, `telemetry` over the chosen adapter. Without the key,
    nothing."""
    if conf is None:
        return []
    from . import telemetry
    return [telemetry.Adapter(monitor(conf, base, language))]


def read_local_list(path_) -> dict:
    """The local list of values that must not remain after the mask (`mask.local_list` from the configuration; in
    the job, its copy in the volume, `--local-list`): an object with the keys of `mask.FORBIDDEN_KEYS` (missing
    ones come out empty), each a list of texts. It goes to the collection as the mask's `names` and the check's
    `forbidden`. Outside the format, ValueError, with neither the path nor a value in the message."""
    import mask
    try:
        data = json.loads(Path(path_).read_bytes().decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        raise ValueError("the local list does not read as JSON") from None
    keys = mask.FORBIDDEN_KEYS
    if not isinstance(data, dict) or set(data) - set(keys) or any(
            not isinstance(data.get(k, []), list) or not all(isinstance(x, str) for x in data.get(k, []))
            for k in keys):
        raise ValueError("local list out of format: an object with names, users, emails and organizations, each "
                         "a list of texts")
    return {k: [x for x in data.get(k, []) if x.strip()] for k in keys}


def read(path) -> dict:
    """The telemetry configuration from a JSON file (the whole object, or its `telemetry` key), with the relative
    mapping path already resolved from the file's folder."""
    path_ = Path(path)
    data = json.loads(path_.read_bytes().decode("utf-8"))
    if isinstance(data, dict) and "telemetry" in data:
        data = data["telemetry"]
    if isinstance(data, dict) and isinstance(data.get("mapping"), str) \
            and not Path(data["mapping"]).is_absolute():
        data = {**data, "mapping": str(path_.parent / data["mapping"])}
    return data

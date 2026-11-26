"""The module's output texts, in one place: one file per language in `textos/<language>.json` (`texts/1`).

Every text that the person or the company reads and that the program assembles (the messages from configuration, the
probe, verification and the model, the new descriptions) lives here, by key, and never loose in the source. The source
stays in Portuguese; the translation of the outputs comes through these files.

The `texts/1` format: `{schema, language, texts: {key: text}, <section>: {...}}`.
- **The keys of `texts` are flat,** with the subject in front (`telemetria.sonda.ok`, `modelo.config.modo`,
  `configurar.`, `verificar.`), so each piece adds its own without touching the others'. `{nome}` is the placeholder
  for a value.
- **The sections** (`dashboard`, `dashboard_queries`) are blocks that go whole to one piece (the panel embeds the block
  in the HTML).

The `language` key of the configuration picks the file (`pt`, the default, or `en`). While `en.json` does not exist, or
lacks a key, the Portuguese text applies: the key is accepted, and the output falls back to `pt`.

Imports: standard library only.
"""

from __future__ import annotations

import json
from pathlib import Path

DIR = Path(__file__).resolve().parent / "textos"
SCHEMA = "texts/1"
LANGUAGES = ("pt", "en")
DEFAULT = "pt"
_CACHE: dict = {}


def check_language(language) -> str:
    """The output language, if it is one of `LANGUAGES`; otherwise, ValueError."""
    if language not in LANGUAGES:
        raise ValueError(f"language: um de {', '.join(LANGUAGES)}")
    return language


def language_of(config) -> str:
    """The output language in the configuration (`"language"`), checked. Without the key, `pt`."""
    value = (config or {}).get("language", DEFAULT) if isinstance(config, dict) else DEFAULT
    return check_language(value)


def _read(language: str) -> dict:
    if language not in _CACHE:
        path = DIR / f"{language}.json"
        data = {}
        if path.is_file():
            data = json.loads(path.read_bytes().decode("utf-8"))
            if not isinstance(data, dict) or data.get("schema") != SCHEMA or data.get("language") != language \
                    or not isinstance(data.get("texts"), dict):
                raise ValueError(f"textos/{language}.json não é {SCHEMA}")
        _CACHE[language] = data
    return _CACHE[language]


def load(language: str = DEFAULT) -> dict[str, str]:
    """The flat texts of the language, with Portuguese underneath: a key missing in the requested language comes from
    `pt`."""
    check_language(language)
    texts = {k: v for k, v in _read(DEFAULT).get("texts", {}).items() if isinstance(v, str)}
    if language != DEFAULT:
        texts.update({k: v for k, v in _read(language).get("texts", {}).items() if isinstance(v, str)})
    return texts


def section(name: str, language: str = DEFAULT) -> dict:
    """A whole block (`dashboard`, `dashboard_queries`), with `pt` in place of each key missing in the language."""
    check_language(language)
    merged = dict(_read(DEFAULT).get(name) or {})
    if language != DEFAULT:
        merged.update(_read(language).get(name) or {})
    return merged


def text(key: str, language: str = DEFAULT, **values) -> str:
    """The text for the key in the language (or in `pt`), with the values in place of the `{nome}`. A key that does not
    exist is KeyError: the missing text shows up in the test, not on the screen."""
    template = load(language)[key]
    return template.format(**values) if values else template

"""The module's output texts, in one place: one file per language in `textos/<idioma>.json` (`textos/1`).

Every text that the person or the company reads and that the program assembles (the messages from configuration, the
probe, verification and the model, the new descriptions) lives here, by key, and never loose in the source. The source
stays in Portuguese; the translation of the outputs comes through these files.

The `textos/1` format: `{esquema, idioma, textos: {chave: texto}, <seção>: {...}}`.
- **The keys of `textos` are flat,** with the subject in front (`telemetria.sonda.ok`, `modelo.config.modo`,
  `configurar.`, `verificar.`), so each piece adds its own without touching the others'. `{nome}` is the placeholder
  for a value.
- **The sections** (`painel`, `painel_consultas`) are blocks that go whole to one piece (the panel embeds the block in
  the HTML).

The `idioma` key of the configuration picks the file (`pt`, the default, or `en`). While `en.json` does not exist, or
lacks a key, the Portuguese text applies: the key is accepted, and the output falls back to `pt`.

Imports: standard library only.
"""

from __future__ import annotations

import json
from pathlib import Path

PASTA = Path(__file__).resolve().parent / "textos"
ESQUEMA = "textos/1"
IDIOMAS = ("pt", "en")
PADRAO = "pt"
_CACHE: dict = {}


def conferir_idioma(idioma) -> str:
    """The output language, if it is one of `IDIOMAS`; otherwise, ValueError."""
    if idioma not in IDIOMAS:
        raise ValueError(f"idioma: um de {', '.join(IDIOMAS)}")
    return idioma


def idioma_de(config) -> str:
    """The output language in the configuration (`"idioma"`), checked. Without the key, `pt`."""
    valor = (config or {}).get("idioma", PADRAO) if isinstance(config, dict) else PADRAO
    return conferir_idioma(valor)


def _ler(idioma: str) -> dict:
    if idioma not in _CACHE:
        arq = PASTA / f"{idioma}.json"
        dados = {}
        if arq.is_file():
            dados = json.loads(arq.read_bytes().decode("utf-8"))
            if not isinstance(dados, dict) or dados.get("esquema") != ESQUEMA or dados.get("idioma") != idioma \
                    or not isinstance(dados.get("textos"), dict):
                raise ValueError(f"textos/{idioma}.json não é {ESQUEMA}")
        _CACHE[idioma] = dados
    return _CACHE[idioma]


def carregar(idioma: str = PADRAO) -> dict[str, str]:
    """The flat texts of the language, with Portuguese underneath: a key missing in the requested language comes from
    `pt`."""
    conferir_idioma(idioma)
    textos = {k: v for k, v in _ler(PADRAO).get("textos", {}).items() if isinstance(v, str)}
    if idioma != PADRAO:
        textos.update({k: v for k, v in _ler(idioma).get("textos", {}).items() if isinstance(v, str)})
    return textos


def secao(nome: str, idioma: str = PADRAO) -> dict:
    """A whole block (`painel`, `painel_consultas`), with `pt` in place of each key missing in the language."""
    conferir_idioma(idioma)
    junto = dict(_ler(PADRAO).get(nome) or {})
    if idioma != PADRAO:
        junto.update(_ler(idioma).get(nome) or {})
    return junto


def texto(chave: str, idioma: str = PADRAO, **valores) -> str:
    """The text for the key in the language (or in `pt`), with the values in place of the `{nome}`. A key that does not
    exist is KeyError: the missing text shows up in the test, not on the screen."""
    modelo = carregar(idioma)[chave]
    return modelo.format(**valores) if valores else modelo

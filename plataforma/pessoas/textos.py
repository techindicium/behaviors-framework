"""Os textos de saída que a pessoa ou a empresa lê, num lugar só: `textos/<idioma>.json`.

O código continua em português; o que se mostra (a mensagem da configuração, a da sonda, e o que vier) sai daqui, pela
chave com pontos (`telemetria.sonda.ok`). O idioma vem da configuração (`"idioma"`: `pt`, o padrão, ou `en`); sem o
arquivo do idioma, ou sem a chave nele, cai no `pt` enquanto a tradução não vem.
"""

from __future__ import annotations

import json
from pathlib import Path

PASTA = Path(__file__).resolve().parent / "textos"
IDIOMAS = ("pt", "en")
PADRAO = "pt"
_CACHE: dict = {}


def idioma_de(config) -> str:
    """O idioma das saídas na configuração (`"idioma"`), conferido. Sem a chave, `pt`."""
    valor = (config or {}).get("idioma", PADRAO) if isinstance(config, dict) else PADRAO
    if valor not in IDIOMAS:
        raise ValueError(f"idioma: um de {', '.join(IDIOMAS)}")
    return valor


def _tabela(idioma: str) -> dict:
    if idioma not in _CACHE:
        arquivo = PASTA / f"{idioma}.json"
        _CACHE[idioma] = json.loads(arquivo.read_bytes().decode("utf-8")) if arquivo.is_file() else {}
    return _CACHE[idioma]


def _achar(tabela: dict, chave: str):
    atual = tabela
    for parte in chave.split("."):
        if not isinstance(atual, dict) or parte not in atual:
            return None
        atual = atual[parte]
    return atual if isinstance(atual, str) else None


def texto(chave: str, idioma: str = PADRAO, **valores) -> str:
    """O texto da chave no idioma (ou no `pt`), com os valores no lugar de `{nome}`. Chave que não existe em nenhum
    dos dois é erro do código: `KeyError`."""
    if idioma not in IDIOMAS:
        raise ValueError(f"idioma: um de {', '.join(IDIOMAS)}")
    modelo = _achar(_tabela(idioma), chave)
    if modelo is None:
        modelo = _achar(_tabela(PADRAO), chave)
    if modelo is None:
        raise KeyError(chave)
    return modelo.format(**valores) if valores else modelo

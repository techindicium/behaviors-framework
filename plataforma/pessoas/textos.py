"""Os textos de saída do módulo, num lugar só: um arquivo por idioma em `textos/<idioma>.json` (`textos/1`).

Todo texto que a pessoa ou a empresa lê e que o código monta (as mensagens da configuração e da verificação, as
descrições novas) mora aqui, por chave, e nunca solto no código. O código continua em português; a tradução das
saídas vem por estes arquivos.

A chave `idioma` da configuração escolhe o arquivo (`pt`, o padrão, ou `en`). Enquanto o `en.json` não existir, ou não
tiver uma chave, vale o texto em português: a chave é aceita, e a saída cai em `pt`.

As chaves são planas, com o assunto na frente (`configurar.`, `verificar.`), para cada frente acrescentar as suas sem
mexer nas dos outros.

Imports: só a biblioteca padrão.
"""

from __future__ import annotations

import json
from pathlib import Path

PASTA = Path(__file__).resolve().parent / "textos"
ESQUEMA = "textos/1"
IDIOMAS = ("pt", "en")
PADRAO = "pt"


def conferir_idioma(idioma) -> str:
    """O idioma das saídas, se for um de `IDIOMAS`; senão, ValueError."""
    if idioma not in IDIOMAS:
        raise ValueError(f"idioma: um de {', '.join(IDIOMAS)}")
    return idioma


def _ler(idioma: str) -> dict[str, str]:
    arq = PASTA / f"{idioma}.json"
    if not arq.is_file():
        return {}
    dados = json.loads(arq.read_bytes().decode("utf-8"))
    if not isinstance(dados, dict) or dados.get("esquema") != ESQUEMA or dados.get("idioma") != idioma \
            or not isinstance(dados.get("textos"), dict):
        raise ValueError(f"textos/{idioma}.json não é {ESQUEMA}")
    return {k: v for k, v in dados["textos"].items() if isinstance(k, str) and isinstance(v, str)}


def carregar(idioma: str = PADRAO) -> dict[str, str]:
    """Os textos do idioma, com o português por baixo: a chave que falta no idioma pedido vem do `pt`."""
    conferir_idioma(idioma)
    textos = _ler(PADRAO)
    if idioma != PADRAO:
        textos.update(_ler(idioma))
    return textos


def texto(chave: str, idioma: str = PADRAO, **valores) -> str:
    """O texto da chave, com os valores no lugar dos `{nome}`. A chave que não existe é KeyError: o texto que falta
    aparece no teste, e não na tela."""
    return carregar(idioma)[chave].format(**valores)

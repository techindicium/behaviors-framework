"""Os textos de saída do módulo, num lugar só: um arquivo por idioma em `textos/<idioma>.json` (`textos/1`).

Todo texto que a pessoa ou a empresa lê e que o código monta (as mensagens da configuração, da sonda, da verificação e
do modelo, as descrições novas) mora aqui, por chave, e nunca solto no código. O código continua em português; a
tradução das saídas vem por estes arquivos.

O formato `textos/1`: `{esquema, idioma, textos: {chave: texto}, <seção>: {...}}`.
- **As chaves de `textos` são planas,** com o assunto na frente (`telemetria.sonda.ok`, `modelo.config.modo`,
  `configurar.`, `verificar.`), para cada peça acrescentar as suas sem mexer nas dos outros. `{nome}` é o lugar de um
  valor.
- **As seções** (`painel`, `painel_consultas`) são blocos que vão inteiros a uma peça (o painel embute o bloco no HTML).

A chave `idioma` da configuração escolhe o arquivo (`pt`, o padrão, ou `en`). Enquanto o `en.json` não existir, ou não
tiver uma chave, vale o texto em português: a chave é aceita, e a saída cai em `pt`.

Imports: só a biblioteca padrão.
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
    """O idioma das saídas, se for um de `IDIOMAS`; senão, ValueError."""
    if idioma not in IDIOMAS:
        raise ValueError(f"idioma: um de {', '.join(IDIOMAS)}")
    return idioma


def idioma_de(config) -> str:
    """O idioma das saídas na configuração (`"idioma"`), conferido. Sem a chave, `pt`."""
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
    """Os textos planos do idioma, com o português por baixo: a chave que falta no idioma pedido vem do `pt`."""
    conferir_idioma(idioma)
    textos = {k: v for k, v in _ler(PADRAO).get("textos", {}).items() if isinstance(v, str)}
    if idioma != PADRAO:
        textos.update({k: v for k, v in _ler(idioma).get("textos", {}).items() if isinstance(v, str)})
    return textos


def secao(nome: str, idioma: str = PADRAO) -> dict:
    """Um bloco inteiro (`painel`, `painel_consultas`), com o `pt` no lugar de cada chave que falta no idioma."""
    conferir_idioma(idioma)
    junto = dict(_ler(PADRAO).get(nome) or {})
    if idioma != PADRAO:
        junto.update(_ler(idioma).get(nome) or {})
    return junto


def texto(chave: str, idioma: str = PADRAO, **valores) -> str:
    """O texto da chave no idioma (ou no `pt`), com os valores no lugar dos `{nome}`. A chave que não existe é
    KeyError: o texto que falta aparece no teste, e não na tela."""
    modelo = carregar(idioma)[chave]
    return modelo.format(**valores) if valores else modelo

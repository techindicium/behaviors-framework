"""Command line of the monitoring module (Platform, D55). Only reads; writes nothing.

  python -I plataforma/monitoramento/buscar.py --adaptador <nome> --sessao <id da sessão do Claude>
         --inicio <ISO 8601 com fuso> --fim <ISO 8601 com fuso> [--superficie code|cowork] [--jsonl]
         [--parametros '<JSON com os argumentos do adaptador>']

Without `--jsonl`, prints the whole result in JSON (header, events, level, what was missing). With `--jsonl`, prints the
`conversa/1` file (header on line 1, one event per line). The credential comes from the environment, through the
variables the adapter names. The file adapters receive the folder (and the generic one, the mapping) in `--parametros`,
a JSON object with the adapter arguments (`{"pasta": "...", "mapeamento": {...}}`); a credential never goes there.
Error: the message on standard error and exit status 2; credential refused, exit status 3.
"""

from __future__ import annotations

import argparse
import importlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from monitoramento.interface import ErroDeAutenticacao, ErroDeFonte, buscar_conversa, para_jsonl  # noqa: E402


def carregar_adaptador(nome: str, parametros: dict | None = None):
    if not re.fullmatch(r"[a-z][a-z0-9_]*", nome or ""):
        raise ValueError("nome de adaptador inválido")
    try:
        modulo = importlib.import_module(f"monitoramento.adaptadores.{nome}")
    except ImportError:
        raise ValueError(f"não há o adaptador {nome}") from None
    if not hasattr(modulo, "Adaptador"):
        raise ValueError(f"não há o adaptador {nome}")
    if parametros is not None and not isinstance(parametros, dict):
        raise ValueError("os parâmetros do adaptador são um objeto JSON")
    try:
        return modulo.Adaptador(**(parametros or {}))
    except TypeError:
        raise ValueError(f"parâmetros que o adaptador {nome} não aceita") from None


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Busca uma conversa do Claude na ferramenta de monitoramento.")
    p.add_argument("--adaptador", required=True)
    p.add_argument("--sessao", required=True)
    p.add_argument("--inicio", required=True)
    p.add_argument("--fim", required=True)
    p.add_argument("--superficie", choices=("code", "cowork"))
    p.add_argument("--jsonl", action="store_true")
    p.add_argument("--parametros")
    a = p.parse_args(argv)
    try:
        parametros = json.loads(a.parametros) if a.parametros else None
        resultado = buscar_conversa(carregar_adaptador(a.adaptador, parametros), a.sessao, a.inicio, a.fim,
                                    a.superficie)
        saida = para_jsonl(resultado) if a.jsonl else \
            json.dumps(resultado, ensure_ascii=False, indent=1).encode("utf-8") + b"\n"
    except ErroDeAutenticacao as e:
        sys.stderr.buffer.write(f"Recusado: {e}\n".encode("utf-8"))
        return 3
    except (ErroDeFonte, ValueError) as e:
        sys.stderr.buffer.write(f"Falhou: {e}\n".encode("utf-8"))
        return 2
    sys.stdout.buffer.write(saida)
    return 0


if __name__ == "__main__":
    sys.exit(main())

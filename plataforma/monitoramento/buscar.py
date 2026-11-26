"""Command line of the monitoring module (Platform, D55). Only reads; writes nothing.

  python -I plataforma/monitoramento/buscar.py --adapter <nome> --session <id da sessão do Claude>
         --start <ISO 8601 com fuso> --end <ISO 8601 com fuso> [--surface code|cowork] [--jsonl]
         [--params '<JSON com os argumentos do adaptador>']

Without `--jsonl`, prints the whole result in JSON (header, events, level, what was missing). With `--jsonl`, prints the
`conversation/1` file (header on line 1, one event per line). The credential comes from the environment, through the
variables the adapter names. The file adapters receive the folder (and the generic one, the mapping) in `--params`,
a JSON object with the adapter arguments (`{"folder": "...", "mapping": {...}}`); a credential never goes there.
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

from monitoramento.interface import AuthenticationError, SourceError, fetch_conversation, to_jsonl  # noqa: E402


def load_adapter(name: str, params: dict | None = None):
    if not re.fullmatch(r"[a-z][a-z0-9_]*", name or ""):
        raise ValueError("nome de adaptador inválido")
    try:
        module = importlib.import_module(f"monitoramento.adaptadores.{name}")
    except ImportError:
        raise ValueError(f"não há o adaptador {name}") from None
    if not hasattr(module, "Adapter"):
        raise ValueError(f"não há o adaptador {name}")
    if params is not None and not isinstance(params, dict):
        raise ValueError("os parâmetros do adaptador são um objeto JSON")
    try:
        return module.Adapter(**(params or {}))
    except TypeError:
        raise ValueError(f"parâmetros que o adaptador {name} não aceita") from None


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Busca uma conversa do Claude na ferramenta de monitoramento.")
    p.add_argument("--adapter", required=True)
    p.add_argument("--session", required=True)
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--surface", choices=("code", "cowork"))
    p.add_argument("--jsonl", action="store_true")
    p.add_argument("--params")
    a = p.parse_args(argv)
    try:
        params = json.loads(a.params) if a.params else None
        result = fetch_conversation(load_adapter(a.adapter, params), a.session, a.start, a.end, a.surface)
        output = to_jsonl(result) if a.jsonl else \
            json.dumps(result, ensure_ascii=False, indent=1).encode("utf-8") + b"\n"
    except AuthenticationError as e:
        sys.stderr.buffer.write(f"Recusado: {e}\n".encode("utf-8"))
        return 3
    except (SourceError, ValueError) as e:
        sys.stderr.buffer.write(f"Falhou: {e}\n".encode("utf-8"))
        return 2
    sys.stdout.buffer.write(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())

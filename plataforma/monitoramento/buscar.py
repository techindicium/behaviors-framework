"""Linha de comando do módulo de monitoramento (Plataforma, D55). Só lê; não grava nada.

  python -I plataforma/monitoramento/buscar.py --adaptador <nome> --sessao <id da sessão do Claude>
         --inicio <ISO 8601 com fuso> --fim <ISO 8601 com fuso> [--superficie code|cowork] [--jsonl]

Sem `--jsonl`, imprime o resultado inteiro em JSON (cabeçalho, eventos, nível, o que faltou). Com `--jsonl`, imprime o
arquivo `conversa/1` (cabeçalho na linha 1, um evento por linha). A credencial vem do ambiente, pelas variáveis que o
adaptador diz. Erro: a mensagem na saída de erro e código 2; credencial recusada, código 3.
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


def carregar_adaptador(nome: str):
    if not re.fullmatch(r"[a-z0-9_]+", nome or ""):
        raise ValueError("nome de adaptador inválido")
    try:
        modulo = importlib.import_module(f"monitoramento.adaptadores.{nome}")
    except ImportError:
        raise ValueError(f"não há o adaptador {nome}") from None
    return modulo.Adaptador()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Busca uma conversa do Claude na ferramenta de monitoramento.")
    p.add_argument("--adaptador", required=True)
    p.add_argument("--sessao", required=True)
    p.add_argument("--inicio", required=True)
    p.add_argument("--fim", required=True)
    p.add_argument("--superficie", choices=("code", "cowork"))
    p.add_argument("--jsonl", action="store_true")
    a = p.parse_args(argv)
    try:
        resultado = buscar_conversa(carregar_adaptador(a.adaptador), a.sessao, a.inicio, a.fim, a.superficie)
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

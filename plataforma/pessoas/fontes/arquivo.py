"""The "folder of files" source (M26, front 1b): only for tests and phase 1 (architecture §2.2).

The folder has ready conversations (`*.jsonl`, in `conversa/1` or `conversa/2`) and a `mapa.json` next to them:
`{"<arquivo>.jsonl": "<identidade>", ...}`. The map only lists who is in the registry, and so the source filters by user: a
conversation outside the map, or with an identity outside the given list, is neither listed nor read.

It is never the path for BEP conversations in phase 3: filling it would mean copying by hand the logs from people's computers.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import Fonte, FonteRecusada

MAPA = "mapa.json"


def _ler_jsonl(arquivo: Path) -> list[dict]:
    return [json.loads(l) for l in arquivo.read_bytes().decode("utf-8").splitlines() if l.strip()]


class Adaptador(Fonte):
    NOME = "arquivo"
    TIPO = "conversa_pronta"
    FILTRA_POR_USUARIO = "sim"

    def __init__(self, pasta):
        self.pasta = Path(pasta)
        mapa = self.pasta / MAPA
        if not mapa.is_file():
            raise FonteRecusada(f"a pasta não tem o {MAPA}: sem ele, nenhuma conversa tem dono")
        dados = json.loads(mapa.read_bytes().decode("utf-8"))
        if not isinstance(dados, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in dados.items()):
            raise FonteRecusada(f"o {MAPA} deve ser um objeto arquivo → identidade")
        self._mapa = dados
        self._sessoes: dict[str, Path] = {}

    def listar_sessoes(self, janela, identidades) -> list[dict]:
        """The sessions of the given identities (those in the registry), without content. The `{inicio, fim}` window
        (ISO, UTC), when given, filters by the start of the conversation."""
        aceitas = {str(i).strip().lower() for i in (identidades or [])}
        saida = []
        for nome, identidade in sorted(self._mapa.items()):
            if identidade.strip().lower() not in aceitas:
                continue  # whoever is outside the registry is not listed, counted nor read beyond the header
            arquivo = self.pasta / nome
            if not arquivo.is_file() or arquivo.suffix != ".jsonl" or arquivo.parent != self.pasta:
                continue
            cab = _ler_jsonl(arquivo)[0]
            chave = cab.get("chave") or {}
            inicio = (chave.get("janela") or {}).get("inicio")
            fim = (chave.get("janela") or {}).get("fim")
            if janela and inicio and ((janela.get("inicio") and inicio < janela["inicio"])
                                      or (janela.get("fim") and inicio > janela["fim"])):
                continue
            sessao = str(chave.get("sessao_claude") or arquivo.stem)
            self._sessoes[sessao] = arquivo
            saida.append({"sessao": sessao, "identidade": identidade, "superficie": chave.get("superficie"),
                          "inicio": inicio, "fim": fim})
        return saida

    def buscar_conversa(self, sessao: str) -> list[dict]:
        """The conversation lines of an already listed session (only listed ones: the registry filter comes first)."""
        if sessao not in self._sessoes:
            raise FonteRecusada("sessão não listada: liste as sessões das identidades do cadastro antes de buscar")
        return _ler_jsonl(self._sessoes[sessao])

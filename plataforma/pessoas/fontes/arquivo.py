"""A fonte "pasta de arquivos" (M26, frente 1b): só de teste e da fase 1 (arquitetura §2.2).

A pasta tem conversas prontas (`*.jsonl`, em `conversa/1` ou `conversa/2`) e um `mapa.json` ao lado:
`{"<arquivo>.jsonl": "<identidade>", ...}`. O mapa só lista quem está no cadastro, e por isso a fonte filtra por usuário: uma
conversa fora do mapa, ou de identidade fora da lista dada, não é listada nem lida.

Nunca é o caminho das conversas do BEP na fase 3: enchê-la seria copiar à mão os logs do computador das pessoas.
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
        """As sessões das identidades dadas (as do cadastro), sem conteúdo. A janela `{inicio, fim}` (ISO,
        UTC), quando dada, filtra pelo começo da conversa."""
        aceitas = {str(i).strip().lower() for i in (identidades or [])}
        saida = []
        for nome, identidade in sorted(self._mapa.items()):
            if identidade.strip().lower() not in aceitas:
                continue  # quem está fora do cadastro não é listado, contado nem lido além do cabeçalho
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
        """As linhas da conversa de uma sessão já listada (só as listadas: o filtro do cadastro vem antes)."""
        if sessao not in self._sessoes:
            raise FonteRecusada("sessão não listada: liste as sessões das identidades do cadastro antes de buscar")
        return _ler_jsonl(self._sessoes[sessao])

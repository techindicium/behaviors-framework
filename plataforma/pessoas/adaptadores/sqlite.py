"""Adaptador de teste: as tabelas de pessoas num arquivo SQLite (`sqlite3`, da biblioteca padrão).

Serve aos testes e a quem quer olhar as tabelas sem plataforma de dados. Configuração: {"arquivo", "texto_livre"
(só `nao`)}. Grava cada carga numa transação: ela entra inteira ou nada entra. Da semântica, o SQLite guarda só a
chave primária (não tem comentário); data e data e hora ficam em texto ISO, que se compara e se ordena certo.
"""

from __future__ import annotations

import sqlite3

from tabelas_pessoas import TABELAS, Destino, ErroDoDestino, conferir_config

TIPO = {"texto": "TEXT", "inteiro": "INTEGER", "logico": "INTEGER", "data": "TEXT", "data_hora": "TEXT"}


def _criar(nome: str, colunas, chave) -> str:
    cols = ", ".join(f"{c} {TIPO[t]}" for c, t in colunas)
    return f"CREATE TABLE IF NOT EXISTS {nome} ({cols}, PRIMARY KEY ({', '.join(chave)}))"


def _merge(nome: str, colunas, chave) -> str:
    nomes = [c for c, _ in colunas]
    resto = [c for c in nomes if c not in chave]
    return (f"INSERT INTO {nome} ({', '.join(nomes)}) VALUES ({', '.join('?' for _ in nomes)}) "
            f"ON CONFLICT ({', '.join(chave)}) DO UPDATE SET " + ", ".join(f"{c} = excluded.{c}" for c in resto))


def _linhas(colunas, dados) -> list[tuple]:
    return [tuple(d.get(c) for c, _ in colunas) for d in dados]


class Adaptador(Destino):
    nome = "sqlite"

    def __init__(self, config: dict):
        conferir_config(config)
        self.arquivo = str(config["arquivo"])

    def conectar(self) -> sqlite3.Connection:
        return sqlite3.connect(self.arquivo)

    def preparar(self) -> None:
        """Cria as tabelas que não existem. A de mesmo nome com outras colunas é de outro dono: falha sem apagar.
        Confere todas antes de criar qualquer uma."""
        c = self.conectar()
        try:
            with c:
                for nome, (colunas, _) in TABELAS.items():
                    tem = [r[1].lower() for r in c.execute(f"PRAGMA table_info({nome})")]
                    if tem and tem != [n for n, _ in colunas]:
                        raise ErroDoDestino(f"a tabela {nome} já existe com outras colunas e não é da carga: nada "
                                            "foi apagado")
                for nome, (colunas, chave) in TABELAS.items():
                    c.execute(_criar(nome, colunas, chave))
        finally:
            c.close()

    def ultima_marca(self, fonte: str) -> str | None:
        c = self.conectar()
        try:
            r = c.execute("SELECT marca FROM capacitacao_carga_estado WHERE fonte = ?", (fonte,)).fetchone()
        finally:
            c.close()
        return r[0] if r else None

    def gravar(self, fonte: str, marca: str, carregado_em: str, dados: dict[str, list[dict]],
               recusadas: list[dict]) -> None:
        conversas = [(l["conversa_id"],) for l in dados.get("conversa_julgada", [])]
        c = self.conectar()
        try:
            with c:  # uma transação: tudo ou nada
                if "conversa_julgada" in dados:  # a fonte substitui o que trouxe antes (C1)
                    novas = {cid for (cid,) in conversas}
                    antigas = c.execute("SELECT conversa_id, pessoa_id FROM conversa_julgada WHERE fonte_carga = ?",
                                        (fonte,)).fetchall()
                    c.executemany("DELETE FROM pessoa_nivel_observado WHERE pessoa_id = ?",
                                  sorted({(p,) for cid, p in antigas if cid not in novas}))
                    c.execute("DELETE FROM pessoa_ocorrencia WHERE conversa_id IN "
                              "(SELECT conversa_id FROM conversa_julgada WHERE fonte_carga = ?)", (fonte,))
                    c.execute("DELETE FROM conversa_julgada WHERE fonte_carga = ?", (fonte,))
                c.executemany("DELETE FROM pessoa_ocorrencia WHERE conversa_id = ?", conversas)
                c.execute("DELETE FROM capacitacao_carga_recusada WHERE fonte = ?", (fonte,))
                for nome in ("comportamento_catalogo", "pessoa", "conversa_julgada", "pessoa_ocorrencia"):
                    colunas, chave = TABELAS[nome]
                    c.executemany(_merge(nome, colunas, chave), _linhas(colunas, dados.get(nome, [])))
                colunas, chave = TABELAS["capacitacao_carga_recusada"]
                c.executemany(_merge("capacitacao_carga_recusada", colunas, chave),
                              _linhas(colunas, [{**r, "fonte": fonte, "marca": marca, "carregado_em": carregado_em}
                                                for r in recusadas]))
                for nome in ("pessoa_nivel_observado", "pessoa") if "conversa_julgada" in dados else ():
                    # a pessoa sem conversa julgada sai, com o nível
                    c.execute(f"DELETE FROM {nome} WHERE pessoa_id NOT IN (SELECT pessoa_id FROM conversa_julgada)")
                colunas, chave = TABELAS["capacitacao_carga_estado"]
                c.execute(_merge("capacitacao_carga_estado", colunas, chave),
                          (fonte, marca, sum(len(dados.get(n, [])) for n in ("conversa_julgada", "pessoa_ocorrencia")),
                           len(recusadas), carregado_em))
        except (sqlite3.Error, OverflowError) as e:
            raise ErroDoDestino(f"a gravação não entrou: {type(e).__name__}") from None
        finally:
            c.close()

    def ocorrencias(self, pessoas: list[str]) -> list[dict]:
        colunas = [n for n, _ in TABELAS["pessoa_ocorrencia"][0]]
        c = self.conectar()
        try:
            linhas = []
            for p in pessoas:
                for r in c.execute(f"SELECT {', '.join(colunas)} FROM pessoa_ocorrencia WHERE pessoa_id = ? "
                                   "ORDER BY dia, conversa_id, comportamento, n", (p,)):
                    d = dict(zip(colunas, r))
                    d["conduzida"] = bool(d["conduzida"])
                    linhas.append(d)
        finally:
            c.close()
        return linhas

    def conversas(self, pessoas: list[str]) -> list[dict]:
        c = self.conectar()
        try:
            return [{"pessoa_id": p, "conversa_id": cid, "dia": dia} for p in pessoas
                    for cid, dia in c.execute("SELECT conversa_id, dia FROM conversa_julgada WHERE pessoa_id = ? "
                                              "ORDER BY dia, conversa_id", (p,))]
        finally:
            c.close()

    def gravar_nivel(self, linhas: list[dict]) -> None:
        colunas, chave = TABELAS["pessoa_nivel_observado"]
        c = self.conectar()
        try:
            with c:
                c.executemany(_merge("pessoa_nivel_observado", colunas, chave), _linhas(colunas, linhas))
        except sqlite3.Error as e:
            raise ErroDoDestino(f"o nível observado não entrou: {type(e).__name__}") from None
        finally:
            c.close()

    def aplicar_semantica(self, semantica: dict) -> list[str]:
        """O SQLite não tem comentário: a chave primária já está na criação. Nada a aplicar."""
        return []

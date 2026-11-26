"""Test adapter: the people tables in an SQLite file (`sqlite3`, from the standard library).

It serves the tests and anyone who wants to look at the tables without a data platform. Configuration: {"arquivo",
"texto_livre" (only `nao`)}. It writes each load in a transaction: it goes in whole or nothing goes in. Of the
semantics, SQLite keeps only the primary key (it has no comments); dates and date-times stay as ISO text, which
compares and sorts correctly.
"""

from __future__ import annotations

import sqlite3

from tabelas_pessoas import (ACESSOS, COM_MES, DA_EMPRESA, DERIVADAS_DA_PESSOA, DESCOBERTA, DO_APAGAR, ORIGENS_FASE_1,
                             TABELAS, TABELAS_COM_TEXTO, Destino, ErroDoDestino, conferir_config, de_versao_anterior,
                             tabelas_da_consulta)

TIPO = {"texto": "TEXT", "inteiro": "INTEGER", "logico": "INTEGER", "data": "TEXT", "data_hora": "TEXT",
        "decimal": "REAL"}
LOGICAS = {nome: [c for c, t in colunas if t == "logico"] for nome, (colunas, _) in TABELAS.items()}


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

    def _ler(self, nome: str, onde: str = "", parametros=()) -> list[dict]:
        colunas = [c for c, _ in TABELAS[nome][0]]
        c = self.conectar()
        try:
            linhas = [dict(zip(colunas, r)) for r in c.execute(f"SELECT {', '.join(colunas)} FROM {nome} {onde}",
                                                               parametros)]
        finally:
            c.close()
        for l in linhas:
            for col in LOGICAS[nome]:
                l[col] = None if l[col] is None else bool(l[col])
        return linhas

    def _transacao(self, rotulo: str, passos) -> None:
        c = self.conectar()
        try:
            with c:
                passos(c)
        except (sqlite3.Error, OverflowError) as e:
            raise ErroDoDestino(f"{rotulo}: {type(e).__name__}") from None
        finally:
            c.close()

    def preparar(self) -> None:
        """Creates the tables that do not exist. One with the same name and other columns fails without deleting: it
        belongs to another owner, or to an earlier version of the load (recreate with the admin's OK). Checks all of
        them before creating any."""
        c = self.conectar()
        try:
            with c:
                for nome, (colunas, _) in TABELAS.items():
                    tem = [r[1].lower() for r in c.execute(f"PRAGMA table_info({nome})")]
                    if tem and tem != [n for n, _ in colunas]:
                        if de_versao_anterior(nome, tem):
                            raise ErroDoDestino(f"a tabela {nome} é de uma versão anterior da carga, com outras "
                                                "colunas: recriar com o OK do admin; nada foi apagado")
                        raise ErroDoDestino(f"a tabela {nome} já existe com outras colunas e não é da carga: nada "
                                            "foi apagado")
                for nome, (colunas, chave) in TABELAS.items():
                    c.execute(_criar(nome, colunas, chave))
        finally:
            c.close()

    def ultima_marca(self, fonte: str) -> str | None:
        c = self.conectar()
        try:
            r = c.execute("SELECT mark FROM load_state WHERE source = ?", (fonte,)).fetchone()
        finally:
            c.close()
        return r[0] if r else None

    def gravar(self, fonte: str, marca: str, carregado_em: str, dados: dict[str, list[dict]],
               recusadas: list[dict], substituir: bool = True) -> None:
        conversas = [(l["conversation_id"],) for l in dados.get("judged_conversation", [])]
        troca = substituir and "judged_conversation" in dados

        def passos(c):
            if troca:  # the source replaces what it brought before (C1)
                novas = {cid for (cid,) in conversas}
                antigas = c.execute("SELECT conversation_id, person_id FROM judged_conversation "
                                    "WHERE load_source = ?", (fonte,)).fetchall()
                c.executemany("DELETE FROM person_level WHERE person_id = ?",
                              sorted({(p,) for cid, p in antigas if cid not in novas}))
                c.execute("DELETE FROM person_behavior_observation WHERE conversation_id IN "
                          "(SELECT conversation_id FROM judged_conversation WHERE load_source = ?)", (fonte,))
                c.execute("DELETE FROM judged_conversation WHERE load_source = ?", (fonte,))
            c.executemany("DELETE FROM person_behavior_observation WHERE conversation_id = ?", conversas)
            c.execute("DELETE FROM load_rejected WHERE source = ?", (fonte,))
            for nome in ("behavior_catalog", "person", "judged_conversation", "person_behavior_observation"):
                colunas, chave = TABELAS[nome]
                c.executemany(_merge(nome, colunas, chave), _linhas(colunas, dados.get(nome, [])))
            colunas, chave = TABELAS["load_rejected"]
            c.executemany(_merge("load_rejected", colunas, chave),
                          _linhas(colunas, [{**r, "source": fonte, "mark": marca, "loaded_at": carregado_em}
                                            for r in recusadas]))
            if troca:  # a person from phase 1 sources with no judged conversation is removed, with the level; one from the registry stays
                marcas = ", ".join("?" for _ in ORIGENS_FASE_1)
                c.execute("DELETE FROM person_level WHERE person_id IN (SELECT person_id FROM person "
                          f"WHERE roster_origin IN ({marcas})) AND person_id NOT IN "
                          "(SELECT person_id FROM judged_conversation)", ORIGENS_FASE_1)
                c.execute(f"DELETE FROM person WHERE roster_origin IN ({marcas}) AND person_id NOT IN "
                          "(SELECT person_id FROM judged_conversation)", ORIGENS_FASE_1)
            colunas, chave = TABELAS["load_state"]
            c.execute(_merge("load_state", colunas, chave),
                      (fonte, marca, sum(len(dados.get(n, [])) for n in ("judged_conversation",
                                                                          "person_behavior_observation")),
                       len(recusadas), carregado_em))

        self._transacao("a gravação não entrou", passos)

    def ocorrencias(self, pessoas: list[str]) -> list[dict]:
        linhas = []
        for p in pessoas:
            linhas += self._ler("person_behavior_observation",
                                "WHERE person_id = ? ORDER BY day, conversation_id, behavior, n", (p,))
        return linhas

    def conversas(self, pessoas: list[str]) -> list[dict]:
        c = self.conectar()
        try:
            return [{"person_id": p, "conversation_id": cid, "day": dia} for p in pessoas
                    for cid, dia in c.execute("SELECT conversation_id, day FROM judged_conversation "
                                              "WHERE person_id = ? ORDER BY day, conversation_id", (p,))]
        finally:
            c.close()

    def gravar_nivel(self, linhas: list[dict]) -> None:
        self._gravar_por_merge("person_level", linhas, "o nível observado não entrou")

    def limpar_textos(self, antes_de: str) -> int:
        mudou = []
        self._transacao("a retenção dos textos não entrou", lambda c: mudou.extend(c.execute(
            f"UPDATE {t} SET evidence = NULL, rationale = NULL WHERE day < ? AND "
            "(evidence IS NOT NULL OR rationale IS NOT NULL)", (antes_de,)).rowcount for t in TABELAS_COM_TEXTO))
        return sum(mudou)

    def _gravar_por_merge(self, nome: str, linhas: list[dict], rotulo: str) -> None:
        colunas, chave = TABELAS[nome]
        self._transacao(rotulo, lambda c: c.executemany(_merge(nome, colunas, chave), _linhas(colunas, linhas)))

    # ---- 3b

    def gravar_pessoas(self, linhas: list[dict]) -> None:
        self._gravar_por_merge("person", linhas, "as pessoas do cadastro não entraram")

    def apagar_pessoas(self, pedidos: list[dict], executado_em: str) -> int:
        """No history: SQLite keeps no earlier version of the table; `purge_by` is the delete itself, and so is the
        confirmation. All in one transaction."""
        registrados, limpar = [], set()

        def passos(c):
            colunas, chave = TABELAS["deletion_log"]
            for p in pedidos:
                pid = p["pessoa_id"]
                afetadas = [t for t in DO_APAGAR
                            if c.execute(f"SELECT 1 FROM {t} WHERE person_id = ? LIMIT 1", (pid,)).fetchone()]
                if afetadas:
                    # phase 7: the derived ones (without `person_id`) go into the log and into the history cleanup
                    com_derivadas = afetadas + list(DERIVADAS_DA_PESSOA)
                    if not c.execute("SELECT 1 FROM deletion_log WHERE request_id = ?",
                                     (p["pedido_id"],)).fetchone():  # the log entry before deleting (N1)
                        linha = {"request_id": p["pedido_id"], "requested_on": p["pedido_em"],
                                 "executed_at": executado_em, "affected_tables": ",".join(com_derivadas),
                                 "rows_deleted_at": None,
                                 "purge_by": self.expurgo_ate(executado_em, self.retencao_horas(com_derivadas)),
                                 "purge_confirmed_at": None if self.guarda_historico else executado_em}
                        c.execute(_merge("deletion_log", colunas, chave), _linhas(colunas, [linha])[0])
                        registrados.append(p["pedido_id"])
                    for t in afetadas:
                        if t == ACESSOS:
                            c.execute(f"UPDATE {ACESSOS} SET person_id = NULL WHERE person_id = ?", (pid,))
                        else:
                            c.execute(f"DELETE FROM {t} WHERE person_id = ?", (pid,))
                    limpar.update(com_derivadas)
                # B5: the mark after all the DELETEs (and on the log entry left without it)
                c.execute("UPDATE deletion_log SET rows_deleted_at = ? WHERE request_id = ? "
                          "AND rows_deleted_at IS NULL", (executado_em, p["pedido_id"]))

        self._transacao("o apagar não entrou", passos)
        if limpar and self.guarda_historico:
            self.limpar_historico(sorted(limpar))
        return len(registrados)

    def pendentes_de_expurgo(self) -> list[dict]:
        return self._ler("deletion_log", "WHERE purge_confirmed_at IS NULL ORDER BY request_id")

    def confirmar_expurgo(self, pedido_ids: list[str], em: str) -> None:
        self._transacao("a confirmação do expurgo não entrou", lambda c: c.executemany(
            "UPDATE deletion_log SET purge_confirmed_at = ? WHERE request_id = ?",
            [(em, p) for p in pedido_ids]))

    def individuais(self) -> dict[str, list[dict]]:
        return {t: self._ler(t) for t in ("person", "judged_conversation", "person_behavior_observation")}

    def gravar_agregados(self, meses: list[str], dados: dict[str, list[dict]]) -> None:
        def passos(c):
            for nome in DA_EMPRESA:
                if nome not in dados:
                    continue
                colunas, chave = TABELAS[nome]
                if "month" in [n for n, _ in colunas]:
                    c.executemany(f"DELETE FROM {nome} WHERE month = ?", [(m,) for m in meses])
                else:
                    c.execute(f"DELETE FROM {nome}")
                c.executemany(_merge(nome, colunas, chave), _linhas(colunas, dados[nome]))

        self._transacao("os agregados não entraram", passos)

    def meses_dos_agregados(self) -> list[str]:
        c = self.conectar()
        try:
            return sorted({str(r[0])[:10] for t in COM_MES
                           for r in c.execute(f"SELECT DISTINCT month FROM {t}") if r[0] is not None})
        finally:
            c.close()

    def julgadas(self, conversa_ids: list[str]) -> dict[str, tuple]:
        c = self.conectar()
        try:
            achadas = {}
            for cid in conversa_ids:
                r = c.execute("SELECT judge_version, catalog_version FROM judged_conversation "
                              "WHERE conversation_id = ?", (cid,)).fetchone()
                if r:
                    achadas[cid] = tuple(r)
            return achadas
        finally:
            c.close()

    def registrar_acesso(self, linha: dict) -> None:
        self._gravar_por_merge(ACESSOS, [linha], "o registro do acesso não entrou")

    def acessos(self, pessoa_id: str) -> list[dict]:
        return self._ler(ACESSOS, "WHERE person_id = ? ORDER BY accessed_at, access_id", (pessoa_id,))

    def ler_individual(self, pessoa_id: str, tabelas: list[str]) -> dict[str, list[dict]]:
        return {t: self._ler(t, "WHERE person_id = ?", (pessoa_id,)) for t in tabelas_da_consulta(tabelas)}

    def gravar_custo(self, linhas: list[dict]) -> None:
        self._gravar_por_merge("load_cost", linhas, "o custo não entrou")

    # ---- 3e

    def gravar_ocorrencias_descoberta(self, linhas: list[dict]) -> None:
        self._gravar_por_merge("new_behavior_observation", linhas, "as ocorrências da descoberta não entraram")

    def ocorrencias_descoberta(self) -> list[dict]:
        return self._ler("new_behavior_observation", "ORDER BY variation_id, conversation_id")

    def publicar_descoberta(self, dados: dict[str, list[dict]]) -> None:
        def passos(c):
            for nome in DESCOBERTA:
                colunas, chave = TABELAS[nome]
                c.execute(f"DELETE FROM {nome}")
                c.executemany(_merge(nome, colunas, chave), _linhas(colunas, dados.get(nome, [])))

        self._transacao("a descoberta não foi publicada", passos)

    def descoberta_do_enablement(self) -> dict[str, list[dict]]:
        return {nome: self._ler(nome, "ORDER BY " + ", ".join(TABELAS[nome][1])) for nome in DESCOBERTA}

    def aplicar_semantica(self, semantica: dict) -> list[str]:
        """SQLite has no comments: the primary key is already in the creation. Nothing to apply."""
        return []

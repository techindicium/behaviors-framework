"""Adaptador de teste: as tabelas de pessoas num arquivo SQLite (`sqlite3`, da biblioteca padrão).

Serve aos testes e a quem quer olhar as tabelas sem plataforma de dados. Configuração: {"arquivo", "texto_livre"
(só `nao`)}. Grava cada carga numa transação: ela entra inteira ou nada entra. Da semântica, o SQLite guarda só a
chave primária (não tem comentário); data e data e hora ficam em texto ISO, que se compara e se ordena certo.
"""

from __future__ import annotations

import sqlite3

from tabelas_pessoas import (COM_MES, DA_EMPRESA, DERIVADAS_DA_PESSOA, DESCOBERTA, DO_APAGAR, INDIVIDUAIS, ORIGENS_FASE_1, TABELAS,
                             TABELAS_COM_TEXTO, Destino, ErroDoDestino, conferir_config, de_versao_anterior, tabelas_da_consulta)

ACESSOS = "capacitacao_acesso_individual_registro"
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
        """Cria as tabelas que não existem. A de mesmo nome com outras colunas falha sem apagar: é de outro dono, ou
        de uma versão anterior da carga (recriar com o OK do admin). Confere todas antes de criar qualquer uma."""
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
            r = c.execute("SELECT marca FROM capacitacao_carga_estado WHERE fonte = ?", (fonte,)).fetchone()
        finally:
            c.close()
        return r[0] if r else None

    def gravar(self, fonte: str, marca: str, carregado_em: str, dados: dict[str, list[dict]],
               recusadas: list[dict], substituir: bool = True) -> None:
        conversas = [(l["conversa_id"],) for l in dados.get("conversa_julgada", [])]
        troca = substituir and "conversa_julgada" in dados

        def passos(c):
            if troca:  # a fonte substitui o que trouxe antes (C1)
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
            if troca:  # a pessoa das fontes da fase 1 sem conversa julgada sai, com o nível; a do cadastro fica
                marcas = ", ".join("?" for _ in ORIGENS_FASE_1)
                c.execute("DELETE FROM pessoa_nivel_observado WHERE pessoa_id IN (SELECT pessoa_id FROM pessoa "
                          f"WHERE origem_cadastro IN ({marcas})) AND pessoa_id NOT IN "
                          "(SELECT pessoa_id FROM conversa_julgada)", ORIGENS_FASE_1)
                c.execute(f"DELETE FROM pessoa WHERE origem_cadastro IN ({marcas}) AND pessoa_id NOT IN "
                          "(SELECT pessoa_id FROM conversa_julgada)", ORIGENS_FASE_1)
            colunas, chave = TABELAS["capacitacao_carga_estado"]
            c.execute(_merge("capacitacao_carga_estado", colunas, chave),
                      (fonte, marca, sum(len(dados.get(n, [])) for n in ("conversa_julgada", "pessoa_ocorrencia")),
                       len(recusadas), carregado_em))

        self._transacao("a gravação não entrou", passos)

    def ocorrencias(self, pessoas: list[str]) -> list[dict]:
        linhas = []
        for p in pessoas:
            linhas += self._ler("pessoa_ocorrencia", "WHERE pessoa_id = ? ORDER BY dia, conversa_id, comportamento, n",
                                (p,))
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
        self._gravar_por_merge("pessoa_nivel_observado", linhas, "o nível observado não entrou")

    def limpar_textos(self, antes_de: str) -> int:
        mudou = []
        self._transacao("a retenção dos textos não entrou", lambda c: mudou.extend(c.execute(
            f"UPDATE {t} SET evidencia = NULL, justificativa = NULL WHERE dia < ? AND "
            "(evidencia IS NOT NULL OR justificativa IS NOT NULL)", (antes_de,)).rowcount for t in TABELAS_COM_TEXTO))
        return sum(mudou)

    def _gravar_por_merge(self, nome: str, linhas: list[dict], rotulo: str) -> None:
        colunas, chave = TABELAS[nome]
        self._transacao(rotulo, lambda c: c.executemany(_merge(nome, colunas, chave), _linhas(colunas, linhas)))

    # ---- 3b

    def gravar_pessoas(self, linhas: list[dict]) -> None:
        self._gravar_por_merge("pessoa", linhas, "as pessoas do cadastro não entraram")

    def apagar_pessoas(self, pedidos: list[dict], executado_em: str) -> int:
        """Sem histórico: o SQLite não guarda versão anterior da tabela; o `expurgo_ate` é o próprio apagar, e a
        confirmação também. Tudo numa transação."""
        registrados, limpar = [], set()

        def passos(c):
            colunas, chave = TABELAS["capacitacao_exclusao_registro"]
            for p in pedidos:
                pid = p["pessoa_id"]
                afetadas = [t for t in DO_APAGAR
                            if c.execute(f"SELECT 1 FROM {t} WHERE pessoa_id = ? LIMIT 1", (pid,)).fetchone()]
                if afetadas:
                    # fase 7: as derivadas (sem `pessoa_id`) entram no registro e na limpeza do histórico
                    com_derivadas = afetadas + list(DERIVADAS_DA_PESSOA)
                    if not c.execute("SELECT 1 FROM capacitacao_exclusao_registro WHERE pedido_id = ?",
                                     (p["pedido_id"],)).fetchone():  # o registro antes de apagar (N1)
                        linha = {"pedido_id": p["pedido_id"], "pedido_em": p["pedido_em"],
                                 "executado_em": executado_em, "tabelas_afetadas": ",".join(com_derivadas),
                                 "linhas_apagadas_em": None,
                                 "expurgo_ate": self.expurgo_ate(executado_em, self.retencao_horas(com_derivadas)),
                                 "expurgo_confirmado_em": None if self.guarda_historico else executado_em}
                        c.execute(_merge("capacitacao_exclusao_registro", colunas, chave),
                                  _linhas(colunas, [linha])[0])
                        registrados.append(p["pedido_id"])
                    for t in afetadas:
                        if t == ACESSOS:
                            c.execute(f"UPDATE {ACESSOS} SET pessoa_id = NULL WHERE pessoa_id = ?", (pid,))
                        else:
                            c.execute(f"DELETE FROM {t} WHERE pessoa_id = ?", (pid,))
                    limpar.update(com_derivadas)
                # B5: a marca depois de todos os DELETE (e no registro que ficou sem ela)
                c.execute("UPDATE capacitacao_exclusao_registro SET linhas_apagadas_em = ? WHERE pedido_id = ? "
                          "AND linhas_apagadas_em IS NULL", (executado_em, p["pedido_id"]))

        self._transacao("o apagar não entrou", passos)
        if limpar and self.guarda_historico:
            self.limpar_historico(sorted(limpar))
        return len(registrados)

    def pendentes_de_expurgo(self) -> list[dict]:
        return self._ler("capacitacao_exclusao_registro", "WHERE expurgo_confirmado_em IS NULL ORDER BY pedido_id")

    def confirmar_expurgo(self, pedido_ids: list[str], em: str) -> None:
        self._transacao("a confirmação do expurgo não entrou", lambda c: c.executemany(
            "UPDATE capacitacao_exclusao_registro SET expurgo_confirmado_em = ? WHERE pedido_id = ?",
            [(em, p) for p in pedido_ids]))

    def individuais(self) -> dict[str, list[dict]]:
        return {t: self._ler(t) for t in ("pessoa", "conversa_julgada", "pessoa_ocorrencia")}

    def gravar_agregados(self, meses: list[str], dados: dict[str, list[dict]]) -> None:
        def passos(c):
            for nome in DA_EMPRESA:
                if nome not in dados:
                    continue
                colunas, chave = TABELAS[nome]
                if "mes_ref" in [n for n, _ in colunas]:
                    c.executemany(f"DELETE FROM {nome} WHERE mes_ref = ?", [(m,) for m in meses])
                else:
                    c.execute(f"DELETE FROM {nome}")
                c.executemany(_merge(nome, colunas, chave), _linhas(colunas, dados[nome]))

        self._transacao("os agregados não entraram", passos)

    def meses_dos_agregados(self) -> list[str]:
        c = self.conectar()
        try:
            return sorted({str(r[0])[:10] for t in COM_MES
                           for r in c.execute(f"SELECT DISTINCT mes_ref FROM {t}") if r[0] is not None})
        finally:
            c.close()

    def julgadas(self, conversa_ids: list[str]) -> dict[str, tuple]:
        c = self.conectar()
        try:
            achadas = {}
            for cid in conversa_ids:
                r = c.execute("SELECT versao_juiz, versao_catalogo FROM conversa_julgada WHERE conversa_id = ?",
                              (cid,)).fetchone()
                if r:
                    achadas[cid] = tuple(r)
            return achadas
        finally:
            c.close()

    def registrar_acesso(self, linha: dict) -> None:
        self._gravar_por_merge("capacitacao_acesso_individual_registro", [linha], "o registro do acesso não entrou")

    def acessos(self, pessoa_id: str) -> list[dict]:
        return self._ler("capacitacao_acesso_individual_registro", "WHERE pessoa_id = ? ORDER BY em, acesso_id",
                         (pessoa_id,))

    def ler_individual(self, pessoa_id: str, tabelas: list[str]) -> dict[str, list[dict]]:
        return {t: self._ler(t, "WHERE pessoa_id = ?", (pessoa_id,)) for t in tabelas_da_consulta(tabelas)}

    def gravar_custo(self, linhas: list[dict]) -> None:
        self._gravar_por_merge("capacitacao_carga_custo", linhas, "o custo não entrou")

    # ---- 3e

    def gravar_ocorrencias_descoberta(self, linhas: list[dict]) -> None:
        self._gravar_por_merge("descoberta_ocorrencia", linhas, "as ocorrências da descoberta não entraram")

    def ocorrencias_descoberta(self) -> list[dict]:
        return self._ler("descoberta_ocorrencia", "ORDER BY candidato_id, conversa_id")

    def publicar_descoberta(self, dados: dict[str, list[dict]]) -> None:
        def passos(c):
            for nome in DESCOBERTA:
                colunas, chave = TABELAS[nome]
                c.execute(f"DELETE FROM {nome}")
                c.executemany(_merge(nome, colunas, chave), _linhas(colunas, dados.get(nome, [])))

        self._transacao("a descoberta não foi publicada", passos)

    def descoberta_do_enablement(self) -> dict[str, list[dict]]:
        return {nome: self._ler(nome, f"ORDER BY {TABELAS[nome][1][0]}") for nome in DESCOBERTA}

    def aplicar_semantica(self, semantica: dict) -> list[str]:
        """O SQLite não tem comentário: a chave primária já está na criação. Nada a aplicar."""
        return []

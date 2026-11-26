"""M26, frente 1c: as tabelas de pessoas (D-P23), o dublê SQLite, o adaptador da plataforma (com um executor que só
anota o SQL) e a semântica do módulo. Nada de rede, nada de relógio."""

from __future__ import annotations

import copy
from unittest import mock
import json
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "plataforma" / "pessoas"
sys.path.insert(0, str(PESSOAS))

import catalogo  # noqa: E402
import contrato  # noqa: E402
import custo_rodada  # noqa: E402
import semantica  # noqa: E402
import tabelas_pessoas as tp  # noqa: E402
from adaptadores import databricks, sqlite  # noqa: E402
from fontes import sintetico  # noqa: E402

AGORA = "2026-11-18T12:00:00Z"
CRU = "valor-cru-de-teste"
CAT = catalogo.carregar()


def consolidado():
    return sintetico.generate(5, 3)


class Colunas(unittest.TestCase):
    def test_so_os_cinco_tipos(self):
        for nome, (colunas, chave) in tp.TABELAS.items():
            self.assertTrue({t for _, t in colunas} <= set(tp.TIPOS), nome)
            self.assertTrue(set(chave) <= {c for c, _ in colunas}, nome)

    PROIBIDAS = {"token", "tokens", "texto", "trecho", "achado", "citacoes", "conteudo", "nome", "email", "text",
                 "excerpt", "finding", "citations", "content", "name"}

    def partes(self, tabela) -> set[str]:
        """As partes dos nomes das colunas, separadas por `_` (`bep_context` não é `text`)."""
        return {p for c, _ in tp.TABELAS[tabela][0] for p in c.split("_")}

    def test_judged_conversation_sem_tokens_nem_texto(self):
        self.assertFalse(self.partes("judged_conversation") & self.PROIBIDAS)

    def test_ocorrencia_sem_texto_livre_nem_nivel_no_momento(self):
        self.assertNotIn("level_at_time", [c for c, _ in tp.TABELAS["person_behavior_observation"][0]])
        self.assertFalse(self.partes("person_behavior_observation") & self.PROIBIDAS)

    def test_listas_vao_como_texto_com_virgula(self):
        dados, _ = tp.linhas_da_carga(consolidado(), AGORA, CAT)
        tipo = dict(tp.TABELAS["judged_conversation"][0])["triggered_dimensions"]
        self.assertEqual(tipo, "texto")
        for l in dados["judged_conversation"]:
            self.assertIsInstance(l["triggered_dimensions"], str)
            self.assertTrue(set(l["triggered_dimensions"].split(",")) <= set(contrato.DIMENSIONS))

    def test_vereditos_da_tabela_e_so_confirmadas(self):
        c = consolidado()
        dados, recusadas = tp.linhas_da_carga(c, AGORA, CAT)
        self.assertEqual(recusadas, [])
        self.assertEqual(len(dados["person_behavior_observation"]),
                         sum(1 for l in c if l["type"] == "ocorrencia" and l["confirmed"]))
        self.assertTrue({l["verdict"] for l in dados["person_behavior_observation"]} <= {"practiced", "missed", "na"})


class Recusadas(unittest.TestCase):
    """E1 da 7a: o motivo é um código fechado, nunca a mensagem do validador."""

    def linha_ruim(self, mexer):
        c = consolidado()
        oc = next(l for l in c if l["type"] == "ocorrencia")
        mexer(c, oc)
        return tp.linhas_da_carga(c, AGORA, CAT)

    def test_campo_proibido_vira_codigo_sem_valor_nem_chave(self):
        dados, recusadas = self.linha_ruim(lambda c, oc: oc.update(text=CRU))
        self.assertEqual([r["reason"] for r in recusadas], ["campo_proibido"])
        self.assertNotIn(CRU, json.dumps([dados, recusadas]))

    def test_chave_desconhecida_nao_vai_a_tabela(self):
        _, recusadas = self.linha_ruim(lambda c, oc: oc.update({"nome_de_alguem_" + CRU: 1}))
        self.assertEqual([r["reason"] for r in recusadas], ["campo_fora_da_lista"])
        self.assertNotIn(CRU, json.dumps(recusadas))

    def test_cada_mensagem_do_validador_tem_codigo(self):
        casos = {
            "nao_e_objeto": lambda c, oc: c.append(None),
            "tipo_desconhecido": lambda c, oc: oc.update(type="outro"),
            "falta_campo": lambda c, oc: oc.pop("ref"),
            "fora_do_formato": lambda c, oc: oc.update(ref="evento-1"),
            "sem_conversa": lambda c, oc: oc.update(conversation_id="e" * 64),
            "pessoa_diferente": lambda c, oc: oc.update(person_id="d" * 64),
            "ocorrencia_repetida": lambda c, oc: c.append(dict(oc)),
            "false_sem_clausula": lambda c, oc: oc.update(verdict="false", clause_id=None, na_reason=None),
            "na_sem_motivo": lambda c, oc: oc.update(verdict="na", na_reason=None, clause_id=None),
            "motivo_fora_de_na": lambda c, oc: oc.update(verdict="true", na_reason="escopo", clause_id=None),
        }
        for codigo, mexer in casos.items():
            with self.subTest(codigo):
                _, recusadas = self.linha_ruim(mexer)
                self.assertIn(codigo, {r["reason"] for r in recusadas})
                self.assertTrue({r["reason"] for r in recusadas} <= set(tp.MOTIVOS))

    def test_conversa_repetida_e_ocorrencias_da_recusada(self):
        def mexer(c, oc):
            conv = next(l for l in c if l["type"] == "conversa" and l["conversation_id"] == oc["conversation_id"])
            c.append(dict(conv))
        dados, recusadas = self.linha_ruim(mexer)
        motivos = {r["reason"] for r in recusadas}
        self.assertEqual(motivos, {"conversa_repetida", "conversa_recusada"})
        alvo = next(l for l in consolidado() if l["type"] == "ocorrencia")["conversation_id"]
        self.assertNotIn(alvo, {l["conversation_id"] for l in dados["person_behavior_observation"]})
        # C2: as duas linhas da conversa repetida saem; ela não conta na janela sem as ocorrências
        self.assertNotIn(alvo, {l["conversation_id"] for l in dados["judged_conversation"]})
        self.assertEqual(sum(1 for r in recusadas if r["reason"] == "conversa_repetida"), 2)

    def test_behavior_fora_do_catalogo(self):
        """C3: a forma certa não basta; o par (behavior, dimensão) tem de estar no catálogo da carga."""
        nome = "pessoa-" + CRU
        for mexer in (lambda c, oc: oc.update(behavior=nome),
                      lambda c, oc: oc.update(dimension=next(d for d in contrato.DIMENSIONS if d != oc["dimension"]))):
            with self.subTest():
                dados, recusadas = self.linha_ruim(mexer)
                self.assertEqual([r["reason"] for r in recusadas], ["behavior_fora_do_catalogo"])
                self.assertNotIn(CRU, json.dumps([dados, recusadas]))

    def test_nenhuma_chave_repetida(self):
        """C5: o dublê engole a chave repetida (`ON CONFLICT`), e o `MERGE` da plataforma falha com ela. As linhas
        da carga nunca a trazem, nem com linhas ruins no meio."""
        import job
        _, ruins = job.ler_entrada(RAIZ / "testes" / "fixtures" / "pessoas" / "consolidado-1c.jsonl")
        repetida = consolidado()
        repetida += [dict(l) for l in repetida[:4]]
        for c in (consolidado(), sintetico.generate(11, 40), ruins, repetida):
            dados, _ = tp.linhas_da_carga(c, AGORA, CAT)
            for nome, linhas in dados.items():
                chave = tp.TABELAS[nome][1]
                chaves = [tuple(l[k] for k in chave) for l in linhas]
                self.assertEqual(len(chaves), len(set(chaves)), nome)

    def test_mensagem_desconhecida_vira_outro(self):
        self.assertEqual(tp.codigo_do_motivo("linha 3: algo novo " + CRU), "outro")


class Sqlite(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.arquivo = self.pasta / "t.db"
        self.d = sqlite.Adaptador({"arquivo": self.arquivo, "texto_livre": "nao"})
        self.d.preparar()

    def tearDown(self):
        shutil.rmtree(self.pasta, ignore_errors=True)

    def contar(self) -> dict:
        c = sqlite3.connect(str(self.arquivo))
        try:
            return {n: c.execute(f"SELECT COUNT(*) FROM {n}").fetchone()[0] for n in tp.TABELAS}
        finally:
            c.close()

    def test_merge_idempotente(self):
        dados, recusadas = tp.linhas_da_carga(consolidado(), AGORA, CAT)
        self.d.gravar("sintetico", "m1", AGORA, dados, recusadas)
        antes = self.contar()
        self.d.gravar("sintetico", "m1", AGORA, copy.deepcopy(dados), recusadas)
        self.assertEqual(self.contar(), antes)
        self.assertEqual(antes["person"], 3)
        self.assertEqual(self.d.ultima_marca("sintetico"), "m1")

    def test_ocorrencias_antigas_da_conversa_saem(self):
        dados, _ = tp.linhas_da_carga(consolidado(), AGORA, CAT)
        self.d.gravar("sintetico", "m1", AGORA, dados, [])
        alvo = dados["person_behavior_observation"][0]["conversation_id"]
        dados["person_behavior_observation"] = [o for o in dados["person_behavior_observation"]
                                                if o["conversation_id"] != alvo]
        self.d.gravar("sintetico", "m2", AGORA, dados, [])
        self.assertEqual([o for o in self.d.ocorrencias([dados["person"][0]["person_id"]])
                          if o["conversation_id"] == alvo], [])

    def linhas_de(self, tabela, pessoa) -> list:
        c = sqlite3.connect(str(self.arquivo))
        try:
            return c.execute(f"SELECT * FROM {tabela} WHERE person_id = ?", (pessoa,)).fetchall()
        finally:
            c.close()

    def nivel(self, pessoa):
        self.d.gravar_nivel([{"person_id": pessoa, "computed_on": "2026-10-01", "observed_level": 1,
                              "sample_status": "completa", "conversations_in_window": 6, "rule_version": "1",
                              "catalog_version": "x", "team_id_at_time": None, "loaded_at": AGORA}])

    def test_a_fonte_substitui_o_que_trouxe_antes(self):
        """C1: a conversa que não vem mais na entrada sai da conversa julgada, das ocorrências e do nível; a pessoa
        sem nenhuma conversa sai inteira. A outra fonte não é tocada."""
        dados, _ = tp.linhas_da_carga(consolidado(), AGORA, CAT, "entrada")
        outra, _ = tp.linhas_da_carga(sintetico.generate(9, 2), AGORA, CAT, "sintetico")
        self.d.gravar("sintetico", "s1", AGORA, outra, [])
        self.d.gravar("entrada", "m1", AGORA, dados, [])
        p1, p2 = dados["person"][0]["person_id"], dados["person"][1]["person_id"]
        for p in (p1, p2):
            self.nivel(p)
        sai = next(l["conversation_id"] for l in dados["judged_conversation"] if l["person_id"] == p1
                   and any(o["conversation_id"] == l["conversation_id"] for o in dados["person_behavior_observation"]))
        nova, _ = tp.linhas_da_carga([l for l in consolidado() if l["conversation_id"] != sai and l["person_id"] != p2],
                                     AGORA, CAT, "entrada")
        antes_outra = self.contar()["judged_conversation"] - len(dados["judged_conversation"])
        self.d.gravar("entrada", "m2", AGORA, nova, [])
        self.assertNotIn(sai, {r[0] for r in self.linhas_de("judged_conversation", p1)})
        self.assertEqual([o for o in self.d.ocorrencias([p1]) if o["conversation_id"] == sai], [])
        self.assertEqual(self.linhas_de("person_level", p1), [])  # o job o recalcula no `em`
        for tabela in ("person", "judged_conversation", "person_behavior_observation", "person_level"):
            self.assertEqual(self.linhas_de(tabela, p2), [], tabela)
        self.assertEqual(self.contar()["judged_conversation"] - len(nova["judged_conversation"]), antes_outra)

    def test_recusadas_da_fonte_sao_trocadas(self):
        self.d.gravar("entrada", "m1", AGORA, {}, [{"line": 3, "reason": "outro"}])
        self.d.gravar("entrada", "m2", AGORA, {}, [{"line": 5, "reason": "falta_campo"}])
        c = sqlite3.connect(str(self.arquivo))
        try:
            self.assertEqual(c.execute("SELECT mark, line, reason FROM load_rejected").fetchall(),
                             [("m2", 5, "falta_campo")])
        finally:
            c.close()

    def test_tabela_de_outro_dono_falha_sem_apagar(self):
        c = sqlite3.connect(str(self.pasta / "outro.db"))
        with c:
            c.execute("CREATE TABLE person (x TEXT)")
            c.execute("INSERT INTO person VALUES ('dela')")
        c.close()
        d = sqlite.Adaptador({"arquivo": self.pasta / "outro.db"})
        with self.assertRaises(tp.ErroDoDestino):
            d.preparar()
        c = sqlite3.connect(str(self.pasta / "outro.db"))
        try:
            self.assertEqual(c.execute("SELECT x FROM person").fetchall(), [("dela",)])
        finally:
            c.close()

    def test_nao_aceita_texto_livre(self):
        for valor in ("sim", "s", True):
            with self.assertRaises(ValueError):
                sqlite.Adaptador({"arquivo": self.arquivo, "texto_livre": valor})


def pessoa_do_cadastro(pid: str, time_id: str = "time-a") -> dict:
    return {"person_id": pid, "team_id": time_id, "observed_since": "2026-10-01",
            "roster_origin": "instalacao",
            "updated_at": AGORA}


class Sqlite3b(unittest.TestCase):
    """3b: a `person` da §6.1, a versão anterior, o apagar, os agregados, a idempotência, os acessos e o custo."""

    setUp, tearDown, contar, linhas_de, nivel = Sqlite.setUp, Sqlite.tearDown, Sqlite.contar, Sqlite.linhas_de, \
        Sqlite.nivel

    def test_a_pessoa_do_cadastro_fica_sem_conversa(self):
        dados, _ = tp.linhas_da_carga(consolidado(), AGORA, CAT, "entrada")
        cad = "c" * 64
        self.d.gravar_pessoas([pessoa_do_cadastro(cad)])
        self.d.gravar("entrada", "m1", AGORA, dados, [])
        self.d.gravar("entrada", "m2", AGORA, {"person": [], "judged_conversation": [], "person_behavior_observation": []}, [])
        # a das fontes da fase 1 saiu com a última conversa; a do cadastro ficou
        self.assertEqual([r[0] for r in self.linhas_de("person", cad)], [cad])
        self.assertEqual(self.contar()["person"], 1)
        for l in dados["person"]:
            self.assertIn(l["roster_origin"], tp.ORIGENS_FASE_1)
            self.assertIsNone(l["observed_since"])

    def test_versao_anterior_da_carga_falha_sem_apagar(self):
        """Os nomes em inglês ainda não têm versão anterior (`VERSOES_ANTERIORES` vazio): uma de mentira prova a
        regra."""
        arquivo = self.pasta / "velho.db"
        velhas = ("person_id", "aceite_ref", "team_id", "origem", "loaded_at")
        c = sqlite3.connect(str(arquivo))
        with c:
            c.execute(f"CREATE TABLE person ({', '.join(v + ' TEXT' for v in velhas)})")
            c.execute("INSERT INTO person VALUES ('p', 'R1-2026-11-18', NULL, 'teste_r2', 'x')")
        c.close()
        with mock.patch.dict(tp.VERSOES_ANTERIORES, {"person": velhas}), \
                self.assertRaises(tp.ErroDoDestino) as e:
            sqlite.Adaptador({"arquivo": arquivo}).preparar()
        self.assertIn("versão anterior da carga", str(e.exception))
        c = sqlite3.connect(str(arquivo))
        try:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM person").fetchone()[0], 1)
        finally:
            c.close()

    def test_o_apagar_tira_as_linhas_de_rodadas_anteriores(self):
        """O pedido da 7a: a pessoa tem linhas de duas rodadas antigas (duas marcas) e pede para apagar."""
        dados, _ = tp.linhas_da_carga(consolidado(), AGORA, CAT, "manual")
        p = dados["person"][0]["person_id"]
        primeira = {t: [l for l in dados[t] if l["person_id"] == p] for t in dados}
        self.d.gravar("manual", "r1", AGORA, primeira, [], substituir=False)
        self.d.gravar("manual", "r2", "2026-11-19T12:00:00Z", dados, [], substituir=False)
        self.nivel(p)
        outro = dados["person"][1]["person_id"]
        acesso = {"access_id": "d" * 32, "person_id": p, "reader_role": "enablement", "reader_ref": "leitor-1",
                  "reason": tp.MOTIVO_CONSULTA, "request_ref": "pedido-1", "tables_read": "person",
                  "accessed_at": AGORA}
        self.d.registrar_acesso(acesso)
        self.d.registrar_acesso({**acesso, "access_id": "e" * 32, "person_id": outro})
        n = self.d.apagar_pessoas([{"pessoa_id": p, "pedido_id": "a" * 32, "pedido_em": "2026-11-20"}],
                                  "2026-11-21T06:00:00Z")
        self.assertEqual(n, 1)
        for t in tp.INDIVIDUAIS:
            self.assertEqual(self.linhas_de(t, p), [], t)
        self.assertNotEqual(self.linhas_de("judged_conversation", outro), [])
        c = sqlite3.connect(str(self.arquivo))
        try:
            registro = c.execute("SELECT * FROM deletion_log").fetchall()
            acessos = c.execute("SELECT access_id, person_id FROM individual_access_log "
                                "ORDER BY access_id").fetchall()
        finally:
            c.close()
        # B2: o SQLite não guarda histórico; o expurgo é o próprio apagar, e já sai confirmado; B5: a marca das
        # linhas apagadas, na mesma transação
        self.assertFalse(self.d.guarda_historico)
        # fase 7: as derivadas (a descoberta e os agregados com mês) entram no registro
        self.assertEqual(registro, [("a" * 32, "2026-11-20", "2026-11-21T06:00:00Z",
                                     "person,judged_conversation,person_behavior_observation,person_level,"
                                     "individual_access_log," + ",".join(tp.DERIVADAS_DA_PESSOA),
                                     "2026-11-21T06:00:00Z",
                                     "2026-11-21T06:00:00Z", "2026-11-21T06:00:00Z")])
        self.assertEqual(self.d.pendentes_de_expurgo(), [])
        self.assertNotIn(p, json.dumps(registro))
        # B1: a linha do acesso fica como prova, sem o pseudônimo; a de outra pessoa não muda
        self.assertEqual(acessos, [("d" * 32, None), ("e" * 32, outro)])
        self.assertEqual(self.d.acessos(p), [])
        # de novo: nada a tirar, nada a registrar
        self.assertEqual(self.d.apagar_pessoas([{"pessoa_id": p, "pedido_id": "b" * 32, "pedido_em": "2026-11-20"}],
                                               "2026-11-22T06:00:00Z"), 0)

    def test_sem_substituir_nada_sai(self):
        dados, _ = tp.linhas_da_carga(consolidado(), AGORA, CAT, "manual")
        um = dados["judged_conversation"][:1]
        self.d.gravar("manual", "r1", AGORA, dados, [], substituir=False)
        self.d.gravar("manual", "r2", AGORA, {"person": [], "judged_conversation": um, "person_behavior_observation": []}, [],
                      substituir=False)
        self.assertEqual(self.contar()["judged_conversation"], len(dados["judged_conversation"]))

    def test_individuais_julgadas_e_agregados(self):
        dados, _ = tp.linhas_da_carga(consolidado(), AGORA, CAT, "entrada")
        self.d.gravar("entrada", "m1", AGORA, dados, [])
        ind = self.d.individuais()
        self.assertEqual({t: len(v) for t, v in ind.items()},
                         {t: len(dados[t]) for t in ("person", "judged_conversation", "person_behavior_observation")})
        self.assertTrue(all(isinstance(o["guided"], bool) for o in ind["person_behavior_observation"]))
        c0 = dados["judged_conversation"][0]
        self.assertEqual(self.d.julgadas([c0["conversation_id"], "nao-existe"]),
                         {c0["conversation_id"]: (c0["judge_version"], c0["catalog_version"])})
        linha = {c: None for c, _ in tp.TABELAS["company_coverage"][0]}

        def cob(mes, grupo):
            return dict(linha, group_type="empresa", group_code=grupo, month=mes, suppressed=False, written_at=AGORA)

        self.d.gravar_agregados(["2026-10-31", "2026-11-30"], {"company_coverage": [cob("2026-10-31", "a"),
                                                                                          cob("2026-11-30", "a")]})
        self.d.gravar_agregados(["2026-11-30"], {"company_coverage": [cob("2026-11-30", "b")]})
        c = sqlite3.connect(str(self.arquivo))
        try:
            self.assertEqual(c.execute("SELECT month, group_code FROM company_coverage ORDER BY month").fetchall(),
                             [("2026-10-31", "a"), ("2026-11-30", "b")])
        finally:
            c.close()

    def test_acessos_consulta_e_custo(self):
        dados, _ = tp.linhas_da_carga(consolidado(), AGORA, CAT, "entrada")
        self.d.gravar("entrada", "m1", AGORA, dados, [])
        p = dados["person"][0]["person_id"]
        acesso = {"access_id": "d" * 32, "person_id": p, "reader_role": "enablement", "reader_ref": "leitor-1",
                  "reason": tp.MOTIVO_CONSULTA, "request_ref": "pedido-1", "tables_read": "person",
                  "accessed_at": AGORA}
        self.d.registrar_acesso(acesso)
        self.assertEqual(self.d.acessos(p), [acesso])
        self.assertEqual(self.d.acessos("outra"), [])
        lido = self.d.ler_individual(p, ["person", "judged_conversation"])
        self.assertEqual(len(lido["person"]), 1)
        self.assertTrue(all(l["person_id"] == p for l in lido["judged_conversation"]))
        # R3 da 7a: o destino é a última porta; tabela fora da lista não se lê
        for errado in (["individual_access_log"], ["person", "load_cost"], [],
                       "person"):
            with self.subTest(errado), self.assertRaises(tp.ErroDoDestino):
                self.d.ler_individual(p, errado)
        # 3b-custo (Y1): só o mês (mês × etapa × modelo), idempotente pela chave
        restrito = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, restrito, True)
        uso = [{"dimensao": "d1", "modelo": "modelo-a", "tokens_entrada": 100, "tokens_saida": 10}]
        custo_rodada.acumular(restrito, "2026-11-10T09:00:00Z", [f"p{i}" for i in range(5)],
                              {"conversas": 3, "fora_por_teto": 1, "fora_por_orcamento": 0}, uso)
        linhas = custo_rodada.publicar(restrito, "2026-12-08T09:00:00Z", None)
        self.d.gravar_custo(linhas)
        self.d.gravar_custo(linhas)
        self.assertEqual(self.contar()["load_cost"], 2)


class Anotador:
    """Executor que só anota o SQL e as visões temporárias; nenhuma tabela existe."""

    def __init__(self):
        self.sql_feito, self.temporarias = [], {}

    def sql(self, texto, parametros=None):
        self.sql_feito.append((texto, parametros))
        return []

    def fonte_temporaria(self, nome, colunas, linhas):
        self.temporarias[nome] = linhas


class Plataforma(unittest.TestCase):
    def setUp(self):
        self.ex = Anotador()
        self.d = databricks.Adaptador({"catalogo": "cat_teste", "schema": "sch_teste", "texto_livre": "nao"}, self.ex)

    def test_os_meses_dos_agregados_sem_repetir(self):
        """Fase 7: os `month` já publicados nas três tabelas da empresa com mês, numa leitura só."""
        import datetime as dt

        class Meses(Anotador):
            def sql(self, texto, parametros=None):
                super().sql(texto, parametros)
                return [(dt.date(2026, 11, 30),), ("2026-10-31",), (None,), (dt.date(2026, 11, 30),)]
        self.ex = Meses()
        self.d = databricks.Adaptador({"catalogo": "cat_teste", "schema": "sch_teste"}, self.ex)
        self.assertEqual(self.d.meses_dos_agregados(), ["2026-10-31", "2026-11-30"])
        (texto, parametros), = self.ex.sql_feito
        self.assertIsNone(parametros)
        for t in tp.COM_MES:
            self.assertIn(f"SELECT DISTINCT month FROM `cat_teste`.`sch_teste`.`{t}`", texto)

    def test_nao_aceita_texto_livre(self):
        with self.assertRaises(ValueError):
            databricks.Adaptador({"catalogo": "c", "schema": "s", "texto_livre": "sim"}, self.ex)

    def test_nomes_invalidos_recusados(self):
        with self.assertRaises(ValueError):
            databricks.Adaptador({"catalogo": "c; DROP", "schema": "s"}, self.ex)

    def test_nenhum_valor_de_linha_no_sql(self):
        self.d.preparar()
        dados, _ = tp.linhas_da_carga(consolidado(), AGORA, CAT)
        self.d.gravar("sintetico", "m1", AGORA, dados, [{"line": 1, "reason": "outro"}])
        texto = "\n".join(t for t, _ in self.ex.sql_feito)
        for l in dados["person_behavior_observation"] + dados["judged_conversation"]:
            self.assertNotIn(l["conversation_id"], texto)
            self.assertNotIn(l["person_id"], texto)
        self.assertIn("MERGE INTO `cat_teste`.`sch_teste`.`person_behavior_observation`", texto)
        self.assertEqual(len(self.ex.temporarias["pessoas_carga_person_behavior_observation"]), len(dados["person_behavior_observation"]))

    def com_antigas(self, antigas, com_conversa=(), no_nivel=(), na_pessoa=()):
        """Um executor que responde às leituras da C1: as conversas antigas da fonte e as pessoas de cada tabela
        (`na_pessoa` são as das fontes da fase 1; a do cadastro nunca sai por falta de conversa)."""
        class Respostas(Anotador):
            def sql(self, texto, parametros=None):
                super().sql(texto, parametros)
                if texto.startswith("SELECT conversation_id, person_id FROM"):
                    return list(antigas)
                if texto.startswith("SELECT person_id FROM") and "roster_origin IN" in texto:
                    self.origens = parametros
                    return [(p,) for p in na_pessoa]
                if texto.startswith("SELECT DISTINCT person_id FROM"):
                    alvo = texto.split("`")[-2]
                    return [(p,) for p in {"judged_conversation": com_conversa, "person_level": no_nivel,
                                           "person": na_pessoa}[alvo]]
                return []
        self.ex = Respostas()
        self.d = databricks.Adaptador({"catalogo": "cat_teste", "schema": "sch_teste"}, self.ex)

    def test_ordem_da_gravacao_estado_por_ultimo(self):
        """C1 sem `DELETE` com subconsulta: as retiradas vêm de leituras simples e saem por `MERGE ... DELETE`."""
        dados, _ = tp.linhas_da_carga(consolidado(), AGORA, CAT, "sintetico")
        nova = dados["judged_conversation"][0]
        self.com_antigas([("c-velha", "p-velha"), (nova["conversation_id"], nova["person_id"])],
                         com_conversa=[nova["person_id"]], no_nivel=["p-velha", nova["person_id"]],
                         na_pessoa=["p-velha"])
        self.d.gravar("sintetico", "m1", AGORA, dados, [])
        textos = [t for t, _ in self.ex.sql_feito]
        self.assertFalse(any(t.startswith("DELETE") and "SELECT" in t for t in textos))
        apagar = [t.split(" AS t")[0].split("`")[-2] for t in textos if t.endswith("WHEN MATCHED THEN DELETE")]
        # o nível de quem perde conversa, as ocorrências antigas, as das que chegam, e quem ficou sem conversa
        self.assertEqual(apagar, ["person_level", "person_behavior_observation", "person_behavior_observation",
                                  "person_level", "person"])
        self.assertEqual(self.ex.temporarias["pessoas_apagar_person"], [{"person_id": "p-velha"}])
        i = textos.index("DELETE FROM `cat_teste`.`sch_teste`.`judged_conversation` WHERE load_source = :fonte")
        self.assertEqual(self.ex.sql_feito[i][1], {"fonte": "sintetico"})
        self.assertLess(i, next(j for j, t in enumerate(textos) if t.startswith("MERGE INTO `cat_teste`.`sch_teste`."
                                                                               "`judged_conversation`")))
        self.assertIn("load_state", textos[-1])

    def achou(self, propriedades=None, registrado=False):
        """Um executor em que a pessoa está em todas as tabelas, menos na `person_behavior_observation`; `propriedades` são as
        da tabela ({lógico: {chave: valor}}), e `registrado` diz se o pedido já tem linha no registro."""
        propriedades = propriedades or {}

        class Achou(Anotador):
            def sql(self, texto, parametros=None):
                super().sql(texto, parametros)
                if texto.startswith("SHOW TBLPROPERTIES"):
                    return list(propriedades.get(texto.split("`")[-2], {}).items())
                if texto.startswith("SELECT 1 FROM") and "`deletion_log`" in texto:
                    return [(1,)] if registrado else []
                return [(1,)] if texto.startswith("SELECT 1 FROM") and "`person_behavior_observation`" not in texto else []
        self.ex = Achou()
        self.d = databricks.Adaptador({"catalogo": "cat_teste", "schema": "sch_teste"}, self.ex)

    def test_o_apagar_sem_valor_no_sql_e_registro_sem_pessoa(self):
        self.achou()
        p = "e" * 64
        self.assertEqual(self.d.apagar_pessoas([{"pessoa_id": p, "pedido_id": "f" * 32, "pedido_em": "2026-11-20"}],
                                               AGORA), 1)
        textos = [t for t, _ in self.ex.sql_feito]
        self.assertNotIn(p, "\n".join(textos))
        # B2: com histórico, o expurgo é o apagar mais a retenção e um dia; a confirmação, depois. N4: sem a
        # propriedade do log, valem os 30 dias do padrão dele, maiores que as 168 h da Instalação
        self.assertTrue(self.d.guarda_historico)
        self.assertEqual(self.ex.temporarias["pessoas_carga_deletion_log"],
                         [{"request_id": "f" * 32, "requested_on": "2026-11-20", "executed_at": AGORA,
                           "affected_tables": "person,judged_conversation,person_level,"
                                              "new_behavior_observation,individual_access_log,"
                                              + ",".join(tp.DERIVADAS_DA_PESSOA),
                           "rows_deleted_at": None,
                           "purge_by": "2026-12-19T12:00:00Z", "purge_confirmed_at": None}])
        # N1: o registro sai antes de apagar
        registro = next(i for i, t in enumerate(textos)
                        if t.startswith("MERGE INTO `cat_teste`.`sch_teste`.`deletion_log`"))
        deletes = [i for i, t in enumerate(textos) if t.startswith("DELETE FROM")]
        self.assertTrue(deletes and registro < min(deletes))
        # B2-b.1: DELETE com parâmetro, e não MERGE … DELETE
        i = textos.index("DELETE FROM `cat_teste`.`sch_teste`.`person` WHERE person_id = :p")
        self.assertEqual(self.ex.sql_feito[i][1], {"p": p})
        self.assertFalse(any(t.endswith("WHEN MATCHED THEN DELETE") for t in textos))
        # B1: o registro de acessos perde o pseudônimo, por parâmetro, e não perde a linha
        i = textos.index("UPDATE `cat_teste`.`sch_teste`.`individual_access_log` SET person_id = "
                         "NULL WHERE person_id = :p")
        self.assertEqual(self.ex.sql_feito[i][1], {"p": p})
        self.assertFalse(any("DELETE" in t and "individual_access" in t for t in textos))
        # B2: a limpeza do histórico de cada tabela afetada, no fim, sem forçar a retenção nem mexer em propriedade;
        # fase 7: também as derivadas, que não têm `person_id` e contavam a pessoa
        vacuum = [t for t in textos if t.startswith("VACUUM")]
        self.assertEqual(vacuum, [f"VACUUM `cat_teste`.`sch_teste`.`{t}`" for t in sorted(
            ["person", "judged_conversation", "person_level", "new_behavior_observation",
             "individual_access_log", *tp.DERIVADAS_DA_PESSOA])])
        self.assertFalse(any(t.startswith("DELETE") and any(f"`{d}`" in t for d in tp.DERIVADAS_DA_PESSOA)
                             for t in textos))  # nelas, nada se apaga: a conta muda na publicação seguinte
        self.assertGreater(textos.index(vacuum[0]), max(deletes))
        self.assertFalse(any(t.startswith("REORG") for t in textos))  # nenhuma tabela com vetores de exclusão
        self.assertFalse(any("RETAIN" in t or "SET TBLPROPERTIES" in t or "ALTER TABLE" in t for t in textos))

    def test_com_vetores_de_exclusao_a_purga_vem_antes_da_limpeza(self):
        """B2-b.1: só nas tabelas com `delta.enableDeletionVectors = true`, lido da propriedade."""
        self.achou({"person": {databricks.PROP_VETORES: "true"},
                    "judged_conversation": {databricks.PROP_VETORES: "TRUE", "delta.enableRowTracking": "true"},
                    "person_level": {databricks.PROP_VETORES: "false"}})
        self.d.apagar_pessoas([{"pessoa_id": "e" * 64, "pedido_id": "f" * 32, "pedido_em": "2026-11-20"}], AGORA)
        textos = [t for t, _ in self.ex.sql_feito]
        limpeza = [t for t in textos if t.startswith(("REORG", "VACUUM"))]
        n = "`cat_teste`.`sch_teste`"
        self.assertEqual(limpeza, [f"VACUUM {n}.`company_behavior_practice`", f"VACUUM {n}.`company_coverage`",
                                   f"VACUUM {n}.`company_level`", f"VACUUM {n}.`individual_access_log`",
                                   f"REORG TABLE {n}.`judged_conversation` APPLY (PURGE)",
                                   f"VACUUM {n}.`judged_conversation`", f"VACUUM {n}.`new_behavior`",
                                   f"VACUUM {n}.`new_behavior_observation`",
                                   f"VACUUM {n}.`new_behavior_variation`",
                                   f"REORG TABLE {n}.`person` APPLY (PURGE)", f"VACUUM {n}.`person`",
                                   f"VACUUM {n}.`person_level`"])
        self.assertFalse(any("SET TBLPROPERTIES" in t or "ALTER TABLE" in t for t in textos))

    def test_a_retencao_maior_da_tabela_vale(self):
        """B2-b.3: a maior entre a da Instalação (168 h), a dos arquivos da tabela e a do log (N4)."""
        self.achou({"judged_conversation": {databricks.PROP_RETENCAO: "interval 60 days"}})
        self.d.apagar_pessoas([{"pessoa_id": "e" * 64, "pedido_id": "f" * 32, "pedido_em": "2026-11-20"}], AGORA)
        linha, = self.ex.temporarias["pessoas_carga_deletion_log"]
        self.assertEqual(linha["purge_by"], "2027-01-18T12:00:00Z")  # 1440 h + 24 h
        for texto, horas in (("interval 7 days", 168), ("interval 1 weeks", 168), ("interval 36 hours", 36),
                             ("interval 90 minutes", 2), ("2 days", 48), ("sem forma", None), (None, None)):
            with self.subTest(texto):
                self.assertEqual(databricks.horas_do_intervalo(texto), horas)

    def test_o_pedido_ja_registrado_nao_registra_de_novo_mas_apaga(self):
        """N1: a retomada de uma exclusão pela metade acha o registro e só termina o apagar."""
        self.achou(registrado=True)
        self.assertEqual(self.d.apagar_pessoas([{"pessoa_id": "e" * 64, "pedido_id": "f" * 32,
                                                 "pedido_em": "2026-11-20"}], AGORA), 0)
        textos = [t for t, _ in self.ex.sql_feito]
        self.assertNotIn("pessoas_carga_deletion_log", self.ex.temporarias)
        self.assertTrue(any(t.startswith("DELETE FROM") for t in textos))

    def com_registro(self):
        """B5: um executor que guarda o registro do apagar como a plataforma (o MERGE, as duas marcas e a leitura dos
        pendentes); `quebrar` faz o DELETE falhar, como a rodada que cai entre o registro e o fim do apagar, e
        `presente` diz se a pessoa ainda está nas tabelas."""
        colunas = [c for c, _ in tp.TABELAS["deletion_log"][0]]

        class ComRegistro(Anotador):
            quebrar, presente, registro = False, True, {}

            def fonte_temporaria(self, nome, cols, linhas):
                super().fonte_temporaria(nome, cols, linhas)
                if nome.endswith("deletion_log"):
                    for l in linhas:
                        self.registro.setdefault(l["request_id"], dict(l))

            def sql(self, texto, parametros=None):
                super().sql(texto, parametros)
                if texto.startswith("SHOW TBLPROPERTIES"):
                    return []
                if "`deletion_log`" in texto:
                    if texto.startswith("SELECT 1 FROM"):
                        return [(1,)] if parametros["id"] in self.registro else []
                    if texto.startswith("SELECT "):
                        return [tuple(l[c] for c in colunas) for _, l in sorted(self.registro.items())
                                if l["purge_confirmed_at"] is None]
                    if texto.startswith("UPDATE"):
                        campo = "rows_deleted_at" if "rows_deleted_at =" in texto else "purge_confirmed_at"
                        l = self.registro.get(parametros["id"])
                        if l is not None and (campo != "rows_deleted_at" or l[campo] is None):
                            l[campo] = parametros["em"]
                    return []
                if texto.startswith("DELETE") and self.quebrar:
                    raise RuntimeError("valor-cru-de-teste")
                if texto.startswith("SELECT 1 FROM"):
                    return [(1,)] if self.presente and "`person_behavior_observation`" not in texto else []
                return []
        self.ex = ComRegistro()
        self.ex.registro = {}
        self.d = databricks.Adaptador({"catalogo": "cat_teste", "schema": "sch_teste"}, self.ex)
        return {"pessoa_id": "e" * 64, "pedido_id": "f" * 32, "pedido_em": "2026-11-20"}

    def test_b5_a_queda_entre_o_registro_e_o_delete_nao_vira_prova(self):
        """B5 da 7a: o registro entrou, o DELETE caiu, a pessoa saiu do cadastro. A confirmação nunca sai, e o pedido
        conta como `exclusao_incompleta`."""
        pedido = self.com_registro()
        self.ex.quebrar = True
        with self.assertRaises(tp.ErroDoDestino):
            self.d.apagar_pessoas([pedido], AGORA)
        self.assertIsNone(self.ex.registro[pedido["pedido_id"]]["rows_deleted_at"])
        for quando in ("2026-12-30T12:00:00Z", "2027-03-01T12:00:00Z"):  # muito depois de qualquer retenção
            r = self.d.limpar_pendentes(quando, set())
            self.assertEqual((r["confirmados"], r[tp.EXCLUSAO_INCOMPLETA]), (0, 1))
        self.assertIsNone(self.ex.registro[pedido["pedido_id"]]["purge_confirmed_at"])
        self.assertFalse(any(t.startswith("UPDATE") and "SET purge_confirmed_at" in t for t, _ in self.ex.sql_feito))
        # com o cadastro ilegível (None), não se sabe quem saiu: nada é contado, e nada se confirma
        self.assertNotIn(tp.EXCLUSAO_INCOMPLETA, self.d.limpar_pendentes("2027-03-01T12:00:00Z", None))

    def test_b5_a_rodada_seguinte_com_o_pedido_termina_e_confirma(self):
        pedido = self.com_registro()
        self.ex.quebrar = True
        with self.assertRaises(tp.ErroDoDestino):
            self.d.apagar_pessoas([pedido], AGORA)
        self.ex.quebrar = False
        self.assertEqual(self.d.apagar_pessoas([pedido], "2026-11-19T12:00:00Z"), 0)  # já registrado
        self.assertEqual(self.ex.registro[pedido["pedido_id"]]["rows_deleted_at"], "2026-11-19T12:00:00Z")
        r = self.d.limpar_pendentes("2026-12-19T12:00:00Z", {pedido["pedido_id"]})  # 720 h depois da marca
        self.assertEqual((r["confirmados"], r.get(tp.EXCLUSAO_INCOMPLETA)), (1, None))

    def test_b5_a_marca_vem_depois_dos_delete(self):
        pedido = self.com_registro()
        self.d.apagar_pessoas([pedido], AGORA)
        textos = [t for t, _ in self.ex.sql_feito]
        marca = next(i for i, t in enumerate(textos) if "SET rows_deleted_at" in t)
        self.assertGreater(marca, max(i for i, t in enumerate(textos) if t.startswith(("DELETE", "UPDATE `cat_teste`"
                                                                                       ".`sch_teste`.`individual_a"))))
        self.assertLess(marca, min(i for i, t in enumerate(textos) if t.startswith("VACUUM")))
        # a pessoa que já não está nas tabelas: o registro que ficou sem a marca a ganha
        self.ex.presente = False
        self.ex.registro[pedido["pedido_id"]]["rows_deleted_at"] = None
        self.d.apagar_pessoas([pedido], "2026-11-21T12:00:00Z")
        self.assertEqual(self.ex.registro[pedido["pedido_id"]]["rows_deleted_at"], "2026-11-21T12:00:00Z")

    def test_n4_o_log_de_transacoes_entra_no_prazo(self):
        """N4: sem a propriedade do log, os 30 dias do padrão; com ela, o valor da tabela; vale a maior."""
        self.achou()
        self.assertEqual(self.d.retencao_horas(["person"]), 720)
        self.achou({"person": {databricks.PROP_LOG: "interval 60 days"}})
        self.assertEqual(self.d.retencao_horas(["person"]), 1440)
        self.achou({"person": {databricks.PROP_LOG: "interval 2 days", databricks.PROP_RETENCAO: "interval 3 days"}})
        self.assertEqual(self.d.retencao_horas(["person"]), 168)  # a da Instalação, a maior aqui
        self.assertFalse(any("SET TBLPROPERTIES" in t or "ALTER TABLE" in t for t, _ in self.ex.sql_feito))

    def test_a_retencao_do_historico_vem_da_instalacao(self):
        d = databricks.Adaptador({"catalogo": "c", "schema": "s", "retencao_historico_horas": 720}, self.ex)
        self.assertEqual(d.expurgo_ate("2026-11-01T00:00:00Z"), "2026-12-02T00:00:00Z")
        for errado in (0, -1, "168", True, 1.5):
            with self.subTest(errado), self.assertRaises(ValueError):
                databricks.Adaptador({"catalogo": "c", "schema": "s", "retencao_historico_horas": errado}, self.ex)

    def test_ler_individual_so_da_lista(self):
        with self.assertRaises(tp.ErroDoDestino):
            self.d.ler_individual("e" * 64, ["individual_access_log"])
        self.assertEqual(self.ex.sql_feito, [])

    def test_pessoa_com_as_colunas_velhas_e_versao_anterior(self):
        """Os nomes em inglês ainda não têm versão anterior: uma de mentira prova a regra."""
        velhas = ("person_id", "aceite_ref", "team_id", "origem", "loaded_at")

        class Velha(Anotador):
            def sql(self, texto, parametros=None):
                super().sql(texto, parametros)
                if "information_schema.columns" in texto and parametros["tabela"] == "person":
                    return [(c,) for c in velhas]
                return []
        self.ex = Velha()
        self.d = databricks.Adaptador({"catalogo": "cat_teste", "schema": "sch_teste"}, self.ex)
        with mock.patch.dict(tp.VERSOES_ANTERIORES, {"person": velhas}), \
                self.assertRaises(tp.ErroDoDestino) as e:
            self.d.preparar()
        self.assertIn("versão anterior da carga", str(e.exception))
        self.assertFalse(any(t.startswith(("CREATE", "DROP", "DELETE")) for t, _ in self.ex.sql_feito))

    def test_entrada_vazia_ainda_substitui(self):
        """C1: a entrada sem nenhuma conversa válida tira tudo o que a fonte trouxe."""
        self.com_antigas([("c-velha", "p-velha")], no_nivel=["p-velha"], na_pessoa=["p-velha"])
        self.d.gravar("entrada", "m1", AGORA, {"person": [], "judged_conversation": [], "person_behavior_observation": []}, [])
        self.assertIn("DELETE FROM `cat_teste`.`sch_teste`.`judged_conversation` WHERE load_source = :fonte",
                      [t for t, _ in self.ex.sql_feito])
        self.assertEqual(self.ex.temporarias["pessoas_apagar_person"], [{"person_id": "p-velha"}])

    def test_falha_diz_a_operacao_e_a_classe_sem_o_texto(self):
        """O retorno da primeira rodada na plataforma: a mensagem diz qual operação caiu e a classe de erro, nunca o
        texto da exceção nem o SQL."""
        class ErroDaPlataforma(Exception):
            def getErrorClass(self):
                return "DELTA_MERGE_UNRESOLVED_EXPRESSION"

            def getSqlState(self):
                return "42601"

        class QuebraNoMerge(Anotador):
            def sql(self, texto, parametros=None):
                super().sql(texto, parametros)
                if texto.startswith("MERGE INTO `cat_teste`.`sch_teste`.`judged_conversation`"):
                    raise ErroDaPlataforma("a linha " + CRU)
                return []
        d = databricks.Adaptador({"catalogo": "cat_teste", "schema": "sch_teste"}, QuebraNoMerge())
        dados, _ = tp.linhas_da_carga(consolidado(), AGORA, CAT, "sintetico")
        with self.assertRaises(tp.ErroDoDestino) as e:
            d.gravar("sintetico", "m1", AGORA, dados, [])
        msg = str(e.exception)
        self.assertEqual(msg, "MERGE de judged_conversation: a plataforma recusou (ErroDaPlataforma, "
                              "DELTA_MERGE_UNRESOLVED_EXPRESSION, SQLSTATE 42601)")

    def test_classe_fora_da_forma_nao_sai(self):
        class Estranho(Exception):
            errorClass = "texto livre " + CRU
        self.assertEqual(databricks._tipo_do_erro(Estranho()), "Estranho")

    def test_semantica_tem_rotulo_por_operacao(self):
        pares = self.d.sql_da_semantica(semantica.carregar(), list(tp.TABELAS))
        rotulos = [r for r, _ in pares]
        self.assertEqual(len(rotulos), len(set(rotulos)))
        self.assertIn("semântica: NOT NULL em person.person_id", rotulos)
        self.assertIn("semântica: a FK de person_behavior_observation para person", rotulos)

    def test_catalogo_nao_mexe_nas_conversas(self):
        self.d.gravar("catalogo", "c1", AGORA, {"behavior_catalog": []}, [])
        self.assertFalse(any("judged_conversation" in t for t, _ in self.ex.sql_feito))

    def test_tabela_marcada_com_outras_colunas_falha(self):
        """C4: uma versão anterior da própria carga (marcada) com outras colunas falha antes de qualquer gravação."""
        class Velha(Anotador):
            def sql(self, texto, parametros=None):
                super().sql(texto, parametros)
                if "information_schema" in texto:
                    return [("coluna_velha",)] if parametros["tabela"] == "person" else []
                if texto.startswith("SHOW TBLPROPERTIES"):
                    return [(databricks.PROPRIEDADE, "v0")]
                return []
        ex = Velha()
        d = databricks.Adaptador({"catalogo": "cat_teste", "schema": "sch_teste"}, ex)
        with self.assertRaises(tp.ErroDoDestino) as e:
            d.preparar()
        self.assertIn("versão anterior", str(e.exception))
        self.assertFalse(any(t.startswith(("CREATE", "DELETE", "MERGE", "DROP")) for t, _ in ex.sql_feito))

    def test_erro_da_plataforma_so_com_o_tipo(self):
        def quebra(texto, parametros=None):
            raise RuntimeError("a linha " + CRU + " não entrou")
        self.ex.sql = quebra
        with self.assertRaises(tp.ErroDoDestino) as e:
            self.d.ultima_marca("sintetico")
        self.assertNotIn(CRU, str(e.exception))

    def test_semantica_aplica_comentario_e_chaves(self):
        self.d.aplicar_semantica(semantica.carregar())
        texto = "\n".join(t for t, _ in self.ex.sql_feito)
        for nome, (_, chave) in tp.TABELAS.items():
            self.assertIn(f"COMMENT ON TABLE `cat_teste`.`sch_teste`.`{nome}`", texto)
            self.assertIn(f"ADD CONSTRAINT pk_{nome} PRIMARY KEY ({', '.join(chave)})", texto)
        self.assertIn("FOREIGN KEY (person_id) REFERENCES `cat_teste`.`sch_teste`.`person`", texto)
        self.assertIn("bep.semantica.pessoas", texto)

    def test_toda_fk_cita_a_chave_do_destino(self):
        """Retorno da segunda rodada na plataforma: a FK que não cita a PK inteira do destino é recusada
        (SQLSTATE XXKCM). Cada FK cita exatamente as colunas da chave do destino, na ordem, com os mesmos tipos."""
        fks = [s for _, s in self.d.sql_da_semantica(semantica.carregar(), list(tp.TABELAS)) if "FOREIGN KEY" in s]
        self.assertTrue(fks)
        for s in fks:
            with self.subTest(s[:60]):
                m = re.search(r"`(\w+)` ADD CONSTRAINT \w+ FOREIGN KEY \(([^)]*)\) REFERENCES `[^`]+`\.`[^`]+`\."
                              r"`(\w+)` \(([^)]*)\)", s)
                de, cols, para, cols_para = m.group(1), m.group(2).split(", "), m.group(3), m.group(4).split(", ")
                self.assertEqual(tuple(cols_para), tuple(tp.TABELAS[para][1]))
                tipos, tipos_para = dict(tp.TABELAS[de][0]), dict(tp.TABELAS[para][0])
                self.assertEqual([tipos[c] for c in cols], [tipos_para[c] for c in cols_para])
        # a relação com o catálogo, que não leva a versão, fica só no comentário
        self.assertFalse(any("REFERENCES `cat_teste`.`sch_teste`.`behavior_catalog`" in s for s in fks))


class Semantica(unittest.TestCase):
    GRUPOS = {"individuais.json": tp.INDIVIDUAIS + tp.INDIVIDUAIS_DESCOBERTA, "agregados.json": tp.AGREGADOS,
              "controle.json": tp.CONTROLE, "descoberta.json": tp.DESCOBERTA}

    def test_a_semantica_cobre_cada_tabela(self):
        self.assertEqual(semantica.conferir(tp.TABELAS, grupos=self.GRUPOS), [])

    def test_grupos_cobrem_todas(self):
        self.assertEqual(set(tp.INDIVIDUAIS + tp.INDIVIDUAIS_DESCOBERTA + tp.AGREGADOS + tp.CONTROLE
                             + tp.DESCOBERTA), set(tp.TABELAS))

    def test_motivo_na_aceita_desacordo(self):
        """F1 da crítica do escopo da 1d: a coluna `na_reason` leva o `desacordo`, e a semântica lista os motivos do
        contrato."""
        c = consolidado()
        oc = next(l for l in c if l["type"] == "ocorrencia" and l["confirmed"])
        oc.update(verdict="na", na_reason="desacordo", clause_id=None)
        dados, recusadas = tp.linhas_da_carga(c, AGORA, CAT)
        self.assertEqual(recusadas, [])
        self.assertIn("desacordo", {l["na_reason"] for l in dados["person_behavior_observation"]})
        valores = semantica.carregar()["pecas"]["person_behavior_observation"]["colunas"]["na_reason"]["valores"]
        self.assertEqual(tuple(valores), contrato.NA_REASONS)

    def test_os_valores_do_motivo_sao_os_codigos(self):
        sem = semantica.carregar()
        self.assertEqual(tuple(sem["pecas"]["load_rejected"]["colunas"]["reason"]["valores"]),
                         tp.MOTIVOS)

    def quebrada(self, mexer) -> list[str]:
        sem = copy.deepcopy(semantica.carregar())
        mexer(sem["pecas"])
        return semantica.conferir(tp.TABELAS, sem)

    def test_cobra_descricao_grao_chave_relacoes_e_colunas(self):
        casos = {
            "falta descricao": lambda p: p["person"]["descricao"].update(pt=""),
            "falta grao": lambda p: p["person"]["grao"].update(pt=""),
            "a chave": lambda p: p["person"].update(chave=["coluna_que_nao_existe"]),
            "não existe na fase": lambda p: p["person_behavior_observation"]["relacoes"].append(
                {"colunas": ["person_id"], "peca": "time", "colunas_da_peca": ["team_id"], "cardinalidade": "N:1"}),
            "falta descrição, formato": lambda p: p["judged_conversation"]["colunas"]["day"].pop("de_onde"),
            "as colunas não são": lambda p: p["judged_conversation"]["colunas"].pop("day"),
            "tabela sem semântica": lambda p: p.pop("person_level"),
            "não cita a chave de behavior_catalog": lambda p: p["person_behavior_observation"]["relacoes"][2].pop(
                "so_descritiva"),
            "so_descritiva da relação": lambda p: p["person_behavior_observation"]["relacoes"][2].update(so_descritiva="sim"),
        }
        for pedaco, mexer in casos.items():
            with self.subTest(pedaco):
                self.assertTrue(any(pedaco in e for e in self.quebrada(mexer)), pedaco)

    def test_comentario_sem_aspa_simples(self):
        sem = semantica.carregar()
        for nome in tp.TABELAS:
            self.assertNotIn("'", semantica.comentario_da_peca(sem, nome))
            for c in sem["pecas"][nome]["colunas"]:
                self.assertNotIn("'", semantica.comentario_da_coluna(sem, nome, c))


if __name__ == "__main__":
    unittest.main()

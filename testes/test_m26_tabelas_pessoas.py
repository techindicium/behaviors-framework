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
PESSOAS = RAIZ / "platform" / "people"
sys.path.insert(0, str(PESSOAS))

import catalog as catalogo  # noqa: E402
import contract as contrato  # noqa: E402
import run_cost as custo_rodada  # noqa: E402
import semantics as semantica  # noqa: E402
import people_tables as tp  # noqa: E402
from adapters import databricks, sqlite  # noqa: E402
from sources import synthetic as sintetico  # noqa: E402

AGORA = "2026-11-18T12:00:00Z"
CRU = "valor-cru-de-teste"
CAT = catalogo.load()


def consolidado():
    return sintetico.generate(5, 3)


class Colunas(unittest.TestCase):
    def test_so_os_cinco_tipos(self):
        for nome, (colunas, chave) in tp.TABLES.items():
            self.assertTrue({t for _, t in colunas} <= set(tp.TYPES), nome)
            self.assertTrue(set(chave) <= {c for c, _ in colunas}, nome)

    PROIBIDAS = {"token", "tokens", "texto", "trecho", "achado", "citacoes", "conteudo", "nome", "email", "text",
                 "excerpt", "finding", "citations", "content", "name"}

    def partes(self, tabela) -> set[str]:
        """As partes dos nomes das colunas, separadas por `_` (`bep_context` não é `text`)."""
        return {p for c, _ in tp.TABLES[tabela][0] for p in c.split("_")}

    def test_judged_conversation_sem_tokens_nem_texto(self):
        self.assertFalse(self.partes("judged_conversation") & self.PROIBIDAS)

    def test_ocorrencia_sem_texto_livre_nem_nivel_no_momento(self):
        self.assertNotIn("level_at_time", [c for c, _ in tp.TABLES["person_behavior_observation"][0]])
        self.assertFalse(self.partes("person_behavior_observation") & self.PROIBIDAS)

    def test_listas_vao_como_texto_com_virgula(self):
        dados, _ = tp.load_rows(consolidado(), AGORA, CAT)
        tipo = dict(tp.TABLES["judged_conversation"][0])["triggered_dimensions"]
        self.assertEqual(tipo, "text")
        for l in dados["judged_conversation"]:
            self.assertIsInstance(l["triggered_dimensions"], str)
            self.assertTrue(set(l["triggered_dimensions"].split(",")) <= set(contrato.DIMENSIONS))

    def test_vereditos_da_tabela_e_so_confirmadas(self):
        c = consolidado()
        dados, recusadas = tp.load_rows(c, AGORA, CAT)
        self.assertEqual(recusadas, [])
        self.assertEqual(len(dados["person_behavior_observation"]),
                         sum(1 for l in c if l["type"] == "occurrence" and l["confirmed"]))
        self.assertTrue({l["verdict"] for l in dados["person_behavior_observation"]} <= {"practiced", "missed", "na"})


class Recusadas(unittest.TestCase):
    """E1 da 7a: o motivo é um código fechado, nunca a mensagem do validador."""

    def linha_ruim(self, mexer):
        c = consolidado()
        oc = next(l for l in c if l["type"] == "occurrence")
        mexer(c, oc)
        return tp.load_rows(c, AGORA, CAT)

    def test_campo_proibido_vira_codigo_sem_valor_nem_chave(self):
        dados, recusadas = self.linha_ruim(lambda c, oc: oc.update(text=CRU))
        self.assertEqual([r["reason"] for r in recusadas], ["forbidden_field"])
        self.assertNotIn(CRU, json.dumps([dados, recusadas]))

    def test_chave_desconhecida_nao_vai_a_tabela(self):
        _, recusadas = self.linha_ruim(lambda c, oc: oc.update({"nome_de_alguem_" + CRU: 1}))
        self.assertEqual([r["reason"] for r in recusadas], ["unlisted_field"])
        self.assertNotIn(CRU, json.dumps(recusadas))

    def test_cada_mensagem_do_validador_tem_codigo(self):
        casos = {
            "not_an_object": lambda c, oc: c.append(None),
            "unknown_type": lambda c, oc: oc.update(type="outro"),
            "missing_field": lambda c, oc: oc.pop("ref"),
            "bad_format": lambda c, oc: oc.update(ref="evento-1"),
            "no_conversation": lambda c, oc: oc.update(conversation_id="e" * 64),
            "different_person": lambda c, oc: oc.update(person_id="d" * 64),
            "repeated_occurrence": lambda c, oc: c.append(dict(oc)),
            "false_without_clause": lambda c, oc: oc.update(verdict="false", clause_id=None, na_reason=None),
            "na_without_reason": lambda c, oc: oc.update(verdict="na", na_reason=None, clause_id=None),
            "reason_outside_na": lambda c, oc: oc.update(verdict="true", na_reason="out_of_scope", clause_id=None),
        }
        for codigo, mexer in casos.items():
            with self.subTest(codigo):
                _, recusadas = self.linha_ruim(mexer)
                self.assertIn(codigo, {r["reason"] for r in recusadas})
                self.assertTrue({r["reason"] for r in recusadas} <= set(tp.REASONS))

    def test_conversa_repetida_e_ocorrencias_da_recusada(self):
        def mexer(c, oc):
            conv = next(l for l in c if l["type"] == "conversation" and l["conversation_id"] == oc["conversation_id"])
            c.append(dict(conv))
        dados, recusadas = self.linha_ruim(mexer)
        motivos = {r["reason"] for r in recusadas}
        self.assertEqual(motivos, {"repeated_conversation", "rejected_conversation"})
        alvo = next(l for l in consolidado() if l["type"] == "occurrence")["conversation_id"]
        self.assertNotIn(alvo, {l["conversation_id"] for l in dados["person_behavior_observation"]})
        # C2: as duas linhas da conversa repetida saem; ela não conta na janela sem as ocorrências
        self.assertNotIn(alvo, {l["conversation_id"] for l in dados["judged_conversation"]})
        self.assertEqual(sum(1 for r in recusadas if r["reason"] == "repeated_conversation"), 2)

    def test_behavior_fora_do_catalogo(self):
        """C3: a forma certa não basta; o par (behavior, dimensão) tem de estar no catálogo da carga."""
        nome = "person-" + CRU
        for mexer in (lambda c, oc: oc.update(behavior=nome),
                      lambda c, oc: oc.update(dimension=next(d for d in contrato.DIMENSIONS if d != oc["dimension"]))):
            with self.subTest():
                dados, recusadas = self.linha_ruim(mexer)
                self.assertEqual([r["reason"] for r in recusadas], ["behavior_not_in_catalog"])
                self.assertNotIn(CRU, json.dumps([dados, recusadas]))

    def test_nenhuma_chave_repetida(self):
        """C5: o dublê engole a chave repetida (`ON CONFLICT`), e o `MERGE` da plataforma falha com ela. As linhas
        da carga nunca a trazem, nem com linhas ruins no meio."""
        import job
        _, ruins = job.read_input(RAIZ / "testes" / "fixtures" / "pessoas" / "consolidado-1c.jsonl")
        repetida = consolidado()
        repetida += [dict(l) for l in repetida[:4]]
        for c in (consolidado(), sintetico.generate(11, 40), ruins, repetida):
            dados, _ = tp.load_rows(c, AGORA, CAT)
            for nome, linhas in dados.items():
                chave = tp.TABLES[nome][1]
                chaves = [tuple(l[k] for k in chave) for l in linhas]
                self.assertEqual(len(chaves), len(set(chaves)), nome)

    def test_mensagem_desconhecida_vira_outro(self):
        self.assertEqual(tp.reason_code("linha 3: algo novo " + CRU), "other")


class Sqlite(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.arquivo = self.pasta / "t.db"
        self.d = sqlite.Adapter({"file": self.arquivo, "free_text": "no"})
        self.d.prepare()

    def tearDown(self):
        shutil.rmtree(self.pasta, ignore_errors=True)

    def contar(self) -> dict:
        c = sqlite3.connect(str(self.arquivo))
        try:
            return {n: c.execute(f"SELECT COUNT(*) FROM {n}").fetchone()[0] for n in tp.TABLES}
        finally:
            c.close()

    def test_merge_idempotente(self):
        dados, recusadas = tp.load_rows(consolidado(), AGORA, CAT)
        self.d.write("synthetic", "m1", AGORA, dados, recusadas)
        antes = self.contar()
        self.d.write("synthetic", "m1", AGORA, copy.deepcopy(dados), recusadas)
        self.assertEqual(self.contar(), antes)
        self.assertEqual(antes["person"], 3)
        self.assertEqual(self.d.last_mark("synthetic"), "m1")

    def test_ocorrencias_antigas_da_conversa_saem(self):
        dados, _ = tp.load_rows(consolidado(), AGORA, CAT)
        self.d.write("synthetic", "m1", AGORA, dados, [])
        alvo = dados["person_behavior_observation"][0]["conversation_id"]
        dados["person_behavior_observation"] = [o for o in dados["person_behavior_observation"]
                                                if o["conversation_id"] != alvo]
        self.d.write("synthetic", "m2", AGORA, dados, [])
        self.assertEqual([o for o in self.d.observations([dados["person"][0]["person_id"]])
                          if o["conversation_id"] == alvo], [])

    def linhas_de(self, tabela, pessoa) -> list:
        c = sqlite3.connect(str(self.arquivo))
        try:
            return c.execute(f"SELECT * FROM {tabela} WHERE person_id = ?", (pessoa,)).fetchall()
        finally:
            c.close()

    def nivel(self, pessoa):
        self.d.write_level([{"person_id": pessoa, "computed_on": "2026-10-01", "observed_level": 1,
                              "sample_status": "complete", "conversations_in_window": 6, "rule_version": "1",
                              "catalog_version": "x", "team_id_at_time": None, "loaded_at": AGORA}])

    def test_a_fonte_substitui_o_que_trouxe_antes(self):
        """C1: a conversa que não vem mais na entrada sai da conversa julgada, das ocorrências e do nível; a pessoa
        sem nenhuma conversa sai inteira. A outra fonte não é tocada."""
        dados, _ = tp.load_rows(consolidado(), AGORA, CAT, "input")
        outra, _ = tp.load_rows(sintetico.generate(9, 2), AGORA, CAT, "synthetic")
        self.d.write("synthetic", "s1", AGORA, outra, [])
        self.d.write("input", "m1", AGORA, dados, [])
        p1, p2 = dados["person"][0]["person_id"], dados["person"][1]["person_id"]
        for p in (p1, p2):
            self.nivel(p)
        sai = next(l["conversation_id"] for l in dados["judged_conversation"] if l["person_id"] == p1
                   and any(o["conversation_id"] == l["conversation_id"] for o in dados["person_behavior_observation"]))
        nova, _ = tp.load_rows([l for l in consolidado() if l["conversation_id"] != sai and l["person_id"] != p2],
                                     AGORA, CAT, "input")
        antes_outra = self.contar()["judged_conversation"] - len(dados["judged_conversation"])
        self.d.write("input", "m2", AGORA, nova, [])
        self.assertNotIn(sai, {r[0] for r in self.linhas_de("judged_conversation", p1)})
        self.assertEqual([o for o in self.d.observations([p1]) if o["conversation_id"] == sai], [])
        self.assertEqual(self.linhas_de("person_level", p1), [])  # o job o recalcula no `em`
        for tabela in ("person", "judged_conversation", "person_behavior_observation", "person_level"):
            self.assertEqual(self.linhas_de(tabela, p2), [], tabela)
        self.assertEqual(self.contar()["judged_conversation"] - len(nova["judged_conversation"]), antes_outra)

    def test_recusadas_da_fonte_sao_trocadas(self):
        self.d.write("input", "m1", AGORA, {}, [{"line": 3, "reason": "other"}])
        self.d.write("input", "m2", AGORA, {}, [{"line": 5, "reason": "missing_field"}])
        c = sqlite3.connect(str(self.arquivo))
        try:
            self.assertEqual(c.execute("SELECT mark, line, reason FROM load_rejected").fetchall(),
                             [("m2", 5, "missing_field")])
        finally:
            c.close()

    def test_tabela_de_outro_dono_falha_sem_apagar(self):
        c = sqlite3.connect(str(self.pasta / "outro.db"))
        with c:
            c.execute("CREATE TABLE person (x TEXT)")
            c.execute("INSERT INTO person VALUES ('dela')")
        c.close()
        d = sqlite.Adapter({"file": self.pasta / "outro.db"})
        with self.assertRaises(tp.DestinationError):
            d.prepare()
        c = sqlite3.connect(str(self.pasta / "outro.db"))
        try:
            self.assertEqual(c.execute("SELECT x FROM person").fetchall(), [("dela",)])
        finally:
            c.close()

    def test_nao_aceita_texto_livre(self):
        for valor in ("sim", "s", True):
            with self.assertRaises(ValueError):
                sqlite.Adapter({"file": self.arquivo, "free_text": valor})


def pessoa_do_cadastro(pid: str, time_id: str = "time-a") -> dict:
    return {"person_id": pid, "team_id": time_id, "observed_since": "2026-10-01",
            "roster_origin": "installation",
            "updated_at": AGORA}


class Sqlite3b(unittest.TestCase):
    """3b: a `person` da §6.1, a versão anterior, o apagar, os agregados, a idempotência, os acessos e o custo."""

    setUp, tearDown, contar, linhas_de, nivel = Sqlite.setUp, Sqlite.tearDown, Sqlite.contar, Sqlite.linhas_de, \
        Sqlite.nivel

    def test_a_pessoa_do_cadastro_fica_sem_conversa(self):
        dados, _ = tp.load_rows(consolidado(), AGORA, CAT, "input")
        cad = "c" * 64
        self.d.write_people([pessoa_do_cadastro(cad)])
        self.d.write("input", "m1", AGORA, dados, [])
        self.d.write("input", "m2", AGORA, {"person": [], "judged_conversation": [], "person_behavior_observation": []}, [])
        # a das fontes da fase 1 saiu com a última conversa; a do cadastro ficou
        self.assertEqual([r[0] for r in self.linhas_de("person", cad)], [cad])
        self.assertEqual(self.contar()["person"], 1)
        for l in dados["person"]:
            self.assertIn(l["roster_origin"], tp.PHASE_1_ORIGINS)
            self.assertIsNone(l["observed_since"])

    def test_versao_anterior_da_carga_falha_sem_apagar(self):
        """Os nomes em inglês ainda não têm versão anterior (`PREVIOUS_VERSIONS` vazio): uma de mentira prova a
        regra."""
        arquivo = self.pasta / "velho.db"
        velhas = ("person_id", "aceite_ref", "team_id", "origem", "loaded_at")
        c = sqlite3.connect(str(arquivo))
        with c:
            c.execute(f"CREATE TABLE person ({', '.join(v + ' TEXT' for v in velhas)})")
            c.execute("INSERT INTO person VALUES ('p', 'R1-2026-11-18', NULL, 'test_r2', 'x')")
        c.close()
        with mock.patch.dict(tp.PREVIOUS_VERSIONS, {"person": velhas}), \
                self.assertRaises(tp.DestinationError) as e:
            sqlite.Adapter({"file": arquivo}).prepare()
        self.assertIn("earlier load version", str(e.exception))
        c = sqlite3.connect(str(arquivo))
        try:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM person").fetchone()[0], 1)
        finally:
            c.close()

    def test_o_apagar_tira_as_linhas_de_rodadas_anteriores(self):
        """O pedido da 7a: a pessoa tem linhas de duas rodadas antigas (duas marcas) e pede para apagar."""
        dados, _ = tp.load_rows(consolidado(), AGORA, CAT, "manual")
        p = dados["person"][0]["person_id"]
        primeira = {t: [l for l in dados[t] if l["person_id"] == p] for t in dados}
        self.d.write("manual", "r1", AGORA, primeira, [], replace=False)
        self.d.write("manual", "r2", "2026-11-19T12:00:00Z", dados, [], replace=False)
        self.nivel(p)
        outro = dados["person"][1]["person_id"]
        acesso = {"access_id": "d" * 32, "person_id": p, "reader_role": "enablement", "reader_ref": "leitor-1",
                  "reason": tp.QUERY_REASON, "request_ref": "pedido-1", "tables_read": "person",
                  "accessed_at": AGORA}
        self.d.log_access(acesso)
        self.d.log_access({**acesso, "access_id": "e" * 32, "person_id": outro})
        n = self.d.erase_people([{"person_id": p, "request_id": "a" * 32, "requested_on": "2026-11-20"}],
                                  "2026-11-21T06:00:00Z")
        self.assertEqual(n, 1)
        for t in tp.INDIVIDUAL:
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
        self.assertFalse(self.d.keeps_history)
        # fase 7: as derivadas (a descoberta e os agregados com mês) entram no registro
        self.assertEqual(registro, [("a" * 32, "2026-11-20", "2026-11-21T06:00:00Z",
                                     "person,judged_conversation,person_behavior_observation,person_level,"
                                     "individual_access_log," + ",".join(tp.PERSON_DERIVED),
                                     "2026-11-21T06:00:00Z",
                                     "2026-11-21T06:00:00Z", "2026-11-21T06:00:00Z")])
        self.assertEqual(self.d.pending_purges(), [])
        self.assertNotIn(p, json.dumps(registro))
        # B1: a linha do acesso fica como prova, sem o pseudônimo; a de outra pessoa não muda
        self.assertEqual(acessos, [("d" * 32, None), ("e" * 32, outro)])
        self.assertEqual(self.d.accesses(p), [])
        # de novo: nada a tirar, nada a registrar
        self.assertEqual(self.d.erase_people([{"person_id": p, "request_id": "b" * 32, "requested_on": "2026-11-20"}],
                                               "2026-11-22T06:00:00Z"), 0)

    def test_sem_substituir_nada_sai(self):
        dados, _ = tp.load_rows(consolidado(), AGORA, CAT, "manual")
        um = dados["judged_conversation"][:1]
        self.d.write("manual", "r1", AGORA, dados, [], replace=False)
        self.d.write("manual", "r2", AGORA, {"person": [], "judged_conversation": um, "person_behavior_observation": []}, [],
                      replace=False)
        self.assertEqual(self.contar()["judged_conversation"], len(dados["judged_conversation"]))

    def test_individuais_julgadas_e_agregados(self):
        dados, _ = tp.load_rows(consolidado(), AGORA, CAT, "input")
        self.d.write("input", "m1", AGORA, dados, [])
        ind = self.d.individual_tables()
        self.assertEqual({t: len(v) for t, v in ind.items()},
                         {t: len(dados[t]) for t in ("person", "judged_conversation", "person_behavior_observation")})
        self.assertTrue(all(isinstance(o["guided"], bool) for o in ind["person_behavior_observation"]))
        c0 = dados["judged_conversation"][0]
        self.assertEqual(self.d.judged([c0["conversation_id"], "nao-existe"]),
                         {c0["conversation_id"]: (c0["judge_version"], c0["catalog_version"])})
        linha = {c: None for c, _ in tp.TABLES["company_coverage"][0]}

        def cob(mes, grupo):
            return dict(linha, group_type="company", group_code=grupo, month=mes, suppressed=False, written_at=AGORA)

        self.d.write_aggregates(["2026-10-31", "2026-11-30"], {"company_coverage": [cob("2026-10-31", "a"),
                                                                                          cob("2026-11-30", "a")]})
        self.d.write_aggregates(["2026-11-30"], {"company_coverage": [cob("2026-11-30", "b")]})
        c = sqlite3.connect(str(self.arquivo))
        try:
            self.assertEqual(c.execute("SELECT month, group_code FROM company_coverage ORDER BY month").fetchall(),
                             [("2026-10-31", "a"), ("2026-11-30", "b")])
        finally:
            c.close()

    def test_acessos_consulta_e_custo(self):
        dados, _ = tp.load_rows(consolidado(), AGORA, CAT, "input")
        self.d.write("input", "m1", AGORA, dados, [])
        p = dados["person"][0]["person_id"]
        acesso = {"access_id": "d" * 32, "person_id": p, "reader_role": "enablement", "reader_ref": "leitor-1",
                  "reason": tp.QUERY_REASON, "request_ref": "pedido-1", "tables_read": "person",
                  "accessed_at": AGORA}
        self.d.log_access(acesso)
        self.assertEqual(self.d.accesses(p), [acesso])
        self.assertEqual(self.d.accesses("outra"), [])
        lido = self.d.read_individual(p, ["person", "judged_conversation"])
        self.assertEqual(len(lido["person"]), 1)
        self.assertTrue(all(l["person_id"] == p for l in lido["judged_conversation"]))
        # R3 da 7a: o destino é a última porta; tabela fora da lista não se lê
        for errado in (["individual_access_log"], ["person", "load_cost"], [],
                       "person"):
            with self.subTest(errado), self.assertRaises(tp.DestinationError):
                self.d.read_individual(p, errado)
        # 3b-custo (Y1): só o mês (mês × etapa × modelo), idempotente pela chave
        restrito = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, restrito, True)
        uso = [{"dimension": "d1", "model": "modelo-a", "input_tokens": 100, "output_tokens": 10}]
        custo_rodada.accumulate(restrito, "2026-11-10T09:00:00Z", [f"p{i}" for i in range(5)],
                              {"conversas": 3, "fora_por_teto": 1, "fora_por_orcamento": 0}, uso)
        linhas = custo_rodada.publish(restrito, "2026-12-08T09:00:00Z", None)
        self.d.write_cost(linhas)
        self.d.write_cost(linhas)
        self.assertEqual(self.contar()["load_cost"], 2)


class Anotador:
    """Executor que só anota o SQL e as visões temporárias; nenhuma tabela existe."""

    def __init__(self):
        self.sql_feito, self.temporarias = [], {}

    def sql(self, texto, parametros=None):
        self.sql_feito.append((texto, parametros))
        return []

    def temp_view(self, nome, colunas, linhas):
        self.temporarias[nome] = linhas


class Plataforma(unittest.TestCase):
    def setUp(self):
        self.ex = Anotador()
        self.d = databricks.Adapter({"catalog": "cat_teste", "schema": "sch_teste", "free_text": "no"}, self.ex)

    def test_os_meses_dos_agregados_sem_repetir(self):
        """Fase 7: os `month` já publicados nas três tabelas da empresa com mês, numa leitura só."""
        import datetime as dt

        class Meses(Anotador):
            def sql(self, texto, parametros=None):
                super().sql(texto, parametros)
                return [(dt.date(2026, 11, 30),), ("2026-10-31",), (None,), (dt.date(2026, 11, 30),)]
        self.ex = Meses()
        self.d = databricks.Adapter({"catalog": "cat_teste", "schema": "sch_teste"}, self.ex)
        self.assertEqual(self.d.aggregate_months(), ["2026-10-31", "2026-11-30"])
        (texto, parametros), = self.ex.sql_feito
        self.assertIsNone(parametros)
        for t in tp.WITH_MONTH:
            self.assertIn(f"SELECT DISTINCT month FROM `cat_teste`.`sch_teste`.`{t}`", texto)

    def test_nao_aceita_texto_livre(self):
        with self.assertRaises(ValueError):
            databricks.Adapter({"catalog": "c", "schema": "s", "free_text": "sim"}, self.ex)

    def test_nomes_invalidos_recusados(self):
        with self.assertRaises(ValueError):
            databricks.Adapter({"catalog": "c; DROP", "schema": "s"}, self.ex)

    def test_nenhum_valor_de_linha_no_sql(self):
        self.d.prepare()
        dados, _ = tp.load_rows(consolidado(), AGORA, CAT)
        self.d.write("synthetic", "m1", AGORA, dados, [{"line": 1, "reason": "other"}])
        texto = "\n".join(t for t, _ in self.ex.sql_feito)
        for l in dados["person_behavior_observation"] + dados["judged_conversation"]:
            self.assertNotIn(l["conversation_id"], texto)
            self.assertNotIn(l["person_id"], texto)
        self.assertIn("MERGE INTO `cat_teste`.`sch_teste`.`person_behavior_observation`", texto)
        self.assertEqual(len(self.ex.temporarias["people_load_person_behavior_observation"]), len(dados["person_behavior_observation"]))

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
        self.d = databricks.Adapter({"catalog": "cat_teste", "schema": "sch_teste"}, self.ex)

    def test_ordem_da_gravacao_estado_por_ultimo(self):
        """C1 sem `DELETE` com subconsulta: as retiradas vêm de leituras simples e saem por `MERGE ... DELETE`."""
        dados, _ = tp.load_rows(consolidado(), AGORA, CAT, "synthetic")
        nova = dados["judged_conversation"][0]
        self.com_antigas([("c-velha", "p-velha"), (nova["conversation_id"], nova["person_id"])],
                         com_conversa=[nova["person_id"]], no_nivel=["p-velha", nova["person_id"]],
                         na_pessoa=["p-velha"])
        self.d.write("synthetic", "m1", AGORA, dados, [])
        textos = [t for t, _ in self.ex.sql_feito]
        self.assertFalse(any(t.startswith("DELETE") and "SELECT" in t for t in textos))
        apagar = [t.split(" AS t")[0].split("`")[-2] for t in textos if t.endswith("WHEN MATCHED THEN DELETE")]
        # o nível de quem perde conversa, as ocorrências antigas, as das que chegam, e quem ficou sem conversa
        self.assertEqual(apagar, ["person_level", "person_behavior_observation", "person_behavior_observation",
                                  "person_level", "person"])
        self.assertEqual(self.ex.temporarias["people_erase_person"], [{"person_id": "p-velha"}])
        i = textos.index("DELETE FROM `cat_teste`.`sch_teste`.`judged_conversation` WHERE load_source = :source")
        self.assertEqual(self.ex.sql_feito[i][1], {"source": "synthetic"})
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
        self.d = databricks.Adapter({"catalog": "cat_teste", "schema": "sch_teste"}, self.ex)

    def test_o_apagar_sem_valor_no_sql_e_registro_sem_pessoa(self):
        self.achou()
        p = "e" * 64
        self.assertEqual(self.d.erase_people([{"person_id": p, "request_id": "f" * 32, "requested_on": "2026-11-20"}],
                                               AGORA), 1)
        textos = [t for t, _ in self.ex.sql_feito]
        self.assertNotIn(p, "\n".join(textos))
        # B2: com histórico, o expurgo é o apagar mais a retenção e um dia; a confirmação, depois. N4: sem a
        # propriedade do log, valem os 30 dias do padrão dele, maiores que as 168 h da Instalação
        self.assertTrue(self.d.keeps_history)
        self.assertEqual(self.ex.temporarias["people_load_deletion_log"],
                         [{"request_id": "f" * 32, "requested_on": "2026-11-20", "executed_at": AGORA,
                           "affected_tables": "person,judged_conversation,person_level,"
                                              "new_behavior_observation,individual_access_log,"
                                              + ",".join(tp.PERSON_DERIVED),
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
             "individual_access_log", *tp.PERSON_DERIVED])])
        self.assertFalse(any(t.startswith("DELETE") and any(f"`{d}`" in t for d in tp.PERSON_DERIVED)
                             for t in textos))  # nelas, nada se apaga: a conta muda na publicação seguinte
        self.assertGreater(textos.index(vacuum[0]), max(deletes))
        self.assertFalse(any(t.startswith("REORG") for t in textos))  # nenhuma tabela com vetores de exclusão
        self.assertFalse(any("RETAIN" in t or "SET TBLPROPERTIES" in t or "ALTER TABLE" in t for t in textos))

    def test_com_vetores_de_exclusao_a_purga_vem_antes_da_limpeza(self):
        """B2-b.1: só nas tabelas com `delta.enableDeletionVectors = true`, lido da propriedade."""
        self.achou({"person": {databricks.PROP_VECTORS: "true"},
                    "judged_conversation": {databricks.PROP_VECTORS: "TRUE", "delta.enableRowTracking": "true"},
                    "person_level": {databricks.PROP_VECTORS: "false"}})
        self.d.erase_people([{"person_id": "e" * 64, "request_id": "f" * 32, "requested_on": "2026-11-20"}], AGORA)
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
        self.achou({"judged_conversation": {databricks.PROP_RETENTION: "interval 60 days"}})
        self.d.erase_people([{"person_id": "e" * 64, "request_id": "f" * 32, "requested_on": "2026-11-20"}], AGORA)
        linha, = self.ex.temporarias["people_load_deletion_log"]
        self.assertEqual(linha["purge_by"], "2027-01-18T12:00:00Z")  # 1440 h + 24 h
        for texto, horas in (("interval 7 days", 168), ("interval 1 weeks", 168), ("interval 36 hours", 36),
                             ("interval 90 minutes", 2), ("2 days", 48), ("sem forma", None), (None, None)):
            with self.subTest(texto):
                self.assertEqual(databricks.interval_hours(texto), horas)

    def test_o_pedido_ja_registrado_nao_registra_de_novo_mas_apaga(self):
        """N1: a retomada de uma exclusão pela metade acha o registro e só termina o apagar."""
        self.achou(registrado=True)
        self.assertEqual(self.d.erase_people([{"person_id": "e" * 64, "request_id": "f" * 32,
                                                 "requested_on": "2026-11-20"}], AGORA), 0)
        textos = [t for t, _ in self.ex.sql_feito]
        self.assertNotIn("people_load_deletion_log", self.ex.temporarias)
        self.assertTrue(any(t.startswith("DELETE FROM") for t in textos))

    def com_registro(self):
        """B5: um executor que guarda o registro do apagar como a plataforma (o MERGE, as duas marcas e a leitura dos
        pendentes); `quebrar` faz o DELETE falhar, como a rodada que cai entre o registro e o fim do apagar, e
        `presente` diz se a pessoa ainda está nas tabelas."""
        colunas = [c for c, _ in tp.TABLES["deletion_log"][0]]

        class ComRegistro(Anotador):
            quebrar, presente, registro = False, True, {}

            def temp_view(self, nome, cols, linhas):
                super().temp_view(nome, cols, linhas)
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
                            l[campo] = parametros["at"]
                    return []
                if texto.startswith("DELETE") and self.quebrar:
                    raise RuntimeError("valor-cru-de-teste")
                if texto.startswith("SELECT 1 FROM"):
                    return [(1,)] if self.presente and "`person_behavior_observation`" not in texto else []
                return []
        self.ex = ComRegistro()
        self.ex.registro = {}
        self.d = databricks.Adapter({"catalog": "cat_teste", "schema": "sch_teste"}, self.ex)
        return {"person_id": "e" * 64, "request_id": "f" * 32, "requested_on": "2026-11-20"}

    def test_b5_a_queda_entre_o_registro_e_o_delete_nao_vira_prova(self):
        """B5 da 7a: o registro entrou, o DELETE caiu, a pessoa saiu do cadastro. A confirmação nunca sai, e o pedido
        conta como `incomplete_deletion`."""
        pedido = self.com_registro()
        self.ex.quebrar = True
        with self.assertRaises(tp.DestinationError):
            self.d.erase_people([pedido], AGORA)
        self.assertIsNone(self.ex.registro[pedido["request_id"]]["rows_deleted_at"])
        for quando in ("2026-12-30T12:00:00Z", "2027-03-01T12:00:00Z"):  # muito depois de qualquer retenção
            r = self.d.clear_pending(quando, set())
            self.assertEqual((r["confirmed"], r[tp.INCOMPLETE_DELETION]), (0, 1))
        self.assertIsNone(self.ex.registro[pedido["request_id"]]["purge_confirmed_at"])
        self.assertFalse(any(t.startswith("UPDATE") and "SET purge_confirmed_at" in t for t, _ in self.ex.sql_feito))
        # com o cadastro ilegível (None), não se sabe quem saiu: nada é contado, e nada se confirma
        self.assertNotIn(tp.INCOMPLETE_DELETION, self.d.clear_pending("2027-03-01T12:00:00Z", None))

    def test_b5_a_rodada_seguinte_com_o_pedido_termina_e_confirma(self):
        pedido = self.com_registro()
        self.ex.quebrar = True
        with self.assertRaises(tp.DestinationError):
            self.d.erase_people([pedido], AGORA)
        self.ex.quebrar = False
        self.assertEqual(self.d.erase_people([pedido], "2026-11-19T12:00:00Z"), 0)  # já registrado
        self.assertEqual(self.ex.registro[pedido["request_id"]]["rows_deleted_at"], "2026-11-19T12:00:00Z")
        r = self.d.clear_pending("2026-12-19T12:00:00Z", {pedido["request_id"]})  # 720 h depois da marca
        self.assertEqual((r["confirmed"], r.get(tp.INCOMPLETE_DELETION)), (1, None))

    def test_b5_a_marca_vem_depois_dos_delete(self):
        pedido = self.com_registro()
        self.d.erase_people([pedido], AGORA)
        textos = [t for t, _ in self.ex.sql_feito]
        marca = next(i for i, t in enumerate(textos) if "SET rows_deleted_at" in t)
        self.assertGreater(marca, max(i for i, t in enumerate(textos) if t.startswith(("DELETE", "UPDATE `cat_teste`"
                                                                                       ".`sch_teste`.`individual_a"))))
        self.assertLess(marca, min(i for i, t in enumerate(textos) if t.startswith("VACUUM")))
        # a pessoa que já não está nas tabelas: o registro que ficou sem a marca a ganha
        self.ex.presente = False
        self.ex.registro[pedido["request_id"]]["rows_deleted_at"] = None
        self.d.erase_people([pedido], "2026-11-21T12:00:00Z")
        self.assertEqual(self.ex.registro[pedido["request_id"]]["rows_deleted_at"], "2026-11-21T12:00:00Z")

    def test_n4_o_log_de_transacoes_entra_no_prazo(self):
        """N4: sem a propriedade do log, os 30 dias do padrão; com ela, o valor da tabela; vale a maior."""
        self.achou()
        self.assertEqual(self.d.retention_hours(["person"]), 720)
        self.achou({"person": {databricks.PROP_LOG: "interval 60 days"}})
        self.assertEqual(self.d.retention_hours(["person"]), 1440)
        self.achou({"person": {databricks.PROP_LOG: "interval 2 days", databricks.PROP_RETENTION: "interval 3 days"}})
        self.assertEqual(self.d.retention_hours(["person"]), 168)  # a da Instalação, a maior aqui
        self.assertFalse(any("SET TBLPROPERTIES" in t or "ALTER TABLE" in t for t, _ in self.ex.sql_feito))

    def test_a_retencao_do_historico_vem_da_instalacao(self):
        d = databricks.Adapter({"catalog": "c", "schema": "s", "history_retention_hours": 720}, self.ex)
        self.assertEqual(d.purge_by("2026-11-01T00:00:00Z"), "2026-12-02T00:00:00Z")
        for errado in (0, -1, "168", True, 1.5):
            with self.subTest(errado), self.assertRaises(ValueError):
                databricks.Adapter({"catalog": "c", "schema": "s", "history_retention_hours": errado}, self.ex)

    def test_ler_individual_so_da_lista(self):
        with self.assertRaises(tp.DestinationError):
            self.d.read_individual("e" * 64, ["individual_access_log"])
        self.assertEqual(self.ex.sql_feito, [])

    def test_pessoa_com_as_colunas_velhas_e_versao_anterior(self):
        """Os nomes em inglês ainda não têm versão anterior: uma de mentira prova a regra."""
        velhas = ("person_id", "aceite_ref", "team_id", "origem", "loaded_at")

        class Velha(Anotador):
            def sql(self, texto, parametros=None):
                super().sql(texto, parametros)
                if "information_schema.columns" in texto and parametros["table"] == "person":
                    return [(c,) for c in velhas]
                return []
        self.ex = Velha()
        self.d = databricks.Adapter({"catalog": "cat_teste", "schema": "sch_teste"}, self.ex)
        with mock.patch.dict(tp.PREVIOUS_VERSIONS, {"person": velhas}), \
                self.assertRaises(tp.DestinationError) as e:
            self.d.prepare()
        self.assertIn("earlier load version", str(e.exception))
        self.assertFalse(any(t.startswith(("CREATE", "DROP", "DELETE")) for t, _ in self.ex.sql_feito))

    def test_entrada_vazia_ainda_substitui(self):
        """C1: a entrada sem nenhuma conversa válida tira tudo o que a fonte trouxe."""
        self.com_antigas([("c-velha", "p-velha")], no_nivel=["p-velha"], na_pessoa=["p-velha"])
        self.d.write("input", "m1", AGORA, {"person": [], "judged_conversation": [], "person_behavior_observation": []}, [])
        self.assertIn("DELETE FROM `cat_teste`.`sch_teste`.`judged_conversation` WHERE load_source = :source",
                      [t for t, _ in self.ex.sql_feito])
        self.assertEqual(self.ex.temporarias["people_erase_person"], [{"person_id": "p-velha"}])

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
        d = databricks.Adapter({"catalog": "cat_teste", "schema": "sch_teste"}, QuebraNoMerge())
        dados, _ = tp.load_rows(consolidado(), AGORA, CAT, "synthetic")
        with self.assertRaises(tp.DestinationError) as e:
            d.write("synthetic", "m1", AGORA, dados, [])
        msg = str(e.exception)
        self.assertEqual(msg, "MERGE of judged_conversation: the platform refused (ErroDaPlataforma, "
                              "DELTA_MERGE_UNRESOLVED_EXPRESSION, SQLSTATE 42601)")

    def test_classe_fora_da_forma_nao_sai(self):
        class Estranho(Exception):
            errorClass = "texto livre " + CRU
        self.assertEqual(databricks._error_type(Estranho()), "Estranho")

    def test_semantica_tem_rotulo_por_operacao(self):
        pares = self.d.semantics_sql(semantica.load(), list(tp.TABLES))
        rotulos = [r for r, _ in pares]
        self.assertEqual(len(rotulos), len(set(rotulos)))
        self.assertIn("semantics: NOT NULL on person.person_id", rotulos)
        self.assertIn("semantics: the FK of person_behavior_observation to person", rotulos)

    def test_catalogo_nao_mexe_nas_conversas(self):
        self.d.write("catalog", "c1", AGORA, {"behavior_catalog": []}, [])
        self.assertFalse(any("judged_conversation" in t for t, _ in self.ex.sql_feito))

    def test_tabela_marcada_com_outras_colunas_falha(self):
        """C4: uma versão anterior da própria carga (marcada) com outras colunas falha antes de qualquer gravação."""
        class Velha(Anotador):
            def sql(self, texto, parametros=None):
                super().sql(texto, parametros)
                if "information_schema" in texto:
                    return [("coluna_velha",)] if parametros["table"] == "person" else []
                if texto.startswith("SHOW TBLPROPERTIES"):
                    return [(databricks.PROPERTY, "v0")]
                return []
        ex = Velha()
        d = databricks.Adapter({"catalog": "cat_teste", "schema": "sch_teste"}, ex)
        with self.assertRaises(tp.DestinationError) as e:
            d.prepare()
        self.assertIn("earlier load version", str(e.exception))
        self.assertFalse(any(t.startswith(("CREATE", "DELETE", "MERGE", "DROP")) for t, _ in ex.sql_feito))

    def test_erro_da_plataforma_so_com_o_tipo(self):
        def quebra(texto, parametros=None):
            raise RuntimeError("a linha " + CRU + " não entrou")
        self.ex.sql = quebra
        with self.assertRaises(tp.DestinationError) as e:
            self.d.last_mark("synthetic")
        self.assertNotIn(CRU, str(e.exception))

    def test_semantica_aplica_comentario_e_chaves(self):
        self.d.apply_semantics(semantica.load())
        texto = "\n".join(t for t, _ in self.ex.sql_feito)
        for nome, (_, chave) in tp.TABLES.items():
            self.assertIn(f"COMMENT ON TABLE `cat_teste`.`sch_teste`.`{nome}`", texto)
            self.assertIn(f"ADD CONSTRAINT pk_{nome} PRIMARY KEY ({', '.join(chave)})", texto)
        self.assertIn("FOREIGN KEY (person_id) REFERENCES `cat_teste`.`sch_teste`.`person`", texto)
        self.assertIn("behaviors.semantics.version", texto)

    def test_toda_fk_cita_a_chave_do_destino(self):
        """Retorno da segunda rodada na plataforma: a FK que não cita a PK inteira do destino é recusada
        (SQLSTATE XXKCM). Cada FK cita exatamente as colunas da chave do destino, na ordem, com os mesmos tipos."""
        fks = [s for _, s in self.d.semantics_sql(semantica.load(), list(tp.TABLES)) if "FOREIGN KEY" in s]
        self.assertTrue(fks)
        for s in fks:
            with self.subTest(s[:60]):
                m = re.search(r"`(\w+)` ADD CONSTRAINT \w+ FOREIGN KEY \(([^)]*)\) REFERENCES `[^`]+`\.`[^`]+`\."
                              r"`(\w+)` \(([^)]*)\)", s)
                de, cols, para, cols_para = m.group(1), m.group(2).split(", "), m.group(3), m.group(4).split(", ")
                self.assertEqual(tuple(cols_para), tuple(tp.TABLES[para][1]))
                tipos, tipos_para = dict(tp.TABLES[de][0]), dict(tp.TABLES[para][0])
                self.assertEqual([tipos[c] for c in cols], [tipos_para[c] for c in cols_para])
        # a relação com o catálogo, que não leva a versão, fica só no comentário
        self.assertFalse(any("REFERENCES `cat_teste`.`sch_teste`.`behavior_catalog`" in s for s in fks))


class Semantica(unittest.TestCase):
    GRUPOS = {"individual.json": tp.INDIVIDUAL + tp.DISCOVERY_INDIVIDUAL, "aggregate.json": tp.AGGREGATE,
              "control.json": tp.CONTROL, "discovery.json": tp.DISCOVERY}

    def test_a_semantica_cobre_cada_tabela(self):
        self.assertEqual(semantica.check(tp.TABLES, groups=self.GRUPOS), [])

    def test_grupos_cobrem_todas(self):
        self.assertEqual(set(tp.INDIVIDUAL + tp.DISCOVERY_INDIVIDUAL + tp.AGGREGATE + tp.CONTROL
                             + tp.DISCOVERY), set(tp.TABLES))

    def test_motivo_na_aceita_desacordo(self):
        """F1 da crítica do escopo da 1d: a coluna `na_reason` leva o `desacordo`, e a semântica lista os motivos do
        contrato."""
        c = consolidado()
        oc = next(l for l in c if l["type"] == "occurrence" and l["confirmed"])
        oc.update(verdict="na", na_reason="disagreement", clause_id=None)
        dados, recusadas = tp.load_rows(c, AGORA, CAT)
        self.assertEqual(recusadas, [])
        self.assertIn("disagreement", {l["na_reason"] for l in dados["person_behavior_observation"]})
        valores = semantica.load()["objects"]["person_behavior_observation"]["columns"]["na_reason"]["values"]
        self.assertEqual(tuple(valores), contrato.NA_REASONS)

    def test_os_valores_do_motivo_sao_os_codigos(self):
        sem = semantica.load()
        self.assertEqual(tuple(sem["objects"]["load_rejected"]["columns"]["reason"]["values"]),
                         tp.REASONS)

    def quebrada(self, mexer) -> list[str]:
        sem = copy.deepcopy(semantica.load())
        mexer(sem["objects"])
        return semantica.check(tp.TABLES, sem)

    def test_cobra_descricao_grao_chave_relacoes_e_colunas(self):
        casos = {
            "falta description": lambda p: p["person"]["description"].update(pt=""),
            "falta grain": lambda p: p["person"]["grain"].update(pt=""),
            "a chave": lambda p: p["person"].update(key=["coluna_que_nao_existe"]),
            "não existe na fase": lambda p: p["person_behavior_observation"]["relations"].append(
                {"columns": ["person_id"], "object": "time", "object_columns": ["team_id"], "cardinality": "N:1"}),
            "falta descrição, formato": lambda p: p["judged_conversation"]["columns"]["day"].pop("derived_from"),
            "as colunas não são": lambda p: p["judged_conversation"]["columns"].pop("day"),
            "tabela sem semântica": lambda p: p.pop("person_level"),
            "não cita a chave de behavior_catalog": lambda p: p["person_behavior_observation"]["relations"][2].pop(
                "descriptive_only"),
            "descriptive_only da relação": lambda p: p["person_behavior_observation"]["relations"][2].update(descriptive_only="sim"),
        }
        for pedaco, mexer in casos.items():
            with self.subTest(pedaco):
                self.assertTrue(any(pedaco in e for e in self.quebrada(mexer)), pedaco)

    def test_comentario_sem_aspa_simples(self):
        sem = semantica.load()
        for nome in tp.TABLES:
            self.assertNotIn("'", semantica.object_comment(sem, nome))
            for c in sem["objects"][nome]["columns"]:
                self.assertNotIn("'", semantica.column_comment(sem, nome, c))


if __name__ == "__main__":
    unittest.main()

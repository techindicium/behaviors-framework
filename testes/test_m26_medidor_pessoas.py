"""M26, frente 1d: o gabarito `people-v1` e a medição dos juízes de pessoas (1d-escopo §6 e §9). Só dados inventados.

- o gabarito: 60 casos, 6 por behavior (2 de cada veredito, um de borda), 2 separados para a prova pelo hash; o que
  está gravado é o que o gerador produz; as conversas valem no `conversation/2` e só saem mascaradas;
- o recall do pré-filtro no gabarito é 100% (D-P30): toda dimensão de um caso `true` ou `false` tem gatilho;
- o ato de todo `false` é da pessoa, e a cláusula esperada existe no behavior.
"""

from __future__ import annotations

import collections
import re
import sys
import unittest

from apoio import RAIZ

PESSOAS = RAIZ / "platform" / "people"
GABARITO = RAIZ / "meter" / "answer_keys" / "people-v1"
sys.path.insert(0, str(PESSOAS))
sys.path.insert(0, str(GABARITO))

import catalog as catalogo  # noqa: E402
import contract as contrato  # noqa: E402
import generate as gerar  # noqa: E402
import people_judge as jp  # noqa: E402

COMPS = {c["name"]: c for c in catalogo.load()}


def gabarito() -> dict:
    return jp._read_json(GABARITO / "answer_key.json")


class Gabarito(unittest.TestCase):
    def test_o_gravado_e_o_gerado(self):
        self.assertEqual(gerar.main(["--check"]), 0)

    def test_seis_por_behavior_dois_de_cada_um_de_borda_dois_na_prova(self):
        g = gabarito()
        self.assertEqual((g["name"], g["status"]), ("people-v1", "not_validated"))
        self.assertEqual(g["catalog_version"], catalogo.catalog_version())
        por = collections.defaultdict(list)
        for c in g["cases"]:
            por[c["behavior"]].append(c)
        self.assertEqual(set(por), set(COMPS))
        for nome, cs in por.items():
            self.assertEqual(collections.Counter(c["expected"] for c in cs), {"true": 2, "false": 2, "na": 2}, nome)
            self.assertEqual(sum(c["edge"] for c in cs), 1, nome)
            self.assertEqual(sum(c["holdout"] for c in cs), 2, nome)
            self.assertTrue(all(c["dimension"] == COMPS[nome]["dimension"] for c in cs))

    def test_a_prova_sai_do_hash(self):
        self.assertEqual({c["case"] for c in gabarito()["cases"] if c["holdout"]}, gerar.holdout(gerar.CASES))

    def test_conversas_validas_mascaradas_e_sem_dado_cru(self):
        cru = re.compile(r"@|\d{3}\.\d{3}\.\d{3}-\d{2}|Exemplo#|Joana|Marcos|Tavares")
        for c in gabarito()["cases"]:
            linhas = contrato.read_jsonl(GABARITO / c["file"])
            self.assertEqual(contrato.validate_conversation(linhas), [], c["case"])
            self.assertTrue(linhas[0]["mask"]["applied"], c["case"])
            self.assertEqual(linhas[0]["context"], {"bep": "no", "rung": None})
            self.assertIsNone(cru.search((GABARITO / c["file"]).read_bytes().decode("utf-8")), c["case"])

    def test_recall_do_pre_filtro_e_100(self):
        for c in gabarito()["cases"]:
            if c["expected"] in ("true", "false"):
                f = jp.pre_filter(contrato.read_jsonl(GABARITO / c["file"])[1:])
                self.assertTrue(f[c["dimension"]], c["case"])

    def test_o_false_tem_ato_da_pessoa_e_clausula_do_behavior(self):
        for c in gabarito()["cases"]:
            if c["expected"] != "false":
                self.assertIsNone(c["act_ref"], c["case"])
                continue
            evs = {e["id"]: e for e in contrato.read_jsonl(GABARITO / c["file"])[1:]}
            self.assertEqual(c["accepted_acts"][0], c["act_ref"])
            for a in c["accepted_acts"]:
                self.assertTrue(jp.is_person_act(evs[a]), (c["case"], a))
            secao, n = c["clause_id"].split(":")
            blocos = jp._clause_blocks(catalogo.citable_text(COMPS[c["behavior"]]))
            self.assertLessEqual(int(n), len(blocos[secao]), c["case"])

    def test_o_na_tem_motivo_do_juiz(self):
        for c in gabarito()["cases"]:
            if c["expected"] == "na":
                self.assertIn(c["na_reason"], jp.JUDGE_NA_REASONS, c["case"])

    def test_o_sistema_com_nome_de_pessoa_vira_pessoa_n(self):
        """O caso de borda do `[person-N]` (7a, ponto 1): a máscara troca o nome do sistema, e o esperado é `na`."""
        c = next(c for c in gabarito()["cases"] if c["case"] == "protects-sensitive-data-n2")
        self.assertEqual(c["expected"], "na")
        self.assertIn("[person-", (GABARITO / c["file"]).read_bytes().decode("utf-8"))


# ------------------------------------------------------------------------------------------------ a medição

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
from pathlib import Path  # noqa: E402
from unittest import mock  # noqa: E402

sys.path.insert(0, str(RAIZ / "meter"))
import judge_common as juiz  # noqa: E402
import people_meter as mp  # noqa: E402
import run as rodar  # noqa: E402
import test_m26_juiz_pessoas as tjp  # noqa: E402  (só as funções de apoio; as classes não entram na descoberta)

PRECOS = {"date": "2026-11-18", "per_million": {"input": 3, "output": 15, "cache_read": 0.3, "cache_write_5m": 3.75,
                                                "cache_write_1h": 6}}  # valores fictícios: o código não traz preço
SAL_FICTICIO = "ab" * 32


def julgar(P: Path, d: str, leitura: str = "first", vereditos: dict | None = None):
    """Um julgamento válido para o dossiê `d`: `na` por lacuna em tudo, menos os `true` pedidos (no ato da fixture)."""
    base = P / d / ("" if leitura == "first" else jp.SECOND)
    dossie = jp._read_json(base / jp.DOSSIER_FILE)
    evs = {e["id"]: juiz.visible_text(e).strip()[:12] for e in jp.read_events(P)}
    itens = []
    for c in dossie["behaviors"]:
        if (vereditos or {}).get(c["name"]) == "true":
            oc = {"responsible": "person", "verdict": "true", "ref": tjp.Pasta.ATO, "act_ref": None,
                  "clause": None, "na_reason": None,
                  "quotes": [{"ref": tjp.Pasta.ATO, "literal_excerpt": evs[tjp.Pasta.ATO]}]}
        else:
            oc = {"responsible": "person", "verdict": "na", "ref": "E0001", "act_ref": None, "clause": None,
                  "na_reason": "gap", "quotes": [{"ref": "E0001", "literal_excerpt": evs["E0001"]}]}
        itens.append({"behavior": c["name"], "finding": "visto", "occurrences": [oc]})
    jp._write_json(base / jp.JUDGMENT_FILE, {
        "schema": jp.JUDGMENT_SCHEMA, "conversation": dossie["conversation"], "dimension": d, "reading": leitura,
        "catalog_version": dossie["catalog_version"], "judge_version": jp.JUDGE_VERSION, "judgments": itens})


def transcricao(arq: Path, P: str, leitura: str = "Revisão", inicio: str = "2026-11-18T10:00:00Z",
                fim: str = "2026-11-18T10:01:30Z"):
    """Uma transcrição de subagente fictícia: a resposta `m1` aparece duas vezes (a ferramenta grava um bloco por
    linha), a segunda com a saída maior (D4); a `m2` uma, com o cache escrito em 5 minutos e 1 hora (D5); e uma
    linha sem id nenhum, que conta sozinha."""
    uso1 = {"input_tokens": 10, "output_tokens": 100, "cache_read_input_tokens": 1000,
            "cache_creation_input_tokens": 5000}
    uso1b = dict(uso1, output_tokens=120)
    uso2 = {"input_tokens": 20, "output_tokens": 50, "cache_read_input_tokens": 6000, "cache_creation_input_tokens": 400,
            "cache_creation": {"ephemeral_5m_input_tokens": 300, "ephemeral_1h_input_tokens": 100}}
    uso3 = {"input_tokens": 1, "output_tokens": 1, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
    linhas = [
        {"type": "user", "timestamp": inicio,
         "message": {"role": "user", "content": f"{leitura} da prática da pessoa, dimensão all, na pasta {P}."}},
        {"type": "assistant", "timestamp": "2026-11-18T10:00:20Z", "requestId": "r1",
         "message": {"id": "m1", "usage": uso1, "content": [{"type": "text", "text": "lendo"}]}},
        {"type": "assistant", "timestamp": "2026-11-18T10:00:21Z", "requestId": "r1",
         "message": {"id": "m1", "usage": uso1b, "content": [{"type": "tool_use", "name": "Read"}]}},
        {"type": "assistant", "timestamp": "2026-11-18T10:00:22Z",
         "message": {"usage": uso3, "content": [{"type": "text", "text": "sem id"}]}},
        {"type": "assistant", "timestamp": fim, "requestId": "r2",
         "message": {"id": "m2", "usage": uso2, "content": [{"type": "text", "text": "ok 10"}]}},
    ]
    arq.write_bytes("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in linhas).encode("utf-8"))


class Consumo(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="consumo-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_dedup_pelo_id_o_maior_e_os_cinco_componentes(self):
        transcricao(self.tmp / "agent-a.jsonl", "/x/people-1/points-out-the-error-t1")
        l = mp.read_transcript(self.tmp / "agent-a.jsonl")
        self.assertEqual([l[k] for k in mp.COMPONENTS], [31, 171, 7000, 5300, 100])
        self.assertEqual((l["responses"], l["seconds"]), (3, 90.0))
        self.assertEqual((l["reading"], l["dimension"], l["config"], l["case"]),
                         ("first", "all", "people-1", "points-out-the-error-t1"))

    def test_o_texto_depois_do_pedido_fica_fora_da_pasta(self):
        """O workflow da rodada 1 pôs uma instrução depois do ponto final, na mesma linha; o caminho tem ponto e
        espaço (um usuário com ponto, uma pasta com espaço)."""
        arq = self.tmp / "agent-e.jsonl"
        transcricao(arq, "C:/u/m.lima/Iniciativas IA/people-4/e92165e86236")
        texto = arq.read_bytes().decode("utf-8").replace("e92165e86236.", "e92165e86236. Ao terminar, responda só ok.")
        arq.write_bytes(texto.encode("utf-8"))
        l = mp.read_transcript(arq)
        self.assertEqual((l["config"], l["case"]), ("people-4", "e92165e86236"))
        # a forma longa do fecho (§14), com " no projeto <projeto>" antes da dimensão, também conta
        longo = arq.read_bytes().decode("utf-8").replace("da prática da pessoa, dimensão",
                                                         "da prática da pessoa no projeto vendas-ab12, dimensão")
        self.assertIn("no projeto vendas-ab12", longo)
        arq.write_bytes(longo.encode("utf-8"))
        l = mp.read_transcript(arq)
        self.assertEqual((l["config"], l["case"], l["reading"]), ("people-4", "e92165e86236", "first"))

    def test_segunda_leitura_e_o_que_nao_e_juiz(self):
        transcricao(self.tmp / "agent-b.jsonl", "/x/people-4/c1", leitura="Segunda leitura")
        self.assertEqual(mp.read_transcript(self.tmp / "agent-b.jsonl")["reading"], "second")
        (self.tmp / "agent-c.jsonl").write_bytes(b'{"type":"user","message":{"content":"outra coisa"}}\n')
        self.assertIsNone(mp.read_transcript(self.tmp / "agent-c.jsonl"))

    def test_custo_pela_tabela_com_a_data(self):
        transcricao(self.tmp / "agent-a.jsonl", "/x/people-1/points-out-the-error-t1")
        transcricao(self.tmp / "agent-c.jsonl", "/x/people-1/points-out-the-error-t1", leitura="Segunda leitura")
        (self.tmp / "agent-d.jsonl").write_bytes(b'{"type":"user","message":{"content":"outra coisa"}}\n')
        linhas = mp.consumption(self.tmp, PRECOS)
        self.assertEqual(len(linhas), 2)
        esperado = (31 * 3 + 171 * 15 + 7000 * 0.3 + 5300 * 3.75 + 100 * 6) / 1_000_000
        self.assertAlmostEqual(linhas[0]["cost"], esperado, places=6)
        self.assertEqual(linhas[0]["prices_date"], "2026-11-18")


def resultado_falso(P: Path, behavior: str, veredito: str | None, ref: str = "E0003", dimensao: str = "verify",
                    gatilho: bool = True):
    """Uma P mínima para o `pontuar`: o contexto (só os gatilhos) e, se houver veredito, o resultado."""
    jp._write_json(P / jp.CONTEXT_FILE, {"triggers": {d: gatilho and d == dimensao for d in jp.DIMENSIONS},
                                          "dossiers": []})
    if veredito is not None:
        jp._write_json(P / jp.RESULT_FILE, {"occurrences": [{"behavior": behavior, "verdict": veredito,
                                                                "ref": ref}]})


class Pontuar(unittest.TestCase):
    GAB = {"cases": [
        {"case": "c-t", "behavior": "b-um", "dimension": "verify", "expected": "true", "accepted_acts": [],
         "holdout": True},
        {"case": "c-f", "behavior": "b-um", "dimension": "verify", "expected": "false", "accepted_acts": ["E0003"],
         "holdout": True},
        {"case": "c-n", "behavior": "b-um", "dimension": "verify", "expected": "na", "accepted_acts": [],
         "holdout": False},
    ]}

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pontuar-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_acerto_false_errado_ato_e_recall(self):
        r4, r1 = self.tmp / "people-4", self.tmp / "people-1"
        resultado_falso(r4 / "c-t", "b-um", "true")
        resultado_falso(r4 / "c-f", "b-um", "false")
        resultado_falso(r1 / "c-t", "b-um", "false", gatilho=False)
        resultado_falso(r1 / "c-f", "b-um", None)
        resultado_falso(r4 / "c-n", "b-um", "false")
        resultado_falso(r1 / "c-n", "b-um", None)
        r = mp.score({"people-4": r4, "people-1": r1}, self.GAB)
        self.assertEqual((r["cases"], r["holdout_cases"], r["runs"]), (3, 2, 1))
        self.assertEqual(r["by_behavior"]["b-um|people-4"],
                         {"cases": 3, "hits": 2, "wrong_false": 1, "right_act": 1, "no_result": 0})
        self.assertEqual(r["by_behavior_holdout"]["b-um|people-4"],
                         {"cases": 2, "hits": 2, "wrong_false": 0, "right_act": 1, "no_result": 0})
        self.assertEqual(r["by_behavior"]["b-um|people-1"],
                         {"cases": 3, "hits": 0, "wrong_false": 1, "right_act": 0, "no_result": 2})
        self.assertEqual(r["prefilter_recall"], {"cases": 4, "with_trigger": 3})
        self.assertEqual(r["provisional_measured"], {})  # 2 de 3 fica abaixo de 5/6
        self.assertEqual(r["mark"], "1 rodada")

    def test_rodada_so_da_prova_sem_segunda(self):
        """A opção (a): o caso sem P não entrou na rodada; o placar diz quantos rodaram, a marca e os cortados."""
        r4, r1 = self.tmp / "people-4", self.tmp / "people-1"
        for raiz in (r4, r1):
            resultado_falso(raiz / "c-t", "b-um", "true")
            resultado_falso(raiz / "c-f", "b-um", "false")
        res = jp._read_json(r4 / "c-t" / jp.RESULT_FILE)
        jp._write_json(r4 / "c-t" / jp.RESULT_FILE, {**res, "no_second_reading": "rodada de medição, teto de 8M"})
        r = mp.score({"people-4": r4, "people-1": r1}, self.GAB, left_out_for_cost=["c-x"])
        self.assertEqual(r["cases_run"], {"b-um|people-1": 2, "b-um|people-4": 2})
        self.assertEqual(r["mark"], "1 rodada, só a prova, sem segunda leitura")
        self.assertEqual(r["left_out_for_cost"], ["c-x"])
        self.assertEqual(r["provisional_measured"]["b-um|people-4"]["mark"], r["mark"])
        self.assertEqual(r["by_behavior"]["b-um|people-4"]["no_result"], 0)

    def test_nome_neutro_pelo_mapa_e_a_marca_de_uma_rodada(self):
        r4 = self.tmp / "people-4"
        mapa = {"a1b2c3d4e5f6": "c-t", "0f0f0f0f0f0f": "c-f", "123456abcdef": "c-n"}
        for nome, caso in mapa.items():
            esperado = next(c["expected"] for c in self.GAB["cases"] if c["case"] == caso)
            resultado_falso(r4 / nome, "b-um", esperado)
        r = mp.score({"people-4": r4}, self.GAB, name_map=mapa)
        self.assertEqual(r["by_behavior"]["b-um|people-4"]["hits"], 3)
        self.assertEqual(r["provisional_measured"]["b-um|people-4"]["answer_key"], "not_validated")
        self.assertEqual(r["provisional_measured"]["b-um|people-4"]["runs"], 1)

    def test_pasta_com_nome_errado_falha_alto(self):
        with self.assertRaises(SystemExit):
            mp.score({"people-4-copia": self.tmp}, self.GAB)

    def test_a_espera_e_o_maior_dos_juizes_e_o_gabarito_a_parte(self):
        def l(cfg, caso, leitura, s):
            return {"config": cfg, "case": caso, "reading": leitura, "seconds": s, "cost": 0.5,
                    **{k: 1 for k in mp.COMPONENTS}}
        consumo = [l("people-4", "real1", "first", 60), l("people-4", "real1", "first", 100),
                   l("people-4", "real1", "second", 30), l("people-4", "c-t", "first", 999)]
        g = mp.score({}, self.GAB, consumption_lines=consumo)["spend"]
        self.assertEqual(g["people-4|real"]["mean_wait"], 130.0)
        self.assertEqual((g["people-4|real"]["agents"], g["people-4|real"]["cost"]), (3, 1.5))
        self.assertEqual(g["people-4|answer_key"]["mean_wait"], 999.0)


def placar(a1: dict, a4: dict, gasto: dict | None = None) -> dict:
    por = {}
    for b in a1:
        por[f"{b}|people-1"] = {"hits": a1[b]}
        por[f"{b}|people-4"] = {"hits": a4[b]}
    return {"by_behavior": por, "spend": gasto or {}}


def gasto(c1, e1, c4, e4) -> dict:
    return {"people-1|real": {"cost": c1, "mean_wait": e1}, "people-4|real": {"cost": c4, "mean_wait": e4}}


class Recomendar(unittest.TestCase):
    def test_nao_inferioridade(self):
        self.assertTrue(mp.non_inferior(placar({"a": 1, "b": 2}, {"a": 2, "b": 2})))
        self.assertFalse(mp.non_inferior(placar({"a": 0, "b": 2}, {"a": 2, "b": 2})))  # 2 abaixo num behavior
        quatro = {k: 2 for k in "abcd"}
        self.assertFalse(mp.non_inferior(placar({k: 1 for k in "abcd"}, quatro)))  # 4 abaixo no total
        self.assertTrue(mp.non_inferior(placar({"a": 1, "b": 1, "c": 1, "d": 2}, quatro)))  # 3 abaixo

    def test_a_regra_escrita_antes(self):
        igual = ({"a": 2}, {"a": 2})
        self.assertEqual(mp.recommend(placar({"a": 0}, {"a": 2}, gasto(1, 10, 2, 20)))["judges"], 4)
        self.assertIsNone(mp.recommend(placar(*igual))["judges"])  # D3: sem as reais, sem decisão
        self.assertIsNone(mp.recommend(placar(*igual, {"people-1|real": {"cost": 1, "mean_wait": 1}}))["judges"])
        self.assertEqual(mp.recommend(placar(*igual, gasto(1, 10, 2, 20)))["judges"], 1)
        self.assertEqual(mp.recommend(placar(*igual, gasto(3, 30, 2, 20)))["judges"], 4)
        self.assertEqual(mp.recommend(placar(*igual, gasto(3, 10, 2, 20)))["judges"], 1)  # divergem: D105


class ReguaD105(unittest.TestCase):
    def test_medido(self):
        esperados = ["true", "false", "na", "na", "true", "false"]
        self.assertTrue(mp.d105_yardstick([esperados] * 3, esperados)["measured"])
        self.assertFalse(mp.d105_yardstick([esperados] * 2, esperados)["measured"])  # menos de 3 rodadas

    def test_false_na_maioria_onde_nao_devia(self):
        esperados = ["true"] * 6
        errada = ["false"] + ["true"] * 5
        r = mp.d105_yardstick([errada] * 3, esperados)
        self.assertEqual((r["correct"], r["wrong_false"], r["measured"]), (5, True, False))

    def test_instavel(self):
        esperados = ["true"] * 6
        r = mp.d105_yardstick([esperados, ["na", "na"] + ["true"] * 4, esperados], esperados)
        self.assertEqual((r["correct"], r["stable"], r["measured"]), (6, 4, False))


# ------------------------------------------------------------------------------------------------ rodar: a fase inteira

class Rodar(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="rodar-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.conversas, self.saida = self.tmp / "conversas", self.tmp / "people-1"
        self.cid = contrato.conversation_id("sessao-ficticia", SAL_FICTICIO)
        conversa = tjp.conversa_mascarada()  # com o cabeçalho que o `select` grava (o adaptador)
        conversa[0]["source"] = dict(conversa[0]["source"], adapter="file")
        contrato.write_jsonl(conversa, self.conversas / f"{self.cid}.jsonl")
        (self.tmp / "sal.txt").write_bytes(SAL_FICTICIO.encode("utf-8"))
        (self.tmp / "pessoa.txt").write_bytes(b"pessoa.ficticia\n")

    def cli(self, *args) -> tuple[int, list[str]]:
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = rodar.main(list(args))
        return codigo, saida.getvalue().splitlines()

    def julgar_ate_consolidar(self, vereditos: dict) -> list[str]:
        P = self.saida / self.cid
        for d in jp._read_json(P / jp.CONTEXT_FILE)["dossiers"]:
            julgar(P, d, vereditos=vereditos)
        _, tela = self.cli("consolidate", "--output", str(self.saida))
        for linha in (self.saida / rodar.SECOND_READINGS_FILE).read_bytes().decode("utf-8").splitlines():
            julgar(P, linha.split("\t")[0], "second", vereditos)
        return self.cli("consolidate", "--output", str(self.saida))[1]

    def test_preparar_consolidar_e_exportar(self):
        codigo, tela = self.cli("prepare", "--conversations", str(self.conversas), "--output", str(self.saida),
                                "--judges", "1")
        self.assertEqual((codigo, tela), (0, ["conversas: 1", "dossies: 1"]))
        dossies = (self.saida / rodar.DOSSIERS_FILE).read_bytes().decode("utf-8").splitlines()
        self.assertEqual([l.split("\t")[0] for l in dossies], [jp.ALL])
        tela = self.julgar_ate_consolidar({"person-points-out-the-error": "true"})
        self.assertIn("consolidated: 1", tela)
        arq = self.tmp / "consolidado.jsonl"
        codigo, tela = self.cli("export", "--output", str(self.saida), "--salt", str(self.tmp / "sal.txt"),
                                "--person", str(self.tmp / "pessoa.txt"), "--path", str(arq),
                                "--judged-at", "2026-11-18T12:00:00Z")
        self.assertEqual(codigo, 0)
        linhas = contrato.read_jsonl(arq)
        self.assertEqual(contrato.validate_consolidated(linhas), [])
        self.assertEqual(tela[0], "conversas: 1")
        res = jp._read_json(self.saida / self.cid / jp.RESULT_FILE)
        confirmadas = sum(o["confirmed"] for o in res["occurrences"])
        self.assertEqual(sum(l["type"] == "occurrence" for l in linhas), confirmadas)
        self.assertTrue(all(l["person_id"] == contrato.person_id("pessoa.ficticia", SAL_FICTICIO) for l in linhas))
        bruto = arq.read_bytes().decode("utf-8")
        for proibido in ("pessoa.ficticia", "sessao-ficticia", "trecho", "achado"):
            self.assertNotIn(proibido, bruto)
        # D117 (decisão do produto, 2026-11-25): o texto entra só nos dois campos, a citação e o achado do julgamento
        # ("visto", aqui), e em nenhum outro
        for l in linhas:
            fora = {k: v for k, v in l.items() if k not in ("evidence", "rationale")}
            self.assertNotIn("visto", json.dumps(fora, ensure_ascii=False))
        self.assertTrue(all(l.get("rationale") == "visto" for l in linhas if l["type"] == "occurrence"
                            and l["judged_by"] == "model"))
        codigo, tela = self.cli("report", "--consolidated", str(arq), "--folder", str(self.tmp / "relatorios"))
        self.assertEqual((codigo, tela), (0, ["relatorios: 1"]))
        texto = (self.tmp / "relatorios" / "conversa-01.md").read_bytes().decode("utf-8")
        self.assertNotIn(self.cid, texto)
        with self.assertRaises(ValueError):  # dentro de git, não grava
            self.cli("report", "--consolidated", str(arq), "--folder", str(RAIZ / "nao-grava-aqui"))
        self.assertFalse((RAIZ / "nao-grava-aqui").exists())

    def test_exportar_deixa_de_fora_a_incompleta_e_o_nome_que_nao_e_hmac(self):
        self.cli("prepare", "--conversations", str(self.conversas), "--output", str(self.saida), "--judges", "4")
        shutil.copytree(self.saida / self.cid, self.saida / "caso-do-gabarito")
        self.cli("consolidate", "--output", str(self.saida))  # sem julgamento: incompleta
        self.assertEqual(rodar.export(self.saida, contrato.person_id("p", SAL_FICTICIO), "2026-11-18T12:00:00Z"),
                         [])

    def test_3e_r1_sem_segunda_so_mede_conta_o_que_ficou_fora_e_nao_exporta(self):
        """Decisão C da orquestradora: a rodada sem segunda leitura nunca carrega; a tela diz quantos `false` ficaram
        fora."""
        self.cli("prepare", "--conversations", str(self.conversas), "--output", str(self.saida), "--judges", "1")
        P = self.saida / self.cid
        for d in jp._read_json(P / jp.CONTEXT_FILE)["dossiers"]:
            julgar(P, d, vereditos={"person-points-out-the-error": "false"})
        # C2 (3e-r2): sem `false`, a conversa só vai à segunda leitura se cair na amostra de 1 em 3; aqui, cai
        with mock.patch.object(jp, "conversation_in_sample", return_value=True):
            codigo, tela = self.cli("consolidate", "--output", str(self.saida), "--no-second-reading",
                                    "medição, teto fictício")
        self.assertEqual(codigo, 0)
        conta = dict(l.split(": ") for l in tela)
        res = jp._read_json(P / jp.RESULT_FILE)
        fora = [o for o in res["occurrences"] if not o["confirmed"]]
        self.assertTrue(fora)  # o caso precisa de um escolhido sem segunda leitura
        self.assertEqual((int(conta["nao_confirmadas_sem_segunda"]), int(conta["falsos_sem_segunda"])),
                         (len(fora), sum(o["verdict"] == "false" for o in fora)))
        arq = self.tmp / "consolidado.jsonl"
        with self.assertRaises(SystemExit) as e:
            self.cli("export", "--output", str(self.saida), "--salt", str(self.tmp / "sal.txt"),
                     "--person", str(self.tmp / "pessoa.txt"), "--path", str(arq),
                     "--judged-at", "2026-11-18T12:00:00Z")
        self.assertEqual(str(e.exception.code), rodar.NO_SECOND_READING_NO_LOAD)
        self.assertFalse(arq.exists())

    def test_estimar_e_o_teto(self):
        self.cli("prepare", "--conversations", str(self.conversas), "--output", str(self.saida), "--judges", "4")
        n = len(jp._read_json(self.saida / self.cid / jp.CONTEXT_FILE)["dossiers"])
        codigo, tela = self.cli("measure", "--estimate", "--output", str(self.saida))
        self.assertEqual(codigo, 0)
        self.assertEqual(tela[0], f"subagentes, no pior caso: {2 * n}")
        tokens = int(tela[1].split(": ")[1].split(" ")[0])
        self.assertEqual(tela[2], f"tokens em 3 rodadas: {3 * tokens}")
        self.assertEqual(tela[-1], "teto: ok")
        with mock.patch.object(mp, "TOKEN_CAP", 1):
            codigo, tela = self.cli("measure", "--estimate", "--output", str(self.saida))
        self.assertEqual((codigo, tela[-1]), (2, "teto: passou, não rode"))
        # opção (a): só a primeira leitura, metade dos agentes e dos tokens
        codigo, tela = self.cli("measure", "--estimate", "--first-only", "--output", str(self.saida))
        self.assertEqual(tela[0], f"subagentes, só a primeira leitura: {n}")
        self.assertEqual(2 * int(tela[1].split(": ")[1].split(" ")[0]), tokens)

    def test_3e_r1_estimar_soma_o_custo_fixo_do_tipo_de_agente(self):
        self.cli("prepare", "--conversations", str(self.conversas), "--output", str(self.saida), "--judges", "4")
        w, e = mp.estimate([self.saida]), mp.estimate([self.saida], agent_type="explore")
        diferenca = mp.FIXED_BY_TYPE["workflow"] - mp.FIXED_BY_TYPE["explore"]
        self.assertEqual(w["tokens"] - e["tokens"], w["subagents"] * diferenca)
        self.assertGreaterEqual(w["tokens"], w["subagents"] * mp.FIXED_BY_TYPE["workflow"])
        codigo, tela = self.cli("measure", "--estimate", "--agent-type", "explore", "--output", str(self.saida))
        self.assertEqual(int(tela[1].split(": ")[1].split(" ")[0]), mp.estimate(
            [self.saida], rodar.HERE / "people-judge.md", agent_type="explore")["tokens"])
        with self.assertRaises(ValueError):
            mp.estimate([self.saida], agent_type="outro")

    def test_3e_r1_estimar_calibrado_usa_o_produto_medido(self):
        self.cli("prepare", "--conversations", str(self.conversas), "--output", str(self.saida), "--judges", "4")
        c = mp.estimate([self.saida], agent_type="explore", product_per_agent=32_000)
        self.assertEqual(c["tokens"], c["subagents"] * (mp.FIXED_BY_TYPE["explore"] + 32_000))
        so = mp.estimate([self.saida], first_only=True, agent_type="explore", product_per_agent=32_000)
        self.assertEqual(2 * so["tokens"], c["tokens"])
        codigo, tela = self.cli("measure", "--estimate", "--agent-type", "explore", "--product-per-agent", "32000",
                                "--output", str(self.saida))
        self.assertEqual(int(tela[1].split(": ")[1].split(" ")[0]), c["tokens"])
        for ruim in (0, -1, 3.5):
            with self.subTest(ruim=ruim), self.assertRaises(ValueError):
                mp.estimate([self.saida], product_per_agent=ruim)

    def test_estimar_le_os_arquivos_do_dossie(self):
        """O dossiê com trechos lê o eventos-trechos.jsonl: é ele que entra na conta."""
        self.cli("prepare", "--conversations", str(self.conversas), "--output", str(self.saida), "--judges", "1")
        antes = mp.estimate([self.saida])["tokens"]
        P = self.saida / self.cid
        if jp._read_json(P / jp.ALL / jp.DOSSIER_FILE)["events"] != jp.EXCERPT_EVENTS_FILE:
            self.skipTest("a conversa de teste não tem gatilho em verificar nem em responder")
        with open(P / jp.EXCERPT_REST_FILE, "ab") as f:
            f.write(b"x" * 40000)
        self.assertGreater(mp.estimate([self.saida])["tokens"], antes)

    def gabarito_da_rodada(self) -> tuple[Path, Path]:
        conversas, mapa = self.tmp / "gabarito-rodada", self.tmp / "local" / "mapa.json"
        (self.tmp / "sal-rodada.txt").write_bytes(b"cd" * 32)
        codigo, tela = self.cli("answer-key", "--conversations", str(conversas), "--run-salt",
                                str(self.tmp / "sal-rodada.txt"), "--map-file", str(mapa))
        self.assertEqual((codigo, tela), (0, ["casos: 60"]))
        return conversas, mapa

    def test_o_juiz_nunca_ve_o_id_do_caso(self):
        """D1 da 7a: nenhum arquivo de P, nenhum pedido e nenhum cabeçalho traz o id do caso nem o fim que diz o
        veredito esperado (`-t1`, `-f2`, `-n1`)."""
        conversas, mapa = self.gabarito_da_rodada()
        ids = {c["case"] for c in gabarito()["cases"]}
        self.assertEqual(set(jp._read_json(mapa).values()), ids)
        for cfg, juizes in (("people-4", "4"), ("people-1", "1")):
            self.cli("prepare", "--conversations", str(conversas), "--output", str(self.tmp / cfg), "--judges", juizes)
        textos = []
        for arq in list(conversas.rglob("*")) + list((self.tmp / "people-4").rglob("*")) + \
                list((self.tmp / "people-1").rglob("*")):
            if arq.is_file():
                textos.append(str(arq) + "\n" + arq.read_bytes().decode("utf-8"))
        for cfg in ("people-4", "people-1"):  # os pedidos que a orquestradora monta, pela lista dos dossiês
            for linha in (self.tmp / cfg / rodar.DOSSIERS_FILE).read_bytes().decode("utf-8").splitlines():
                d, P = linha.split("\t")
                textos.append(f"Revisão da prática da pessoa, dimensão {d}, na pasta {P}.")
        self.assertGreater(len(textos), 120)
        for t in textos:
            visto = t.replace(str(self.tmp), "")  # a pasta temporária do teste não é do juiz
            self.assertIsNone(rodar.ID_SUFFIX.search(visto))
            self.assertFalse([i for i in ids if i in visto])

    def test_o_mapa_fica_fora_de_git(self):
        (self.tmp / "sal-rodada.txt").write_bytes(b"cd" * 32)
        with self.assertRaises(SystemExit):
            rodar.neutral_answer_key(self.tmp / "c", b"cd" * 32, RAIZ / "nao-grava-aqui" / "mapa.json")
        self.assertFalse((RAIZ / "nao-grava-aqui").exists())

    def test_medir_pontuar_na_linha_de_comando(self):
        _, mapa = self.gabarito_da_rodada()
        caso = {v: k for k, v in jp._read_json(mapa).items()}
        r4, r1 = self.tmp / "people-4", self.tmp / "people-1"
        for c in gabarito()["cases"]:
            resultado_falso(r4 / caso[c["case"]], c["behavior"], c["expected"], dimensao=c["dimension"])
            resultado_falso(r1 / caso[c["case"]], c["behavior"], c["expected"], dimensao=c["dimension"])
        consumo = self.tmp / "consumo.jsonl"
        contrato.write_jsonl([{"config": cfg, "case": "real1", "reading": "first", "seconds": s, "cost": cu,
                                **{k: 1 for k in mp.COMPONENTS}}
                               for cfg, s, cu in (("people-4", 60, 2.0), ("people-1", 50, 1.0))], consumo)
        res = self.tmp / "placar.json"
        codigo, tela = self.cli("measure", "--score", "--output", str(r4), "--output", str(r1),
                                "--usage", str(consumo), "--map-file", str(mapa), "--result", str(res))
        self.assertEqual(codigo, 0)
        self.assertEqual(tela[0], "casos: 60 (prova: 20); rodadas: 1; marca: 1 rodada")
        self.assertTrue(any(l.startswith("person-points-out-the-error|people-1: 6/6 (prova 2/2; false errado 0,")
                            and l.endswith("medido provisório (1 rodada, gabarito não validado)") for l in tela))
        self.assertEqual(jp._read_json(res)["cases_run"]["person-points-out-the-error|people-4"], 6)
        _, cortados = self.cli("measure", "--score", "--output", str(r4), "--output", str(r1), "--map-file", str(mapa),
                               "--left-out-for-cost", "points-out-the-error-f2,checks-before-using-t2")
        self.assertEqual(cortados[1], "fora da rodada por custo: checks-before-using-t2, points-out-the-error-f2")
        self.assertEqual(tela[-1], "recomendação (o dono do produto escolhe): 1 juiz(es); não-inferior, e não custa nem "
                                   "espera mais")
        self.assertEqual(jp._read_json(res)["recommendation"]["judges"], 1)
        for linha in tela:  # só nomes de behavior e números
            self.assertNotIn("trecho", linha)
        with self.assertRaises(SystemExit):  # D3: a pasta com outro nome
            self.cli("measure", "--score", "--output", str(self.tmp / "local"))

    def test_medir_o_consumo(self):
        sub = self.tmp / "subagents"
        sub.mkdir()
        transcricao(sub / "agent-a.jsonl", str(self.saida / self.cid))
        precos = self.tmp / "precos.json"
        precos.write_bytes(json.dumps(PRECOS).encode("utf-8"))
        codigo, tela = self.cli("measure", "--subagents", str(sub), "--prices", str(precos),
                                "--usage", str(self.tmp / "consumo.jsonl"))
        self.assertEqual((codigo, tela), (0, ["agentes: 1"]))
        self.assertEqual(contrato.read_jsonl(self.tmp / "consumo.jsonl")[0]["config"], "people-1")


if __name__ == "__main__":
    unittest.main()

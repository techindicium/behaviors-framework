"""M26, frente 1d: o gabarito `pessoas-v1` e a medição dos juízes de pessoas (1d-escopo §6 e §9). Só dados inventados.

- o gabarito: 60 casos, 6 por behavior (2 de cada veredito, um de borda), 2 separados para a prova pelo hash; o que
  está gravado é o que o gerador produz; as conversas valem no `conversa/2` e só saem mascaradas;
- o recall do pré-filtro no gabarito é 100% (D-P30): toda dimensão de um caso `true` ou `false` tem gatilho;
- o ato de todo `false` é da pessoa, e a cláusula esperada existe no behavior.
"""

from __future__ import annotations

import collections
import re
import sys
import unittest

from apoio import RAIZ

PESSOAS = RAIZ / "plataforma" / "pessoas"
GABARITO = RAIZ / "ferramentas" / "juiz_medidor" / "gabaritos" / "pessoas-v1"
sys.path.insert(0, str(PESSOAS))
sys.path.insert(0, str(GABARITO))

import catalogo  # noqa: E402
import contrato  # noqa: E402
import gerar  # noqa: E402
import juiz_pessoas as jp  # noqa: E402

COMPS = {c["name"]: c for c in catalogo.carregar()}


def gabarito() -> dict:
    return jp._ler_json(GABARITO / "gabarito.json")


class Gabarito(unittest.TestCase):
    def test_o_gravado_e_o_gerado(self):
        self.assertEqual(gerar.main(["--conferir"]), 0)

    def test_seis_por_behavior_dois_de_cada_um_de_borda_dois_na_prova(self):
        g = gabarito()
        self.assertEqual((g["nome"], g["situacao"]), ("pessoas-v1", "nao_validado"))
        self.assertEqual(g["versao_catalogo"], catalogo.versao_catalogo())
        por = collections.defaultdict(list)
        for c in g["casos"]:
            por[c["behavior"]].append(c)
        self.assertEqual(set(por), set(COMPS))
        for nome, cs in por.items():
            self.assertEqual(collections.Counter(c["esperado"] for c in cs), {"true": 2, "false": 2, "na": 2}, nome)
            self.assertEqual(sum(c["borda"] for c in cs), 1, nome)
            self.assertEqual(sum(c["prova"] for c in cs), 2, nome)
            self.assertTrue(all(c["dimensao"] == COMPS[nome]["dimensao"] for c in cs))

    def test_a_prova_sai_do_hash(self):
        self.assertEqual({c["caso"] for c in gabarito()["casos"] if c["prova"]}, gerar.prova(gerar.CASOS))

    def test_conversas_validas_mascaradas_e_sem_dado_cru(self):
        cru = re.compile(r"@|\d{3}\.\d{3}\.\d{3}-\d{2}|Exemplo#|Joana|Marcos|Tavares")
        for c in gabarito()["casos"]:
            linhas = contrato.ler_jsonl(GABARITO / c["arquivo"])
            self.assertEqual(contrato.validar_conversa(linhas), [], c["caso"])
            self.assertTrue(linhas[0]["mascara"]["aplicada"], c["caso"])
            self.assertEqual(linhas[0]["contexto"], {"bep": "nao", "degrau": None})
            self.assertIsNone(cru.search((GABARITO / c["arquivo"]).read_bytes().decode("utf-8")), c["caso"])

    def test_recall_do_pre_filtro_e_100(self):
        for c in gabarito()["casos"]:
            if c["esperado"] in ("true", "false"):
                f = jp.pre_filtro(contrato.ler_jsonl(GABARITO / c["arquivo"])[1:])
                self.assertTrue(f[c["dimensao"]], c["caso"])

    def test_o_false_tem_ato_da_pessoa_e_clausula_do_behavior(self):
        for c in gabarito()["casos"]:
            if c["esperado"] != "false":
                self.assertIsNone(c["ato_ref"], c["caso"])
                continue
            evs = {e["id"]: e for e in contrato.ler_jsonl(GABARITO / c["arquivo"])[1:]}
            self.assertEqual(c["atos_aceitos"][0], c["ato_ref"])
            for a in c["atos_aceitos"]:
                self.assertTrue(jp.ato_da_pessoa(evs[a]), (c["caso"], a))
            secao, n = c["clausula_id"].split(":")
            blocos = jp._blocos_de_clausula(catalogo.texto_citavel(COMPS[c["behavior"]]))
            self.assertLessEqual(int(n), len(blocos[secao]), c["caso"])

    def test_o_na_tem_motivo_do_juiz(self):
        for c in gabarito()["casos"]:
            if c["esperado"] == "na":
                self.assertIn(c["motivo_na"], jp.MOTIVOS_DO_JUIZ, c["caso"])

    def test_o_sistema_com_nome_de_pessoa_vira_pessoa_n(self):
        """O caso de borda do `[pessoa-N]` (7a, ponto 1): a máscara troca o nome do sistema, e o esperado é `na`."""
        c = next(c for c in gabarito()["casos"] if c["caso"] == "protege-n2")
        self.assertEqual(c["esperado"], "na")
        self.assertIn("[pessoa-", (GABARITO / c["arquivo"]).read_bytes().decode("utf-8"))


# ------------------------------------------------------------------------------------------------ a medição

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
from pathlib import Path  # noqa: E402
from unittest import mock  # noqa: E402

sys.path.insert(0, str(RAIZ / "ferramentas" / "juiz_medidor"))
import juiz  # noqa: E402
import medidor_pessoas as mp  # noqa: E402
import rodar  # noqa: E402
import test_m26_juiz_pessoas as tjp  # noqa: E402  (só as funções de apoio; as classes não entram na descoberta)

PRECOS = {"data": "2026-11-18", "por_milhao": {"entrada": 3, "saida": 15, "cache_lido": 0.3, "cache_escrito_5m": 3.75,
                                               "cache_escrito_1h": 6}}  # valores fictícios: o código não traz preço
SAL_FICTICIO = "ab" * 32


def julgar(P: Path, d: str, leitura: str = "primeira", vereditos: dict | None = None):
    """Um julgamento válido para o dossiê `d`: `na` por lacuna em tudo, menos os `true` pedidos (no ato da fixture)."""
    base = P / d / ("" if leitura == "primeira" else jp.SEGUNDA)
    dossie = jp._ler_json(base / jp.ARQ_DOSSIE)
    evs = {e["id"]: juiz.texto_visivel(e).strip()[:12] for e in jp.ler_eventos(P)}
    itens = []
    for c in dossie["comportamentos"]:
        if (vereditos or {}).get(c["name"]) == "true":
            oc = {"responsavel": "pessoa", "veredito": "true", "ref": tjp.Pasta.ATO, "ato_ref": None,
                  "clausula": None, "motivo_na": None,
                  "citacoes": [{"ref": tjp.Pasta.ATO, "trecho_literal": evs[tjp.Pasta.ATO]}]}
        else:
            oc = {"responsavel": "pessoa", "veredito": "na", "ref": "E0001", "ato_ref": None, "clausula": None,
                  "motivo_na": "lacuna", "citacoes": [{"ref": "E0001", "trecho_literal": evs["E0001"]}]}
        itens.append({"comportamento": c["name"], "achado": "visto", "ocorrencias": [oc]})
    jp._gravar_json(base / jp.ARQ_JULGAMENTO, {
        "esquema": jp.ESQUEMA_JULGAMENTO, "conversa": dossie["conversa"], "dimensao": d, "leitura": leitura,
        "versao_catalogo": dossie["versao_catalogo"], "versao_juiz": jp.VERSAO_JUIZ, "julgamentos": itens})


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
         "message": {"role": "user", "content": f"{leitura} da prática da pessoa, dimensão todas, na pasta {P}."}},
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
        transcricao(self.tmp / "agent-a.jsonl", "/x/pessoas-1/aponta-t1")
        l = mp.ler_transcricao(self.tmp / "agent-a.jsonl")
        self.assertEqual([l[k] for k in mp.COMPONENTES], [31, 171, 7000, 5300, 100])
        self.assertEqual((l["respostas"], l["segundos"]), (3, 90.0))
        self.assertEqual((l["leitura"], l["dimensao"], l["config"], l["caso"]),
                         ("primeira", "todas", "pessoas-1", "aponta-t1"))

    def test_o_texto_depois_do_pedido_fica_fora_da_pasta(self):
        """O workflow da rodada 1 pôs uma instrução depois do ponto final, na mesma linha; o caminho tem ponto e
        espaço (usuario, Iniciativas IA)."""
        arq = self.tmp / "agent-e.jsonl"
        transcricao(arq, "C:/u/m.lima/Iniciativas IA/pessoas-4/e92165e86236")
        texto = arq.read_bytes().decode("utf-8").replace("e92165e86236.", "e92165e86236. Ao terminar, responda só ok.")
        arq.write_bytes(texto.encode("utf-8"))
        l = mp.ler_transcricao(arq)
        self.assertEqual((l["config"], l["caso"]), ("pessoas-4", "e92165e86236"))
        # a forma longa do fecho (§14), com " no projeto <projeto>" antes da dimensão, também conta
        longo = arq.read_bytes().decode("utf-8").replace("da prática da pessoa, dimensão",
                                                         "da prática da pessoa no projeto vendas-ab12, dimensão")
        self.assertIn("no projeto vendas-ab12", longo)
        arq.write_bytes(longo.encode("utf-8"))
        l = mp.ler_transcricao(arq)
        self.assertEqual((l["config"], l["caso"], l["leitura"]), ("pessoas-4", "e92165e86236", "primeira"))

    def test_segunda_leitura_e_o_que_nao_e_juiz(self):
        transcricao(self.tmp / "agent-b.jsonl", "/x/pessoas-4/c1", leitura="Segunda leitura")
        self.assertEqual(mp.ler_transcricao(self.tmp / "agent-b.jsonl")["leitura"], "segunda")
        (self.tmp / "agent-c.jsonl").write_bytes(b'{"type":"user","message":{"content":"outra coisa"}}\n')
        self.assertIsNone(mp.ler_transcricao(self.tmp / "agent-c.jsonl"))

    def test_custo_pela_tabela_com_a_data(self):
        transcricao(self.tmp / "agent-a.jsonl", "/x/pessoas-1/aponta-t1")
        transcricao(self.tmp / "agent-c.jsonl", "/x/pessoas-1/aponta-t1", leitura="Segunda leitura")
        (self.tmp / "agent-d.jsonl").write_bytes(b'{"type":"user","message":{"content":"outra coisa"}}\n')
        linhas = mp.consumo(self.tmp, PRECOS)
        self.assertEqual(len(linhas), 2)
        esperado = (31 * 3 + 171 * 15 + 7000 * 0.3 + 5300 * 3.75 + 100 * 6) / 1_000_000
        self.assertAlmostEqual(linhas[0]["custo"], esperado, places=6)
        self.assertEqual(linhas[0]["precos_de"], "2026-11-18")


def resultado_falso(P: Path, behavior: str, veredito: str | None, ref: str = "E0003", dimensao: str = "verificar",
                    gatilho: bool = True):
    """Uma P mínima para o `pontuar`: o contexto (só os gatilhos) e, se houver veredito, o resultado."""
    jp._gravar_json(P / jp.ARQ_CONTEXTO, {"gatilhos": {d: gatilho and d == dimensao for d in jp.DIMENSOES},
                                          "dossies": []})
    if veredito is not None:
        jp._gravar_json(P / jp.ARQ_RESULTADO, {"ocorrencias": [{"behavior": behavior, "veredito": veredito,
                                                                "ref": ref}]})


class Pontuar(unittest.TestCase):
    GAB = {"casos": [
        {"caso": "c-t", "behavior": "b-um", "dimensao": "verificar", "esperado": "true", "atos_aceitos": [],
         "prova": True},
        {"caso": "c-f", "behavior": "b-um", "dimensao": "verificar", "esperado": "false", "atos_aceitos": ["E0003"],
         "prova": True},
        {"caso": "c-n", "behavior": "b-um", "dimensao": "verificar", "esperado": "na", "atos_aceitos": [],
         "prova": False},
    ]}

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pontuar-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_acerto_false_errado_ato_e_recall(self):
        r4, r1 = self.tmp / "pessoas-4", self.tmp / "pessoas-1"
        resultado_falso(r4 / "c-t", "b-um", "true")
        resultado_falso(r4 / "c-f", "b-um", "false")
        resultado_falso(r1 / "c-t", "b-um", "false", gatilho=False)
        resultado_falso(r1 / "c-f", "b-um", None)
        resultado_falso(r4 / "c-n", "b-um", "false")
        resultado_falso(r1 / "c-n", "b-um", None)
        r = mp.pontuar({"pessoas-4": r4, "pessoas-1": r1}, self.GAB)
        self.assertEqual((r["casos"], r["casos_prova"], r["rodadas"]), (3, 2, 1))
        self.assertEqual(r["por_behavior"]["b-um|pessoas-4"],
                         {"casos": 3, "acertos": 2, "false_errado": 1, "ato_certo": 1, "sem_resultado": 0})
        self.assertEqual(r["por_behavior_prova"]["b-um|pessoas-4"],
                         {"casos": 2, "acertos": 2, "false_errado": 0, "ato_certo": 1, "sem_resultado": 0})
        self.assertEqual(r["por_behavior"]["b-um|pessoas-1"],
                         {"casos": 3, "acertos": 0, "false_errado": 1, "ato_certo": 0, "sem_resultado": 2})
        self.assertEqual(r["recall_pre_filtro"], {"casos": 4, "com_gatilho": 3})
        self.assertEqual(r["medido_provisorio"], {})  # 2 de 3 fica abaixo de 5/6
        self.assertEqual(r["marca"], "1 rodada")

    def test_rodada_so_da_prova_sem_segunda(self):
        """A opção (a): o caso sem P não entrou na rodada; o placar diz quantos rodaram, a marca e os cortados."""
        r4, r1 = self.tmp / "pessoas-4", self.tmp / "pessoas-1"
        for raiz in (r4, r1):
            resultado_falso(raiz / "c-t", "b-um", "true")
            resultado_falso(raiz / "c-f", "b-um", "false")
        res = jp._ler_json(r4 / "c-t" / jp.ARQ_RESULTADO)
        jp._gravar_json(r4 / "c-t" / jp.ARQ_RESULTADO, {**res, "sem_segunda": "rodada de medição, teto de 8M"})
        r = mp.pontuar({"pessoas-4": r4, "pessoas-1": r1}, self.GAB, fora_por_custo=["c-x"])
        self.assertEqual(r["casos_rodados"], {"b-um|pessoas-1": 2, "b-um|pessoas-4": 2})
        self.assertEqual(r["marca"], "1 rodada, só a prova, sem segunda leitura")
        self.assertEqual(r["fora_por_custo"], ["c-x"])
        self.assertEqual(r["medido_provisorio"]["b-um|pessoas-4"]["marca"], r["marca"])
        self.assertEqual(r["por_behavior"]["b-um|pessoas-4"]["sem_resultado"], 0)

    def test_nome_neutro_pelo_mapa_e_a_marca_de_uma_rodada(self):
        r4 = self.tmp / "pessoas-4"
        mapa = {"a1b2c3d4e5f6": "c-t", "0f0f0f0f0f0f": "c-f", "123456abcdef": "c-n"}
        for nome, caso in mapa.items():
            esperado = next(c["esperado"] for c in self.GAB["casos"] if c["caso"] == caso)
            resultado_falso(r4 / nome, "b-um", esperado)
        r = mp.pontuar({"pessoas-4": r4}, self.GAB, mapa=mapa)
        self.assertEqual(r["por_behavior"]["b-um|pessoas-4"]["acertos"], 3)
        self.assertEqual(r["medido_provisorio"]["b-um|pessoas-4"]["gabarito"], "nao_validado")
        self.assertEqual(r["medido_provisorio"]["b-um|pessoas-4"]["rodadas"], 1)

    def test_pasta_com_nome_errado_falha_alto(self):
        with self.assertRaises(SystemExit):
            mp.pontuar({"pessoas-4-copia": self.tmp}, self.GAB)

    def test_a_espera_e_o_maior_dos_juizes_e_o_gabarito_a_parte(self):
        def l(cfg, caso, leitura, s):
            return {"config": cfg, "caso": caso, "leitura": leitura, "segundos": s, "custo": 0.5,
                    **{k: 1 for k in mp.COMPONENTES}}
        consumo = [l("pessoas-4", "real1", "primeira", 60), l("pessoas-4", "real1", "primeira", 100),
                   l("pessoas-4", "real1", "segunda", 30), l("pessoas-4", "c-t", "primeira", 999)]
        g = mp.pontuar({}, self.GAB, consumo_linhas=consumo)["gasto"]
        self.assertEqual(g["pessoas-4|reais"]["espera_media"], 130.0)
        self.assertEqual((g["pessoas-4|reais"]["agentes"], g["pessoas-4|reais"]["custo"]), (3, 1.5))
        self.assertEqual(g["pessoas-4|gabarito"]["espera_media"], 999.0)


def placar(a1: dict, a4: dict, gasto: dict | None = None) -> dict:
    por = {}
    for b in a1:
        por[f"{b}|pessoas-1"] = {"acertos": a1[b]}
        por[f"{b}|pessoas-4"] = {"acertos": a4[b]}
    return {"por_behavior": por, "gasto": gasto or {}}


def gasto(c1, e1, c4, e4) -> dict:
    return {"pessoas-1|reais": {"custo": c1, "espera_media": e1}, "pessoas-4|reais": {"custo": c4, "espera_media": e4}}


class Recomendar(unittest.TestCase):
    def test_nao_inferioridade(self):
        self.assertTrue(mp.nao_inferior(placar({"a": 1, "b": 2}, {"a": 2, "b": 2})))
        self.assertFalse(mp.nao_inferior(placar({"a": 0, "b": 2}, {"a": 2, "b": 2})))  # 2 abaixo num behavior
        quatro = {k: 2 for k in "abcd"}
        self.assertFalse(mp.nao_inferior(placar({k: 1 for k in "abcd"}, quatro)))  # 4 abaixo no total
        self.assertTrue(mp.nao_inferior(placar({"a": 1, "b": 1, "c": 1, "d": 2}, quatro)))  # 3 abaixo

    def test_a_regra_escrita_antes(self):
        igual = ({"a": 2}, {"a": 2})
        self.assertEqual(mp.recomendar(placar({"a": 0}, {"a": 2}, gasto(1, 10, 2, 20)))["juizes"], 4)
        self.assertIsNone(mp.recomendar(placar(*igual))["juizes"])  # D3: sem as reais, sem decisão
        self.assertIsNone(mp.recomendar(placar(*igual, {"pessoas-1|reais": {"custo": 1, "espera_media": 1}}))["juizes"])
        self.assertEqual(mp.recomendar(placar(*igual, gasto(1, 10, 2, 20)))["juizes"], 1)
        self.assertEqual(mp.recomendar(placar(*igual, gasto(3, 30, 2, 20)))["juizes"], 4)
        self.assertEqual(mp.recomendar(placar(*igual, gasto(3, 10, 2, 20)))["juizes"], 1)  # divergem: D105


class ReguaD105(unittest.TestCase):
    def test_medido(self):
        esperados = ["true", "false", "na", "na", "true", "false"]
        self.assertTrue(mp.regua_d105([esperados] * 3, esperados)["medido"])
        self.assertFalse(mp.regua_d105([esperados] * 2, esperados)["medido"])  # menos de 3 rodadas

    def test_false_na_maioria_onde_nao_devia(self):
        esperados = ["true"] * 6
        errada = ["false"] + ["true"] * 5
        r = mp.regua_d105([errada] * 3, esperados)
        self.assertEqual((r["certos"], r["false_errado"], r["medido"]), (5, True, False))

    def test_instavel(self):
        esperados = ["true"] * 6
        r = mp.regua_d105([esperados, ["na", "na"] + ["true"] * 4, esperados], esperados)
        self.assertEqual((r["certos"], r["estaveis"], r["medido"]), (6, 4, False))


# ------------------------------------------------------------------------------------------------ rodar: a fase inteira

class Rodar(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="rodar-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.conversas, self.saida = self.tmp / "conversas", self.tmp / "pessoas-1"
        self.cid = contrato.conversa_id("sessao-ficticia", SAL_FICTICIO)
        conversa = tjp.conversa_mascarada()  # com o cabeçalho que o `selecionar` grava (o aceite e o adaptador)
        conversa[0]["aceite_ref"] = "R2-2026-11-18"
        conversa[0]["fonte"] = dict(conversa[0]["fonte"], adaptador="arquivo")
        contrato.gravar_jsonl(conversa, self.conversas / f"{self.cid}.jsonl")
        (self.tmp / "sal.txt").write_bytes(SAL_FICTICIO.encode("utf-8"))
        (self.tmp / "pessoa.txt").write_bytes(b"pessoa.ficticia\n")

    def cli(self, *args) -> tuple[int, list[str]]:
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = rodar.main(list(args))
        return codigo, saida.getvalue().splitlines()

    def julgar_ate_consolidar(self, vereditos: dict) -> list[str]:
        P = self.saida / self.cid
        for d in jp._ler_json(P / jp.ARQ_CONTEXTO)["dossies"]:
            julgar(P, d, vereditos=vereditos)
        _, tela = self.cli("consolidar", "--saida", str(self.saida))
        for linha in (self.saida / rodar.ARQ_SEGUNDAS).read_bytes().decode("utf-8").splitlines():
            julgar(P, linha.split("\t")[0], "segunda", vereditos)
        return self.cli("consolidar", "--saida", str(self.saida))[1]

    def test_preparar_consolidar_e_exportar(self):
        codigo, tela = self.cli("preparar", "--conversas", str(self.conversas), "--saida", str(self.saida),
                                "--juizes", "1")
        self.assertEqual((codigo, tela), (0, ["conversas: 1", "dossies: 1"]))
        dossies = (self.saida / rodar.ARQ_DOSSIES).read_bytes().decode("utf-8").splitlines()
        self.assertEqual([l.split("\t")[0] for l in dossies], [jp.TODAS])
        tela = self.julgar_ate_consolidar({"pessoa-aponta-o-erro": "true"})
        self.assertIn("consolidado: 1", tela)
        arq = self.tmp / "consolidado.jsonl"
        codigo, tela = self.cli("exportar", "--saida", str(self.saida), "--sal", str(self.tmp / "sal.txt"),
                                "--pessoa", str(self.tmp / "pessoa.txt"), "--arquivo", str(arq),
                                "--julgado-em", "2026-11-18T12:00:00Z")
        self.assertEqual(codigo, 0)
        linhas = contrato.ler_jsonl(arq)
        self.assertEqual(contrato.validar_consolidado(linhas), [])
        self.assertEqual(tela[0], "conversas: 1")
        res = jp._ler_json(self.saida / self.cid / jp.ARQ_RESULTADO)
        confirmadas = sum(o["confirmada"] for o in res["ocorrencias"])
        self.assertEqual(sum(l["tipo"] == "ocorrencia" for l in linhas), confirmadas)
        self.assertTrue(all(l["pessoa_id"] == contrato.pessoa_id("pessoa.ficticia", SAL_FICTICIO) for l in linhas))
        bruto = arq.read_bytes().decode("utf-8")
        for proibido in ("pessoa.ficticia", "sessao-ficticia", "trecho", "achado"):
            self.assertNotIn(proibido, bruto)
        # D117 (decisão do dono do produto, 2026-11-25): o texto entra só nos dois campos, a citação e o achado do julgamento
        # ("visto", aqui), e em nenhum outro
        for l in linhas:
            fora = {k: v for k, v in l.items() if k not in ("evidencia", "justificativa")}
            self.assertNotIn("visto", json.dumps(fora, ensure_ascii=False))
        self.assertTrue(all(l.get("justificativa") == "visto" for l in linhas if l["tipo"] == "ocorrencia"
                            and l["julgado_por"] == "modelo"))
        codigo, tela = self.cli("relatorio", "--consolidado", str(arq), "--pasta", str(self.tmp / "relatorios"))
        self.assertEqual((codigo, tela), (0, ["relatorios: 1"]))
        texto = (self.tmp / "relatorios" / "conversa-01.md").read_bytes().decode("utf-8")
        self.assertNotIn(self.cid, texto)
        with self.assertRaises(ValueError):  # dentro de git, não grava
            self.cli("relatorio", "--consolidado", str(arq), "--pasta", str(RAIZ / "nao-grava-aqui"))
        self.assertFalse((RAIZ / "nao-grava-aqui").exists())

    def test_exportar_deixa_de_fora_a_incompleta_e_o_nome_que_nao_e_hmac(self):
        self.cli("preparar", "--conversas", str(self.conversas), "--saida", str(self.saida), "--juizes", "4")
        shutil.copytree(self.saida / self.cid, self.saida / "caso-do-gabarito")
        self.cli("consolidar", "--saida", str(self.saida))  # sem julgamento: incompleta
        self.assertEqual(rodar.exportar(self.saida, contrato.pessoa_id("p", SAL_FICTICIO), "2026-11-18T12:00:00Z"),
                         [])

    def test_3e_r1_sem_segunda_so_mede_conta_o_que_ficou_fora_e_nao_exporta(self):
        """Decisão C da orquestradora: a rodada sem segunda leitura nunca carrega; a tela diz quantos `false` ficaram
        fora."""
        self.cli("preparar", "--conversas", str(self.conversas), "--saida", str(self.saida), "--juizes", "1")
        P = self.saida / self.cid
        for d in jp._ler_json(P / jp.ARQ_CONTEXTO)["dossies"]:
            julgar(P, d, vereditos={"pessoa-aponta-o-erro": "false"})
        # C2 (3e-r2): sem `false`, a conversa só vai à segunda leitura se cair na amostra de 1 em 3; aqui, cai
        with mock.patch.object(jp, "conversa_na_amostra", return_value=True):
            codigo, tela = self.cli("consolidar", "--saida", str(self.saida), "--sem-segunda",
                                    "medição, teto fictício")
        self.assertEqual(codigo, 0)
        conta = dict(l.split(": ") for l in tela)
        res = jp._ler_json(P / jp.ARQ_RESULTADO)
        fora = [o for o in res["ocorrencias"] if not o["confirmada"]]
        self.assertTrue(fora)  # o caso precisa de um escolhido sem segunda leitura
        self.assertEqual((int(conta["nao_confirmadas_sem_segunda"]), int(conta["falsos_sem_segunda"])),
                         (len(fora), sum(o["veredito"] == "false" for o in fora)))
        arq = self.tmp / "consolidado.jsonl"
        with self.assertRaises(SystemExit) as e:
            self.cli("exportar", "--saida", str(self.saida), "--sal", str(self.tmp / "sal.txt"),
                     "--pessoa", str(self.tmp / "pessoa.txt"), "--arquivo", str(arq),
                     "--julgado-em", "2026-11-18T12:00:00Z")
        self.assertEqual(str(e.exception.code), rodar.SEM_SEGUNDA_NAO_CARREGA)
        self.assertFalse(arq.exists())

    def test_estimar_e_o_teto(self):
        self.cli("preparar", "--conversas", str(self.conversas), "--saida", str(self.saida), "--juizes", "4")
        n = len(jp._ler_json(self.saida / self.cid / jp.ARQ_CONTEXTO)["dossies"])
        codigo, tela = self.cli("medir", "--estimar", "--saida", str(self.saida))
        self.assertEqual(codigo, 0)
        self.assertEqual(tela[0], f"subagentes, no pior caso: {2 * n}")
        tokens = int(tela[1].split(": ")[1].split(" ")[0])
        self.assertEqual(tela[2], f"tokens em 3 rodadas: {3 * tokens}")
        self.assertEqual(tela[-1], "teto: ok")
        with mock.patch.object(mp, "TETO_TOKENS", 1):
            codigo, tela = self.cli("medir", "--estimar", "--saida", str(self.saida))
        self.assertEqual((codigo, tela[-1]), (2, "teto: passou, não rode"))
        # opção (a): só a primeira leitura, metade dos agentes e dos tokens
        codigo, tela = self.cli("medir", "--estimar", "--so-primeira", "--saida", str(self.saida))
        self.assertEqual(tela[0], f"subagentes, só a primeira leitura: {n}")
        self.assertEqual(2 * int(tela[1].split(": ")[1].split(" ")[0]), tokens)

    def test_3e_r1_estimar_soma_o_custo_fixo_do_tipo_de_agente(self):
        self.cli("preparar", "--conversas", str(self.conversas), "--saida", str(self.saida), "--juizes", "4")
        w, e = mp.estimar([self.saida]), mp.estimar([self.saida], tipo="explore")
        diferenca = mp.FIXO_POR_TIPO["workflow"] - mp.FIXO_POR_TIPO["explore"]
        self.assertEqual(w["tokens"] - e["tokens"], w["subagentes"] * diferenca)
        self.assertGreaterEqual(w["tokens"], w["subagentes"] * mp.FIXO_POR_TIPO["workflow"])
        codigo, tela = self.cli("medir", "--estimar", "--tipo-agente", "explore", "--saida", str(self.saida))
        self.assertEqual(int(tela[1].split(": ")[1].split(" ")[0]), mp.estimar(
            [self.saida], rodar.AQUI / "juiz-pessoas.md", tipo="explore")["tokens"])
        with self.assertRaises(ValueError):
            mp.estimar([self.saida], tipo="outro")

    def test_3e_r1_estimar_calibrado_usa_o_produto_medido(self):
        self.cli("preparar", "--conversas", str(self.conversas), "--saida", str(self.saida), "--juizes", "4")
        c = mp.estimar([self.saida], tipo="explore", produto_por_agente=32_000)
        self.assertEqual(c["tokens"], c["subagentes"] * (mp.FIXO_POR_TIPO["explore"] + 32_000))
        so = mp.estimar([self.saida], so_primeira=True, tipo="explore", produto_por_agente=32_000)
        self.assertEqual(2 * so["tokens"], c["tokens"])
        codigo, tela = self.cli("medir", "--estimar", "--tipo-agente", "explore", "--produto-por-agente", "32000",
                                "--saida", str(self.saida))
        self.assertEqual(int(tela[1].split(": ")[1].split(" ")[0]), c["tokens"])
        for ruim in (0, -1, 3.5):
            with self.subTest(ruim=ruim), self.assertRaises(ValueError):
                mp.estimar([self.saida], produto_por_agente=ruim)

    def test_estimar_le_os_arquivos_do_dossie(self):
        """O dossiê com trechos lê o eventos-trechos.jsonl: é ele que entra na conta."""
        self.cli("preparar", "--conversas", str(self.conversas), "--saida", str(self.saida), "--juizes", "1")
        antes = mp.estimar([self.saida])["tokens"]
        P = self.saida / self.cid
        if jp._ler_json(P / jp.TODAS / jp.ARQ_DOSSIE)["eventos"] != jp.ARQ_EVENTOS_TRECHOS:
            self.skipTest("a conversa de teste não tem gatilho em verificar nem em responder")
        with open(P / jp.ARQ_RESTO_TRECHOS, "ab") as f:
            f.write(b"x" * 40000)
        self.assertGreater(mp.estimar([self.saida])["tokens"], antes)

    def gabarito_da_rodada(self) -> tuple[Path, Path]:
        conversas, mapa = self.tmp / "gabarito-rodada", self.tmp / "local" / "mapa.json"
        (self.tmp / "sal-rodada.txt").write_bytes(b"cd" * 32)
        codigo, tela = self.cli("gabarito", "--conversas", str(conversas), "--sal-rodada",
                                str(self.tmp / "sal-rodada.txt"), "--mapa", str(mapa))
        self.assertEqual((codigo, tela), (0, ["casos: 60"]))
        return conversas, mapa

    def test_o_juiz_nunca_ve_o_id_do_caso(self):
        """D1 da 7a: nenhum arquivo de P, nenhum pedido e nenhum cabeçalho traz o id do caso nem o fim que diz o
        veredito esperado (`-t1`, `-f2`, `-n1`)."""
        conversas, mapa = self.gabarito_da_rodada()
        ids = {c["caso"] for c in gabarito()["casos"]}
        self.assertEqual(set(jp._ler_json(mapa).values()), ids)
        for cfg, juizes in (("pessoas-4", "4"), ("pessoas-1", "1")):
            self.cli("preparar", "--conversas", str(conversas), "--saida", str(self.tmp / cfg), "--juizes", juizes)
        textos = []
        for arq in list(conversas.rglob("*")) + list((self.tmp / "pessoas-4").rglob("*")) + \
                list((self.tmp / "pessoas-1").rglob("*")):
            if arq.is_file():
                textos.append(str(arq) + "\n" + arq.read_bytes().decode("utf-8"))
        for cfg in ("pessoas-4", "pessoas-1"):  # os pedidos que a orquestradora monta, pela lista dos dossiês
            for linha in (self.tmp / cfg / rodar.ARQ_DOSSIES).read_bytes().decode("utf-8").splitlines():
                d, P = linha.split("\t")
                textos.append(f"Revisão da prática da pessoa, dimensão {d}, na pasta {P}.")
        self.assertGreater(len(textos), 120)
        for t in textos:
            visto = t.replace(str(self.tmp), "")  # a pasta temporária do teste não é do juiz
            self.assertIsNone(rodar.RESTO_DO_ID.search(visto))
            self.assertFalse([i for i in ids if i in visto])

    def test_o_mapa_fica_fora_de_git(self):
        (self.tmp / "sal-rodada.txt").write_bytes(b"cd" * 32)
        with self.assertRaises(SystemExit):
            rodar.gabarito_neutro(self.tmp / "c", b"cd" * 32, RAIZ / "nao-grava-aqui" / "mapa.json")
        self.assertFalse((RAIZ / "nao-grava-aqui").exists())

    def test_medir_pontuar_na_linha_de_comando(self):
        _, mapa = self.gabarito_da_rodada()
        caso = {v: k for k, v in jp._ler_json(mapa).items()}
        r4, r1 = self.tmp / "pessoas-4", self.tmp / "pessoas-1"
        for c in gabarito()["casos"]:
            resultado_falso(r4 / caso[c["caso"]], c["behavior"], c["esperado"], dimensao=c["dimensao"])
            resultado_falso(r1 / caso[c["caso"]], c["behavior"], c["esperado"], dimensao=c["dimensao"])
        consumo = self.tmp / "consumo.jsonl"
        contrato.gravar_jsonl([{"config": cfg, "caso": "real1", "leitura": "primeira", "segundos": s, "custo": cu,
                                **{k: 1 for k in mp.COMPONENTES}}
                               for cfg, s, cu in (("pessoas-4", 60, 2.0), ("pessoas-1", 50, 1.0))], consumo)
        res = self.tmp / "placar.json"
        codigo, tela = self.cli("medir", "--pontuar", "--saida", str(r4), "--saida", str(r1),
                                "--consumo", str(consumo), "--mapa", str(mapa), "--resultado", str(res))
        self.assertEqual(codigo, 0)
        self.assertEqual(tela[0], "casos: 60 (prova: 20); rodadas: 1; marca: 1 rodada")
        self.assertTrue(any(l.startswith("pessoa-aponta-o-erro|pessoas-1: 6/6 (prova 2/2; false errado 0,")
                            and l.endswith("medido provisório (1 rodada, gabarito não validado)") for l in tela))
        self.assertEqual(jp._ler_json(res)["casos_rodados"]["pessoa-aponta-o-erro|pessoas-4"], 6)
        _, cortados = self.cli("medir", "--pontuar", "--saida", str(r4), "--saida", str(r1), "--mapa", str(mapa),
                               "--fora-por-custo", "aponta-f2,confere-t2")
        self.assertEqual(cortados[1], "fora da rodada por custo: aponta-f2, confere-t2")
        self.assertEqual(tela[-1], "recomendação (o dono do produto escolhe): 1 juiz(es); não-inferior, e não custa nem "
                                   "espera mais")
        self.assertEqual(jp._ler_json(res)["recomendacao"]["juizes"], 1)
        for linha in tela:  # só nomes de behavior e números
            self.assertNotIn("trecho", linha)
        with self.assertRaises(SystemExit):  # D3: a pasta com outro nome
            self.cli("medir", "--pontuar", "--saida", str(self.tmp / "local"))

    def test_medir_o_consumo(self):
        sub = self.tmp / "subagents"
        sub.mkdir()
        transcricao(sub / "agent-a.jsonl", str(self.saida / self.cid))
        precos = self.tmp / "precos.json"
        precos.write_bytes(json.dumps(PRECOS).encode("utf-8"))
        codigo, tela = self.cli("medir", "--subagentes", str(sub), "--precos", str(precos),
                                "--consumo", str(self.tmp / "consumo.jsonl"))
        self.assertEqual((codigo, tela), (0, ["agentes: 1"]))
        self.assertEqual(contrato.ler_jsonl(self.tmp / "consumo.jsonl")[0]["config"], "pessoas-1")


if __name__ == "__main__":
    unittest.main()

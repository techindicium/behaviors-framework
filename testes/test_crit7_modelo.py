"""Crítica da fase 7, frente do modelo: o uso que o serviço cobrou nunca some, e o que falha sempre não volta pago.

- a resposta cortada no limite de tokens ou recusada (nos dois adaptadores) leva o uso na exceção: ele vai ao custo,
  desconta o orçamento, e a conversa ganha a marca (`sem_fim`), sem voltar paga a toda carga;
- a resposta com um tipo inesperado (uma lista no lugar de texto) é recusada pela conferência, sem TypeError;
- a carga que para numa exceção depois do juiz, ou a descoberta que falha num passo, guarda o uso já gasto;
- a conversa que não cabe no orçamento inteiro da rodada fica marcada (`maior_que_o_orcamento`) e não trava a fila;
  volta quando o orçamento cresce;
- a `variavel_credencial` não pode ser um nome reservado nem um que já existe no ambiente do job;
- o `orcamento_tokens_descoberta` chega ao job pelo ponto de entrada e pelo arquivo do modelo, e vale pela carga
  inteira da descoberta; quando acaba, a rodada segue na carga seguinte sem pagar de novo o que já tem resposta.
Só dados inventados, sem rede.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_m26_descoberta as td
import test_m26_job_juiz as tj
from test_m26_job import CINCO, Base, Cadastro, pessoa, sessao
from test_m26_job_descoberta import Base as BaseDaDescoberta

import descoberta as d  # noqa: E402
import job  # noqa: E402
import juiz_pessoas as jp  # noqa: E402
import modelo as modelo_mod  # noqa: E402
import modelo_juiz  # noqa: E402
import tabelas_pessoas  # noqa: E402
from adaptadores import databricks_job, modelo_anthropic, modelo_databricks  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
ENDPOINT = "https://exemplo.invalid/serving-endpoints/juiz/invocations"


def resposta_anthropic(parada: str, texto: str = "{\"esquema\": ") -> bytes:
    return json.dumps({"model": tj.MODELO, "stop_reason": parada, "content": [{"type": "text", "text": texto}],
                       "usage": {"input_tokens": 1000, "output_tokens": 16000}}).encode("utf-8")


def resposta_databricks(fim: str) -> bytes:
    return json.dumps({"choices": [{"message": {"content": "{"}, "finish_reason": fim}],
                       "usage": {"prompt_tokens": 1000, "completion_tokens": 16000}}).encode("utf-8")


class Transporte:
    """O dublê do transporte: levanta a exceção que o adaptador levantaria, com o uso."""

    def __init__(self, erro=None, texto=None):
        self.chamadas, self.erro, self.texto = 0, erro, texto

    def enviar(self, credencial, sistema, pedido, esquema=None):
        self.chamadas += 1
        if self.erro:
            raise self.erro
        return {"texto": self.texto, "modelo": tj.MODELO, **tj.USO}


# ------------------------------------------------------------------------------------------------ os adaptadores

class AdaptadoresLevamOUso(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, {tj.VARIAVEL: tj.TOKEN})
        p.start()
        self.addCleanup(p.stop)

    def test_anthropic_cortada_e_recusada_levam_o_uso_e_o_motivo(self):
        for parada, motivo in (("max_tokens", "cortada"), ("refusal", "recusada")):
            with self.subTest(parada=parada):
                a = modelo_anthropic.Adaptador({"modelo": tj.MODELO},
                                               enviar_http=lambda u, c, b, p=parada: (200, resposta_anthropic(p)))
                with self.assertRaises(modelo_mod.ModeloFalhou) as e:
                    modelo_mod.Modelo(a, tj.VARIAVEL).chamar("s", "p")
                self.assertEqual(e.exception.motivo, motivo)
                self.assertEqual((e.exception.uso["modelo"], e.exception.uso["tokens_entrada"],
                                  e.exception.uso["tokens_saida"]), (tj.MODELO, 1000, 16000))
                self.assertNotIn("texto", e.exception.uso)
                self.assertNotIn(tj.TOKEN, str(e.exception))

    def test_databricks_corte_e_filtro_levam_o_uso_e_o_motivo(self):
        for fim, motivo in (("length", "cortada"), ("content_filter", "recusada")):
            with self.subTest(fim=fim):
                a = modelo_databricks.Adaptador({"endpoint": ENDPOINT},
                                                enviar_http=lambda u, c, b, f=fim: (200, resposta_databricks(f)))
                with self.assertRaises(modelo_mod.ModeloFalhou) as e:
                    modelo_mod.Modelo(a, tj.VARIAVEL).chamar("s", "p")
                self.assertEqual((e.exception.motivo, e.exception.uso["tokens_entrada"],
                                  e.exception.uso["tokens_saida"]), (motivo, 1000, 16000))

    def test_a_falha_sem_resposta_nao_inventa_uso(self):
        a = modelo_anthropic.Adaptador({"modelo": tj.MODELO}, enviar_http=lambda u, c, b: (500, b""))
        with self.assertRaises(modelo_mod.ModeloFalhou) as e:
            modelo_mod.Modelo(a, tj.VARIAVEL).chamar("s", "p")
        self.assertEqual((e.exception.uso, e.exception.motivo), (None, None))


class JulgarDossies(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, {tj.VARIAVEL: tj.TOKEN})
        p.start()
        self.addCleanup(p.stop)

    def test_a_cortada_soma_o_uso_desconta_o_orcamento_e_conta_sem_fim(self):
        uso = {"modelo": tj.MODELO, "tokens_entrada": 1000, "tokens_saida": 16000}
        t = Transporte(erro=modelo_anthropic.ErroDoServico("cortada", uso, "cortada"))
        r = modelo_mod.julgar_dossies([("a", "x"), ("b", "y")], modelo_mod.Modelo(t, tj.VARIAVEL), lambda _t: [],
                                      1, "s", ler=lambda _c: "pedido")
        self.assertEqual(t.chamadas, 1)  # a segunda ficou de fora: o orçamento já foi gasto
        self.assertEqual({k: r["resumo"][k] for k in ("sem_fim", "falhas", "fora_por_orcamento", "tokens")},
                         {"sem_fim": 1, "falhas": 0, "fora_por_orcamento": 1, "tokens": 17000})
        self.assertEqual([(u["chamadas"], u["tokens_saida"]) for u in r["uso"]], [(1, 16000)])

    def test_o_validador_que_tropeca_recusa_sem_perder_o_uso(self):
        t = Transporte(texto="{}")

        def tropeca(_texto):
            raise TypeError("unhashable type: 'list'")
        r = modelo_mod.julgar_dossies([("a", "x")], modelo_mod.Modelo(t, tj.VARIAVEL), tropeca, None, "s",
                                      ler=lambda _c: "pedido")
        self.assertEqual((r["resumo"]["recusados"], r["resumo"]["tokens"], t.chamadas), (1, 2200, 2))
        self.assertEqual(r["uso"][0]["chamadas"], 2)

    def test_a_conferencia_do_juiz_recusa_a_lista_no_lugar_do_texto(self):
        comp = {"name": "b-um", "modos_de_falha": [], "limites": []}
        eventos = [{"id": "e1", "ref": "e1", "texto": "uma fala"}]
        oc = {"responsavel": "pessoa", "veredito": ["na"], "ref": ["e1"], "ato_ref": ["e1"], "clausula": None,
              "motivo_na": ["lacuna"], "citacoes": [{"ref": ["e1"], "trecho_literal": "uma fala"}]}
        erros = jp.validar_item({"comportamento": "b-um", "achado": "a", "ocorrencias": [oc]}, comp, eventos)
        self.assertIn("b-um, ocorrência 1: ref fora da conversa", erros)
        self.assertIn("b-um, ocorrência 1: citação com ref fora da conversa", erros)
        erros = jp.validar_arquivo({"julgamentos": [{"comportamento": ["b-um"]}]}, [comp], eventos, "d", "l", "v")
        self.assertTrue(any(e.startswith("behavior fora do dossiê") for e in erros))


# ------------------------------------------------------------------------------------------------ o juiz no job

class JuizNoJob(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, {tj.VARIAVEL: tj.TOKEN})
        p.start()
        self.addCleanup(p.stop)

    def rodar_cinco(self, config=None, **k):
        f = tj.FonteCompleta([sessao(i, p) for i, p in enumerate(CINCO)])
        return self.rodar(cadastro=Cadastro(*(pessoa(p) for p in CINCO)), fontes=[f], config=config, **k)

    def uso_do_mes(self, etapa="juiz"):
        arq = self.restrito / "custo" / "2026-11.json"
        if not arq.is_file():
            return None
        return json.loads(arq.read_bytes()).get("uso", {}).get(f"{etapa}|{tj.MODELO}")

    def julgadas(self) -> int:
        return len(self.consulta("SELECT conversation_id FROM judged_conversation"))

    def marcas(self) -> list[dict]:
        return [json.loads(m.read_bytes()) for m in
                sorted((self.restrito / "julgamentos").rglob(modelo_juiz.MARCA_NAO_TERMINOU))]

    def test_a_cortada_vai_ao_custo_e_nao_volta_paga(self):
        chamadas = []

        def http(url, cab, corpo):
            chamadas.append(1)
            return 200, resposta_anthropic("max_tokens")
        with mock.patch.object(modelo_anthropic, "_enviar_urllib", http):
            r = self.rodar_cinco({"modelo": tj.API})
        self.assertEqual((r["juiz"]["sem_fim"], r["juiz"]["falhou"]), (5, 0))
        self.assertEqual(r["juiz"]["tokens"], 17000 * len(chamadas))
        self.assertEqual(self.uso_do_mes()["tokens_saida"], 16000 * len(chamadas))
        self.assertEqual({m["situacao"] for m in self.marcas()}, {"sem_fim"})
        antes = len(chamadas)
        with mock.patch.object(modelo_anthropic, "_enviar_urllib", http):
            r = self.rodar_cinco({"modelo": tj.API}, carregado_em="2026-11-30T10:00:00Z")
        self.assertEqual((r["juiz"]["marcadas"], len(chamadas) - antes), (5, 0))

    def test_a_cortada_desconta_o_orcamento(self):
        chamadas = []

        def http(url, cab, corpo):
            chamadas.append(1)
            return 200, resposta_anthropic("refusal")
        with mock.patch.object(modelo_anthropic, "_enviar_urllib", http):
            r = self.rodar_cinco({"modelo": {**tj.API, "orcamento_tokens_juiz": 1}})
        self.assertEqual(len(chamadas), 1)
        self.assertEqual((r["juiz"]["sem_fim"], r["juiz"]["fora_por_orcamento"]), (1, 4))

    def test_a_lista_no_lugar_do_texto_e_recusada_e_o_uso_fica(self):
        class T(tj.Transporte):
            def enviar(self, credencial, sistema, pedido, esquema=None):
                self.chamadas += 1
                j = tj.julgamento(pedido)
                j["julgamentos"][0]["ocorrencias"][0]["ref"] = ["x"]
                return {"texto": json.dumps(j), "modelo": tj.MODELO, **tj.USO}
        t = T()
        r = self.rodar_cinco({"modelo": tj.API}, modelo=modelo_mod.Modelo(t, tj.VARIAVEL))
        self.assertEqual((r["juiz"]["erros"], r["juiz"]["recusado"]), (0, 5))
        self.assertEqual(r["juiz"]["tokens"], 1100 * t.chamadas)
        self.assertEqual(self.uso_do_mes()["tokens_entrada"], 1000 * t.chamadas)
        antes = t.chamadas
        r = self.rodar_cinco({"modelo": tj.API}, modelo=modelo_mod.Modelo(t, tj.VARIAVEL),
                             carregado_em="2026-11-30T10:00:00Z")
        self.assertEqual((r["juiz"]["marcadas"], t.chamadas), (5, antes))

    def test_o_erro_do_destino_depois_do_juiz_guarda_o_uso(self):
        t = tj.Transporte()

        def explode(*a, **k):
            raise tabelas_pessoas.ErroDoDestino("gravar_agregados: falha de teste")
        with mock.patch.object(job, "_parte_agregados", explode):
            with self.assertRaises(tabelas_pessoas.ErroDoDestino):
                self.rodar_cinco({"modelo": tj.API}, modelo=modelo_mod.Modelo(t, tj.VARIAVEL))
        self.assertGreater(t.chamadas, 0)
        self.assertEqual(self.uso_do_mes()["tokens_entrada"], 1000 * t.chamadas)
        # a rodada seguinte não paga de novo e não soma o mesmo uso outra vez
        t2 = tj.Transporte()
        r = self.rodar_cinco({"modelo": tj.API}, modelo=modelo_mod.Modelo(t2, tj.VARIAVEL),
                             carregado_em="2026-11-30T10:00:00Z")
        self.assertEqual((r["juiz"]["ja_julgadas"], t2.chamadas), (5, 0))
        self.assertEqual(self.uso_do_mes()["tokens_entrada"], 1000 * t.chamadas)

    def test_o_erro_na_tabela_do_custo_nao_soma_duas_vezes(self):
        t = tj.Transporte()
        with mock.patch.object(job.custo_rodada, "publicar",
                               mock.Mock(side_effect=tabelas_pessoas.ErroDoDestino("gravar_custo: falha de teste"))):
            with self.assertRaises(tabelas_pessoas.ErroDoDestino):
                self.rodar_cinco({"modelo": tj.API}, modelo=modelo_mod.Modelo(t, tj.VARIAVEL))
        self.assertEqual(self.uso_do_mes()["tokens_entrada"], 1000 * t.chamadas)

    def test_a_conversa_maior_que_o_orcamento_nao_trava_a_fila(self):
        api = {**tj.API, "orcamento_tokens_juiz": 1100}  # uma chamada por carga
        andou = []
        for i in range(6):
            t = tj.Transporte()
            r = self.rodar_cinco({"modelo": api}, modelo=modelo_mod.Modelo(t, tj.VARIAVEL),
                                 carregado_em=f"2026-11-29T1{i}:00:00Z")
            andou.append(r["juiz"]["consolidado"] + r["juiz"]["maior_que_o_orcamento"])
            self.assertLessEqual(t.chamadas, 1)
        self.assertEqual(andou[:5], [1] * 5, "cada carga julga ou marca uma conversa nova; nenhuma volta paga")
        self.assertEqual(self.julgadas() + len(self.marcas()), 5)
        maiores = [m for m in self.marcas() if m["situacao"] == "maior_que_o_orcamento"]
        self.assertTrue(maiores)
        self.assertEqual({m["orcamento"] for m in maiores}, {1100})
        # com o orçamento maior (aqui, sem teto), as marcadas voltam e são julgadas
        r = self.rodar_cinco({"modelo": tj.API}, modelo=modelo_mod.Modelo(tj.Transporte(), tj.VARIAVEL),
                             carregado_em="2026-11-29T20:00:00Z")
        self.assertEqual(r["juiz"]["consolidado"], len(maiores))
        self.assertEqual(self.julgadas(), 5)


# ------------------------------------------------------------------------------------------------ a descoberta

class DescobertaNoJob(BaseDaDescoberta):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, {modelo_mod.VARIAVEL_CREDENCIAL: "credencial-de-teste"})
        p.start()
        self.addCleanup(p.stop)
        self.enviados: list[str] = []
        original = d.modelo_mod.julgar_dossies

        def julgar(dossies, *a, **k):  # guarda o caminho do pedido para o dublê saber a etapa
            self._ultimo = dossies[0][1]
            return original(dossies, *a, **k)
        p = mock.patch.object(d.modelo_mod, "julgar_dossies", julgar)
        p.start()
        self.addCleanup(p.stop)

    def modelo(self):
        transporte = mock.Mock()

        def enviar(_c, _s, pedido, esquema=None):
            for etapa in d.ETAPAS:
                if f"/{etapa}/" in self._ultimo.replace("\\", "/"):
                    break
            self.enviados.append(self._ultimo)
            return {"texto": td.PontaAPonta.resposta(etapa, pedido), "modelo": "modelo-ficticio",
                    "tokens_entrada": 100, "tokens_saida": 10}
        transporte.enviar.side_effect = enviar
        return modelo_mod.Modelo(transporte)

    def total(self):
        arq = self.restrito / "custo" / "2026-11.json"
        return json.loads(arq.read_bytes())["uso"].get("descoberta|modelo-ficticio") if arq.is_file() else None

    def test_o_passo_que_falha_nao_perde_o_uso_dos_anteriores(self):
        with mock.patch.object(d, "preparar_classificador", mock.Mock(side_effect=RuntimeError("de teste"))):
            r = self.rodar(modelo=self.modelo())
        self.assertEqual(r["falhas"], {"descoberta": "RuntimeError"})
        self.assertTrue(self.enviados)
        self.assertEqual(self.total()["tokens_entrada"], 100 * len(self.enviados))

    def test_o_orcamento_vale_pela_carga_e_a_rodada_segue_sem_pagar_de_novo(self):
        r = self.rodar(modelo=self.modelo(), config={"orcamento_tokens_descoberta": 150})
        self.assertTrue(r["descoberta"]["passo"].startswith("orcamento "), r["descoberta"])
        primeira = list(self.enviados)
        self.assertLessEqual(110 * len(primeira), 150 + 110)
        self.assertEqual(self.total()["tokens_entrada"], 100 * len(primeira))
        self.enviados.clear()
        r = self.rodar(modelo=self.modelo(), carregado_em="2026-11-30T10:00:00Z")
        self.assertEqual(r["descoberta"]["passo"], "consolidada")
        self.assertFalse(set(primeira) & set(self.enviados), "o pedido que já tem resposta não é pago de novo")

    def test_o_orcamento_vem_do_arquivo_do_modelo(self):
        c = job._config({"modelo": {"orcamento_tokens_descoberta": 7000}})
        self.assertEqual(c["orcamento_tokens_descoberta"], 7000)
        c = job._config({"orcamento_tokens_descoberta": 500, "modelo": {"orcamento_tokens_descoberta": 7000}})
        self.assertEqual(c["orcamento_tokens_descoberta"], 500)
        for ruim in (0, True, "10"):
            with self.assertRaises(ValueError):
                modelo_mod.conferir_config({"orcamento_tokens_descoberta": ruim})


# ------------------------------------------------------------------------------------------------ o ponto de entrada

class PontoDeEntrada(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def args(self, conf, *extra):
        arq = self.tmp / "modelo.json"
        arq.write_bytes(json.dumps(conf).encode("utf-8"))
        return databricks_job.argumentos(["--catalogo", "c", "--schema", "s", "--modelo", str(arq),
                                          "--segredo-escopo", "cofre", "--segredo-modelo", "chave-m", *extra])

    def test_a_variavel_reservada_e_recusada_na_configuracao(self):
        for nome in ("PATH", "BEP_PRATICA_TOKEN", "PYTHONPATH", "LC_ALL", "HOME"):
            with self.subTest(nome=nome):
                with self.assertRaises(ValueError) as e:
                    modelo_mod.conferir_config({"variavel_credencial": nome})
                self.assertEqual(str(e.exception), modelo_mod.texto("modelo.config.variavel_reservada"))

    def test_a_variavel_que_ja_existe_ou_da_plataforma_falha_antes_do_cofre(self):
        cofre = mock.Mock(return_value="credencial")
        existe = "BEP_TESTE_JA_EXISTE"
        with mock.patch.dict(os.environ, {existe: "valor-de-antes"}):
            for nome in (existe, "DATABRICKS_HOST", "SPARK_HOME"):
                with self.subTest(nome=nome):
                    conf = {"modo": "api", "provedor": "anthropic", "variavel_credencial": nome}
                    with self.assertRaises(ValueError):
                        databricks_job.ligar_modelo(self.args(conf), cofre)
            self.assertEqual(os.environ[existe], "valor-de-antes")
        cofre.assert_not_called()
        conf = {"modo": "api", "provedor": "anthropic", "variavel_credencial": "BEP_TESTE_LIVRE"}
        self.assertEqual(databricks_job.ligar_modelo(self.args(conf), cofre)[2], "BEP_TESTE_LIVRE")

    def test_o_orcamento_da_descoberta_chega_ao_job(self):
        conf = {"modo": "sessao"}
        self.assertEqual(databricks_job._config(self.args(conf, "--orcamento-descoberta", "5000"))
                         ["orcamento_tokens_descoberta"], 5000)
        self.assertNotIn("orcamento_tokens_descoberta", databricks_job._config(self.args(conf)))
        self.assertNotIn("orcamento_tokens_descoberta",
                         databricks_job._config(self.args(conf, "--orcamento-descoberta", "")))
        t = (RAIZ / "instalacao" / "exemplo-databricks" / "databricks.yml").read_bytes().decode("utf-8")
        t = t.replace("\r\n", "\n")
        self.assertRegex(t, r"\n  orcamento_descoberta:\n\s+description: .+\n\s+default: \"\"\n")
        self.assertIn("- --orcamento-descoberta\n              - ${var.orcamento_descoberta}\n", t)


if __name__ == "__main__":
    unittest.main()

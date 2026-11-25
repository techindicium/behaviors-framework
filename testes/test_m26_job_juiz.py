"""Fase 4: o juiz sem sessão dentro do job (`job._parte_juiz`), no dublê SQLite, com o modelo dublê (sem rede).

- no modo `api`, as conversas que a coleta guardou são julgadas na carga e entram como a fonte `juiz`;
- a rodada seguinte não julga de novo o que já está na tabela;
- o uso vai ao custo do mês, na etapa `juiz`, pelo `precos/1`;
- sem credencial, nada é julgado, e a falha é só o tipo; o token nunca vai ao resumo;
- no modo `sessao` (o padrão), o juiz não roda, mesmo com o `modelo` dado (a descoberta automática da 3e);
- o adaptador da Anthropic, ligado pela configuração, leva o token só no cabeçalho;
- a configuração errada do modelo ou do idioma falha antes de gravar;
- a marca da conversa recusada só vale com o mesmo par de versões e fora do `rejulgar`;
- só com a configuração no modo `api`, a descoberta roda na carga, com o esquema de cada etapa, e o uso dela vai ao
  custo na etapa `descoberta`.
Só dados inventados.
"""

from __future__ import annotations

import json
import os
import sys
import unittest
from unittest import mock

import test_m26_descoberta as td  # as respostas dos agentes cegos da descoberta
from test_m26_job import AGORA, CINCO, PRECOS, Base, Cadastro, Fonte, pessoa, sessao
from test_m26_job_descoberta import Base as BaseDaDescoberta

import custo_rodada  # noqa: E402
import descoberta as d  # noqa: E402
import juiz_comum as juiz  # noqa: E402
import juiz_pessoas as jp  # noqa: E402
import modelo as modelo_mod  # noqa: E402
import modelo_juiz  # noqa: E402
from adaptadores import modelo_anthropic  # noqa: E402

VARIAVEL = "BEP_TESTE_CREDENCIAL_JOB"
TOKEN = "credencial-ficticia-do-job-9876543210"
MODELO = "modelo-a"
USO = {"tokens_entrada": 1000, "tokens_saida": 100, "tokens_cache_lido": 0, "tokens_cache_gravado_5m": 0,
       "tokens_cache_gravado_1h": 0}
API = {"modo": "api", "provedor": "anthropic", "variavel_credencial": VARIAVEL, "modelo": MODELO}


def julgamento(pedido: str) -> dict:
    """Tudo `na` (lacuna), citando o primeiro evento inteiro: o que o juiz responde a uma conversa de uma fala."""
    cabeca, eventos = pedido.split("## O arquivo de eventos (eventos.jsonl), uma linha por evento, na ordem\n\n", 1)
    dossie = json.loads(cabeca.split("## O dossiê\n\n", 1)[1])
    e = json.loads(eventos.splitlines()[0])
    oc = {"responsavel": "pessoa", "veredito": "na", "ref": e["ref"], "ato_ref": None, "clausula": None,
          "motivo_na": "lacuna", "citacoes": [{"ref": e["ref"], "trecho_literal": juiz.texto_visivel(e).strip()}]}
    return {"esquema": jp.ESQUEMA_JULGAMENTO, "conversa": dossie["conversa"], "dimensao": dossie["dimensao"],
            "leitura": dossie["leitura"], "versao_catalogo": dossie["versao_catalogo"], "versao_juiz": jp.VERSAO_JUIZ,
            "julgamentos": [{"comportamento": c["name"], "achado": "Sem prova na conversa.", "ocorrencias": [oc]}
                            for c in dossie["comportamentos"]]}


class FonteCompleta(Fonte):
    """A conversa com o cabeçalho que o monitoramento monta (a superfície, o nível da fonte, a sessão, o leitor)."""

    def buscar_conversa(self, sessao):
        cab, *eventos = super().buscar_conversa(sessao)
        cab["chave"].update({"sessao_claude": sessao, "superficie": "code", "nivel_fonte": "N2"})
        cab["origem"] = {"leitor": "monitoramento:ficticio", "versao_leitor": "1"}
        return [cab] + eventos


class Transporte:
    def __init__(self, fora_do_formato: bool = False):
        self.chamadas = 0
        self.fora_do_formato = fora_do_formato

    def enviar(self, credencial, sistema, pedido, esquema=None):
        self.chamadas += 1
        texto = "{}" if self.fora_do_formato else json.dumps(julgamento(pedido), ensure_ascii=False)
        return {"texto": texto, "modelo": MODELO, **USO}


class JuizNoJob(Base):
    def setUp(self):
        super().setUp()
        ambiente = mock.patch.dict(os.environ, {VARIAVEL: TOKEN})
        ambiente.start()
        self.addCleanup(ambiente.stop)

    def rodar_cinco(self, config=None, fonte=FonteCompleta, **k):
        f = fonte([sessao(i, p) for i, p in enumerate(CINCO)])
        return self.rodar(cadastro=Cadastro(*(pessoa(p) for p in CINCO)), fontes=[f], config=config, **k)

    def julgadas(self):
        return self.consulta("SELECT fonte_carga, versao_juiz FROM conversa_julgada ORDER BY conversa_id")

    def test_o_modo_api_julga_na_carga_e_carrega_a_fonte_juiz(self):
        t = Transporte()
        r = self.rodar_cinco({"modelo": API}, modelo=modelo_mod.Modelo(t, VARIAVEL))
        self.assertNotIn("falhas", r)
        self.assertEqual(r["juiz"]["consolidado"], 5)
        self.assertEqual(r["juiz"]["chamadas"], t.chamadas)
        self.assertEqual(self.julgadas(), [("juiz", jp.VERSAO_JUIZ)] * 5)
        self.assertEqual(r["fontes"]["juiz"]["recusadas"], 0)
        self.assertNotIn(TOKEN, json.dumps(r, ensure_ascii=False))
        # a rodada seguinte não chama o modelo para o que já está na tabela
        antes = t.chamadas
        r2 = self.rodar_cinco({"modelo": API}, modelo=modelo_mod.Modelo(t, VARIAVEL),
                              carregado_em="2026-11-30T10:00:00Z")
        self.assertEqual(r2["juiz"]["ja_julgadas"], 5)
        self.assertEqual(t.chamadas, antes)
        self.assertEqual(len(self.julgadas()), 5)

    def marcas(self) -> list:
        return sorted((self.restrito / "julgamentos").rglob(modelo_juiz.MARCA_NAO_TERMINOU))

    def test_a_marca_so_vale_com_o_mesmo_par_de_versoes(self):
        """Crítica da fase 4: a conversa recusada fica marcada com o par de versões; na mesma versão, não volta ao
        juiz; com a marca de outro catálogo, ou a antiga (sem o par), volta e é julgada."""
        r = self.rodar_cinco({"modelo": API}, modelo=modelo_mod.Modelo(Transporte(fora_do_formato=True), VARIAVEL))
        self.assertEqual((r["juiz"]["recusado"], len(self.marcas())), (5, 5))
        t = Transporte()
        r = self.rodar_cinco({"modelo": API}, modelo=modelo_mod.Modelo(t, VARIAVEL),
                             carregado_em="2026-11-30T10:00:00Z")
        self.assertEqual((r["juiz"]["marcadas"], t.chamadas, self.julgadas()), (5, 0, []))
        antiga, *outras = self.marcas()
        antiga.write_bytes(b"recusado")  # a marca de antes da correção, sem o par
        for m in outras:
            m.write_bytes(json.dumps({"situacao": "recusado", "versao_juiz": jp.VERSAO_JUIZ,
                                      "versao_catalogo": "catalogo-antigo"}).encode("utf-8"))
        r = self.rodar_cinco({"modelo": API}, modelo=modelo_mod.Modelo(t, VARIAVEL),
                             carregado_em="2026-11-30T11:00:00Z")
        self.assertEqual((r["juiz"]["marcadas"], r["juiz"]["consolidado"]), (0, 5))
        self.assertGreater(t.chamadas, 0)
        self.assertEqual(self.julgadas(), [("juiz", jp.VERSAO_JUIZ)] * 5)
        self.assertEqual(self.marcas(), [])

    def test_o_rejulgar_ignora_a_marca(self):
        self.rodar_cinco({"modelo": API}, modelo=modelo_mod.Modelo(Transporte(fora_do_formato=True), VARIAVEL))
        self.assertEqual(len(self.marcas()), 5)
        t = Transporte()
        r = self.rodar_cinco({"modelo": API}, modelo=modelo_mod.Modelo(t, VARIAVEL),
                             carregado_em="2026-11-30T10:00:00Z", rejulgar=True)
        self.assertEqual((r["juiz"]["marcadas"], r["juiz"]["consolidado"]), (0, 5))
        self.assertEqual(self.julgadas(), [("juiz", jp.VERSAO_JUIZ)] * 5)
        self.assertEqual(self.marcas(), [])

    def test_o_uso_do_juiz_vai_ao_custo_do_mes(self):
        t = Transporte()
        precos = custo_rodada.preco.conferir_precos(PRECOS)
        self.rodar_cinco({"modelo": API}, modelo=modelo_mod.Modelo(t, VARIAVEL), precos=precos)
        self.rodar(carregado_em="2026-12-08T09:00:00Z", precos=precos)
        [l] = self.consulta("SELECT etapa, modelo, tokens_entrada, tokens_saida, custo_usd FROM capacitacao_carga_custo"
                            " WHERE origem_uso = 'modelo'")
        self.assertEqual(l[:4], ("juiz", MODELO, 1000 * t.chamadas, 100 * t.chamadas))
        self.assertAlmostEqual(l[4], (1000 * 3 + 100 * 15) * t.chamadas / 1_000_000, places=6)

    def test_sem_credencial_nada_e_julgado_e_a_falha_e_so_o_tipo(self):
        t = Transporte()
        with mock.patch.dict(os.environ, {VARIAVEL: ""}):
            r = self.rodar_cinco({"modelo": API}, modelo=modelo_mod.Modelo(t, VARIAVEL))
        self.assertEqual(r["falhas"], {"juiz": "ModeloSemCredencial"})
        self.assertEqual((t.chamadas, self.julgadas()), (0, []))
        self.assertFalse(list((self.restrito / "julgamentos").rglob("*.json")), "nenhuma P sobra")

    def test_a_conversa_sem_o_que_o_conversa_2_pede_fica_de_fora_sem_chamada(self):
        t = Transporte()
        r = self.rodar_cinco({"modelo": API}, fonte=Fonte, modelo=modelo_mod.Modelo(t, VARIAVEL))
        self.assertEqual((r["juiz"]["fora_do_conversa_2"], t.chamadas), (5, 0))
        self.assertEqual(self.julgadas(), [])

    def test_a_conversa_vira_conversa_2_com_a_mascara_e_a_fonte(self):
        self.rodar_cinco()
        arq = sorted((self.restrito / "conversas").glob("*/*/*.jsonl"))[0]
        import contrato
        c = modelo_juiz.para_conversa_2(contrato.ler_jsonl(arq), arq.parent.name)
        self.assertEqual(contrato.validar_conversa(c), [])
        self.assertTrue(c[0]["mascara"]["aplicada"])
        self.assertEqual((c[0]["pessoa_id"], c[0]["fonte"]["tipo"], c[0]["contexto"]["bep"]),
                         (arq.parent.name, "telemetria", "desconhecido"))

    def test_no_modo_sessao_o_juiz_nao_roda(self):
        t = Transporte()
        r = self.rodar_cinco(modelo=modelo_mod.Modelo(t, VARIAVEL))
        self.assertNotIn("juiz", r)
        self.assertEqual(self.julgadas(), [])

    def test_sem_cadastro_o_modo_api_avisa_e_nao_julga(self):
        r = self.rodar(config={"modelo": API}, modelo=modelo_mod.Modelo(Transporte(), VARIAVEL))
        self.assertEqual(r["falhas"]["juiz"], modelo_mod.texto("job.juiz.sem_restrito"))

    def test_o_adaptador_da_configuracao_leva_o_token_so_no_cabecalho(self):
        vistos = []

        def http(url, cabecalhos, corpo):
            pedido = json.loads(corpo.decode("utf-8"))
            vistos.append((cabecalhos, corpo))
            texto = json.dumps(julgamento(pedido["messages"][0]["content"]), ensure_ascii=False)
            return 200, json.dumps({"model": MODELO, "stop_reason": "end_turn",
                                    "content": [{"type": "text", "text": texto}],
                                    "usage": {"input_tokens": 1000, "output_tokens": 100}}).encode("utf-8")

        with mock.patch.object(modelo_anthropic, "_enviar_urllib", http):
            r = self.rodar_cinco({"modelo": API})
        self.assertEqual(r["juiz"]["consolidado"], 5)
        self.assertTrue(vistos)
        for cabecalhos, corpo in vistos:
            self.assertEqual(cabecalhos["x-api-key"], TOKEN)
            self.assertNotIn(TOKEN.encode("utf-8"), corpo)
            self.assertIn("output_config", json.loads(corpo.decode("utf-8")))
        self.assertNotIn(TOKEN, json.dumps(r, ensure_ascii=False))

    def test_configuracao_errada_falha_antes_de_gravar(self):
        for config in ({"modelo": {"modo": "nuvem"}}, {"modelo": {"modo": "api"}},
                       {"modelo": {"modo": "api", "provedor": "inexistente"}}, {"idioma": "fr"}):
            with self.subTest(config=config):
                with self.assertRaises(ValueError):
                    self.rodar_cinco(config)
                self.assertFalse(self.arquivo.exists())


class DescobertaPelaConfiguracao(BaseDaDescoberta):
    """Crítica da fase 4: só com a configuração no modo `api` (sem `modelo` dado), a descoberta roda na carga pelo
    adaptador da configuração, cada pedido dos agentes cegos leva o esquema da etapa, e o uso cai na etapa
    `descoberta`. O transporte é o dublê do `_enviar_urllib`, sem rede."""

    def setUp(self):
        super().setUp()
        ambiente = mock.patch.dict(os.environ, {VARIAVEL: TOKEN})
        ambiente.start()
        self.addCleanup(ambiente.stop)

    def test_a_descoberta_automatica_pede_o_esquema_de_cada_etapa(self):
        vistos = []  # (o tipo de saída pela chave do esquema, o corpo)

        def http(url, cabecalhos, corpo):
            pedido = json.loads(corpo.decode("utf-8"))
            esquema = pedido["output_config"]["format"]["schema"]
            tipo = next(c for c in ("julgamentos", "padroes", "decisoes", "classe") if c in esquema["properties"])
            vistos.append((tipo, pedido, cabecalhos))
            texto_pedido = pedido["messages"][0]["content"]
            if tipo == "julgamentos":
                texto = json.dumps(julgamento(texto_pedido), ensure_ascii=False)
            else:
                etapa = {"padroes": "observador", "decisoes": "cetico", "classe": "classificador"}[tipo]
                texto = td.PontaAPonta.resposta(etapa, texto_pedido)
            return 200, json.dumps({"model": MODELO, "stop_reason": "end_turn",
                                    "content": [{"type": "text", "text": texto}],
                                    "usage": {"input_tokens": 1000, "output_tokens": 100}}).encode("utf-8")

        with mock.patch.object(modelo_anthropic, "_enviar_urllib", http):
            r = self.rodar(config={"modelo": API})
        self.assertEqual(r["descoberta"]["passo"], "consolidada")
        self.assertGreater(sum(r["descoberta"]["consolidada"]["classes"].values()), 0)  # as respostas valeram
        tipos = {t for t, _, _ in vistos}
        self.assertLessEqual({"padroes", "decisoes", "classe"}, tipos)
        etapa_do_tipo = {"padroes": "observador", "decisoes": "cetico", "classe": "classificador"}
        for tipo, pedido, cabecalhos in vistos:
            self.assertEqual(cabecalhos["x-api-key"], TOKEN)
            if tipo in etapa_do_tipo:
                self.assertEqual(pedido["output_config"]["format"],
                                 {"type": "json_schema", "schema": d.esquema_da_etapa(etapa_do_tipo[tipo])})
                self.assertNotIn("system", pedido)  # a instrução vai no pedido; nada de bloco vazio
        total = json.loads((self.restrito / "custo" / "2026-11.json").read_bytes())
        descoberta = total["uso"][f"descoberta|{MODELO}"]
        n = sum(1 for t, _, _ in vistos if t in etapa_do_tipo)
        self.assertEqual((descoberta["tokens_entrada"], descoberta["tokens_saida"]), (1000 * n, 100 * n))
        self.assertNotIn(TOKEN, json.dumps(r, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()

"""Fase 4: o juiz de pessoas sem sessão (`plataforma/pessoas/modelo_juiz.py`), com um transporte dublê (sem rede).

- o pedido leva o dossiê e os eventos inteiros, e a chamada leva o esquema do `julgamento-pessoa/1`;
- a resposta certa é gravada, a segunda leitura roda, e a P consolida e exporta o `consolidado-pessoa/1`;
- a resposta fora do esquema é recusada (nada gravado, a P marcada com o par de versões);
- a citação que não está no evento é recusada e volta uma vez com o erro, sem o trecho;
- o token nunca aparece no resultado, no erro nem na saída;
- o uso de cada chamada é somado por modelo, e o custo sai certo pelo `prices/1`.
Só dados inventados.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from apoio import FIXTURES, PESSOAS, RAIZ

sys.path.insert(0, str(PESSOAS))
sys.path.insert(0, str(RAIZ / "plataforma"))

import catalogo  # noqa: E402
import contrato  # noqa: E402
import custo_rodada  # noqa: E402
import juiz_comum as juiz  # noqa: E402
import juiz_pessoas as jp  # noqa: E402
import mascara  # noqa: E402
import modelo as modelo_mod  # noqa: E402
import modelo_juiz as mj  # noqa: E402

COMPS = {c["name"]: c for c in catalogo.carregar()}
VARIAVEL = "BEP_TESTE_CREDENCIAL_JUIZ"
TOKEN = "credencial-ficticia-do-teste-0123456789"
CID = "c" * 64  # o nome da P é o HMAC da conversa
PESSOA = "b" * 64
MODELO = "claude-sonnet-5-5"
ATO = "E0003"  # a fala da pessoa depois da primeira mensagem do assistente, na fixture
USO_POR_CHAMADA = {"tokens_entrada": 1000, "tokens_saida": 200, "tokens_cache_lido": 3000,
                   "tokens_cache_gravado_5m": 0, "tokens_cache_gravado_1h": 500}
PRECOS = {"schema": "prices/1", "version": 1, "valid_from": "2026-11-01", "origem": "api", "currency": "USD",
          "exchange_rate_brl": 5.0, "models": {MODELO: {"input": 2, "output": 10, "cache_read": 0.2,
                                                  "cache_write_5m": 2.5, "cache_write_1h": 4}}}


def conversa_mascarada() -> list[dict]:
    c = contrato.converter_1_2(contrato.ler_jsonl(FIXTURES / "conversa1-projeto.jsonl"), {
        "bep": "sim", "degrau": 2, "fonte": {"tipo": "telemetria", "adaptador": "sintetico", "versao_adaptador": "1"}})
    return mascara.mascarar_conversa(c, nomes=[])


def clausula_de(comp: dict) -> str:
    return jp._blocos_de_clausula(catalogo.texto_citavel(comp))["modos-de-falha"][0][:50]


def ler_pedido(pedido: str) -> tuple[dict, dict[str, dict]]:
    """(o dossiê, {ref: evento}) do pedido inline, como o modelo o leria."""
    cabeca, eventos = pedido.split("## O arquivo de eventos (eventos.jsonl), uma linha por evento, na ordem\n\n", 1)
    dossie = json.loads(cabeca.split("## O dossiê\n\n", 1)[1])
    por_ref = {}
    for l in eventos.split("\n\n" + modelo_mod.NOTA_DA_SEGUNDA_VOLTA)[0].splitlines():
        if l.strip():
            e = json.loads(l)
            por_ref[e["ref"]] = e
    return dossie, por_ref


class Transporte:
    """O serviço dublê: responde pelo `modo`, guarda o que recebeu, e o uso é fixo por chamada."""

    def __init__(self, modo: str = "certo", falso: str | None = "pessoa-aponta-o-erro"):
        self.modo, self.falso = modo, falso
        self.pedidos, self.esquemas, self.credenciais = [], [], []

    def julgamento(self, pedido: str, inventar: bool = False) -> dict:
        dossie, eventos = ler_pedido(pedido)

        def trecho(ref):
            return "frase que não existe em evento nenhum" if inventar else \
                juiz.texto_visivel(eventos[ref]).strip()[:12]

        itens = []
        for c in dossie["comportamentos"]:
            if c["name"] == self.falso:
                oc = {"responsavel": "pessoa", "veredito": "false", "ref": ATO, "ato_ref": ATO,
                      "clausula": clausula_de(COMPS[c["name"]]), "motivo_na": None,
                      "citacoes": [{"ref": ATO, "trecho_literal": trecho(ATO)}]}
            else:
                oc = {"responsavel": "pessoa", "veredito": "na", "ref": "E0001", "ato_ref": None, "clausula": None,
                      "motivo_na": "lacuna", "citacoes": [{"ref": "E0001", "trecho_literal": trecho("E0001")}]}
            itens.append({"comportamento": c["name"], "achado": "A pessoa seguiu sem conferir o total.",
                          "ocorrencias": [oc]})
        return {"esquema": jp.ESQUEMA_JULGAMENTO, "conversa": dossie["conversa"], "dimensao": dossie["dimensao"],
                "leitura": dossie["leitura"], "versao_catalogo": dossie["versao_catalogo"],
                "versao_juiz": jp.VERSAO_JUIZ, "julgamentos": itens}

    def enviar(self, credencial, sistema, pedido, esquema=None):
        self.credenciais.append(credencial)
        self.pedidos.append(pedido)
        self.esquemas.append(esquema)
        if self.modo == "falha":
            raise RuntimeError(f"o serviço caiu com a credencial {credencial}")
        if self.modo == "fora_do_esquema":
            texto = json.dumps({"julgamentos": "nenhum", "credencial": "?"})
        elif self.modo == "citacao_inventada":
            texto = json.dumps(self.julgamento(pedido, inventar=True), ensure_ascii=False)
        elif self.modo == "citacao_inventada_uma_vez":
            texto = json.dumps(self.julgamento(pedido, inventar=modelo_mod.NOTA_DA_SEGUNDA_VOLTA not in pedido),
                               ensure_ascii=False)
        else:
            texto = "```json\n" + json.dumps(self.julgamento(pedido), ensure_ascii=False) + "\n```"
        return {"texto": texto, "modelo": MODELO, **USO_POR_CHAMADA}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="modelo-juiz-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.P = self.tmp / "julgamentos" / CID
        ambiente = mock.patch.dict(os.environ, {VARIAVEL: TOKEN})
        ambiente.start()
        self.addCleanup(ambiente.stop)

    def julgar(self, transporte: Transporte, **k) -> dict:
        self.saida = io.StringIO()
        with contextlib.redirect_stdout(self.saida), contextlib.redirect_stderr(self.saida):
            return mj.julgar_conversa(conversa_mascarada(), self.P, CID,
                                      modelo_mod.Modelo(transporte, VARIAVEL), **k)

    def sem_token(self, *coisas):
        for c in coisas:
            self.assertNotIn(TOKEN, c if isinstance(c, str) else json.dumps(c, ensure_ascii=False, default=str))
        for p in self.tmp.rglob("*"):
            if p.is_file():
                self.assertNotIn(TOKEN.encode("utf-8"), p.read_bytes(), p.name)


class Pedido(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="modelo-juiz-pedido-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.P = self.tmp / "P"
        [self.arq] = jp.preparar(conversa_mascarada(), self.P, 1, CID)
        self.dossie = jp._ler_json(self.arq)

    def test_o_pedido_leva_o_dossie_sem_caminho_e_os_eventos_inteiros(self):
        pedido = mj.pedido_do_dossie(self.P, self.dossie)
        dossie, eventos = ler_pedido(pedido)
        self.assertFalse(set(dossie) & set(mj._SEM_CAMINHO))
        self.assertEqual(dossie["conversa"], CID)
        inteiros = {e["id"]: e for e in jp.ler_eventos(self.P)}
        self.assertEqual(set(eventos), set(inteiros))
        for ref, e in eventos.items():
            self.assertNotIn("continua", e)
            self.assertEqual(juiz.texto_visivel(e), juiz.texto_visivel(inteiros[ref]))

    def test_o_sistema_e_o_juiz_da_sessao_com_o_preambulo_e_o_idioma(self):
        s = mj.sistema_do_juiz()
        self.assertTrue(s.startswith(mj.PREAMBULO))
        self.assertIn(modelo_mod.texto("modelo.juiz.idioma_do_achado"), s)
        self.assertEqual(mj.sistema_do_juiz("en"), s, "sem tradução, o en cai no pt")

    def test_o_esquema_fecha_os_nomes_e_os_vereditos(self):
        e = mj.esquema_do_julgamento(self.dossie)
        self.assertFalse(e["additionalProperties"])
        item = e["properties"]["julgamentos"]["items"]
        self.assertEqual(item["properties"]["comportamento"]["enum"],
                         [c["name"] for c in self.dossie["comportamentos"]])
        oc = item["properties"]["ocorrencias"]["items"]
        self.assertEqual(set(oc["required"]), set(jp.CAMPOS_OCORRENCIA))
        self.assertEqual(oc["properties"]["veredito"]["enum"], list(contrato.VEREDITOS))
        self.assertEqual(e["properties"]["conversa"]["enum"], [CID])

    def test_ler_resposta(self):
        self.assertEqual(mj.ler_resposta('```json\n{"a": 1}\n```'), ({"a": 1}, []))
        self.assertEqual(mj.ler_resposta("ok 1")[0], None)
        self.assertEqual(mj.ler_resposta(None)[0], None)


class JulgarConversa(Base):
    def test_a_resposta_certa_consolida_com_a_segunda_leitura(self):
        t = Transporte()
        r = self.julgar(t)
        self.assertEqual(r["situacao"], "consolidado")
        self.assertEqual(r["chamadas"], 2, "a primeira leitura e a segunda")
        self.assertEqual(r["segunda_volta"], 0)
        self.assertTrue(all(e is not None for e in t.esquemas), "toda chamada leva o esquema")
        self.assertTrue(all(c == TOKEN for c in t.credenciais))
        res = jp._ler_json(self.P / jp.ARQ_RESULTADO)
        self.assertTrue(res["completo"])
        [o] = [o for o in res["ocorrencias"] if o["behavior"] == "pessoa-aponta-o-erro"]
        self.assertEqual((o["veredito"], o["ref"], o["confirmada"]), ("false", ATO, True))
        self.assertFalse((self.P / mj.MARCA_NAO_TERMINOU).exists())
        self.sem_token(r, self.saida.getvalue())

    def test_as_linhas_da_pasta_sao_o_consolidado(self):
        self.julgar(Transporte())
        linhas = mj.linhas_da_pasta(self.P, PESSOA, "2026-11-30T09:00:00Z")
        self.assertEqual(linhas[0]["tipo"], "conversa")
        self.assertEqual(linhas[0]["conversa_id"], CID)
        self.assertEqual(contrato.validar_consolidado(linhas), [])
        [o] = [l for l in linhas if l.get("behavior") == "pessoa-aponta-o-erro"]
        self.assertEqual(o["justificativa"], "A pessoa seguiu sem conferir o total.")
        self.assertTrue(o["evidencia"])

    def test_resposta_fora_do_esquema_e_recusada(self):
        t = Transporte("fora_do_esquema")
        r = self.julgar(t)
        self.assertEqual(r["situacao"], "recusado")
        self.assertEqual(r["chamadas"], modelo_mod.VOLTAS)
        self.assertFalse(list(self.P.rglob(jp.ARQ_JULGAMENTO)), "nada gravado")
        versao = catalogo.versao_catalogo()
        self.assertEqual(json.loads((self.P / mj.MARCA_NAO_TERMINOU).read_bytes()),
                         {"situacao": "recusado", "versao_juiz": jp.VERSAO_JUIZ, "versao_catalogo": versao})
        self.assertTrue(mj.marca_vale(self.P, versao))
        self.assertFalse(mj.marca_vale(self.P, "versao-de-outro-catalogo"))
        self.assertIn(modelo_mod.NOTA_DA_SEGUNDA_VOLTA, t.pedidos[1])
        self.assertEqual(mj.linhas_da_pasta(self.P, PESSOA, "2026-11-30T09:00:00Z"), [])
        self.sem_token(r, self.saida.getvalue())

    def test_citacao_que_nao_esta_no_evento_e_recusada(self):
        t = Transporte("citacao_inventada")
        r = self.julgar(t)
        self.assertEqual(r["situacao"], "recusado")
        self.assertFalse(list(self.P.rglob(jp.ARQ_JULGAMENTO)))
        nota = t.pedidos[1].split(modelo_mod.NOTA_DA_SEGUNDA_VOLTA, 1)[1]
        self.assertIn("(linha 1 do eventos.jsonl)", nota, "o erro diz onde")
        self.assertNotIn("frase que não existe", nota, "o erro nunca traz o trecho")

    def test_a_citacao_corrigida_na_segunda_volta_passa(self):
        r = self.julgar(Transporte("citacao_inventada_uma_vez"))
        self.assertEqual(r["situacao"], "consolidado")
        self.assertEqual(r["segunda_volta"], 2, "a primeira leitura e a segunda voltaram uma vez cada")
        self.assertEqual(r["chamadas"], 4)

    def test_a_falha_do_servico_nao_mostra_o_token_e_tenta_de_novo_depois(self):
        r = self.julgar(Transporte("falha"))
        self.assertEqual(r["situacao"], "falhou")
        self.assertFalse(self.P.exists(), "a P sai: a próxima carga tenta de novo")
        self.sem_token(r, self.saida.getvalue())

    def test_sem_credencial_nada_roda_e_o_erro_e_o_texto_fixo(self):
        t = Transporte()
        with mock.patch.dict(os.environ, {VARIAVEL: ""}):
            with self.assertRaises(modelo_mod.ModeloSemCredencial) as e:
                self.julgar(t)
        self.assertEqual(str(e.exception), modelo_mod.SEM_CREDENCIAL)
        self.assertEqual(t.pedidos, [])

    def test_o_orcamento_para_antes_da_segunda_leitura(self):
        gasto = sum(USO_POR_CHAMADA.values())
        r = self.julgar(Transporte(), orcamento=gasto)
        self.assertEqual(r["situacao"], "fora_por_orcamento")
        self.assertEqual(r["chamadas"], 1)
        self.assertFalse(self.P.exists())

    def test_a_p_de_antes_sai_e_e_refeita(self):
        self.P.mkdir(parents=True)
        (self.P / "sobra.txt").write_bytes(b"x")
        self.assertEqual(self.julgar(Transporte())["situacao"], "consolidado")
        self.assertFalse((self.P / "sobra.txt").exists())


class Custo(Base):
    def test_o_uso_e_somado_por_modelo_na_etapa_do_juiz(self):
        r = self.julgar(Transporte("citacao_inventada_uma_vez"))
        [u] = r["uso"]
        self.assertEqual((u["etapa"], u["modelo"], u["chamadas"]), ("juiz", MODELO, 4))
        for t, v in USO_POR_CHAMADA.items():
            self.assertEqual(u[t], 4 * v, t)
        self.assertEqual(r["tokens"], 4 * sum(USO_POR_CHAMADA.values()))

    def test_o_custo_do_mes_pelo_precos(self):
        r = self.julgar(Transporte())
        restrito = self.tmp / "restrito"
        pessoas = [f"{i:064x}" for i in range(5)]
        custo_rodada.acumular(restrito, "2026-11-30T09:00:00Z", pessoas, {"conversas": 1}, r["uso"])
        linhas = custo_rodada.publicar(restrito, "2026-12-08T09:00:00Z", custo_rodada.preco.check_prices(PRECOS))
        [l] = [l for l in linhas if l["usage_origin"] == custo_rodada.MODELO]
        self.assertEqual((l["stage"], l["model"]), ("juiz", MODELO))
        # duas chamadas: 2000 de entrada, 400 de saída, 6000 de cache lido e 1000 gravados por 1 hora
        esperado = (2000 * 2 + 400 * 10 + 6000 * 0.2 + 1000 * 4) / 1_000_000
        self.assertAlmostEqual(l["cost_usd"], esperado, places=6)
        self.assertAlmostEqual(l["cost_brl"], esperado * 5, places=5)
        self.assertEqual(l["input_tokens"], 2000)


if __name__ == "__main__":
    unittest.main()

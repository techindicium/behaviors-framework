"""Fase 5, decisão 7: a descoberta fala Agent Behavior.

O que se prova: o observador recebe só o modelo VAZIO (a cegueira continua) e devolve rascunhos `estado: candidato`;
o rascunho fora do formato não entra e conta em `recusado_por_formato`, sem derrubar os outros padrões; as
conferências da paráfrase (máscara, termos, cópia) valem no texto inteiro do rascunho; o cético confere e reescreve o
rascunho; o classificador recebe o rascunho e mantém um consolidado por grupo; o rascunho gravado passa no modo
candidato do validador. O formato de antes (o do fecho) continua aceito e sai escrito no modelo. Só dados inventados."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "plataforma" / "pessoas"
sys.path.insert(0, str(PESSOAS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import catalogo  # noqa: E402
import descoberta as d  # noqa: E402
import test_f5_candidato as fc  # noqa: E402
import test_m26_descoberta as base  # noqa: E402

SAL = b"sal-de-teste-do-rascunho"
EM = "2026-11-20T03:00:00Z"


def rascunho(**troca) -> str:
    """O rascunho inventado do `test_f5_candidato`, como má prática de risco `decisao_sem_verificacao`."""
    return fc.rascunho(**{"  parece: boa_pratica": "  parece: ma_pratica",
                          "  risco_tipo: nenhum": "  risco_tipo: decisao_sem_verificacao", **troca})


def padrao(texto: str | None = None, ref: str = "E0001", trecho: str = "mande direto") -> dict:
    return {"rascunho": rascunho() if texto is None else texto, "por_que": "Um total sem conta passa adiante.",
            "citacoes": [{"ref": ref, "trecho_literal": trecho}]}


def conversa(semente: str = "rasc", quem: int = 1) -> dict:
    return {**base.conversa(semente, quem, base.eventos(*base.FALAS, assistente=("Pronto.",))), "motivo": "sorteio"}


def fechar(*padroes, decisoes=None, termos=()):
    decisoes = decisoes or [{"decisao": "mantido", "motivo": "ok"} for _ in padroes]
    return d.fechar_debate(conversa(), {"padroes": list(padroes)}, {"decisoes": decisoes}, termos, SAL)


class Cegueira(unittest.TestCase):
    def test_o_observador_e_o_cetico_recebem_so_o_modelo_vazio(self):
        c = conversa()
        for pedido in (d.pedido_observador(c["linhas"]), d.pedido_cetico(c["linhas"], [padrao()])):
            self.assertIn(d.modelo_vazio().rstrip("\n"), pedido)
            for nome in base.NOMES:
                self.assertNotIn(nome, pedido)
            for comp in base.CAT:  # nem a intenção de um behavior do catálogo
                self.assertNotIn(comp["descricao"][:60], pedido)

    def test_o_modelo_vazio_nao_e_um_behavior(self):
        texto = d.modelo_vazio()
        self.assertIn("estado: candidato", texto)
        self.assertTrue(d.erros_do_rascunho(texto))  # os `<...>` ainda estão lá
        for nome in base.NOMES:
            self.assertNotIn(nome.removeprefix("pessoa-"), texto)

    def test_o_cetico_ve_o_rascunho_sem_o_porque(self):
        pedido = d.pedido_cetico(conversa()["linhas"], [padrao()])
        self.assertIn("name: pessoa-pede-a-conta-aberta", pedido)
        self.assertNotIn("Um total sem conta passa adiante", pedido)
        self.assertIn("campo a campo", pedido)


class Formato(unittest.TestCase):
    def test_o_rascunho_no_formato_vira_candidato(self):
        cands, conta = fechar(padrao())
        self.assertEqual((conta["candidatos"], conta["recusado_por_formato"]), (1, 0))
        (c,) = cands
        self.assertEqual((c["nome"], c["parece"], c["risco_tipo"]),
                         ("pede-a-conta-aberta", "ma_pratica", "decisao_sem_verificacao"))
        self.assertEqual(c["ato"], "adota o total e pede o próximo passo")  # a má prática é o `não`
        self.assertEqual(c["rascunho"], rascunho())
        self.assertEqual((c["evidencia"], c["justificativa"]), ("mande direto", "Um total sem conta passa adiante."))
        self.assertEqual(d.erros_do_rascunho(c["rascunho"]), [])

    def test_fora_do_formato_nao_entra_e_nao_derruba_os_outros(self):
        casos = {
            "secao": rascunho(**{"## Limites": "## Fronteiras"}),
            "modelo": rascunho(**{"a adoção logo depois do total": "<o que no log mostra isso>"}),
            "ref": rascunho(**{"a adoção logo depois do total": "a adoção no E0002"}),
            "parece": rascunho(**{"  parece: ma_pratica": "  parece: talvez"}),
            "risco": rascunho(**{"  risco_tipo: decisao_sem_verificacao": "  risco_tipo: outro"}),
            "origem": rascunho(**{"  origem: descoberta": "  origem: catalogo"}),
            "estado": rascunho(**{"  estado: candidato": "  estado: medido"}),
        }
        for caso, texto in casos.items():
            with self.subTest(caso):
                cands, conta = fechar(padrao(texto), padrao())
                self.assertEqual((len(cands), conta["recusado_por_formato"]), (1, 1))

    def test_a_prova_vem_antes_do_formato(self):
        _, conta = fechar(padrao(rascunho(**{"## Limites": "## Fronteiras"}), trecho="nada disso"))
        self.assertEqual((conta["recusado_por_prova"], conta["recusado_por_formato"]), (1, 0))

    def test_a_parafrase_vale_no_rascunho_inteiro(self):
        termos = d.termos_proibidos(["time-ficticio-2"])
        casos = {
            "recusado_por_copia": {"pede os passos antes de usar o total": "faça o resumo da semana e siga"},
            "recusado_por_dado": {"conversa sem cálculo": "conversa com contato@exemplo.invalid"},
            "recusado_por_termo": {"a adoção logo depois do total": "a adoção no time ficticio 2"},
        }
        for motivo, troca in casos.items():
            with self.subTest(motivo):
                cands, conta = fechar(padrao(rascunho(**troca)), termos=termos)
                self.assertEqual((cands, conta[motivo]), ([], 1))

    def test_o_texto_fora_do_esqueleto_nao_escapa(self):
        """Crítica da fase 5: o texto num cabeçalho `## ` a mais ou numa chave de topo a mais passava sem máscara, sem
        termo e sem cópia. Agora o formato o recusa; e, por defesa, as conferências também o leem."""
        termos = d.termos_proibidos(["comercial"])
        frases = {"termo": "Relatorio do time comercial", "dado": "Relatorio de contato@exemplo.invalid"}
        for motivo, frase in frases.items():
            lugares = {"cabeçalho": {"## Calibração": f"## {frase}\n\n## Calibração"},
                       "chave de topo": {"metadata:\n": f'notas: "{frase}"\nmetadata:\n'}}
            for lugar, troca in lugares.items():
                with self.subTest(motivo=motivo, lugar=lugar):
                    texto = rascunho(**troca)
                    self.assertTrue(d.erros_do_rascunho(texto))
                    self.assertEqual(d.conferir_padrao(padrao(texto), conversa()["linhas"], termos), "formato")
                    cands, conta = fechar(padrao(texto), termos=termos)
                    self.assertEqual((cands, conta["recusado_por_formato"]), ([], 1))
        # a defesa em profundidade: com o formato fora do caminho, as conferências acham o texto do cabeçalho e da chave
        sem_formato = mock.patch.object(d, "erros_do_rascunho", lambda _t: [])
        with sem_formato:
            for motivo, frase in frases.items():
                for troca in ({"## Calibração": f"## {frase}\n\n## Calibração"},
                              {"metadata:\n": f'notas: "{frase}"\nmetadata:\n'}):
                    with self.subTest(defesa=motivo, troca=next(iter(troca))):
                        texto = rascunho(**troca)
                        self.assertTrue(any(frase in t for t in d.textos_do_rascunho(texto)))
                        self.assertEqual(d.conferir_padrao(padrao(texto), conversa()["linhas"], termos), motivo)

    def test_o_rascunho_dos_agentes_tem_so_o_modelo(self):
        """As seções do catálogo e a das formas encontradas não vêm dos agentes: a skill e o código as escrevem."""
        for secao in ("## Formas encontradas", "## Para o desenho"):
            with self.subTest(secao):
                self.assertTrue(d.erros_do_rascunho(rascunho() + f"\n{secao}\n\nx\n"))

    def test_o_valor_de_lista_nao_e_texto_livre(self):
        """Só o texto livre do frontmatter entra nas conferências: o valor de lista fechada e o `A_CONFIRMAR`, não."""
        textos = d.textos_do_rascunho(rascunho(**{"  dimensao: A_CONFIRMAR": "  dimensao: verificar",
                                                  "  pilar_estudo: A_CONFIRMAR": "  pilar_estudo: conferir o total"}))
        self.assertIn("conferir o total", textos)
        for fechado in ("verificar", "pessoa", "candidato", "descoberta", "ma_pratica", "A_CONFIRMAR"):
            self.assertNotIn(fechado, textos)

    def test_o_cetico_reescreve_o_rascunho(self):
        novo = rascunho(**{"  risco_tipo: decisao_sem_verificacao": "  risco_tipo: nenhum",
                           "  parece: ma_pratica": "  parece: boa_pratica"})
        cands, _ = fechar(padrao(), decisoes=[{"decisao": "reescrito", "motivo": "o parece mudou",
                                               "padrao": padrao(novo)}])
        self.assertEqual((cands[0]["parece"], cands[0]["risco_tipo"], cands[0]["rascunho"]),
                         ("boa_pratica", "nenhum", novo))
        self.assertEqual(d.erros_cetico(json.dumps({"decisoes": [{"decisao": "reescrito", "motivo": "m",
                                                                  "padrao": {"rascunho": ""}}]}), 1)[:1],
                         ["decisão 1: falta `citacoes`"])

    def test_a_resposta_do_observador(self):
        self.assertEqual(d.erros_observador(json.dumps({"padroes": [padrao()]})), [])
        for ruim in ({"rascunho": 3, "citacoes": [{"ref": "E0001", "trecho_literal": "x"}]},
                     {"rascunho": rascunho(), "citacoes": []}, {"rascunho": rascunho()}):
            with self.subTest(ruim=str(ruim)[:40]):
                self.assertTrue(d.erros_observador(json.dumps({"padroes": [ruim]})))


class FormatoDeAntes(unittest.TestCase):
    """O padrão de antes (os campos da paráfrase) e o do fecho saem escritos no modelo, já no formato."""

    def test_os_campos_viram_rascunho_no_formato(self):
        p = base.padrao()
        texto = d.rascunho_de_campos(p)
        self.assertEqual(d.erros_do_rascunho(texto), [])
        campos = d.campos_do_rascunho(texto)
        self.assertEqual({k: campos[k] for k in ("nome", "intencao", "ato", "situacao", "parece", "risco_tipo")},
                         {k: p[k] for k in ("nome", "intencao", "ato", "situacao", "parece", "risco_tipo")})
        self.assertIn("Prova:", campos["modo"])

    def test_o_modo_sem_prova_ganha_a_prova_em_aberto(self):
        texto = d.rascunho_de_campos(base.padrao(modo="Segue sem ler."))
        self.assertEqual(d.erros_do_rascunho(texto), [])
        self.assertIn("Segue sem ler. Prova: A_CONFIRMAR", texto)

    def test_o_candidato_de_antes_leva_o_rascunho(self):
        cands, _ = fechar(base.padrao())
        self.assertEqual(cands[0]["rascunho"], d.rascunho_de_campos(base.padrao()))


class Classificador(unittest.TestCase):
    def test_o_pedido_leva_o_rascunho_do_candidato_e_dos_grupos(self):
        estado = d.estado_novo()
        estado["grupos"]["g-1"] = base.grupo()
        cand, = fechar(padrao())[0]
        pedido = d.pedido_classificador(cand, base.CAT, d.parecidos(cand, estado))
        self.assertIn(rascunho().rstrip(), pedido.split("## O candidato (o rascunho)")[1])
        (g,) = json.loads(pedido.split("## Os grupos parecidos\n\n")[1])
        self.assertEqual(d.erros_do_rascunho(g["rascunho"]), [])  # o grupo de antes sai escrito no modelo
        self.assertIn(base.NOMES[0], pedido)

    def test_o_rascunho_consolidado_na_resposta(self):
        ok = {"classe": "duplicata_de", "alvo": "g-1", "motivo": "O mesmo ato.", "rascunho": rascunho()}
        self.assertEqual(d.erros_classificador(json.dumps(ok), ["g-1"], ()), [])
        self.assertEqual(d.erros_classificador(json.dumps({**ok, "rascunho": None}), ["g-1"], ()), [])
        self.assertTrue(d.erros_classificador(json.dumps({**ok, "rascunho": ""}), ["g-1"], ()))

    def test_consolidar_rascunho(self):
        cand, = fechar(padrao())[0]
        estado = d.estado_novo()
        gid = d.aplicar_classificacao(estado, cand, {"classe": "novo", "alvo": None}, SAL, EM)["new_behavior_id"]
        self.assertEqual(estado["grupos"][gid]["rascunho"], rascunho())
        melhor = rascunho(**{"conversa sem cálculo": "conversa sem cálculo nem total"})
        recusados = {
            "nome": rascunho(**{f"name: {fc.NOME}": "name: pessoa-outro-nome"}),
            "risco": rascunho(**{"  risco_tipo: decisao_sem_verificacao": "  risco_tipo: credencial"}),
            "dado": rascunho(**{"conversa sem cálculo": "conversa com contato@exemplo.invalid"}),
            "termo": rascunho(**{"conversa sem cálculo": "conversa do time ficticio 2"}),
            "formato": rascunho(**{"## Limites": "## Fronteiras"}),
            # crítica da fase 5: o texto num cabeçalho a mais ou numa chave de topo a mais
            "termo no cabeçalho": rascunho(**{"## Calibração": "## Relatorio do time comercial\n\n## Calibração"}),
            "dado no cabeçalho": rascunho(**{"## Calibração": "## Para contato@exemplo.invalid\n\n## Calibração"}),
            "termo na chave de topo": rascunho(**{"metadata:\n": 'notas: "Relatorio do time comercial"\nmetadata:\n'}),
            "dado na chave de topo": rascunho(**{"metadata:\n": 'notas: "contato@exemplo.invalid"\nmetadata:\n'}),
        }
        termos = d.termos_proibidos(["time-ficticio-2", "comercial"])
        for caso, texto in recusados.items():
            with self.subTest(caso):
                self.assertFalse(d.consolidar_rascunho(estado, gid, texto, termos))
                self.assertEqual(estado["grupos"][gid]["rascunho"], rascunho())
        with mock.patch.object(d, "erros_do_rascunho", lambda _t: []):  # a defesa, com o formato fora do caminho
            for caso in ("termo no cabeçalho", "dado no cabeçalho", "termo na chave de topo", "dado na chave de topo"):
                with self.subTest(defesa=caso):
                    self.assertFalse(d.consolidar_rascunho(estado, gid, recusados[caso], termos))
                    self.assertEqual(estado["grupos"][gid]["rascunho"], rascunho())
        self.assertTrue(d.consolidar_rascunho(estado, gid, melhor))
        self.assertEqual(estado["grupos"][gid]["rascunho"], melhor)


class PontaAPonta(unittest.TestCase):
    """A rodada no modo manual, com rascunhos: dois do mesmo padrão viram um grupo, com o rascunho consolidado, e o
    rascunho gravado passa no modo candidato do validador. O catálogo não muda."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        sim = base.sementes(True, 2, "rasc")
        self.conversas = [base.conversa(s, i + 1, base.eventos(*base.FALAS, assistente=("Pronto.",)))
                          for i, s in enumerate(sim)]
        self.melhor = rascunho(**{"conversa sem cálculo": "conversa sem cálculo nem total"})

    def resposta(self, etapa: str, pedido: str) -> str:
        if etapa == "observador":
            return json.dumps({"padroes": [padrao(), padrao(rascunho(**{"## Limites": "## Fronteiras"}))]})
        if etapa == "cetico":
            return json.dumps({"decisoes": [{"decisao": "mantido", "motivo": "passa"}] * 2})
        if etapa == "classificador":
            return json.dumps({"classe": "novo", "alvo": None, "motivo": "Nada da lista cobre o ato."})
        lista = json.loads(pedido.split("## Os grupos parecidos\n\n")[1])
        return json.dumps({"classe": "duplicata_de", "alvo": lista[0]["grupo_id"], "motivo": "O mesmo ato.",
                           "rascunho": self.melhor})

    def test_a_rodada_com_rascunhos(self):
        versao = catalogo.versao_catalogo()
        restrito = self.tmp / "restrito"
        rodada, estado_arq = d.pasta_da_rodada(restrito, EM), d.arquivo_do_estado(restrito)
        julgadas = {c["conversa_id"] for c in self.conversas}
        d.preparar_observador(rodada, self.conversas, julgadas)
        for etapa in d.ETAPAS:
            if etapa == "cetico":
                d.preparar_cetico(rodada, self.conversas)
            elif etapa == "classificador":
                conta = d.preparar_classificador(rodada, self.conversas, base.CAT, d.ler_estado(estado_arq), (), SAL)
                self.assertEqual((conta["candidatos"], conta["recusado_por_formato"]), (2, 2))
            elif etapa == "juntar":
                d.preparar_juntar(rodada)
            for linha in (rodada / f"pedidos-{etapa}.txt").read_bytes().decode("utf-8").splitlines():
                caminho = Path(linha.split("\t")[1])
                d.gravar_resposta(rodada, etapa, caminho.stem, self.resposta(etapa, caminho.read_bytes().decode("utf-8")))
        destino = base.Destino([(c["pessoa_id"], None) for c in self.conversas])
        r = d.consolidar(rodada, destino, estado_arq, SAL, base.NOMES, None, EM)
        self.assertEqual((r["juntados_na_rodada"], r["rascunhos_consolidados"], r["rascunhos_consolidados_recusados"]),
                         (1, 1, 0))
        estado = d.ler_estado(estado_arq)
        (gid,) = estado["grupos"]
        self.assertEqual(estado["grupos"][gid]["rascunho"], self.melhor)
        arquivo = d.gravar_rascunho(restrito, estado, gid)
        texto = arquivo.read_bytes().decode("utf-8")
        self.assertEqual(catalogo.erros_do_candidato(texto), [])
        self.assertIn("## Formas encontradas", texto)
        self.assertEqual(catalogo.versao_catalogo(), versao)


if __name__ == "__main__":
    unittest.main()

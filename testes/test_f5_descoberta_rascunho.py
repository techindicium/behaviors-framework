"""Fase 5, decisão 7: a descoberta fala Agent Behavior.

O que se prova: o observador recebe só o modelo VAZIO (a cegueira continua) e devolve rascunhos `status: candidato`;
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
PESSOAS = RAIZ / "platform" / "people"
sys.path.insert(0, str(PESSOAS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import catalog as catalogo  # noqa: E402
import discovery as d  # noqa: E402
import test_f5_candidato as fc  # noqa: E402
import test_m26_descoberta as base  # noqa: E402

SAL = b"sal-de-teste-do-rascunho"
EM = "2026-11-20T03:00:00Z"


def rascunho(**troca) -> str:
    """O rascunho inventado do `test_f5_candidato`, como má prática de risco `decisao_sem_verificacao`."""
    return fc.rascunho(**{"  side: boa_pratica": "  side: ma_pratica",
                          "  risk_type: nenhum": "  risk_type: decisao_sem_verificacao", **troca})


def padrao(texto: str | None = None, ref: str = "E0001", trecho: str = "mande direto") -> dict:
    return {"draft": rascunho() if texto is None else texto, "why": "Um total sem conta passa adiante.",
            "quotes": [{"ref": ref, "literal_excerpt": trecho}]}


def conversa(semente: str = "rasc", quem: int = 1) -> dict:
    return {**base.conversa(semente, quem, base.eventos(*base.FALAS, assistente=("Pronto.",))), "reason": "sorteio"}


def fechar(*padroes, decisoes=None, termos=()):
    decisoes = decisoes or [{"decision": "mantido", "reason": "ok"} for _ in padroes]
    return d.close_debate(conversa(), {"patterns": list(padroes)}, {"decisions": decisoes}, termos, SAL)


class Cegueira(unittest.TestCase):
    def test_o_observador_e_o_cetico_recebem_so_o_modelo_vazio(self):
        c = conversa()
        for pedido in (d.observer_request(c["lines"]), d.skeptic_request(c["lines"], [padrao()])):
            self.assertIn(d.empty_template().rstrip("\n"), pedido)
            for nome in base.NOMES:
                self.assertNotIn(nome, pedido)
            for comp in base.CAT:  # nem a intenção de um behavior do catálogo
                self.assertNotIn(comp["description"][:60], pedido)

    def test_o_modelo_vazio_nao_e_um_behavior(self):
        texto = d.empty_template()
        self.assertIn("status: candidato", texto)
        self.assertTrue(d.draft_errors(texto))  # os `<...>` ainda estão lá
        for nome in base.NOMES:
            self.assertNotIn(nome.removeprefix("pessoa-"), texto)

    def test_o_cetico_ve_o_rascunho_sem_o_porque(self):
        pedido = d.skeptic_request(conversa()["lines"], [padrao()])
        self.assertIn("name: pessoa-pede-a-conta-aberta", pedido)
        self.assertNotIn("Um total sem conta passa adiante", pedido)
        self.assertIn("campo a campo", pedido)


class Formato(unittest.TestCase):
    def test_o_rascunho_no_formato_vira_candidato(self):
        cands, conta = fechar(padrao())
        self.assertEqual((conta["candidates"], conta["rejected_by_format"]), (1, 0))
        (c,) = cands
        self.assertEqual((c["name"], c["side"], c["risk_type"]),
                         ("pede-a-conta-aberta", "ma_pratica", "decisao_sem_verificacao"))
        self.assertEqual(c["action"], "adota o total e pede o próximo passo")  # a má prática é o `não`
        self.assertEqual(c["draft"], rascunho())
        self.assertEqual((c["evidence"], c["rationale"]), ("mande direto", "Um total sem conta passa adiante."))
        self.assertEqual(d.draft_errors(c["draft"]), [])

    def test_fora_do_formato_nao_entra_e_nao_derruba_os_outros(self):
        casos = {
            "secao": rascunho(**{"## Limites": "## Fronteiras"}),
            "modelo": rascunho(**{"a adoção logo depois do total": "<o que no log mostra isso>"}),
            "ref": rascunho(**{"a adoção logo depois do total": "a adoção no E0002"}),
            "side": rascunho(**{"  side: ma_pratica": "  side: talvez"}),
            "risk": rascunho(**{"  risk_type: decisao_sem_verificacao": "  risk_type: outro"}),
            "origem": rascunho(**{"  origin: descoberta": "  origin: catalogo"}),
            "estado": rascunho(**{"  status: candidato": "  status: medido"}),
        }
        for caso, texto in casos.items():
            with self.subTest(caso):
                cands, conta = fechar(padrao(texto), padrao())
                self.assertEqual((len(cands), conta["rejected_by_format"]), (1, 1))

    def test_a_prova_vem_antes_do_formato(self):
        _, conta = fechar(padrao(rascunho(**{"## Limites": "## Fronteiras"}), trecho="nada disso"))
        self.assertEqual((conta["rejected_by_evidence"], conta["rejected_by_format"]), (1, 0))

    def test_a_parafrase_vale_no_rascunho_inteiro(self):
        termos = d.forbidden_terms(["time-ficticio-2"])
        casos = {
            "rejected_by_copy": {"pede os passos antes de usar o total": "faça o resumo da semana e siga"},
            "rejected_by_data": {"conversa sem cálculo": "conversa com contato@exemplo.invalid"},
            "rejected_by_term": {"a adoção logo depois do total": "a adoção no time ficticio 2"},
        }
        for motivo, troca in casos.items():
            with self.subTest(motivo):
                cands, conta = fechar(padrao(rascunho(**troca)), termos=termos)
                self.assertEqual((cands, conta[motivo]), ([], 1))

    def test_o_texto_fora_do_esqueleto_nao_escapa(self):
        """Crítica da fase 5: o texto num cabeçalho `## ` a mais ou numa chave de topo a mais passava sem máscara, sem
        termo e sem cópia. Agora o formato o recusa; e, por defesa, as conferências também o leem."""
        termos = d.forbidden_terms(["comercial"])
        frases = {"termo": "Relatorio do time comercial", "dado": "Relatorio de contato@exemplo.invalid"}
        for motivo, frase in frases.items():
            lugares = {"cabeçalho": {"## Calibração": f"## {frase}\n\n## Calibração"},
                       "chave de topo": {"metadata:\n": f'notas: "{frase}"\nmetadata:\n'}}
            for lugar, troca in lugares.items():
                with self.subTest(motivo=motivo, lugar=lugar):
                    texto = rascunho(**troca)
                    self.assertTrue(d.draft_errors(texto))
                    self.assertEqual(d.check_pattern(padrao(texto), conversa()["lines"], termos), "formato")
                    cands, conta = fechar(padrao(texto), termos=termos)
                    self.assertEqual((cands, conta["rejected_by_format"]), ([], 1))
        # a defesa em profundidade: com o formato fora do caminho, as conferências acham o texto do cabeçalho e da chave
        sem_formato = mock.patch.object(d, "draft_errors", lambda _t: [])
        with sem_formato:
            for motivo, frase in frases.items():
                for troca in ({"## Calibração": f"## {frase}\n\n## Calibração"},
                              {"metadata:\n": f'notas: "{frase}"\nmetadata:\n'}):
                    with self.subTest(defesa=motivo, troca=next(iter(troca))):
                        texto = rascunho(**troca)
                        self.assertTrue(any(frase in t for t in d.draft_texts(texto)))
                        self.assertEqual(d.check_pattern(padrao(texto), conversa()["lines"], termos), motivo)

    def test_o_rascunho_dos_agentes_tem_so_o_modelo(self):
        """As seções do catálogo e a das formas encontradas não vêm dos agentes: a skill e o código as escrevem."""
        for secao in ("## Formas encontradas", "## Para o desenho"):
            with self.subTest(secao):
                self.assertTrue(d.draft_errors(rascunho() + f"\n{secao}\n\nx\n"))

    def test_o_valor_de_lista_nao_e_texto_livre(self):
        """Só o texto livre do frontmatter entra nas conferências: o valor de lista fechada e o `A_CONFIRMAR`, não."""
        textos = d.draft_texts(rascunho(**{"  dimension: A_CONFIRMAR": "  dimension: verificar",
                                                  "  study_pillar: A_CONFIRMAR": "  study_pillar: conferir o total"}))
        self.assertIn("conferir o total", textos)
        for fechado in ("verificar", "pessoa", "candidato", "descoberta", "ma_pratica", "A_CONFIRMAR"):
            self.assertNotIn(fechado, textos)

    def test_o_cetico_reescreve_o_rascunho(self):
        novo = rascunho(**{"  risk_type: decisao_sem_verificacao": "  risk_type: nenhum",
                           "  side: ma_pratica": "  side: boa_pratica"})
        cands, _ = fechar(padrao(), decisoes=[{"decision": "reescrito", "reason": "o parece mudou",
                                               "pattern": padrao(novo)}])
        self.assertEqual((cands[0]["side"], cands[0]["risk_type"], cands[0]["draft"]),
                         ("boa_pratica", "nenhum", novo))
        self.assertEqual(d.skeptic_errors(json.dumps({"decisions": [{"decision": "reescrito", "reason": "m",
                                                                  "pattern": {"draft": ""}}]}), 1)[:1],
                         ["decisão 1: falta `quotes`"])

    def test_a_resposta_do_observador(self):
        self.assertEqual(d.observer_errors(json.dumps({"patterns": [padrao()]})), [])
        for ruim in ({"draft": 3, "quotes": [{"ref": "E0001", "literal_excerpt": "x"}]},
                     {"draft": rascunho(), "quotes": []}, {"draft": rascunho()}):
            with self.subTest(ruim=str(ruim)[:40]):
                self.assertTrue(d.observer_errors(json.dumps({"patterns": [ruim]})))


class FormatoDeAntes(unittest.TestCase):
    """O padrão de antes (os campos da paráfrase) e o do fecho saem escritos no modelo, já no formato."""

    def test_os_campos_viram_rascunho_no_formato(self):
        p = base.padrao()
        texto = d.draft_from_fields(p)
        self.assertEqual(d.draft_errors(texto), [])
        campos = d.draft_fields(texto)
        self.assertEqual({k: campos[k] for k in ("name", "intent", "action", "situation", "side", "risk_type")},
                         {k: p[k] for k in ("name", "intent", "action", "situation", "side", "risk_type")})
        self.assertIn("Prova:", campos["mode"])

    def test_o_modo_sem_prova_ganha_a_prova_em_aberto(self):
        texto = d.draft_from_fields(base.padrao(mode="Segue sem ler."))
        self.assertEqual(d.draft_errors(texto), [])
        self.assertIn("Segue sem ler. Prova: A_CONFIRMAR", texto)

    def test_o_candidato_de_antes_leva_o_rascunho(self):
        cands, _ = fechar(base.padrao())
        self.assertEqual(cands[0]["draft"], d.draft_from_fields(base.padrao()))


class Classificador(unittest.TestCase):
    def test_o_pedido_leva_o_rascunho_do_candidato_e_dos_grupos(self):
        estado = d.new_state()
        estado["new_behaviors"]["g-1"] = base.grupo()
        cand, = fechar(padrao())[0]
        pedido = d.classifier_request(cand, base.CAT, d.similar(cand, estado))
        self.assertIn(rascunho().rstrip(), pedido.split("## O candidato (o rascunho)")[1])
        (g,) = json.loads(pedido.split("## Os grupos parecidos\n\n")[1])
        self.assertEqual(d.draft_errors(g["draft"]), [])  # o grupo de antes sai escrito no modelo
        self.assertIn(base.NOMES[0], pedido)

    def test_o_rascunho_consolidado_na_resposta(self):
        ok = {"class": "duplicata_de", "target": "g-1", "reason": "O mesmo ato.", "draft": rascunho()}
        self.assertEqual(d.classifier_errors(json.dumps(ok), ["g-1"], ()), [])
        self.assertEqual(d.classifier_errors(json.dumps({**ok, "draft": None}), ["g-1"], ()), [])
        self.assertTrue(d.classifier_errors(json.dumps({**ok, "draft": ""}), ["g-1"], ()))

    def test_consolidar_rascunho(self):
        cand, = fechar(padrao())[0]
        estado = d.new_state()
        gid = d.apply_classification(estado, cand, {"class": "novo", "target": None}, SAL, EM)["new_behavior_id"]
        self.assertEqual(estado["new_behaviors"][gid]["draft"], rascunho())
        melhor = rascunho(**{"conversa sem cálculo": "conversa sem cálculo nem total"})
        recusados = {
            "name": rascunho(**{f"name: {fc.NOME}": "name: pessoa-outro-nome"}),
            "risk": rascunho(**{"  risk_type: decisao_sem_verificacao": "  risk_type: credencial"}),
            "dado": rascunho(**{"conversa sem cálculo": "conversa com contato@exemplo.invalid"}),
            "termo": rascunho(**{"conversa sem cálculo": "conversa do time ficticio 2"}),
            "formato": rascunho(**{"## Limites": "## Fronteiras"}),
            # crítica da fase 5: o texto num cabeçalho a mais ou numa chave de topo a mais
            "termo no cabeçalho": rascunho(**{"## Calibração": "## Relatorio do time comercial\n\n## Calibração"}),
            "dado no cabeçalho": rascunho(**{"## Calibração": "## Para contato@exemplo.invalid\n\n## Calibração"}),
            "termo na chave de topo": rascunho(**{"metadata:\n": 'notas: "Relatorio do time comercial"\nmetadata:\n'}),
            "dado na chave de topo": rascunho(**{"metadata:\n": 'notas: "contato@exemplo.invalid"\nmetadata:\n'}),
        }
        termos = d.forbidden_terms(["time-ficticio-2", "comercial"])
        for caso, texto in recusados.items():
            with self.subTest(caso):
                self.assertFalse(d.consolidate_draft(estado, gid, texto, termos))
                self.assertEqual(estado["new_behaviors"][gid]["draft"], rascunho())
        with mock.patch.object(d, "draft_errors", lambda _t: []):  # a defesa, com o formato fora do caminho
            for caso in ("termo no cabeçalho", "dado no cabeçalho", "termo na chave de topo", "dado na chave de topo"):
                with self.subTest(defesa=caso):
                    self.assertFalse(d.consolidate_draft(estado, gid, recusados[caso], termos))
                    self.assertEqual(estado["new_behaviors"][gid]["draft"], rascunho())
        self.assertTrue(d.consolidate_draft(estado, gid, melhor))
        self.assertEqual(estado["new_behaviors"][gid]["draft"], melhor)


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
            return json.dumps({"patterns": [padrao(), padrao(rascunho(**{"## Limites": "## Fronteiras"}))]})
        if etapa == "cetico":
            return json.dumps({"decisions": [{"decision": "mantido", "reason": "passa"}] * 2})
        if etapa == "classificador":
            return json.dumps({"class": "novo", "target": None, "reason": "Nada da lista cobre o ato."})
        lista = json.loads(pedido.split("## Os grupos parecidos\n\n")[1])
        return json.dumps({"class": "duplicata_de", "target": lista[0]["new_behavior_id"], "reason": "O mesmo ato.",
                           "draft": self.melhor})

    def test_a_rodada_com_rascunhos(self):
        versao = catalogo.catalog_version()
        restrito = self.tmp / "restrito"
        rodada, estado_arq = d.run_dir(restrito, EM), d.state_file(restrito)
        julgadas = {c["conversation_id"] for c in self.conversas}
        d.prepare_observer(rodada, self.conversas, julgadas)
        for etapa in d.STAGES:
            if etapa == "cetico":
                d.prepare_skeptic(rodada, self.conversas)
            elif etapa == "classificador":
                conta = d.prepare_classifier(rodada, self.conversas, base.CAT, d.read_state(estado_arq), (), SAL)
                self.assertEqual((conta["candidates"], conta["rejected_by_format"]), (2, 2))
            elif etapa == "juntar":
                d.prepare_merge(rodada)
            for linha in (rodada / f"pedidos-{etapa}.txt").read_bytes().decode("utf-8").splitlines():
                caminho = Path(linha.split("\t")[1])
                d.write_answer(rodada, etapa, caminho.stem, self.resposta(etapa, caminho.read_bytes().decode("utf-8")))
        destino = base.Destino([(c["person_id"], None) for c in self.conversas])
        r = d.consolidate(rodada, destino, estado_arq, SAL, base.NOMES, None, EM)
        self.assertEqual((r["merged_in_run"], r["drafts_consolidated"], r["drafts_consolidated_rejected"]),
                         (1, 1, 0))
        estado = d.read_state(estado_arq)
        (gid,) = estado["new_behaviors"]
        self.assertEqual(estado["new_behaviors"][gid]["draft"], self.melhor)
        arquivo = d.write_draft(restrito, estado, gid)
        texto = arquivo.read_bytes().decode("utf-8")
        self.assertEqual(catalogo.candidate_errors(texto), [])
        self.assertIn("## Formas encontradas", texto)
        self.assertEqual(catalogo.catalog_version(), versao)


if __name__ == "__main__":
    unittest.main()

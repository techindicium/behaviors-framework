"""M26, frente 3a: o cadastro de aceites (`cadastro.py`; arquitetura §5.2, §6.1 e §9).

- a interface aceita o adaptador sintético e o de uma pessoa só;
- o `pessoa_id` é HMAC estável, e as outras identidades da pessoa caem no mesmo;
- o identificador cru não aparece nas linhas, nos resumos nem nos erros;
- `pessoa` só tem quem aceitou; o aceite futuro e o revogado não entram na ligação;
- `revogacoes` separa parar de apagar, e `sem_as_pessoas` apaga das quatro tabelas individuais;
- o sal sai do ambiente, e sem ele a falha tem texto fixo.
Só identidades inventadas; nada de rede nem de relógio.
"""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "plataforma" / "pessoas"))

import cadastro  # noqa: E402
import contrato  # noqa: E402
import tabelas_pessoas as tp  # noqa: E402
from fontes import interface, sintetico  # noqa: E402

SAL = b"sal-de-teste-do-cadastro"
AGORA = "2026-11-10T06:00:00Z"
A, B, C = "pessoa-a@exemplo.invalid", "pessoa-b@exemplo.invalid", "pessoa-c@exemplo.invalid"


def aceite(identidade, outras=(), estado="ativo", em="2026-10-01T15:00:00Z", revogado_em=None, apagar=False,
           time_id=None):
    return {"identidade": identidade, "outras": list(outras), "time_id": time_id, "versao_termo": "2",
            "estado": estado, "em": em, "revogado_em": revogado_em, "apagar": apagar}


ACEITES = [aceite(A, ["Conta-A-Noutra-Fonte"], time_id="time-1"),
           aceite(B, estado="revogado", revogado_em="2026-11-01"),
           aceite(C, estado="revogado", revogado_em="2026-11-02", apagar=True),
           aceite("pessoa-d@exemplo.invalid", em="2026-12-01T09:30:00-03:00")]
CRUS = [A, B, C, "pessoa-d@exemplo.invalid", "Conta-A-Noutra-Fonte"]


class Interface(unittest.TestCase):
    def test_o_adaptador_sintetico(self):
        aceites = cadastro.conferir(cadastro.AdaptadorSintetico(7, 12).ler())
        self.assertEqual(len(aceites), 12)
        # as mesmas identidades do `fontes.sintetico`: o mesmo pseudônimo
        self.assertEqual(cadastro.pessoas(aceites, SAL, AGORA)[0]["pessoa_id"],
                         min(contrato.pessoa_id(sintetico.identificador(7, n), SAL) for n in range(1, 13)))
        times = {a["time_id"] for a in aceites}
        self.assertLessEqual(times, {t for t, _ in tp.TIMES_FICTICIOS})

    def test_o_adaptador_de_uma_pessoa(self):
        cad = cadastro.AdaptadorUmaPessoa(A, "1", "2026-10-01T15:00:00Z", outras=["conta-a"])
        lig = cadastro.Ligacao(cad.ler(), "2026-11-10")
        self.assertEqual(lig.identidades(), {A, "conta-a"})
        self.assertNotIn(A, repr(cad) + repr(lig))
        self.assertEqual(len(cadastro.pessoas(cad.ler(), SAL, AGORA)), 1)

    def test_aceite_fora_do_formato_recusa_sem_valor(self):
        ruins = [dict(aceite(A), estado="talvez"), dict(aceite(A), versao_termo="v1"), dict(aceite(A), em="ontem"),
                 dict(aceite(A), em="2026-10-01"),  # P6: o dia sozinho não serve; o aceite vale do instante
                 dict(aceite(A), apagar=True), aceite(A, estado="revogado"), dict(aceite(A), outras=A),
                 dict(aceite(A), time_id="Time Um"), {"identidade": A}]
        for r in ruins:
            with self.subTest(r=r), self.assertRaises(cadastro.CadastroRecusado) as e:
                cadastro.conferir([r])
            self.assertNotIn("pessoa-a", str(e.exception))
        with self.assertRaises(cadastro.CadastroRecusado) as e:
            cadastro.conferir([aceite(A), aceite(B, [A.upper()])])
        self.assertNotIn("pessoa-a", str(e.exception).lower())


class Pseudonimo(unittest.TestCase):
    def test_hmac_estavel_e_as_outras_no_mesmo(self):
        lig = cadastro.Ligacao(ACEITES, "2026-11-10")
        self.assertEqual(lig.canonica("  CONTA-a-noutra-fonte "), A)
        self.assertEqual(contrato.pessoa_id(lig.canonica("Conta-A-Noutra-Fonte"), SAL), contrato.pessoa_id(A, SAL))
        self.assertEqual(contrato.pessoa_id(A, SAL), contrato.pessoa_id(A, SAL))
        self.assertNotEqual(contrato.pessoa_id(A, SAL), contrato.pessoa_id(A, b"outro-sal"))
        self.assertRegex(contrato.pessoa_id(A, SAL), r"^[0-9a-f]{64}$")

    def test_o_cru_nao_aparece_em_nada(self):
        saida = json.dumps([cadastro.pessoas(ACEITES, SAL, AGORA), cadastro.revogacoes(ACEITES, SAL),
                            repr(cadastro.Ligacao(ACEITES, "2026-11-10"))]).lower()
        for cru in CRUS:
            self.assertNotIn(cru.lower(), saida)
            self.assertNotIn(cru.split("@")[0].lower(), saida)


class Ligacao(unittest.TestCase):
    def test_so_o_aceite_vigente_entra(self):
        lig = cadastro.Ligacao(ACEITES, "2026-11-10")
        self.assertEqual(lig.identidades(), {A, "conta-a-noutra-fonte"})
        self.assertIsNone(lig.canonica(B))  # revogado
        self.assertIsNone(lig.canonica("pessoa-d@exemplo.invalid"))  # o aceite é de depois
        self.assertIsNone(lig.canonica(None))
        # o aceite conta a partir do instante dele (P6), em UTC: 09h30 em −03:00 são 12h30 UTC
        self.assertNotIn("pessoa-d@exemplo.invalid",
                         cadastro.Ligacao(ACEITES, "2026-12-01T12:29:59Z").identidades())
        lig = cadastro.Ligacao(ACEITES, "2026-12-01T12:30:00Z")
        self.assertIn("pessoa-d@exemplo.invalid", lig.identidades())
        self.assertEqual(lig.desde("pessoa-d@exemplo.invalid"), "2026-12-01T12:30:00Z")

    def test_sem_cadastro_nada_e_coletado(self):
        self.assertEqual(cadastro.Ligacao([], "2026-11-10").identidades(), set())


class TabelaPessoa(unittest.TestCase):
    def test_so_quem_aceitou(self):
        linhas = cadastro.pessoas(ACEITES, SAL, AGORA)
        ids = {l["pessoa_id"] for l in linhas}
        # A (vigente) e B (revogou sem apagar); C pediu para apagar; D ainda não aceitou
        self.assertEqual(ids, {contrato.pessoa_id(A, SAL), contrato.pessoa_id(B, SAL)})
        for l in linhas:
            self.assertEqual(list(l), [c for c, _ in tp.TABELAS["pessoa"][0]])
            self.assertEqual((l["origem_cadastro"], l["aceite_versao_termo"], l["atualizado_em"]),
                             ("instalacao", "2", AGORA))
            self.assertIn(l["origem_cadastro"], tp.ORIGENS_CADASTRO)
        por_id = {l["pessoa_id"]: l for l in linhas}
        a, b = por_id[contrato.pessoa_id(A, SAL)], por_id[contrato.pessoa_id(B, SAL)]
        # R1 da 7a: na tabela, só o dia do aceite; o instante fica no cadastro (R4: a referência na sua coluna)
        self.assertEqual((a["time_id"], a["aceite_estado"], a["aceite_em"], a["revogado_em"], a["aceite_ref"]),
                         ("time-1", "ativo", "2026-10-01", None, cadastro.aceite_ref(aceite(A))))
        self.assertEqual((b["aceite_estado"], b["revogado_em"]), ("revogado", "2026-11-01"))
        self.assertRegex(cadastro.aceite_ref(aceite(A)), contrato.ACEITE_REF)
        with self.assertRaises(ValueError):
            cadastro.pessoas(ACEITES, SAL, AGORA, origem="sintetico")


class Revogacao(unittest.TestCase):
    def test_parar_e_apagar(self):
        r = cadastro.revogacoes(ACEITES, SAL)
        self.assertEqual(r["parar"], sorted([contrato.pessoa_id(B, SAL), contrato.pessoa_id(C, SAL)]))
        self.assertEqual(r["apagar"], [contrato.pessoa_id(C, SAL)])

    def test_sem_as_pessoas_apaga_das_quatro_individuais(self):
        c = contrato.pessoa_id(C, SAL)
        a = contrato.pessoa_id(A, SAL)
        individuais = {t: [{"pessoa_id": c}, {"pessoa_id": a}] for t in tp.INDIVIDUAIS}
        individuais["comportamento_catalogo"] = [{"comportamento": "x"}]
        depois = cadastro.sem_as_pessoas(individuais, cadastro.revogacoes(ACEITES, SAL)["apagar"])
        for t in tp.INDIVIDUAIS:
            self.assertEqual(depois[t], [{"pessoa_id": a}], t)
        self.assertEqual(depois["comportamento_catalogo"], [{"comportamento": "x"}])
        self.assertEqual(len(tp.INDIVIDUAIS), 4)


class ConversaSemIdentidade(unittest.TestCase):
    def test_fica_fora_contada_em_sem_identidade(self):
        class Fonte(interface.Fonte):
            NOME, TIPO, FILTRA_POR_USUARIO = "duble", "conversa_pronta", "sim"

            def listar_sessoes(self, janela, identidades):
                return [{"sessao": "s-1", "identidade": None, "fim": "2026-11-02T10:00:00Z"}]

        conversas, resumo = interface.coletar(Fonte(), None, cadastro.Ligacao(ACEITES, "2026-11-10"), SAL, None,
                                              "2026-11-10T00:00:00Z")
        self.assertEqual((conversas, resumo["sem_identidade"]), ([], 1))
        self.assertIn("sem_identidade", tp.MOTIVOS)
        self.assertEqual(resumo["recusadas"], [{"linha": 1, "motivo": "sem_identidade"}])


class Sal(unittest.TestCase):
    def test_do_ambiente_a_cada_chamada(self):
        with mock.patch.dict(os.environ, {cadastro.SAL_VARIAVEL: "sal-um"}):
            self.assertEqual(cadastro.ler_sal(), b"sal-um")
            os.environ[cadastro.SAL_VARIAVEL] = "sal-dois"
            self.assertEqual(cadastro.ler_sal(), b"sal-dois")

    def test_sem_sal_falha_com_texto_fixo(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(cadastro.CadastroRecusado) as e:
                cadastro.ler_sal()
        self.assertEqual(str(e.exception), "o sal do pseudônimo não está no ambiente: sem ele, a carga não roda")


if __name__ == "__main__":
    unittest.main()

"""M26, frente 3a: o cadastro de pessoas (`cadastro.py`; arquitetura §5.2, §6.1 e §9; sem aceite desde 2026-11-25).

- a interface aceita o adaptador sintético e o de uma pessoa só;
- o `pessoa_id` é HMAC estável, e as outras identidades da pessoa caem no mesmo;
- o identificador cru não aparece nas linhas, nos resumos nem nos erros;
- `pessoa` só tem quem está no cadastro sem pedido de apagar; quem pediu para apagar não entra na ligação;
- o `desde` corta a coleta só quando a empresa o dá; sem ele, não há corte;
- `pedidos_de_apagar` leva o dia do pedido, e `sem_as_pessoas` apaga das quatro tabelas individuais;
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
D = "pessoa-d@exemplo.invalid"


def pessoa(identidade, outras=(), desde=None, apagar=None, time_id=None):
    return {"identidade": identidade, "outras": list(outras), "time_id": time_id, "desde": desde, "apagar": apagar}


PESSOAS = [pessoa(A, ["Conta-A-Noutra-Fonte"], time_id="time-1"),
           pessoa(B),
           pessoa(C, apagar="2026-11-02"),
           pessoa(D, desde="2026-12-01T09:30:00-03:00")]
CRUS = [A, B, C, D, "Conta-A-Noutra-Fonte"]


class Interface(unittest.TestCase):
    def test_o_adaptador_sintetico(self):
        lidas = cadastro.conferir(cadastro.AdaptadorSintetico(7, 12).ler())
        self.assertEqual(len(lidas), 12)
        # as mesmas identidades do `fontes.sintetico`: o mesmo pseudônimo
        self.assertEqual(cadastro.pessoas(lidas, SAL, AGORA)[0]["pessoa_id"],
                         min(contrato.pessoa_id(sintetico.identificador(7, n), SAL) for n in range(1, 13)))
        times = {a["time_id"] for a in lidas}
        self.assertLessEqual(times, {t for t, _ in tp.TIMES_FICTICIOS})

    def test_o_adaptador_de_uma_pessoa(self):
        cad = cadastro.AdaptadorUmaPessoa(A, "2026-10-01T15:00:00Z", outras=["conta-a"])
        lig = cadastro.Ligacao(cad.ler())
        self.assertEqual(lig.identidades(), {A, "conta-a"})
        self.assertEqual(lig.desde(A), "2026-10-01T15:00:00Z")
        self.assertNotIn(A, repr(cad) + repr(lig))
        self.assertEqual(len(cadastro.pessoas(cad.ler(), SAL, AGORA)), 1)
        # sem o início, a pessoa entra sem corte
        self.assertIsNone(cadastro.Ligacao(cadastro.AdaptadorUmaPessoa(A).ler()).desde(A))

    def test_pessoa_fora_do_formato_recusa_sem_valor(self):
        ruins = [dict(pessoa(A), desde="ontem"),
                 dict(pessoa(A), desde="2026-10-01"),  # o dia sozinho não serve; o início é um instante
                 dict(pessoa(A), apagar=True), dict(pessoa(A), apagar="02/11/2026"), dict(pessoa(A), outras=A),
                 dict(pessoa(A), time_id="Time Um"), {"identidade": A},
                 dict(pessoa(A), estado="ativo")]  # o campo do aceite antigo não é mais do cadastro
        for r in ruins:
            with self.subTest(r=r), self.assertRaises(cadastro.CadastroRecusado) as e:
                cadastro.conferir([r])
            self.assertNotIn("pessoa-a", str(e.exception))
        with self.assertRaises(cadastro.CadastroRecusado) as e:
            cadastro.conferir([pessoa(A), pessoa(B, [A.upper()])])
        self.assertNotIn("pessoa-a", str(e.exception).lower())


class Pseudonimo(unittest.TestCase):
    def test_hmac_estavel_e_as_outras_no_mesmo(self):
        lig = cadastro.Ligacao(PESSOAS)
        self.assertEqual(lig.canonica("  CONTA-a-noutra-fonte "), A)
        self.assertEqual(contrato.pessoa_id(lig.canonica("Conta-A-Noutra-Fonte"), SAL), contrato.pessoa_id(A, SAL))
        self.assertEqual(contrato.pessoa_id(A, SAL), contrato.pessoa_id(A, SAL))
        self.assertNotEqual(contrato.pessoa_id(A, SAL), contrato.pessoa_id(A, b"outro-sal"))
        self.assertRegex(contrato.pessoa_id(A, SAL), r"^[0-9a-f]{64}$")

    def test_o_cru_nao_aparece_em_nada(self):
        saida = json.dumps([cadastro.pessoas(PESSOAS, SAL, AGORA), cadastro.pedidos_de_apagar(PESSOAS, SAL),
                            repr(cadastro.Ligacao(PESSOAS))]).lower()
        for cru in CRUS:
            self.assertNotIn(cru.lower(), saida)
            self.assertNotIn(cru.split("@")[0].lower(), saida)


class Ligacao(unittest.TestCase):
    def test_quem_esta_no_cadastro_entra_e_quem_pediu_para_apagar_nao(self):
        lig = cadastro.Ligacao(PESSOAS)
        self.assertEqual(lig.identidades(), {A, "conta-a-noutra-fonte", B, D})
        self.assertIsNone(lig.canonica(C))  # pediu para apagar
        self.assertIsNone(lig.canonica("pessoa-x@exemplo.invalid"))  # fora do cadastro
        self.assertIsNone(lig.canonica(None))

    def test_o_desde_so_quando_a_empresa_o_da(self):
        lig = cadastro.Ligacao(PESSOAS)
        self.assertIsNone(lig.desde(A))
        self.assertIsNone(lig.desde(B))
        # o início vale do instante, em UTC: 09h30 em −03:00 são 12h30 UTC
        self.assertEqual(lig.desde(D), "2026-12-01T12:30:00Z")

    def test_sem_cadastro_nada_e_coletado(self):
        self.assertEqual(cadastro.Ligacao([]).identidades(), set())


class TabelaPessoa(unittest.TestCase):
    def test_so_quem_esta_no_cadastro_sem_pedido_de_apagar(self):
        linhas = cadastro.pessoas(PESSOAS, SAL, AGORA)
        ids = {l["pessoa_id"] for l in linhas}
        self.assertEqual(ids, {contrato.pessoa_id(x, SAL) for x in (A, B, D)})  # C pediu para apagar
        for l in linhas:
            self.assertEqual(list(l), [c for c, _ in tp.TABELAS["pessoa"][0]])
            self.assertEqual((l["origem_cadastro"], l["atualizado_em"]), ("instalacao", AGORA))
            self.assertIn(l["origem_cadastro"], tp.ORIGENS_CADASTRO)
        por_id = {l["pessoa_id"]: l for l in linhas}
        a, d = por_id[contrato.pessoa_id(A, SAL)], por_id[contrato.pessoa_id(D, SAL)]
        # na tabela, só o dia do início; o instante fica no cadastro
        self.assertEqual((a["time_id"], a["observada_desde"]), ("time-1", None))
        self.assertEqual(d["observada_desde"], "2026-12-01")
        for velha in ("aceite_estado", "aceite_versao_termo", "aceite_ref", "aceite_em", "revogado_em"):
            self.assertNotIn(velha, a)
        with self.assertRaises(ValueError):
            cadastro.pessoas(PESSOAS, SAL, AGORA, origem="sintetico")


class Apagar(unittest.TestCase):
    def test_o_pedido_leva_o_dia(self):
        self.assertEqual(cadastro.pedidos_de_apagar(PESSOAS, SAL),
                         [{"pessoa_id": contrato.pessoa_id(C, SAL), "pedido_em": "2026-11-02"}])
        self.assertEqual(cadastro.pedidos_de_apagar([pessoa(A)], SAL), [])

    def test_sem_as_pessoas_apaga_das_quatro_individuais(self):
        c = contrato.pessoa_id(C, SAL)
        a = contrato.pessoa_id(A, SAL)
        individuais = {t: [{"pessoa_id": c}, {"pessoa_id": a}] for t in tp.INDIVIDUAIS}
        individuais["comportamento_catalogo"] = [{"comportamento": "x"}]
        fora = [p["pessoa_id"] for p in cadastro.pedidos_de_apagar(PESSOAS, SAL)]
        depois = cadastro.sem_as_pessoas(individuais, fora)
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

        conversas, resumo = interface.coletar(Fonte(), None, cadastro.Ligacao(PESSOAS), SAL, None,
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

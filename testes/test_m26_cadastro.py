"""M26, frente 3a: o cadastro de pessoas (`roster.py`; arquitetura §5.2, §6.1 e §9; sem aceite desde 2026-11-25).

- a interface aceita o adaptador sintético e o de uma pessoa só;
- o `pessoa_id` é HMAC estável, e as outras identidades da pessoa caem no mesmo;
- o identificador cru não aparece nas linhas, nos resumos nem nos erros;
- `person` só tem quem está no cadastro sem pedido de apagar; quem pediu para apagar não entra na ligação;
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
sys.path.insert(0, str(RAIZ / "platform" / "people"))

import roster as cadastro  # noqa: E402
import contract as contrato  # noqa: E402
import people_tables as tp  # noqa: E402
from sources import interface, synthetic as sintetico  # noqa: E402

SAL = b"sal-de-teste-do-cadastro"
AGORA = "2026-11-10T06:00:00Z"
A, B, C = "pessoa-a@exemplo.invalid", "pessoa-b@exemplo.invalid", "pessoa-c@exemplo.invalid"
D = "pessoa-d@exemplo.invalid"


def pessoa(identidade, outras=(), desde=None, apagar=None, time_id=None):
    return {"identity": identidade, "other_identities": list(outras), "team_id": time_id, "since": desde, "erase": apagar}


PESSOAS = [pessoa(A, ["Conta-A-Noutra-Fonte"], time_id="time-1"),
           pessoa(B),
           pessoa(C, apagar="2026-11-02"),
           pessoa(D, desde="2026-12-01T09:30:00-03:00")]
CRUS = [A, B, C, D, "Conta-A-Noutra-Fonte"]


class Interface(unittest.TestCase):
    def test_o_adaptador_sintetico(self):
        lidas = cadastro.check(cadastro.SyntheticRoster(7, 12).read())
        self.assertEqual(len(lidas), 12)
        # as mesmas identidades do `sources.synthetic`: o mesmo pseudônimo
        self.assertEqual(cadastro.person_rows(lidas, SAL, AGORA)[0]["person_id"],
                         min(contrato.person_id(sintetico.identifier(7, n), SAL) for n in range(1, 13)))
        times = {a["team_id"] for a in lidas}
        self.assertLessEqual(times, {t for t, _ in tp.FICTITIOUS_TEAMS})

    def test_o_adaptador_de_uma_pessoa(self):
        cad = cadastro.SinglePersonRoster(A, "2026-10-01T15:00:00Z", other_identities=["conta-a"])
        lig = cadastro.IdentityLink(cad.read())
        self.assertEqual(lig.identities(), {A, "conta-a"})
        self.assertEqual(lig.since(A), "2026-10-01T15:00:00Z")
        self.assertNotIn(A, repr(cad) + repr(lig))
        self.assertEqual(len(cadastro.person_rows(cad.read(), SAL, AGORA)), 1)
        # sem o início, a pessoa entra sem corte
        self.assertIsNone(cadastro.IdentityLink(cadastro.SinglePersonRoster(A).read()).since(A))

    def test_pessoa_fora_do_formato_recusa_sem_valor(self):
        ruins = [dict(pessoa(A), since="ontem"),
                 dict(pessoa(A), since="2026-10-01"),  # o dia sozinho não serve; o início é um instante
                 dict(pessoa(A), erase=True), dict(pessoa(A), erase="02/11/2026"), dict(pessoa(A), other_identities=A),
                 dict(pessoa(A), team_id="Time Um"), {"identity": A},
                 dict(pessoa(A), estado="ativo")]  # o campo do aceite antigo não é mais do cadastro
        for r in ruins:
            with self.subTest(r=r), self.assertRaises(cadastro.RosterRejected) as e:
                cadastro.check([r])
            self.assertNotIn("pessoa-a", str(e.exception))
        with self.assertRaises(cadastro.RosterRejected) as e:
            cadastro.check([pessoa(A), pessoa(B, [A.upper()])])
        self.assertNotIn("pessoa-a", str(e.exception).lower())


class Pseudonimo(unittest.TestCase):
    def test_hmac_estavel_e_as_outras_no_mesmo(self):
        lig = cadastro.IdentityLink(PESSOAS)
        self.assertEqual(lig.canonical("  CONTA-a-noutra-fonte "), A)
        self.assertEqual(contrato.person_id(lig.canonical("Conta-A-Noutra-Fonte"), SAL), contrato.person_id(A, SAL))
        self.assertEqual(contrato.person_id(A, SAL), contrato.person_id(A, SAL))
        self.assertNotEqual(contrato.person_id(A, SAL), contrato.person_id(A, b"outro-sal"))
        self.assertRegex(contrato.person_id(A, SAL), r"^[0-9a-f]{64}$")

    def test_o_cru_nao_aparece_em_nada(self):
        saida = json.dumps([cadastro.person_rows(PESSOAS, SAL, AGORA), cadastro.erase_requests(PESSOAS, SAL),
                            repr(cadastro.IdentityLink(PESSOAS))]).lower()
        for cru in CRUS:
            self.assertNotIn(cru.lower(), saida)
            self.assertNotIn(cru.split("@")[0].lower(), saida)


class Ligacao(unittest.TestCase):
    def test_quem_esta_no_cadastro_entra_e_quem_pediu_para_apagar_nao(self):
        lig = cadastro.IdentityLink(PESSOAS)
        self.assertEqual(lig.identities(), {A, "conta-a-noutra-fonte", B, D})
        self.assertIsNone(lig.canonical(C))  # pediu para apagar
        self.assertIsNone(lig.canonical("pessoa-x@exemplo.invalid"))  # fora do cadastro
        self.assertIsNone(lig.canonical(None))

    def test_o_desde_so_quando_a_empresa_o_da(self):
        lig = cadastro.IdentityLink(PESSOAS)
        self.assertIsNone(lig.since(A))
        self.assertIsNone(lig.since(B))
        # o início vale do instante, em UTC: 09h30 em −03:00 são 12h30 UTC
        self.assertEqual(lig.since(D), "2026-12-01T12:30:00Z")

    def test_sem_cadastro_nada_e_coletado(self):
        self.assertEqual(cadastro.IdentityLink([]).identities(), set())


class TabelaPessoa(unittest.TestCase):
    def test_so_quem_esta_no_cadastro_sem_pedido_de_apagar(self):
        linhas = cadastro.person_rows(PESSOAS, SAL, AGORA)
        ids = {l["person_id"] for l in linhas}
        self.assertEqual(ids, {contrato.person_id(x, SAL) for x in (A, B, D)})  # C pediu para apagar
        for l in linhas:
            self.assertEqual(list(l), [c for c, _ in tp.TABLES["person"][0]])
            self.assertEqual((l["roster_origin"], l["updated_at"]), ("instalacao", AGORA))
            self.assertIn(l["roster_origin"], tp.ROSTER_ORIGINS)
        por_id = {l["person_id"]: l for l in linhas}
        a, d = por_id[contrato.person_id(A, SAL)], por_id[contrato.person_id(D, SAL)]
        # na tabela, só o dia do início; o instante fica no cadastro
        self.assertEqual((a["team_id"], a["observed_since"]), ("time-1", None))
        self.assertEqual(d["observed_since"], "2026-12-01")
        for velha in ("aceite_estado", "aceite_versao_termo", "aceite_ref", "aceite_em", "revogado_em"):
            self.assertNotIn(velha, a)
        with self.assertRaises(ValueError):
            cadastro.person_rows(PESSOAS, SAL, AGORA, origin="sintetico")


class Apagar(unittest.TestCase):
    def test_o_pedido_leva_o_dia(self):
        self.assertEqual(cadastro.erase_requests(PESSOAS, SAL),
                         [{"person_id": contrato.person_id(C, SAL), "requested_on": "2026-11-02"}])
        self.assertEqual(cadastro.erase_requests([pessoa(A)], SAL), [])

    def test_sem_as_pessoas_apaga_das_quatro_individuais(self):
        c = contrato.person_id(C, SAL)
        a = contrato.person_id(A, SAL)
        individuais = {t: [{"person_id": c}, {"person_id": a}] for t in tp.INDIVIDUAL}
        individuais["behavior_catalog"] = [{"behavior": "x"}]
        fora = [p["person_id"] for p in cadastro.erase_requests(PESSOAS, SAL)]
        depois = cadastro.without_people(individuais, fora)
        for t in tp.INDIVIDUAL:
            self.assertEqual(depois[t], [{"person_id": a}], t)
        self.assertEqual(depois["behavior_catalog"], [{"behavior": "x"}])
        self.assertEqual(len(tp.INDIVIDUAL), 4)


class ConversaSemIdentidade(unittest.TestCase):
    def test_fica_fora_contada_em_sem_identidade(self):
        class Fonte(interface.Source):
            NAME, TYPE, FILTERS_BY_USER = "duble", "conversa_pronta", "sim"

            def list_sessions(self, janela, identidades):
                return [{"session": "s-1", "identity": None, "end": "2026-11-02T10:00:00Z"}]

        conversas, resumo = interface.collect(Fonte(), None, cadastro.IdentityLink(PESSOAS), SAL, None,
                                              "2026-11-10T00:00:00Z")
        self.assertEqual((conversas, resumo["no_identity"]), ([], 1))
        self.assertIn("sem_identidade", tp.REASONS)
        self.assertEqual(resumo["rejected"], [{"line": 1, "reason": "sem_identidade"}])


class Sal(unittest.TestCase):
    def test_do_ambiente_a_cada_chamada(self):
        with mock.patch.dict(os.environ, {cadastro.SALT_VARIABLE: "sal-um"}):
            self.assertEqual(cadastro.read_salt(), b"sal-um")
            os.environ[cadastro.SALT_VARIABLE] = "sal-dois"
            self.assertEqual(cadastro.read_salt(), b"sal-dois")

    def test_sem_sal_falha_com_texto_fixo(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(cadastro.RosterRejected) as e:
                cadastro.read_salt()
        self.assertEqual(str(e.exception), "o sal do pseudônimo não está no ambiente: sem ele, a carga não roda")


if __name__ == "__main__":
    unittest.main()

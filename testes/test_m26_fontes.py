"""M26, frente 3a: as fontes de conversas (`sources/interface.py`, `sources/telemetry.py`; arquitetura §2.2).

- todo adaptador da pasta declara `NAME`, `TYPE` e `FILTERS_BY_USER`;
- `list_sessions` só devolve as identidades da lista;
- a fonte `nao` não liga sem o passo do admin, com a frase exata;
- o texto de quem está fora do cadastro é descartado antes do pseudônimo, da busca e da máscara (dublês que anotam as chamadas);
- a fonte `sim` que lista fora da lista derruba a coleta; a conversa aberta e a sobra da máscara ficam fora;
- a telemetria recusa o monitor sem a listagem por usuário e monta o `conversation/1` com um dublê;
- nada de rede, nada de relógio; só identidades inventadas.
"""

from __future__ import annotations

import ast
import importlib
import json
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "platform" / "people"
sys.path.insert(0, str(PESSOAS))

import roster as cadastro  # noqa: E402
import contract as contrato  # noqa: E402
import mask as mascara  # noqa: E402
from sources import interface  # noqa: E402
from sources import file as arquivo, telemetry as telemetria  # noqa: E402

SAL = b"sal-de-teste-das-fontes"
EM = "2026-11-10"
FECHADAS_ATE = "2026-11-10T00:00:00Z"
JANELA = {"start": "2026-11-01T00:00:00Z", "end": "2026-11-09T23:59:59Z"}
NO_CADASTRO = "pessoa-a@exemplo.invalid"
OUTRA_DA_A = "conta-a-noutra-fonte"
FORA_DO_CADASTRO = "pessoa-b@exemplo.invalid"
TEXTO_DE_B = "texto-que-so-a-pessoa-b-escreveu"


def pessoa(identidade, outras=(), desde=None, apagar=None):
    return {"identity": identidade, "other_identities": list(outras), "team_id": None, "since": desde, "erase": apagar}


def ligacao(*pessoas) -> cadastro.IdentityLink:
    return cadastro.IdentityLink(list(pessoas) or [pessoa(NO_CADASTRO, [OUTRA_DA_A])])


def conversa(texto: str, inicio="2026-11-02T10:00:00Z") -> list[dict]:
    chave = {"window": {"start": inicio}} if inicio is not None else {}
    return [{"schema": "conversation/1", "key": chave, "warnings": []},
            {"id": "E0001", "type": "mensagem_pessoa", "at": "2026-11-02T10:00:00Z", "text": texto}]


class Duble(interface.Source):
    """Uma fonte de mentira: guarda as sessões de todos e anota cada chamada."""

    NAME = "duble"
    TYPE = "conversa_pronta"

    def __init__(self, sessoes, filtra="sim"):
        self.FILTERS_BY_USER = filtra
        self._todas = sessoes  # [{sessao, identidade, fim, texto}]
        self.listou_com, self.buscadas = None, []

    def list_sessions(self, janela, identidades):
        self.listou_com = list(identidades)
        listadas = {i.lower() for i in identidades}
        return [{k: s.get(k) for k in ("session", "identity", "surface", "start", "end")} for s in self._todas
                if self.FILTERS_BY_USER == "nao" or (s.get("identity") or "").lower() in listadas]

    def fetch_conversation(self, sessao):
        self.buscadas.append(sessao)
        s = next(s for s in self._todas if s["session"] == sessao)
        return conversa(s["text"], s.get("inicio_no_cabecalho", s.get("start")))


def sessao(n, identidade, fim="2026-11-02T11:00:00Z", texto="Quero um resumo semanal."):
    return {"session": f"sessao-{n}", "identity": identidade, "surface": "code", "start": "2026-11-02T10:00:00Z",
            "end": fim, "text": texto}


CONFIG_NAO = {"sources": {"duble": {"admin_step": interface.ADMIN_STEP}}}


class SemRede(unittest.TestCase):
    def setUp(self):
        def recusa(*_a, **_k):
            raise AssertionError("o teste das fontes não usa rede")
        p = mock.patch.object(socket, "socket", recusa)
        p.start()
        self.addCleanup(p.stop)


class Adaptadores(SemRede):
    def test_todo_adaptador_declara_as_tres_constantes(self):
        pasta = PESSOAS / "sources"
        vistos = 0
        for p in sorted(pasta.glob("*.py")):
            if p.stem in ("__init__", "interface", "config", "probe"):  # fase 3: a montagem e a sonda
                continue
            classes = [n for n in ast.walk(ast.parse(p.read_bytes().decode("utf-8")))
                       if isinstance(n, ast.ClassDef) and n.name == "Adapter"]
            self.assertEqual(len(classes), 1, p.name)
            mod = importlib.import_module(f"sources.{p.stem}")
            interface.check_adapter(mod.Adapter)
            vistos += 1
        self.assertGreaterEqual(vistos, 3)

    def test_constante_fora_do_formato_recusa(self):
        for campo, valor in (("NAME", ""), ("NAME", "Com Espaço"), ("TYPE", "outro"), ("FILTERS_BY_USER", "")):
            d = Duble([])
            setattr(d, campo, valor)
            with self.subTest(campo=campo, valor=valor), self.assertRaises(interface.SourceRejected):
                interface.check_adapter(d)

    def test_reexporta_para_os_adaptadores_de_hoje(self):
        import sources as fontes
        self.assertIs(fontes.Source, interface.Source)
        self.assertIs(fontes.SourceRejected, interface.SourceRejected)
        self.assertTrue(issubclass(arquivo.Adapter, interface.Source))


class Listagem(SemRede):
    def test_arquivo_so_lista_as_identidades_da_lista(self):
        with tempfile.TemporaryDirectory() as d:
            pasta = Path(d)
            for nome, ident in (("a.jsonl", NO_CADASTRO), ("b.jsonl", FORA_DO_CADASTRO)):
                cab = {"schema": "conversation/1", "key": {"claude_session": nome[0], "surface": "code",
                                                         "window": {"start": "2026-11-02T10:00:00Z",
                                                                    "end": "2026-11-02T11:00:00Z"}}}
                (pasta / nome).write_bytes(json.dumps(cab).encode("utf-8") + b"\n")
            (pasta / "mapa.json").write_bytes(json.dumps({"a.jsonl": NO_CADASTRO, "b.jsonl": FORA_DO_CADASTRO}).encode("utf-8"))
            listadas = arquivo.Adapter(pasta).list_sessions(None, [NO_CADASTRO])
        self.assertEqual([s["identity"] for s in listadas], [NO_CADASTRO])

    def test_o_adaptador_recebe_so_as_identidades_do_cadastro_sem_pedido_de_apagar(self):
        d = Duble([sessao(1, NO_CADASTRO)])
        lig = ligacao(pessoa(NO_CADASTRO, [OUTRA_DA_A]), pessoa(FORA_DO_CADASTRO, apagar="2026-11-01"),
                      pessoa("pessoa-c@exemplo.invalid", desde="2026-12-01T00:00:00Z"))
        interface.collect(d, JANELA, lig, SAL, None, FECHADAS_ATE)
        self.assertEqual(sorted(d.listou_com), sorted([NO_CADASTRO, OUTRA_DA_A, "pessoa-c@exemplo.invalid"]))

    def test_sem_ninguem_no_cadastro_nada_e_listado(self):
        d = Duble([sessao(1, NO_CADASTRO)])
        conversas, resumo = interface.collect(d, JANELA, cadastro.IdentityLink([]), SAL, None, FECHADAS_ATE)
        self.assertEqual((conversas, d.listou_com, resumo["collected"]), ([], None, 0))


class FonteQueNaoFiltra(SemRede):
    def test_sem_o_passo_do_admin_nao_liga(self):
        d = Duble([sessao(1, NO_CADASTRO)], filtra="nao")
        for config in (None, {}, {"sources": {"duble": {}}},
                       {"sources": {"duble": {"admin_step": interface.ADMIN_STEP[:-1]}}},
                       {"sources": {"outra": {"admin_step": interface.ADMIN_STEP}}}):
            with self.subTest(config=config), self.assertRaises(interface.SourceRejected):
                interface.collect(d, JANELA, ligacao(), SAL, config, FECHADAS_ATE)
        self.assertIsNone(d.listou_com)

    def test_quem_esta_fora_do_cadastro_e_descartado_antes_de_tudo(self):
        d = Duble([sessao(1, NO_CADASTRO), sessao(2, FORA_DO_CADASTRO, texto=TEXTO_DE_B)], filtra="nao")
        pseudonimos, mascaradas = [], []
        pid, masc = contrato.person_id, mascara.mask_conversation
        with mock.patch.object(contrato, "person_id", lambda i, s: pseudonimos.append(i) or pid(i, s)), \
                mock.patch.object(mascara, "mask_conversation", lambda l, n=None: mascaradas.append(l) or masc(l, n)):
            conversas, resumo = interface.collect(d, JANELA, ligacao(), SAL, CONFIG_NAO, FECHADAS_ATE)
        self.assertEqual(d.buscadas, ["sessao-1"])
        self.assertEqual(pseudonimos, [NO_CADASTRO])
        self.assertNotIn(TEXTO_DE_B, json.dumps(mascaradas))
        self.assertEqual(len(conversas), 1)
        # nada de quem está fora do cadastro entra no resumo: nem contado
        self.assertEqual({k: v for k, v in resumo.items() if k != "rejected"},
                         {"listed": 1, "no_identity": 0, "open": 0, "mask_leftovers": 0, "collected": 1})
        self.assertNotIn(FORA_DO_CADASTRO, json.dumps([conversas, resumo]))

    def test_fonte_que_diz_filtrar_e_lista_fora_derruba_a_coleta(self):
        class Mentirosa(Duble):
            def list_sessions(self, janela, identidades):
                self.listou_com = list(identidades)
                return [{k: s.get(k) for k in ("session", "identity", "end")} for s in self._todas]

        d = Mentirosa([sessao(1, NO_CADASTRO), sessao(2, FORA_DO_CADASTRO)])
        with self.assertRaises(interface.SourceRejected) as erro:
            interface.collect(d, JANELA, ligacao(), SAL, None, FECHADAS_ATE)
        self.assertNotIn(FORA_DO_CADASTRO, str(erro.exception))
        self.assertEqual(d.buscadas, [])


class Coleta(SemRede):
    def test_a_conversa_sai_pseudonimizada_e_mascarada(self):
        d = Duble([sessao(1, OUTRA_DA_A, texto="Oi, aqui é a Quitéria Bastos, do financeiro.")])
        conversas, _ = interface.collect(d, JANELA, ligacao(), SAL, None, FECHADAS_ATE)
        c = conversas[0]
        # a outra identidade da mesma pessoa cai no mesmo pseudônimo
        self.assertEqual(c["person_id"], contrato.person_id(NO_CADASTRO, SAL))
        self.assertEqual(c["conversation_id"], contrato.conversation_id("sessao-1", SAL))
        self.assertEqual(c["session_end"], "2026-11-02T11:00:00Z")
        self.assertIn("mask", c["lines"][0])
        self.assertNotIn("Quitéria", json.dumps(c, ensure_ascii=False))

    def test_a_conversa_aberta_fica_fora_e_e_contada(self):
        d = Duble([sessao(1, NO_CADASTRO, fim="2026-11-10T08:00:00Z"), sessao(2, NO_CADASTRO, fim=None),
                   sessao(3, NO_CADASTRO)])
        conversas, resumo = interface.collect(d, JANELA, ligacao(), SAL, None, FECHADAS_ATE)
        self.assertEqual((len(conversas), resumo["open"]), (1, 2))
        self.assertEqual(d.buscadas, ["sessao-3"])

    def test_sem_identidade_fica_fora_e_e_contada_sem_valor(self):
        d = Duble([sessao(1, None), sessao(2, ""), sessao(3, NO_CADASTRO)], filtra="nao")
        conversas, resumo = interface.collect(d, JANELA, ligacao(), SAL, CONFIG_NAO, FECHADAS_ATE)
        self.assertEqual((len(conversas), resumo["no_identity"]), (1, 2))
        self.assertEqual(resumo["rejected"], [{"line": 1, "reason": "sem_identidade"},
                                               {"line": 2, "reason": "sem_identidade"}])
        self.assertNotIn("sessao-1", json.dumps(resumo))

    def test_a_sobra_da_mascara_tira_a_conversa(self):
        d = Duble([sessao(1, NO_CADASTRO, texto="o relatorioDaZuleide ficou pronto"), sessao(2, NO_CADASTRO)])
        conversas, resumo = interface.collect(d, JANELA, ligacao(), SAL, None, FECHADAS_ATE,
                                              forbidden={"names": ["Zuleide"]})
        self.assertEqual((len(conversas), resumo["mask_leftovers"]), (1, 1))
        self.assertEqual(conversas[0]["conversation_id"], contrato.conversation_id("sessao-2", SAL))

    def test_o_erro_do_adaptador_sobe_como_veio(self):
        class Quebrada(Duble):
            def fetch_conversation(self, sessao):
                raise TimeoutError("a ferramenta não respondeu")

        with self.assertRaises(TimeoutError):
            interface.collect(Quebrada([sessao(1, NO_CADASTRO)]), JANELA, ligacao(), SAL, None, FECHADAS_ATE)


# -------------------------------------------------------------------------------------------- a fonte telemetria

S = "3f1c0a52-9b7e-4d21-8c55-0e6a7b9d2f10"


def reg(n, evento, minuto, **atributos):
    return {"event": f"claude_code.{evento}", "at": f"2026-11-02T10:{minuto:02d}:00.250Z",
            "attributes": {"session.id": S, **atributos}, "ref": f"r{n}", "sequence": n}


class Monitor:
    """Um adaptador de monitoramento de mentira, com a listagem por usuário."""

    name = "monitor_de_mentira"

    def __init__(self):
        self.listou = []

    def list_user_sessions(self, identidade, inicio, fim):
        self.listou.append(identidade)
        if identidade != NO_CADASTRO:
            return []
        return [{"session": S, "identity": NO_CADASTRO, "surface": "code", "start": "2026-11-02T10:00:00Z",
                 "end": "2026-11-02T10:30:00Z"}]

    def fetch_records(self, sessao_claude, inicio, fim, superficie):
        return [reg(1, "user_prompt", 1, prompt="Quero um resumo semanal das vendas."),
                reg(2, "assistant_response", 2, response="Entendi.")]


class Telemetria(SemRede):
    def test_recusa_monitor_sem_listagem_por_usuario(self):
        class SoBusca:
            name = "so_busca"

            def fetch_records(self, *a):
                return []

        with self.assertRaises(interface.SourceRejected):
            telemetria.Adapter(SoBusca())

    def test_lista_uma_vez_por_identidade_e_monta_o_conversa_1(self):
        m = Monitor()
        conversas, resumo = interface.collect(telemetria.Adapter(m), JANELA, ligacao(), SAL, None, FECHADAS_ATE)
        self.assertEqual(sorted(m.listou), sorted([NO_CADASTRO, OUTRA_DA_A]))
        self.assertEqual(resumo["collected"], 1)
        linhas = conversas[0]["lines"]
        self.assertEqual(linhas[0]["schema"], "conversation/1")
        self.assertEqual([e["type"] for e in linhas[1:]], ["mensagem_pessoa", "mensagem_condutor"])

    def test_sem_janela_recusa(self):
        with self.assertRaises(interface.SourceRejected):
            telemetria.Adapter(Monitor()).list_sessions(None, [NO_CADASTRO])

    def test_busca_so_o_que_listou(self):
        with self.assertRaises(interface.SourceRejected):
            telemetria.Adapter(Monitor()).fetch_conversation(S)

    def test_f2_o_monitor_que_ignora_o_usuario_nao_atribui_a_sessao(self):
        """A sonda da 7a: o monitor ignora o usuário e devolve duas sessões sem dono, uma da pessoa e outra de quem
        está fora do cadastro. Nenhuma é buscada nem vai para o pseudônimo de quem pediu."""
        class Surdo(Monitor):
            def list_user_sessions(self, identidade, inicio, fim):
                self.listou.append(identidade)
                return [{"session": S, "surface": "code", "start": "2026-11-02T10:00:00Z",
                         "end": "2026-11-02T10:30:00Z"},
                        {"session": "9a8b7c6d-0000-4000-8000-000000000001", "surface": "code",
                         "start": "2026-11-02T10:00:00Z", "end": "2026-11-02T10:30:00Z"}]

            def fetch_records(self, *a):
                raise AssertionError("a sessão sem dono não é buscada")

        conversas, resumo = interface.collect(telemetria.Adapter(Surdo()), JANELA, ligacao(), SAL, None,
                                              FECHADAS_ATE)
        self.assertEqual((conversas, resumo["collected"]), ([], 0))
        # as duas listagens da pessoa trazem as mesmas duas sessões: cada uma conta uma vez (crítica da fase 7)
        self.assertEqual(resumo["no_identity"], 2)

    def test_f2_a_sessao_de_outro_dono_para_a_coleta_antes_da_busca(self):
        class Mistura(Monitor):
            def list_user_sessions(self, identidade, inicio, fim):
                return [{"session": S, "identity": FORA_DO_CADASTRO, "surface": "code",
                         "start": "2026-11-02T10:00:00Z", "end": "2026-11-02T10:30:00Z"}]

            def fetch_records(self, *a):
                raise AssertionError("nada é buscado")

        with self.assertRaises(interface.SourceRejected) as erro:
            interface.collect(telemetria.Adapter(Mistura()), JANELA, ligacao(), SAL, None, FECHADAS_ATE)
        self.assertNotIn(FORA_DO_CADASTRO, str(erro.exception))
        self.assertNotIn(NO_CADASTRO, str(erro.exception))


class DonoEInicioDaObservacao(SemRede):
    """F1 e F2 da 7a na 3a; o corte vem do `desde` do cadastro, quando a empresa o dá (sem aceite desde 2026-11-25)."""

    def test_sem_o_desde_nao_ha_corte(self):
        def s(n, inicio):
            return {"session": f"sessao-{n}", "identity": NO_CADASTRO, "surface": "code", "start": inicio,
                    "end": "2026-10-26T10:00:00Z", "text": "Quero um resumo semanal."}

        d = Duble([s(1, "2026-10-05T09:00:00Z"), s(2, "2026-10-25T09:00:00Z")])
        lig = cadastro.IdentityLink([pessoa(NO_CADASTRO)])
        janela = {"start": "2026-10-01T00:00:00Z", "end": "2026-11-01T00:00:00Z"}
        conversas, resumo = interface.collect(d, janela, lig, SAL, None, "2026-11-01T00:00:00Z")
        self.assertEqual(d.buscadas, ["sessao-1", "sessao-2"])
        self.assertEqual((len(conversas), resumo["rejected"]), (2, []))
        self.assertIsNone(lig.since(NO_CADASTRO))

    def test_f1_a_sessao_de_antes_do_inicio_fica_fora(self):
        """A sonda: início em 2026-10-20, janela de 2026-10-01 a 2026-11-01, sessões de 10-05 e de 10-25."""
        def s(n, inicio, fim):
            return {"session": f"sessao-{n}", "identity": NO_CADASTRO, "surface": "code", "start": inicio,
                    "end": fim, "text": "Quero um resumo semanal."}

        d = Duble([s(1, "2026-10-05T09:00:00Z", "2026-10-05T10:00:00Z"),
                   s(2, "2026-10-25T09:00:00Z", "2026-10-25T10:00:00Z"),
                   s(3, None, "2026-10-26T10:00:00Z"),   # F1-b: sem início, fica fora (o fim não diz o começo)
                   s(4, None, None),
                   s(5, "2026-10-20T00:30:00Z", "2026-10-20T01:00:00Z"),  # P6: no dia, antes da hora do início
                   s(6, "2026-10-20T19:59:59+05:00", "2026-10-20T21:00:00+05:00"),  # P11: 14h59 UTC; fora
                   s(7, "2026-10-20T13:00:00-03:00", "2026-10-20T14:00:00-03:00"),  # 16h UTC, depois; entra
                   s(8, "2026-10-20T15:00:00Z", "2026-10-20T15:30:00Z")])  # no instante do início, entra
        lig = cadastro.IdentityLink([pessoa(NO_CADASTRO, desde="2026-10-20T15:00:00Z")])
        janela = {"start": "2026-10-01T00:00:00Z", "end": "2026-11-01T00:00:00Z"}
        conversas, resumo = interface.collect(d, janela, lig, SAL, None, "2026-11-01T00:00:00Z")
        self.assertEqual(d.buscadas, ["sessao-2", "sessao-7", "sessao-8"])
        self.assertEqual((len(conversas), resumo["listed"], resumo["open"]), (3, 3, 0))
        # a sem início sai sem busca, contada como data ilegível; a de antes do início nem é contada
        self.assertEqual(resumo["rejected"], [{"line": 3, "reason": "data_ilegivel"},
                                               {"line": 4, "reason": "data_ilegivel"}])
        self.assertEqual(lig.since(NO_CADASTRO), "2026-10-20T15:00:00Z")
        self.assertIsNone(lig.since(FORA_DO_CADASTRO))

    def test_f1b_o_inicio_do_cabecalho_e_conferido_antes_da_mascara(self):
        """A P5 da 7a: a listagem diz um início depois do `desde`, e o cabeçalho buscado diz 05/10 (ou nada)."""
        def s(n, no_cabecalho):
            return {"session": f"sessao-{n}", "identity": NO_CADASTRO, "surface": "code",
                    "start": "2026-10-25T09:00:00Z", "end": "2026-10-25T10:00:00Z", "text": TEXTO_DE_B,
                    "inicio_no_cabecalho": no_cabecalho}

        d = Duble([s(1, "2026-10-05T09:00:00Z"), s(2, None), s(3, "não é data"), s(4, "2026-10-20T03:00:00+05:00"),
                   s(5, "2026-10-20")])  # o dia sozinho não é instante
        mascaradas = []
        masc = mascara.mask_conversation
        lig = cadastro.IdentityLink([pessoa(NO_CADASTRO, desde="2026-10-20T00:00:00Z")])
        with mock.patch.object(mascara, "mask_conversation", lambda l, n=None: mascaradas.append(l) or masc(l, n)):
            conversas, resumo = interface.collect(d, {"start": "2026-10-01T00:00:00Z", "end": "2026-11-01T00:00:00Z"},
                                                  lig, SAL, None, "2026-11-01T00:00:00Z")
        self.assertEqual((conversas, mascaradas), ([], []))
        self.assertEqual(resumo["rejected"], [{"line": 1, "reason": "antes_do_inicio"},
                                               {"line": 2, "reason": "data_ilegivel"},
                                               {"line": 3, "reason": "data_ilegivel"},
                                               {"line": 4, "reason": "antes_do_inicio"},
                                               {"line": 5, "reason": "data_ilegivel"}])
        self.assertNotIn(TEXTO_DE_B, json.dumps(resumo))
        import people_tables as tabelas_pessoas
        self.assertLessEqual({"antes_do_inicio", "data_ilegivel"}, set(tabelas_pessoas.REASONS))

    def test_a_fracao_de_segundo_de_qualquer_tamanho_se_le(self):
        """O `fromisoformat` do 3.9 só lê 3 ou 6 dígitos; a leitura própria aceita de 1 a 9 e não recusa por isso."""
        for texto, esperado in (("2026-10-25T09:00:00.25Z", "2026-10-25T09:00:00.250000+00:00"),
                                ("2026-10-25T09:00:00.12345Z", "2026-10-25T09:00:00.123450+00:00"),
                                ("2026-10-25T09:00:00.123456789+00:00", "2026-10-25T09:00:00.123456+00:00"),
                                ("2026-10-25T06:00:00.5-03:00", "2026-10-25T09:00:00.500000+00:00"),
                                ("2026-10-25T09:00Z", "2026-10-25T09:00:00+00:00")):
            with self.subTest(texto=texto):
                self.assertEqual(contrato.utc_instant(texto).isoformat(), esperado)
        for ruim in ("2026-10-25", "2026-10-25T09:00:00.Z", "2026-13-25T09:00:00Z", None, 5):
            self.assertIsNone(contrato.utc_instant(ruim), ruim)

        def s(n, inicio):
            return {"session": f"sessao-{n}", "identity": NO_CADASTRO, "surface": "code", "start": inicio,
                    "end": "2026-10-25T10:00:00Z", "text": "Quero um resumo."}

        d = Duble([s(1, "2026-10-25T09:00:00.25Z"), s(2, "2026-10-25T09:00:00.12345Z")])
        lig = cadastro.IdentityLink([pessoa(NO_CADASTRO, desde="2026-10-20T00:00:00.5Z")])
        conversas, resumo = interface.collect(d, {"start": "2026-10-01T00:00:00Z", "end": "2026-11-01T00:00:00Z"},
                                              lig, SAL, None, "2026-11-01T00:00:00Z")
        self.assertEqual((len(conversas), resumo["rejected"]), (2, []))

    def test_f2_o_dono_na_chave_email(self):
        """A P9 da 7a: o dono noutra chave do cabeçalho também é conferido."""
        class ComEmail(Duble):
            def fetch_conversation(self, sessao):
                self.buscadas.append(sessao)
                linhas = conversa("Quero um resumo.")
                linhas[0]["email"] = FORA_DO_CADASTRO
                return linhas

        conversas, resumo = interface.collect(ComEmail([sessao(1, NO_CADASTRO)]), JANELA, ligacao(), SAL, None,
                                              FECHADAS_ATE)
        self.assertEqual(conversas, [])
        self.assertEqual(resumo["rejected"], [{"line": 1, "reason": "identidade_diferente"}])

    def test_f2_o_cabecalho_com_outro_dono_tira_a_conversa_sem_mascarar(self):
        class ComDono(Duble):
            def fetch_conversation(self, sessao):
                self.buscadas.append(sessao)
                dono = {"sessao-1": FORA_DO_CADASTRO, "sessao-2": OUTRA_DA_A, "sessao-3": None}[sessao]
                linhas = conversa(TEXTO_DE_B if dono == FORA_DO_CADASTRO else "Quero um resumo.")
                linhas[0]["user"] = dono
                return linhas

        d = ComDono([sessao(1, NO_CADASTRO), sessao(2, NO_CADASTRO), sessao(3, NO_CADASTRO)])
        mascaradas = []
        masc = mascara.mask_conversation
        with mock.patch.object(mascara, "mask_conversation", lambda l, n=None: mascaradas.append(l) or masc(l, n)):
            conversas, resumo = interface.collect(d, JANELA, ligacao(), SAL, None, FECHADAS_ATE)
        # a sessão-1 diz outro dono; a sessão-3 diz a chave sem valor, e também não bate
        self.assertEqual([c["conversation_id"] for c in conversas], [contrato.conversation_id("sessao-2", SAL)])
        self.assertEqual(resumo["rejected"], [{"line": 1, "reason": "identidade_diferente"},
                                               {"line": 3, "reason": "identidade_diferente"}])
        self.assertNotIn(TEXTO_DE_B, json.dumps(mascaradas))
        self.assertNotIn(FORA_DO_CADASTRO, json.dumps([conversas, resumo]))
        import people_tables as tabelas_pessoas
        self.assertIn("identidade_diferente", tabelas_pessoas.REASONS)


if __name__ == "__main__":
    unittest.main()

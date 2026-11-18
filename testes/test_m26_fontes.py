"""M26, frente 3a: as fontes de conversas (`fontes/interface.py`, `fontes/telemetria.py`; arquitetura §2.2).

- todo adaptador da pasta declara `NOME`, `TIPO` e `FILTRA_POR_USUARIO`;
- `listar_sessoes` só devolve as identidades da lista;
- a fonte `nao` não liga sem o passo do admin, com a frase exata;
- o texto de quem não aceitou é descartado antes do pseudônimo, da busca e da máscara (dublês que anotam as chamadas);
- a fonte `sim` que lista fora da lista derruba a coleta; a conversa aberta e a sobra da máscara ficam fora;
- a telemetria recusa o monitor sem a listagem por usuário e monta o `conversa/1` com um dublê;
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
PESSOAS = RAIZ / "plataforma" / "pessoas"
sys.path.insert(0, str(PESSOAS))

import cadastro  # noqa: E402
import contrato  # noqa: E402
import mascara  # noqa: E402
from fontes import interface  # noqa: E402
from fontes import arquivo, telemetria  # noqa: E402

SAL = b"sal-de-teste-das-fontes"
EM = "2026-11-10"
FECHADAS_ATE = "2026-11-10T00:00:00Z"
JANELA = {"inicio": "2026-11-01T00:00:00Z", "fim": "2026-11-09T23:59:59Z"}
ACEITOU = "pessoa-a@exemplo.invalid"
OUTRA_DA_A = "conta-a-noutra-fonte"
NAO_ACEITOU = "pessoa-b@exemplo.invalid"
TEXTO_DE_B = "texto-que-so-a-pessoa-b-escreveu"


def aceite(identidade, outras=(), estado="ativo", em="2026-10-01", revogado_em=None, apagar=False):
    return {"identidade": identidade, "outras": list(outras), "time_id": None, "versao_termo": "1", "estado": estado,
            "em": em, "revogado_em": revogado_em, "apagar": apagar}


def ligacao(*aceites) -> cadastro.Ligacao:
    return cadastro.Ligacao(list(aceites) or [aceite(ACEITOU, [OUTRA_DA_A])], EM)


def conversa(texto: str) -> list[dict]:
    return [{"esquema": "conversa/1", "avisos": []},
            {"id": "E0001", "tipo": "mensagem_pessoa", "em": "2026-11-02T10:00:00Z", "texto": texto}]


class Duble(interface.Fonte):
    """Uma fonte de mentira: guarda as sessões de todos e anota cada chamada."""

    NOME = "duble"
    TIPO = "conversa_pronta"

    def __init__(self, sessoes, filtra="sim"):
        self.FILTRA_POR_USUARIO = filtra
        self._todas = sessoes  # [{sessao, identidade, fim, texto}]
        self.listou_com, self.buscadas = None, []

    def listar_sessoes(self, janela, identidades):
        self.listou_com = list(identidades)
        aceitas = {i.lower() for i in identidades}
        return [{k: s.get(k) for k in ("sessao", "identidade", "superficie", "inicio", "fim")} for s in self._todas
                if self.FILTRA_POR_USUARIO == "nao" or (s.get("identidade") or "").lower() in aceitas]

    def buscar_conversa(self, sessao):
        self.buscadas.append(sessao)
        return conversa(next(s["texto"] for s in self._todas if s["sessao"] == sessao))


def sessao(n, identidade, fim="2026-11-02T11:00:00Z", texto="Quero um resumo semanal."):
    return {"sessao": f"sessao-{n}", "identidade": identidade, "superficie": "code", "inicio": "2026-11-02T10:00:00Z",
            "fim": fim, "texto": texto}


CONFIG_NAO = {"fontes": {"duble": {"passo_do_admin": interface.PASSO_DO_ADMIN}}}


class SemRede(unittest.TestCase):
    def setUp(self):
        def recusa(*_a, **_k):
            raise AssertionError("o teste das fontes não usa rede")
        p = mock.patch.object(socket, "socket", recusa)
        p.start()
        self.addCleanup(p.stop)


class Adaptadores(SemRede):
    def test_todo_adaptador_declara_as_tres_constantes(self):
        pasta = PESSOAS / "fontes"
        vistos = 0
        for p in sorted(pasta.glob("*.py")):
            if p.stem in ("__init__", "interface"):
                continue
            classes = [n for n in ast.walk(ast.parse(p.read_bytes().decode("utf-8")))
                       if isinstance(n, ast.ClassDef) and n.name == "Adaptador"]
            self.assertEqual(len(classes), 1, p.name)
            mod = importlib.import_module(f"fontes.{p.stem}")
            interface.conferir_adaptador(mod.Adaptador)
            vistos += 1
        self.assertGreaterEqual(vistos, 3)

    def test_constante_fora_do_formato_recusa(self):
        for campo, valor in (("NOME", ""), ("NOME", "Com Espaço"), ("TIPO", "outro"), ("FILTRA_POR_USUARIO", "")):
            d = Duble([])
            setattr(d, campo, valor)
            with self.subTest(campo=campo, valor=valor), self.assertRaises(interface.FonteRecusada):
                interface.conferir_adaptador(d)

    def test_reexporta_para_os_adaptadores_de_hoje(self):
        import fontes
        self.assertIs(fontes.Fonte, interface.Fonte)
        self.assertIs(fontes.FonteRecusada, interface.FonteRecusada)
        self.assertTrue(issubclass(arquivo.Adaptador, interface.Fonte))


class Listagem(SemRede):
    def test_arquivo_so_lista_as_identidades_da_lista(self):
        with tempfile.TemporaryDirectory() as d:
            pasta = Path(d)
            for nome, ident in (("a.jsonl", ACEITOU), ("b.jsonl", NAO_ACEITOU)):
                cab = {"esquema": "conversa/1", "chave": {"sessao_claude": nome[0], "superficie": "code",
                                                         "janela": {"inicio": "2026-11-02T10:00:00Z",
                                                                    "fim": "2026-11-02T11:00:00Z"}}}
                (pasta / nome).write_bytes(json.dumps(cab).encode("utf-8") + b"\n")
            (pasta / "mapa.json").write_bytes(json.dumps({"a.jsonl": ACEITOU, "b.jsonl": NAO_ACEITOU}).encode("utf-8"))
            listadas = arquivo.Adaptador(pasta).listar_sessoes(None, [ACEITOU])
        self.assertEqual([s["identidade"] for s in listadas], [ACEITOU])

    def test_o_adaptador_recebe_so_as_identidades_vigentes(self):
        d = Duble([sessao(1, ACEITOU)])
        lig = ligacao(aceite(ACEITOU, [OUTRA_DA_A]), aceite(NAO_ACEITOU, estado="revogado", revogado_em="2026-11-01"),
                      aceite("pessoa-c@exemplo.invalid", em="2026-12-01"))
        interface.coletar(d, JANELA, lig, SAL, None, FECHADAS_ATE)
        self.assertEqual(sorted(d.listou_com), sorted([ACEITOU, OUTRA_DA_A]))

    def test_sem_ninguem_com_aceite_nada_e_listado(self):
        d = Duble([sessao(1, ACEITOU)])
        conversas, resumo = interface.coletar(d, JANELA, cadastro.Ligacao([], EM), SAL, None, FECHADAS_ATE)
        self.assertEqual((conversas, d.listou_com, resumo["coletadas"]), ([], None, 0))


class FonteQueNaoFiltra(SemRede):
    def test_sem_o_passo_do_admin_nao_liga(self):
        d = Duble([sessao(1, ACEITOU)], filtra="nao")
        for config in (None, {}, {"fontes": {"duble": {}}},
                       {"fontes": {"duble": {"passo_do_admin": interface.PASSO_DO_ADMIN[:-1]}}},
                       {"fontes": {"outra": {"passo_do_admin": interface.PASSO_DO_ADMIN}}}):
            with self.subTest(config=config), self.assertRaises(interface.FonteRecusada):
                interface.coletar(d, JANELA, ligacao(), SAL, config, FECHADAS_ATE)
        self.assertIsNone(d.listou_com)

    def test_quem_nao_aceitou_e_descartado_antes_de_tudo(self):
        d = Duble([sessao(1, ACEITOU), sessao(2, NAO_ACEITOU, texto=TEXTO_DE_B)], filtra="nao")
        pseudonimos, mascaradas = [], []
        pid, masc = contrato.pessoa_id, mascara.mascarar_conversa
        with mock.patch.object(contrato, "pessoa_id", lambda i, s: pseudonimos.append(i) or pid(i, s)), \
                mock.patch.object(mascara, "mascarar_conversa", lambda l, n=None: mascaradas.append(l) or masc(l, n)):
            conversas, resumo = interface.coletar(d, JANELA, ligacao(), SAL, CONFIG_NAO, FECHADAS_ATE)
        self.assertEqual(d.buscadas, ["sessao-1"])
        self.assertEqual(pseudonimos, [ACEITOU])
        self.assertNotIn(TEXTO_DE_B, json.dumps(mascaradas))
        self.assertEqual(len(conversas), 1)
        # nada de quem não aceitou entra no resumo: nem contado
        self.assertEqual({k: v for k, v in resumo.items() if k != "recusadas"},
                         {"listadas": 1, "sem_identidade": 0, "abertas": 0, "sobras_da_mascara": 0, "coletadas": 1})
        self.assertNotIn(NAO_ACEITOU, json.dumps([conversas, resumo]))

    def test_fonte_que_diz_filtrar_e_lista_fora_derruba_a_coleta(self):
        class Mentirosa(Duble):
            def listar_sessoes(self, janela, identidades):
                self.listou_com = list(identidades)
                return [{k: s.get(k) for k in ("sessao", "identidade", "fim")} for s in self._todas]

        d = Mentirosa([sessao(1, ACEITOU), sessao(2, NAO_ACEITOU)])
        with self.assertRaises(interface.FonteRecusada) as erro:
            interface.coletar(d, JANELA, ligacao(), SAL, None, FECHADAS_ATE)
        self.assertNotIn(NAO_ACEITOU, str(erro.exception))
        self.assertEqual(d.buscadas, [])


class Coleta(SemRede):
    def test_a_conversa_sai_pseudonimizada_e_mascarada(self):
        d = Duble([sessao(1, OUTRA_DA_A, texto="Oi, aqui é a Quitéria Bastos, do financeiro.")])
        conversas, _ = interface.coletar(d, JANELA, ligacao(), SAL, None, FECHADAS_ATE)
        c = conversas[0]
        # a outra identidade da mesma pessoa cai no mesmo pseudônimo
        self.assertEqual(c["pessoa_id"], contrato.pessoa_id(ACEITOU, SAL))
        self.assertEqual(c["conversa_id"], contrato.conversa_id("sessao-1", SAL))
        self.assertEqual(c["sessao_fim"], "2026-11-02T11:00:00Z")
        self.assertIn("mascara", c["linhas"][0])
        self.assertNotIn("Quitéria", json.dumps(c, ensure_ascii=False))

    def test_a_conversa_aberta_fica_fora_e_e_contada(self):
        d = Duble([sessao(1, ACEITOU, fim="2026-11-10T08:00:00Z"), sessao(2, ACEITOU, fim=None),
                   sessao(3, ACEITOU)])
        conversas, resumo = interface.coletar(d, JANELA, ligacao(), SAL, None, FECHADAS_ATE)
        self.assertEqual((len(conversas), resumo["abertas"]), (1, 2))
        self.assertEqual(d.buscadas, ["sessao-3"])

    def test_sem_identidade_fica_fora_e_e_contada_sem_valor(self):
        d = Duble([sessao(1, None), sessao(2, ""), sessao(3, ACEITOU)], filtra="nao")
        conversas, resumo = interface.coletar(d, JANELA, ligacao(), SAL, CONFIG_NAO, FECHADAS_ATE)
        self.assertEqual((len(conversas), resumo["sem_identidade"]), (1, 2))
        self.assertEqual(resumo["recusadas"], [{"linha": 1, "motivo": "sem_identidade"},
                                               {"linha": 2, "motivo": "sem_identidade"}])
        self.assertNotIn("sessao-1", json.dumps(resumo))

    def test_a_sobra_da_mascara_tira_a_conversa(self):
        d = Duble([sessao(1, ACEITOU, texto="o relatorioDaZuleide ficou pronto"), sessao(2, ACEITOU)])
        conversas, resumo = interface.coletar(d, JANELA, ligacao(), SAL, None, FECHADAS_ATE,
                                              proibidos={"nomes": ["Zuleide"]})
        self.assertEqual((len(conversas), resumo["sobras_da_mascara"]), (1, 1))
        self.assertEqual(conversas[0]["conversa_id"], contrato.conversa_id("sessao-2", SAL))

    def test_o_erro_do_adaptador_sobe_como_veio(self):
        class Quebrada(Duble):
            def buscar_conversa(self, sessao):
                raise TimeoutError("a ferramenta não respondeu")

        with self.assertRaises(TimeoutError):
            interface.coletar(Quebrada([sessao(1, ACEITOU)]), JANELA, ligacao(), SAL, None, FECHADAS_ATE)


# -------------------------------------------------------------------------------------------- a fonte telemetria

S = "3f1c0a52-9b7e-4d21-8c55-0e6a7b9d2f10"


def reg(n, evento, minuto, **atributos):
    return {"evento": f"claude_code.{evento}", "em": f"2026-11-02T10:{minuto:02d}:00.250Z",
            "atributos": {"session.id": S, **atributos}, "ref": f"r{n}", "sequencia": n}


class Monitor:
    """Um adaptador de monitoramento de mentira, com a listagem por usuário."""

    nome = "monitor_de_mentira"

    def __init__(self):
        self.listou = []

    def listar_sessoes_do_usuario(self, identidade, inicio, fim):
        self.listou.append(identidade)
        if identidade != ACEITOU:
            return []
        return [{"sessao": S, "superficie": "code", "inicio": "2026-11-02T10:00:00Z", "fim": "2026-11-02T10:30:00Z"}]

    def buscar_registros(self, sessao_claude, inicio, fim, superficie):
        return [reg(1, "user_prompt", 1, prompt="Quero um resumo semanal das vendas."),
                reg(2, "assistant_response", 2, response="Entendi.")]


class Telemetria(SemRede):
    def test_recusa_monitor_sem_listagem_por_usuario(self):
        class SoBusca:
            nome = "so_busca"

            def buscar_registros(self, *a):
                return []

        with self.assertRaises(interface.FonteRecusada):
            telemetria.Adaptador(SoBusca())

    def test_lista_uma_vez_por_identidade_e_monta_o_conversa_1(self):
        m = Monitor()
        conversas, resumo = interface.coletar(telemetria.Adaptador(m), JANELA, ligacao(), SAL, None, FECHADAS_ATE)
        self.assertEqual(sorted(m.listou), sorted([ACEITOU, OUTRA_DA_A]))
        self.assertEqual(resumo["coletadas"], 1)
        linhas = conversas[0]["linhas"]
        self.assertEqual(linhas[0]["esquema"], "conversa/1")
        self.assertEqual([e["tipo"] for e in linhas[1:]], ["mensagem_pessoa", "mensagem_condutor"])

    def test_sem_janela_recusa(self):
        with self.assertRaises(interface.FonteRecusada):
            telemetria.Adaptador(Monitor()).listar_sessoes(None, [ACEITOU])

    def test_busca_so_o_que_listou(self):
        with self.assertRaises(interface.FonteRecusada):
            telemetria.Adaptador(Monitor()).buscar_conversa(S)


if __name__ == "__main__":
    unittest.main()

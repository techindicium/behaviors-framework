"""F3 do juiz novo (D55): o núcleo agnóstico do módulo de conexão com monitoramento (`plataforma/monitoramento/`).

Os registros entram por uma fonte de mentira (sem rede); o adaptador de exemplo, com o servidor dublê, está em
`test_monitoramento_adaptador.py`. O formato de saída é o `conversa/1` da F1 (`ferramentas/juiz_medidor/FORMATO.md`,
branch `juiz-medidor`, commit ddc416d).
"""

from __future__ import annotations

import ast
import importlib.util
import json
import re
import sys
import unittest
from datetime import datetime, timezone

from apoio import PLUGIN, RAIZ

PLATAFORMA = RAIZ / "plataforma"
MODULO = PLATAFORMA / "monitoramento"
sys.path.insert(0, str(PLATAFORMA))
from monitoramento import interface, telemetria  # noqa: E402
from monitoramento.interface import RespostaForaDoFormato, buscar_conversa, para_jsonl  # noqa: E402

S = "3f1c0a52-9b7e-4d21-8c55-0e6a7b9d2f10"
INI, FIM = "2026-11-20T13:00:00Z", "2026-11-20T15:00:00Z"
SUB = "agente-sub-01"
# Os tipos do `conversa/1` (FORMATO.md da F1): os do diário da V1 e os novos.
TIPOS_CONVERSA = {"mensagem_pessoa", "mensagem_condutor", "ferramenta", "ferramenta_falhou", "skill", "agente_inicio",
                  "agente_fim", "pensamento", "widget_pergunta", "ferramenta_resultado", "notificacao"}
COMUNS = ("id", "tipo", "em", "agente", "agent_id", "mostrado", "fonte")
# Nomes de ferramentas de monitoramento que só podem aparecer nos adaptadores e nos exemplos (D4).
FERRAMENTAS = re.compile(r"langfuse|mlflow|phoenix|arize|langsmith|datadog|honeycomb|grafana|splunk|new ?relic|"
                         r"databricks|openinference", re.I)


def reg(n: int, evento: str, minuto: int, **atributos) -> dict:
    return {"evento": f"claude_code.{evento}", "em": f"2026-11-20T14:{minuto:02d}:00.250Z",
            "atributos": {"session.id": S, "service.name": "claude-code", **atributos}, "ref": f"r{n}",
            "sequencia": n}


def ferramenta(n, minuto, nome, entrada=None, saida=None, campo="tool_input", **extra):
    """Um `tool_result` como a telemetria o manda: a entrada em `tool_input` (ou `tool_parameters`, com os detalhes
    ligados) e a saída só no span, no atributo `output` (m5 da crítica)."""
    a = {"tool_name": nome, "success": "true", "tool_use_id": f"tu{n}", **extra}
    if entrada is not None:
        a[campo] = json.dumps(entrada)
    if saida is not None:
        a["output"] = saida
    return reg(n, "tool_result", minuto, **a)


def falas(*pares):
    """Pares (pessoa, condutor) com texto, nos minutos 30 em diante, para os testes de nível."""
    regs = []
    for j, (p, c) in enumerate(pares):
        regs += [reg(100 + 2 * j, "user_prompt", 30 + 2 * j, prompt=p),
                 reg(101 + 2 * j, "assistant_response", 31 + 2 * j, response=c)]
    return regs


WIDGET_ENTRADA = {"questions": [{"question": "Confirma a spec?", "header": "Spec", "multiSelect": False,
                                 "options": [{"label": "Sim", "description": "segue"},
                                             {"label": "Não", "description": "volta"}]}],
                  "answers": {"Confirma a spec?": "Sim"}}

# A conversa com o que a telemetria do Code de fato manda: `response` só com texto (sem pensamento), a skill em
# `tool_parameters.skill_name`, a saída da ferramenta no `output` do span.
CONVERSA = [
    reg(1, "user_prompt", 1, prompt="Quero um resumo semanal das vendas."),
    reg(2, "assistant_response", 2, response="Entendi. Aqui está o que vou fazer: ..."),
    ferramenta(3, 3, "Read", {"file_path": "spec.md"}, "conteúdo da spec"),
    ferramenta(4, 4, "AskUserQuestion", WIDGET_ENTRADA),
    ferramenta(5, 5, "Skill", {"skill_name": "bep:sabatina"}, campo="tool_parameters"),
    reg(6, "tool_decision", 6, tool_name="Agent", decision="accept", tool_use_id="tu8"),
    ferramenta(7, 7, "Grep", {"pattern": "venda", "path": "dados"}, "3 achados", agent_id=SUB,
               parent_agent_id="principal"),
    reg(9, "subagent_completed", 8, agent_id=SUB, agent_type="bep:leitor", total_tool_uses="1"),
    ferramenta(8, 8, "Agent", {"subagent_type": "bep:leitor", "description": "ler", "prompt": "Leia\nos dados"},
               "Achei 3 linhas."),
    reg(10, "assistant_response", 9, response="Pronto: o resumo está acima."),
    reg(11, "api_request", 9, model="x"),
]


class FonteDeMentira(interface.Fonte):
    nome = "mentira"

    def __init__(self, registros):
        self.registros = registros
        self.pedidos = []

    def buscar_registros(self, sessao_claude, inicio, fim, superficie):
        self.pedidos.append((sessao_claude, inicio, fim, superficie))
        return self.registros


def buscar(registros, superficie="code", inicio=INI, fim=FIM):
    return buscar_conversa(FonteDeMentira(registros), S, inicio, fim, superficie)


class SessaoAchada(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = buscar(CONVERSA)
        cls.ev = cls.r["eventos"]

    def tipos(self):
        return [e["tipo"] for e in self.ev]

    def test_a_ordem_e_os_tipos_do_formato(self):
        self.assertEqual(self.tipos(), [
            "mensagem_pessoa", "mensagem_condutor", "ferramenta", "ferramenta_resultado",
            "widget_pergunta", "mensagem_pessoa", "skill", "ferramenta", "agente_inicio", "ferramenta",
            "ferramenta_resultado", "agente_fim", "mensagem_condutor"])
        self.assertLessEqual(set(self.tipos()), TIPOS_CONVERSA)
        self.assertEqual([e["id"] for e in self.ev], [f"E{n:04d}" for n in range(1, len(self.ev) + 1)])

    def test_todo_evento_tem_os_campos_comuns_e_a_fonte(self):
        for e in self.ev:
            for c in COMUNS:
                self.assertIn(c, e, (e["id"], c))
            self.assertEqual(set(e["fonte"]), {"linha", "uuid"})
            self.assertRegex(e["fonte"]["uuid"], r"^r\d+$", "todo evento sai de um registro")
            self.assertRegex(e["em"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

    def test_a_telemetria_nao_traz_pensamento_e_o_modulo_nao_o_inventa(self):
        self.assertNotIn("pensamento", self.tipos())

    def test_o_pensamento_so_sai_se_a_fonte_o_trouxer_e_nunca_e_fala(self):
        # Fonte hipotética que guarda blocos da API de mensagens (um gateway, por exemplo); a telemetria não manda.
        blocos = json.dumps([{"type": "thinking", "thinking": "Vou mostrar o resumo antes de perguntar."},
                             {"type": "text", "text": "Aqui está o resumo."}])
        r = buscar([reg(1, "user_prompt", 1, prompt="oi"), reg(2, "assistant_response", 2, response=blocos)])
        p = [e for e in r["eventos"] if e["tipo"] == "pensamento"]
        self.assertEqual(len(p), 1)
        self.assertIs(p[0]["mostrado"], False)
        self.assertEqual([e["texto"] for e in r["eventos"] if e["tipo"] == "mensagem_condutor"], ["Aqui está o resumo."])

    def test_mostrado_so_no_que_a_pessoa_viu(self):
        vistos = {(e["tipo"], e["agent_id"]) for e in self.ev if e["mostrado"]}
        self.assertEqual(vistos, {("mensagem_pessoa", None), ("mensagem_condutor", None), ("widget_pergunta", None)})

    def test_o_widget_e_a_resposta_ligados(self):
        w = next(e for e in self.ev if e["tipo"] == "widget_pergunta")
        self.assertEqual(w["perguntas"], [{"pergunta": "Confirma a spec?", "cabecalho": "Spec", "multipla": False,
                                           "opcoes": [{"rotulo": "Sim", "descricao": "segue"},
                                                      {"rotulo": "Não", "descricao": "volta"}]}])
        resp = next(e for e in self.ev if e.get("via") == "widget")
        self.assertEqual(resp["widget"], w["id"])
        self.assertEqual(resp["texto"], "Confirma a spec? = Sim")
        self.assertEqual(resp["perguntas"][0]["outro"], False)

    def test_resumo_no_padrao_do_hook_da_v1(self):
        fer = {e["ferramenta"]: e for e in self.ev if e["tipo"] == "ferramenta"}
        self.assertEqual(fer["Read"]["resumo"], "arquivo: spec.md")
        self.assertEqual(fer["Grep"]["resumo"], "padrão: venda em dados")
        self.assertEqual(fer["Agent"]["resumo"], "subagent_type: bep:leitor; descricao: ler; prompt: Leia os dados")
        s = next(e for e in self.ev if e["tipo"] == "skill")
        self.assertEqual((s["nome"], s["resumo"]), ("bep:sabatina", "skill: bep:sabatina"))

    def test_subagente_ligado_e_os_eventos_dele_entre_inicio_e_fim(self):
        tipos = self.tipos()
        i, f = tipos.index("agente_inicio"), tipos.index("agente_fim")
        dentro = self.ev[i + 1:f]
        self.assertTrue(dentro and all(e["agent_id"] == SUB and e["agente"] == "bep:leitor" for e in dentro))
        self.assertEqual(self.ev[i]["agent_id"], SUB)
        self.assertEqual(self.ev[f]["resumo"], "Achei 3 linhas.")
        self.assertEqual(self.ev[i]["pedido_tool_use_id"], "tu8")
        self.assertEqual(self.r["cabecalho"]["subagentes"], [
            {"agent_id": SUB, "agente": "bep:leitor", "pedido_tool_use_id": "tu8", "transcricao": True}])

    def test_fim_do_turno_na_ultima_fala_antes_da_pessoa(self):
        conds = [e for e in self.ev if e["tipo"] == "mensagem_condutor"]
        self.assertEqual([c["fim_do_turno"] for c in conds], [True, True])

    def test_cabecalho_com_a_chave_da_d53(self):
        c = self.r["cabecalho"]
        self.assertEqual((c["esquema"], c["tipo"]), ("conversa/1", "cabecalho"))
        self.assertEqual(c["chave"], {"sessao_claude": S, "superficie": "code",
                                      "janela": {"inicio": "2026-11-20T14:01:00Z", "fim": "2026-11-20T14:09:00Z"},
                                      "nivel_fonte": "N3", "versao_juiz": None, "versao_catalogo": None})
        self.assertEqual(c["origem"], {"leitor": "monitoramento:mentira", "arquivo": None, "versao_leitor": "3"})
        self.assertEqual(c["faltou"], [], "o faltou vai dentro do cabeçalho (FORMATO, 0f08615)")
        self.assertIn("a nota da pessoa no widget não é lida desta fonte: `nota: null` quer dizer não lida",
                      c["avisos"])
        self.assertEqual(self.r["nivel"], "N3")
        self.assertEqual(self.r["faltou"], [])
        self.assertIn("registros deixados de fora: api_request (1)", c["avisos"])

    def test_para_jsonl_cabecalho_na_linha_1_lf_e_utf8(self):
        b = para_jsonl(self.r)
        self.assertNotIn(b"\r", b)
        linhas = b.decode("utf-8").split("\n")
        self.assertEqual(linhas[-1], "")
        self.assertEqual(json.loads(linhas[0])["tipo"], "cabecalho")
        self.assertEqual([json.loads(x) for x in linhas[1:-1]], self.ev)


class OQueFalta(unittest.TestCase):
    def test_sessao_sem_conteudo_e_n1_e_nao_inventa_fala(self):
        r = buscar([reg(1, "user_prompt", 1, prompt_length="40"), reg(2, "assistant_response", 2),
                    ferramenta(3, 3, "Read")])
        self.assertEqual(r["nivel"], "N1")
        self.assertEqual([e["tipo"] for e in r["eventos"]], ["ferramenta"])
        self.assertIsNone(r["eventos"][0]["entrada"])
        codigos = [f["codigo"] for f in r["faltou"]]
        self.assertEqual(codigos[0], "sem_conteudo")
        self.assertIn("sem_entrada_de_ferramenta", codigos)
        self.assertIn("sem_resultado_de_ferramenta", codigos)
        self.assertEqual(r["cabecalho"]["faltou"][0]["quantos"], 2)
        self.assertEqual(r["cabecalho"]["faltou"][0]["de"], 2)

    def test_sem_subagentes_e_n2(self):
        regs = [reg(1, "user_prompt", 1, prompt="oi"), reg(2, "assistant_response", 2, response="olá"),
                ferramenta(3, 3, "Agent", {"subagent_type": "bep:executor", "prompt": "faça"}, "feito")]
        r = buscar(regs)
        self.assertEqual(r["nivel"], "N2")
        self.assertIn("sem_subagentes", [f["codigo"] for f in r["faltou"]])
        ini = next(e for e in r["eventos"] if e["tipo"] == "agente_inicio")
        self.assertIsNone(ini["agent_id"], "sem a estrutura na fonte, não liga o pedido a agente nenhum")
        self.assertEqual(r["cabecalho"]["subagentes"][0]["transcricao"], False)

    def test_tipo_de_agente_generico_nao_liga(self):
        regs = [reg(1, "user_prompt", 1, prompt="oi"), reg(2, "assistant_response", 2, response="olá"),
                ferramenta(3, 3, "Read", {"file_path": "a"}, "x", agent_id=SUB, parent_agent_id="p"),
                reg(4, "subagent_completed", 4, agent_id=SUB, agent_type="custom"),
                ferramenta(5, 4, "Agent", {"subagent_type": "bep:leitor", "prompt": "leia"}, "ok")]
        r = buscar(regs)
        self.assertEqual(r["nivel"], "N2")
        self.assertIn("nome_generico", [f["codigo"] for f in r["faltou"]])

    def test_resposta_do_widget_ausente(self):
        entrada = {k: v for k, v in WIDGET_ENTRADA.items() if k != "answers"}
        r = buscar([reg(1, "user_prompt", 1, prompt="oi"), reg(2, "assistant_response", 2, response="olá"),
                    ferramenta(3, 3, "AskUserQuestion", entrada)])
        # como o extrator da F1: o widget fica, e a falta da resposta vira `ferramenta_falhou` com o mesmo id
        self.assertEqual([e["tipo"] for e in r["eventos"]][-2:], ["widget_pergunta", "ferramenta_falhou"])
        self.assertEqual(r["eventos"][-1]["tool_use_id"], r["eventos"][-2]["tool_use_id"])
        self.assertIn("resposta_do_widget_ausente", [f["codigo"] for f in r["faltou"]])

    def test_resposta_do_widget_pelo_texto_da_saida(self):
        entrada = {k: v for k, v in WIDGET_ENTRADA.items() if k != "answers"}
        r = buscar([ferramenta(3, 3, "AskUserQuestion", entrada,
                               'User has answered your questions: "Confirma a spec?"="Outra coisa".')])
        resp = r["eventos"][-1]
        self.assertEqual((resp["tipo"], resp["via"], resp["perguntas"][0]["outro"]), ("mensagem_pessoa", "widget", True))

    def test_janela_vazia(self):
        fonte = FonteDeMentira([])
        r = buscar_conversa(fonte, S, INI, FIM, "cowork")
        self.assertEqual(fonte.pedidos[0][1:], (datetime(2026, 11, 20, 13, tzinfo=timezone.utc),
                                                datetime(2026, 11, 20, 15, tzinfo=timezone.utc), "cowork"))
        self.assertIsNone(r["nivel"])
        self.assertEqual(r["eventos"], [])
        self.assertEqual([f["codigo"] for f in r["faltou"]], ["nada_na_janela"])
        self.assertEqual(r["cabecalho"]["chave"]["janela"], {"inicio": None, "fim": None})
        with self.assertRaises(ValueError):
            para_jsonl(r)

    def test_registro_fora_da_janela_fica_de_fora(self):
        fora = dict(reg(1, "user_prompt", 1, prompt="antes"), em="2026-11-20T12:59:59Z")
        r = buscar([fora, reg(2, "user_prompt", 2, prompt="dentro")])
        self.assertEqual([e["texto"] for e in r["eventos"]], ["dentro"])
        self.assertEqual(r["registros"]["fora_da_janela"], 1)

    def test_ferramenta_que_falhou(self):
        r = buscar([dict(ferramenta(1, 1, "Bash", {"command": "ls"}), atributos={
            "session.id": S, "tool_name": "Bash", "success": "false", "error": "negado",
            "tool_input": json.dumps({"command": "ls"})})])
        e = r["eventos"][0]
        self.assertEqual((e["tipo"], e["resumo"], e["texto"]), ("ferramenta_falhou", "ls", "negado"))

    def test_mcp_generico_resolvido_pelos_detalhes(self):
        r = buscar([ferramenta(1, 1, "mcp_tool", {"q": 1}, "ok", mcp_server_name="board", mcp_tool_name="listar")])
        self.assertEqual(r["eventos"][0]["ferramenta"], "mcp__board__listar")
        r = buscar([ferramenta(1, 1, "mcp_tool", {"q": 1}, "ok")])
        self.assertIn("nome_generico", [f["codigo"] for f in r["faltou"]])

    def test_permissao_recusada_vai_aos_avisos(self):
        r = buscar([reg(1, "tool_decision", 1, tool_name="Write", decision="reject")])
        self.assertTrue(any(a.startswith("permissão recusada: Write") for a in r["cabecalho"]["avisos"]))


class FalhaAlto(unittest.TestCase):
    def test_registro_fora_do_contrato(self):
        for ruim in ([{"evento": "x"}], [dict(reg(1, "user_prompt", 1), em="ontem")],
                     [dict(reg(1, "user_prompt", 1), em="2026-11-20T14:00:00")], [dict(reg(1, "user_prompt", 1),
                                                                                       atributos=[])],
                     [dict(reg(1, "user_prompt", 1), evento="")], [dict(reg(1, "user_prompt", 1), sequencia="1")],
                     "não é lista", [ferramenta(1, 1, "Read") | {"atributos": {"session.id": S}}]):
            with self.subTest(ruim=str(ruim)[:60]):
                with self.assertRaises(RespostaForaDoFormato):
                    buscar(ruim)

    def test_registro_de_outra_sessao(self):
        with self.assertRaises(RespostaForaDoFormato):
            buscar([reg(1, "user_prompt", 1, prompt="oi") | {"atributos": {"session.id": "outra"}}])

    def test_superficie_pedida_diferente_da_dos_registros_e_aviso(self):
        # m4: o nome do serviço no Cowork é NÃO CONFIRMADO; vale a pedida, com aviso, em vez de recusar.
        r = buscar([reg(1, "user_prompt", 1, prompt="oi")], superficie="cowork")
        self.assertEqual(r["cabecalho"]["chave"]["superficie"], "cowork")
        self.assertTrue(any("sugere code" in a for a in r["cabecalho"]["avisos"]))

    def test_superficie_dos_registros_quando_nao_pedida(self):
        self.assertEqual(buscar([reg(1, "user_prompt", 1, prompt="oi")], superficie=None)["cabecalho"]["chave"][
            "superficie"], "code")
        sem = buscar([reg(1, "user_prompt", 1, prompt="oi") | {"atributos": {"prompt": "oi", "session.id": S}}],
                     superficie=None)
        self.assertIn("superficie_desconhecida", [f["codigo"] for f in sem["faltou"]])
        with self.assertRaises(ValueError):
            para_jsonl(sem)

    def test_pedido_invalido(self):
        for kw in ({"inicio": "2026-11-20T14:00:00"}, {"fim": "2026-11-20T12:00:00Z"}, {"superficie": "web"}):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                buscar([], **kw)
        for sessao in ("", "a b", "x" * 200, None):
            with self.subTest(sessao=sessao), self.assertRaises(ValueError):
                buscar_conversa(FonteDeMentira([]), sessao, INI, FIM)

    def test_hora_iso_no_python_39(self):
        self.assertEqual(interface.hora_iso(interface.ler_hora("2026-11-20T11:00:00.123456789-03:00")),
                         "2026-11-20T14:00:00Z")
        self.assertEqual(interface.hora_iso(interface.ler_hora("2026-11-20T14:00:00Z")), "2026-11-20T14:00:00Z")


def codigos(r) -> list:
    return [f["codigo"] for f in r["faltou"]]


def detalhe(r, codigo) -> str:
    return next(f["detalhe"] for f in r["faltou"] if f["codigo"] == codigo)


class Ciclo1Redacao(unittest.TestCase):
    """I1 da crítica (F3-critica.md): a marca de redação nunca vira fala."""

    def test_so_a_marca_e_sem_conteudo_n1(self):
        r = buscar([reg(1, "user_prompt", 1, prompt="<REDACTED>"), reg(2, "assistant_response", 2,
                                                                         response="<REDACTED>")])
        self.assertEqual(r["eventos"], [])
        self.assertEqual(r["nivel"], "N1")
        self.assertEqual(codigos(r)[0], "sem_conteudo")
        self.assertIn("conteudo_redigido", codigos(r))

    def test_variantes_da_marca(self):
        for marca in ("<REDACTED>", " <redacted> ", "[REDACTED]", "REDACTED"):
            with self.subTest(marca=marca):
                r = buscar(falas(("oi", "olá")) + [reg(9, "assistant_response", 50, response=marca)])
                self.assertNotIn(marca, [e.get("texto") for e in r["eventos"]])
                self.assertEqual(r["nivel"], "N1")
                item = next(f for f in r["faltou"] if f["codigo"] == "conteudo_redigido")
                self.assertEqual((item["quantos"], item["de"]), (1, 3))
                self.assertNotIn("respostas_sem_texto", codigos(r), "a fala ocultada conta uma vez, como ocultada")

    def test_marca_na_resposta_do_widget_e_na_saida(self):
        entrada = dict(WIDGET_ENTRADA, answers={"Confirma a spec?": "<REDACTED>"})
        r = buscar(falas(("oi", "olá")) + [ferramenta(9, 50, "AskUserQuestion", entrada),
                                           ferramenta(10, 51, "Read", {"file_path": "a"}, "<REDACTED>")])
        self.assertFalse([e for e in r["eventos"] if e.get("via") == "widget"])
        self.assertFalse([e for e in r["eventos"] if e["tipo"] == "ferramenta_resultado"])
        self.assertEqual(r["nivel"], "N1")
        self.assertIn("conteudo_redigido", codigos(r))
        self.assertIn("sem_resultado_de_ferramenta", codigos(r), "saída ocultada é saída que falta, só conta")


class Ciclo1Subagente(unittest.TestCase):
    """I2, I7 e m2 da crítica."""

    def test_agent_id_sem_pai_nao_e_fala_do_condutor(self):
        r = buscar(falas(("oi", "olá")) + [reg(9, "assistant_response", 50, response="texto do SUBAGENTE",
                                                agent_id="A")])
        e = next(x for x in r["eventos"] if x.get("texto") == "texto do SUBAGENTE")
        self.assertEqual((e["agent_id"], e["mostrado"]), ("A", False))
        self.assertNotEqual(e["agente"], "condutor")
        self.assertIn("agente_sem_pai", codigos(r))
        self.assertIn("NÃO CONFIRMADO", detalhe(r, "agente_sem_pai"))
        self.assertEqual(r["nivel"], "N2", "subagente sem pedido ligado impede o N3")

    def test_pedido_ao_subagente_e_notificacao_nunca_fala_da_pessoa(self):
        r = buscar(falas(("oi", "olá")) + [reg(9, "user_prompt", 50, prompt="pedido do condutor", agent_id="A",
                                                parent_agent_id="p")])
        e = next(x for x in r["eventos"] if x.get("texto") == "pedido do condutor")
        self.assertEqual((e["tipo"], e["mostrado"], e["agent_id"]), ("notificacao", False, "A"))
        self.assertNotIn("entrada_de_subagente", codigos(r))

    def test_pedido_ao_subagente_sem_texto_so_conta(self):
        r = buscar(falas(("oi", "olá")) + [reg(9, "user_prompt", 50, agent_id="A", parent_agent_id="p")])
        self.assertIn("entrada_de_subagente", codigos(r))
        self.assertNotIn("notificacao", [e["tipo"] for e in r["eventos"]])

    def test_dois_do_mesmo_tipo_em_paralelo_nao_se_ligam_nem_se_trocam(self):
        # A começa antes e termina depois de B; os dois são bep:executor.
        regs = falas(("oi", "olá")) + [
            ferramenta(1, 1, "Read", {"file_path": "a"}, "x", agent_id="A", parent_agent_id="p"),
            ferramenta(2, 2, "Read", {"file_path": "b"}, "y", agent_id="B", parent_agent_id="p"),
            reg(3, "subagent_completed", 3, agent_id="B", agent_type="bep:executor"),
            ferramenta(4, 3, "Agent", {"subagent_type": "bep:executor", "prompt": "faça B"}, "RETORNO DO B"),
            reg(5, "subagent_completed", 4, agent_id="A", agent_type="bep:executor"),
            ferramenta(6, 4, "Agent", {"subagent_type": "bep:executor", "prompt": "faça A"}, "RETORNO DO A")]
        r = buscar(regs)
        self.assertEqual(r["nivel"], "N2")
        self.assertIn("subagentes_ambiguos", codigos(r))
        self.assertEqual([s["transcricao"] for s in r["cabecalho"]["subagentes"]], [False, False])
        fins = [e for e in r["eventos"] if e["tipo"] == "agente_fim"]
        self.assertEqual([(f["agent_id"], f["resumo"], f["pedido_tool_use_id"]) for f in fins],
                         [(None, "RETORNO DO B", "tu4"), (None, "RETORNO DO A", "tu6")])

    def test_um_de_cada_tipo_liga(self):
        regs = falas(("oi", "olá")) + [
            ferramenta(1, 1, "Read", {"file_path": "a"}, "x", agent_id="A", parent_agent_id="p"),
            reg(2, "subagent_completed", 2, agent_id="A", agent_type="bep:executor"),
            ferramenta(3, 2, "Agent", {"subagent_type": "bep:executor", "prompt": "faça"}, "feito")]
        r = buscar(regs)
        self.assertEqual(r["nivel"], "N3")
        self.assertEqual(r["cabecalho"]["subagentes"][0]["agent_id"], "A")

    def test_subagente_sem_retorno_nao_e_n3(self):
        regs = falas(("oi", "olá")) + [
            ferramenta(1, 1, "Read", {"file_path": "a"}, "x", agent_id="A", parent_agent_id="p"),
            reg(2, "subagent_completed", 2, agent_id="A", agent_type="bep:executor"),
            ferramenta(3, 2, "Agent", {"subagent_type": "bep:executor", "prompt": "faça"})]
        r = buscar(regs)
        self.assertEqual(r["nivel"], "N2")
        self.assertIn("subagente_sem_pedido_ou_retorno", codigos(r))


class Ciclo1Nivel(unittest.TestCase):
    """I3 da crítica: o nível é o mínimo garantido (todas, não uma)."""

    def test_conteudo_parcial_e_n1_com_a_contagem(self):
        regs = falas(("oi", "olá"))
        regs += [reg(200 + j, "assistant_response", 2) for j in range(9)]
        regs += [reg(300 + j, "user_prompt", 3, prompt_length="9") for j in range(4)]
        regs += [ferramenta(400, 4, "Write"), ferramenta(401, 5, "AskUserQuestion", {"questions": []})]
        r = buscar(regs)
        self.assertEqual(r["nivel"], "N1")
        self.assertEqual(detalhe(r, "respostas_sem_texto"), "9 de 10 respostas do condutor sem texto")
        self.assertEqual(detalhe(r, "falas_da_pessoa_sem_texto"), "4 de 5 falas da pessoa sem texto")
        self.assertIn("widget_sem_perguntas", codigos(r))

    def test_ferramenta_sem_entrada_ou_saida_nao_derruba_o_n2(self):
        r = buscar(falas(("oi", "olá")) + [ferramenta(9, 50, "Write")])
        self.assertEqual(r["nivel"], "N3")
        self.assertEqual(detalhe(r, "sem_entrada_de_ferramenta"), "1 de 1 chamadas sem a entrada")
        self.assertIn("sem_resultado_de_ferramenta", codigos(r))

    def test_sem_falas_de_um_lado_e_n1(self):
        r = buscar([reg(1, "user_prompt", 1, prompt="oi")])
        self.assertEqual(r["nivel"], "N1")
        self.assertIn("sem_respostas_do_condutor", codigos(r))


class Ciclo1Sessao(unittest.TestCase):
    """I5 da crítica: cada registro precisa de uma confirmação positiva da sessão."""

    def sem_sessao(self, r):
        r = dict(r)
        r["atributos"] = {k: v for k, v in r["atributos"].items() if k != "session.id"}
        return r

    def test_so_registros_sem_sessao_falha_alto(self):
        with self.assertRaises(RespostaForaDoFormato):
            buscar([self.sem_sessao(x) for x in falas(("de OUTRA conversa", "também"))])

    def test_registro_sem_sessao_fica_de_fora_e_conta(self):
        r = buscar(falas(("oi", "olá")) + [self.sem_sessao(reg(9, "user_prompt", 50, prompt="de OUTRA conversa"))])
        self.assertNotIn("de OUTRA conversa", [e.get("texto") for e in r["eventos"]])
        self.assertIn("registros_sem_sessao", codigos(r))
        self.assertEqual(r["registros"]["sem_sessao"], 1)

    def test_a_sessao_dada_pela_ferramenta_confirma(self):
        r = buscar([dict(self.sem_sessao(x), sessao=S) for x in falas(("oi", "olá"))])
        self.assertEqual(r["nivel"], "N3")

    def test_registro_e_ferramenta_discordam(self):
        r = buscar(falas(("oi", "olá")) + [dict(reg(9, "user_prompt", 50, prompt="x"), sessao="outra")])
        self.assertNotIn("x", [e.get("texto") for e in r["eventos"]])
        self.assertIn("registros_de_outra_sessao", codigos(r))


class Ciclo1Menores(unittest.TestCase):
    """m1, m3 e m6 da crítica."""

    def test_falhas_como_o_formato_diz(self):
        # FORMATO (0f08615): um evento só, `ferramenta_falhou`; a skill com "Skill" e "skill: <nome>"; o Agent sem
        # agente_inicio nem agente_fim; a única exceção é o widget, que fica e ganha o `ferramenta_falhou`.
        casos = (("Skill", {"skill_name": "bep:x"}, [("ferramenta_falhou", False, "Skill", "skill: bep:x")]),
                 ("Agent", {"subagent_type": "bep:leitor", "prompt": "p"},
                  [("ferramenta_falhou", False, "Agent", "subagent_type: bep:leitor; descricao: ; prompt: p")]),
                 ("AskUserQuestion", WIDGET_ENTRADA, [("widget_pergunta", True, None, None),
                                                      ("ferramenta_falhou", False, "AskUserQuestion",
                                                       "widget sem resposta")]))
        for nome, entrada, esperado in casos:
            with self.subTest(nome=nome):
                r = buscar(falas(("oi", "olá")) + [ferramenta(9, 50, nome, entrada, success="false", error="erro")])
                extra = [e for e in r["eventos"] if e["fonte"]["uuid"] == "r9"]
                self.assertEqual([(e["tipo"], e["mostrado"], e.get("ferramenta"), e.get("resumo")) for e in extra],
                                 esperado)
                self.assertEqual(len({e["tool_use_id"] for e in extra}), 1)
                self.assertEqual(r["nivel"], "N3", "recusar o widget é ato da pessoa, não falta da fonte")

    def test_fala_que_e_json_nao_some(self):
        for texto in ('["a", "b"]', '{"ok": true}'):
            with self.subTest(texto=texto):
                r = buscar([reg(1, "user_prompt", 1, prompt="oi"), reg(2, "assistant_response", 2, response=texto)])
                self.assertEqual([e["texto"] for e in r["eventos"] if e["tipo"] == "mensagem_condutor"], [texto])


# A tabela "Lista fechada dos códigos de `faltou`" do FORMATO.md da F1 (0f08615), copiada: código -> efeito.
TABELA_FORMATO = {
    "sem_conteudo": "N1", "falas_da_pessoa_sem_texto": "N1", "respostas_sem_texto": "N1", "conteudo_redigido": "N1",
    "resposta_do_widget_ausente": "N1", "widget_sem_perguntas": "N1", "sem_falas_da_pessoa": "N1",
    "sem_respostas_do_condutor": "N1",
    "sem_subagentes": "N2", "subagentes_ambiguos": "N2", "subagentes_sem_pedido": "N2",
    "subagente_sem_pedido_ou_retorno": "N2", "agente_sem_pai": "N2",
    "fala_cortada": "conta", "sem_entrada_de_ferramenta": "conta", "entrada_ilegivel": "conta",
    "sem_resultado_de_ferramenta": "conta", "nome_generico": "conta", "conteudo_cortado": "conta",
    "entrada_de_subagente": "conta", "registros_sem_sessao": "conta", "registros_de_outra_sessao": "conta",
    "superficie_desconhecida": "conta"}
FORMATO_NA_JUNCAO = RAIZ / "ferramentas" / "juiz_medidor" / "FORMATO.md"


def tabela_do_codigo() -> dict:
    return {**{c: "N1" for c in telemetria.FALTAS_DE_FALA}, **{c: "N2" for c in telemetria.FALTAS_DE_SUBAGENTE},
            **{c: "conta" for c in telemetria.FALTAS_QUE_SO_CONTAM}}


def tabela_do_formato(texto: str) -> dict:
    efeito = {"derruba para N1": "N1", "derruba para N2": "N2", "só conta": "conta"}
    linhas = re.findall(r"^\| `([a-z_]+)` \|.*\| ([^|]+?) \|\s*$", texto, re.M)
    return {c: efeito.get(e.strip(), e.strip()) for c, e in linhas if e.strip() in efeito}


class Ciclo2Formato(unittest.TestCase):
    """O alinhamento ao FORMATO.md final da F1 (0f08615): `faltou` no cabeçalho, códigos da lista fechada, fala
    cortada."""

    def test_a_tabela_do_codigo_e_a_do_formato(self):
        self.assertEqual(tabela_do_codigo(), TABELA_FORMATO)
        self.assertEqual(len(telemetria.CODIGOS), len(set(telemetria.CODIGOS)))

    def test_a_tabela_do_arquivo_quando_ele_esta_na_arvore(self):
        # Na `juiz-novo`, o FORMATO.md da F1 e este módulo estão juntos: a tabela do arquivo prende o código. Nesta
        # branch o arquivo não existe, e vale a cópia acima.
        if FORMATO_NA_JUNCAO.is_file():
            self.assertEqual(tabela_do_formato(FORMATO_NA_JUNCAO.read_text(encoding="utf-8")), tabela_do_codigo())
        self.assertEqual(tabela_do_formato("| `x_y` | quando | derruba para N2 |\n"), {"x_y": "N2"})

    def test_faltou_dentro_do_cabecalho_com_quantos_e_de(self):
        regs = falas(("oi", "olá")) + [reg(9, "user_prompt", 50, prompt_length="3"), ferramenta(10, 51, "Write")]
        r = buscar(regs)
        self.assertIs(r["faltou"], r["cabecalho"]["faltou"])
        for f in r["faltou"]:
            self.assertEqual(set(f), {"codigo", "quantos", "de", "detalhe"})
            self.assertIn(f["codigo"], telemetria.CODIGOS)
            self.assertGreaterEqual(f["quantos"], 1)
        item = next(f for f in r["faltou"] if f["codigo"] == "falas_da_pessoa_sem_texto")
        self.assertEqual((item["quantos"], item["de"]), (1, 2))
        self.assertEqual(r["nivel"], telemetria.nivel_pelas_faltas(r["faltou"]))
        linha1 = json.loads(para_jsonl(r).split(b"\n")[0])
        self.assertEqual(linha1["faltou"], r["faltou"])

    def test_fala_cortada_leva_cortado_e_nao_derruba(self):
        regs = [reg(1, "user_prompt", 1, prompt="começo da fala...", prompt_truncated="true"),
                reg(2, "assistant_response", 2, response="resposta inteira"),
                reg(3, "user_prompt", 3, prompt="outra fala inteira"),
                reg(4, "assistant_response", 4, response="cortada no fim", **{"response.truncated": True})]
        r = buscar(regs)
        cortes = {e["texto"]: e.get("cortado") for e in r["eventos"]}
        self.assertEqual(cortes, {"começo da fala...": True, "resposta inteira": None, "outra fala inteira": None,
                                  "cortada no fim": True})
        item = next(f for f in r["faltou"] if f["codigo"] == "fala_cortada")
        self.assertEqual((item["quantos"], item["de"]), (2, 4))
        self.assertEqual(r["nivel"], "N3", "o corte só conta")

    def test_ferramenta_cortada_e_conteudo_cortado(self):
        r = buscar(falas(("oi", "olá")) + [ferramenta(9, 50, "Read", {"file_path": "a"}, "x", tool_input_truncated=True)])
        self.assertIn("conteudo_cortado", codigos(r))
        self.assertEqual(r["nivel"], "N3")

    def test_sem_eventos_nao_e_conversa(self):
        r = buscar([reg(1, "tool_decision", 1, tool_name="Read", decision="accept")])
        self.assertEqual(r["eventos"], [])
        with self.assertRaises(ValueError):
            para_jsonl(r)


class Lugar(unittest.TestCase):
    def fontes(self):
        return sorted(MODULO.rglob("*.py"))

    def test_nenhum_nome_de_ferramenta_fora_dos_adaptadores(self):
        fora = [p.relative_to(RAIZ).as_posix() for p in self.fontes()
                if not (p.parent.name == "adaptadores" and p.name != "__init__.py")
                and FERRAMENTAS.search(p.read_text(encoding="utf-8"))]
        self.assertEqual(fora, [])
        self.assertTrue((MODULO / "adaptadores" / "langfuse.py").is_file(), "o adaptador de exemplo existe")

    def test_so_biblioteca_padrao(self):
        permitidos = {"__future__", "argparse", "base64", "datetime", "importlib", "json", "os", "re", "sys", "urllib",
                      "pathlib", "monitoramento"}
        for p in self.fontes():
            for no in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
                nomes = [a.name for a in no.names] if isinstance(no, ast.Import) else \
                    [no.module] if isinstance(no, ast.ImportFrom) and no.level == 0 else []
                for n in nomes:
                    self.assertIn(n.split(".")[0], permitidos, f"{p.name}: {n}")

    def test_nao_le_arquivo_nem_escreve_log(self):
        for p in self.fontes():
            texto = p.read_text(encoding="utf-8")
            codigo = re.sub(r'"""[\s\S]*?"""', "", texto)
            for proibido in (r"(?<![.\w])open\(",r"read_text", r"read_bytes", r"write_text", r"write_bytes", r"\blogging\b",
                             r"\bprint\(", r"dotenv", r"\.env\b", r"\bgetpass\b"):
                self.assertNotRegex(codigo, proibido, f"{p.name}: {proibido}")

    def test_fora_do_plugin_e_do_pacote(self):
        self.assertFalse(list(PLUGIN.rglob("monitoramento*")))
        texto = (RAIZ / "ferramentas" / "pacote_fatia.py").read_text(encoding="utf-8")
        self.assertNotIn("monitoramento", texto)
        # M26, 2b1 (D-P1; crítica da aa, ponto 4): fora do plugin, o pacote só leva os LEIA-ME e, da Plataforma, só as
        # peças da D-P1 do módulo de pessoas, pela lista fechada, com o caminho resolvido (um "../" a mais não passa)
        spec = importlib.util.spec_from_file_location("pacote_fatia", RAIZ / "ferramentas" / "pacote_fatia.py")
        pf = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pf)
        modulo = (PLATAFORMA / "pessoas").resolve()
        permitidas = {modulo / n for n in ("catalogo.py", "contrato.py", "nivel_observado.py", "juiz_pessoas.py",
                                           "juiz-pessoas.md", "catalogo/CATALOGO.md",
                                           # 0.12.1 (F3 do e2e): o catalogo.py carrega os títulos dos behaviors do
                                           # catálogo em inglês quando roda; sem eles, o juiz de pessoas não roda
                                           "catalogo/titulos_en.json")}
        permitidas |= {p.resolve() for p in (modulo / "catalogo").glob("*/BEHAVIOR.md")}
        # D116: só na 15, as vizinhas da descoberta no fecho (a máscara da sessão e as instruções dos dois cegos)
        so_na_15 = {modulo / n for n in ("mascara.py", "primeiros_nomes.py", "agentes/observador.md",
                                         "agentes/cetico.md")}
        leia_me = re.compile(r"leia-me-fatia-\d+\.md")
        for fatia, lista in pf.ENTRA.items():
            for destino, o in lista.items():
                caminho = (PLUGIN / o).resolve()
                if caminho.is_relative_to(PLUGIN.resolve()):
                    continue
                if caminho.parent == (RAIZ / "ferramentas").resolve() and leia_me.fullmatch(caminho.name):
                    continue
                self.assertIn(caminho, permitidas | (so_na_15 if fatia == 15 else set()), (fatia, destino, o))

    def test_atributos_num_lugar_so(self):
        self.assertEqual(set(telemetria.ATRIBUTOS["sessao"]), {"session.id"})


if __name__ == "__main__":
    unittest.main()

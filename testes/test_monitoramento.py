"""F3 do juiz novo (D55): o núcleo agnóstico do módulo de conexão com monitoramento (`plataforma/monitoramento/`).

Os registros entram por uma fonte de mentira (sem rede); o adaptador de exemplo, com o servidor dublê, está em
`test_monitoramento_adaptador.py`. O formato de saída é o `conversa/1` da F1 (`ferramentas/juiz_medidor/FORMATO.md`,
branch `juiz-medidor`, commit ddc416d).
"""

from __future__ import annotations

import ast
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


def ferramenta(n, minuto, nome, entrada=None, saida=None, **extra):
    a = {"tool_name": nome, "success": "true", "tool_use_id": f"tu{n}", **extra}
    if entrada is not None:
        a["tool_input"] = json.dumps(entrada)
    if saida is not None:
        a["tool_output"] = saida
    return reg(n, "tool_result", minuto, **a)


WIDGET_ENTRADA = {"questions": [{"question": "Confirma a spec?", "header": "Spec", "multiSelect": False,
                                 "options": [{"label": "Sim", "description": "segue"},
                                             {"label": "Não", "description": "volta"}]}],
                  "answers": {"Confirma a spec?": "Sim"}}

CONVERSA = [
    reg(1, "user_prompt", 1, prompt="Quero um resumo semanal das vendas."),
    reg(2, "assistant_response", 2, response=json.dumps([
        {"type": "thinking", "thinking": "Vou mostrar o resumo antes de perguntar."},
        {"type": "text", "text": "Entendi. Aqui está o que vou fazer: ..."}])),
    ferramenta(3, 3, "Read", {"file_path": "spec.md"}, "conteúdo da spec"),
    ferramenta(4, 4, "AskUserQuestion", WIDGET_ENTRADA),
    ferramenta(5, 5, "Skill", {"skill": "bep:sabatina"}),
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
            "mensagem_pessoa", "pensamento", "mensagem_condutor", "ferramenta", "ferramenta_resultado",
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

    def test_o_pensamento_nunca_e_fala(self):
        p = [e for e in self.ev if e["tipo"] == "pensamento"]
        self.assertEqual(len(p), 1)
        self.assertIs(p[0]["mostrado"], False)
        falas = " ".join(e.get("texto", "") for e in self.ev if e["tipo"] == "mensagem_condutor")
        self.assertNotIn("Vou mostrar o resumo", falas)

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
        self.assertEqual(c["origem"], {"leitor": "monitoramento:mentira", "arquivo": None, "versao_leitor": "1"})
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
        self.assertTrue(any(a.startswith("sem_conteudo: ") for a in r["cabecalho"]["avisos"]))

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
        self.assertEqual([e["tipo"] for e in r["eventos"]][-1], "widget_pergunta")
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

    def test_superficie_pedida_diferente_da_dos_registros(self):
        with self.assertRaises(RespostaForaDoFormato):
            buscar([reg(1, "user_prompt", 1, prompt="oi")], superficie="cowork")

    def test_superficie_dos_registros_quando_nao_pedida(self):
        self.assertEqual(buscar([reg(1, "user_prompt", 1, prompt="oi")], superficie=None)["cabecalho"]["chave"][
            "superficie"], "code")
        sem = buscar([reg(1, "user_prompt", 1, prompt="oi") | {"atributos": {"prompt": "oi"}}], superficie=None)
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
            for proibido in (r"\bopen\(", r"read_text", r"read_bytes", r"write_text", r"write_bytes", r"\blogging\b",
                             r"\bprint\(", r"dotenv", r"\.env\b", r"\bgetpass\b"):
                self.assertNotRegex(codigo, proibido, f"{p.name}: {proibido}")

    def test_fora_do_plugin_e_do_pacote(self):
        self.assertFalse(list(PLUGIN.rglob("monitoramento*")))
        self.assertNotIn("plataforma", (RAIZ / "ferramentas" / "pacote_fatia.py").read_text(encoding="utf-8"))

    def test_atributos_num_lugar_so(self):
        self.assertEqual(set(telemetria.ATRIBUTOS["sessao"]), {"session.id"})


if __name__ == "__main__":
    unittest.main()

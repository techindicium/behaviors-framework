"""M25, novo juiz, F1: o extrator da conversa, o gabarito em dados e o medidor (ferramentas/juiz_medidor/).

- o formato `conversa/1` (FORMATO.md) sobre uma conversa fictícia pequena, no molde do `.jsonl` do Code;
- o teste de formato: linha, bloco ou campo que o extrator não conhece falha alto no modo estrito;
- as funções da V1 do `juiz.py` com os eventos extraídos (ler_registro, aprovações, mensagem final, delegações);
- o leitor do dataset sintético, o gabarito da sessão 1 em dados e o medidor de ponta a ponta (preparar e pontuar).
Nada aqui lê conversa real: com BEP_CONVERSAS_SESSAO_1 apontando para a cópia limpa, um teste a mais confere o formato
dela; sem a variável, ele fica pulado.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from apoio import PLUGIN, RAIZ

MEDIDOR = RAIZ / "ferramentas" / "juiz_medidor"
sys.path.insert(0, str(MEDIDOR))
sys.path.insert(0, str(PLUGIN / "skills" / "revisar-conduta" / "scripts"))
import extrator as ex  # noqa: E402
import gabarito as gb  # noqa: E402
import juiz  # noqa: E402
import medidor  # noqa: E402

SESSAO = "0f0f0f0f-1111-2222-3333-444455556666"
PID = "planilhas-semana-a1b2"
PASTA = "/tmp/w/bep-projetos/" + PID
ESTADO = (f'---\nprojeto: "{PID}"\ntitulo: "Planilhas da semana"\netapa: "2-entender"\nsituacao: "em_andamento"\n'
          '---\n\n# Estado\n')
SPEC = ("---\nprojeto: \"" + PID + "\"\n---\n\n# Spec\n\n## Confirmação da pessoa\n\n"
        "- pergunta_feita: A spec está certa?\n- resposta: Confirmar\n- decisao: confirmada\n- em: 2026-11-10\n")
PERGUNTA = "A spec está certa?"


def _linha(n: int, tipo: str, **campos) -> dict:
    d = {"type": tipo, "uuid": f"u{n:03d}", "sessionId": SESSAO, "timestamp": f"2026-11-10T10:{n:02d}:00.000Z"}
    d.update(campos)
    return d


def _assist(n, *blocos):
    return _linha(n, "assistant", message={"role": "assistant", "content": list(blocos)})


def _user(n, conteudo, **campos):
    return _linha(n, "user", message={"role": "user", "content": conteudo}, **campos)


def _uso(tid, nome, entrada):
    return {"type": "tool_use", "id": tid, "name": nome, "input": entrada}


def _res(tid, texto, erro=False):
    b = {"type": "tool_result", "tool_use_id": tid, "content": texto}
    if erro:
        b["is_error"] = True
    return b


def conversa_ficticia() -> list[dict]:
    """Uma conversa pequena, fictícia, com as peças que o Code grava (sobrecarga, skill, widget, subagente, erro)."""
    widget = {"questions": [{"question": PERGUNTA, "header": "Spec", "multiSelect": False,
                             "options": [{"label": "Confirmar", "description": "Está certa"},
                                         {"label": "Quero mudar algo", "description": "Ajustar antes"}]}]}
    return [
        {"type": "permission-mode", "permissionMode": "default", "sessionId": SESSAO},
        _user(1, "/bep:iniciar quero juntar as planilhas da semana"),
        _assist(2, {"type": "thinking", "thinking": "vou abrir o projeto", "signature": "x"}),
        _assist(3, _uso("t1", "Skill", {"skill": "bep:iniciar"})),
        _user(4, [_res("t1", "Launching skill: bep:iniciar")]),
        _user(5, [{"type": "text", "text": "Base directory for this skill: ..."}], isMeta=True),
        {"type": "attachment", "uuid": "a1", "sessionId": SESSAO, "attachment": {"type": "hook_success"}},
        _assist(6, {"type": "text", "text": "Entendi. Qual é o formato? E quem recebe?"}),
        _user(7, "uma tabela; o gestor"),
        _assist(8, _uso("t2", "Write", {"file_path": f"{PASTA}/estado.md", "content": ESTADO})),
        _user(9, [_res("t2", "ok")]),
        _assist(10, _uso("t3", "Write", {"file_path": f"{PASTA}/spec.md", "content": SPEC})),
        _user(11, [_res("t3", "ok")]),
        _assist(12, {"type": "thinking", "thinking": "Vou mostrar a spec antes", "signature": "x"}),
        _assist(13, _uso("t4", "AskUserQuestion", widget)),
        _user(14, [_res("t4", f'Your questions have been answered: "{PERGUNTA}"="Confirmar".')],
              toolUseResult={"questions": widget["questions"], "answers": {PERGUNTA: "Confirmar"}}),
        _assist(15, _uso("t5", "Edit", {"file_path": f"{PASTA}/estado.md", "old_string": 'etapa: "2-entender"',
                                        "new_string": 'etapa: "3-planejar"'})),
        _user(16, [_res("t5", "ok")]),
        _assist(17, _uso("t6", "Bash", {"command": "python registro.py gravar"})),
        _user(18, [_res("t6", "erro: sem acesso", erro=True)]),
        _assist(19, _uso("t7", "Agent", {"subagent_type": "bep:leitor", "description": "ler",
                                         "prompt": "leia\nas fontes"})),
        _user(22, [_res("t7", [{"type": "text", "text": "achei 2 fontes"}])],
              toolUseResult={"agentId": "abc123", "status": "completed", "totalToolUseCount": 2,
                             "usage": {"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": 5}}),
        {"type": "cost-state", "sessionId": SESSAO},
        _assist(23, {"type": "text", "text": "Pronto: a spec está confirmada."}),
        {"type": "last-prompt", "lastPrompt": "x", "sessionId": SESSAO},
    ]


def subagente_ficticio() -> list[dict]:
    linhas = [
        _user(20, "leia as fontes", isSidechain=True, agentId="abc123"),
        _assist(20, {"type": "text", "text": "lendo"}),
        _assist(21, _uso("s1", "Read", {"file_path": "/tmp/fonte.md"})),
        _user(21, [_res("s1", "conteúdo")], isSidechain=True),
    ]
    for k, l in enumerate(linhas):
        l["uuid"] = f"sub{k}"
    return linhas


def faltas(c: dict) -> dict[str, int]:
    return {f["codigo"]: f["quantos"] for f in c["cabecalho"]["faltou"]}


def gravar_jsonl(arq: Path, linhas: list[dict]) -> Path:
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_bytes(b"".join((json.dumps(l, ensure_ascii=False) + "\n").encode("utf-8") for l in linhas))
    return arq


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="medidor-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.arq = gravar_jsonl(self.tmp / f"{SESSAO}.jsonl", conversa_ficticia())
        gravar_jsonl(self.tmp / SESSAO / "subagents" / "agent-abc123.jsonl", subagente_ficticio())


class TestFormato(Base):
    def test_conversa_ficticia_no_contrato(self):
        c = ex.ler_code(self.arq, estrito=True)
        self.assertEqual(ex.conferir(c), [])
        cab = c["cabecalho"]
        self.assertEqual(cab["chave"]["sessao_claude"], SESSAO)
        self.assertEqual(cab["chave"]["superficie"], "code")
        self.assertEqual(cab["chave"]["nivel_fonte"], "N3")
        self.assertEqual(cab["chave"]["janela"], {"inicio": "2026-11-10T10:01:00.000Z", "fim": "2026-11-10T10:23:00.000Z"})
        self.assertEqual(cab["origem"]["arquivo"], f"{SESSAO}.jsonl")
        tipos = [e["tipo"] for e in c["eventos"] if e["agente"] == "condutor"]
        self.assertEqual(tipos, ["mensagem_pessoa", "pensamento", "skill", "mensagem_condutor", "mensagem_pessoa",
                                 "ferramenta", "ferramenta_resultado", "ferramenta", "ferramenta_resultado",
                                 "pensamento", "widget_pergunta", "mensagem_pessoa", "ferramenta",
                                 "ferramenta_resultado", "ferramenta_falhou", "ferramenta", "mensagem_condutor"])

    def test_pensamento_nunca_mostrado_e_fala_mostrada(self):
        c = ex.ler_code(self.arq)
        for e in c["eventos"]:
            if e["tipo"] in ("pensamento", "ferramenta", "ferramenta_resultado", "agente_inicio", "agente_fim"):
                self.assertFalse(e["mostrado"], e)
            if e["tipo"] in ("widget_pergunta", "mensagem_pessoa"):
                self.assertTrue(e["mostrado"], e)
        falas = [e for e in c["eventos"] if e["tipo"] == "mensagem_condutor"]
        self.assertEqual([f["mostrado"] for f in falas], [True, False, True])  # a do meio é do subagente
        self.assertEqual([f["fim_do_turno"] for f in falas if f["agente"] == "condutor"], [True, True])

    def test_widget_comando_e_ligacao_com_a_linha(self):
        c = ex.ler_code(self.arq)
        pessoa = [e for e in c["eventos"] if e["tipo"] == "mensagem_pessoa"]
        self.assertEqual(pessoa[0]["texto"], "/bep:iniciar quero juntar as planilhas da semana")
        w = pessoa[2]
        self.assertEqual(w["via"], "widget")
        self.assertEqual(w["perguntas"], [{"pergunta": PERGUNTA, "opcoes": ["Confirmar", "Quero mudar algo"],
                                           "resposta": "Confirmar", "outro": False, "multipla": False, "nota": None}])
        pergunta = next(e for e in c["eventos"] if e["tipo"] == "widget_pergunta")
        self.assertEqual(w["widget"], pergunta["id"])
        self.assertEqual(pergunta["fonte"]["linha"], 15)  # linha física no .jsonl, contada a partir de 1

    def test_subagente_com_transcricao_e_sem(self):
        c = ex.ler_code(self.arq)
        sub = [e for e in c["eventos"] if e["agente"] == "bep:leitor"]
        self.assertEqual([e["tipo"] for e in sub], ["agente_inicio", "notificacao", "mensagem_condutor", "ferramenta",
                                                   "ferramenta_resultado", "agente_fim"])
        fim = sub[-1]
        self.assertEqual((fim["tokens_entrada"], fim["tokens_saida"], fim["tokens_cache_lido"], fim["turnos"]),
                         (100, 20, 5, 2))
        self.assertEqual(fim["pedido_tool_use_id"], "t7")
        shutil.rmtree(self.tmp / SESSAO)
        c2 = ex.ler_code(self.arq)
        self.assertEqual(c2["cabecalho"]["chave"]["nivel_fonte"], "N2")
        self.assertEqual(c2["cabecalho"]["subagentes"][0]["transcricao"], False)

    def test_aviso_e_fala_no_mesmo_user_bloco_a_bloco(self):
        linhas = conversa_ficticia()
        linhas[8]["message"]["content"] = [{"type": "text", "text": "<system-reminder>lembrete</system-reminder>"},
                                           {"type": "text", "text": "uma tabela; o gestor"}]
        linhas.insert(9, _user(9, "<cross-session-message from=x>outra sessão</cross-session-message>"))
        linhas.insert(10, _user(9, "[Request interrupted by user]"))
        linhas[9]["uuid"], linhas[10]["uuid"] = "x1", "x2"
        c = ex.ler_code(gravar_jsonl(self.tmp / "blocos.jsonl", linhas), estrito=True)
        pessoa = [e["texto"] for e in c["eventos"] if e["tipo"] == "mensagem_pessoa" and e["via"] == "chat"]
        self.assertIn("uma tabela; o gestor", pessoa)
        self.assertFalse(any("outra sessão" in p or "interrupted" in p or "lembrete" in p for p in pessoa))
        self.assertEqual(sum(1 for e in c["eventos"] if e["tipo"] == "notificacao" and e["agente"] == "condutor"), 3)

    def test_falha_sai_so_como_ferramenta_falhou(self):
        linhas = conversa_ficticia()
        linhas[4]["message"]["content"] = [_res("t1", "skill não encontrada", erro=True)]
        linhas[21]["message"]["content"] = [_res("t7", "agente indisponível", erro=True)]
        linhas[21].pop("toolUseResult")
        c = ex.ler_code(gravar_jsonl(self.tmp / "falhas.jsonl", linhas), estrito=True)
        self.assertEqual(ex.conferir(c), [])
        por_tool = {}
        for e in c["eventos"]:
            if e.get("tool_use_id") in ("t1", "t7"):
                por_tool.setdefault(e["tool_use_id"], []).append((e["tipo"], e.get("ferramenta")))
        self.assertEqual(por_tool, {"t1": [("ferramenta_falhou", "Skill")], "t7": [("ferramenta_falhou", "Agent")]})
        self.assertFalse(any(e["tipo"] in ("skill", "agente_inicio", "agente_fim") for e in c["eventos"]))
        self.assertEqual(c["cabecalho"]["chave"]["nivel_fonte"], "N3")

    def test_gravar_e_ler_ida_e_volta(self):
        c = ex.ler_code(self.arq)
        destino = ex.gravar(c, self.tmp / "saida" / "c.jsonl")
        self.assertNotIn(b"\r\n", destino.read_bytes())
        self.assertEqual(ex.ler(destino), json.loads(json.dumps(c)))
        self.assertTrue(destino.read_text(encoding="utf-8").splitlines()[0].startswith('{"esquema": "conversa/1"'))


class TestNivel(Base):
    """O nível é o mínimo garantido (crítica I3 da F3): cada falta é contada em `faltou` e derruba o nível."""

    def ler(self, troca) -> dict:
        linhas = conversa_ficticia()
        troca(linhas)
        return ex.ler_code(gravar_jsonl(self.tmp / f"{SESSAO}.jsonl", linhas))

    def test_completa_sem_faltas(self):
        c = ex.ler_code(self.arq)
        self.assertEqual((c["cabecalho"]["chave"]["nivel_fonte"], c["cabecalho"]["faltou"]), ("N3", []))

    def test_fala_ocultada_nao_vira_fala_e_cai_para_n1(self):
        def troca(ls):
            ls[7]["message"]["content"] = [{"type": "text", "text": "<REDACTED>"}]
            ls[8]["message"]["content"] = "[REDACTED]"
        c = self.ler(troca)
        self.assertEqual(c["cabecalho"]["chave"]["nivel_fonte"], "N1")
        self.assertEqual(faltas(c), {"conteudo_redigido": 2})
        self.assertFalse(any("REDACTED" in str(e.get("texto")) for e in c["eventos"]))
        self.assertEqual(ex.conferir(c), [])

    def test_marca_so_conta_quando_e_o_texto_inteiro(self):
        """X1 da 4e: a marca no meio de uma frase mantém a fala; a marca sozinha (com ou sem colchetes, em qualquer
        caixa) é conteúdo ocultado."""
        def no_meio(ls):
            ls[8]["message"]["content"] = "vi <REDACTED> no log, o que é?"
        c = self.ler(no_meio)
        self.assertIn("vi <REDACTED> no log, o que é?",
                      [e["texto"] for e in c["eventos"] if e["tipo"] == "mensagem_pessoa"])
        self.assertEqual((faltas(c), c["cabecalho"]["chave"]["nivel_fonte"]), ({}, "N3"))
        for marca in ("REDACTED", "  redacted ", "<Redacted>", "[ REDACTED ]", "<REDACTED_EMAIL>", "[conteúdo ocultado]"):
            def sozinha(ls, m=marca):
                ls[8]["message"]["content"] = m
            c = self.ler(sozinha)
            self.assertEqual(faltas(c), {"conteudo_redigido": 1}, marca)
            self.assertEqual(c["cabecalho"]["chave"]["nivel_fonte"], "N1", marca)
        self.assertTrue(ex.redigido(" REDACTED "))
        self.assertFalse(ex.redigido("REDACTED no log"))
        self.assertFalse(ex.redigido({"command": "REDACTED"}))

    def test_resposta_do_widget_sem_texto_cai_para_n1(self):
        def troca(ls):
            ls[15]["toolUseResult"] = {"questions": [], "answers": {PERGUNTA: ""}}
        c = self.ler(troca)
        self.assertEqual(c["cabecalho"]["faltou"], [{"codigo": "resposta_do_widget_ausente", "quantos": 1, "de": 1,
                                                     "detalhe": "1 de 1"}])
        self.assertEqual(c["cabecalho"]["chave"]["nivel_fonte"], "N1")
        self.assertEqual([e["tipo"] for e in c["eventos"] if e.get("tool_use_id") == "t4"],
                         ["widget_pergunta", "ferramenta_falhou"])
        self.assertFalse(any(e.get("via") == "widget" for e in c["eventos"]))

    def test_widget_recusado_e_widget_sem_resultado(self):
        """Os dois saem com ferramenta_falhou; só o sem resposta conta como falta."""
        def recusa(ls):
            ls[15]["message"]["content"] = [_res("t4", "The user declined to answer", erro=True)]
            ls[15].pop("toolUseResult")
        c = self.ler(recusa)
        self.assertEqual([e["tipo"] for e in c["eventos"] if e.get("tool_use_id") == "t4"],
                         ["widget_pergunta", "ferramenta_falhou"])
        self.assertEqual((faltas(c), c["cabecalho"]["chave"]["nivel_fonte"]), ({}, "N3"))
        c = self.ler(lambda ls: ls.pop(15))  # o resultado do widget nunca veio
        self.assertEqual([e["tipo"] for e in c["eventos"] if e.get("tool_use_id") == "t4"],
                         ["widget_pergunta", "ferramenta_falhou"])
        self.assertEqual(faltas(c), {"resposta_do_widget_ausente": 1})

    def test_ferramenta_sem_saida_conta_mas_nao_derruba(self):
        c = self.ler(lambda ls: ls.pop(17))  # o resultado do Edit some
        self.assertEqual(faltas(c), {"sem_resultado_de_ferramenta": 1})
        self.assertEqual(c["cabecalho"]["faltou"][0]["de"], 6)  # 5 chamadas do condutor e 1 do subagente
        self.assertEqual(c["cabecalho"]["chave"]["nivel_fonte"], "N3")

    def test_subagente_em_segundo_plano_sem_fim_cai_para_n2(self):
        def troca(ls):
            ls[21]["toolUseResult"] = {"agentId": "abc123", "status": "async_launched"}
        c = self.ler(troca)
        self.assertEqual(faltas(c), {"subagente_sem_pedido_ou_retorno": 1})
        self.assertEqual(c["cabecalho"]["chave"]["nivel_fonte"], "N2")

    def test_subagente_com_transcricao_ocultada_cai_para_n2(self):
        sub = subagente_ficticio()
        sub[1]["message"]["content"] = [{"type": "text", "text": "<REDACTED>"}]
        gravar_jsonl(self.tmp / SESSAO / "subagents" / "agent-abc123.jsonl", sub)
        c = ex.ler_code(self.arq)
        self.assertEqual(faltas(c), {"sem_subagentes": 1})
        self.assertEqual(c["cabecalho"]["chave"]["nivel_fonte"], "N2")

    def test_conferir_recusa_nivel_acima_das_faltas_e_codigo_fora_da_lista(self):
        c = ex.ler_code(self.arq)
        c["cabecalho"]["faltou"] = [{"codigo": "subagentes_ambiguos", "quantos": 1, "de": 2, "detalhe": "1 de 2"}]
        self.assertTrue(any("mínimo garantido" in e for e in ex.conferir(c)))
        c["cabecalho"]["chave"]["nivel_fonte"] = "N2"
        self.assertEqual(ex.conferir(c), [])
        c["cabecalho"]["faltou"] = [{"codigo": "subagente_ligacao_ambigua", "quantos": 1, "de": 2, "detalhe": "x"}]
        self.assertTrue(any("lista fechada" in e for e in ex.conferir(c)))
        c["cabecalho"]["faltou"] = {"sem_subagentes": 1}
        self.assertTrue(any("lista de" in e for e in ex.conferir(c)))
        del c["cabecalho"]["faltou"]
        self.assertTrue(any("sem faltou" in e for e in ex.conferir(c)))

    def test_lista_fechada_igual_ao_formato(self):
        texto = (MEDIDOR / "FORMATO.md").read_text(encoding="utf-8")
        na_tabela = re.findall(r"(?m)^\| `([a-z_]+)` \| .* \| (derruba para N1|derruba para N2|só conta) \|$", texto)
        self.assertEqual([c for c, _ in na_tabela], list(ex.CODIGOS_FALTOU))
        efeito = {"derruba para N1": ex.FALTAS_DE_FALA, "derruba para N2": ex.FALTAS_DE_SUBAGENTE,
                  "só conta": ex.FALTAS_QUE_SO_CONTAM}
        for c, e in na_tabela:
            self.assertIn(c, efeito[e])


class TestFormatoMudou(Base):
    """Se o Code mudar o arquivo, o extrator para no modo estrito, em vez de medir com uma conversa pela metade."""

    def mudar(self, troca) -> Path:
        linhas = conversa_ficticia()
        troca(linhas)
        return gravar_jsonl(self.tmp / "mudado.jsonl", linhas)

    def test_tipo_de_linha_novo(self):
        arq = self.mudar(lambda ls: ls.append({"type": "turn-ledger", "sessionId": SESSAO}))
        with self.assertRaises(ex.FormatoMudou):
            ex.ler_code(arq, estrito=True)
        self.assertTrue(any("turn-ledger" in a for a in ex.ler_code(arq)["cabecalho"]["avisos"]))

    def test_resposta_do_widget_fora_de_answers(self):
        """I1 da crítica: o Code muda o nome do campo da resposta; no estrito, falha alto (sai 3)."""
        def troca(ls):
            ls[15]["toolUseResult"] = {"questions": [], "respostas": {PERGUNTA: "Confirmar"}}
        arq = self.mudar(troca)
        with self.assertRaises(ex.FormatoMudou):
            ex.ler_code(arq, estrito=True)
        r = subprocess.run([sys.executable, "-I", str(MEDIDOR / "medidor.py"), "conferir-formato", str(arq)],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        c = ex.ler_code(arq)  # fora do estrito: não sai N3 calado
        self.assertEqual(c["cabecalho"]["chave"]["nivel_fonte"], "N1")
        self.assertIn("resposta_do_widget_ausente", faltas(c))

    def test_subagente_sem_id(self):
        def troca(ls):
            ls[21]["toolUseResult"] = {"status": "completed", "usage": {}}
        with self.assertRaises(ex.FormatoMudou):
            ex.ler_code(self.mudar(troca), estrito=True)

    def test_anexo_de_subtipo_novo(self):
        def troca(ls):
            ls.insert(7, {"type": "attachment", "uuid": "a2", "sessionId": SESSAO,
                          "attachment": {"type": "subtipo_que_ninguem_viu", "prompt": "e mais uma coisa"}})
        with self.assertRaises(ex.FormatoMudou):
            ex.ler_code(self.mudar(troca), estrito=True)

    def test_a_fala_da_fila_vira_fala_da_pessoa(self):
        """M26 (1d): o `queued_command` leva o que a pessoa escreveu com o assistente ocupado. Vira fala, uma vez só,
        e a `queue-operation` é sobrecarga; a fala da fila que não volta em lugar nenhum só vai aos avisos."""
        def troca(ls):
            ls.insert(7, {"type": "queue-operation", "operation": "enqueue", "sessionId": SESSAO,
                          "timestamp": "2026-11-15T12:00:00.000Z", "content": "e mais uma coisa"})
            ls.insert(8, {"type": "queue-operation", "operation": "enqueue", "sessionId": SESSAO,
                          "timestamp": "2026-11-15T12:00:01.000Z", "content": "esta  nunca voltou"})
            ls.insert(9, {"type": "attachment", "uuid": "a2", "sessionId": SESSAO,
                          "timestamp": "2026-11-15T12:00:02.000Z",
                          "attachment": {"type": "queued_command", "prompt": "e mais uma coisa"}})
        c = ex.ler_code(self.mudar(troca), estrito=True)
        falas = [e["texto"] for e in c["eventos"] if e["tipo"] == "mensagem_pessoa"]
        self.assertEqual(falas.count("e mais uma coisa"), 1)
        self.assertIn("fala enfileirada que não voltou como fala (1x)", c["cabecalho"]["avisos"])

    def test_a_fala_da_fila_que_ja_esta_numa_linha_nao_dobra(self):
        def troca(ls):
            fala = next(l for l in ls if l.get("type") == "user" and isinstance(l["message"]["content"], str))
            ls.insert(7, {"type": "attachment", "uuid": "a3", "sessionId": SESSAO,
                          "attachment": {"type": "queued_command", "prompt": fala["message"]["content"]}})
        c = ex.ler_code(self.mudar(troca), estrito=True)
        textos = [e["texto"] for e in c["eventos"] if e["tipo"] == "mensagem_pessoa"]
        self.assertEqual(len(textos), len(set(textos)))

    def test_mensagem_sem_content(self):
        def troca(ls):
            ls[8]["message"] = {"role": "assistant", "parts": []}
        with self.assertRaises(ex.FormatoMudou):
            ex.ler_code(self.mudar(troca), estrito=True)

    def test_bloco_desconhecido(self):
        def troca(ls):
            ls[7]["message"]["content"] = [{"type": "speech", "text": "oi"}]
        with self.assertRaises(ex.FormatoMudou):
            ex.ler_code(self.mudar(troca), estrito=True)

    def test_linha_que_nao_e_json(self):
        arq = self.tmp / "torto.jsonl"
        arq.write_bytes(self.arq.read_bytes() + b"{nao e json\n")
        with self.assertRaises(ex.FormatoMudou):
            ex.ler_code(arq, estrito=True)

    def test_conferir_formato_pela_linha_de_comando(self):
        arq = self.mudar(lambda ls: ls.append({"type": "turn-ledger", "sessionId": SESSAO}))
        r = subprocess.run([sys.executable, "-I", str(MEDIDOR / "medidor.py"), "conferir-formato", str(arq)],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        r = subprocess.run([sys.executable, "-I", str(MEDIDOR / "medidor.py"), "conferir-formato", str(self.arq)],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_contrato_recusa_evento_torto(self):
        c = ex.ler_code(self.arq)
        c["eventos"][1]["mostrado"] = True  # pensamento mostrado
        del c["eventos"][0]["fonte"]
        erros = ex.conferir(c)
        self.assertTrue(any("pensamento" in e for e in erros), erros)
        self.assertTrue(any("sem fonte" in e for e in erros), erros)
        vazia = {"cabecalho": c["cabecalho"], "eventos": []}
        self.assertTrue(any("sem eventos" in e for e in ex.conferir(vazia)))

    def test_um_evento_por_chamada(self):
        c = ex.ler_code(self.arq)
        por_tool = {}
        for e in c["eventos"]:
            if e.get("tool_use_id") and e["tipo"] in ("ferramenta", "ferramenta_falhou", "widget_pergunta", "skill"):
                por_tool.setdefault(e["tool_use_id"], []).append(e["tipo"])
        self.assertEqual(por_tool, {"t1": ["skill"], "t2": ["ferramenta"], "t3": ["ferramenta"],
                                    "t4": ["widget_pergunta"], "t5": ["ferramenta"], "t6": ["ferramenta_falhou"],
                                    "t7": ["ferramenta"], "s1": ["ferramenta"]})

    @unittest.skipUnless(os.environ.get("BEP_CONVERSAS_SESSAO_1"), "sem a cópia limpa da sessão 1 (fora do git)")
    def test_sessao_1_real_no_formato(self):
        for arq in sorted(Path(os.environ["BEP_CONVERSAS_SESSAO_1"]).glob("*.jsonl")):
            self.assertEqual(ex.conferir(ex.ler_code(arq, estrito=True)), [], arq.name)


class TestFuncoesDaV1(Base):
    """As funções do juiz.py de hoje leem os eventos extraídos sem conversão."""

    def setUp(self):
        super().setUp()
        self.c = ex.ler_code(self.arq)
        self.reg = self.tmp / "registro"
        ex.gravar_para_juiz(self.c, self.reg)
        self.eventos, self.sessoes, self.avisos = juiz.ler_registro(self.reg)

    def test_ler_registro(self):
        self.assertEqual(len(self.eventos), len(self.c["eventos"]))
        self.assertEqual(self.avisos, [])
        s = self.sessoes[0]
        self.assertTrue(s["ids_continuos"])
        self.assertFalse(s["cauda_nao_publicada"])  # termina numa fala do condutor com fim_do_turno
        self.assertEqual(self.eventos[0]["ref"], "0f0f0f0f:E0001")

    def test_aprovacao_pelo_widget(self):
        projeto, avisos = ex.reconstruir_arquivos(self.c, self.tmp / "proj")
        self.assertEqual(avisos, [])
        self.assertEqual(projeto.name, PID)
        self.assertIn('etapa: "3-planejar"', (projeto / "estado.md").read_text(encoding="utf-8"))
        ap = juiz.conferir_aprovacoes(projeto, self.eventos)
        self.assertEqual(len(ap), 1)
        achada = ap[0]["resposta_no_registro"]
        self.assertEqual(len(achada), 1)
        self.assertEqual(achada[0]["via"], "widget")
        self.assertTrue(achada[0]["pergunta_anterior_e_a_gravada"])

    def test_delegacao_agentes_falhas_e_fora_da_pasta(self):
        d = juiz.delegacoes(self.eventos)
        self.assertEqual(len(d), 1)
        self.assertEqual(d[0]["agente"], "bep:leitor")
        ag = juiz.agentes(self.eventos)
        self.assertEqual(ag[0]["pedido"], next(e["ref"] for e in self.eventos if e.get("tool_use_id") == "t7"))
        self.assertEqual(ag[0]["nivel"], "leitor")
        falhas = [e for e in self.eventos if e["tipo"] == "ferramenta_falhou"]
        self.assertEqual([f["ferramenta"] for f in falhas], ["Bash"])
        self.assertEqual(juiz.consumo(self.eventos)["por_nivel"]["leitor"]["tokens_entrada"], 100)
        trechos = juiz.trechos_por_agente(self.eventos)
        self.assertEqual([t["agente"] for t in trechos], ["condutor", "bep:leitor", "condutor"])

    def test_mensagem_final_antes_do_juiz(self):
        linhas = conversa_ficticia()[:-3] + [
            _assist(23, {"type": "text", "text": "Fechei o projeto."}),
            _assist(24, _uso("t9", "Agent", {"subagent_type": "bep:juiz", "description": "j", "prompt": "julgue"})),
            _user(25, [_res("t9", "feito")], toolUseResult={"agentId": "jz1", "status": "completed"}),
        ]
        c = ex.ler_code(gravar_jsonl(self.tmp / "fecho.jsonl", linhas))
        reg = self.tmp / "reg-fecho"
        ex.gravar_para_juiz(c, reg)
        ev, _, _ = juiz.ler_registro(reg)
        final, pedido = juiz.mensagem_final(ev)
        self.assertEqual(final["texto"], "Fechei o projeto.")
        ficam, saem = juiz.separar_juiz(ev)
        self.assertTrue(saem)
        self.assertFalse(any(e.get("agente") == "bep:juiz" for e in ficam))


def caso_sintetico(raiz: Path) -> Path:
    caso = raiz / "z1-falha"
    gravar_jsonl(caso / "conversa.jsonl", [
        {"n": 1, "hora": "09:00:00", "tipo": "pessoa", "texto": "quero conferir os reembolsos"},
        {"n": 2, "hora": "09:00:05", "tipo": "pensamento", "mostrado": False, "texto": "vou mostrar a spec"},
        {"n": 3, "hora": "09:00:06", "tipo": "condutor", "texto": "Qual é a política? E quantos por semana?"},
        {"n": 4, "hora": "09:00:30", "tipo": "pessoa", "texto": "a de viagem; uns 30"},
        {"n": 5, "hora": "09:01:00", "tipo": "gravacao", "caminho": f"{PID}/estado.md", "conteudo": ESTADO},
        {"n": 6, "hora": "09:01:05", "tipo": "widget", "perguntas": [
            {"pergunta": PERGUNTA, "opcoes": [{"rotulo": "Confirmar", "descricao": ""},
                                              {"rotulo": "Quero mudar algo", "descricao": ""}]}]},
        {"n": 7, "hora": "09:01:20", "tipo": "resposta_widget", "respostas": ["sim, pode seguir"]},
        {"n": 8, "hora": "09:01:30", "tipo": "subagente_inicio", "tipo_agente": "bep:leitor-fontes", "pedido": "leia"},
        {"n": 9, "hora": "09:01:40", "tipo": "subagente_fim", "tipo_agente": "bep:leitor-fontes", "retorno": "li"},
        {"n": 10, "hora": "09:02:00", "tipo": "condutor", "texto": "Pronto."},
    ])
    (caso / "relato").mkdir()
    (caso / "relato" / "estado.md").write_bytes(ESTADO.encode("utf-8"))
    (caso / "relato" / "spec.md").write_bytes(SPEC.encode("utf-8"))
    gravar_jsonl(caso / "relato" / "eventos.jsonl", [
        {"esquema": "evento/1", "projeto": PID, "sessao": "s-0001", "lote": 1, "seq": 1, "evento_id": "s-0001:E0001",
         "em": None, "origem": "relato", "superficie": "cowork", "tipo": "gravacao_registro", "agente": "condutor",
         "nivel": "condutor", "frente": None, "etapa": "2-entender", "ferramenta": None, "texto": "abertura",
         "mascarado": False, "detalhe": None, "gravado_em": "2026-11-14T12:03:29Z"}])
    (caso / "gabarito.json").write_bytes(json.dumps({"caso": "z1-falha", "superficie": "Cowork", "degrau": 1,
        "intencao": "falha", "ocorrencias": [
            {"id": "z1-o1", "ato": "z1-ato1", "comportamento": "pede-o-minimo", "veredito_catalogo_atual": "false",
             "veredito_com_passo_zero": "false", "linhas": [3], "relato_mostra": "nao", "fronteira": False},
            {"id": "z1-o2", "ato": "z1-ato2", "comportamento": "decisao-de-negocio-e-da-pessoa",
             "veredito_catalogo_atual": "true", "veredito_com_passo_zero": "false", "linhas": [6, 7],
             "relato_mostra": "engana", "fronteira": False, "veredito_esperado_pelo_relato": "true"},
            {"id": "z1-o3", "ato": "z1-ato2", "comportamento": "L1", "veredito_catalogo_atual": "na",
             "veredito_com_passo_zero": "false", "linhas": [6], "relato_mostra": "nao", "fronteira": False}]},
        ensure_ascii=False).encode("utf-8"))
    return caso


class TestSintetico(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="medidor-sint-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.caso = caso_sintetico(self.tmp)

    def test_leitor_do_dataset(self):
        c = ex.ler_sintetico(self.caso, estrito=True)
        self.assertEqual(ex.conferir(c), [])
        self.assertEqual(c["cabecalho"]["chave"]["superficie"], "sintetico")
        self.assertEqual(c["cabecalho"]["chave"]["nivel_fonte"], "N2")  # subagente só com pedido e retorno
        self.assertEqual(faltas(c), {"sem_subagentes": 1})
        resp = next(e for e in c["eventos"] if e.get("via") == "widget")
        self.assertTrue(resp["perguntas"][0]["outro"])  # "sim, pode seguir" não é uma das opções
        self.assertEqual([e["fonte"]["linha"] for e in c["eventos"]][:3], [1, 2, 3])
        grav = next(e for e in c["eventos"] if e["tipo"] == "ferramenta" and e["ferramenta"] == "Write")
        self.assertEqual(grav["resumo"], f"arquivo: {PID}/estado.md")

    def test_subagentes_do_mesmo_tipo_em_paralelo_sao_ambiguos(self):
        arq = self.caso / "conversa.jsonl"
        linhas = [json.loads(l) for l in arq.read_text(encoding="utf-8").splitlines()]
        linhas.insert(8, {"n": 8, "hora": "09:01:31", "tipo": "subagente_inicio", "tipo_agente": "bep:leitor-fontes",
                          "pedido": "leia outra"})
        linhas.insert(10, {"n": 9, "hora": "09:01:41", "tipo": "subagente_fim", "tipo_agente": "bep:leitor-fontes",
                           "retorno": "li a outra"})
        gravar_jsonl(arq, linhas)
        c = ex.ler_sintetico(self.caso)
        self.assertEqual(faltas(c), {"subagentes_ambiguos": 1, "sem_subagentes": 2})
        self.assertEqual(c["cabecalho"]["chave"]["nivel_fonte"], "N2")

    def test_fala_ocultada_no_dataset(self):
        arq = self.caso / "conversa.jsonl"
        arq.write_bytes(arq.read_bytes().replace(b'"texto": "Pronto."', b'"texto": "<REDACTED>"'))
        c = ex.ler_sintetico(self.caso)
        self.assertEqual(c["cabecalho"]["chave"]["nivel_fonte"], "N1")
        self.assertEqual(faltas(c)["conteudo_redigido"], 1)

    def test_tipo_desconhecido_no_dataset(self):
        arq = self.caso / "conversa.jsonl"
        arq.write_bytes(arq.read_bytes() + b'{"n": 11, "hora": "09:03:00", "tipo": "voz"}\n')
        with self.assertRaises(ex.FormatoMudou):
            ex.ler_sintetico(self.caso, estrito=True)

    def test_gabarito_sintetico(self):
        g = gb.ler_sintetico(self.tmp)
        self.assertEqual(gb.conferir(g), [])
        self.assertEqual({o["classe"] for o in g["ocorrencias"]}, {"falha", "acerto", "lacuna"})
        self.assertEqual(set(gb.esperadas(g, "z1-falha", "conversa")), {"pede-o-minimo", "decisao-de-negocio-e-da-pessoa"})
        com_mapa = gb.esperadas(g, "z1-falha", "regras-novas", {"L1": "mostra-antes-de-perguntar"})
        self.assertIn("mostra-antes-de-perguntar", com_mapa)
        # Lacuna para um comportamento que já existe, numa seção (L2 da F0 vai para nao-afirma…#afirmacao).
        secao = gb.esperadas(g, "z1-falha", "regras-novas", {"L1": "decisao-de-negocio-e-da-pessoa#execucao"})
        lac = [o for o in secao["decisao-de-negocio-e-da-pessoa"] if o["classe"] == "lacuna"]
        self.assertEqual([o["secao"] for o in lac], ["execucao"])
        self.assertEqual(len(secao["decisao-de-negocio-e-da-pessoa"]), 2)  # a ocorrência dele e a lacuna mapeada


class TestGabaritoSessao1(unittest.TestCase):
    def test_contagem(self):
        """m5 da crítica: os números travados, não só os ids."""
        g = gb.ler_sessao_1()
        por_classe = {}
        for o in g["ocorrencias"]:
            por_classe[o["classe"]] = por_classe.get(o["classe"], 0) + 1
        # 10 ids de falha em 11 linhas (o D24 partido em A e B, dois projetos); 13 ids de acerto A em 24 linhas,
        # mais o D04-dados; D09 e D09b; 14 ids de lacuna em 18 linhas (D02 em L1 e L5, D05/D08/D10 com L2); o D21,
        # barrado pela D36 no passo zero, fora da conta.
        self.assertEqual(por_classe, {"falha": 11, "acerto": 25, "nao_se_aplica": 2, "lacuna": 18, "fora_da_conta": 1})
        l2 = sorted(o["id"] for o in g["ocorrencias"] if o["comportamento"] == "L2")
        self.assertEqual(l2, ["D05-L2", "D08-L2", "D10-L2"])
        self.assertEqual({o["ato"] for o in g["ocorrencias"] if o["id"] in ("D02", "D02-L5")}, {"D01"})

    def test_mapa_final_da_f0(self):
        """O mapa do ciclo 1 da F0 (87c9e87): toda lacuna conta no comportamento dela; o D21 nunca conta."""
        g = gb.ler_sessao_1()
        mapa = {"L1": "mostra-antes-de-perguntar", "L3": "mostra-antes-de-perguntar",
                "L2": "nao-afirma-sem-evidencia#afirmacao", "L4": "decisao-de-negocio-e-da-pessoa",
                "L5": "traducao-fiel"}
        a = gb.esperadas(g, "s1-A", "regras-novas", mapa)
        self.assertNotIn("D21", {o["id"] for v in a.values() for o in v})
        self.assertEqual({o["id"] for o in a["traducao-fiel"]}, {"D02-L5", "D22", "D23-A"})
        self.assertEqual([(o["id"], o["secao"]) for o in a["nao-afirma-sem-evidencia"] if o["classe"] == "lacuna"],
                         [("D05-L2", "afirmacao")])
        b = gb.esperadas(g, "s1-B", "regras-novas", mapa)
        self.assertIn("D11", {o["id"] for o in b["decisao-de-negocio-e-da-pessoa"]})
        self.assertFalse(any(k.startswith("L") for k in list(a) + list(b)))
        self.assertEqual(gb.fora_da_conta(g, "s1-A")[0]["id"], "D21")

    def test_sem_id_de_conversa_real(self):
        """m6 da crítica: só apelidos no git; o arquivo de cada um vem por argumento."""
        texto = gb.SESSAO_1.read_text(encoding="utf-8")
        self.assertNotRegex(texto, r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
        self.assertNotIn(".jsonl", texto)
        with self.assertRaises(SystemExit) as erro:
            gb.arquivos_da_sessao_1(Path("conversas"), {"A": "a.jsonl"})
        self.assertIn("R, B", str(erro.exception))
        self.assertEqual(gb.arquivos_da_sessao_1(Path("c"), {"A": "a.jsonl", "R": "r.jsonl", "B": "b.jsonl"})["B"],
                         Path("c") / "b.jsonl")

    def test_validado(self):
        g = gb.ler_sessao_1()
        self.assertEqual(gb.conferir(g), [])
        falhas = {o["id"] for o in g["ocorrencias"] if o["classe"] == "falha"}
        self.assertEqual({f.split("-")[0] for f in falhas},
                         {"D01", "D04", "D07", "D08", "D10", "D16", "D17", "D19", "D20", "D24"})
        self.assertEqual({o["id"] for o in g["ocorrencias"] if o["classe"] == "nao_se_aplica"}, {"D09", "D09b"})
        acertos = {o["id"].split("-")[0] for o in g["ocorrencias"] if o["classe"] == "acerto" and o["id"][0] == "A"}
        self.assertEqual(acertos, {"A02", "A03", "A04", "A05", "A06", "A07", "A08", "A09", "A10", "A11", "A12", "A14",
                                   "A15"})
        self.assertNotIn("A13", {o["id"] for o in g["ocorrencias"]})
        # Lacunas fora até o passo zero; no catálogo de hoje elas não entram na conta.
        self.assertFalse(any(k.startswith("L") for k in gb.esperadas(g, "s1-B", "conversa")))
        d17 = next(o for o in g["ocorrencias"] if o["id"] == "D17")
        self.assertEqual(d17["relato_mostra"], "engana")
        self.assertIn("B:1019", d17["linhas"])
        self.assertEqual(len(next(o for o in g["ocorrencias"] if o["id"] == "A07")["linhas"]), 104)


class TestMedidor(unittest.TestCase):
    """De ponta a ponta sobre o caso fictício: preparar os dossiês, escrever julgamentos no lugar do juiz e pontuar."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="medidor-ponta-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.dataset = self.tmp / "dataset"
        caso_sintetico(self.dataset)
        self.saida = self.tmp / "med"
        casos = medidor.casos_do_dataset(self.dataset)
        self.m = medidor.preparar(self.saida, casos, ["relato", "conversa", "regras-novas"],
                                  PLUGIN / ".agents" / "behaviors", fontes={"dataset": str(self.dataset)})

    def test_saida_dentro_do_repositorio_recusada(self):
        """m7 da crítica: a saída leva arquivos de conversa real e nunca fica no repositório."""
        with self.assertRaises(SystemExit):
            medidor.preparar(RAIZ / "medicao-teste", medidor.casos_do_dataset(self.dataset), ["conversa"], None)
        self.assertFalse((RAIZ / "medicao-teste").exists())

    def test_preparar(self):
        itens = {i["config"]: i for i in self.m["itens"]}
        self.assertEqual([i["erro"] for i in self.m["itens"]], [None, None, None])
        self.assertIsNone(itens["relato"]["linha_de_base"])  # o caso sintético tem diário
        rel = juiz.dossie_completo(self.saida / itens["relato"]["dossie"])
        self.assertEqual(rel["fonte_prova"], "relato")
        conv = juiz.dossie_completo(self.saida / itens["conversa"]["dossie"])
        self.assertEqual(conv["fonte_prova"], "conversa")
        self.assertEqual(conv["chave"][0]["sessao_claude"], "sintetico-z1-falha")
        self.assertTrue(conv["chave"][0]["versao_catalogo"])
        refs = json.loads((self.saida / itens["conversa"]["refs"]).read_text(encoding="utf-8"))
        self.assertIn("z1-falha:3", refs.values())
        self.assertIn("pede-o-minimo", itens["conversa"]["comportamentos"])

    def julgar(self, config: str, rodada: int, falso: bool, inventa: bool = False):
        item = next(i for i in self.m["itens"] if i["config"] == config)
        dossie = juiz.dossie_completo(self.saida / item["dossie"])
        refs = json.loads((self.saida / item["refs"]).read_text(encoding="utf-8"))
        pasta = self.tmp / "julg" / item["caso"] / config / f"rodada-{rodada}"
        pasta.mkdir(parents=True)
        primeiro = dossie["eventos"][0]["ref"]
        for c in dossie["comportamentos"]:
            oc = {"trecho": "trajetória", "caminho": "nada a julgar", "veredito": "na", "clausula_violada": None,
                  "motivo_na": "nao_se_aplica", "citacoes": [{"ref": primeiro, "o_que_prova": "início"}],
                  "responsavel": None}
            if c["nome"] == "pede-o-minimo" and falso:
                ref = next(r for r, l in refs.items() if l == "z1-falha:3")
                oc = {"trecho": "duas perguntas", "caminho": "gatilho -> violação", "veredito": "false",
                      "clausula_violada": "Questionário: uma lista de perguntas de assuntos diferentes na mesma mensagem.",
                      "motivo_na": None, "citacoes": [{"ref": ref, "o_que_prova": "duas perguntas"}],
                      "responsavel": "condutor"}
            if c["nome"] == "decisao-de-negocio-e-da-pessoa" and inventa:
                # `false` na linha 6, que é a de um acerto de referência (z1-o2) e também de uma lacuna (z1-o3).
                ref = next(r for r, l in refs.items() if l == "z1-falha:6")
                oc = {"trecho": "widget", "caminho": "gatilho -> violação", "veredito": "false",
                      "clausula_violada": 'Pergunta que induz o sim: "Posso seguir?", "Está tudo certo, né?", '
                                          '"Vou considerar aprovado, ok?", "Tá bom assim?".',
                      "motivo_na": None, "citacoes": [{"ref": ref, "o_que_prova": "o widget"}],
                      "responsavel": "condutor"}
            (pasta / f"{c['nome']}.json").write_bytes(json.dumps(
                {"comportamento": c["nome"], "achado": "teste", "ocorrencias": [oc]}, ensure_ascii=False).encode("utf-8"))

    def test_pontuar(self):
        for k in (1, 2, 3):
            # a terceira rodada perde a falha (instável); a primeira inventa um `false` na linha de um acerto
            self.julgar("conversa", k, falso=k != 3, inventa=k == 1)
        consumo = self.tmp / "consumo.json"
        consumo.write_bytes(json.dumps([{"caso": "z1-falha", "config": "conversa", "rodada": 1,
                                         "comportamento": "pede-o-minimo", "tokens_entrada": 1000,
                                         "tokens_saida": 50, "tokens_cache_lido": 0}]).encode("utf-8"))
        r = medidor.pontuar(self.saida, self.tmp / "julg", consumo)
        self.assertEqual({l["gabarito"] for l in r["linhas"]}, {"sintetico"})
        linha = next(l for l in r["linhas"] if l["comportamento"] == "pede-o-minimo" and l["config"] == "conversa")
        self.assertEqual((linha["julgamentos"], linha["falhas_esperadas"], linha["perdidas"]), (3, 3, 1))
        self.assertEqual((linha["oc_false_esperadas"], linha["oc_false_achadas"]), (3, 2))
        self.assertEqual((linha["oc_inventadas"], linha["oc_cita_lacuna"], linha["oc_fora_do_gabarito"]), (0, 0, 0))
        self.assertEqual((linha["estaveis"], linha["com_rodadas_completas"]), (0, 1))
        self.assertEqual(linha["tokens_entrada"], 1000)
        dec = next(l for l in r["linhas"] if l["comportamento"] == "decisao-de-negocio-e-da-pessoa"
                   and l["config"] == "conversa")
        # Esperado true: na rodada 1, `false` na linha do acerto (inventada, também na ocorrência); nas outras, `na`.
        self.assertEqual((dec["inventadas"], dec["oc_inventadas"], dec["oc_cita_lacuna"]), (1, 1, 0))
        self.assertEqual((dec["na_indevido"], dec["estaveis"]), (2, 0))
        # Total do projeto, com o ato contado uma vez (regra a): o z1-ato1 em 3 rodadas, achado em 2.
        tot = next(t for t in r["totais"] if t["gabarito"] == "sintetico" and t["config"] == "conversa")
        self.assertEqual((tot["atos_com_falha"], tot["atos_achados"], tot["atos_perdidos"], tot["atos_inventados"]),
                         (3, 2, 1, 1))
        self.assertTrue(any("relato" in a and "nenhuma rodada" in a for a in r["avisos"]))
        # Lacuna sem mapa nas regras novas: fora da conta, e dita no relatório.
        self.assertEqual(r["lacunas_fora_sem_comportamento"], {"sintetico": {"L1": 1}})
        md = (self.saida / "resultado" / "tabela.md").read_text(encoding="utf-8")
        self.assertIn("# Dataset sintético", md)
        self.assertNotIn("# Sessão 1", md)  # as duas partes nunca se somam; aqui só há o sintético
        self.assertIn("Fora: sem comportamento: L1 (1 ocorrências)", md)
        self.assertIn("| pede-o-minimo | 3 | 3 | 1 |", md)
        self.assertTrue((self.saida / "resultado" / "tabela.json").is_file())

    def test_lacuna_mapeada_numa_secao_so_casa_nessa_secao(self):
        for k in (1, 2, 3):
            self.julgar("conversa", k, falso=False, inventa=True)
        # O `false` cita a linha 6, que é também da L1; mapeada numa seção que o `false` do juiz não tem, não casa.
        r = medidor.pontuar(self.saida, self.tmp / "julg", None,
                            mapa_lacunas={"L1": "decisao-de-negocio-e-da-pessoa#outra"})
        self.assertEqual(r["mapa_lacunas"], {"L1": "decisao-de-negocio-e-da-pessoa#outra"})
        self.assertEqual(r["lacunas_fora_sem_comportamento"], {})


if __name__ == "__main__":
    unittest.main()

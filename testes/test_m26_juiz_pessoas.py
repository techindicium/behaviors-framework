"""M26, frente 1d: o motor do juiz de pessoas (`plataforma/pessoas/juiz_pessoas.py`) e o `selecionar` do
`rodar.py` (construcao-pmo/marcos/M26/1d-escopo.md; crítica da 7a em 1d-critica.md). Só dados inventados.

- o pré-filtro segue a tabela do §3 e, na dúvida, há gatilho;
- a validação do `julgamento-pessoa/1`: o `false` pede o ato da pessoa como primeira citação e a cláusula literal; o
  `na` pede o motivo do juiz; o trecho no evento errado volta com a `ref` certa; o erro nunca traz o trecho;
- a segunda leitura não leva o `na` sem gatilho (F1);
- as funções importadas do `juiz.py` existem e funcionam com dados de pessoas (F2);
- o `selecionar`: só sessão com o BEP e interativa; a sobra da conferência pula a sessão (P2); grava só o mascarado,
  pelo HMAC; na tela, só contagens (P1).
"""

from __future__ import annotations

import contextlib
import copy
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from apoio import RAIZ

PESSOAS = RAIZ / "plataforma" / "pessoas"
sys.path.insert(0, str(PESSOAS))

import catalogo  # noqa: E402
import contrato  # noqa: E402
import juiz  # noqa: E402
import juiz_pessoas as jp  # noqa: E402
import rodar  # noqa: E402
import test_m25_juiz_medidor as med  # noqa: E402  (a conversa fictícia do Code; só o módulo, sem as classes)

COMPS = {c["name"]: c for c in catalogo.carregar()}
APONTA = COMPS["pessoa-aponta-o-erro"]
VERSAO = catalogo.versao_catalogo()


def ev(n: int, tipo: str, texto: str | None = None, **campos) -> dict:
    e = {"id": f"E{n:04d}", "tipo": tipo, "agente": "assistente", "agent_id": None}
    if texto is not None:
        e["texto"] = texto
    e.update(campos)
    return e


def conversa_curta() -> list[dict]:
    return [ev(1, "mensagem_condutor", "O total da semana deu 120 itens, somando as três planilhas."),
            ev(2, "mensagem_pessoa", "Beleza, pode seguir com esse total.", via="chat"),
            ev(3, "mensagem_condutor", "Seguindo com o total de 120.")]


def clausula_de(comp: dict, secao: str = "modos-de-falha", n: int = 1, tamanho: int = 50) -> str:
    return jp._blocos_de_clausula(catalogo.texto_citavel(comp))[secao][n - 1][:tamanho]


def ocorrencia_false(**troca) -> dict:
    oc = {"responsavel": "pessoa", "veredito": "false", "ref": "E0002", "ato_ref": "E0002",
          "clausula": clausula_de(APONTA), "motivo_na": None,
          "citacoes": [{"ref": "E0002", "trecho_literal": "pode seguir com esse total"},
                       {"ref": "E0001", "trecho_literal": "deu 120 itens"}]}
    oc.update(troca)
    return oc


def item(*ocs, nome: str = "pessoa-aponta-o-erro") -> dict:
    return {"comportamento": nome, "achado": "a pessoa seguiu sem conferir", "ocorrencias": list(ocs)}


def ocorrencia_na(motivo: str | None = "lacuna", ref: str = "E0001") -> dict:
    return {"responsavel": "pessoa", "veredito": "na", "ref": ref, "ato_ref": None, "clausula": None,
            "motivo_na": motivo, "citacoes": [{"ref": ref, "trecho_literal": "O total da semana"}]}


class PreFiltro(unittest.TestCase):
    def test_sem_nada_da_pessoa_nenhum_gatilho(self):
        self.assertEqual(jp.pre_filtro([ev(1, "mensagem_condutor", "Oi.")]),
                         {"descrever": False, "delegar": False, "verificar": False, "responder": False})
        self.assertEqual(set(jp.pre_filtro([])), set(jp.DIMENSOES))

    def test_fala_da_pessoa_sozinha(self):
        f = jp.pre_filtro([ev(1, "mensagem_pessoa", "Quero juntar as planilhas.", via="chat")])
        self.assertEqual(f, {"descrever": True, "delegar": True, "verificar": False, "responder": True})

    def test_verificar_pede_entrega_e_depois_um_ato(self):
        self.assertTrue(jp.pre_filtro(conversa_curta())["verificar"])
        so_antes = [ev(1, "mensagem_pessoa", "Faça o total.", via="chat"), ev(2, "mensagem_condutor", "Feito.")]
        self.assertFalse(jp.pre_filtro(so_antes)["verificar"])
        gravou = [ev(1, "ferramenta", ferramenta="Write"), ev(2, "decisao_permissao", decisao="aceitou")]
        self.assertTrue(jp.pre_filtro(gravou)["verificar"])
        widget = [ev(1, "mensagem_condutor", "Assim?"), ev(2, "mensagem_pessoa", "Confirmar", via="widget")]
        self.assertTrue(jp.pre_filtro(widget)["verificar"], "a resposta ao widget é um ato da pessoa")

    def test_a_resposta_de_widget_nao_e_fala(self):
        f = jp.pre_filtro([ev(1, "mensagem_pessoa", "Confirmar", via="widget")])
        self.assertFalse(f["descrever"])

    def test_delegar_pelo_anexo_ou_pelo_subagente(self):
        self.assertTrue(jp.pre_filtro([ev(1, "mensagem_pessoa", "", via="chat", anexos=[{"tipo": "imagem"}])])
                        ["delegar"])
        self.assertTrue(jp.pre_filtro([ev(1, "agente_inicio", agente="bep:leitor", agent_id="ag-1")])["delegar"])

    def test_responder_pela_ferramenta_com_efeito_na_duvida_tambem(self):
        self.assertTrue(jp.pre_filtro([ev(1, "ferramenta", ferramenta="Bash")])["responder"])
        self.assertTrue(jp.pre_filtro([ev(1, "ferramenta", ferramenta="FerramentaQueNinguemViu")])["responder"])
        self.assertTrue(jp.pre_filtro([ev(1, "decisao_permissao", decisao="recusou")])["responder"])
        self.assertFalse(jp.pre_filtro([ev(1, "ferramenta", ferramenta="Read")])["responder"])

    def test_a_fala_dentro_do_subagente_nao_e_da_pessoa(self):
        f = jp.pre_filtro([ev(1, "mensagem_pessoa", "leia as fontes", agente="bep:leitor", agent_id="ag-1")])
        self.assertFalse(f["descrever"])
        self.assertFalse(f["responder"])


class Avisos(unittest.TestCase):
    def test_aprovacoes_seguidas(self):
        cinco = [ev(n, "decisao_permissao", decisao="aceitou") for n in range(1, 6)]
        self.assertEqual(len(jp.avisos_de_codigo({}, cinco)), 1)
        quebrada = cinco[:2] + [ev(9, "decisao_permissao", decisao="recusou")] + cinco[2:]
        self.assertEqual(jp.avisos_de_codigo({}, quebrada), [])

    def test_a_mascara_avisa_so_a_contagem(self):
        avisos = jp.avisos_de_codigo({"mascara": {"contagem": {"credencial": 2, "email": 3}}}, [])
        self.assertEqual(len(avisos), 1)
        self.assertIn("2 credencial", avisos[0])


class Clausula(unittest.TestCase):
    def test_modo_de_falha_e_limite(self):
        self.assertEqual(jp.clausula_id(APONTA, clausula_de(APONTA)), "modos-de-falha:1")
        self.assertEqual(jp.clausula_id(APONTA, clausula_de(APONTA, "modos-de-falha", 2)), "modos-de-falha:2")
        self.assertEqual(jp.clausula_id(APONTA, clausula_de(APONTA, "limites", 3, 40)), "limites:3")

    def test_comparacao_solta(self):
        limite = jp._blocos_de_clausula(catalogo.texto_citavel(APONTA))["limites"][0]
        self.assertIn('"', limite)
        curvas = limite.replace('"', "“", 1).replace('"', "”", 1).replace("**", "")
        self.assertEqual(jp.clausula_id(APONTA, curvas[:80]), "limites:1")

    def test_curta_ou_inventada_nao_vale(self):
        self.assertIsNone(jp.clausula_id(APONTA, clausula_de(APONTA, tamanho=15)))
        self.assertIsNone(jp.clausula_id(APONTA, "a pessoa não conferiu o total da semana inteira"))

    def test_todo_behavior_tem_modo_de_falha(self):
        for nome, c in COMPS.items():
            self.assertTrue(jp._blocos_de_clausula(catalogo.texto_citavel(c))["modos-de-falha"], nome)


class Validacao(unittest.TestCase):
    def setUp(self):
        self.ev = conversa_curta()

    def erros(self, *ocs) -> list[str]:
        return jp.validar_item(item(*ocs), APONTA, self.ev)

    def test_false_certo(self):
        self.assertEqual(self.erros(ocorrencia_false()), [])

    def test_false_sem_ato_da_pessoa(self):
        e = self.erros(ocorrencia_false(ato_ref="E0001", citacoes=[{"ref": "E0001", "trecho_literal": "deu 120"}]))
        self.assertTrue(any("ato da pessoa" in x and "D83" in x for x in e), e)
        e = self.erros(ocorrencia_false(ato_ref=None))
        self.assertTrue(any("ato_ref" in x for x in e), e)

    def test_no_false_a_primeira_citacao_e_o_ato(self):
        oc = ocorrencia_false()
        oc["citacoes"].reverse()
        self.assertTrue(any("primeira citação" in x for x in self.erros(oc)))

    def test_false_sem_clausula_ou_inventada(self):
        self.assertTrue(any("clausula" in x for x in self.erros(ocorrencia_false(clausula=None))))
        e = self.erros(ocorrencia_false(clausula="a pessoa seguiu com um total que estava errado"))
        self.assertTrue(any("não está literal" in x for x in e), e)

    def test_na_pede_o_motivo_do_juiz(self):
        self.assertEqual(self.erros(ocorrencia_na("lacuna")), [])
        for ruim in (None, "desacordo", "nao_confiavel", "outro"):
            self.assertTrue(any("motivo_na" in x for x in self.erros(ocorrencia_na(ruim))), ruim)
        self.assertNotIn("desacordo", jp.MOTIVOS_DO_JUIZ)
        self.assertIn("desacordo", contrato.MOTIVOS_NA, "o `desacordo` é do código (F1)")

    def test_motivo_so_no_na(self):
        oc = ocorrencia_false(motivo_na="lacuna")
        self.assertTrue(any("só vai no `na`" in x for x in self.erros(oc)))
        oc = dict(ocorrencia_na(), veredito="true", motivo_na="lacuna")
        self.assertTrue(any("só vai no `na`" in x for x in self.erros(oc)))

    def test_responsavel_e_so_a_pessoa(self):
        self.assertTrue(any("responsavel" in x for x in self.erros(ocorrencia_false(responsavel="agente"))))

    def test_trecho_no_evento_errado_volta_com_a_ref_certa(self):
        oc = ocorrencia_false()
        oc["citacoes"][1] = {"ref": "E0002", "trecho_literal": "deu 120 itens"}
        e = self.erros(oc)
        self.assertTrue(any("E0001 (linha 1 do eventos.jsonl)" in x for x in e), e)

    def test_trecho_que_nao_existe(self):
        oc = ocorrencia_false()
        oc["citacoes"][1] = {"ref": "E0001", "trecho_literal": "uma frase que ninguém disse"}
        self.assertTrue(any("nem em outro" in x and "linha 1" in x for x in self.erros(oc)))

    def test_trecho_longo_vazio_e_campo_a_mais(self):
        oc = ocorrencia_false()
        oc["citacoes"][1] = {"ref": "E0001", "trecho_literal": "x" * (jp.TRECHO_MAXIMO + 1)}
        self.assertTrue(any("passa de" in x for x in self.erros(oc)))
        oc["citacoes"][1] = {"ref": "E0001", "trecho_literal": " "}
        self.assertTrue(any("precisa do `trecho_literal`" in x for x in self.erros(oc)))
        oc["citacoes"][1] = {"ref": "E0001", "trecho_literal": "deu 120", "o_que_prova": "x"}
        self.assertTrue(any("{ref, trecho_literal}" in x for x in self.erros(oc)))
        self.assertTrue(any("fora do esquema" in x for x in self.erros(ocorrencia_false(caminho="x"))))

    def test_aspas_curvas_no_trecho_passam(self):
        self.ev[1]["texto"] = 'Beleza, pode seguir com "esse" total.'
        oc = ocorrencia_false(citacoes=[{"ref": "E0002", "trecho_literal": "pode seguir com “esse” total"}])
        self.assertEqual(self.erros(oc), [])

    def test_o_erro_nunca_traz_o_trecho(self):
        oc = ocorrencia_false()
        oc["citacoes"][1] = {"ref": "E0002", "trecho_literal": "deu 120 itens"}
        oc["clausula"] = "uma cláusula inventada pelo juiz, comprida o bastante"
        for x in self.erros(oc):
            self.assertNotIn("120 itens", x)
            self.assertNotIn("inventada", x)

    def test_arquivo_inteiro(self):
        pedidos = [APONTA, COMPS["pessoa-confere-antes-de-usar"]]
        j = {"esquema": jp.ESQUEMA_JULGAMENTO, "conversa": "c-1", "dimensao": "verificar", "leitura": "primeira",
             "versao_catalogo": VERSAO, "versao_juiz": jp.VERSAO_JUIZ,
             "julgamentos": [item(ocorrencia_false()), item(ocorrencia_na(), nome="pessoa-confere-antes-de-usar")]}
        self.assertEqual(jp.validar_arquivo(j, pedidos, self.ev, "verificar", "primeira", VERSAO), [])
        torto = copy.deepcopy(j)
        torto["julgamentos"] = [j["julgamentos"][0], j["julgamentos"][0],
                                item(ocorrencia_na(), nome="pessoa-descreve-o-pedido")]
        torto["leitura"] = "segunda"
        e = jp.validar_arquivo(torto, pedidos, self.ev, "verificar", "primeira", VERSAO)
        for esperado in ("leitura deve ser", "julgado duas vezes", "behavior fora do dossiê",
                         "pessoa-confere-antes-de-usar: falta o julgamento"):
            self.assertTrue(any(esperado in x for x in e), (esperado, e))
        self.assertTrue(jp.validar_arquivo([], pedidos, self.ev, "verificar", "primeira", VERSAO))


class SegundaLeitura(unittest.TestCase):
    def itens(self) -> list[dict]:
        nomes = sorted(COMPS)
        saida = [item(ocorrencia_false(), nome=nomes[0])]
        saida += [item(dict(ocorrencia_na(), veredito="true", motivo_na=None), nome=n) for n in nomes[1:4]]
        saida += [item(ocorrencia_na("lacuna"), nome=n) for n in nomes[4:7]]
        saida += [item(ocorrencia_na("sem_gatilho"), nome=n) for n in nomes[7:9]]
        saida += [item(ocorrencia_na("escopo"), nome=nomes[9])]
        return saida

    def test_todo_false_e_amostra_sem_o_na_sem_gatilho(self):
        nomes = sorted(COMPS)
        for conversa in ("c-1", "c-2", "c-3", "c-4"):
            esc = jp.escolher_segunda(conversa, self.itens())
            self.assertIn(nomes[0], esc)
            self.assertTrue(set(esc) & set(nomes[1:4]), "ao menos um `true`")
            self.assertTrue(set(esc) & set(nomes[4:7]), "ao menos um `na` que disparou")
            self.assertFalse(set(esc) & set(nomes[7:]), "o `na` sem gatilho não volta (F1)")
            self.assertEqual(esc, jp.escolher_segunda(conversa, self.itens()), "sem sorteio")

    def test_leitura_pela_regra_fixa(self):
        self.assertEqual(jp.leitura(item(ocorrencia_na(), ocorrencia_false())), "false")
        self.assertEqual(jp.leitura(item(ocorrencia_na(), ocorrencia_na())), "na")


class ImportadasDoJuiz(unittest.TestCase):
    """F2 da 7a: cada função importada existe e serve aos dados de pessoas (eventos com `id`, vereditos em texto)."""

    def test_existem(self):
        for nome in jp.IMPORTADAS_DO_JUIZ:
            self.assertTrue(callable(getattr(juiz, nome, None)), nome)

    def test_dobrar(self):
        self.assertEqual(juiz.dobrar(["true", "na"]), "true")
        self.assertEqual(juiz.dobrar(["na", "na"]), "na")
        self.assertEqual(juiz.dobrar(["true", "false"]), "false")

    def test_texto_visivel_de_um_evento_de_pessoas(self):
        e = conversa_curta()[1]
        self.assertEqual(juiz.texto_visivel(e), e["texto"])
        w = ev(4, "widget_pergunta", perguntas=[{"pergunta": "Assim?", "opcoes": [{"rotulo": "Sim"}],
                                                 "resposta": "Sim"}])
        self.assertIn("Assim?", juiz.texto_visivel(w))

    def test_linhas_do_evento_e_faixas_com_a_ref_do_id(self):
        longo = ev(5, "mensagem_pessoa", "palavra " * 9000, via="chat", etapa=2)
        linha, partes = juiz.linhas_do_evento(dict(longo, ref=longo["id"]))
        self.assertEqual(json.loads(linha)["ref"], "E0005")
        juntos = json.loads(linha)["texto"] + "".join(json.loads(p)["texto"] for p in partes)
        self.assertEqual(juntos, juiz.texto_visivel(longo))
        linhas = [juiz.linhas_do_evento(dict(e, ref=e["id"]))[0] for e in conversa_curta()]
        fx = juiz.faixas(linhas)
        self.assertEqual(sum(f["limit"] for f in fx), len(linhas))


# ------------------------------------------------------------------------------------------------ o selecionar

PROIBIDOS = {"nomes": ["Zuleica Quintanilha"], "usuarios": [], "emails": [], "organizacoes": []}


def transcricao(sessao: str, entrypoint: str, fala_extra: str | None = None, linha_nova: bool = False) -> list[dict]:
    linhas = med.conversa_ficticia()
    for l in linhas:
        if "sessionId" in l:
            l["sessionId"] = sessao
        l["entrypoint"] = entrypoint
    if fala_extra:
        linhas.insert(-2, med._user(30, fala_extra, entrypoint=entrypoint, sessionId=sessao))
    if linha_nova:
        linhas.insert(3, {"type": "tipo-de-linha-novo", "sessionId": sessao})
    return linhas


def sem_bep(sessao: str) -> list[dict]:
    return [med._user(1, "me ajuda com um texto", sessionId=sessao, entrypoint="cli"),
            med._assist(2, {"type": "text", "text": "Claro."}) | {"sessionId": sessao, "entrypoint": "cli"}]


class Selecionar(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="selecionar-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.raiz = self.tmp / "projects"
        self.saida = self.tmp / "saida"
        self.sal = b"sal-de-teste-do-selecionar"
        p = self.raiz / "projeto-a"
        self.ids = {k: f"{k}000000-1111-2222-3333-444455556666" for k in ("a", "b", "c", "d", "e", "f")}
        med.gravar_jsonl(p / f"{self.ids['a']}.jsonl",
                         transcricao(self.ids["a"], "cli", fala_extra="a Zuleica Quintanilha manda o arquivo"))
        med.gravar_jsonl(p / f"{self.ids['b']}.jsonl", transcricao(self.ids["b"], "sdk-cli"))
        med.gravar_jsonl(p / f"{self.ids['c']}.jsonl", sem_bep(self.ids["c"]))
        med.gravar_jsonl(p / f"{self.ids['d']}.jsonl", transcricao(self.ids["d"], "cli", linha_nova=True))
        med.gravar_jsonl(p / f"{self.ids['e']}.jsonl", transcricao(self.ids["e"], "cli"))
        self.fora = self.tmp / "sessao-1"
        med.gravar_jsonl(self.fora / f"{self.ids['e']}.jsonl", transcricao(self.ids["e"], "cli"))
        self.extra = self.tmp / "de-pasta"
        med.gravar_jsonl(self.extra / f"{self.ids['f']}.jsonl", transcricao(self.ids["f"], "cli"))

    def rodar(self, proibidos: dict = PROIBIDOS, **k):
        return rodar.selecionar(self.raiz, self.saida, proibidos, self.sal, k.get("excluir", []),
                                k.get("de", []))

    def gravadas(self) -> list[Path]:
        return sorted((self.saida / "conversas").glob("*.jsonl"))

    def test_perfil_da_sessao(self):
        p = self.raiz / "projeto-a"
        self.assertEqual(rodar.perfil_da_sessao(p / f"{self.ids['a']}.jsonl"), (True, True))
        self.assertEqual(rodar.perfil_da_sessao(p / f"{self.ids['b']}.jsonl"), (True, False))
        self.assertEqual(rodar.perfil_da_sessao(p / f"{self.ids['c']}.jsonl"), (False, True))

    def test_so_as_interativas_com_o_bep_e_o_formato_novo_pula(self):
        conta = self.rodar()
        self.assertEqual(conta["com_o_bep"], 4)
        self.assertEqual(conta["simuladas_fora"], 1)
        self.assertEqual(conta["formato_mudou"], 1)
        self.assertEqual(conta["gravada"], 2)
        self.assertEqual(len(self.gravadas()), 2)

    def test_grava_so_o_mascarado_pelo_hmac(self):
        self.rodar()
        nomes = {p.stem for p in self.gravadas()}
        self.assertEqual(nomes, {contrato.conversa_id(self.ids[k], self.sal) for k in ("a", "e")})
        for p in self.gravadas():
            conversa = contrato.ler_jsonl(p)
            self.assertEqual(contrato.validar_conversa(conversa), [])
            self.assertTrue(conversa[0]["mascara"]["aplicada"])
            self.assertEqual(conversa[0]["contexto"]["bep"], "sim")
            self.assertEqual(conversa[0]["aceite_ref"], rodar.ACEITE_DA_FASE_1)
            bruto = p.read_bytes().decode("utf-8")
            self.assertNotIn("Zuleica", bruto)
            self.assertNotIn("Quintanilha", bruto)

    def test_a_sobra_da_conferencia_pula_a_sessao_e_segue(self):
        proibidos = dict(PROIBIDOS, usuarios=["semana"])
        conta = self.rodar(proibidos)
        self.assertEqual(conta["parada_pela_conferencia"], 2)
        self.assertEqual(conta["gravada"], 0)
        self.assertEqual(self.gravadas(), [])

    def test_excluir_pasta_e_de_pasta(self):
        conta = self.rodar(excluir=[self.fora], de=[self.extra])
        self.assertEqual(conta["excluidas_pela_pasta"], 1)
        self.assertEqual({p.stem for p in self.gravadas()},
                         {contrato.conversa_id(self.ids[k], self.sal) for k in ("a", "f")})

    def test_na_tela_so_contagens(self):
        proibidos = self.tmp / "proibidos.json"
        proibidos.write_bytes(json.dumps(dict(PROIBIDOS, usuarios=["semana"])).encode("utf-8"))
        sal = self.tmp / "sal"
        sal.write_bytes(self.sal)
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(saida):
            codigo = rodar.main(["selecionar", "--raiz", str(self.raiz), "--saida", str(self.saida),
                                 "--proibidos", str(proibidos), "--sal", str(sal)])
        self.assertEqual(codigo, 1, "a sobra na conferência devolve 1")
        texto = saida.getvalue()
        for l in texto.splitlines():
            self.assertRegex(l, r"^[a-z_:A-Za-z]+: \d+$")
        for k, sid in self.ids.items():
            self.assertNotIn(sid, texto)
            self.assertNotIn(sid[:8], texto)
        self.assertNotIn("projeto-a", texto)
        self.assertNotIn("semana", texto)

    def test_lista_de_proibidos_so_com_as_quatro_chaves(self):
        ruim = self.tmp / "ruim.json"
        ruim.write_bytes(json.dumps({"nomes": [], "telefones": []}).encode("utf-8"))
        with self.assertRaises(SystemExit):
            rodar.ler_proibidos(ruim)
        vazio = self.tmp / "sal-vazio"
        vazio.write_bytes(b"\n")
        with self.assertRaises(SystemExit):
            rodar.ler_sal(vazio)


if __name__ == "__main__":
    unittest.main()

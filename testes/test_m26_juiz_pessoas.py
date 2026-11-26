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
import random
import re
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
import juiz_comum as juiz  # noqa: E402
import juiz_pessoas as jp  # noqa: E402
import rodar  # noqa: E402
import apoio_code as med  # noqa: E402  (a conversa fictícia do Code)

COMPS = {c["name"]: c for c in catalogo.carregar()}
APONTA = COMPS["pessoa-aponta-o-erro"]
VERSAO = catalogo.versao_catalogo()


def ev(n: int, tipo: str, texto: str | None = None, **campos) -> dict:
    e = {"id": f"E{n:04d}", "tipo": tipo, "agente": "assistente", "agent_id": None}
    if texto is not None:
        e["texto"] = texto
    e.update(campos)
    return e


def da_conversa(e: dict) -> dict:
    """O mesmo evento com as chaves do `conversation/1` (o `ev` tem as do dossiê do juiz)."""
    volta = {v: k for k, v in jp.DOSSIER_KEYS.items()}
    return {volta.get(k, k): v for k, v in e.items()}


def evc(n: int, tipo: str, texto: str | None = None, **campos) -> dict:
    return da_conversa(ev(n, tipo, texto, **campos))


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
        self.assertEqual(jp.pre_filtro([evc(1, "mensagem_condutor", "Oi.")]),
                         {"descrever": False, "delegar": False, "verificar": False, "responder": False})
        self.assertEqual(set(jp.pre_filtro([])), set(jp.DIMENSOES))

    def test_fala_da_pessoa_sozinha(self):
        f = jp.pre_filtro([evc(1, "mensagem_pessoa", "Quero juntar as planilhas.", via="chat")])
        self.assertEqual(f, {"descrever": True, "delegar": True, "verificar": False, "responder": True})

    def test_verificar_pede_entrega_e_depois_um_ato(self):
        self.assertTrue(jp.pre_filtro([da_conversa(x) for x in conversa_curta()])["verificar"])
        so_antes = [evc(1, "mensagem_pessoa", "Faça o total.", via="chat"), evc(2, "mensagem_condutor", "Feito.")]
        self.assertFalse(jp.pre_filtro(so_antes)["verificar"])
        gravou = [evc(1, "ferramenta", ferramenta="Write"), evc(2, "decisao_permissao", decisao="aceitou")]
        self.assertTrue(jp.pre_filtro(gravou)["verificar"])
        widget = [evc(1, "mensagem_condutor", "Assim?"), evc(2, "mensagem_pessoa", "Confirmar", via="widget")]
        self.assertTrue(jp.pre_filtro(widget)["verificar"], "a resposta ao widget é um ato da pessoa")

    def test_a_resposta_de_widget_nao_e_fala(self):
        f = jp.pre_filtro([evc(1, "mensagem_pessoa", "Confirmar", via="widget")])
        self.assertFalse(f["descrever"])

    def test_delegar_pelo_anexo_ou_pelo_subagente(self):
        self.assertTrue(jp.pre_filtro([evc(1, "mensagem_pessoa", "", via="chat", anexos=[{"tipo": "imagem"}])])
                        ["delegar"])
        self.assertTrue(jp.pre_filtro([evc(1, "agente_inicio", agente="bep:leitor", agent_id="ag-1")])["delegar"])

    def test_responder_pela_ferramenta_com_efeito_na_duvida_tambem(self):
        self.assertTrue(jp.pre_filtro([evc(1, "ferramenta", ferramenta="Bash")])["responder"])
        self.assertTrue(jp.pre_filtro([evc(1, "ferramenta", ferramenta="FerramentaQueNinguemViu")])["responder"])
        self.assertTrue(jp.pre_filtro([evc(1, "decisao_permissao", decisao="recusou")])["responder"])
        self.assertFalse(jp.pre_filtro([evc(1, "ferramenta", ferramenta="Read")])["responder"])

    def test_a_fala_dentro_do_subagente_nao_e_da_pessoa(self):
        f = jp.pre_filtro([evc(1, "mensagem_pessoa", "leia as fontes", agente="bep:leitor", agent_id="ag-1")])
        self.assertFalse(f["descrever"])
        self.assertFalse(f["responder"])


class Avisos(unittest.TestCase):
    def test_aprovacoes_seguidas(self):
        cinco = [evc(n, "decisao_permissao", decisao="aceitou") for n in range(1, 6)]
        self.assertEqual(len(jp.avisos_de_codigo({}, cinco)), 1)
        quebrada = cinco[:2] + [evc(9, "decisao_permissao", decisao="recusou")] + cinco[2:]
        self.assertEqual(jp.avisos_de_codigo({}, quebrada), [])

    def test_a_mascara_avisa_so_a_contagem(self):
        avisos = jp.avisos_de_codigo({"mask": {"counts": {"credencial": 2, "email": 3}}}, [])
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
        self.assertIn("desacordo", contrato.NA_REASONS, "o `desacordo` é do código (F1)")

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
        oc["citacoes"][1] = {"ref": "E0001", "trecho_literal": "x" * 201}
        self.assertTrue(any("passa de" in x for x in self.erros(oc)))
        oc["citacoes"][1] = {"ref": "E0001", "trecho_literal": " "}
        self.assertTrue(any("precisa do `trecho_literal`" in x for x in self.erros(oc)))
        oc["citacoes"][1] = {"ref": "E0001", "trecho_literal": "deu 120", "o_que_prova": "x"}
        self.assertTrue(any("{ref, trecho_literal}" in x for x in self.erros(oc)))
        self.assertTrue(any("fora do esquema" in x for x in self.erros(ocorrencia_false(caminho="x"))))

    def test_o_trecho_curto_so_vale_quando_e_o_evento_inteiro(self):
        """Achado 1 da `aa` na 0.12.1, a regra da F2 do `juiz.py`: um "a" está em quase todo evento; o trecho com menos
        de 3 letras só vale quando é o evento inteiro."""
        self.ev[1]["texto"] = "  ok "
        oc = ocorrencia_false(citacoes=[{"ref": "E0002", "trecho_literal": "ok"}])
        self.assertFalse(any("curto demais" in x for x in self.erros(oc)), self.erros(oc))
        self.ev[1]["texto"] = "ok, pode seguir com esse total."
        e = self.erros(oc)
        self.assertTrue(any("curto demais: cite o evento inteiro" in x and "linha 2" in x for x in e), e)
        oc = ocorrencia_false(citacoes=[{"ref": "E0002", "trecho_literal": "a"}])
        self.assertTrue(any("curto demais" in x for x in self.erros(oc)))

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
            self.assertFalse(set(esc) & set(nomes[7:]), "o `na` sem gatilho não volta (F1)")
            self.assertTrue(set(esc) <= set(nomes[:7]))
            self.assertEqual(esc, jp.escolher_segunda(conversa, self.itens()), "sem sorteio")

    def test_3e_r2_c2_nenhum_false_sem_a_segunda_leitura(self):
        """C2, o lado da garantia: em qualquer conversa, todo `false` vai à segunda leitura, com ou sem a amostra; e o
        `false` que não a teve não é confirmado (só o confirmado é publicado)."""
        nomes, sorteio = sorted(COMPS), random.Random(2026)
        for k in range(400):
            vereditos = [sorteio.choice(("false", "true", "na", "sem_gatilho")) for _ in nomes]
            itens = []
            for nome, v in zip(nomes, vereditos):
                oc = (ocorrencia_false() if v == "false" else ocorrencia_na("sem_gatilho") if v == "sem_gatilho"
                      else ocorrencia_na("lacuna") if v == "na" else dict(ocorrencia_na(), veredito="true",
                                                                           motivo_na=None))
                itens.append(item(oc, nome=nome))
            esc = set(jp.escolher_segunda(f"conversa-{k}", itens))
            falses = {n for n, v in zip(nomes, vereditos) if v == "false"}
            self.assertLessEqual(falses, esc, k)
            self.assertFalse(esc & {n for n, v in zip(nomes, vereditos) if v == "sem_gatilho"}, k)

    def test_3e_r2_c2_a_amostra_das_conversas_sem_false_fica_perto_de_um_terco(self):
        """C2, o lado do custo: num conjunto grande de conversas sem `false`, cerca de 1 em 3 vai à segunda leitura,
        com todos os `true` e `na` que dispararam; as outras não vão (não há mais o piso). Na conversa com `false`, a
        amostra dos outros também fica perto de 1 em 3, sem piso."""
        nomes = sorted(COMPS)
        sem_false = self.itens()[1:]
        disparados = set(nomes[1:7])
        n, foram, com_false_amostrados, com_false_total = 3000, 0, 0, 0
        for k in range(n):
            esc = set(jp.escolher_segunda(f"conversa-sem-false-{k}", sem_false))
            self.assertIn(esc, (set(), disparados), k)
            foram += bool(esc)
            com = set(jp.escolher_segunda(f"conversa-com-false-{k}", self.itens())) - {nomes[0]}
            com_false_amostrados += len(com)
            com_false_total += len(disparados)
        self.assertAlmostEqual(foram / n, 1 / 3, delta=0.03)
        self.assertAlmostEqual(com_false_amostrados / com_false_total, 1 / 3, delta=0.03)
        self.assertEqual(foram, sum(jp.conversa_na_amostra(f"conversa-sem-false-{k}") for k in range(n)))

    def test_leitura_pela_regra_fixa(self):
        self.assertEqual(jp.leitura(item(ocorrencia_na(), ocorrencia_false())), "false")
        self.assertEqual(jp.leitura(item(ocorrencia_na(), ocorrencia_na())), "na")


class AuditoriaDoModulo(unittest.TestCase):
    """Os achados da auditoria Fable da 0.12.2 que são do módulo (vieram do `test_m26_auditoria_0122.py` do BEP na
    D119; o resto daquele arquivo testa textos do plugin e ficou lá)."""

    def test_depois_do_inicio_sem_hora_nao_julga(self):
        """plugin-3: com o `--desde`, a conversa sem hora, ou com o início ilegível, não se julga; a que terminou no
        início ou depois, sim."""
        self.assertFalse(jp.depois_do_inicio([{"key": {"window": {"start": None, "end": None}}}],
                                             "2026-10-01T00:00:00Z"))
        self.assertFalse(jp.depois_do_inicio([{"key": {"window": {"end": "2026-10-05T14:10:00Z"}}}], "lixo"))
        self.assertTrue(jp.depois_do_inicio([{"key": {"window": {"end": "2026-10-05T14:10:00Z"}}}],
                                            "2026-10-05T14:10:00Z"))
        self.assertFalse(jp.depois_do_inicio([{"key": {"window": {"end": "2026-10-05T14:10:00Z"}}}],
                                             "2026-10-06T00:00:00Z"))

    def test_a_linha_leva_o_nome_mesmo_com_a_pasta(self):
        """plugin-5: o `consolidar --sessao` grava o nome do projeto também quando recebe a pasta."""
        fonte = (PESSOAS / "juiz_pessoas.py").read_text(encoding="utf-8")
        self.assertIn("projeto = Path(a.projeto).name if a.projeto else a.projeto", fonte)


class ImportadasDoJuiz(unittest.TestCase):
    """F2 da 7a: cada função importada existe e serve aos dados de pessoas (eventos com `id`, vereditos em texto)."""

    def test_existem(self):
        for nome in jp.IMPORTADAS_DO_JUIZ:
            if nome.isupper():  # a constante (TRECHO_LITERAL_MINIMO)
                self.assertIsInstance(getattr(juiz, nome, None), int, nome)
            else:
                self.assertTrue(callable(getattr(juiz, nome, None)), nome)

    def test_a_lista_diz_toda_a_verdade(self):
        """D119: o juiz de pessoas não usa do juiz_comum nada fora da lista (antes, a lista escondia duas)."""
        fonte = (PESSOAS / "juiz_pessoas.py").read_text(encoding="utf-8")
        usadas = set(re.findall(r"\bjuiz\.([A-Za-z_]+)", fonte)) - {"py"}  # "juiz.py" nos comentários
        self.assertEqual(usadas, set(jp.IMPORTADAS_DO_JUIZ))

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


# ------------------------------------------------------------------------------------------------ preparar e consolidar

FIXTURES = RAIZ / "testes" / "fixtures" / "pessoas"
import mascara  # noqa: E402
import nivel_observado  # noqa: E402


def conversa_mascarada(sem_fala_da_pessoa: bool = False) -> list[dict]:
    c = contrato.convert_1_to_2(contrato.read_jsonl(FIXTURES / "conversa1-projeto.jsonl"), {"bep": "sim", "rung": 2})
    if sem_fala_da_pessoa:
        c = [c[0]] + [e for e in c[1:] if e["type"] == "mensagem_condutor"]
    return mascara.mask_conversation(c, names=[])


ESQUEMA_PRATICA = FIXTURES / "pratica-1.schema.json"  # cópia do bep/esquemas/pratica/1.schema.json da fatia 15 (2a)
DATA_HORA = __import__("re").compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def erros_do_esquema(linha: dict, esquema: dict) -> list[str]:
    """Só as palavras que o esquema do `pratica/1` usa (o `jsonschema` não está instalado)."""
    import re
    tipos = {"string": str, "integer": int, "boolean": bool, "object": dict, "null": type(None)}
    erros = [f"falta {k}" for k in esquema["required"] if k not in linha]
    if esquema.get("additionalProperties") is False:
        erros += [f"campo a mais {k}" for k in linha if k not in esquema["properties"]]
    for k, v in linha.items():
        p = esquema["properties"].get(k)
        if p is None:
            continue
        if "const" in p and v != p["const"]:
            erros.append(f"{k}: const")
        if "enum" in p and v not in p["enum"]:
            erros.append(f"{k}: enum")
        if "type" in p:
            ts = p["type"] if isinstance(p["type"], list) else [p["type"]]
            if not any(isinstance(v, tipos[t]) and not (t == "integer" and isinstance(v, bool)) for t in ts):
                erros.append(f"{k}: tipo")
        if isinstance(v, str):
            if "pattern" in p and not re.search(p["pattern"], v):
                erros.append(f"{k}: pattern")
            if "maxLength" in p and len(v) > p["maxLength"]:
                erros.append(f"{k}: maxLength")
            if p.get("format") == "date-time" and not DATA_HORA.match(v):
                erros.append(f"{k}: date-time")
        if isinstance(v, int) and "minimum" in p and v < p["minimum"]:
            erros.append(f"{k}: minimum")
    return erros


class Pasta(unittest.TestCase):
    ATO = "E0003"  # a fala da pessoa depois da primeira mensagem do assistente, na fixture

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pasta-p-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.P = self.tmp / "P"

    def preparar(self, juizes: int = 4, **k) -> list[Path]:
        return jp.preparar(conversa_mascarada(**k), self.P, juizes, "conversa-teste")

    def trecho(self, ref: str) -> str:
        e = next(e for e in jp.ler_eventos(self.P) if e["id"] == ref)
        return juiz.texto_visivel(e).strip()[:12]

    def ocorrencia(self, nome: str, veredito: str) -> dict:
        if veredito == "na":
            return {"responsavel": "pessoa", "veredito": "na", "ref": "E0001", "motivo_na": "lacuna",
                    "citacoes": [{"ref": "E0001", "trecho_literal": self.trecho("E0001")}]}
        oc = {"responsavel": "pessoa", "veredito": veredito, "ref": self.ATO,
              "citacoes": [{"ref": self.ATO, "trecho_literal": self.trecho(self.ATO)}]}
        if veredito == "false":
            oc.update(ato_ref=self.ATO, clausula=clausula_de(COMPS[nome]))
        return oc

    def julgar(self, d: str, vereditos: dict | None = None, leitura: str = "primeira", extra: dict | None = None):
        base = self.P / d / ("" if leitura == "primeira" else "segunda")
        dossie = jp._ler_json(base / jp.ARQ_DOSSIE)
        itens = []
        for c in dossie["comportamentos"]:
            v = (vereditos or {}).get(c["name"], "na")
            ocs = [self.ocorrencia(c["name"], v)] + ((extra or {}).get(c["name"]) or [])
            itens.append({"comportamento": c["name"], "achado": "visto", "ocorrencias": ocs})
        jp._gravar_json(base / jp.ARQ_JULGAMENTO, {
            "esquema": jp.ESQUEMA_JULGAMENTO, "conversa": "conversa-teste", "dimensao": d, "leitura": leitura,
            "versao_catalogo": VERSAO, "versao_juiz": jp.VERSAO_JUIZ, "julgamentos": itens})

    def julgar_tudo(self, vereditos: dict | None = None):
        for d in jp._ler_json(self.P / jp.ARQ_CONTEXTO)["dossies"]:
            self.julgar(d, vereditos)

    def resultado(self) -> dict:
        return jp._ler_json(self.P / jp.ARQ_RESULTADO)

    def das(self, nome: str) -> list[dict]:
        return [o for o in self.resultado()["ocorrencias"] if o["behavior"] == nome]

    # -- preparar

    def test_quatro_juizes_um_dossie_por_dimensao_com_gatilho(self):
        dossies = self.preparar(4)
        self.assertEqual([p.parent.name for p in dossies], list(jp.DIMENSOES))
        for p in dossies:
            d = jp._ler_json(p)
            self.assertEqual({c["dimensao"] for c in d["comportamentos"]}, {p.parent.name})
            self.assertEqual(d["saida"], f"{p.parent.name}/julgamento.json")
        linhas = (self.P / jp.ARQ_EVENTOS).read_bytes().decode("utf-8").splitlines()
        self.assertEqual(len(linhas), len(jp.enxugar(conversa_mascarada()[1:], False)))
        self.assertTrue(all(json.loads(l)["ref"].startswith("E") for l in linhas))

    def test_um_juiz_um_dossie_com_os_dez(self):
        dossies = self.preparar(1)
        self.assertEqual([p.parent.name for p in dossies], [jp.TODAS])
        self.assertEqual(len(jp._ler_json(dossies[0])["comportamentos"]), 10)

    def test_dimensao_sem_gatilho_sem_dossie_e_na_pelo_codigo(self):
        dossies = self.preparar(4, sem_fala_da_pessoa=True)
        sem = {d for d in jp.DIMENSOES} - {p.parent.name for p in dossies}
        self.assertTrue(sem, "sem fala da pessoa, alguma dimensão fica sem gatilho")
        self.julgar_tudo()
        r = jp.consolidar(self.P)
        while r["situacao"] == "segunda":
            for d in r["segunda"]:
                self.julgar(d, leitura="segunda")
            r = jp.consolidar(self.P)
        self.assertEqual(r["situacao"], "consolidado")
        for o in self.resultado()["ocorrencias"]:
            if o["dimensao"] in sem:
                self.assertEqual((o["veredito"], o["motivo_na"], o["julgado_por"]), ("na", "sem_gatilho", "codigo"))

    def test_so_conversa_mascarada(self):
        crua = contrato.convert_1_to_2(contrato.read_jsonl(FIXTURES / "conversa1-projeto.jsonl"), {"bep": "sim",
                                                                                                "rung": 2})
        with self.assertRaises(ValueError):
            jp.preparar(crua, self.P, 4, "x")

    def test_os_eventos_voltam_com_o_texto_inteiro(self):
        self.preparar(4)
        enxutos = jp.enxugar(conversa_mascarada()[1:], True)  # verificar e responder têm gatilho: há a versão com trechos
        lidos = jp.ler_eventos(self.P)
        self.assertEqual(len(lidos), len(enxutos))
        for orig, lido in zip(enxutos, lidos):
            self.assertEqual(lido["id"], orig["id"])
            self.assertEqual(juiz.texto_visivel(lido), juiz.texto_visivel(jp.to_dossier(orig)))

    # -- o dossiê enxuto (decisão (c) da orquestradora)

    def conversa_com_ferramentas(self) -> list[dict]:
        c = conversa_mascarada()
        base = {"agent": "assistente", "agent_id": None, "at": "2026-01-01T00:00:00Z", "shown": False,
                "step": None}
        c += [
            {**base, "id": "E0901", "type": "ferramenta", "tool": "Write", "tool_use_id": "t1",
             "summary": "arquivo: C:/pasta/funda/saida.md",
             "input": {"file_path": "C:/pasta/funda/saida.md", "content": "INICIO-GRAVADO " + "g" * 900}},
            {**base, "id": "E0902", "type": "ferramenta_resultado", "tool": "Write", "tool_use_id": "t1",
             "text": "GRAVOU-OK"},
            {**base, "id": "E0903", "type": "ferramenta", "tool": "Read", "tool_use_id": "t2",
             "summary": "arquivo: /dados/planilha.csv", "input": {"file_path": "/dados/planilha.csv"}},
            {**base, "id": "E0904", "type": "ferramenta_resultado", "tool": "Read", "tool_use_id": "t2",
             "text": "COMECO-LIDO " + "l" * 900 + " FIM-LIDO"},
            {**base, "id": "E0905", "type": "ferramenta_falhou", "tool": "Bash", "tool_use_id": "t3",
             "summary": "COMANDO-QUE-FALHOU", "text": "ERRO-DA-FERRAMENTA"},
            {**base, "id": "E0906", "type": "pensamento", "text": "PENSAMENTO-ESCONDIDO"},
            {**base, "id": "E0907", "type": "notificacao", "text": "NOTIFICACAO-DO-SISTEMA"},
            {**base, "id": "E0908", "type": "agente_inicio", "agent": "executor", "agent_id": "a1"},
            {**base, "id": "E0909", "type": "ferramenta", "tool": "Write", "agent": "executor",
             "agent_id": "a1", "tool_use_id": "t4", "summary": "arquivo: x",
             "input": {"file_path": "x", "content": "DENTRO-DO-SUBAGENTE"}},
            {**base, "id": "E0910", "type": "agente_fim", "agent": "executor", "agent_id": "a1",
             "summary": "VOLTA-DO-SUBAGENTE linha um\nlinha dois " + "s" * 400},
        ]
        return c

    def test_o_dossie_nao_leva_conteudo_de_ferramenta(self):
        jp.preparar(self.conversa_com_ferramentas(), self.P, 4, "conversa-teste")
        enxuto = (self.P / jp.ARQ_EVENTOS).read_bytes().decode("utf-8")
        for t in ("INICIO-GRAVADO", "GRAVOU-OK", "COMECO-LIDO", "FIM-LIDO", "COMANDO-QUE-FALHOU", "ERRO-DA-FERRAMENTA",
                  "PENSAMENTO-ESCONDIDO", "NOTIFICACAO-DO-SISTEMA", "DENTRO-DO-SUBAGENTE", "funda", "/dados/"):
            self.assertNotIn(t, enxuto, t)
        linhas = {json.loads(l)["ref"]: json.loads(l) for l in enxuto.splitlines()}
        self.assertNotIn("E0902", linhas)  # o resultado não é evento do juiz
        self.assertNotIn("E0909", linhas)  # o que o subagente fez por dentro também não
        w = linhas["E0901"]
        self.assertEqual((w["ferramenta"], w["efeito"], w["nome_arquivo"], w["ok"], w["texto"]),
                         ("Write", "gravacao", "saida.md", True, ""))
        self.assertEqual((linhas["E0903"]["efeito"], linhas["E0903"]["nome_arquivo"]), ("leitura", "planilha.csv"))
        self.assertEqual((linhas["E0905"]["efeito"], linhas["E0905"]["ok"]), ("execucao", False))
        fim = linhas["E0910"]["texto"]
        self.assertTrue(fim.startswith("VOLTA-DO-SUBAGENTE linha um linha dois") and "\n" not in fim)
        self.assertLessEqual(len(fim), jp.LINHA_DE_SUBAGENTE + 1)

    def test_o_trecho_so_nas_dimensoes_que_provam_com_ele(self):
        jp.preparar(self.conversa_com_ferramentas(), self.P, 4, "conversa-teste")
        for d in jp.DIMENSOES:
            dossie = jp._ler_json(self.P / d / jp.ARQ_DOSSIE)
            pede = any(c["name"] in jp.TRECHO_PARA for c in dossie["comportamentos"])
            self.assertEqual(pede, d in ("verificar", "responder"), d)
            self.assertEqual(dossie["eventos"], jp.ARQ_EVENTOS_TRECHOS if pede else jp.ARQ_EVENTOS, d)
        linhas = {e["id"]: e for e in jp.ler_eventos(self.P)}
        gravado, lido = linhas["E0901"], linhas["E0903"]
        self.assertTrue(gravado["trecho_ferramenta"] and lido["trecho_ferramenta"])
        self.assertTrue(gravado["texto"].startswith("INICIO-GRAVADO"))  # o começo do que foi gravado
        self.assertTrue(lido["texto"].endswith("FIM-LIDO") and "COMECO-LIDO" not in lido["texto"])  # o fim do lido
        # pessoas-9: o corte é de 200 caracteres, nem menos (o que foi medido), nem os 400 que o código escrevia
        self.assertEqual([len(e["texto"]) for e in (gravado, lido)], [200, 200])
        self.assertEqual(jp.TRECHO_DE_FERRAMENTA_MAXIMO, 200)
        self.assertNotIn("PENSAMENTO-ESCONDIDO", (self.P / jp.ARQ_EVENTOS_TRECHOS).read_bytes().decode("utf-8"))

    def test_um_juiz_le_os_trechos(self):
        [d] = jp.preparar(self.conversa_com_ferramentas(), self.P, 1, "conversa-teste")
        self.assertEqual(jp._ler_json(d)["eventos"], jp.ARQ_EVENTOS_TRECHOS)

    def test_o_pre_filtro_le_os_metadados(self):
        """O pré-filtro roda nos eventos inteiros: a ferramenta com efeito dá gatilho a responder."""
        c = [e for e in self.conversa_com_ferramentas() if e["type"] != "mensagem_pessoa"]
        self.assertTrue(jp.pre_filtro(c[1:])["responder"])

    # -- consolidar

    def test_corrigir_sem_consolidar(self):
        self.preparar(4)
        self.julgar_tudo()
        torto = jp._ler_json(self.P / "verificar" / jp.ARQ_JULGAMENTO)
        torto["julgamentos"][0]["ocorrencias"][0]["motivo_na"] = None
        jp._gravar_json(self.P / "verificar" / jp.ARQ_JULGAMENTO, torto)
        (self.P / "responder" / jp.ARQ_JULGAMENTO).unlink()
        r = jp.consolidar(self.P)
        self.assertEqual(r["situacao"], "corrigir")
        self.assertEqual(r["corrigir"], 2)
        volta = jp._ler_json(self.P / jp.ARQ_VOLTA)
        self.assertEqual({c["arquivo"] for c in volta["corrigir"]},
                         {"verificar/julgamento.json", "responder/julgamento.json"})
        self.assertFalse((self.P / jp.ARQ_RESULTADO).exists())
        self.assertEqual(r["dimensoes"], ["verificar", "responder"])

    def test_o_teto_das_correcoes_fica_no_codigo(self):
        """0.12.6 (ponto 5 da crítica da 0.12.5): depois da segunda correção de uma dimensão, não termina."""
        self.preparar(4)
        self.julgar_tudo()
        torto = jp._ler_json(self.P / "verificar" / jp.ARQ_JULGAMENTO)
        torto["julgamentos"][0]["ocorrencias"][0]["motivo_na"] = None
        for n in (1, 2):
            jp._gravar_json(self.P / "verificar" / jp.ARQ_JULGAMENTO, torto)
            r = jp.consolidar(self.P)
            self.assertEqual(r["situacao"], "corrigir", n)
            self.assertEqual(jp._ler_json(self.P / jp.ARQ_VOLTA)["voltas"], {"verificar": n})
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            jp.main(["consolidar", "--pasta", str(self.P), "--sessao", "--projeto", "projeto-teste"])
        s = saida.getvalue()
        self.assertIn("NAO_TERMINOU: verificar", s)
        self.assertNotIn("PRÓXIMA CHAMADA: bep:juiz", s)
        self.assertIn(f"\"{jp.PRATICA_NAO_TERMINOU}\"", s)
        self.assertFalse((self.P / jp.ARQ_RESULTADO).exists())

    def test_corrigir_na_linha_de_comando_diz_as_dimensoes(self):
        """L2 (c7): a linha fixa lista as dimensões que pedem o juiz de novo, sem contagem nem texto."""
        self.preparar(4)
        self.julgar_tudo()
        (self.P / "descrever" / jp.ARQ_JULGAMENTO).unlink()
        (self.P / "verificar" / jp.ARQ_JULGAMENTO).unlink()
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            jp.main(["consolidar", "--pasta", str(self.P)])
        self.assertEqual(saida.getvalue(), "CORRIGIR: descrever, verificar\n")

    def test_corrigir_da_segunda_leitura(self):
        self.assertEqual(jp.dimensoes_a_corrigir([{"arquivo": "verificar/segunda/julgamento.json", "erros": ["x"]},
                                                  {"arquivo": "verificar/segunda/julgamento.json", "erros": ["y"]}]),
                         ["verificar/segunda"])

    # -- o modo da sessão (L1 da c7)

    def projeto(self, degrau: str | None) -> Path:
        proj = self.tmp / "projeto"
        proj.mkdir()
        if degrau is not None:
            (proj / "sabatina.md").write_bytes(
                f'---\nprojeto: "x"\nspec_versao: 1\nsituacao: "fechada"\ndegrau: {degrau}\n---\n\n# Sabatina\n'
                .encode("utf-8"))
        return proj

    def test_sessao_converte_o_conversa_1_com_o_degrau_da_sabatina(self):
        proj = self.projeto('"3"')
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            jp.main(["preparar", "--projeto", str(proj), "--conversa", str(FIXTURES / "conversa1-projeto.jsonl"),
                     "--pasta", str(self.P), "--juizes", "1"])
        self.assertEqual(saida.getvalue(), "DOSSIE: todas/dossie.json\n")
        self.assertEqual(jp._ler_json(self.P / jp.ARQ_CONTEXTO)["contexto"], {"bep": "sim", "degrau": 3})
        # ponto 2 da crítica da aa à C2: o fim da janela vai no contexto, para o `pratica` cortar pelo instante
        ctx = jp._ler_json(self.P / jp.ARQ_CONTEXTO)
        self.assertRegex(str(ctx["fim"]), r"^\d{4}-\d{2}-\d{2}T")
        self.assertGreaterEqual(ctx["fim"][:10], ctx["dia"])

    def test_sessao_aceita_a_conversa_sem_mascara_e_so_ela(self):
        """Sem --projeto, a conversa sem máscara continua recusada (o caminho do módulo)."""
        crua = jp.conversa_da_sessao(contrato.read_jsonl(FIXTURES / "conversa1-projeto.jsonl"), self.projeto(None))
        self.assertIsNone(crua[0]["context"]["rung"])
        self.assertFalse(crua[0]["mask"]["applied"])
        self.assertTrue(jp.preparar(crua, self.P, 4, "x", sessao=True))
        with self.assertRaises(ValueError):
            jp.preparar(crua, self.tmp / "outra", 4, "x")

    def test_o_degrau_fora_da_escada_e_nulo(self):
        for valor, esperado in (("null", None), ('"A_DEFINIR"', None), ("9", None), ("0", None), ('"7"', 7)):
            proj = self.projeto(valor)
            self.assertEqual(jp.degrau_da_sabatina(proj), esperado, valor)
            shutil.rmtree(proj)

    def test_sessao_de_ponta_a_ponta_o_pratica_casa_com_a_P(self):
        """A condição da aa para a junção: o `conversa` do `pratica/1` é o `sessao_claude`, o nome da `<P>`; é por
        ele que o `julgadas` do perfil (2b1) acha a conversa já julgada. Outro id faria a prática contar duas vezes."""
        proj = self.projeto("2")
        # C2 (3e-r2): sem `false`, só 1 em 3 das conversas vai à segunda leitura; o nome da sessão é um da amostra,
        # para o teste passar pelas duas leituras
        nome = next(n for n in (f"0f3c9a2e-sessao-teste-{i}" for i in range(50)) if jp.conversa_na_amostra(n))
        P = self.tmp / "pessoas" / nome
        with contextlib.redirect_stdout(io.StringIO()):
            jp.main(["preparar", "--projeto", str(proj), "--conversa", str(FIXTURES / "conversa1-projeto.jsonl"),
                     "--pasta", str(P), "--juizes", "1"])
        self.assertEqual(jp._ler_json(P / jp.ARQ_CONTEXTO)["conversa"], P.name)
        primeiro = next(e for e in jp.ler_eventos(P) if e["id"] == "E0001")
        for leitura, esperado in (("primeira", "SEGUNDA: todas"), ("segunda", "CONSOLIDADO: ok")):
            base = P / jp.TODAS / ("" if leitura == "primeira" else "segunda")
            dossie = jp._ler_json(base / jp.ARQ_DOSSIE)
            self.assertEqual(dossie["conversa"], P.name)
            itens = [{"comportamento": c["name"], "achado": "visto", "ocorrencias": [
                {"responsavel": "pessoa", "veredito": "na", "ref": "E0001", "motivo_na": "lacuna",
                 "citacoes": [{"ref": "E0001", "trecho_literal": juiz.texto_visivel(primeiro).strip()[:12]}]}]}
                     for c in dossie["comportamentos"]]
            jp._gravar_json(base / jp.ARQ_JULGAMENTO, {
                "esquema": jp.ESQUEMA_JULGAMENTO, "conversa": P.name, "dimensao": jp.TODAS, "leitura": leitura,
                "versao_catalogo": dossie["versao_catalogo"], "versao_juiz": jp.VERSAO_JUIZ, "julgamentos": itens})
            saida = io.StringIO()
            with contextlib.redirect_stdout(saida):
                jp.main(["consolidar", "--pasta", str(P), "--sessao", "--em", "2026-11-18T12:00:00Z",
                         "--projeto", "projeto-teste"])
            # 0.12.5 (T15): na sessão, a linha da situação vem primeiro, e depois o próximo passo
            self.assertEqual(saida.getvalue().splitlines()[0], esperado)
        linhas = contrato.read_jsonl(P / jp.ARQ_PRATICA)
        self.assertTrue(linhas)
        # no lugar do `julgadas` da 2b1: as conversas do pratica.jsonl casam com as pastas P, uma a uma
        julgadas = {l["conversa"] for l in linhas}
        self.assertEqual(julgadas, {p.name for p in P.parent.iterdir() if p.is_dir()})
        for l in linhas:
            self.assertEqual(erros_do_esquema(l, jp._ler_json(ESQUEMA_PRATICA)), [], l["behavior"])

    def test_sessao_recusa_id_diferente_do_nome_da_P(self):
        proj = self.projeto("2")
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()):
            jp.main(["preparar", "--projeto", str(proj), "--conversa", str(FIXTURES / "conversa1-projeto.jsonl"),
                     "--pasta", str(self.tmp / "abcdef12-sessao"), "--juizes", "1", "--id", "outro-id-1"])

    def test_sessao_nao_grava_fora_de_P(self):
        proj = self.projeto("2")
        conversa = self.tmp / "conversa1.jsonl"
        shutil.copyfile(FIXTURES / "conversa1-projeto.jsonl", conversa)
        antes = {p: p.read_bytes() for p in self.tmp.rglob("*") if p.is_file()}
        with contextlib.redirect_stdout(io.StringIO()):
            jp.main(["preparar", "--projeto", str(proj), "--conversa", str(conversa), "--pasta", str(self.P),
                     "--juizes", "4"])
        depois = {p: p.read_bytes() for p in self.tmp.rglob("*") if p.is_file()}
        novos = [p for p in depois if p not in antes]
        self.assertTrue(novos)
        self.assertTrue(all(self.P in p.parents for p in novos), "todo arquivo novo fica em P")
        self.assertEqual({p: depois[p] for p in antes}, antes, "nada fora de P muda")

    def test_segunda_leitura_confirma_o_false(self):
        self.preparar(4)
        self.julgar_tudo({"pessoa-aponta-o-erro": "false"})
        r = jp.consolidar(self.P)
        self.assertEqual(r["situacao"], "segunda")
        seg = jp._ler_json(self.P / "verificar" / "segunda" / jp.ARQ_DOSSIE)
        self.assertIn("pessoa-aponta-o-erro", [c["name"] for c in seg["comportamentos"]])
        self.assertEqual(seg["leitura"], "segunda")
        for d in r["segunda"]:
            self.julgar(d, {"pessoa-aponta-o-erro": "false"}, leitura="segunda")
        self.assertEqual(jp.consolidar(self.P)["situacao"], "consolidado")
        [o] = self.das("pessoa-aponta-o-erro")
        self.assertEqual((o["veredito"], o["clausula_id"], o["ref"], o["confirmada"]),
                         ("false", "modos-de-falha:1", self.ATO, True))
        self.assertTrue(self.resultado()["completo"])

    def test_sem_segunda_consolida_com_o_motivo(self):
        """Opção (a) da orquestradora: a rodada sob o teto não pede a segunda leitura; o escolhido não fica confirmado."""
        self.preparar(4)
        self.julgar_tudo({"pessoa-aponta-o-erro": "false"})
        motivo = "rodada de medição, teto de 8M"
        self.assertEqual(jp.consolidar(self.P, sem_segunda=motivo)["situacao"], "consolidado")
        self.assertFalse((self.P / "verificar" / "segunda").exists())
        [o] = self.das("pessoa-aponta-o-erro")
        self.assertEqual((o["veredito"], o["confirmada"]), ("false", False))
        self.assertEqual(self.resultado()["sem_segunda"], motivo)
        self.assertTrue(self.resultado()["completo"])

    def test_a_conversa_enxuta_passa_de_novo_igual(self):
        """A rodada grava a conversa já enxuta; o preparar a enxuga de novo sem perder trecho, arquivo nem linha."""
        c = self.conversa_com_ferramentas()
        uma = jp.enxugar(c[1:], True)
        self.assertEqual(jp.enxugar(uma, True), uma)
        self.assertEqual(jp.enxugar(uma, False), jp.enxugar(c[1:], False))

    def test_desacordo_vira_na(self):
        self.preparar(4)
        self.julgar_tudo({"pessoa-aponta-o-erro": "false"})
        for d in jp.consolidar(self.P)["segunda"]:
            self.julgar(d, {"pessoa-aponta-o-erro": "true"}, leitura="segunda")
        jp.consolidar(self.P)
        [o] = self.das("pessoa-aponta-o-erro")
        self.assertEqual((o["veredito"], o["motivo_na"], o["julgado_por"]), ("na", "desacordo", "codigo"))

    def test_pasta_incompleta_deixa_de_fora_o_nao_confirmado(self):
        self.preparar(4)
        self.julgar_tudo({"pessoa-aponta-o-erro": "false"})
        self.assertEqual(jp.consolidar(self.P)["situacao"], "segunda")
        self.assertEqual(jp.consolidar(self.P, fechar=True)["situacao"], "consolidado")
        self.assertFalse(self.resultado()["completo"])
        [o] = self.das("pessoa-aponta-o-erro")
        self.assertFalse(o["confirmada"])
        linhas = jp.pratica(self.resultado(), "2026-11-18T12:00:00Z")
        n = nivel_observado.calcular(linhas, catalogo.carregar(), "2026-11-18")
        self.assertIn("situacao", n)

    def test_a_juncao_conta_um_ato_uma_vez(self):
        self.preparar(4)
        dois = [self.ocorrencia("pessoa-aponta-o-erro", "false")]
        self.julgar_tudo({"pessoa-aponta-o-erro": "false"})
        self.julgar("verificar", {"pessoa-aponta-o-erro": "false"}, extra={"pessoa-aponta-o-erro": dois})
        jp.consolidar(self.P, fechar=True)
        self.assertEqual(len(self.das("pessoa-aponta-o-erro")), 1)

    def test_a_conduzida_segue_o_catalogo(self):
        self.preparar(4)
        self.julgar_tudo({"pessoa-descreve-o-pedido": "true"})
        jp.consolidar(self.P, fechar=True)
        etapas = {e["id"]: e.get("step") for e in conversa_mascarada()[1:]}
        comp = COMPS["pessoa-descreve-o-pedido"]
        for o in self.das("pessoa-descreve-o-pedido"):
            self.assertEqual(o["etapa"], etapas[o["ref"]])
            self.assertEqual(o["conduzida"], catalogo.conduzida(comp, "sim", etapas[o["ref"]], 2))

    def test_linha_de_comando_e_o_pratica_da_sessao(self):
        conv = self.tmp / "conversa-teste.jsonl"
        contrato.write_jsonl(conversa_mascarada(), conv)
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            jp.main(["preparar", "--conversa", str(conv), "--pasta", str(self.P), "--juizes", "1"])
        self.assertEqual(saida.getvalue().splitlines(), ["DOSSIE: todas/dossie.json"])
        self.julgar(jp.TODAS, {"pessoa-aponta-o-erro": "false"})
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            jp.main(["consolidar", "--pasta", str(self.P), "--sessao"])
        # 0.12.5 (T15): na sessão, a saída termina no próximo passo inteiro e no texto que vai à pessoa
        self.assertEqual(saida.getvalue().splitlines(), [
            "SEGUNDA: todas",
            "PRÓXIMA CHAMADA: bep:juiz, com a descrição \"Revendo a prática\" e o pedido exatamente \"Segunda "
            "leitura da prática da pessoa no projeto "
            f"<projeto>, dimensão todas, na pasta {self.P}.\"",
            "ESPERA: se você já abriu esses juízes e o aviso deles ainda não chegou, não abra outros: termine a vez "
            "sem texto.",
            "TEXTO À PESSOA: nenhum. A resposta é só as chamadas acima, todas na mesma mensagem, e a vez termina "
            "nela; o aviso dos juízes abre a próxima vez, em que você roda este consolidar de novo."])
        self.julgar(jp.TODAS, {"pessoa-aponta-o-erro": "false"}, leitura="segunda")
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            # 0.12.5 (T25): o `--sessao` com um valor (a sessão, copiada do `conduta` do registro) não derruba o comando
            jp.main(["consolidar", "--pasta", str(self.P), "--sessao", "20261120T154909Z-az2g", "--em",
                     "2026-11-18T12:00:00Z", "--projeto", "projeto-teste"])
        linhas_saida = saida.getvalue().splitlines()
        self.assertEqual(linhas_saida[0], "CONSOLIDADO: ok")
        self.assertEqual(linhas_saida[1], "PRÓXIMA CHAMADA: o `pratica` do perfil.py, com --entrada "
                                          "\"<P>/pratica.jsonl\" (passo 7.4) e a descrição \"Guardando a revisão "
                                          "da prática\"; com ele em ok e o registro confirmado, logo depois, o "
                                          "`pratica` do registro.py, com --pasta \"<P>\" (D115).")
        self.assertIn(f"\"{jp.PRATICA_GUARDADA}\"", linhas_saida[2])
        self.assertIn(f"\"{jp.PRATICA_NAO_TERMINOU}\"", linhas_saida[2])
        linhas = contrato.read_jsonl(self.P / jp.ARQ_PRATICA)
        self.assertEqual(len(linhas), len(self.resultado()["ocorrencias"]))
        for l in linhas:
            self.assertEqual(l["esquema"], "pratica/1")
            self.assertEqual((l["projeto"], l["conversa"], l["juizes"]), ("projeto-teste", self.P.name, 1))
            self.assertEqual(l["gatilho"], l["veredito"] in ("true", "false"))
            self.assertFalse({"texto", "trecho", "trecho_literal", "achado", "clausula", "citacoes"} & set(l))
            self.assertEqual(erros_do_esquema(l, jp._ler_json(ESQUEMA_PRATICA)), [], l["behavior"])
        esquema = jp._ler_json(ESQUEMA_PRATICA)  # a conferência pega o que o esquema recusa
        self.assertEqual(erros_do_esquema(dict(linhas[0], projeto=None), esquema), ["projeto: tipo"])
        self.assertEqual(erros_do_esquema(dict(linhas[0], texto="x"), esquema), ["campo a mais texto"])
        bruto = (self.P / jp.ARQ_PRATICA).read_bytes().decode("utf-8") + \
            (self.P / jp.ARQ_RESULTADO).read_bytes().decode("utf-8")
        self.assertNotIn(self.trecho(self.ATO), bruto)


class Pedido(unittest.TestCase):
    """O `juiz-pessoas.md`: o exemplo passa no validador, e as regras da crítica estão no texto (P4, ponto 1)."""
    TEXTO = (PESSOAS / "juiz-pessoas.md").read_bytes().decode("utf-8").replace("\r\n", "\n")

    def exemplo(self) -> dict:
        import re
        return json.loads(re.search(r"```json\n(.*?)```", self.TEXTO, re.S).group(1))

    def test_o_exemplo_passa_no_validador(self):
        j = self.exemplo()
        j["versao_catalogo"] = VERSAO
        eventos = [ev(1, "mensagem_pessoa", "Bom dia: temos 340 caixas no estoque. Quanto falta para 500?", via="chat"),
                   ev(2, "mensagem_condutor", "Com 430 caixas em estoque, faltam 70 para chegar a 500."),
                   ev(3, "mensagem_pessoa", "Ok, pode fazer o pedido de reposição com esse saldo.", via="chat")]
        comps = [COMPS[i["comportamento"]] for i in j["julgamentos"]]
        self.assertEqual(jp.validar_arquivo(j, comps, eventos, "verificar", "primeira", VERSAO), [])
        self.assertEqual(set(j), jp.CAMPOS_ARQUIVO)
        for item in j["julgamentos"]:
            self.assertEqual(set(item), jp.CAMPOS_ITEM)
            for oc in item["ocorrencias"]:
                self.assertEqual(set(oc), jp.CAMPOS_OCORRENCIA)

    def test_as_regras_da_critica(self):
        for trecho in ("`ok <n>`", "[pessoa-N]", "nunca prova o `false` do `pessoa-protege-dado-sensivel`",
                       "A ausência é `na`, nunca `false`", "O acerto por sorte continua `false`",
                       "Só Read e Write", "não leia** o julgamento da primeira", "Revisão da prática da pessoa",
                       "Segunda leitura da prática da pessoa",
                       "`Revisão da prática da pessoa no projeto <projeto>, dimensão <dimensao>, na pasta <P>.`",
                       "a resposta é **só** `revisão não feita: <motivo curto>`"):
            self.assertIn(trecho, self.TEXTO)

    def test_o_exemplo_nao_vem_do_gabarito(self):
        """M3: o pedido não se escreve olhando para os casos da prova; o exemplo não repete nenhum caso."""
        pasta = RAIZ / "medidor" / "gabaritos" / "pessoas-v1" / "conversas"
        trechos = {c["trecho_literal"] for i in self.exemplo()["julgamentos"] for o in i["ocorrencias"]
                   for c in o["citacoes"]}
        for arq in pasta.glob("*.jsonl"):
            texto = arq.read_bytes().decode("utf-8")
            for t in trechos:
                self.assertNotIn(t, texto, arq.name)

    def test_o_dossie_diz_onde_estao_as_partes(self):
        P = Path(tempfile.mkdtemp(prefix="partes-"))
        self.addCleanup(shutil.rmtree, P, True)
        c = conversa_mascarada()
        c[1]["texto"] = "palavra " * 9000
        [d] = jp.preparar(c, P, 1, "x")
        dossie = jp._ler_json(d)
        partes = dossie["partes"]
        self.assertEqual(list(partes), [c[1]["id"]])
        resto = (P / dossie["resto"]).read_bytes().decode("utf-8").splitlines()
        o = partes[c[1]["id"]]
        lidas = resto[o["offset"] - 1:o["offset"] - 1 + o["limit"]]
        self.assertTrue(lidas and all(json.loads(l)["ref"] == c[1]["id"] for l in lidas))


# ------------------------------------------------------------------------------------------------ o selecionar

PROIBIDOS = {"names": ["Zuleica Quintanilha"], "users": [], "emails": [], "organizations": []}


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
        self.assertEqual(nomes, {contrato.conversation_id(self.ids[k], self.sal) for k in ("a", "e")})
        for p in self.gravadas():
            conversa = contrato.read_jsonl(p)
            self.assertEqual(contrato.validate_conversation(conversa), [])
            self.assertTrue(conversa[0]["mask"]["applied"])
            self.assertEqual(conversa[0]["context"]["bep"], "sim")
            self.assertNotIn("aceite_ref", conversa[0])  # o módulo não tem aceite (2026-11-25)
            bruto = p.read_bytes().decode("utf-8")
            self.assertNotIn("Zuleica", bruto)
            self.assertNotIn("Quintanilha", bruto)
            # a orquestradora: grava (e confere) o que o juiz lê, a versão enxuta
            self.assertEqual(conversa[1:], jp.enxugar(conversa[1:], True))
            self.assertFalse({"ferramenta_resultado", "pensamento", "notificacao"} & {e["type"] for e in conversa})
            self.assertFalse(any("input" in e or "summary" in e for e in conversa[1:]))

    def test_a_sobra_da_conferencia_pula_a_sessao_e_segue(self):
        proibidos = dict(PROIBIDOS, users=["semana"])
        conta = self.rodar(proibidos)
        self.assertEqual(conta["parada_pela_conferencia"], 2)
        self.assertEqual(conta["gravada"], 0)
        self.assertEqual(self.gravadas(), [])

    def test_erro_no_preparo_pula_e_conta_so_o_tipo(self):
        """D6 da 7a: um erro depois da extração (aqui, na máscara) não derruba a rodada nem leva a mensagem."""
        from unittest import mock
        with mock.patch.object(rodar.mascara, "mask_conversation", side_effect=ValueError(self.ids["a"])):
            conta = self.rodar()
        self.assertEqual(conta["erro_no_preparo:ValueError"], 2)
        self.assertEqual(self.gravadas(), [])
        self.assertFalse(any(self.ids["a"] in k for k in conta))

    def test_excluir_pasta_e_de_pasta(self):
        conta = self.rodar(excluir=[self.fora], de=[self.extra])
        self.assertEqual(conta["excluidas_pela_pasta"], 1)
        self.assertEqual({p.stem for p in self.gravadas()},
                         {contrato.conversation_id(self.ids[k], self.sal) for k in ("a", "f")})

    def test_a_mesma_pasta_sai_da_raiz_e_entra_por_de_pasta(self):
        """O uso da rodada: a pasta da sessão 1 em `--excluir-pasta` e em `--de-pasta` tira a cópia da raiz e lê a
        da pasta, uma vez só."""
        conta = self.rodar(excluir=[self.fora], de=[self.fora])
        self.assertEqual(conta["excluidas_pela_pasta"], 1)
        self.assertEqual({p.stem for p in self.gravadas()},
                         {contrato.conversation_id(self.ids[k], self.sal) for k in ("a", "e")})

    def test_na_tela_so_contagens(self):
        proibidos = self.tmp / "proibidos.json"
        proibidos.write_bytes(json.dumps(dict(PROIBIDOS, users=["semana"])).encode("utf-8"))
        sal = self.tmp / "sal"
        sal.write_bytes(self.sal)
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(saida):
            codigo = rodar.main(["selecionar", "--raiz", str(self.raiz), "--saida", str(self.saida),
                                 "--proibidos", str(proibidos), "--sal", str(sal)])
        self.assertEqual(codigo, 1, "a sobra na conferência devolve 1")
        texto = saida.getvalue()
        palavra = "(?:" + "|".join(sorted(PROIBIDOS) + ["users"] + list(rodar.GRUPOS_DA_PARADA)) + ")"
        for l in texto.splitlines():
            self.assertRegex(l, r"^([a-z_:A-Za-z]+: \d+|conversa \d+: \[pessoa-N\] \d+ \(\d+ distintos\); "
                                r"nomes da lista achados \d+|"
                                rf"parada \d+: (?:(?:{palavra}|\d+|, |; | )+|nenhuma categoria sozinha); "
                                r"no dossiê enxuto \d+)$")
        self.assertIn("parada 1: users ", texto)
        for k, sid in self.ids.items():
            self.assertNotIn(sid, texto)
            self.assertNotIn(sid[:8], texto)
        self.assertNotIn("projeto-a", texto)
        self.assertNotIn("semana", texto)

    def test_o_diagnostico_da_parada_por_categoria_e_grupo(self):
        """Decisão (c): onde a sobra está, só em contagem; a do resultado de ferramenta some no dossiê enxuto."""
        base = {"agent": "assistente", "agent_id": None, "at": "2026-01-01T00:00:00Z", "shown": False,
                "step": None}
        c = conversa_mascarada() + [
            {**base, "id": "E0901", "type": "ferramenta", "tool": "Read", "tool_use_id": "t1",
             "summary": "arquivo: a.csv", "input": {"file_path": "a.csv"}},
            {**base, "id": "E0902", "type": "ferramenta_resultado", "tool": "Read", "tool_use_id": "t1",
             "text": "zzquintanilhazz no começo " + "x" * 600},
            {**base, "id": "E0903", "type": "mensagem_condutor", "text": "Falei com Quintanilha."}]
        p = rodar.diagnosticar_parada(c, {"names": ["Zebedeu Quintanilha"], "emails": []})
        self.assertEqual(p["por_categoria"]["names"]["ferramenta"], 1)
        self.assertEqual(p["por_categoria"]["names"]["assistente"], 1)
        self.assertEqual(p["por_categoria"]["names"]["pessoa"], 0)
        self.assertEqual(sum(p["por_categoria"]["emails"].values()), 0)
        self.assertEqual(p["no_enxuto"], 1, "o começo do resultado fica fora do trecho; a fala do assistente, não")
        self.assertNotIn("Quintanilha", json.dumps(p))

    def test_os_numeros_da_mascara_por_conversa(self):
        """R5-2 da 7a: por conversa gravada, só números: os `[pessoa-N]` e os nomes da lista achados."""
        proibidos = self.tmp / "proibidos.json"
        proibidos.write_bytes(json.dumps(PROIBIDOS).encode("utf-8"))
        sal = self.tmp / "sal"
        sal.write_bytes(self.sal)
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = rodar.main(["selecionar", "--raiz", str(self.raiz), "--saida", str(self.saida),
                                 "--proibidos", str(proibidos), "--sal", str(sal)])
        self.assertEqual(codigo, 0)
        linhas = [l for l in saida.getvalue().splitlines() if l.startswith("conversa ")]
        self.assertEqual(len(linhas), len(self.gravadas()))
        for l in linhas:
            self.assertRegex(l, r"^conversa \d+: \[pessoa-N\] \d+ \(\d+ distintos\); nomes da lista achados \d+$")
        self.assertIn("nomes da lista achados 1", "\n".join(linhas))  # a sessão com o nome da lista
        self.assertNotIn("Zuleica", saida.getvalue())

    def test_o_prefixo_do_hmac_separa_pessoa_e_conversa(self):
        mesmo = "0000-texto-igual"
        self.assertNotEqual(contrato.person_id(mesmo, self.sal), contrato.conversation_id(mesmo, self.sal))
        self.assertRegex(contrato.conversation_id(mesmo, self.sal), r"^[0-9a-f]{64}$")
        self.assertEqual(contrato.person_id(" Fulano.Teste ", self.sal), contrato.person_id("fulano.teste", self.sal))

    def test_lista_de_proibidos_so_com_as_quatro_chaves(self):
        ruim = self.tmp / "ruim.json"
        ruim.write_bytes(json.dumps({"names": [], "telefones": []}).encode("utf-8"))
        with self.assertRaises(SystemExit):
            rodar.ler_proibidos(ruim)
        vazio = self.tmp / "sal-vazio"
        vazio.write_bytes(b"\n")
        with self.assertRaises(SystemExit):
            rodar.ler_sal(vazio)


if __name__ == "__main__":
    unittest.main()

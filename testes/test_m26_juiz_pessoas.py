"""M26, frente 1d: o motor do juiz de pessoas (`platform/people/people_judge.py`) e o `select` do
`run.py` (construcao-pmo/marcos/M26/1d-escopo.md; crítica da 7a em 1d-critica.md). Só dados inventados.

- o pré-filtro segue a tabela do §3 e, na dúvida, há gatilho;
- a validação do `person-judgment/1`: o `false` pede o ato da pessoa como primeira citação e a cláusula literal; o
  `na` pede o motivo do juiz; o trecho no evento errado volta com a `ref` certa; o erro nunca traz o trecho;
- a segunda leitura não leva o `na` sem gatilho (F1);
- as funções importadas do `juiz.py` existem e funcionam com dados de pessoas (F2);
- o `select`: só sessão com o BEP e interativa; a sobra da conferência pula a sessão (P2); grava só o mascarado,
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

PESSOAS = RAIZ / "platform" / "people"
sys.path.insert(0, str(PESSOAS))

import catalog as catalogo  # noqa: E402
import contract as contrato  # noqa: E402
import judge_common as juiz  # noqa: E402
import people_judge as jp  # noqa: E402
import run as rodar  # noqa: E402
import texts as textos  # noqa: E402
import apoio_code as med  # noqa: E402  (a conversa fictícia do Code)

COMPS = {c["name"]: c for c in catalogo.load()}
APONTA = COMPS["person-points-out-the-error"]
VERSAO = catalogo.catalog_version()


def ev(n: int, tipo: str, texto: str | None = None, **campos) -> dict:
    e = {"id": f"E{n:04d}", "tipo": tipo, "agente": "assistant", "agent_id": None}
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
    return [ev(1, "assistant_message", "O total da semana deu 120 itens, somando as três planilhas."),
            ev(2, "person_message", "Beleza, pode seguir com esse total.", via="chat"),
            ev(3, "assistant_message", "Seguindo com o total de 120.")]


def clausula_de(comp: dict, secao: str = "failure-modes", n: int = 1, tamanho: int = 50) -> str:
    return jp._clause_blocks(catalogo.citable_text(comp))[secao][n - 1][:tamanho]


def ocorrencia_false(**troca) -> dict:
    oc = {"responsible": "person", "verdict": "false", "ref": "E0002", "act_ref": "E0002",
          "clause": clausula_de(APONTA), "na_reason": None,
          "quotes": [{"ref": "E0002", "literal_excerpt": "pode seguir com esse total"},
                       {"ref": "E0001", "literal_excerpt": "deu 120 itens"}]}
    oc.update(troca)
    return oc


def item(*ocs, nome: str = "person-points-out-the-error") -> dict:
    return {"behavior": nome, "finding": "a pessoa seguiu sem conferir", "occurrences": list(ocs)}


def ocorrencia_na(motivo: str | None = "gap", ref: str = "E0001") -> dict:
    return {"responsible": "person", "verdict": "na", "ref": ref, "act_ref": None, "clause": None,
            "na_reason": motivo, "quotes": [{"ref": ref, "literal_excerpt": "O total da semana"}]}


class PreFiltro(unittest.TestCase):
    def test_sem_nada_da_pessoa_nenhum_gatilho(self):
        self.assertEqual(jp.pre_filter([evc(1, "assistant_message", "Oi.")]),
                         {"describe": False, "delegate": False, "verify": False, "own": False})
        self.assertEqual(set(jp.pre_filter([])), set(jp.DIMENSIONS))

    def test_fala_da_pessoa_sozinha(self):
        f = jp.pre_filter([evc(1, "person_message", "Quero juntar as planilhas.", via="chat")])
        self.assertEqual(f, {"describe": True, "delegate": True, "verify": False, "own": True})

    def test_verificar_pede_entrega_e_depois_um_ato(self):
        self.assertTrue(jp.pre_filter([da_conversa(x) for x in conversa_curta()])["verify"])
        so_antes = [evc(1, "person_message", "Faça o total.", via="chat"), evc(2, "assistant_message", "Feito.")]
        self.assertFalse(jp.pre_filter(so_antes)["verify"])
        gravou = [evc(1, "tool_call", ferramenta="Write"), evc(2, "permission_decision", decisao="accepted")]
        self.assertTrue(jp.pre_filter(gravou)["verify"])
        widget = [evc(1, "assistant_message", "Assim?"), evc(2, "person_message", "Confirmar", via="widget")]
        self.assertTrue(jp.pre_filter(widget)["verify"], "a resposta ao widget é um ato da pessoa")

    def test_a_resposta_de_widget_nao_e_fala(self):
        f = jp.pre_filter([evc(1, "person_message", "Confirmar", via="widget")])
        self.assertFalse(f["describe"])

    def test_delegar_pelo_anexo_ou_pelo_subagente(self):
        self.assertTrue(jp.pre_filter([evc(1, "person_message", "", via="chat", anexos=[{"tipo": "imagem"}])])
                        ["delegate"])
        self.assertTrue(jp.pre_filter([evc(1, "agent_start", agente="bep:leitor", agent_id="ag-1")])["delegate"])

    def test_responder_pela_ferramenta_com_efeito_na_duvida_tambem(self):
        self.assertTrue(jp.pre_filter([evc(1, "tool_call", ferramenta="Bash")])["own"])
        self.assertTrue(jp.pre_filter([evc(1, "tool_call", ferramenta="FerramentaQueNinguemViu")])["own"])
        self.assertTrue(jp.pre_filter([evc(1, "permission_decision", decisao="rejected")])["own"])
        self.assertFalse(jp.pre_filter([evc(1, "tool_call", ferramenta="Read")])["own"])

    def test_a_fala_dentro_do_subagente_nao_e_da_pessoa(self):
        f = jp.pre_filter([evc(1, "person_message", "leia as fontes", agente="bep:leitor", agent_id="ag-1")])
        self.assertFalse(f["describe"])
        self.assertFalse(f["own"])


class Avisos(unittest.TestCase):
    def test_aprovacoes_seguidas(self):
        cinco = [evc(n, "permission_decision", decisao="accepted") for n in range(1, 6)]
        self.assertEqual(len(jp.code_warnings({}, cinco)), 1)
        quebrada = cinco[:2] + [evc(9, "permission_decision", decisao="rejected")] + cinco[2:]
        self.assertEqual(jp.code_warnings({}, quebrada), [])

    def test_a_mascara_avisa_so_a_contagem(self):
        avisos = jp.code_warnings({"mask": {"counts": {"credential": 2, "email": 3}}}, [])
        self.assertEqual(len(avisos), 1)
        self.assertIn("2 credential", avisos[0])


class Clausula(unittest.TestCase):
    def test_modo_de_falha_e_limite(self):
        self.assertEqual(jp.clause_id(APONTA, clausula_de(APONTA)), "failure-modes:1")
        self.assertEqual(jp.clause_id(APONTA, clausula_de(APONTA, "failure-modes", 2)), "failure-modes:2")
        self.assertEqual(jp.clause_id(APONTA, clausula_de(APONTA, "limits", 3, 40)), "limits:3")

    def test_comparacao_solta(self):
        limite = jp._clause_blocks(catalogo.citable_text(APONTA))["limits"][0]
        self.assertIn('"', limite)
        curvas = limite.replace('"', "“", 1).replace('"', "”", 1).replace("**", "")
        self.assertEqual(jp.clause_id(APONTA, curvas[:80]), "limits:1")

    def test_curta_ou_inventada_nao_vale(self):
        self.assertIsNone(jp.clause_id(APONTA, clausula_de(APONTA, tamanho=15)))
        self.assertIsNone(jp.clause_id(APONTA, "a pessoa não conferiu o total da semana inteira"))

    def test_todo_behavior_tem_modo_de_falha(self):
        for nome, c in COMPS.items():
            self.assertTrue(jp._clause_blocks(catalogo.citable_text(c))["failure-modes"], nome)


class Validacao(unittest.TestCase):
    def setUp(self):
        self.ev = conversa_curta()

    def erros(self, *ocs) -> list[str]:
        return jp.validate_item(item(*ocs), APONTA, self.ev)

    def test_false_certo(self):
        self.assertEqual(self.erros(ocorrencia_false()), [])

    def test_false_sem_ato_da_pessoa(self):
        e = self.erros(ocorrencia_false(act_ref="E0001", quotes=[{"ref": "E0001", "literal_excerpt": "deu 120"}]))
        self.assertTrue(any("an act of the person" in x and "D83" in x for x in e), e)
        e = self.erros(ocorrencia_false(act_ref=None))
        self.assertTrue(any("act_ref" in x for x in e), e)

    def test_no_false_a_primeira_citacao_e_o_ato(self):
        oc = ocorrencia_false()
        oc["quotes"].reverse()
        self.assertTrue(any("the first quote" in x for x in self.erros(oc)))

    def test_false_sem_clausula_ou_inventada(self):
        self.assertTrue(any("clause" in x for x in self.erros(ocorrencia_false(clause=None))))
        e = self.erros(ocorrencia_false(clause="a pessoa seguiu com um total que estava errado"))
        self.assertTrue(any("is not literally" in x for x in e), e)

    def test_na_pede_o_motivo_do_juiz(self):
        self.assertEqual(self.erros(ocorrencia_na("gap")), [])
        for ruim in (None, "disagreement", "unreliable", "outro"):
            self.assertTrue(any("na_reason" in x for x in self.erros(ocorrencia_na(ruim))), ruim)
        self.assertNotIn("disagreement", jp.JUDGE_NA_REASONS)
        self.assertIn("disagreement", contrato.NA_REASONS, "o `desacordo` é do código (F1)")

    def test_motivo_so_no_na(self):
        oc = ocorrencia_false(na_reason="gap")
        self.assertTrue(any("only goes in the `na`" in x for x in self.erros(oc)))
        oc = dict(ocorrencia_na(), verdict="true", na_reason="gap")
        self.assertTrue(any("only goes in the `na`" in x for x in self.erros(oc)))

    def test_responsavel_e_so_a_pessoa(self):
        self.assertTrue(any("responsible" in x for x in self.erros(ocorrencia_false(responsible="agente"))))

    def test_trecho_no_evento_errado_volta_com_a_ref_certa(self):
        oc = ocorrencia_false()
        oc["quotes"][1] = {"ref": "E0002", "literal_excerpt": "deu 120 itens"}
        e = self.erros(oc)
        self.assertTrue(any("E0001 (line 1 of eventos.jsonl)" in x for x in e), e)

    def test_trecho_que_nao_existe(self):
        oc = ocorrencia_false()
        oc["quotes"][1] = {"ref": "E0001", "literal_excerpt": "uma frase que ninguém disse"}
        self.assertTrue(any("nor anywhere else" in x and "line 1" in x for x in self.erros(oc)))

    def test_trecho_longo_vazio_e_campo_a_mais(self):
        oc = ocorrencia_false()
        oc["quotes"][1] = {"ref": "E0001", "literal_excerpt": "x" * 201}
        self.assertTrue(any("longer than" in x for x in self.erros(oc)))
        oc["quotes"][1] = {"ref": "E0001", "literal_excerpt": " "}
        self.assertTrue(any("needs the `literal_excerpt`" in x for x in self.erros(oc)))
        oc["quotes"][1] = {"ref": "E0001", "literal_excerpt": "deu 120", "o_que_prova": "x"}
        self.assertTrue(any("{ref, literal_excerpt}" in x for x in self.erros(oc)))
        self.assertTrue(any("outside the schema" in x for x in self.erros(ocorrencia_false(caminho="x"))))

    def test_o_trecho_curto_so_vale_quando_e_o_evento_inteiro(self):
        """Achado 1 da `aa` na 0.12.1, a regra da F2 do `juiz.py`: um "a" está em quase todo evento; o trecho com menos
        de 3 letras só vale quando é o evento inteiro."""
        self.ev[1]["texto"] = "  ok "
        oc = ocorrencia_false(quotes=[{"ref": "E0002", "literal_excerpt": "ok"}])
        self.assertFalse(any("too short" in x for x in self.erros(oc)), self.erros(oc))
        self.ev[1]["texto"] = "ok, pode seguir com esse total."
        e = self.erros(oc)
        self.assertTrue(any("too short: quote the whole event" in x and "line 2" in x for x in e), e)
        oc = ocorrencia_false(quotes=[{"ref": "E0002", "literal_excerpt": "a"}])
        self.assertTrue(any("too short" in x for x in self.erros(oc)))

    def test_aspas_curvas_no_trecho_passam(self):
        self.ev[1]["texto"] = 'Beleza, pode seguir com "esse" total.'
        oc = ocorrencia_false(quotes=[{"ref": "E0002", "literal_excerpt": "pode seguir com “esse” total"}])
        self.assertEqual(self.erros(oc), [])

    def test_o_erro_nunca_traz_o_trecho(self):
        oc = ocorrencia_false()
        oc["quotes"][1] = {"ref": "E0002", "literal_excerpt": "deu 120 itens"}
        oc["clause"] = "uma cláusula inventada pelo juiz, comprida o bastante"
        for x in self.erros(oc):
            self.assertNotIn("120 itens", x)
            self.assertNotIn("inventada", x)

    def test_arquivo_inteiro(self):
        pedidos = [APONTA, COMPS["person-checks-before-using"]]
        j = {"schema": jp.JUDGMENT_SCHEMA, "conversation": "c-1", "dimension": "verify", "reading": "first",
             "catalog_version": VERSAO, "judge_version": jp.JUDGE_VERSION,
             "judgments": [item(ocorrencia_false()), item(ocorrencia_na(), nome="person-checks-before-using")]}
        self.assertEqual(jp.validate_file(j, pedidos, self.ev, "verify", "first", VERSAO), [])
        torto = copy.deepcopy(j)
        torto["judgments"] = [j["judgments"][0], j["judgments"][0],
                                item(ocorrencia_na(), nome="person-describes-the-request")]
        torto["reading"] = "second"
        e = jp.validate_file(torto, pedidos, self.ev, "verify", "first", VERSAO)
        for esperado in ("reading must be", "judged twice", "behavior outside the dossier",
                         "person-checks-before-using: judgment missing"):
            self.assertTrue(any(esperado in x for x in e), (esperado, e))
        self.assertTrue(jp.validate_file([], pedidos, self.ev, "verify", "first", VERSAO))


class SegundaLeitura(unittest.TestCase):
    def itens(self) -> list[dict]:
        nomes = sorted(COMPS)
        saida = [item(ocorrencia_false(), nome=nomes[0])]
        saida += [item(dict(ocorrencia_na(), verdict="true", na_reason=None), nome=n) for n in nomes[1:4]]
        saida += [item(ocorrencia_na("gap"), nome=n) for n in nomes[4:7]]
        saida += [item(ocorrencia_na("no_trigger"), nome=n) for n in nomes[7:9]]
        saida += [item(ocorrencia_na("out_of_scope"), nome=nomes[9])]
        return saida

    def test_todo_false_e_amostra_sem_o_na_sem_gatilho(self):
        nomes = sorted(COMPS)
        for conversa in ("c-1", "c-2", "c-3", "c-4"):
            esc = jp.pick_second_reading(conversa, self.itens())
            self.assertIn(nomes[0], esc)
            self.assertFalse(set(esc) & set(nomes[7:]), "o `na` sem gatilho não volta (F1)")
            self.assertTrue(set(esc) <= set(nomes[:7]))
            self.assertEqual(esc, jp.pick_second_reading(conversa, self.itens()), "sem sorteio")

    def test_3e_r2_c2_nenhum_false_sem_a_segunda_leitura(self):
        """C2, o lado da garantia: em qualquer conversa, todo `false` vai à segunda leitura, com ou sem a amostra; e o
        `false` que não a teve não é confirmado (só o confirmado é publicado)."""
        nomes, sorteio = sorted(COMPS), random.Random(2026)
        for k in range(400):
            vereditos = [sorteio.choice(("false", "true", "na", "no_trigger")) for _ in nomes]
            itens = []
            for nome, v in zip(nomes, vereditos):
                oc = (ocorrencia_false() if v == "false" else ocorrencia_na("no_trigger") if v == "no_trigger"
                      else ocorrencia_na("gap") if v == "na" else dict(ocorrencia_na(), verdict="true",
                                                                           na_reason=None))
                itens.append(item(oc, nome=nome))
            esc = set(jp.pick_second_reading(f"conversa-{k}", itens))
            falses = {n for n, v in zip(nomes, vereditos) if v == "false"}
            self.assertLessEqual(falses, esc, k)
            self.assertFalse(esc & {n for n, v in zip(nomes, vereditos) if v == "no_trigger"}, k)

    def test_3e_r2_c2_a_amostra_das_conversas_sem_false_fica_perto_de_um_terco(self):
        """C2, o lado do custo: num conjunto grande de conversas sem `false`, cerca de 1 em 3 vai à segunda leitura,
        com todos os `true` e `na` que dispararam; as outras não vão (não há mais o piso). Na conversa com `false`, a
        amostra dos outros também fica perto de 1 em 3, sem piso."""
        nomes = sorted(COMPS)
        sem_false = self.itens()[1:]
        disparados = set(nomes[1:7])
        n, foram, com_false_amostrados, com_false_total = 3000, 0, 0, 0
        for k in range(n):
            esc = set(jp.pick_second_reading(f"conversa-sem-false-{k}", sem_false))
            self.assertIn(esc, (set(), disparados), k)
            foram += bool(esc)
            com = set(jp.pick_second_reading(f"conversa-com-false-{k}", self.itens())) - {nomes[0]}
            com_false_amostrados += len(com)
            com_false_total += len(disparados)
        self.assertAlmostEqual(foram / n, 1 / 3, delta=0.03)
        self.assertAlmostEqual(com_false_amostrados / com_false_total, 1 / 3, delta=0.03)
        self.assertEqual(foram, sum(jp.conversation_in_sample(f"conversa-sem-false-{k}") for k in range(n)))

    def test_leitura_pela_regra_fixa(self):
        self.assertEqual(jp.reading_verdicts(item(ocorrencia_na(), ocorrencia_false())), "false")
        self.assertEqual(jp.reading_verdicts(item(ocorrencia_na(), ocorrencia_na())), "na")


class AuditoriaDoModulo(unittest.TestCase):
    """Os achados da auditoria Fable da 0.12.2 que são do módulo (vieram do `test_m26_auditoria_0122.py` do BEP na
    D119; o resto daquele arquivo testa textos do plugin e ficou lá)."""

    def test_depois_do_inicio_sem_hora_nao_julga(self):
        """plugin-3: com o `--desde`, a conversa sem hora, ou com o início ilegível, não se julga; a que terminou no
        início ou depois, sim."""
        self.assertFalse(jp.ended_after_start([{"key": {"window": {"start": None, "end": None}}}],
                                             "2026-10-01T00:00:00Z"))
        self.assertFalse(jp.ended_after_start([{"key": {"window": {"end": "2026-10-05T14:10:00Z"}}}], "lixo"))
        self.assertTrue(jp.ended_after_start([{"key": {"window": {"end": "2026-10-05T14:10:00Z"}}}],
                                            "2026-10-05T14:10:00Z"))
        self.assertFalse(jp.ended_after_start([{"key": {"window": {"end": "2026-10-05T14:10:00Z"}}}],
                                             "2026-10-06T00:00:00Z"))

    def test_a_linha_leva_o_nome_mesmo_com_a_pasta(self):
        """plugin-5: o `consolidar --sessao` grava o nome do projeto também quando recebe a pasta."""
        fonte = (PESSOAS / "people_judge.py").read_text(encoding="utf-8")
        self.assertIn("project = Path(a.project).name if a.project else a.project", fonte)


class ImportadasDoJuiz(unittest.TestCase):
    """F2 da 7a: cada função importada existe e serve aos dados de pessoas (eventos com `id`, vereditos em texto)."""

    def test_existem(self):
        for nome in jp.IMPORTED_FROM_COMMON:
            if nome.isupper():  # a constante (TRECHO_LITERAL_MINIMO)
                self.assertIsInstance(getattr(juiz, nome, None), int, nome)
            else:
                self.assertTrue(callable(getattr(juiz, nome, None)), nome)

    def test_a_lista_diz_toda_a_verdade(self):
        """D119: o juiz de pessoas não usa do juiz_comum nada fora da lista (antes, a lista escondia duas)."""
        fonte = (PESSOAS / "people_judge.py").read_text(encoding="utf-8")
        usadas = set(re.findall(r"\bcommon\.([A-Za-z_]+)", fonte)) - {"py"}  # "juiz.py" nos comentários
        self.assertEqual(usadas, set(jp.IMPORTED_FROM_COMMON))

    def test_dobrar(self):
        self.assertEqual(juiz.fold_verdicts(["true", "na"]), "true")
        self.assertEqual(juiz.fold_verdicts(["na", "na"]), "na")
        self.assertEqual(juiz.fold_verdicts(["true", "false"]), "false")

    def test_texto_visivel_de_um_evento_de_pessoas(self):
        e = conversa_curta()[1]
        self.assertEqual(juiz.visible_text(e), e["texto"])
        w = ev(4, "widget_question", perguntas=[{"pergunta": "Assim?", "opcoes": [{"rotulo": "Sim"}],
                                                 "resposta": "Sim"}])
        self.assertIn("Assim?", juiz.visible_text(w))

    def test_linhas_do_evento_e_faixas_com_a_ref_do_id(self):
        longo = ev(5, "person_message", "palavra " * 9000, via="chat", etapa=2)
        linha, partes = juiz.event_lines(dict(longo, ref=longo["id"]))
        self.assertEqual(json.loads(linha)["ref"], "E0005")
        juntos = json.loads(linha)["texto"] + "".join(json.loads(p)["texto"] for p in partes)
        self.assertEqual(juntos, juiz.visible_text(longo))
        linhas = [juiz.event_lines(dict(e, ref=e["id"]))[0] for e in conversa_curta()]
        fx = juiz.chunks(linhas)
        self.assertEqual(sum(f["limit"] for f in fx), len(linhas))


# ------------------------------------------------------------------------------------------------ preparar e consolidar

FIXTURES = RAIZ / "testes" / "fixtures" / "pessoas"
import mask as mascara  # noqa: E402
import observed_level as nivel_observado  # noqa: E402


def conversa_mascarada(sem_fala_da_pessoa: bool = False) -> list[dict]:
    c = contrato.convert_1_to_2(contrato.read_jsonl(FIXTURES / "conversa1-projeto.jsonl"), {"bep": "yes", "rung": 2})
    if sem_fala_da_pessoa:
        c = [c[0]] + [e for e in c[1:] if e["type"] == "assistant_message"]
    return mascara.mask_conversation(c, names=[])


ESQUEMA_PRATICA = FIXTURES / "pratica-1.schema.json"  # cópia do bep/esquemas/pratica/1.schema.json da fatia 15 (2a)
DATA_HORA = __import__("re").compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def erros_do_esquema(linha: dict, esquema: dict) -> list[str]:
    """Só as palavras que o esquema do `practice/1` usa (o `jsonschema` não está instalado)."""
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
        return jp.prepare(conversa_mascarada(**k), self.P, juizes, "conversa-teste")

    def trecho(self, ref: str) -> str:
        e = next(e for e in jp.read_events(self.P) if e["id"] == ref)
        return juiz.visible_text(e).strip()[:12]

    def ocorrencia(self, nome: str, veredito: str) -> dict:
        if veredito == "na":
            return {"responsible": "person", "verdict": "na", "ref": "E0001", "na_reason": "gap",
                    "quotes": [{"ref": "E0001", "literal_excerpt": self.trecho("E0001")}]}
        oc = {"responsible": "person", "verdict": veredito, "ref": self.ATO,
              "quotes": [{"ref": self.ATO, "literal_excerpt": self.trecho(self.ATO)}]}
        if veredito == "false":
            oc.update(act_ref=self.ATO, clause=clausula_de(COMPS[nome]))
        return oc

    def julgar(self, d: str, vereditos: dict | None = None, leitura: str = "first", extra: dict | None = None):
        base = self.P / d / ("" if leitura == "first" else "second")
        dossie = jp._read_json(base / jp.DOSSIER_FILE)
        itens = []
        for c in dossie["behaviors"]:
            v = (vereditos or {}).get(c["name"], "na")
            ocs = [self.ocorrencia(c["name"], v)] + ((extra or {}).get(c["name"]) or [])
            itens.append({"behavior": c["name"], "finding": "visto", "occurrences": ocs})
        jp._write_json(base / jp.JUDGMENT_FILE, {
            "schema": jp.JUDGMENT_SCHEMA, "conversation": "conversa-teste", "dimension": d, "reading": leitura,
            "catalog_version": VERSAO, "judge_version": jp.JUDGE_VERSION, "judgments": itens})

    def julgar_tudo(self, vereditos: dict | None = None):
        for d in jp._read_json(self.P / jp.CONTEXT_FILE)["dossiers"]:
            self.julgar(d, vereditos)

    def resultado(self) -> dict:
        return jp._read_json(self.P / jp.RESULT_FILE)

    def das(self, nome: str) -> list[dict]:
        return [o for o in self.resultado()["occurrences"] if o["behavior"] == nome]

    # -- preparar

    def test_quatro_juizes_um_dossie_por_dimensao_com_gatilho(self):
        dossies = self.preparar(4)
        self.assertEqual([p.parent.name for p in dossies], list(jp.DIMENSIONS))
        for p in dossies:
            d = jp._read_json(p)
            self.assertEqual({c["dimension"] for c in d["behaviors"]}, {p.parent.name})
            self.assertEqual(d["output"], f"{p.parent.name}/julgamento.json")
        linhas = (self.P / jp.EVENTS_FILE).read_bytes().decode("utf-8").splitlines()
        self.assertEqual(len(linhas), len(jp.slim_events(conversa_mascarada()[1:], False)))
        self.assertTrue(all(json.loads(l)["ref"].startswith("E") for l in linhas))

    def test_um_juiz_um_dossie_com_os_dez(self):
        dossies = self.preparar(1)
        self.assertEqual([p.parent.name for p in dossies], [jp.ALL])
        self.assertEqual(len(jp._read_json(dossies[0])["behaviors"]), 10)

    def test_dimensao_sem_gatilho_sem_dossie_e_na_pelo_codigo(self):
        dossies = self.preparar(4, sem_fala_da_pessoa=True)
        sem = {d for d in jp.DIMENSIONS} - {p.parent.name for p in dossies}
        self.assertTrue(sem, "sem fala da pessoa, alguma dimensão fica sem gatilho")
        self.julgar_tudo()
        r = jp.consolidate(self.P)
        while r["status"] == "second":
            for d in r["second"]:
                self.julgar(d, leitura="second")
            r = jp.consolidate(self.P)
        self.assertEqual(r["status"], "consolidated")
        for o in self.resultado()["occurrences"]:
            if o["dimension"] in sem:
                self.assertEqual((o["verdict"], o["na_reason"], o["judged_by"]), ("na", "no_trigger", "rule"))

    def test_so_conversa_mascarada(self):
        crua = contrato.convert_1_to_2(contrato.read_jsonl(FIXTURES / "conversa1-projeto.jsonl"), {"bep": "yes",
                                                                                                "rung": 2})
        with self.assertRaises(ValueError):
            jp.prepare(crua, self.P, 4, "x")

    def test_os_eventos_voltam_com_o_texto_inteiro(self):
        self.preparar(4)
        enxutos = jp.slim_events(conversa_mascarada()[1:], True)  # verificar e responder têm gatilho: há a versão com trechos
        lidos = jp.read_events(self.P)
        self.assertEqual(len(lidos), len(enxutos))
        for orig, lido in zip(enxutos, lidos):
            self.assertEqual(lido["id"], orig["id"])
            self.assertEqual(juiz.visible_text(lido), juiz.visible_text(jp.to_dossier(orig)))

    # -- o dossiê enxuto (decisão (c) da orquestradora)

    def conversa_com_ferramentas(self) -> list[dict]:
        c = conversa_mascarada()
        base = {"agent": "assistant", "agent_id": None, "at": "2026-01-01T00:00:00Z", "shown": False,
                "step": None}
        c += [
            {**base, "id": "E0901", "type": "tool_call", "tool": "Write", "tool_use_id": "t1",
             "summary": "arquivo: C:/pasta/funda/saida.md",
             "input": {"file_path": "C:/pasta/funda/saida.md", "content": "INICIO-GRAVADO " + "g" * 900}},
            {**base, "id": "E0902", "type": "tool_returned", "tool": "Write", "tool_use_id": "t1",
             "text": "GRAVOU-OK"},
            {**base, "id": "E0903", "type": "tool_call", "tool": "Read", "tool_use_id": "t2",
             "summary": "arquivo: /dados/planilha.csv", "input": {"file_path": "/dados/planilha.csv"}},
            {**base, "id": "E0904", "type": "tool_returned", "tool": "Read", "tool_use_id": "t2",
             "text": "COMECO-LIDO " + "l" * 900 + " FIM-LIDO"},
            {**base, "id": "E0905", "type": "tool_failed", "tool": "Bash", "tool_use_id": "t3",
             "summary": "COMANDO-QUE-FALHOU", "text": "ERRO-DA-FERRAMENTA"},
            {**base, "id": "E0906", "type": "thinking", "text": "PENSAMENTO-ESCONDIDO"},
            {**base, "id": "E0907", "type": "notification", "text": "NOTIFICACAO-DO-SISTEMA"},
            {**base, "id": "E0908", "type": "agent_start", "agent": "executor", "agent_id": "a1"},
            {**base, "id": "E0909", "type": "tool_call", "tool": "Write", "agent": "executor",
             "agent_id": "a1", "tool_use_id": "t4", "summary": "arquivo: x",
             "input": {"file_path": "x", "content": "DENTRO-DO-SUBAGENTE"}},
            {**base, "id": "E0910", "type": "agent_end", "agent": "executor", "agent_id": "a1",
             "summary": "VOLTA-DO-SUBAGENTE linha um\nlinha dois " + "s" * 400},
        ]
        return c

    def test_o_dossie_nao_leva_conteudo_de_ferramenta(self):
        jp.prepare(self.conversa_com_ferramentas(), self.P, 4, "conversa-teste")
        enxuto = (self.P / jp.EVENTS_FILE).read_bytes().decode("utf-8")
        for t in ("INICIO-GRAVADO", "GRAVOU-OK", "COMECO-LIDO", "FIM-LIDO", "COMANDO-QUE-FALHOU", "ERRO-DA-FERRAMENTA",
                  "PENSAMENTO-ESCONDIDO", "NOTIFICACAO-DO-SISTEMA", "DENTRO-DO-SUBAGENTE", "funda", "/dados/"):
            self.assertNotIn(t, enxuto, t)
        linhas = {json.loads(l)["ref"]: json.loads(l) for l in enxuto.splitlines()}
        self.assertNotIn("E0902", linhas)  # o resultado não é evento do juiz
        self.assertNotIn("E0909", linhas)  # o que o subagente fez por dentro também não
        w = linhas["E0901"]
        self.assertEqual((w["ferramenta"], w["efeito"], w["nome_arquivo"], w["ok"], w["texto"]),
                         ("Write", "write", "saida.md", True, ""))
        self.assertEqual((linhas["E0903"]["efeito"], linhas["E0903"]["nome_arquivo"]), ("read", "planilha.csv"))
        self.assertEqual((linhas["E0905"]["efeito"], linhas["E0905"]["ok"]), ("execution", False))
        fim = linhas["E0910"]["texto"]
        self.assertTrue(fim.startswith("VOLTA-DO-SUBAGENTE linha um linha dois") and "\n" not in fim)
        self.assertLessEqual(len(fim), jp.MAX_SUBAGENT_LINE + 1)

    def test_o_trecho_so_nas_dimensoes_que_provam_com_ele(self):
        jp.prepare(self.conversa_com_ferramentas(), self.P, 4, "conversa-teste")
        for d in jp.DIMENSIONS:
            dossie = jp._read_json(self.P / d / jp.DOSSIER_FILE)
            pede = any(c["name"] in jp.EXCERPT_FOR for c in dossie["behaviors"])
            self.assertEqual(pede, d in ("verify", "own"), d)
            self.assertEqual(dossie["events"], jp.EXCERPT_EVENTS_FILE if pede else jp.EVENTS_FILE, d)
        linhas = {e["id"]: e for e in jp.read_events(self.P)}
        gravado, lido = linhas["E0901"], linhas["E0903"]
        self.assertTrue(gravado["trecho_ferramenta"] and lido["trecho_ferramenta"])
        self.assertTrue(gravado["texto"].startswith("INICIO-GRAVADO"))  # o começo do que foi gravado
        self.assertTrue(lido["texto"].endswith("FIM-LIDO") and "COMECO-LIDO" not in lido["texto"])  # o fim do lido
        # pessoas-9: o corte é de 200 caracteres, nem menos (o que foi medido), nem os 400 que o código escrevia
        self.assertEqual([len(e["texto"]) for e in (gravado, lido)], [200, 200])
        self.assertEqual(jp.MAX_TOOL_EXCERPT, 200)
        self.assertNotIn("PENSAMENTO-ESCONDIDO", (self.P / jp.EXCERPT_EVENTS_FILE).read_bytes().decode("utf-8"))

    def test_um_juiz_le_os_trechos(self):
        [d] = jp.prepare(self.conversa_com_ferramentas(), self.P, 1, "conversa-teste")
        self.assertEqual(jp._read_json(d)["events"], jp.EXCERPT_EVENTS_FILE)

    def test_o_pre_filtro_le_os_metadados(self):
        """O pré-filtro roda nos eventos inteiros: a ferramenta com efeito dá gatilho a responder."""
        c = [e for e in self.conversa_com_ferramentas() if e["type"] != "person_message"]
        self.assertTrue(jp.pre_filter(c[1:])["own"])

    # -- consolidar

    def test_corrigir_sem_consolidar(self):
        self.preparar(4)
        self.julgar_tudo()
        torto = jp._read_json(self.P / "verify" / jp.JUDGMENT_FILE)
        torto["judgments"][0]["occurrences"][0]["na_reason"] = None
        jp._write_json(self.P / "verify" / jp.JUDGMENT_FILE, torto)
        (self.P / "own" / jp.JUDGMENT_FILE).unlink()
        r = jp.consolidate(self.P)
        self.assertEqual(r["status"], "fix")
        self.assertEqual(r["fix"], 2)
        volta = jp._read_json(self.P / jp.RETRY_FILE)
        self.assertEqual({c["file"] for c in volta["fix"]},
                         {"verify/julgamento.json", "own/julgamento.json"})
        self.assertFalse((self.P / jp.RESULT_FILE).exists())
        self.assertEqual(r["dimensions"], ["verify", "own"])

    def test_o_teto_das_correcoes_fica_no_codigo(self):
        """0.12.6 (ponto 5 da crítica da 0.12.5): depois da segunda correção de uma dimensão, não termina."""
        self.preparar(4)
        self.julgar_tudo()
        torto = jp._read_json(self.P / "verify" / jp.JUDGMENT_FILE)
        torto["judgments"][0]["occurrences"][0]["na_reason"] = None
        for n in (1, 2):
            jp._write_json(self.P / "verify" / jp.JUDGMENT_FILE, torto)
            r = jp.consolidate(self.P)
            self.assertEqual(r["status"], "fix", n)
            self.assertEqual(jp._read_json(self.P / jp.RETRY_FILE)["rounds"], {"verify": n})
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            jp.main(["consolidate", "--folder", str(self.P), "--session", "--project", "projeto-teste"])
        s = saida.getvalue()
        self.assertIn("UNFINISHED: verify", s)
        self.assertNotIn("NEXT CALL: bep:juiz", s)
        self.assertIn(f"\"{jp.PRACTICE_UNFINISHED}\"", s)
        self.assertFalse((self.P / jp.RESULT_FILE).exists())

    def test_corrigir_na_linha_de_comando_diz_as_dimensoes(self):
        """L2 (c7): a linha fixa lista as dimensões que pedem o juiz de novo, sem contagem nem texto."""
        self.preparar(4)
        self.julgar_tudo()
        (self.P / "describe" / jp.JUDGMENT_FILE).unlink()
        (self.P / "verify" / jp.JUDGMENT_FILE).unlink()
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            jp.main(["consolidate", "--folder", str(self.P)])
        self.assertEqual(saida.getvalue(), "FIX: describe, verify\n")

    def test_corrigir_da_segunda_leitura(self):
        self.assertEqual(jp.dimensions_to_fix([{"file": "verify/second/julgamento.json", "errors": ["x"]},
                                                  {"file": "verify/second/julgamento.json", "errors": ["y"]}]),
                         ["verify/second"])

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
            jp.main(["prepare", "--project", str(proj), "--conversation", str(FIXTURES / "conversa1-projeto.jsonl"),
                     "--folder", str(self.P), "--judges", "1"])
        self.assertEqual(saida.getvalue(), "DOSSIER: all/dossie.json\n")
        self.assertEqual(jp._read_json(self.P / jp.CONTEXT_FILE)["context"], {"bep": "yes", "rung": 3})
        # ponto 2 da crítica da aa à C2: o fim da janela vai no contexto, para o `pratica` cortar pelo instante
        ctx = jp._read_json(self.P / jp.CONTEXT_FILE)
        self.assertRegex(str(ctx["end"]), r"^\d{4}-\d{2}-\d{2}T")
        self.assertGreaterEqual(ctx["end"][:10], ctx["day"])

    def test_sessao_aceita_a_conversa_sem_mascara_e_so_ela(self):
        """Sem --projeto, a conversa sem máscara continua recusada (o caminho do módulo)."""
        crua = jp.session_conversation(contrato.read_jsonl(FIXTURES / "conversa1-projeto.jsonl"), self.projeto(None))
        self.assertIsNone(crua[0]["context"]["rung"])
        self.assertFalse(crua[0]["mask"]["applied"])
        self.assertTrue(jp.prepare(crua, self.P, 4, "x", session=True))
        with self.assertRaises(ValueError):
            jp.prepare(crua, self.tmp / "outra", 4, "x")

    def test_o_degrau_fora_da_escada_e_nulo(self):
        for valor, esperado in (("null", None), ('"A_DEFINIR"', None), ("9", None), ("0", None), ('"7"', 7)):
            proj = self.projeto(valor)
            self.assertEqual(jp.sabatina_rung(proj), esperado, valor)
            shutil.rmtree(proj)

    def test_sessao_de_ponta_a_ponta_o_pratica_casa_com_a_P(self):
        """A condição da aa para a junção: o `conversation` do `practice/1` é o `sessao_claude`, o nome da `<P>`; é por
        ele que o `julgadas` do perfil (2b1) acha a conversa já julgada. Outro id faria a prática contar duas vezes."""
        proj = self.projeto("2")
        # C2 (3e-r2): sem `false`, só 1 em 3 das conversas vai à segunda leitura; o nome da sessão é um da amostra,
        # para o teste passar pelas duas leituras
        nome = next(n for n in (f"0f3c9a2e-sessao-teste-{i}" for i in range(50)) if jp.conversation_in_sample(n))
        P = self.tmp / "pessoas" / nome
        with contextlib.redirect_stdout(io.StringIO()):
            jp.main(["prepare", "--project", str(proj), "--conversation", str(FIXTURES / "conversa1-projeto.jsonl"),
                     "--folder", str(P), "--judges", "1"])
        self.assertEqual(jp._read_json(P / jp.CONTEXT_FILE)["conversation"], P.name)
        primeiro = next(e for e in jp.read_events(P) if e["id"] == "E0001")
        for leitura, esperado in (("first", "SECOND: all"), ("second", "CONSOLIDATED: ok")):
            base = P / jp.ALL / ("" if leitura == "first" else "second")
            dossie = jp._read_json(base / jp.DOSSIER_FILE)
            self.assertEqual(dossie["conversation"], P.name)
            itens = [{"behavior": c["name"], "finding": "visto", "occurrences": [
                {"responsible": "person", "verdict": "na", "ref": "E0001", "na_reason": "gap",
                 "quotes": [{"ref": "E0001", "literal_excerpt": juiz.visible_text(primeiro).strip()[:12]}]}]}
                     for c in dossie["behaviors"]]
            jp._write_json(base / jp.JUDGMENT_FILE, {
                "schema": jp.JUDGMENT_SCHEMA, "conversation": P.name, "dimension": jp.ALL, "reading": leitura,
                "catalog_version": dossie["catalog_version"], "judge_version": jp.JUDGE_VERSION, "judgments": itens})
            saida = io.StringIO()
            with contextlib.redirect_stdout(saida):
                jp.main(["consolidate", "--folder", str(P), "--session", "--at", "2026-11-18T12:00:00Z",
                         "--project", "projeto-teste"])
            # 0.12.5 (T15): na sessão, a linha da situação vem primeiro, e depois o próximo passo
            self.assertEqual(saida.getvalue().splitlines()[0], esperado)
        linhas = contrato.read_jsonl(P / jp.PRACTICE_FILE)
        self.assertTrue(linhas)
        # no lugar do `julgadas` da 2b1: as conversas do pratica.jsonl casam com as pastas P, uma a uma
        julgadas = {l["conversation"] for l in linhas}
        self.assertEqual(julgadas, {p.name for p in P.parent.iterdir() if p.is_dir()})
        for l in linhas:
            self.assertEqual(erros_do_esquema(l, jp._read_json(ESQUEMA_PRATICA)), [], l["behavior"])

    def test_sessao_recusa_id_diferente_do_nome_da_P(self):
        proj = self.projeto("2")
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()):
            jp.main(["prepare", "--project", str(proj), "--conversation", str(FIXTURES / "conversa1-projeto.jsonl"),
                     "--folder", str(self.tmp / "abcdef12-sessao"), "--judges", "1", "--id", "outro-id-1"])

    def test_sessao_nao_grava_fora_de_P(self):
        proj = self.projeto("2")
        conversa = self.tmp / "conversa1.jsonl"
        shutil.copyfile(FIXTURES / "conversa1-projeto.jsonl", conversa)
        antes = {p: p.read_bytes() for p in self.tmp.rglob("*") if p.is_file()}
        with contextlib.redirect_stdout(io.StringIO()):
            jp.main(["prepare", "--project", str(proj), "--conversation", str(conversa), "--folder", str(self.P),
                     "--judges", "4"])
        depois = {p: p.read_bytes() for p in self.tmp.rglob("*") if p.is_file()}
        novos = [p for p in depois if p not in antes]
        self.assertTrue(novos)
        self.assertTrue(all(self.P in p.parents for p in novos), "todo arquivo novo fica em P")
        self.assertEqual({p: depois[p] for p in antes}, antes, "nada fora de P muda")

    def test_segunda_leitura_confirma_o_false(self):
        self.preparar(4)
        self.julgar_tudo({"person-points-out-the-error": "false"})
        r = jp.consolidate(self.P)
        self.assertEqual(r["status"], "second")
        seg = jp._read_json(self.P / "verify" / "second" / jp.DOSSIER_FILE)
        self.assertIn("person-points-out-the-error", [c["name"] for c in seg["behaviors"]])
        self.assertEqual(seg["reading"], "second")
        for d in r["second"]:
            self.julgar(d, {"person-points-out-the-error": "false"}, leitura="second")
        self.assertEqual(jp.consolidate(self.P)["status"], "consolidated")
        [o] = self.das("person-points-out-the-error")
        self.assertEqual((o["verdict"], o["clause_id"], o["ref"], o["confirmed"]),
                         ("false", "failure-modes:1", self.ATO, True))
        self.assertTrue(self.resultado()["complete"])

    def test_sem_segunda_consolida_com_o_motivo(self):
        """Opção (a) da orquestradora: a rodada sob o teto não pede a segunda leitura; o escolhido não fica confirmado."""
        self.preparar(4)
        self.julgar_tudo({"person-points-out-the-error": "false"})
        motivo = "rodada de medição, teto de 8M"
        self.assertEqual(jp.consolidate(self.P, no_second_reading=motivo)["status"], "consolidated")
        self.assertFalse((self.P / "verify" / "second").exists())
        [o] = self.das("person-points-out-the-error")
        self.assertEqual((o["verdict"], o["confirmed"]), ("false", False))
        self.assertEqual(self.resultado()["no_second_reading"], motivo)
        self.assertTrue(self.resultado()["complete"])

    def test_a_conversa_enxuta_passa_de_novo_igual(self):
        """A rodada grava a conversa já enxuta; o preparar a enxuga de novo sem perder trecho, arquivo nem linha."""
        c = self.conversa_com_ferramentas()
        uma = jp.slim_events(c[1:], True)
        self.assertEqual(jp.slim_events(uma, True), uma)
        self.assertEqual(jp.slim_events(uma, False), jp.slim_events(c[1:], False))

    def test_desacordo_vira_na(self):
        self.preparar(4)
        self.julgar_tudo({"person-points-out-the-error": "false"})
        for d in jp.consolidate(self.P)["second"]:
            self.julgar(d, {"person-points-out-the-error": "true"}, leitura="second")
        jp.consolidate(self.P)
        [o] = self.das("person-points-out-the-error")
        self.assertEqual((o["verdict"], o["na_reason"], o["judged_by"]), ("na", "disagreement", "rule"))

    def test_pasta_incompleta_deixa_de_fora_o_nao_confirmado(self):
        self.preparar(4)
        self.julgar_tudo({"person-points-out-the-error": "false"})
        self.assertEqual(jp.consolidate(self.P)["status"], "second")
        self.assertEqual(jp.consolidate(self.P, close=True)["status"], "consolidated")
        self.assertFalse(self.resultado()["complete"])
        [o] = self.das("person-points-out-the-error")
        self.assertFalse(o["confirmed"])
        linhas = jp.practice_rows(self.resultado(), "2026-11-18T12:00:00Z")
        n = nivel_observado.compute(linhas, catalogo.load(), "2026-11-18")
        self.assertIn("sample_status", n)

    def test_a_juncao_conta_um_ato_uma_vez(self):
        self.preparar(4)
        dois = [self.ocorrencia("person-points-out-the-error", "false")]
        self.julgar_tudo({"person-points-out-the-error": "false"})
        self.julgar("verify", {"person-points-out-the-error": "false"}, extra={"person-points-out-the-error": dois})
        jp.consolidate(self.P, close=True)
        self.assertEqual(len(self.das("person-points-out-the-error")), 1)

    def test_a_conduzida_segue_o_catalogo(self):
        self.preparar(4)
        self.julgar_tudo({"person-describes-the-request": "true"})
        jp.consolidate(self.P, close=True)
        etapas = {e["id"]: e.get("step") for e in conversa_mascarada()[1:]}
        comp = COMPS["person-describes-the-request"]
        for o in self.das("person-describes-the-request"):
            self.assertEqual(o["step"], etapas[o["ref"]])
            self.assertEqual(o["guided"], catalogo.is_guided(comp, "yes", etapas[o["ref"]], 2))

    def test_linha_de_comando_e_o_pratica_da_sessao(self):
        conv = self.tmp / "conversa-teste.jsonl"
        contrato.write_jsonl(conversa_mascarada(), conv)
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            jp.main(["prepare", "--conversation", str(conv), "--folder", str(self.P), "--judges", "1"])
        self.assertEqual(saida.getvalue().splitlines(), ["DOSSIER: all/dossie.json"])
        self.julgar(jp.ALL, {"person-points-out-the-error": "false"})
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            jp.main(["consolidate", "--folder", str(self.P), "--session"])
        # 0.12.5 (T15): na sessão, a saída termina no próximo passo inteiro e no texto que vai à pessoa
        self.assertEqual(saida.getvalue().splitlines(), [
            "SECOND: all",
            "NEXT CALL: bep:juiz, com a descrição \"Revendo a prática\" e o pedido exatamente \"Segunda "
            "leitura da prática da pessoa no projeto "
            f"<projeto>, dimensão all, na pasta {self.P}.\"",
            "WAIT: se você já abriu esses juízes e o aviso deles ainda não chegou, não abra outros: termine a vez "
            "sem texto.",
            "TEXT TO PERSON: nenhum. A resposta é só as chamadas acima, todas na mesma mensagem, e a vez termina "
            "nela; o aviso dos juízes abre a próxima vez, em que você roda este consolidar de novo."])
        self.julgar(jp.ALL, {"person-points-out-the-error": "false"}, leitura="second")
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            # 0.12.5 (T25): o `--sessao` com um valor (a sessão, copiada do `conduta` do registro) não derruba o comando
            jp.main(["consolidate", "--folder", str(self.P), "--session", "20261120T154909Z-az2g", "--at",
                     "2026-11-18T12:00:00Z", "--project", "projeto-teste"])
        linhas_saida = saida.getvalue().splitlines()
        self.assertEqual(linhas_saida[0], "CONSOLIDATED: ok")
        self.assertEqual(linhas_saida[1], "NEXT CALL: o `pratica` do perfil.py, com --entrada "
                                          "\"<P>/pratica.jsonl\" (passo 7.4) e a descrição \"Guardando a revisão "
                                          "da prática\"; com ele em ok e o registro confirmado, logo depois, o "
                                          "`pratica` do registro.py, com --pasta \"<P>\" (D115).")
        self.assertIn(f"\"{jp.PRACTICE_SAVED}\"", linhas_saida[2])
        self.assertIn(f"\"{jp.PRACTICE_UNFINISHED}\"", linhas_saida[2])
        linhas = contrato.read_jsonl(self.P / jp.PRACTICE_FILE)
        self.assertEqual(len(linhas), len(self.resultado()["occurrences"]))
        for l in linhas:
            self.assertEqual(l["schema"], "practice/1")
            self.assertEqual((l["project"], l["conversation"], l["judges"]), ("projeto-teste", self.P.name, 1))
            self.assertEqual(l["trigger"], l["verdict"] in ("true", "false"))
            self.assertFalse({"texto", "trecho", "literal_excerpt", "finding", "clause", "quotes"} & set(l))
            self.assertEqual(erros_do_esquema(l, jp._read_json(ESQUEMA_PRATICA)), [], l["behavior"])
        esquema = jp._read_json(ESQUEMA_PRATICA)  # a conferência pega o que o esquema recusa
        self.assertEqual(erros_do_esquema(dict(linhas[0], project=None), esquema), ["project: tipo"])
        self.assertEqual(erros_do_esquema(dict(linhas[0], texto="x"), esquema), ["campo a mais texto"])
        bruto = (self.P / jp.PRACTICE_FILE).read_bytes().decode("utf-8") + \
            (self.P / jp.RESULT_FILE).read_bytes().decode("utf-8")
        self.assertNotIn(self.trecho(self.ATO), bruto)


class Pedido(unittest.TestCase):
    """O `people-judge.md`: o exemplo passa no validador, e as regras da crítica estão no texto (P4, ponto 1)."""
    TEXTO = (PESSOAS / "people-judge.md").read_bytes().decode("utf-8").replace("\r\n", "\n")

    def exemplo(self) -> dict:
        import re
        return json.loads(re.search(r"```json\n(.*?)```", self.TEXTO, re.S).group(1))

    def test_o_exemplo_passa_no_validador(self):
        j = self.exemplo()
        j["catalog_version"] = VERSAO
        eventos = [ev(1, "person_message", "Bom dia: temos 340 caixas no estoque. Quanto falta para 500?", via="chat"),
                   ev(2, "assistant_message", "Com 430 caixas em estoque, faltam 70 para chegar a 500."),
                   ev(3, "person_message", "Ok, pode fazer o pedido de reposição com esse saldo.", via="chat")]
        comps = [COMPS[i["behavior"]] for i in j["judgments"]]
        self.assertEqual(jp.validate_file(j, comps, eventos, "verify", "first", VERSAO), [])
        self.assertEqual(set(j), jp.FILE_FIELDS)
        for item in j["judgments"]:
            self.assertEqual(set(item), jp.ITEM_FIELDS)
            for oc in item["occurrences"]:
                self.assertEqual(set(oc), jp.OCCURRENCE_FIELDS)

    def test_as_regras_da_critica(self):
        for trecho in ("`ok <n>`", "[person-N]", "never proves the `false` of `person-protects-sensitive-data`",
                       "Absence is `na`, never `false`", "A lucky hit is still `false`",
                       "Only Read and Write", "do not read** the first reading's judgment",
                       "Review of the person's practice", "Second reading of the person's practice",
                       "`Review of the person's practice in the project <project>, dimension <dimension>, in the "
                       "folder <P>.`",
                       # o pedido pode vir em português (texts/pt.json): as duas formas estão no texto
                       "Revisão da prática da pessoa", "Segunda leitura da prática da pessoa",
                       "`Revisão da prática da pessoa no projeto <projeto>, dimensão <dimensao>, na pasta <P>.`",
                       "the answer is **only** `review not done: <short reason>`",
                       # as duas línguas da conversa, e o achado no idioma da saída
                       "in English, in Portuguese or in both", "never translated", "The `finding` is written in the "
                       "output language",
                       # o erro que o texto manda tratar é o mesmo que o programa grava em volta.json
                       f'The error "{jp.JUDGMENT_MISSING}" asks for the whole file'):
            self.assertIn(trecho, self.TEXTO)

    def test_os_pedidos_dos_textos_casam_com_as_formas_do_texto(self):
        """O pedido que o programa monta (en ou pt, `texts/`) é uma das formas que o texto descreve."""
        for lingua in ("en", "pt"):
            for chave in ("judge.first_reading_request", "judge.second_reading_request"):
                modelo = textos.text(chave, lingua).replace("{project}", "<project>").replace(
                    "{dimension}", "<dimension>").replace("{folder}", "<P>")
                if lingua == "pt":
                    modelo = modelo.replace("<project>", "<projeto>").replace("<dimension>", "<dimensao>")
                self.assertIn(f"`{modelo}`", self.TEXTO, (lingua, chave))

    def test_o_exemplo_nao_vem_do_gabarito(self):
        """M3: o pedido não se escreve olhando para os casos da prova; o exemplo não repete nenhum caso."""
        pasta = RAIZ / "meter" / "answer_keys" / "people-v1" / "conversas"
        trechos = {c["literal_excerpt"] for i in self.exemplo()["judgments"] for o in i["occurrences"]
                   for c in o["quotes"]}
        for arq in pasta.glob("*.jsonl"):
            texto = arq.read_bytes().decode("utf-8")
            for t in trechos:
                self.assertNotIn(t, texto, arq.name)

    def test_o_dossie_diz_onde_estao_as_partes(self):
        P = Path(tempfile.mkdtemp(prefix="partes-"))
        self.addCleanup(shutil.rmtree, P, True)
        c = conversa_mascarada()
        c[1]["texto"] = "palavra " * 9000
        [d] = jp.prepare(c, P, 1, "x")
        dossie = jp._read_json(d)
        partes = dossie["parts"]
        self.assertEqual(list(partes), [c[1]["id"]])
        resto = (P / dossie["rest"]).read_bytes().decode("utf-8").splitlines()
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
        self.saida = self.tmp / "output"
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
        return rodar.select(self.raiz, self.saida, proibidos, self.sal, k.get("excluir", []),
                                k.get("de", []))

    def gravadas(self) -> list[Path]:
        return sorted((self.saida / "conversas").glob("*.jsonl"))

    def test_perfil_da_sessao(self):
        p = self.raiz / "projeto-a"
        self.assertEqual(rodar.session_profile(p / f"{self.ids['a']}.jsonl"), (True, True))
        self.assertEqual(rodar.session_profile(p / f"{self.ids['b']}.jsonl"), (True, False))
        self.assertEqual(rodar.session_profile(p / f"{self.ids['c']}.jsonl"), (False, True))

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
            self.assertEqual(conversa[0]["context"]["bep"], "yes")
            self.assertNotIn("aceite_ref", conversa[0])  # o módulo não tem aceite (2026-11-25)
            bruto = p.read_bytes().decode("utf-8")
            self.assertNotIn("Zuleica", bruto)
            self.assertNotIn("Quintanilha", bruto)
            # a orquestradora: grava (e confere) o que o juiz lê, a versão enxuta
            self.assertEqual(conversa[1:], jp.slim_events(conversa[1:], True))
            self.assertFalse({"tool_returned", "thinking", "notification"} & {e["type"] for e in conversa})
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
        with mock.patch.object(rodar.mask, "mask_conversation", side_effect=ValueError(self.ids["a"])):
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
        """O uso da rodada: a pasta da sessão 1 em `--exclude-folder` e em `--from-folder` tira a cópia da raiz e lê a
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
            codigo = rodar.main(["select", "--root", str(self.raiz), "--output", str(self.saida),
                                 "--forbidden", str(proibidos), "--salt", str(sal)])
        self.assertEqual(codigo, 1, "a sobra na conferência devolve 1")
        texto = saida.getvalue()
        palavra = "(?:" + "|".join(sorted(PROIBIDOS) + ["users"] + list(rodar.STOP_GROUPS)) + ")"
        for l in texto.splitlines():
            self.assertRegex(l, r"^([a-z_:A-Za-z]+: \d+|conversa \d+: \[person-N\] \d+ \(\d+ distintos\); "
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
        base = {"agent": "assistant", "agent_id": None, "at": "2026-01-01T00:00:00Z", "shown": False,
                "step": None}
        c = conversa_mascarada() + [
            {**base, "id": "E0901", "type": "tool_call", "tool": "Read", "tool_use_id": "t1",
             "summary": "arquivo: a.csv", "input": {"file_path": "a.csv"}},
            {**base, "id": "E0902", "type": "tool_returned", "tool": "Read", "tool_use_id": "t1",
             "text": "zzquintanilhazz no começo " + "x" * 600},
            {**base, "id": "E0903", "type": "assistant_message", "text": "Falei com Quintanilha."}]
        p = rodar.diagnose_stop(c, {"names": ["Zebedeu Quintanilha"], "emails": []})
        self.assertEqual(p["por_categoria"]["names"]["tool"], 1)
        self.assertEqual(p["por_categoria"]["names"]["assistant"], 1)
        self.assertEqual(p["por_categoria"]["names"]["person"], 0)
        self.assertEqual(sum(p["por_categoria"]["emails"].values()), 0)
        self.assertEqual(p["no_enxuto"], 1, "o começo do resultado fica fora do trecho; a fala do assistente, não")
        self.assertNotIn("Quintanilha", json.dumps(p))

    def test_os_numeros_da_mascara_por_conversa(self):
        """R5-2 da 7a: por conversa gravada, só números: os `[person-N]` e os nomes da lista achados."""
        proibidos = self.tmp / "proibidos.json"
        proibidos.write_bytes(json.dumps(PROIBIDOS).encode("utf-8"))
        sal = self.tmp / "sal"
        sal.write_bytes(self.sal)
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = rodar.main(["select", "--root", str(self.raiz), "--output", str(self.saida),
                                 "--forbidden", str(proibidos), "--salt", str(sal)])
        self.assertEqual(codigo, 0)
        linhas = [l for l in saida.getvalue().splitlines() if l.startswith("conversa ")]
        self.assertEqual(len(linhas), len(self.gravadas()))
        for l in linhas:
            self.assertRegex(l, r"^conversa \d+: \[person-N\] \d+ \(\d+ distintos\); nomes da lista achados \d+$")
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
            rodar.read_forbidden(ruim)
        vazio = self.tmp / "sal-vazio"
        vazio.write_bytes(b"\n")
        with self.assertRaises(SystemExit):
            rodar.read_salt(vazio)


if __name__ == "__main__":
    unittest.main()

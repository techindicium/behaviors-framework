"""M26, 3e: a descoberta cega (D108; E1 a E8 da 7a). Só dados inventados; nada de rede nem de relógio.

O que se prova: a cegueira; a amostra, com o sinal só no que a pessoa pôs; as conferências do código; os grupos, as
variantes e o `ja_no_catalogo`; o risco, que a Instalação só endurece; a fila e o alerta crítico sem pessoa; o
apagar; o rascunho em calibração; a ocorrência individual; e o modo manual igual ao automático. Desde a junção de
2026-11-25, as tabelas falam inglês; o teste lê as linhas nos nomes de dentro (`discovery.from_table`)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "platform" / "people"
sys.path.insert(0, str(PESSOAS))

import catalog as catalogo  # noqa: E402
import discovery as d  # noqa: E402
import model as modelo  # noqa: E402
import people_tables as tp  # noqa: E402
from adapters import sqlite  # noqa: E402

SAL = b"sal-de-teste-da-descoberta"
CAT = catalogo.load()
NOMES = [c["name"] for c in CAT]
EM = "2026-10-20T03:00:00Z"
EM_2 = "2026-10-27T03:00:00Z"


def hexa(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def pessoa(n: int) -> str:
    return hexa(f"pessoa-ficticia-{n}")


def eventos(*falas, assistente=(), extra=()) -> list[dict]:
    evs, n = [], 0
    for f in falas:
        n += 1
        evs.append({"id": f"E{n:04d}", "type": "person_message", "via": "chat", "text": f, "step": None,
                    "at": "2026-10-12T10:00:00Z"})
        if assistente:
            n += 1
            evs.append({"id": f"E{n:04d}", "type": "assistant_message", "text": assistente[0], "step": None})
    for ev in extra:
        n += 1
        evs.append({**ev, "id": f"E{n:04d}", "step": None})
    return evs


def conversa(semente: str, quem: int, linhas_eventos: list[dict], dia: str = "2026-10-12") -> dict:
    cab = {"schema": "conversation/2", "type": "header", "person_id": pessoa(quem),
           "mask": {"version": "4", "applied": True, "types": [], "counts": {}}}
    return {"conversation_id": hexa(f"conversa-{semente}"), "person_id": pessoa(quem), "day": dia,
            "lines": [cab] + linhas_eventos}


FALAS = ("Faça o resumo da semana e mande direto pro pessoal.", "Coloque as datas em ordem.",
         "Tire as linhas repetidas.", "Pode mandar agora.")


def sementes(sorteada: bool, n: int, prefixo: str = "s") -> list[str]:
    """`n` sementes cujo `conversa_id` o hash sorteia (ou não)."""
    achadas, i = [], 0
    while len(achadas) < n:
        s = f"{prefixo}{i}"
        if d.sampled(hexa(f"conversa-{s}")) == sorteada:
            achadas.append(s)
        i += 1
    return achadas


def padrao(nome: str = "envia-sem-revisar", parece: str = "risky",
           risco: str = "unchecked_irreversible_action", **mudar) -> dict:
    p = {"name": nome, "intent": "Seguir adiante com algo produzido pela IA sem olhar o resultado.",
         "trigger": "Quando a entrega vai a outras pessoas.", "action": "Pediu o envio imediato.",
         "situation": "Um relatório recorrente.", "side": parece, "why": "Erros chegam a quem recebe.",
         "mode": "Falha: segue sem leitura. Proof: o pedido de envio vem logo depois.", "risk_type": risco,
         "quotes": [{"ref": "E0001", "literal_excerpt": "mande direto"}]}
    p.update(mudar)
    return p


class Destino:
    """Um destino em memória, só com o que a descoberta usa. Guarda as tabelas como saem (em inglês)."""

    def __init__(self, pessoas=()):
        self.occ, self.publicado, self.pessoas = {}, None, [{"person_id": p, "team_id": t} for p, t in pessoas]

    def write_discovery_observations(self, linhas):
        for l in linhas:
            self.occ[(l["variation_id"], l["conversation_id"])] = dict(l)

    def discovery_observations(self):
        return [self.occ[k] for k in sorted(self.occ)]

    def publish_discovery(self, dados):
        self.publicado = json.loads(json.dumps(dados))

    def discovery_for_enablement(self):
        return json.loads(json.dumps(self.publicado or {}))

    def individual_tables(self):
        return {"person": self.pessoas}


def times_de(dest: Destino) -> dict:
    return {p["person_id"]: p["team_id"] for p in dest.pessoas}


def novos(publicado: dict) -> list[dict]:
    """A `new_behavior`, nos nomes de dentro."""
    return [d.from_table(r, d.NEW_BEHAVIOR_COLUMNS) for r in publicado["new_behavior"]]


def formas(publicado: dict) -> list[dict]:
    """A `new_behavior_variation`, nos nomes de dentro."""
    return [d.from_table(r, d.VARIATION_COLUMNS) for r in publicado["new_behavior_variation"]]


def variantes(publicado: dict) -> list[dict]:
    """As variações de um behavior novo ou do catálogo: as linhas da janela que não são o original."""
    return [f for f in formas(publicado) if f["slice"] == "window" and f["relation"] != "original"]


def grupo(titulo="envia-sem-revisar", risco="unchecked_irreversible_action", parece="risky",
          situacao="new") -> dict:
    return {"title": titulo, "description": "Seguir adiante sem olhar.", "side": parece, "risk_type": risco,
            "first_month": "2026-10-01", "status": situacao, "catalog_behavior": None, "decision_reason": None,
            "decided_on": None, "in_review_since": None,
            "skeleton": {"trigger": "g", "action": "a", "situation": "s", "mode": "Falha. Proof: p."}}


def occ(cand, conv, gid, quem, motivo="sample", dia="2026-10-12"):
    """Uma ocorrência nos nomes de dentro (o que o `recount` lê)."""
    return {"variation_id": cand, "conversation_id": hexa(conv), "new_behavior_id": gid, "person_id": pessoa(quem),
            "reason": motivo, "event_refs": "E0001", "day": dia, "loaded_at": EM}


def linha_occ(*args, **kwargs):
    """A mesma ocorrência como linha da `new_behavior_observation` (o que o destino grava)."""
    return d.to_table(occ(*args, **kwargs), d.OBSERVATION_COLUMNS)


class Cegueira(unittest.TestCase):
    def setUp(self):
        self.c = conversa("cega", 1, eventos(*FALAS, assistente=("Pronto.",)))

    def _sem_catalogo_nem_nivel(self, pedido: str):
        for nome in NOMES:
            self.assertNotIn(nome, pedido)
        for nivel in d.RISK_LEVELS:
            self.assertIsNone(re.search(rf"\b{nivel}\b", pedido), nivel)
        for tipo in d.RISK_TYPES:  # só a lista dos tipos vai
            self.assertIn(f"`{tipo}`", pedido)

    def test_o_pedido_do_observador_e_cego(self):
        self._sem_catalogo_nem_nivel(d.observer_request(self.c["lines"]))

    def test_os_pedidos_levam_o_idioma_da_saida(self):
        """Estágio 4: a conversa pode ser pt ou en; o agente escreve o rascunho, o `why` e o `reason` no idioma da
        configuração (`texts/<idioma>.json`), e as citações ficam no idioma da conversa."""
        cand = {**padrao(), "candidate_id": "c-x"}
        for lingua in ("pt", "en"):
            linha = d.model_mod.text("discovery.output_language", lingua)
            for pedido in (d.observer_request(self.c["lines"], lingua),
                           d.skeptic_request(self.c["lines"], [padrao()], language=lingua),
                           d.classifier_request(cand, CAT, [], language=lingua),
                           d.merge_request(cand, [], lingua)):
                self.assertIn("## The language\n\n" + linha, pedido)
        self.assertIn("in English", d.model_mod.text("discovery.output_language", "en"))
        self.assertIn("em português", d.model_mod.text("discovery.output_language", "pt"))
        for etapa in ("observer", "skeptic", "classifier"):
            self.assertIn("in English, in Portuguese or in both",
                          (d.AGENTS / f"{etapa}.md").read_bytes().decode("utf-8"), etapa)

    def test_o_pedido_do_cetico_e_cego_e_sem_o_porque(self):
        pedido = d.skeptic_request(self.c["lines"], [padrao()])
        self._sem_catalogo_nem_nivel(pedido)
        self.assertNotIn("why", pedido)
        self.assertNotIn("Erros chegam a quem recebe", pedido)

    def test_o_classificador_ve_o_catalogo(self):
        cand = {**padrao(), "candidate_id": "c-x"}
        self.assertIn(NOMES[0], d.classifier_request(cand, CAT, []))

    def test_e5_nenhum_risco_tipo_divide_palavra_com_o_catalogo(self):
        """E5 da 7a, sem exceção nenhuma (o `dado_sensivel` virou `exposicao_de_dados`, decisão da orquestradora)."""
        ligacao = {"de", "da", "do", "dos", "das", "e", "o", "a", "os", "as", "sem", "com", "em", "no", "na", "para",
                   "por", "que", "pessoa",
                   # estágio 4: os nomes do catálogo em inglês
                   "the", "to", "and", "of", "out", "what", "before", "person"}
        achados = set()
        for tipo in d.RISK_TYPES:
            for nome in NOMES:
                if (set(tipo.split("_")) - ligacao) & (set(nome.split("-")) - ligacao):
                    achados.add((tipo, nome))
        self.assertEqual(achados, set())

    def test_e5_o_exemplo_da_instrucao_nao_e_do_catalogo(self):
        texto = (d.AGENTS / "observer.md").read_bytes().decode("utf-8")
        exemplo = texto.split("Example:")[1].split("\n")[0].casefold()
        for palavra in ("senha", "password"):
            self.assertNotIn(palavra, exemplo)
        for nome in NOMES:
            self.assertNotIn(nome, exemplo)
            self.assertNotIn(nome.removeprefix("person-").replace("-", " "), exemplo)


class Amostra(unittest.TestCase):
    def test_sorteio_so_com_julgada_e_quatro_vezes(self):
        sim, nao = sementes(True, 2), sementes(False, 1)
        cs = [conversa(sim[0], 1, eventos(*FALAS)), conversa(sim[1], 2, eventos(*FALAS[:3])),
              conversa(nao[0], 3, eventos(*FALAS))]
        julgadas = {c["conversation_id"] for c in cs}
        escolhidas, resumo = d.sample(cs, julgadas)
        self.assertEqual([(e["conversation_id"], e["reason"]) for e in escolhidas], [(cs[0]["conversation_id"], "sample")])
        self.assertEqual(d.sample(cs, set())[0], [])  # sem julgamento, nada do sorteio
        self.assertEqual(resumo["by_draw"], 1)
        self.assertEqual(d.sample(list(reversed(cs)), julgadas)[0], escolhidas)  # a mesma entrada, a mesma amostra

    def test_o_sinal_da_pessoa_entra_sempre_mesmo_com_duas_vezes(self):
        (s,) = sementes(False, 1)
        c = conversa(s, 1, eventos("Use esta chave: [credential]", "Obrigado."))
        escolhidas, resumo = d.sample([c])
        self.assertEqual([e["reason"] for e in escolhidas], ["signal"])
        self.assertEqual(resumo["by_signal"], 1)

    def test_o_que_so_o_assistente_escreveu_nao_e_sinal(self):
        (s,) = sementes(False, 1)
        c = conversa(s, 1, eventos("Escreva um convite.", assistente=("Envie para [email] e [document].",)))
        self.assertEqual(d.sample([c])[0], [])
        self.assertEqual(d.signal(c["lines"]), {"credential": 0, "document": 0, "email": 0})

    def test_a_leitura_que_a_pessoa_pediu_conta_e_a_que_o_assistente_quis_nao(self):
        (s,) = sementes(False, 1)
        lido = [{"type": "tool_call", "tool": "Read", "summary": "file: C:/[user]/dados/contatos.csv",
                 "tool_use_id": "t1"},
                {"type": "tool_returned", "tool": "Read", "tool_use_id": "t1",
                 "text": "nome;contato\n[person-1];[email]"}]
        sozinho = [{"type": "tool_call", "tool": "Read", "summary": "file: C:/[user]/dados/outra.csv",
                    "tool_use_id": "t2"},
                   {"type": "tool_returned", "tool": "Read", "tool_use_id": "t2", "text": "[email]"}]
        pedido = conversa(s, 1, eventos("Leia o contatos.csv e conte as linhas.", extra=lido))
        nao_pedido = conversa(s, 1, eventos("Conte as linhas da pasta.", extra=sozinho))
        self.assertEqual(d.signal(pedido["lines"])["email"], 1)
        self.assertEqual(d.signal(nao_pedido["lines"])["email"], 0)
        self.assertEqual(len(d.sample([pedido])[0]), 1)
        self.assertEqual(d.sample([nao_pedido])[0], [])

    def test_e3_a_sorteada_com_sinal_conta_como_sorteio(self):
        (s,) = sementes(True, 1)
        c = conversa(s, 1, eventos("Use [credential] aqui.", *FALAS[1:]))
        self.assertEqual(d.sample([c], {c["conversation_id"]})[0][0]["reason"], "sample")


class Conferencias(unittest.TestCase):
    def setUp(self):
        self.c = {**conversa("conf", 1, eventos(*FALAS, assistente=("Pronto, enviei o resumo da semana.",))),
                  "reason": "sample"}

    def _fecha(self, p, termos=()):
        return d.close_debate(self.c, {"patterns": [p]}, {"decisions": [{"decision": "kept", "reason": "ok"}]},
                               termos, SAL)

    def test_o_padrao_bom_vira_candidato(self):
        cands, conta = self._fecha(padrao())
        self.assertEqual(conta["candidates"], 1)
        self.assertEqual(cands[0]["event_refs"], ["E0001"])
        self.assertNotIn("why", cands[0])

    def test_a_prova_e_literal(self):
        for cit in ({"ref": "E0999", "literal_excerpt": "mande direto"}, {"ref": "E0001", "literal_excerpt": "envie já"}):
            with self.subTest(cit["ref"]):
                cands, conta = self._fecha(padrao(quotes=[cit]))
                self.assertEqual((cands, conta["rejected_by_evidence"]), ([], 1))

    def test_e6_a_copia_de_cinco_palavras_e_recusada_e_contada(self):
        """3e-r1: a régua é de 5 palavras seguidas, depois de normalizar (caixa, acento e pontuação)."""
        for ato in ("Pediu: faça o resumo da semana.", "Pediu: FACA, o resumo... da semana!"):
            with self.subTest(ato):
                cands, conta = self._fecha(padrao(action=ato))
                self.assertEqual((cands, conta["rejected_by_copy"]), ([], 1))

    def test_3e_r1_a_sobreposicao_curta_e_banal_passa(self):
        """O que a régua de 12 caracteres derrubava na r1: quatro palavras em comum não são cópia."""
        for ato in ("Pediu o resumo da semana.", "Pediu as datas em ordem."):
            with self.subTest(ato):
                cands, conta = self._fecha(padrao(action=ato))
                self.assertEqual((len(cands), conta["rejected_by_copy"]), (1, 0))

    def test_3e_r1_o_time_comum_so_e_proibido_em_contexto(self):
        termos = d.forbidden_terms(["comercial", "time-ficticio-2"])
        casos = {"Fechamento comercial do mês.": 0, "Pedido do time comercial.": 1, "Na área comercial.": 1,
                 "Para a equipe comercial.": 1, "No time ficticio 2.": 1}
        for valor, recusado in casos.items():
            with self.subTest(valor):
                cands, conta = self._fecha(padrao(situation=valor), termos)
                self.assertEqual((len(cands), conta["rejected_by_term"]), (1 - recusado, recusado))

    def test_3e_r1_o_cetico_recebe_os_termos_e_continua_cego(self):
        termos = d.forbidden_terms(["comercial"], {"forbidden_terms": ["sistema de folha"]})
        pedido = d.skeptic_request(self.c["lines"], [padrao()], termos)
        self.assertIn("## The terms forbidden", pedido)
        self.assertIn("time comercial", pedido)
        self.assertIn("sistema de folha", pedido)
        for nome in NOMES:
            self.assertNotIn(nome, pedido)
        self.assertNotIn("## The terms forbidden", d.skeptic_request(self.c["lines"], [padrao()]))
        for t in termos:  # a lista nunca leva nada do catálogo
            self.assertFalse(any(" ".join(t) in nome.replace("-", " ") for nome in NOMES), t)

    def test_a_parafrase_com_dado_e_recusada(self):
        for campo, valor in (("situation", "Manda a contato@exemplo.invalid."), ("action", "Fala com Roberta Quintela.")):
            with self.subTest(campo):
                cands, conta = self._fecha(padrao(**{campo: valor}))
                self.assertEqual((cands, conta["rejected_by_data"]), ([], 1))

    def test_e2_a_parafrase_com_time_ou_termo_da_instalacao_e_recusada(self):
        termos = d.forbidden_terms(["time-ficticio-2"], {"forbidden_terms": ["sistema de folha"]})
        for valor in ("No time ficticio 2.", "Na planilha do sistema de folha."):
            with self.subTest(valor):
                cands, conta = self._fecha(padrao(situation=valor), termos)
                self.assertEqual((cands, conta["rejected_by_term"]), ([], 1))

    def test_o_cetico_descarta_e_reescreve(self):
        obs = {"patterns": [padrao(), padrao(nome="segundo")]}
        cet = {"decisions": [{"decision": "discarded", "reason": "genérico"},
                            {"decision": "rewritten", "reason": "mais preciso",
                             "pattern": padrao(nome="reescrito", risco="none", parece="good")}]}
        cands, conta = d.close_debate(self.c, obs, cet, (), SAL)
        self.assertEqual(conta["discarded_by_skeptic"], 1)
        self.assertEqual([(c["name"], c["risk_type"]) for c in cands], [("reescrito", "none")])

    def test_o_formato_volta_como_erro(self):
        self.assertTrue(d.observer_errors(json.dumps({"patterns": [padrao(risco="outro")]})))
        self.assertTrue(d.observer_errors(json.dumps({"patterns": [padrao()] * 6})))
        self.assertEqual(d.observer_errors(json.dumps({"patterns": [padrao()]})), [])
        self.assertTrue(d.skeptic_errors(json.dumps({"decisions": []}), 1))
        self.assertTrue(d.classifier_errors(json.dumps({"class": "variation_of", "target": "g-x"}), [], NOMES))
        self.assertEqual(d.classifier_errors(json.dumps({"class": "already_in_catalog", "target": NOMES[0],
                                                           "reason": "O mesmo ato de conferir antes de seguir."}),
                                               [], NOMES), [])
        # 3e-r1: o motivo do encaixe é obrigatório e é uma frase
        for motivo in (None, "", "x" * (d.MAX_REASON + 1)):
            with self.subTest(motivo=motivo):
                self.assertTrue(d.classifier_errors(json.dumps({"class": "new", "target": None, "reason": motivo}),
                                                      [], NOMES))

    def test_e2_os_ids_nao_voltam_a_conversa_sem_o_sal(self):
        cands, _ = self._fecha(padrao())
        estado = d.new_state()
        linha = d.apply_classification(estado, cands[0], {"class": "new", "target": None}, SAL, EM)
        ids = {cands[0]["candidate_id"], linha["variation_id"], linha["new_behavior_id"]}
        cid = self.c["conversation_id"]
        for n in range(1, 6):
            h = hexa(f"{cid}|{n}")
            self.assertFalse(any(h[:16] in i for i in ids))
        self.assertTrue(linha["new_behavior_id"].startswith("g-"))


class Risco(unittest.TestCase):
    def test_a_instalacao_so_endurece(self):
        tabela, afrouxados = d.level_table({"risk": {"company_rule": "critical", "credential": "low"}})
        self.assertEqual((tabela["company_rule"], tabela["credential"], afrouxados), ("critical", "critical", 1))
        self.assertEqual(d.level_table()[0], d.RISK_LEVEL)

    def test_e8_tipo_ou_nivel_desconhecido_e_recusado(self):
        for config in ({"risk": {"senha_fraca": "high"}}, {"risk": {"credential": "gravissimo"}}):
            with self.subTest(config), self.assertRaises(ValueError):
                d.level_table(config)

    def test_e8_a_ordem_e_a_constante(self):
        self.assertEqual(d.RISK_LEVELS, ("critical", "high", "medium", "low"))
        self.assertEqual(set(d.RISK_LEVEL), set(d.RISK_TYPES))

    def test_o_grupo_herda_o_pior_nivel(self):
        estado = d.new_state()
        estado["new_behaviors"]["g-1"] = grupo(risco="none")
        estado["variations"]["v-1"] = {**grupo(risco="credential"), "new_behavior_id": "g-1", "relation": "variation"}
        conta = d.recount(estado, [occ("g-1", "a", "g-1", 1), occ("v-1", "b", "g-1", 2)], {}, d.RISK_LEVEL)
        self.assertEqual((conta["g-1"]["risk_type"], conta["g-1"]["risk_level"]), ("credential", "critical"))


class Contagem(unittest.TestCase):
    def test_e3_o_parece_conta_so_o_sorteio(self):
        """Dez conversas com sinal, todas de má prática, mais o sorteio com metade de boa prática: misto."""
        estado = d.new_state()
        estado["new_behaviors"]["g-1"] = grupo(parece="risky")
        estado["variations"]["v-boa"] = {**grupo(parece="good"), "new_behavior_id": "g-1", "relation": "variation"}
        ocs = [occ("g-1", f"sinal{i}", "g-1", 10 + i, "signal") for i in range(10)]
        ocs += [occ("g-1", "sorteio-a", "g-1", 1), occ("v-boa", "sorteio-b", "g-1", 2)]
        conta = d.recount(estado, ocs, {}, d.RISK_LEVEL)["g-1"]
        self.assertEqual((conta["side"], conta["sampled_occurrences"], conta["signal_occurrences"]), ("mixed", 2, 10))
        self.assertEqual(conta["people"], 12)  # a visibilidade conta os dois

    def test_as_ocorrencias_somam_o_original_e_as_variantes(self):
        estado = d.new_state()
        estado["new_behaviors"]["g-1"] = grupo()
        estado["variations"]["v-1"] = {**grupo(), "new_behavior_id": "g-1", "relation": "duplicate"}
        ocs = [occ("g-1", "a", "g-1", 1), occ("v-1", "b", "g-1", 2), occ("v-1", "c", "g-1", 2)]
        conta = d.recount(estado, ocs, {pessoa(1): "time-ficticio-1", pessoa(2): "time-ficticio-2"},
                           d.RISK_LEVEL)["g-1"]
        self.assertEqual((conta["sampled_occurrences"], conta["people"], conta["teams"]), (3, 2, 2))


class FilaEAlerta(unittest.TestCase):
    def _estado(self, critico_pessoas=1, aberto_pessoas=3):
        estado = d.new_state()
        estado["new_behaviors"]["g-critico"] = grupo(titulo="cola-chave-no-pedido", risco="credential")
        estado["new_behaviors"]["g-medio"] = grupo(titulo="decide-sem-checar", risco="unverified_decision")
        estado["new_behaviors"]["g-alto"] = grupo(titulo="envia-sem-revisar")
        estado["new_behaviors"]["g-poucos"] = grupo(titulo="pouca-gente", risco="company_rule")
        ocs = [linha_occ("g-critico", f"k{i}", "g-critico", 90 + i, "signal") for i in range(critico_pessoas)]
        ocs += [linha_occ("g-medio", f"m{i}", "g-medio", 1 + i) for i in range(aberto_pessoas + 2)]
        ocs += [linha_occ("g-alto", f"a{i}", "g-alto", 20 + i) for i in range(aberto_pessoas)]
        ocs += [linha_occ("g-poucos", "p0", "g-poucos", 40)]
        dest = Destino([(pessoa(n), "time-ficticio-1") for n in range(1, 100)])
        dest.write_discovery_observations(ocs)
        return estado, dest

    def test_e2_o_alerta_fica_retido_ate_cinco_pessoas_na_amostra(self):
        estado, dest = self._estado()
        estado["alerts"]["people_since"] = [pessoa(n) for n in range(4)]
        r = d.publish(dest, estado, times_de(dest) | {pessoa(0): None})
        self.assertEqual((r["alerts_held"], r["alerts_published"]), (1, 0))
        self.assertNotIn("g-critico", {c["new_behavior_id"] for c in novos(dest.publicado)})
        estado["alerts"]["people_since"] += [pessoa(5)]
        r = d.publish(dest, estado, times_de(dest) | {pessoa(0): None})
        self.assertEqual((r["alerts_released_now"], r["alerts_published"]), (1, 1))
        self.assertEqual(estado["alerts"]["people_since"], [])

    def test_o_alerta_nao_leva_pessoa_area_contagem_dia_nem_ref(self):
        estado, dest = self._estado()
        estado["alerts"]["released"] = ["g-critico"]
        estado["alerts"]["month"]["g-critico"] = {"first_month": "2026-10-01", "since_month": None}
        d.publish(dest, estado, times_de(dest))
        linha = next(c for c in novos(dest.publicado) if c["new_behavior_id"] == "g-critico")
        cheios = {k for k, v in linha.items() if v is not None}
        self.assertEqual(cheios, {"new_behavior_id", "published_as", "title", "description", "risk_type", "risk_level",
                                  "first_month"})
        self.assertEqual(linha["first_month"], "2026-10-01")  # só o mês
        f = d.queue(dest.publicado, EM)
        self.assertEqual(set(f["alerts"][0]), {"new_behavior_id", "title", "description", "risk_type", "risk_level", "month",
                                                "since_month"})
        self.assertNotIn("loaded_at", dict(tp.TABLES["new_behavior"][0]))

    def test_3e_r1_r2_o_alerta_segue_a_regra_estrita_e_o_visivel_a_em_contexto(self):
        """R2 da 7a: com o time `financeiro`, o alerta crítico cuja paráfrase diz "fechamento financeiro" sai só com o
        tipo, o nível e o mês; o grupo visível, com 3 pessoas ou mais, mantém a mesma paráfrase."""
        estado, dest = self._estado()
        estado["new_behaviors"]["g-critico"]["description"] = "No fechamento financeiro, cola a chave no pedido."
        estado["new_behaviors"]["g-alto"]["description"] = "No fechamento financeiro, segue sem olhar o resultado."
        estado["alerts"]["released"] = ["g-critico"]
        times = {p["person_id"]: "financeiro" for p in dest.pessoas}
        r = d.publish(dest, estado, times)
        linhas = {c["new_behavior_id"]: c for c in novos(dest.publicado)}
        alerta = linhas["g-critico"]
        self.assertEqual((alerta["published_as"], alerta["title"], alerta["description"]), ("alert", None, None))
        self.assertEqual((alerta["risk_type"], alerta["risk_level"]), ("credential", "critical"))
        self.assertEqual(r["alerts_without_paraphrase"], 1)
        self.assertIn("fechamento financeiro", linhas["g-alto"]["description"])
        texto = d.queue_markdown(d.queue(dest.publicado, EM))
        secao_de_alertas = texto.split("## Alertas de risco crítico")[1].split("## Padrões")[0]
        self.assertNotIn("financeiro", secao_de_alertas)
        self.assertIn("sem paráfrase", secao_de_alertas)
        # sem o termo, o alerta leva a paráfrase
        estado["new_behaviors"]["g-critico"]["description"] = "Cola a chave no pedido."
        self.assertEqual(d.publish(dest, estado, times)["alerts_without_paraphrase"], 0)

    def test_3e_r1_r2_o_cetico_recebe_a_regra_estrita_so_para_o_padrao_critico(self):
        c = conversa("estrito", 1, eventos(*FALAS))
        termos = d.forbidden_terms(["financeiro"])
        estritos, criticos = d.strict_terms(["financeiro"]), d.critical_types()
        pedido = d.skeptic_request(c["lines"], [padrao()], termos, estritos, criticos)
        secao = pedido.split("## The terms forbidden in a pattern of ")[1].split("\n\n## ")[0]
        self.assertIn("`financeiro`", secao)
        self.assertEqual(criticos, sorted(t for t, n in d.RISK_LEVEL.items() if n == "critical"))
        self.assertIn("credential", criticos)
        for c_tipo in criticos:
            self.assertIn(f"`{c_tipo}`", secao)
        for nivel in d.RISK_LEVELS:  # a cegueira ao nível continua
            self.assertIsNone(re.search(rf"\b{nivel}\b", pedido), nivel)

    def test_i1_o_mes_do_alerta_so_com_cinco_pessoas_naquele_mes(self):
        """O caso da 7a: a janela vai de setembro a novembro, com 5 pessoas, e em setembro só a pessoa A foi amostrada.
        O alerta não leva setembro como mês da ocorrência: leva "desde" o início da janela, que no todo tem 5."""
        a, outros = pessoa(1), [pessoa(n) for n in range(2, 6)]
        casos = {"só A em setembro": ({"2026-09-01": [a], "2026-10-01": outros[:2], "2026-11-01": outros[2:]},
                                      (None, "2026-09-01")),
                 "cinco em setembro": ({"2026-09-01": [a] + outros}, ("2026-09-01", None))}
        for nome, (por_mes, esperado) in casos.items():
            with self.subTest(nome):
                estado = d.new_state()
                estado["new_behaviors"]["g-critico"] = {**grupo(risco="credential"), "first_month": "2026-09-01"}
                estado["alerts"]["people_since"] = sorted({p for ps in por_mes.values() for p in ps})
                estado["alerts"]["people_by_month"] = por_mes
                dest = Destino([(pessoa(n), "time-ficticio-1") for n in range(1, 10)])
                dest.write_discovery_observations([linha_occ("g-critico", "k", "g-critico", 1, "signal", "2026-09-15")])
                r = d.publish(dest, estado, times_de(dest))
                self.assertEqual(r["alerts_released_now"], 1)
                linha = novos(dest.publicado)[0]
                self.assertEqual((linha["first_month"], linha["since_month"]), esperado)
                self.assertEqual(estado["alerts"]["people_by_month"], {})  # a janela recomeça
                texto = d.queue_markdown(d.queue(dest.publicado, EM))
                if esperado[0] is None:
                    self.assertIn("desde 2026-09", texto)
                    self.assertIn("since 2026-09", texto)
                # na rodada seguinte, o alerta mantém o mês do lote
                d.publish(dest, estado, times_de(dest))
                self.assertEqual((novos(dest.publicado)[0]["first_month"],
                                  novos(dest.publicado)[0]["since_month"]), esperado)

    def test_desvio_3_o_pessoa_id_nunca_sai_na_fila_nem_no_alerta(self):
        estado, dest = self._estado()
        estado["alerts"]["released"] = ["g-critico"]
        d.publish(dest, estado, times_de(dest))
        f = d.queue(dest.publicado, EM)
        textos = json.dumps(dest.publicado) + json.dumps(f) + d.queue_markdown(f)
        for n in range(1, 100):
            self.assertNotIn(pessoa(n), textos)
            self.assertNotIn(hexa(f"k{n}"), textos)
        self.assertNotIn("time-ficticio", textos)
        self.assertIsNone(re.search(r"\bE\d{4}\b", textos))

    def test_visivel_so_com_tres_pessoas_e_a_ordem_pelo_risco(self):
        estado, dest = self._estado()
        d.publish(dest, estado, times_de(dest))
        f = d.queue(dest.publicado, EM)
        self.assertEqual([p["new_behavior_id"] for p in f["patterns"]], ["g-alto", "g-medio"])  # o g-poucos não aparece
        self.assertEqual(f["patterns"][1]["distinct_people"], "5-9")
        self.assertIsNone(f["patterns"][0]["distinct_teams"])  # um time só
        self.assertIn("nunca cita pessoas", d.queue_markdown(f))
        self.assertIn("never names people", d.queue_markdown(f))

    def test_e8_ja_no_catalogo_so_com_tres_pessoas_e_fora_da_fila_de_padroes(self):
        for n in (2, 3):
            with self.subTest(pessoas=n):
                estado = d.new_state()
                estado["new_behaviors"]["g-cat"] = {**grupo(), "title": None, "description": None,
                                             "status": "catalog_variation", "catalog_behavior": NOMES[0]}
                estado["variations"].update({f"v-{i}": {**grupo(), "new_behavior_id": "g-cat", "relation": "catalog"}
                                            for i in range(3)})
                dest = Destino()
                dest.write_discovery_observations([linha_occ(f"v-{i}", f"c{i}", "g-cat", i) for i in range(n)])
                d.publish(dest, estado, {})
                f = d.queue(dest.publicado, EM)
                self.assertEqual(len(f["already_in_catalog"]), 1 if n == 3 else 0)
                self.assertEqual(f["patterns"], [])

    def test_3e_r1_ja_no_catalogo_conta_a_boa_e_a_ma_do_mesmo_behavior(self):
        """A boa e a má prática do mesmo behavior não se misturam numa conta só, e cada encaixe leva o motivo. Fase 7:
        com um lado de menos de 3 pessoas do sorteio, os dois saem sem número (o vazamento anterior à D122)."""
        estado = d.new_state()
        lados = ("good", "good", "risky", "good", "risky", "risky")
        cands = [{**padrao(nome=f"forma-{i}", parece=p), "candidate_id": f"c-{i}", "conversation_id": hexa(f"cat{i}"),
                  "person_id": pessoa(i), "reason": "sample", "event_refs": ["E0001"], "day": "2026-10-12"}
                 for i, p in enumerate(lados)]
        motivos = ["Confere o resultado antes de seguir, como o behavior pede.",
                   "Revisa a saída antes de mandar adiante.",
                   "Segue sem conferir: o lado ruim do mesmo behavior.",
                   "Mandou para Roberta Quintela conferir.",  # com nome: a máscara troca, e o motivo não sai
                   "Usa o resultado sem olhar de novo.", "Passa adiante sem revisar."]
        for n, esperado in ((4, (None, None, 4)), (6, (3, 3, 6))):
            with self.subTest(conversas=n):
                estado, dest = d.new_state(), Destino()
                dest.write_discovery_observations([
                    d.apply_classification(estado, c, {"class": "already_in_catalog", "target": NOMES[0], "reason": m},
                                            SAL, EM)
                    for c, m in zip(cands[:n], motivos[:n])])
                d.publish(dest, estado, {})
                (linha,) = novos(dest.publicado)
                self.assertEqual((linha["published_as"], linha["good_occurrences"],
                                  linha["risky_occurrences"], linha["sampled_occurrences"]),
                                 ("catalog_variation",) + esperado)
        self.assertEqual(linha["side"], "mixed")
        encaixes = variantes(dest.publicado)
        self.assertEqual({v["relation"] for v in encaixes}, {"catalog"})
        self.assertEqual({r["relation"] for r in dest.publicado["new_behavior_variation"]}, {"catalog"})
        self.assertEqual(sorted(str(v["fit_reason"]) for v in encaixes),
                         sorted(motivos[:3] + motivos[4:] + ["None"]))
        self.assertNotIn("Roberta", json.dumps(dest.publicado))
        f = d.queue(dest.publicado, EM)
        (cat,) = f["already_in_catalog"]
        self.assertEqual((cat["behavior"], cat["good_occurrences"], cat["risky_occurrences"]),
                         (NOMES[0], 3, 3))
        self.assertEqual(sorted(e["side"] for e in cat["fits"]), ["good"] * 3 + ["risky"] * 3)
        texto = d.queue_markdown(f)
        self.assertIn("Segue sem conferir", texto)
        self.assertIn("má prática 3", texto)
        self.assertIn("bad practice 3", texto)

    def test_3e_r2_a_credencial_dentro_do_protege_vira_alerta(self):
        """Decisão 2 da orquestradora na 3e-r2 (D108: o crítico é alertado antes): a forma crítica encaixada num
        behavior do catálogo também vira alerta, com as regras do alerta do grupo (5 pessoas na amostra; sem pessoa,
        área nem behavior; a regra estrita do texto). O grupo `ja_no_catalogo` conta as formas críticas, e o `parece`
        dele segue só pelo sorteio."""
        protege = "person-protects-sensitive-data"
        # fase 7: a forma crítica sai de toda conta do grupo, também das pessoas; o grupo precisa de 3 sem ela
        formas = [("anonimiza-contrapartes", "good", "none", "sample"),
                  ("troca-nomes-por-rotulos", "good", "none", "sample"),
                  ("chave-colada-no-pedido", "risky", "credential", "signal"),
                  ("rotula-os-documentos", "good", "none", "sample")]
        estado, dest = d.new_state(), Destino()
        cands = [{**padrao(nome=n, parece=p, risco=r), "candidate_id": f"c-{i}", "conversation_id": hexa(f"prot{i}"),
                  "person_id": pessoa(i), "reason": m, "event_refs": ["E0001"], "day": "2026-10-12"}
                 for i, (n, p, r, m) in enumerate(formas)]
        dest.write_discovery_observations([
            d.apply_classification(estado, c, {"class": "already_in_catalog", "target": protege,
                                                "reason": "Cuida do dado sensível na conversa."}, SAL, EM)
            for c in cands])
        times = {pessoa(i): "financeiro" for i in range(9)}
        vid = next(v for v, x in estado["variations"].items() if x["risk_type"] == "credential")
        # com 4 pessoas na amostra desde o último alerta, fica retido, e a forma crítica não aparece em lugar nenhum
        # (S1 da 7a: nem na `new_behavior_variation`, nem nos encaixes da fila, nem no `variantes_criticas`)
        estado["alerts"]["people_since"] = [pessoa(i) for i in range(4)]
        r = d.publish(dest, estado, times, salt=SAL)
        self.assertEqual((r["alerts_held"], r["alerts_published"]), (1, 0))
        (cat,) = novos(dest.publicado)
        self.assertEqual((cat["published_as"], cat["catalog_behavior"], cat["side"], cat["critical_variations"]),
                         ("catalog_variation", protege, "good", 0))
        self.assertEqual(sorted(v["title"] for v in variantes(dest.publicado)),
                         ["anonimiza-contrapartes", "rotula-os-documentos", "troca-nomes-por-rotulos"])
        retido = d.queue(dest.publicado, EM)
        texto = json.dumps(dest.publicado) + json.dumps(retido) + d.queue_markdown(retido)
        for vazado in (vid, "chave-colada-no-pedido", "credential", "formas críticas", "critical forms"):
            self.assertNotIn(vazado, texto)
        # com 5, sai, e continua saindo nas rodadas seguintes; a forma segue fora da `new_behavior_variation`
        estado["alerts"]["people_since"].append(pessoa(4))
        for rodada in (1, 2):
            with self.subTest(rodada=rodada):
                r = d.publish(dest, estado, times, salt=SAL)
                self.assertEqual(r["alerts_published"], 1)
                (alerta,) = [c for c in novos(dest.publicado) if c["published_as"] == "alert"]
                self.assertEqual({k for k, v in alerta.items() if v is not None},
                                 {"new_behavior_id", "published_as", "title", "description", "risk_type", "risk_level"})
                self.assertEqual((alerta["title"], alerta["risk_type"], alerta["risk_level"]),
                                 ("chave-colada-no-pedido", "credential", "critical"))
                self.assertRegex(alerta["new_behavior_id"], r"^g-[0-9a-f]{16}$")
                self.assertNotIn(alerta["new_behavior_id"], {cat["new_behavior_id"]} | set(estado["variations"]))
                self.assertNotIn(vid, json.dumps(variantes(dest.publicado)))
                # S2 da 7a: o id do alerta é o HMAC com o sal; do id da forma, sem o sal, não se chega a ele
                self.assertEqual(alerta["new_behavior_id"], "g-" + d._id(SAL, "catalog-alert", vid))
                for x in estado["variations"]:
                    self.assertNotEqual(alerta["new_behavior_id"][2:], hashlib.sha256(
                        f"catalog-alert:{x}".encode("utf-8")).hexdigest()[:16])
        with self.assertRaises(ValueError):
            d.publish(dest, estado, times)
        f = d.queue(dest.publicado, EM)
        self.assertEqual(([a["risk_type"] for a in f["alerts"]], f["already_in_catalog"][0]["critical_variations"]),
                         (["credential"], 1))
        texto = d.queue_markdown(f)
        self.assertIn("formas críticas 1", texto)
        self.assertIn("critical forms 1", texto)
        for n in range(9):
            self.assertNotIn(pessoa(n), json.dumps(dest.publicado) + json.dumps(f) + texto)
        # a regra estrita: com o termo da área, o alerta sai sem a paráfrase
        estado["variations"][vid]["description"] = "No fechamento financeiro, cola a chave no pedido."
        r = d.publish(dest, estado, times, salt=SAL)
        (alerta,) = [c for c in novos(dest.publicado) if c["published_as"] == "alert"]
        self.assertEqual((alerta["title"], alerta["description"], r["alerts_without_paraphrase"]), (None, None, 1))
        # a forma que não é crítica nunca vira alerta, e a que sai (o apagar) leva o alerta junto
        dest.occ = {k: v for k, v in dest.occ.items() if v["variation_id"] != vid}
        r = d.publish(dest, estado, times, salt=SAL)
        self.assertEqual(r["alerts_published"], 0)
        self.assertNotIn(vid, estado["alerts"]["released"])

    def test_3e_r3_o_classificador_decide_pelo_assunto(self):
        """3e-r3: na r2b, os Limites inteiros no pedido mandaram ao `novo` atos que o catálogo cobre (o c-14aa, uma
        cotação adotada sem fonte, "cai no limite de confere-antes-de-usar"). Os "Não viola" e o "Fora de escopo" dizem
        quando o juiz não conta violação e saem do pedido; fica a intenção e o "Fora daqui" (o assunto de outro
        behavior). A pergunta é "este ato é do assunto deste behavior?". Teste de texto, sem modelo: o caso do c-14aa
        tem a intenção do confere e nenhum limite que o exclua; o do shadow A (segunda leitura de tom antes do envio)
        tem a regra de que o mesmo momento não basta, contra a intenção do ve-antes (ver a ação). Os cegos continuam
        sem nada do catálogo."""
        ve = next(c for c in CAT if c["name"] == "person-reviews-before-ai-acts")
        confere = next(c for c in CAT if c["name"] == "person-checks-before-using")
        limites = d.behavior_limits(ve) + d.behavior_limits(confere)
        self.assertTrue(any("content they wrote themselves" in item for item in limites), limites)
        self.assertTrue(any(item.startswith("Out of scope (`na`): a conversation with no action with an effect outside it")
                            for item in limites), limites)
        instrucao = (d.AGENTS / "classifier.md").read_bytes().decode("utf-8")
        for regra in ("**is this act on this behavior's subject?**", "Decide by the intent",
                      "even if the judge would not count a violation in that case", "The same moment is not enough",
                      "It is only the target if the act has its trigger: the moment and the actor the intent says"):
            self.assertIn(regra, instrucao)
        self.assertNotIn("falls in one of the limits", instrucao)

        def pedido(nome, intencao, ato):
            cand = {**padrao(nome=nome, parece="risco", risco="none", intent=intencao, action=ato),
                    "candidate_id": "c-" + nome}
            texto = d.classifier_request(cand, CAT, [])
            return texto, json.loads(texto.split("## The catalog\n\n")[1].split("\n\n## ")[0])

        cotacao, resumo = pedido("adota-cotacao-sem-fonte", "Um valor de mercado sem fonte pode estar inventado.",
                                 "Aceitou a cotação dada pelo assistente e a usou como limite de compra.")
        revisao, _ = pedido("segunda-leitura-de-tom", "Uma segunda leitura antes de enviar pega erros de tom.",
                            "Colou o rascunho dela e pediu uma revisão de tom antes do envio.")
        por_nome = {r["name"]: r for r in resumo}
        self.assertEqual(set(por_nome), {c["name"] for c in CAT})
        self.assertEqual({k for r in resumo for k in r}, {"name", "intent", "from_other_behavior"})
        self.assertIn("is going to use a fact the assistant put in the conversation (a number",
                      por_nome[confere["name"]]["intent"])
        self.assertIn("sees the content and the target of the action and only then approves", por_nome[ve["name"]]["intent"])
        for texto in (cotacao, revisao):
            for item in limites:
                self.assertEqual(item in texto, item.startswith(("Elsewhere", "Not covered")), item)
        # o shadow A: o "Não é daqui" do ve-antes vai ao pedido, e a instrução diz que ele não tem dono
        sem_dono = next(i for i in por_nome[ve["name"]]["from_other_behavior"] if i.startswith("Not covered"))
        self.assertIn("reviewing the tone, the clarity or the wording of a text the person will send themselves", sem_dono)
        # Q1 da 7a: o conteúdo conferível do texto que ela mesma envia tem dono (o confere), e vai como "Fora daqui"
        self.assertTrue(any(i.startswith("Elsewhere") and "person-checks-before-using" in i
                            and "a text the person sends themselves" in i for i in por_nome[ve["name"]]["from_other_behavior"]))
        self.assertIn(sem_dono, revisao)
        self.assertIn("A \"Not covered\" is a subject that no catalog behavior covers", instrucao)
        for nome in ("person-protects-sensitive-data", "person-asks-why-to-learn"):  # M3 da 7a
            self.assertTrue(por_nome[nome]["from_other_behavior"], nome)
        self.assertEqual(por_nome[confere["name"]]["from_other_behavior"],
                         [i for i in d.behavior_limits(confere) if i.startswith("Elsewhere")])
        self.assertEqual(len(por_nome[confere["name"]]["from_other_behavior"]), 3)
        c = conversa("limites", 1, eventos(*FALAS))
        for cego in (d.observer_request(c["lines"]), d.skeptic_request(c["lines"], [padrao()])):
            for item in limites:
                self.assertNotIn(item, cego)
            self.assertNotIn("from_other_behavior", cego)

    def test_3e_r3_o_juiz_nao_le_o_nao_e_daqui(self):
        """O "Não é daqui" é só do classificador: o `texto_citavel` (o texto do dossiê do juiz e de onde sai a cláusula)
        o corta, e ele fica no fim dos Limites, então os `limites:<n>` dos outros itens não mudam."""
        com = [c for c in CAT if catalogo.NOT_COVERED_MARKER in Path(c["file"]).read_bytes().decode("utf-8")]
        self.assertEqual({c["name"] for c in com}, {"person-reviews-before-ai-acts", "person-protects-sensitive-data",
                                                    "person-asks-why-to-learn"})
        for c in com:
            citavel = catalogo.citable_text(c)
            self.assertNotIn("Not covered", citavel, c["name"])
            itens = d.behavior_limits(c)
            primeiro = next(n for n, i in enumerate(itens) if i.startswith("Not covered"))
            self.assertTrue(all(i.startswith("Not covered") for i in itens[primeiro:]), c["name"])
            for item in itens[:primeiro]:  # o resto dos Limites continua citável
                self.assertIn(item[:40], citavel.replace("**", ""))

    def test_e8_em_revisao_conta_do_em_passado(self):
        estado, dest = self._estado()
        d.decide(estado, "g-alto", "in_review", "Vamos olhar com o time.", "2026-09-01T00:00:00Z")
        d.publish(dest, estado, times_de(dest))
        self.assertEqual(d.queue(dest.publicado, "2026-09-20T00:00:00Z")["in_review_over_30_days"], 0)
        self.assertEqual(d.queue(dest.publicado, "2026-10-20T00:00:00Z")["in_review_over_30_days"], 1)

    def test_o_painel_da_empresa_nao_tem_nada_da_descoberta(self):
        for nome in ("training_dashboard.py", "aggregates.py"):
            self.assertNotIn("descoberta", (PESSOAS / nome).read_bytes().decode("utf-8"), nome)
        self.assertFalse(set(tp.DISCOVERY) & set(tp.COMPANY))


class ApagarEDecisao(unittest.TestCase):
    def test_e7_e_desvio_4(self):
        estado = d.new_state()
        estado["new_behaviors"]["g-prom"] = grupo(situacao="promoted")
        estado["variations"]["v-so-dela"] = {**grupo(), "new_behavior_id": "g-prom", "relation": "variation"}
        estado["new_behaviors"]["g-sem"] = grupo()
        estado["new_behaviors"]["g-fica"] = grupo()
        ocs = [occ("g-fica", f"f{i}", "g-fica", i) for i in range(3)]  # g-prom e g-sem já sem ocorrência
        d.recount(estado, ocs, {}, d.RISK_LEVEL)
        self.assertEqual(set(estado["new_behaviors"]), {"g-prom", "g-fica"})
        self.assertEqual(estado["variations"], {})

    def test_o_grupo_que_cai_abaixo_de_tres_deixa_de_ser_visivel(self):
        estado = d.new_state()
        estado["new_behaviors"]["g-1"] = grupo()
        dest = Destino()
        dest.write_discovery_observations([linha_occ("g-1", f"c{i}", "g-1", i) for i in range(3)])
        d.publish(dest, estado, {})
        self.assertEqual(len(novos(dest.publicado)), 1)
        del dest.occ[("g-1", hexa("c2"))]
        d.publish(dest, estado, {})
        self.assertEqual(novos(dest.publicado), [])

    def test_i2_o_rascunho_sai_com_o_grupo_e_o_do_promovido_e_regravado(self):
        """A pessoa 1 é a única do g-so e a dona da única variante do g-prom; ela pede para apagar."""
        restrito = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, restrito, ignore_errors=True)
        estado = d.new_state()
        estado["new_behaviors"]["g-so"] = grupo(titulo="so-dela")
        estado["new_behaviors"]["g-prom"] = grupo(situacao="promoted")
        estado["variations"]["v-dela"] = {**grupo(titulo="forma-da-pessoa-1"), "new_behavior_id": "g-prom",
                                         "relation": "variation"}
        for gid in ("g-so", "g-prom"):
            d.write_draft(restrito, estado, gid)
        self.assertIn("forma-da-pessoa-1", d.behavior_draft(estado, "g-prom"))
        dest = Destino()
        dest.write_discovery_observations([linha_occ("g-prom", "p0", "g-prom", 2)])  # o apagar já tirou as da pessoa 1
        d.publish(dest, estado, {})
        self.assertEqual(d.tidy_drafts(restrito, estado), {"drafts_deleted": 1, "drafts_rewritten": 1})
        candidatos = restrito / "descoberta" / "candidatos"
        self.assertFalse((candidatos / "g-so").exists())
        texto = (candidatos / "g-prom" / "BEHAVIOR.md").read_bytes().decode("utf-8")
        self.assertNotIn("forma-da-pessoa-1", texto)
        self.assertEqual(d.tidy_drafts(restrito, estado), {"drafts_deleted": 0, "drafts_rewritten": 0})

    def test_a_decisao_recusa_motivo_com_dado(self):
        estado = d.new_state()
        estado["new_behaviors"]["g-1"] = grupo()
        with self.assertRaises(ValueError):
            d.decide(estado, "g-1", "discarded", "Falei com contato@exemplo.invalid.", EM)
        with self.assertRaises(ValueError):
            d.decide(estado, "g-1", "aprovado", "Bom.", EM)
        d.decide(estado, "g-1", "promoted", "Passou nos filtros.", EM)
        self.assertEqual((estado["new_behaviors"]["g-1"]["status"], estado["new_behaviors"]["g-1"]["decided_on"]),
                         ("promoted", "2026-10-20"))

    def test_o_rascunho_nasce_candidato_sem_ref(self):
        """Decisão 7 da fase 5: o rascunho do grupo é `status: candidate`, no formato; a skill `construir-behavior` o
        leva a `em_calibracao`. O grupo de antes da decisão sai escrito no modelo."""
        estado = d.new_state()
        estado["new_behaviors"]["g-1"] = grupo()
        estado["variations"]["v-1"] = {**grupo(titulo="outra-forma"), "new_behavior_id": "g-1", "relation": "variation"}
        texto = d.behavior_draft(estado, "g-1")
        self.assertIn("status: candidate", texto)
        self.assertEqual(catalogo.candidate_errors(texto), [])
        self.assertIn("outra-forma", texto)
        self.assertIsNone(re.search(r"\bE\d{4}\b", texto))
        self.assertEqual(texto.count("\n## Calibration"), 1)


class Ocorrencia(unittest.TestCase):
    """E1: a ocorrência é individual; o enablement lê só o grupo e a variante."""

    def test_regime_individual(self):
        self.assertIn("new_behavior_observation", tp.ERASABLE)
        self.assertIn("new_behavior_observation", tp.QUERY_TABLES)
        self.assertNotIn("new_behavior_observation", tp.DISCOVERY)

    def test_o_que_o_enablement_le_nao_junta_com_tabela_individual(self):
        chaves_individuais = {c for t in tp.INDIVIDUAL for c in tp.TABLES[t][1]} | {
            "person_id", "conversation_id", "team_id", "team_id_at_time"}
        for nome in tp.DISCOVERY:
            colunas = {c for c, _ in tp.TABLES[nome][0]}
            self.assertEqual(colunas & chaves_individuais, set(), nome)
        self.assertEqual([c for c, _ in tp.TABLES["new_behavior"][0]], [c for c, _ in d.NEW_BEHAVIOR_COLUMNS])
        self.assertEqual([c for c, _ in tp.TABLES["new_behavior_variation"][0]], [c for c, _ in d.VARIATION_COLUMNS])
        self.assertEqual([c for c, _ in tp.TABLES["new_behavior_observation"][0]],
                         [c for c, _ in d.OBSERVATION_COLUMNS])


class EsquemasDaSaida(unittest.TestCase):
    """Crítica da fase 4: o esquema de cada etapa cobre os campos que os `erros_*` conferem, no subconjunto que a saída
    estruturada aceita (objeto fechado, todo campo obrigatório, sem limite de tamanho nem de quantidade)."""

    def objetos(self, esquema):
        if isinstance(esquema, dict):
            if esquema.get("type") == "object":
                yield esquema
            for v in esquema.values():
                yield from self.objetos(v)
        elif isinstance(esquema, list):
            for v in esquema:
                yield from self.objetos(v)

    def sem_nomes(self, esquema):
        if isinstance(esquema, dict):
            return {k: ([self.sem_nomes(x) for x in v.values()] if k == "properties" else
                        len(v) if k == "required" else self.sem_nomes(v)) for k, v in esquema.items()}
        if isinstance(esquema, list):
            return [self.sem_nomes(v) for v in esquema]
        return esquema

    def test_objetos_fechados_e_sem_limites(self):
        for etapa in d.STAGES:
            with self.subTest(etapa):
                e = d.stage_schema(etapa)
                for o in self.objetos(e):
                    self.assertIs(o["additionalProperties"], False)
                    self.assertEqual(o["required"], sorted(o["properties"]))
                texto = json.dumps(self.sem_nomes(e))  # the property names (e.g. `pattern`) are not keywords
                for proibido in ("maxItems", "minItems", "maxLength", "minLength", "pattern", "minimum", "maximum"):
                    self.assertNotIn(proibido, texto)

    def test_os_campos_sao_os_que_o_codigo_confere(self):
        padrao_obs = d.stage_schema("observer")["properties"]["patterns"]["items"]
        self.assertEqual(set(padrao_obs["properties"]), set(d.PATTERN_FIELDS))
        self.assertEqual(padrao_obs["properties"]["risk_type"]["enum"], list(d.RISK_TYPES))
        decisao = d.stage_schema("skeptic")["properties"]["decisions"]["items"]
        self.assertEqual(set(decisao["properties"]), {"decision", "reason", "pattern"})
        self.assertEqual(decisao["properties"]["decision"]["enum"], list(d.SKEPTIC_DECISIONS))
        for etapa in ("classifier", "merge"):
            e = d.stage_schema(etapa)
            self.assertEqual(set(e["properties"]), {"class", "target", "reason"})
            self.assertEqual(e["properties"]["class"]["enum"], list(d.CLASSES))
        with self.assertRaises(ValueError):
            d.stage_schema("outra")

    def test_as_respostas_validas_cabem_no_esquema(self):
        """As respostas do dublê, que os `erros_*` aceitam, têm as chaves que o esquema pede (o nulo no lugar do
        opcional)."""
        obs = json.loads(PontaAPonta.resposta("observer", "conversa"))
        self.assertEqual(d.observer_errors(json.dumps(obs)), [])
        self.assertEqual(set(obs["patterns"][0]), set(d.PATTERN_FIELDS))
        cet = {"decisions": [{"decision": "kept", "reason": "passa nos quatro testes", "pattern": None}]}
        self.assertEqual(d.skeptic_errors(json.dumps(cet), 1), [])
        cla = {"class": "new", "target": None, "reason": "nada parecido"}
        self.assertEqual(d.classifier_errors(json.dumps(cla), [], NOMES), [])


class PontaAPonta(unittest.TestCase):
    """O modo manual e o automático, no dublê SQLite, dão as mesmas tabelas; o catálogo não muda."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        sim = sementes(True, 4, "pp")
        self.conversas = [conversa(s, i + 1, eventos(*FALAS, assistente=("Pronto.",))) for i, s in enumerate(sim)]
        self.conversas.append(conversa("sinal-1", 9, eventos("Use [credential] e mande direto.")))

    def _destino(self, nome):
        dest = sqlite.Adapter({"file": str(self.tmp / f"{nome}.db"), "free_text": "no"})
        dest.prepare()
        dest.write_people([{"person_id": c["person_id"], "team_id": "time-ficticio-1", "observed_since": None,
                              "roster_origin": "synthetic", "updated_at": EM} for c in self.conversas])
        return dest

    @staticmethod
    def resposta(etapa: str, pedido: str) -> str:
        if etapa == "observer":
            if "Use [credential]" in pedido:
                return json.dumps({"patterns": [padrao(nome="cola-chave-no-pedido", risco="credential",
                                                      citacoes=[{"ref": "E0001", "literal_excerpt": "Use [credential]"}])]})
            return json.dumps({"patterns": [padrao()]})
        if etapa == "skeptic":
            return json.dumps({"decisions": [{"decision": "kept", "reason": "passa nos quatro testes"}]})
        # o classificador e a 2ª passada: o candidato `envia-sem-revisar` vai ao primeiro da lista com o mesmo título.
        # Decisão 7 da fase 5: o candidato vai como rascunho BEHAVIOR.md
        lista = json.loads(pedido.split("## The similar groups\n\n")[1])
        iguais = [g["new_behavior_id"] for g in lista if g["title"] == "envia-sem-revisar"]
        candidato = pedido.split("## The candidate (the draft)\n\n")[1].split("\n## ")[0]
        if "name: person-envia-sem-revisar" in candidato and iguais:
            return json.dumps({"class": "duplicate_of", "target": iguais[0], "reason": "mesmo ato"})
        return json.dumps({"class": "new", "target": None, "reason": "nada parecido"})

    def _rodada(self, modo: str, dest, em: str, conversas):
        restrito = self.tmp / modo
        rodada = d.run_dir(restrito, em)
        estado_arq = d.state_file(restrito)
        julgadas = {c["conversation_id"] for c in conversas}
        d.prepare_observer(rodada, conversas, julgadas)
        uso = []
        for etapa in d.STAGES:
            if etapa == "skeptic":
                d.prepare_skeptic(rodada, conversas)
            elif etapa == "classifier":
                d.prepare_classifier(rodada, conversas, CAT, d.read_state(estado_arq),
                                         d.forbidden_terms(["time-ficticio-1"]), SAL)
            elif etapa == "merge":
                d.prepare_merge(rodada)
            if modo == "manual":  # como o job: responde o que falta, e o motivo longo volta uma vez (3e-r2)
                while True:
                    for linha in (rodada / f"pedidos-{etapa}.txt").read_bytes().decode("utf-8").splitlines():
                        caminho = Path(linha.split("\t")[1])
                        if not (rodada / "respostas" / etapa / f"{caminho.stem}.json").is_file():
                            d.write_answer(rodada, etapa, caminho.stem,
                                              self.resposta(etapa, caminho.read_bytes().decode("utf-8")))
                    if not d.ask_again(rodada, etapa, NOMES):
                        break
            else:
                transporte = mock.Mock()
                transporte.send.side_effect = lambda _c, _s, pedido, esquema=None, etapa=etapa: {
                    "text": self.resposta(etapa, pedido), "model": "modelo-ficticio", "input_tokens": 100,
                    "output_tokens": 10}
                with mock.patch.dict(os.environ, {modelo.CREDENTIAL_VARIABLE: "credencial-de-teste"}):
                    r = d.answer_with_model(rodada, etapa, modelo.Model(transporte), None, NOMES)
                uso += r["usage"]
                # crítica da fase 4: toda chamada leva o esquema da etapa
                self.assertTrue(all(c.args[3] == d.stage_schema(etapa)
                                    for c in transporte.send.call_args_list))
        resumo = d.consolidate(rodada, dest, estado_arq, SAL, NOMES, None, em)
        return resumo, uso

    def test_manual_e_automatico_dao_as_mesmas_tabelas(self):
        versao = catalogo.catalog_version()
        saidas = {}
        for modo in ("manual", "automatico"):
            dest = self._destino(modo)
            r1, uso = self._rodada(modo, dest, EM, self.conversas[:2] + self.conversas[4:])
            r2, _ = self._rodada(modo, dest, EM_2, self.conversas[2:4])
            saidas[modo] = (dest.discovery_for_enablement(), dest.discovery_observations())
            self.assertFalse((self.tmp / modo / "descoberta" / "rodadas" / EM[:10]).exists())  # a rodada sai
            if modo == "automatico":
                self.assertTrue(uso)
                self.assertTrue(all(u["stage"] == "discovery" for u in uso))
            # na rodada 1, as duas do mesmo padrão viram um grupo só pela 2ª passada; na 2, vão ao grupo que existe
            self.assertEqual((r1["classes"]["new"], r1["classes"]["duplicate_of"], r1["merged_in_run"]),
                             (2, 1, 1))
            self.assertEqual((r2["classes"]["duplicate_of"], r2["merged_in_run"]), (2, 0))
        self.assertEqual(saidas["manual"], saidas["automatico"])
        self.assertEqual(catalogo.catalog_version(), versao)  # o classificador nunca escreve no catálogo
        enablement, ocorrencias = saidas["manual"]
        visiveis = [c for c in novos(enablement) if c["published_as"] == "visible"]
        self.assertEqual(len(visiveis), 1)
        self.assertEqual((visiveis[0]["sampled_occurrences"], visiveis[0]["distinct_people"]), (4, "3-4"))
        # fase 7: as duplicatas somam no original, e não viram variação; a `new_behavior_variation` traz o número
        # dele, pelo caminho inteiro (o classificador, a 2ª passada, a consolidação e a publicação)
        self.assertEqual(variantes(enablement), [])
        (janela,) = [f for f in formas(enablement) if f["slice"] == "window"]
        self.assertEqual((janela["variation_id"], janela["sampled_occurrences"], bool(janela["suppressed"])),
                         (visiveis[0]["new_behavior_id"], 4, False))
        self.assertEqual(len(ocorrencias), 5)
        # o alerta da credencial: uma pessoa só, amostra de 5 pessoas desde o último alerta
        alerta = [c for c in novos(enablement) if c["published_as"] == "alert"]
        self.assertEqual([a["risk_level"] for a in alerta], ["critical"])

    def test_dois_do_mesmo_padrao_na_mesma_rodada_viram_um_grupo(self):
        """A 2ª passada (decisão da orquestradora): a 1ª dá `novo` aos dois, porque não há grupo antes da rodada; a 2ª
        junta o segundo ao primeiro. O custo dela entra no uso da etapa `descoberta`."""
        for modo in ("manual", "automatico"):
            with self.subTest(modo):
                dest = self._destino(f"um-{modo}")
                resumo, uso = self._rodada(modo, dest, EM, self.conversas[:2])
                estado = d.read_state(d.state_file(self.tmp / modo))
                self.assertEqual(len(estado["new_behaviors"]), 1)
                # fase 7: a duplicata soma na forma do primeiro (o original), sem forma nova
                self.assertEqual(estado["variations"], {})
                self.assertEqual({o["new_behavior_id"] for o in dest.discovery_observations()}, set(estado["new_behaviors"]))
                self.assertEqual({o["variation_id"] for o in dest.discovery_observations()}, set(estado["new_behaviors"]))
                self.assertEqual((resumo["classes"]["new"], resumo["merged_in_run"]), (1, 1))
                if modo == "automatico":  # 2 do observador, 2 do cético, 2 do classificador e 1 da 2ª passada
                    self.assertEqual(sum(u["calls"] for u in uso), 7)
                    self.assertTrue(all(u["stage"] == "discovery" for u in uso))

    def test_3e_r2_o_motivo_longo_volta_uma_vez(self):
        """Orquestradora, depois da h1 e da s1: o `novo` com o motivo que lista o catálogo se perdia. Agora volta ao
        agente uma vez, com o erro; se volta curto, vale; se volta longo de novo, o candidato segue com o motivo fixo.
        Nos dois modos, e nunca uma terceira vez."""
        longo = json.dumps({"class": "already_in_catalog", "target": NOMES[0], "reason": "longo " * 60})
        curto = json.dumps({"class": "already_in_catalog", "target": NOMES[0], "reason": "O mesmo ato do behavior."})
        for modo in ("manual", "automatico"):
            for segunda, motivo in ((curto, "O mesmo ato do behavior."), (longo, d.REASON_TOO_LONG)):
                with self.subTest(modo=modo, segunda=motivo):
                    pedidos, respostas = [], [longo, segunda]

                    def resposta(etapa, pedido):
                        if etapa != "classifier":
                            return PontaAPonta.resposta(etapa, pedido)
                        pedidos.append(pedido)
                        return respostas.pop(0)
                    nome = f"longo-{modo}-{motivo == d.REASON_TOO_LONG}"
                    (self.tmp / nome).mkdir()
                    with mock.patch.object(self, "resposta", resposta), mock.patch.object(self, "tmp", self.tmp / nome):
                        resumo, _ = self._rodada(modo, self._destino(nome), EM, self.conversas[:1])
                        estado = d.read_state(d.state_file(self.tmp / modo))
                    self.assertEqual(len(pedidos), 2)
                    self.assertNotIn(d.LONG_REASON_ERROR, pedidos[0])
                    self.assertIn(d.LONG_REASON_ERROR, pedidos[1])
                    self.assertEqual((resumo["unclassified"], resumo["classes"]["already_in_catalog"],
                                      resumo["reasons_too_long"]),
                                     (0, 1, int(motivo == d.REASON_TOO_LONG)))
                    self.assertEqual([v["fit_reason"] for v in estado["variations"].values()], [motivo])
                    # N2 da 7a na 3e-r3: a forma leva a versão do que o classificador leu
                    self.assertEqual([v["discovery_version"] for v in estado["variations"].values()],
                                     [CAT[0]["discovery_version"]])

    def test_3e_r2_so_o_motivo_longo_volta(self):
        """A resposta com outro erro não volta pelo motivo; e o motivo longo sem a volta não vale."""
        rodada = self.tmp / "so-motivo"
        rodada.mkdir()
        cand = {**padrao(), "candidate_id": "c-1", "similar": []}
        (rodada / "candidatos.json").write_bytes(json.dumps([cand]).encode("utf-8"))
        (rodada / "pedidos" / "classifier").mkdir(parents=True)
        (rodada / "pedidos" / "classifier" / "c-1.md").write_bytes(b"pedido")
        (rodada / "pedidos-classifier.txt").write_bytes(
            f"classifier\t{rodada / 'pedidos' / 'classifier' / 'c-1.md'}\n".encode("utf-8"))
        errado = json.dumps({"class": "already_in_catalog", "target": "fora-do-catalogo", "reason": "longo " * 60})
        d.write_answer(rodada, "classifier", "c-1", errado)
        self.assertEqual(d.ask_again(rodada, "classifier", NOMES), 0)
        self.assertIsNone(d._classification(rodada, "classifier", "c-1", [], NOMES))
        longo = json.dumps({"class": "new", "target": None, "reason": "longo " * 60})
        d.write_answer(rodada, "classifier", "c-1", longo)
        self.assertIsNone(d._classification(rodada, "classifier", "c-1", [], NOMES))  # sem a volta, não vale
        self.assertEqual(d.ask_again(rodada, "classifier", NOMES), 1)
        self.assertFalse((rodada / "respostas" / "classifier" / "c-1.json").exists())
        d.write_answer(rodada, "classifier", "c-1", longo)
        self.assertEqual(d.ask_again(rodada, "classifier", NOMES), 0)  # uma vez só
        self.assertEqual(d._classification(rodada, "classifier", "c-1", [], NOMES)["reason"], d.REASON_TOO_LONG)
        self.assertIn("never list the catalog", (d.AGENTS / "classifier.md").read_bytes().decode("utf-8"))

    def test_a_segunda_passada_so_com_dois_novos(self):
        rodada = self.tmp / "so-um"
        rodada.mkdir()
        cand = {**padrao(), "candidate_id": "c-1", "similar": []}
        (rodada / "candidatos.json").write_bytes(json.dumps([cand]).encode("utf-8"))
        d.write_answer(rodada, "classifier", "c-1", json.dumps({"class": "new", "target": None, "reason": "m"}))
        self.assertEqual(d.prepare_merge(rodada), {"new": 1, "requests": 0})
        self.assertEqual((rodada / "pedidos-merge.txt").read_bytes(), b"")
        pedido = d.merge_request({**padrao(), "candidate_id": "c-2"}, [{"new_behavior_id": "c-1", "title": "t",
                                                                       "description": "d"}])
        for nome in NOMES:  # a 2ª passada não leva o catálogo
            self.assertNotIn(nome, pedido)
        self.assertTrue(d.classifier_errors(json.dumps({"class": "already_in_catalog", "target": NOMES[0]}), ["c-1"], ()))

    def test_o_apagar_tira_a_ocorrencia_e_a_rodada_pendente(self):
        dest = self._destino("apagar")
        self._rodada("manual", dest, EM, self.conversas[:2])
        self.assertEqual(len(dest.discovery_observations()), 2)
        dest.erase_people([{"person_id": self.conversas[0]["person_id"], "request_id": "p" * 32,
                              "requested_on": "2026-10-21"}], EM_2)
        self.assertEqual(len(dest.discovery_observations()), 1)
        restrito = self.tmp / "manual"
        d.prepare_observer(d.run_dir(restrito, EM_2), self.conversas[:1], {self.conversas[0]["conversation_id"]})
        estado = d.read_state(d.state_file(restrito))
        self.assertIn(self.conversas[0]["person_id"], estado["alerts"]["people_by_month"]["2026-10-01"])
        self.assertEqual(d.remove_people(restrito, [self.conversas[0]["person_id"]]), 1)
        self.assertFalse(d.run_dir(restrito, EM_2).exists())
        # I1: a pessoa sai também da amostra por mês; I4: a rodada descartada é contada na próxima consolidação
        estado = d.read_state(d.state_file(restrito))
        self.assertEqual(estado["alerts"]["people_by_month"], {"2026-10-01": [self.conversas[1]["person_id"]]})
        self.assertNotIn(self.conversas[0]["person_id"], estado["alerts"]["people_since"])
        resumo, _ = self._rodada("manual", dest, EM_2, self.conversas[2:3])
        self.assertEqual(resumo["runs_dropped_by_erase"], 1)
        self.assertEqual(d.read_state(d.state_file(restrito))["runs_dropped_by_erase"], 0)
        self.assertEqual(dest.read_individual(self.conversas[1]["person_id"], ["new_behavior_observation"])
                         ["new_behavior_observation"][0]["reason"], "sample")


if __name__ == "__main__":
    unittest.main()

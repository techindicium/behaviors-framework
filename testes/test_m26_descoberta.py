"""M26, 3e: a descoberta cega (D108; E1 a E8 da 7a). Só dados inventados; nada de rede nem de relógio.

O que se prova: a cegueira; a amostra, com o sinal só no que a pessoa pôs; as conferências do código; os grupos, as
variantes e o `ja_no_catalogo`; o risco, que a Instalação só endurece; a fila e o alerta crítico sem pessoa; o
apagar; o rascunho em calibração; a ocorrência individual; e o modo manual igual ao automático. Desde a junção de
2026-11-25, as tabelas falam inglês; o teste lê as linhas nos nomes de dentro (`descoberta.da_tabela`)."""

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
PESSOAS = RAIZ / "plataforma" / "pessoas"
sys.path.insert(0, str(PESSOAS))

import catalogo  # noqa: E402
import descoberta as d  # noqa: E402
import modelo  # noqa: E402
import tabelas_pessoas as tp  # noqa: E402
from adaptadores import sqlite  # noqa: E402

SAL = b"sal-de-teste-da-descoberta"
CAT = catalogo.carregar()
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
        evs.append({"id": f"E{n:04d}", "tipo": "mensagem_pessoa", "via": "chat", "texto": f, "etapa": None,
                    "em": "2026-10-12T10:00:00Z"})
        if assistente:
            n += 1
            evs.append({"id": f"E{n:04d}", "tipo": "mensagem_condutor", "texto": assistente[0], "etapa": None})
    for ev in extra:
        n += 1
        evs.append({**ev, "id": f"E{n:04d}", "etapa": None})
    return evs


def conversa(semente: str, quem: int, linhas_eventos: list[dict], dia: str = "2026-10-12") -> dict:
    cab = {"esquema": "conversa/2", "tipo": "cabecalho", "pessoa_id": pessoa(quem),
           "mascara": {"versao": "4", "aplicada": True, "tipos": [], "contagem": {}}}
    return {"conversa_id": hexa(f"conversa-{semente}"), "pessoa_id": pessoa(quem), "dia": dia,
            "linhas": [cab] + linhas_eventos}


FALAS = ("Faça o resumo da semana e mande direto pro pessoal.", "Coloque as datas em ordem.",
         "Tire as linhas repetidas.", "Pode mandar agora.")


def sementes(sorteada: bool, n: int, prefixo: str = "s") -> list[str]:
    """`n` sementes cujo `conversa_id` o hash sorteia (ou não)."""
    achadas, i = [], 0
    while len(achadas) < n:
        s = f"{prefixo}{i}"
        if d.sorteada(hexa(f"conversa-{s}")) == sorteada:
            achadas.append(s)
        i += 1
    return achadas


def padrao(nome: str = "envia-sem-revisar", parece: str = "ma_pratica",
           risco: str = "acao_irreversivel_sem_conferir", **mudar) -> dict:
    p = {"nome": nome, "intencao": "Seguir adiante com algo produzido pela IA sem olhar o resultado.",
         "gatilho": "Quando a entrega vai a outras pessoas.", "ato": "Pediu o envio imediato.",
         "situacao": "Um relatório recorrente.", "parece": parece, "por_que": "Erros chegam a quem recebe.",
         "modo": "Falha: segue sem leitura. Prova: o pedido de envio vem logo depois.", "risco_tipo": risco,
         "citacoes": [{"ref": "E0001", "trecho_literal": "mande direto"}]}
    p.update(mudar)
    return p


class Destino:
    """Um destino em memória, só com o que a descoberta usa. Guarda as tabelas como saem (em inglês)."""

    def __init__(self, pessoas=()):
        self.occ, self.publicado, self.pessoas = {}, None, [{"person_id": p, "team_id": t} for p, t in pessoas]

    def gravar_ocorrencias_descoberta(self, linhas):
        for l in linhas:
            self.occ[(l["variation_id"], l["conversation_id"])] = dict(l)

    def ocorrencias_descoberta(self):
        return [self.occ[k] for k in sorted(self.occ)]

    def publicar_descoberta(self, dados):
        self.publicado = json.loads(json.dumps(dados))

    def descoberta_do_enablement(self):
        return json.loads(json.dumps(self.publicado or {}))

    def individuais(self):
        return {"person": self.pessoas}


def times_de(dest: Destino) -> dict:
    return {p["person_id"]: p["team_id"] for p in dest.pessoas}


def novos(publicado: dict) -> list[dict]:
    """A `new_behavior`, nos nomes de dentro."""
    return [d.da_tabela(r, d.DE_PARA_BEHAVIOR_NOVO) for r in publicado["new_behavior"]]


def formas(publicado: dict) -> list[dict]:
    """A `new_behavior_variation`, nos nomes de dentro."""
    return [d.da_tabela(r, d.DE_PARA_VARIACAO) for r in publicado["new_behavior_variation"]]


def variantes(publicado: dict) -> list[dict]:
    """As variações de um behavior novo ou do catálogo: as linhas da janela que não são o original."""
    return [f for f in formas(publicado) if f["recorte"] == "janela" and f["relacao"] != "original"]


def grupo(titulo="envia-sem-revisar", risco="acao_irreversivel_sem_conferir", parece="ma_pratica",
          situacao="novo") -> dict:
    return {"titulo": titulo, "descricao": "Seguir adiante sem olhar.", "parece": parece, "risco_tipo": risco,
            "primeiro_mes": "2026-10-01", "situacao": situacao, "relacionado_a": None, "decisao_motivo": None,
            "decidido_em": None, "em_revisao_desde": None,
            "esqueleto": {"gatilho": "g", "ato": "a", "situacao": "s", "modo": "Falha. Prova: p."}}


def occ(cand, conv, gid, quem, motivo="sorteio", dia="2026-10-12"):
    """Uma ocorrência nos nomes de dentro (o que o `recontar` lê)."""
    return {"candidato_id": cand, "conversa_id": hexa(conv), "grupo_id": gid, "pessoa_id": pessoa(quem),
            "motivo": motivo, "refs": "E0001", "dia": dia, "carregado_em": EM}


def linha_occ(*args, **kwargs):
    """A mesma ocorrência como linha da `new_behavior_observation` (o que o destino grava)."""
    return d.na_tabela(occ(*args, **kwargs), d.DE_PARA_OCORRENCIA)


class Cegueira(unittest.TestCase):
    def setUp(self):
        self.c = conversa("cega", 1, eventos(*FALAS, assistente=("Pronto.",)))

    def _sem_catalogo_nem_nivel(self, pedido: str):
        for nome in NOMES:
            self.assertNotIn(nome, pedido)
        for nivel in d.NIVEIS:
            self.assertIsNone(re.search(rf"\b{nivel}\b", pedido), nivel)
        for tipo in d.RISCO_TIPOS:  # só a lista dos tipos vai
            self.assertIn(f"`{tipo}`", pedido)

    def test_o_pedido_do_observador_e_cego(self):
        self._sem_catalogo_nem_nivel(d.pedido_observador(self.c["linhas"]))

    def test_o_pedido_do_cetico_e_cego_e_sem_o_porque(self):
        pedido = d.pedido_cetico(self.c["linhas"], [padrao()])
        self._sem_catalogo_nem_nivel(pedido)
        self.assertNotIn("por_que", pedido)
        self.assertNotIn("Erros chegam a quem recebe", pedido)

    def test_o_classificador_ve_o_catalogo(self):
        cand = {**padrao(), "candidato_id": "c-x"}
        self.assertIn(NOMES[0], d.pedido_classificador(cand, CAT, []))

    def test_e5_nenhum_risco_tipo_divide_palavra_com_o_catalogo(self):
        """E5 da 7a, sem exceção nenhuma (o `dado_sensivel` virou `exposicao_de_dados`, decisão da orquestradora)."""
        ligacao = {"de", "da", "do", "dos", "das", "e", "o", "a", "os", "as", "sem", "com", "em", "no", "na", "para",
                   "por", "que", "pessoa"}
        achados = set()
        for tipo in d.RISCO_TIPOS:
            for nome in NOMES:
                if (set(tipo.split("_")) - ligacao) & (set(nome.split("-")) - ligacao):
                    achados.add((tipo, nome))
        self.assertEqual(achados, set())

    def test_e5_o_exemplo_da_instrucao_nao_e_do_catalogo(self):
        texto = (d.AGENTES / "observador.md").read_bytes().decode("utf-8")
        exemplo = texto.split("Exemplo:")[1].split("\n")[0].casefold()
        self.assertNotIn("senha", exemplo)
        for nome in NOMES:
            self.assertNotIn(nome, exemplo)
            self.assertNotIn(nome.removeprefix("pessoa-").replace("-", " "), exemplo)


class Amostra(unittest.TestCase):
    def test_sorteio_so_com_julgada_e_quatro_vezes(self):
        sim, nao = sementes(True, 2), sementes(False, 1)
        cs = [conversa(sim[0], 1, eventos(*FALAS)), conversa(sim[1], 2, eventos(*FALAS[:3])),
              conversa(nao[0], 3, eventos(*FALAS))]
        julgadas = {c["conversa_id"] for c in cs}
        escolhidas, resumo = d.amostra(cs, julgadas)
        self.assertEqual([(e["conversa_id"], e["motivo"]) for e in escolhidas], [(cs[0]["conversa_id"], "sorteio")])
        self.assertEqual(d.amostra(cs, set())[0], [])  # sem julgamento, nada do sorteio
        self.assertEqual(resumo["por_sorteio"], 1)
        self.assertEqual(d.amostra(list(reversed(cs)), julgadas)[0], escolhidas)  # a mesma entrada, a mesma amostra

    def test_o_sinal_da_pessoa_entra_sempre_mesmo_com_duas_vezes(self):
        (s,) = sementes(False, 1)
        c = conversa(s, 1, eventos("Use esta chave: [credencial]", "Obrigado."))
        escolhidas, resumo = d.amostra([c])
        self.assertEqual([e["motivo"] for e in escolhidas], ["sinal"])
        self.assertEqual(resumo["por_sinal"], 1)

    def test_o_que_so_o_assistente_escreveu_nao_e_sinal(self):
        (s,) = sementes(False, 1)
        c = conversa(s, 1, eventos("Escreva um convite.", assistente=("Envie para [email] e [documento].",)))
        self.assertEqual(d.amostra([c])[0], [])
        self.assertEqual(d.sinal(c["linhas"]), {"credencial": 0, "documento": 0, "email": 0})

    def test_a_leitura_que_a_pessoa_pediu_conta_e_a_que_o_assistente_quis_nao(self):
        (s,) = sementes(False, 1)
        lido = [{"tipo": "ferramenta", "ferramenta": "Read", "resumo": "arquivo: C:/[usuario]/dados/contatos.csv",
                 "tool_use_id": "t1"},
                {"tipo": "ferramenta_resultado", "ferramenta": "Read", "tool_use_id": "t1",
                 "texto": "nome;contato\n[pessoa-1];[email]"}]
        sozinho = [{"tipo": "ferramenta", "ferramenta": "Read", "resumo": "arquivo: C:/[usuario]/dados/outra.csv",
                    "tool_use_id": "t2"},
                   {"tipo": "ferramenta_resultado", "ferramenta": "Read", "tool_use_id": "t2", "texto": "[email]"}]
        pedido = conversa(s, 1, eventos("Leia o contatos.csv e conte as linhas.", extra=lido))
        nao_pedido = conversa(s, 1, eventos("Conte as linhas da pasta.", extra=sozinho))
        self.assertEqual(d.sinal(pedido["linhas"])["email"], 1)
        self.assertEqual(d.sinal(nao_pedido["linhas"])["email"], 0)
        self.assertEqual(len(d.amostra([pedido])[0]), 1)
        self.assertEqual(d.amostra([nao_pedido])[0], [])

    def test_e3_a_sorteada_com_sinal_conta_como_sorteio(self):
        (s,) = sementes(True, 1)
        c = conversa(s, 1, eventos("Use [credencial] aqui.", *FALAS[1:]))
        self.assertEqual(d.amostra([c], {c["conversa_id"]})[0][0]["motivo"], "sorteio")


class Conferencias(unittest.TestCase):
    def setUp(self):
        self.c = {**conversa("conf", 1, eventos(*FALAS, assistente=("Pronto, enviei o resumo da semana.",))),
                  "motivo": "sorteio"}

    def _fecha(self, p, termos=()):
        return d.fechar_debate(self.c, {"padroes": [p]}, {"decisoes": [{"decisao": "mantido", "motivo": "ok"}]},
                               termos, SAL)

    def test_o_padrao_bom_vira_candidato(self):
        cands, conta = self._fecha(padrao())
        self.assertEqual(conta["candidatos"], 1)
        self.assertEqual(cands[0]["refs"], ["E0001"])
        self.assertNotIn("por_que", cands[0])

    def test_a_prova_e_literal(self):
        for cit in ({"ref": "E0999", "trecho_literal": "mande direto"}, {"ref": "E0001", "trecho_literal": "envie já"}):
            with self.subTest(cit["ref"]):
                cands, conta = self._fecha(padrao(citacoes=[cit]))
                self.assertEqual((cands, conta["recusado_por_prova"]), ([], 1))

    def test_e6_a_copia_de_cinco_palavras_e_recusada_e_contada(self):
        """3e-r1: a régua é de 5 palavras seguidas, depois de normalizar (caixa, acento e pontuação)."""
        for ato in ("Pediu: faça o resumo da semana.", "Pediu: FACA, o resumo... da semana!"):
            with self.subTest(ato):
                cands, conta = self._fecha(padrao(ato=ato))
                self.assertEqual((cands, conta["recusado_por_copia"]), ([], 1))

    def test_3e_r1_a_sobreposicao_curta_e_banal_passa(self):
        """O que a régua de 12 caracteres derrubava na r1: quatro palavras em comum não são cópia."""
        for ato in ("Pediu o resumo da semana.", "Pediu as datas em ordem."):
            with self.subTest(ato):
                cands, conta = self._fecha(padrao(ato=ato))
                self.assertEqual((len(cands), conta["recusado_por_copia"]), (1, 0))

    def test_3e_r1_o_time_comum_so_e_proibido_em_contexto(self):
        termos = d.termos_proibidos(["comercial", "time-ficticio-2"])
        casos = {"Fechamento comercial do mês.": 0, "Pedido do time comercial.": 1, "Na área comercial.": 1,
                 "Para a equipe comercial.": 1, "No time ficticio 2.": 1}
        for valor, recusado in casos.items():
            with self.subTest(valor):
                cands, conta = self._fecha(padrao(situacao=valor), termos)
                self.assertEqual((len(cands), conta["recusado_por_termo"]), (1 - recusado, recusado))

    def test_3e_r1_o_cetico_recebe_os_termos_e_continua_cego(self):
        termos = d.termos_proibidos(["comercial"], {"termos_proibidos": ["sistema de folha"]})
        pedido = d.pedido_cetico(self.c["linhas"], [padrao()], termos)
        self.assertIn("## Os termos proibidos", pedido)
        self.assertIn("time comercial", pedido)
        self.assertIn("sistema de folha", pedido)
        for nome in NOMES:
            self.assertNotIn(nome, pedido)
        self.assertNotIn("## Os termos proibidos", d.pedido_cetico(self.c["linhas"], [padrao()]))
        for t in termos:  # a lista nunca leva nada do catálogo
            self.assertFalse(any(" ".join(t) in nome.replace("-", " ") for nome in NOMES), t)

    def test_a_parafrase_com_dado_e_recusada(self):
        for campo, valor in (("situacao", "Manda a contato@exemplo.invalid."), ("ato", "Fala com Roberta Quintela.")):
            with self.subTest(campo):
                cands, conta = self._fecha(padrao(**{campo: valor}))
                self.assertEqual((cands, conta["recusado_por_dado"]), ([], 1))

    def test_e2_a_parafrase_com_time_ou_termo_da_instalacao_e_recusada(self):
        termos = d.termos_proibidos(["time-ficticio-2"], {"termos_proibidos": ["sistema de folha"]})
        for valor in ("No time ficticio 2.", "Na planilha do sistema de folha."):
            with self.subTest(valor):
                cands, conta = self._fecha(padrao(situacao=valor), termos)
                self.assertEqual((cands, conta["recusado_por_termo"]), ([], 1))

    def test_o_cetico_descarta_e_reescreve(self):
        obs = {"padroes": [padrao(), padrao(nome="segundo")]}
        cet = {"decisoes": [{"decisao": "descartado", "motivo": "genérico"},
                            {"decisao": "reescrito", "motivo": "mais preciso",
                             "padrao": padrao(nome="reescrito", risco="nenhum", parece="boa_pratica")}]}
        cands, conta = d.fechar_debate(self.c, obs, cet, (), SAL)
        self.assertEqual(conta["descartado_pelo_cetico"], 1)
        self.assertEqual([(c["nome"], c["risco_tipo"]) for c in cands], [("reescrito", "nenhum")])

    def test_o_formato_volta_como_erro(self):
        self.assertTrue(d.erros_observador(json.dumps({"padroes": [padrao(risco="outro")]})))
        self.assertTrue(d.erros_observador(json.dumps({"padroes": [padrao()] * 6})))
        self.assertEqual(d.erros_observador(json.dumps({"padroes": [padrao()]})), [])
        self.assertTrue(d.erros_cetico(json.dumps({"decisoes": []}), 1))
        self.assertTrue(d.erros_classificador(json.dumps({"classe": "variante_de", "alvo": "g-x"}), [], NOMES))
        self.assertEqual(d.erros_classificador(json.dumps({"classe": "ja_no_catalogo", "alvo": NOMES[0],
                                                           "motivo": "O mesmo ato de conferir antes de seguir."}),
                                               [], NOMES), [])
        # 3e-r1: o motivo do encaixe é obrigatório e é uma frase
        for motivo in (None, "", "x" * (d.MOTIVO_MAXIMO + 1)):
            with self.subTest(motivo=motivo):
                self.assertTrue(d.erros_classificador(json.dumps({"classe": "novo", "alvo": None, "motivo": motivo}),
                                                      [], NOMES))

    def test_e2_os_ids_nao_voltam_a_conversa_sem_o_sal(self):
        cands, _ = self._fecha(padrao())
        estado = d.estado_novo()
        linha = d.aplicar_classificacao(estado, cands[0], {"classe": "novo", "alvo": None}, SAL, EM)
        ids = {cands[0]["candidato_id"], linha["variation_id"], linha["new_behavior_id"]}
        cid = self.c["conversa_id"]
        for n in range(1, 6):
            h = hexa(f"{cid}|{n}")
            self.assertFalse(any(h[:16] in i for i in ids))
        self.assertTrue(linha["new_behavior_id"].startswith("g-"))


class Risco(unittest.TestCase):
    def test_a_instalacao_so_endurece(self):
        tabela, afrouxados = d.tabela_de_niveis({"risco": {"regra_da_empresa": "critico", "credencial": "baixo"}})
        self.assertEqual((tabela["regra_da_empresa"], tabela["credencial"], afrouxados), ("critico", "critico", 1))
        self.assertEqual(d.tabela_de_niveis()[0], d.RISCO_NIVEL)

    def test_e8_tipo_ou_nivel_desconhecido_e_recusado(self):
        for config in ({"risco": {"senha_fraca": "alto"}}, {"risco": {"credencial": "gravissimo"}}):
            with self.subTest(config), self.assertRaises(ValueError):
                d.tabela_de_niveis(config)

    def test_e8_a_ordem_e_a_constante(self):
        self.assertEqual(d.NIVEIS, ("critico", "alto", "medio", "baixo"))
        self.assertEqual(set(d.RISCO_NIVEL), set(d.RISCO_TIPOS))

    def test_o_grupo_herda_o_pior_nivel(self):
        estado = d.estado_novo()
        estado["grupos"]["g-1"] = grupo(risco="nenhum")
        estado["variantes"]["v-1"] = {**grupo(risco="credencial"), "grupo_id": "g-1", "relacao": "variante"}
        conta = d.recontar(estado, [occ("g-1", "a", "g-1", 1), occ("v-1", "b", "g-1", 2)], {}, d.RISCO_NIVEL)
        self.assertEqual((conta["g-1"]["risco_tipo"], conta["g-1"]["risco_nivel"]), ("credencial", "critico"))


class Contagem(unittest.TestCase):
    def test_e3_o_parece_conta_so_o_sorteio(self):
        """Dez conversas com sinal, todas de má prática, mais o sorteio com metade de boa prática: misto."""
        estado = d.estado_novo()
        estado["grupos"]["g-1"] = grupo(parece="ma_pratica")
        estado["variantes"]["v-boa"] = {**grupo(parece="boa_pratica"), "grupo_id": "g-1", "relacao": "variante"}
        ocs = [occ("g-1", f"sinal{i}", "g-1", 10 + i, "sinal") for i in range(10)]
        ocs += [occ("g-1", "sorteio-a", "g-1", 1), occ("v-boa", "sorteio-b", "g-1", 2)]
        conta = d.recontar(estado, ocs, {}, d.RISCO_NIVEL)["g-1"]
        self.assertEqual((conta["parece"], conta["ocorrencias_sorteio"], conta["ocorrencias_sinal"]), ("misto", 2, 10))
        self.assertEqual(conta["pessoas"], 12)  # a visibilidade conta os dois

    def test_as_ocorrencias_somam_o_original_e_as_variantes(self):
        estado = d.estado_novo()
        estado["grupos"]["g-1"] = grupo()
        estado["variantes"]["v-1"] = {**grupo(), "grupo_id": "g-1", "relacao": "duplicata"}
        ocs = [occ("g-1", "a", "g-1", 1), occ("v-1", "b", "g-1", 2), occ("v-1", "c", "g-1", 2)]
        conta = d.recontar(estado, ocs, {pessoa(1): "time-ficticio-1", pessoa(2): "time-ficticio-2"},
                           d.RISCO_NIVEL)["g-1"]
        self.assertEqual((conta["ocorrencias_sorteio"], conta["pessoas"], conta["times"]), (3, 2, 2))


class FilaEAlerta(unittest.TestCase):
    def _estado(self, critico_pessoas=1, aberto_pessoas=3):
        estado = d.estado_novo()
        estado["grupos"]["g-critico"] = grupo(titulo="cola-chave-no-pedido", risco="credencial")
        estado["grupos"]["g-medio"] = grupo(titulo="decide-sem-checar", risco="decisao_sem_verificacao")
        estado["grupos"]["g-alto"] = grupo(titulo="envia-sem-revisar")
        estado["grupos"]["g-poucos"] = grupo(titulo="pouca-gente", risco="regra_da_empresa")
        ocs = [linha_occ("g-critico", f"k{i}", "g-critico", 90 + i, "sinal") for i in range(critico_pessoas)]
        ocs += [linha_occ("g-medio", f"m{i}", "g-medio", 1 + i) for i in range(aberto_pessoas + 2)]
        ocs += [linha_occ("g-alto", f"a{i}", "g-alto", 20 + i) for i in range(aberto_pessoas)]
        ocs += [linha_occ("g-poucos", "p0", "g-poucos", 40)]
        dest = Destino([(pessoa(n), "time-ficticio-1") for n in range(1, 100)])
        dest.gravar_ocorrencias_descoberta(ocs)
        return estado, dest

    def test_e2_o_alerta_fica_retido_ate_cinco_pessoas_na_amostra(self):
        estado, dest = self._estado()
        estado["alertas"]["pessoas_desde"] = [pessoa(n) for n in range(4)]
        r = d.publicar(dest, estado, times_de(dest) | {pessoa(0): None})
        self.assertEqual((r["alertas_retidos"], r["alertas_publicados"]), (1, 0))
        self.assertNotIn("g-critico", {c["grupo_id"] for c in novos(dest.publicado)})
        estado["alertas"]["pessoas_desde"] += [pessoa(5)]
        r = d.publicar(dest, estado, times_de(dest) | {pessoa(0): None})
        self.assertEqual((r["alertas_liberados_agora"], r["alertas_publicados"]), (1, 1))
        self.assertEqual(estado["alertas"]["pessoas_desde"], [])

    def test_o_alerta_nao_leva_pessoa_area_contagem_dia_nem_ref(self):
        estado, dest = self._estado()
        estado["alertas"]["liberados"] = ["g-critico"]
        estado["alertas"]["mes"]["g-critico"] = {"primeiro_mes": "2026-10-01", "desde_mes": None}
        d.publicar(dest, estado, times_de(dest))
        linha = next(c for c in novos(dest.publicado) if c["grupo_id"] == "g-critico")
        cheios = {k for k, v in linha.items() if v is not None}
        self.assertEqual(cheios, {"grupo_id", "publicado_como", "titulo", "descricao", "risco_tipo", "risco_nivel",
                                  "primeiro_mes"})
        self.assertEqual(linha["primeiro_mes"], "2026-10-01")  # só o mês
        f = d.fila(dest.publicado, EM)
        self.assertEqual(set(f["alertas"][0]), {"grupo_id", "titulo", "descricao", "risco_tipo", "risco_nivel", "mes",
                                                "desde_mes"})
        self.assertNotIn("loaded_at", dict(tp.TABELAS["new_behavior"][0]))

    def test_3e_r1_r2_o_alerta_segue_a_regra_estrita_e_o_visivel_a_em_contexto(self):
        """R2 da 7a: com o time `financeiro`, o alerta crítico cuja paráfrase diz "fechamento financeiro" sai só com o
        tipo, o nível e o mês; o grupo visível, com 3 pessoas ou mais, mantém a mesma paráfrase."""
        estado, dest = self._estado()
        estado["grupos"]["g-critico"]["descricao"] = "No fechamento financeiro, cola a chave no pedido."
        estado["grupos"]["g-alto"]["descricao"] = "No fechamento financeiro, segue sem olhar o resultado."
        estado["alertas"]["liberados"] = ["g-critico"]
        times = {p["person_id"]: "financeiro" for p in dest.pessoas}
        r = d.publicar(dest, estado, times)
        linhas = {c["grupo_id"]: c for c in novos(dest.publicado)}
        alerta = linhas["g-critico"]
        self.assertEqual((alerta["publicado_como"], alerta["titulo"], alerta["descricao"]), ("alerta", None, None))
        self.assertEqual((alerta["risco_tipo"], alerta["risco_nivel"]), ("credencial", "critico"))
        self.assertEqual(r["alertas_sem_parafrase"], 1)
        self.assertIn("fechamento financeiro", linhas["g-alto"]["descricao"])
        texto = d.fila_markdown(d.fila(dest.publicado, EM))
        secao_de_alertas = texto.split("## Alertas de risco crítico")[1].split("## Padrões")[0]
        self.assertNotIn("financeiro", secao_de_alertas)
        self.assertIn("sem paráfrase", secao_de_alertas)
        # sem o termo, o alerta leva a paráfrase
        estado["grupos"]["g-critico"]["descricao"] = "Cola a chave no pedido."
        self.assertEqual(d.publicar(dest, estado, times)["alertas_sem_parafrase"], 0)

    def test_3e_r1_r2_o_cetico_recebe_a_regra_estrita_so_para_o_padrao_critico(self):
        c = conversa("estrito", 1, eventos(*FALAS))
        termos = d.termos_proibidos(["financeiro"])
        estritos, criticos = d.termos_estritos(["financeiro"]), d.tipos_criticos()
        pedido = d.pedido_cetico(c["linhas"], [padrao()], termos, estritos, criticos)
        secao = pedido.split("## Os termos proibidos no padrão de ")[1].split("\n\n## ")[0]
        self.assertIn("`financeiro`", secao)
        self.assertEqual(criticos, sorted(t for t, n in d.RISCO_NIVEL.items() if n == "critico"))
        self.assertIn("credencial", criticos)
        for c_tipo in criticos:
            self.assertIn(f"`{c_tipo}`", secao)
        for nivel in d.NIVEIS:  # a cegueira ao nível continua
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
                estado = d.estado_novo()
                estado["grupos"]["g-critico"] = {**grupo(risco="credencial"), "primeiro_mes": "2026-09-01"}
                estado["alertas"]["pessoas_desde"] = sorted({p for ps in por_mes.values() for p in ps})
                estado["alertas"]["pessoas_por_mes"] = por_mes
                dest = Destino([(pessoa(n), "time-ficticio-1") for n in range(1, 10)])
                dest.gravar_ocorrencias_descoberta([linha_occ("g-critico", "k", "g-critico", 1, "sinal", "2026-09-15")])
                r = d.publicar(dest, estado, times_de(dest))
                self.assertEqual(r["alertas_liberados_agora"], 1)
                linha = novos(dest.publicado)[0]
                self.assertEqual((linha["primeiro_mes"], linha["desde_mes"]), esperado)
                self.assertEqual(estado["alertas"]["pessoas_por_mes"], {})  # a janela recomeça
                texto = d.fila_markdown(d.fila(dest.publicado, EM))
                if esperado[0] is None:
                    self.assertIn("desde 2026-09", texto)
                    self.assertIn("since 2026-09", texto)
                # na rodada seguinte, o alerta mantém o mês do lote
                d.publicar(dest, estado, times_de(dest))
                self.assertEqual((novos(dest.publicado)[0]["primeiro_mes"],
                                  novos(dest.publicado)[0]["desde_mes"]), esperado)

    def test_desvio_3_o_pessoa_id_nunca_sai_na_fila_nem_no_alerta(self):
        estado, dest = self._estado()
        estado["alertas"]["liberados"] = ["g-critico"]
        d.publicar(dest, estado, times_de(dest))
        f = d.fila(dest.publicado, EM)
        textos = json.dumps(dest.publicado) + json.dumps(f) + d.fila_markdown(f)
        for n in range(1, 100):
            self.assertNotIn(pessoa(n), textos)
            self.assertNotIn(hexa(f"k{n}"), textos)
        self.assertNotIn("time-ficticio", textos)
        self.assertIsNone(re.search(r"\bE\d{4}\b", textos))

    def test_visivel_so_com_tres_pessoas_e_a_ordem_pelo_risco(self):
        estado, dest = self._estado()
        d.publicar(dest, estado, times_de(dest))
        f = d.fila(dest.publicado, EM)
        self.assertEqual([p["grupo_id"] for p in f["padroes"]], ["g-alto", "g-medio"])  # o g-poucos não aparece
        self.assertEqual(f["padroes"][1]["pessoas_distintas"], "5-9")
        self.assertIsNone(f["padroes"][0]["times_distintos"])  # um time só
        self.assertIn("nunca cita pessoas", d.fila_markdown(f))
        self.assertIn("never names people", d.fila_markdown(f))

    def test_e8_ja_no_catalogo_so_com_tres_pessoas_e_fora_da_fila_de_padroes(self):
        for n in (2, 3):
            with self.subTest(pessoas=n):
                estado = d.estado_novo()
                estado["grupos"]["g-cat"] = {**grupo(), "titulo": None, "descricao": None,
                                             "situacao": "ja_no_catalogo", "relacionado_a": NOMES[0]}
                estado["variantes"].update({f"v-{i}": {**grupo(), "grupo_id": "g-cat", "relacao": "catalogo"}
                                            for i in range(3)})
                dest = Destino()
                dest.gravar_ocorrencias_descoberta([linha_occ(f"v-{i}", f"c{i}", "g-cat", i) for i in range(n)])
                d.publicar(dest, estado, {})
                f = d.fila(dest.publicado, EM)
                self.assertEqual(len(f["ja_no_catalogo"]), 1 if n == 3 else 0)
                self.assertEqual(f["padroes"], [])

    def test_3e_r1_ja_no_catalogo_conta_a_boa_e_a_ma_do_mesmo_behavior(self):
        """A boa e a má prática do mesmo behavior não se misturam numa conta só, e cada encaixe leva o motivo. Fase 7:
        com um lado de menos de 3 pessoas do sorteio, os dois saem sem número (o vazamento anterior à D122)."""
        estado = d.estado_novo()
        lados = ("boa_pratica", "boa_pratica", "ma_pratica", "boa_pratica", "ma_pratica", "ma_pratica")
        cands = [{**padrao(nome=f"forma-{i}", parece=p), "candidato_id": f"c-{i}", "conversa_id": hexa(f"cat{i}"),
                  "pessoa_id": pessoa(i), "motivo": "sorteio", "refs": ["E0001"], "dia": "2026-10-12"}
                 for i, p in enumerate(lados)]
        motivos = ["Confere o resultado antes de seguir, como o behavior pede.",
                   "Revisa a saída antes de mandar adiante.",
                   "Segue sem conferir: o lado ruim do mesmo behavior.",
                   "Mandou para Roberta Quintela conferir.",  # com nome: a máscara troca, e o motivo não sai
                   "Usa o resultado sem olhar de novo.", "Passa adiante sem revisar."]
        for n, esperado in ((4, (None, None, 4)), (6, (3, 3, 6))):
            with self.subTest(conversas=n):
                estado, dest = d.estado_novo(), Destino()
                dest.gravar_ocorrencias_descoberta([
                    d.aplicar_classificacao(estado, c, {"classe": "ja_no_catalogo", "alvo": NOMES[0], "motivo": m},
                                            SAL, EM)
                    for c, m in zip(cands[:n], motivos[:n])])
                d.publicar(dest, estado, {})
                (linha,) = novos(dest.publicado)
                self.assertEqual((linha["publicado_como"], linha["ocorrencias_boa_pratica"],
                                  linha["ocorrencias_ma_pratica"], linha["ocorrencias_sorteio"]),
                                 ("ja_no_catalogo",) + esperado)
        self.assertEqual(linha["parece"], "misto")
        encaixes = variantes(dest.publicado)
        self.assertEqual({v["relacao"] for v in encaixes}, {"catalogo"})
        self.assertEqual({r["relation"] for r in dest.publicado["new_behavior_variation"]}, {"catalog"})
        self.assertEqual(sorted(str(v["encaixe_motivo"]) for v in encaixes),
                         sorted(motivos[:3] + motivos[4:] + ["None"]))
        self.assertNotIn("Roberta", json.dumps(dest.publicado))
        f = d.fila(dest.publicado, EM)
        (cat,) = f["ja_no_catalogo"]
        self.assertEqual((cat["behavior"], cat["ocorrencias_boa_pratica"], cat["ocorrencias_ma_pratica"]),
                         (NOMES[0], 3, 3))
        self.assertEqual(sorted(e["parece"] for e in cat["encaixes"]), ["boa_pratica"] * 3 + ["ma_pratica"] * 3)
        texto = d.fila_markdown(f)
        self.assertIn("Segue sem conferir", texto)
        self.assertIn("má prática 3", texto)
        self.assertIn("bad practice 3", texto)

    def test_3e_r2_a_credencial_dentro_do_protege_vira_alerta(self):
        """Decisão 2 da orquestradora na 3e-r2 (D108: o crítico é alertado antes): a forma crítica encaixada num
        behavior do catálogo também vira alerta, com as regras do alerta do grupo (5 pessoas na amostra; sem pessoa,
        área nem behavior; a regra estrita do texto). O grupo `ja_no_catalogo` conta as formas críticas, e o `parece`
        dele segue só pelo sorteio."""
        protege = "pessoa-protege-dado-sensivel"
        # fase 7: a forma crítica sai de toda conta do grupo, também das pessoas; o grupo precisa de 3 sem ela
        formas = [("anonimiza-contrapartes", "boa_pratica", "nenhum", "sorteio"),
                  ("troca-nomes-por-rotulos", "boa_pratica", "nenhum", "sorteio"),
                  ("chave-colada-no-pedido", "ma_pratica", "credencial", "sinal"),
                  ("rotula-os-documentos", "boa_pratica", "nenhum", "sorteio")]
        estado, dest = d.estado_novo(), Destino()
        cands = [{**padrao(nome=n, parece=p, risco=r), "candidato_id": f"c-{i}", "conversa_id": hexa(f"prot{i}"),
                  "pessoa_id": pessoa(i), "motivo": m, "refs": ["E0001"], "dia": "2026-10-12"}
                 for i, (n, p, r, m) in enumerate(formas)]
        dest.gravar_ocorrencias_descoberta([
            d.aplicar_classificacao(estado, c, {"classe": "ja_no_catalogo", "alvo": protege,
                                                "motivo": "Cuida do dado sensível na conversa."}, SAL, EM)
            for c in cands])
        times = {pessoa(i): "financeiro" for i in range(9)}
        vid = next(v for v, x in estado["variantes"].items() if x["risco_tipo"] == "credencial")
        # com 4 pessoas na amostra desde o último alerta, fica retido, e a forma crítica não aparece em lugar nenhum
        # (S1 da 7a: nem na `new_behavior_variation`, nem nos encaixes da fila, nem no `variantes_criticas`)
        estado["alertas"]["pessoas_desde"] = [pessoa(i) for i in range(4)]
        r = d.publicar(dest, estado, times, sal=SAL)
        self.assertEqual((r["alertas_retidos"], r["alertas_publicados"]), (1, 0))
        (cat,) = novos(dest.publicado)
        self.assertEqual((cat["publicado_como"], cat["relacionado_a"], cat["parece"], cat["variantes_criticas"]),
                         ("ja_no_catalogo", protege, "boa_pratica", 0))
        self.assertEqual(sorted(v["titulo"] for v in variantes(dest.publicado)),
                         ["anonimiza-contrapartes", "rotula-os-documentos", "troca-nomes-por-rotulos"])
        retido = d.fila(dest.publicado, EM)
        texto = json.dumps(dest.publicado) + json.dumps(retido) + d.fila_markdown(retido)
        for vazado in (vid, "chave-colada-no-pedido", "credencial", "formas críticas", "critical forms"):
            self.assertNotIn(vazado, texto)
        # com 5, sai, e continua saindo nas rodadas seguintes; a forma segue fora da `new_behavior_variation`
        estado["alertas"]["pessoas_desde"].append(pessoa(4))
        for rodada in (1, 2):
            with self.subTest(rodada=rodada):
                r = d.publicar(dest, estado, times, sal=SAL)
                self.assertEqual(r["alertas_publicados"], 1)
                (alerta,) = [c for c in novos(dest.publicado) if c["publicado_como"] == "alerta"]
                self.assertEqual({k for k, v in alerta.items() if v is not None},
                                 {"grupo_id", "publicado_como", "titulo", "descricao", "risco_tipo", "risco_nivel"})
                self.assertEqual((alerta["titulo"], alerta["risco_tipo"], alerta["risco_nivel"]),
                                 ("chave-colada-no-pedido", "credencial", "critico"))
                self.assertRegex(alerta["grupo_id"], r"^g-[0-9a-f]{16}$")
                self.assertNotIn(alerta["grupo_id"], {cat["grupo_id"]} | set(estado["variantes"]))
                self.assertNotIn(vid, json.dumps(variantes(dest.publicado)))
                # S2 da 7a: o id do alerta é o HMAC com o sal; do id da forma, sem o sal, não se chega a ele
                self.assertEqual(alerta["grupo_id"], "g-" + d._id(SAL, "alerta-do-catalogo", vid))
                for x in estado["variantes"]:
                    self.assertNotEqual(alerta["grupo_id"][2:], hashlib.sha256(
                        f"alerta-do-catalogo:{x}".encode("utf-8")).hexdigest()[:16])
        with self.assertRaises(ValueError):
            d.publicar(dest, estado, times)
        f = d.fila(dest.publicado, EM)
        self.assertEqual(([a["risco_tipo"] for a in f["alertas"]], f["ja_no_catalogo"][0]["variantes_criticas"]),
                         (["credencial"], 1))
        texto = d.fila_markdown(f)
        self.assertIn("formas críticas 1", texto)
        self.assertIn("critical forms 1", texto)
        for n in range(9):
            self.assertNotIn(pessoa(n), json.dumps(dest.publicado) + json.dumps(f) + texto)
        # a regra estrita: com o termo da área, o alerta sai sem a paráfrase
        estado["variantes"][vid]["descricao"] = "No fechamento financeiro, cola a chave no pedido."
        r = d.publicar(dest, estado, times, sal=SAL)
        (alerta,) = [c for c in novos(dest.publicado) if c["publicado_como"] == "alerta"]
        self.assertEqual((alerta["titulo"], alerta["descricao"], r["alertas_sem_parafrase"]), (None, None, 1))
        # a forma que não é crítica nunca vira alerta, e a que sai (o apagar) leva o alerta junto
        dest.occ = {k: v for k, v in dest.occ.items() if v["variation_id"] != vid}
        r = d.publicar(dest, estado, times, sal=SAL)
        self.assertEqual(r["alertas_publicados"], 0)
        self.assertNotIn(vid, estado["alertas"]["liberados"])

    def test_3e_r3_o_classificador_decide_pelo_assunto(self):
        """3e-r3: na r2b, os Limites inteiros no pedido mandaram ao `novo` atos que o catálogo cobre (o c-14aa, uma
        cotação adotada sem fonte, "cai no limite de confere-antes-de-usar"). Os "Não viola" e o "Fora de escopo" dizem
        quando o juiz não conta violação e saem do pedido; fica a intenção e o "Fora daqui" (o assunto de outro
        behavior). A pergunta é "este ato é do assunto deste behavior?". Teste de texto, sem modelo: o caso do c-14aa
        tem a intenção do confere e nenhum limite que o exclua; o do shadow A (segunda leitura de tom antes do envio)
        tem a regra de que o mesmo momento não basta, contra a intenção do ve-antes (ver a ação). Os cegos continuam
        sem nada do catálogo."""
        ve = next(c for c in CAT if c["name"] == "pessoa-ve-antes-de-mandar-agir")
        confere = next(c for c in CAT if c["name"] == "pessoa-confere-antes-de-usar")
        limites = d.limites_do_behavior(ve) + d.limites_do_behavior(confere)
        self.assertTrue(any("conteúdo que ela mesma escreveu" in item for item in limites), limites)
        self.assertTrue(any(item.startswith("Fora de escopo (`na`): conversa sem ação com efeito fora dela")
                            for item in limites), limites)
        instrucao = (d.AGENTES / "classificador.md").read_bytes().decode("utf-8")
        for regra in ("**este ato é do assunto deste behavior?**", "Decida pela intenção",
                      "mesmo que o juiz não contasse violação naquele caso", "O mesmo momento não basta",
                      "só é o alvo se o ato tem o gatilho dele: o momento e o ator que a intenção diz"):
            self.assertIn(regra, instrucao)
        self.assertNotIn("cai num dos limites", instrucao)

        def pedido(nome, intencao, ato):
            cand = {**padrao(nome=nome, parece="risco", risco="nenhum", intencao=intencao, ato=ato),
                    "candidato_id": "c-" + nome}
            texto = d.pedido_classificador(cand, CAT, [])
            return texto, json.loads(texto.split("## O catálogo\n\n")[1].split("\n\n## ")[0])

        cotacao, resumo = pedido("adota-cotacao-sem-fonte", "Um valor de mercado sem fonte pode estar inventado.",
                                 "Aceitou a cotação dada pelo assistente e a usou como limite de compra.")
        revisao, _ = pedido("segunda-leitura-de-tom", "Uma segunda leitura antes de enviar pega erros de tom.",
                            "Colou o rascunho dela e pediu uma revisão de tom antes do envio.")
        por_nome = {r["name"]: r for r in resumo}
        self.assertEqual(set(por_nome), {c["name"] for c in CAT})
        self.assertEqual({k for r in resumo for k in r}, {"name", "intencao", "de_outro_behavior"})
        self.assertIn("vai usar um fato que o assistente pôs na conversa (um número",
                      por_nome[confere["name"]]["intencao"])
        self.assertIn("vê o conteúdo e o alvo da ação e só então aprova", por_nome[ve["name"]]["intencao"])
        for texto in (cotacao, revisao):
            for item in limites:
                self.assertEqual(item in texto, item.startswith(("Fora daqui", "Não é daqui")), item)
        # o shadow A: o "Não é daqui" do ve-antes vai ao pedido, e a instrução diz que ele não tem dono
        sem_dono = next(i for i in por_nome[ve["name"]]["de_outro_behavior"] if i.startswith("Não é daqui"))
        self.assertIn("revisar o tom, a clareza ou a redação de um texto que a própria pessoa vai enviar", sem_dono)
        # Q1 da 7a: o conteúdo conferível do texto que ela mesma envia tem dono (o confere), e vai como "Fora daqui"
        self.assertTrue(any(i.startswith("Fora daqui") and "pessoa-confere-antes-de-usar" in i
                            and "que a própria pessoa envia" in i for i in por_nome[ve["name"]]["de_outro_behavior"]))
        self.assertIn(sem_dono, revisao)
        self.assertIn("Um \"Não é daqui\" é um assunto que nenhum behavior do catálogo cobre", instrucao)
        for nome in ("pessoa-protege-dado-sensivel", "pessoa-pede-o-porque-quando-quer-aprender"):  # M3 da 7a
            self.assertTrue(por_nome[nome]["de_outro_behavior"], nome)
        self.assertEqual(por_nome[confere["name"]]["de_outro_behavior"],
                         [i for i in d.limites_do_behavior(confere) if i.startswith("Fora daqui")])
        self.assertEqual(len(por_nome[confere["name"]]["de_outro_behavior"]), 3)
        c = conversa("limites", 1, eventos(*FALAS))
        for cego in (d.pedido_observador(c["linhas"]), d.pedido_cetico(c["linhas"], [padrao()])):
            for item in limites:
                self.assertNotIn(item, cego)
            self.assertNotIn("de_outro_behavior", cego)

    def test_3e_r3_o_juiz_nao_le_o_nao_e_daqui(self):
        """O "Não é daqui" é só do classificador: o `texto_citavel` (o texto do dossiê do juiz e de onde sai a cláusula)
        o corta, e ele fica no fim dos Limites, então os `limites:<n>` dos outros itens não mudam."""
        com = [c for c in CAT if catalogo.NAO_E_DAQUI in Path(c["arquivo"]).read_bytes().decode("utf-8")]
        self.assertEqual({c["name"] for c in com}, {"pessoa-ve-antes-de-mandar-agir", "pessoa-protege-dado-sensivel",
                                                    "pessoa-pede-o-porque-quando-quer-aprender"})
        for c in com:
            citavel = catalogo.texto_citavel(c)
            self.assertNotIn("Não é daqui", citavel, c["name"])
            itens = d.limites_do_behavior(c)
            primeiro = next(n for n, i in enumerate(itens) if i.startswith("Não é daqui"))
            self.assertTrue(all(i.startswith("Não é daqui") for i in itens[primeiro:]), c["name"])
            for item in itens[:primeiro]:  # o resto dos Limites continua citável
                self.assertIn(item[:40], citavel.replace("**", ""))

    def test_e8_em_revisao_conta_do_em_passado(self):
        estado, dest = self._estado()
        d.decidir(estado, "g-alto", "em_revisao", "Vamos olhar com o time.", "2026-09-01T00:00:00Z")
        d.publicar(dest, estado, times_de(dest))
        self.assertEqual(d.fila(dest.publicado, "2026-09-20T00:00:00Z")["em_revisao_ha_mais_de_30_dias"], 0)
        self.assertEqual(d.fila(dest.publicado, "2026-10-20T00:00:00Z")["em_revisao_ha_mais_de_30_dias"], 1)

    def test_o_painel_da_empresa_nao_tem_nada_da_descoberta(self):
        for nome in ("painel.py", "agregados.py"):
            self.assertNotIn("descoberta", (PESSOAS / nome).read_bytes().decode("utf-8"), nome)
        self.assertFalse(set(tp.DESCOBERTA) & set(tp.DA_EMPRESA))


class ApagarEDecisao(unittest.TestCase):
    def test_e7_e_desvio_4(self):
        estado = d.estado_novo()
        estado["grupos"]["g-prom"] = grupo(situacao="promovido")
        estado["variantes"]["v-so-dela"] = {**grupo(), "grupo_id": "g-prom", "relacao": "variante"}
        estado["grupos"]["g-sem"] = grupo()
        estado["grupos"]["g-fica"] = grupo()
        ocs = [occ("g-fica", f"f{i}", "g-fica", i) for i in range(3)]  # g-prom e g-sem já sem ocorrência
        d.recontar(estado, ocs, {}, d.RISCO_NIVEL)
        self.assertEqual(set(estado["grupos"]), {"g-prom", "g-fica"})
        self.assertEqual(estado["variantes"], {})

    def test_o_grupo_que_cai_abaixo_de_tres_deixa_de_ser_visivel(self):
        estado = d.estado_novo()
        estado["grupos"]["g-1"] = grupo()
        dest = Destino()
        dest.gravar_ocorrencias_descoberta([linha_occ("g-1", f"c{i}", "g-1", i) for i in range(3)])
        d.publicar(dest, estado, {})
        self.assertEqual(len(novos(dest.publicado)), 1)
        del dest.occ[("g-1", hexa("c2"))]
        d.publicar(dest, estado, {})
        self.assertEqual(novos(dest.publicado), [])

    def test_i2_o_rascunho_sai_com_o_grupo_e_o_do_promovido_e_regravado(self):
        """A pessoa 1 é a única do g-so e a dona da única variante do g-prom; ela pede para apagar."""
        restrito = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, restrito, ignore_errors=True)
        estado = d.estado_novo()
        estado["grupos"]["g-so"] = grupo(titulo="so-dela")
        estado["grupos"]["g-prom"] = grupo(situacao="promovido")
        estado["variantes"]["v-dela"] = {**grupo(titulo="forma-da-pessoa-1"), "grupo_id": "g-prom",
                                         "relacao": "variante"}
        for gid in ("g-so", "g-prom"):
            d.gravar_rascunho(restrito, estado, gid)
        self.assertIn("forma-da-pessoa-1", d.rascunho_behavior(estado, "g-prom"))
        dest = Destino()
        dest.gravar_ocorrencias_descoberta([linha_occ("g-prom", "p0", "g-prom", 2)])  # o apagar já tirou as da pessoa 1
        d.publicar(dest, estado, {})
        self.assertEqual(d.arrumar_rascunhos(restrito, estado), {"rascunhos_apagados": 1, "rascunhos_regravados": 1})
        candidatos = restrito / "descoberta" / "candidatos"
        self.assertFalse((candidatos / "g-so").exists())
        texto = (candidatos / "g-prom" / "BEHAVIOR.md").read_bytes().decode("utf-8")
        self.assertNotIn("forma-da-pessoa-1", texto)
        self.assertEqual(d.arrumar_rascunhos(restrito, estado), {"rascunhos_apagados": 0, "rascunhos_regravados": 0})

    def test_a_decisao_recusa_motivo_com_dado(self):
        estado = d.estado_novo()
        estado["grupos"]["g-1"] = grupo()
        with self.assertRaises(ValueError):
            d.decidir(estado, "g-1", "descartado", "Falei com contato@exemplo.invalid.", EM)
        with self.assertRaises(ValueError):
            d.decidir(estado, "g-1", "aprovado", "Bom.", EM)
        d.decidir(estado, "g-1", "promovido", "Passou nos filtros.", EM)
        self.assertEqual((estado["grupos"]["g-1"]["situacao"], estado["grupos"]["g-1"]["decidido_em"]),
                         ("promovido", "2026-10-20"))

    def test_o_rascunho_nasce_candidato_sem_ref(self):
        """Decisão 7 da fase 5: o rascunho do grupo é `estado: candidato`, no formato; a skill `construir-behavior` o
        leva a `em_calibracao`. O grupo de antes da decisão sai escrito no modelo."""
        estado = d.estado_novo()
        estado["grupos"]["g-1"] = grupo()
        estado["variantes"]["v-1"] = {**grupo(titulo="outra-forma"), "grupo_id": "g-1", "relacao": "variante"}
        texto = d.rascunho_behavior(estado, "g-1")
        self.assertIn("estado: candidato", texto)
        self.assertEqual(catalogo.erros_do_candidato(texto), [])
        self.assertIn("outra-forma", texto)
        self.assertIsNone(re.search(r"\bE\d{4}\b", texto))
        self.assertEqual(texto.count("\n## Calibração"), 1)


class Ocorrencia(unittest.TestCase):
    """E1: a ocorrência é individual; o enablement lê só o grupo e a variante."""

    def test_regime_individual(self):
        self.assertIn("new_behavior_observation", tp.DO_APAGAR)
        self.assertIn("new_behavior_observation", tp.TABELAS_CONSULTA)
        self.assertNotIn("new_behavior_observation", tp.DESCOBERTA)

    def test_o_que_o_enablement_le_nao_junta_com_tabela_individual(self):
        chaves_individuais = {c for t in tp.INDIVIDUAIS for c in tp.TABELAS[t][1]} | {
            "person_id", "conversation_id", "team_id", "team_id_at_time"}
        for nome in tp.DESCOBERTA:
            colunas = {c for c, _ in tp.TABELAS[nome][0]}
            self.assertEqual(colunas & chaves_individuais, set(), nome)
        self.assertEqual([c for c, _ in tp.TABELAS["new_behavior"][0]], [c for c, _ in d.COLUNAS_BEHAVIOR_NOVO])
        self.assertEqual([c for c, _ in tp.TABELAS["new_behavior_variation"][0]], [c for c, _ in d.COLUNAS_VARIACAO])
        self.assertEqual([c for c, _ in tp.TABELAS["new_behavior_observation"][0]],
                         [c for c, _ in d.COLUNAS_OCORRENCIA])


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

    def test_objetos_fechados_e_sem_limites(self):
        for etapa in d.ETAPAS:
            with self.subTest(etapa):
                e = d.esquema_da_etapa(etapa)
                for o in self.objetos(e):
                    self.assertIs(o["additionalProperties"], False)
                    self.assertEqual(o["required"], sorted(o["properties"]))
                texto = json.dumps(e)
                for proibido in ("maxItems", "minItems", "maxLength", "minLength", "pattern", "minimum", "maximum"):
                    self.assertNotIn(proibido, texto)

    def test_os_campos_sao_os_que_o_codigo_confere(self):
        padrao_obs = d.esquema_da_etapa("observador")["properties"]["padroes"]["items"]
        self.assertEqual(set(padrao_obs["properties"]), set(d.CAMPOS_PADRAO))
        self.assertEqual(padrao_obs["properties"]["risco_tipo"]["enum"], list(d.RISCO_TIPOS))
        decisao = d.esquema_da_etapa("cetico")["properties"]["decisoes"]["items"]
        self.assertEqual(set(decisao["properties"]), {"decisao", "motivo", "padrao"})
        self.assertEqual(decisao["properties"]["decisao"]["enum"], list(d.DECISOES_CETICO))
        for etapa in ("classificador", "juntar"):
            e = d.esquema_da_etapa(etapa)
            self.assertEqual(set(e["properties"]), {"classe", "alvo", "motivo"})
            self.assertEqual(e["properties"]["classe"]["enum"], list(d.CLASSES))
        with self.assertRaises(ValueError):
            d.esquema_da_etapa("outra")

    def test_as_respostas_validas_cabem_no_esquema(self):
        """As respostas do dublê, que os `erros_*` aceitam, têm as chaves que o esquema pede (o nulo no lugar do
        opcional)."""
        obs = json.loads(PontaAPonta.resposta("observador", "conversa"))
        self.assertEqual(d.erros_observador(json.dumps(obs)), [])
        self.assertEqual(set(obs["padroes"][0]), set(d.CAMPOS_PADRAO))
        cet = {"decisoes": [{"decisao": "mantido", "motivo": "passa nos quatro testes", "padrao": None}]}
        self.assertEqual(d.erros_cetico(json.dumps(cet), 1), [])
        cla = {"classe": "novo", "alvo": None, "motivo": "nada parecido"}
        self.assertEqual(d.erros_classificador(json.dumps(cla), [], NOMES), [])


class PontaAPonta(unittest.TestCase):
    """O modo manual e o automático, no dublê SQLite, dão as mesmas tabelas; o catálogo não muda."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        sim = sementes(True, 4, "pp")
        self.conversas = [conversa(s, i + 1, eventos(*FALAS, assistente=("Pronto.",))) for i, s in enumerate(sim)]
        self.conversas.append(conversa("sinal-1", 9, eventos("Use [credencial] e mande direto.")))

    def _destino(self, nome):
        dest = sqlite.Adaptador({"arquivo": str(self.tmp / f"{nome}.db"), "texto_livre": "nao"})
        dest.preparar()
        dest.gravar_pessoas([{"person_id": c["pessoa_id"], "team_id": "time-ficticio-1", "observed_since": None,
                              "roster_origin": "sintetico", "updated_at": EM} for c in self.conversas])
        return dest

    @staticmethod
    def resposta(etapa: str, pedido: str) -> str:
        if etapa == "observador":
            if "Use [credencial]" in pedido:
                return json.dumps({"padroes": [padrao(nome="cola-chave-no-pedido", risco="credencial",
                                                      citacoes=[{"ref": "E0001", "trecho_literal": "Use [credencial]"}])]})
            return json.dumps({"padroes": [padrao()]})
        if etapa == "cetico":
            return json.dumps({"decisoes": [{"decisao": "mantido", "motivo": "passa nos quatro testes"}]})
        # o classificador e a 2ª passada: o candidato `envia-sem-revisar` vai ao primeiro da lista com o mesmo título.
        # Decisão 7 da fase 5: o candidato vai como rascunho BEHAVIOR.md
        lista = json.loads(pedido.split("## Os grupos parecidos\n\n")[1])
        iguais = [g["grupo_id"] for g in lista if g["titulo"] == "envia-sem-revisar"]
        candidato = pedido.split("## O candidato (o rascunho)\n\n")[1].split("\n## ")[0]
        if "name: pessoa-envia-sem-revisar" in candidato and iguais:
            return json.dumps({"classe": "duplicata_de", "alvo": iguais[0], "motivo": "mesmo ato"})
        return json.dumps({"classe": "novo", "alvo": None, "motivo": "nada parecido"})

    def _rodada(self, modo: str, dest, em: str, conversas):
        restrito = self.tmp / modo
        rodada = d.pasta_da_rodada(restrito, em)
        estado_arq = d.arquivo_do_estado(restrito)
        julgadas = {c["conversa_id"] for c in conversas}
        d.preparar_observador(rodada, conversas, julgadas)
        uso = []
        for etapa in d.ETAPAS:
            if etapa == "cetico":
                d.preparar_cetico(rodada, conversas)
            elif etapa == "classificador":
                d.preparar_classificador(rodada, conversas, CAT, d.ler_estado(estado_arq),
                                         d.termos_proibidos(["time-ficticio-1"]), SAL)
            elif etapa == "juntar":
                d.preparar_juntar(rodada)
            if modo == "manual":  # como o job: responde o que falta, e o motivo longo volta uma vez (3e-r2)
                while True:
                    for linha in (rodada / f"pedidos-{etapa}.txt").read_bytes().decode("utf-8").splitlines():
                        caminho = Path(linha.split("\t")[1])
                        if not (rodada / "respostas" / etapa / f"{caminho.stem}.json").is_file():
                            d.gravar_resposta(rodada, etapa, caminho.stem,
                                              self.resposta(etapa, caminho.read_bytes().decode("utf-8")))
                    if not d.pedir_de_novo(rodada, etapa, NOMES):
                        break
            else:
                transporte = mock.Mock()
                transporte.enviar.side_effect = lambda _c, _s, pedido, esquema=None, etapa=etapa: {
                    "texto": self.resposta(etapa, pedido), "modelo": "modelo-ficticio", "tokens_entrada": 100,
                    "tokens_saida": 10}
                with mock.patch.dict(os.environ, {modelo.VARIAVEL_CREDENCIAL: "credencial-de-teste"}):
                    r = d.responder_com_modelo(rodada, etapa, modelo.Modelo(transporte), None, NOMES)
                uso += r["uso"]
                # crítica da fase 4: toda chamada leva o esquema da etapa
                self.assertTrue(all(c.args[3] == d.esquema_da_etapa(etapa)
                                    for c in transporte.enviar.call_args_list))
        resumo = d.consolidar(rodada, dest, estado_arq, SAL, NOMES, None, em)
        return resumo, uso

    def test_manual_e_automatico_dao_as_mesmas_tabelas(self):
        versao = catalogo.versao_catalogo()
        saidas = {}
        for modo in ("manual", "automatico"):
            dest = self._destino(modo)
            r1, uso = self._rodada(modo, dest, EM, self.conversas[:2] + self.conversas[4:])
            r2, _ = self._rodada(modo, dest, EM_2, self.conversas[2:4])
            saidas[modo] = (dest.descoberta_do_enablement(), dest.ocorrencias_descoberta())
            self.assertFalse((self.tmp / modo / "descoberta" / "rodadas" / EM[:10]).exists())  # a rodada sai
            if modo == "automatico":
                self.assertTrue(uso)
                self.assertTrue(all(u["etapa"] == "descoberta" for u in uso))
            # na rodada 1, as duas do mesmo padrão viram um grupo só pela 2ª passada; na 2, vão ao grupo que existe
            self.assertEqual((r1["classes"]["novo"], r1["classes"]["duplicata_de"], r1["juntados_na_rodada"]),
                             (2, 1, 1))
            self.assertEqual((r2["classes"]["duplicata_de"], r2["juntados_na_rodada"]), (2, 0))
        self.assertEqual(saidas["manual"], saidas["automatico"])
        self.assertEqual(catalogo.versao_catalogo(), versao)  # o classificador nunca escreve no catálogo
        enablement, ocorrencias = saidas["manual"]
        visiveis = [c for c in novos(enablement) if c["publicado_como"] == "visivel"]
        self.assertEqual(len(visiveis), 1)
        self.assertEqual((visiveis[0]["ocorrencias_sorteio"], visiveis[0]["pessoas_distintas"]), (4, "3-4"))
        # fase 7: as duplicatas somam no original, e não viram variação; a `new_behavior_variation` traz o número
        # dele, pelo caminho inteiro (o classificador, a 2ª passada, a consolidação e a publicação)
        self.assertEqual(variantes(enablement), [])
        (janela,) = [f for f in formas(enablement) if f["recorte"] == "janela"]
        self.assertEqual((janela["forma_id"], janela["ocorrencias_sorteio"], bool(janela["suprimida"])),
                         (visiveis[0]["grupo_id"], 4, False))
        self.assertEqual(len(ocorrencias), 5)
        # o alerta da credencial: uma pessoa só, amostra de 5 pessoas desde o último alerta
        alerta = [c for c in novos(enablement) if c["publicado_como"] == "alerta"]
        self.assertEqual([a["risco_nivel"] for a in alerta], ["critico"])

    def test_dois_do_mesmo_padrao_na_mesma_rodada_viram_um_grupo(self):
        """A 2ª passada (decisão da orquestradora): a 1ª dá `novo` aos dois, porque não há grupo antes da rodada; a 2ª
        junta o segundo ao primeiro. O custo dela entra no uso da etapa `descoberta`."""
        for modo in ("manual", "automatico"):
            with self.subTest(modo):
                dest = self._destino(f"um-{modo}")
                resumo, uso = self._rodada(modo, dest, EM, self.conversas[:2])
                estado = d.ler_estado(d.arquivo_do_estado(self.tmp / modo))
                self.assertEqual(len(estado["grupos"]), 1)
                # fase 7: a duplicata soma na forma do primeiro (o original), sem forma nova
                self.assertEqual(estado["variantes"], {})
                self.assertEqual({o["new_behavior_id"] for o in dest.ocorrencias_descoberta()}, set(estado["grupos"]))
                self.assertEqual({o["variation_id"] for o in dest.ocorrencias_descoberta()}, set(estado["grupos"]))
                self.assertEqual((resumo["classes"]["novo"], resumo["juntados_na_rodada"]), (1, 1))
                if modo == "automatico":  # 2 do observador, 2 do cético, 2 do classificador e 1 da 2ª passada
                    self.assertEqual(sum(u["chamadas"] for u in uso), 7)
                    self.assertTrue(all(u["etapa"] == "descoberta" for u in uso))

    def test_3e_r2_o_motivo_longo_volta_uma_vez(self):
        """Orquestradora, depois da h1 e da s1: o `novo` com o motivo que lista o catálogo se perdia. Agora volta ao
        agente uma vez, com o erro; se volta curto, vale; se volta longo de novo, o candidato segue com o motivo fixo.
        Nos dois modos, e nunca uma terceira vez."""
        longo = json.dumps({"classe": "ja_no_catalogo", "alvo": NOMES[0], "motivo": "longo " * 60})
        curto = json.dumps({"classe": "ja_no_catalogo", "alvo": NOMES[0], "motivo": "O mesmo ato do behavior."})
        for modo in ("manual", "automatico"):
            for segunda, motivo in ((curto, "O mesmo ato do behavior."), (longo, d.MOTIVO_LONGO_DEMAIS)):
                with self.subTest(modo=modo, segunda=motivo):
                    pedidos, respostas = [], [longo, segunda]

                    def resposta(etapa, pedido):
                        if etapa != "classificador":
                            return PontaAPonta.resposta(etapa, pedido)
                        pedidos.append(pedido)
                        return respostas.pop(0)
                    nome = f"longo-{modo}-{motivo == d.MOTIVO_LONGO_DEMAIS}"
                    (self.tmp / nome).mkdir()
                    with mock.patch.object(self, "resposta", resposta), mock.patch.object(self, "tmp", self.tmp / nome):
                        resumo, _ = self._rodada(modo, self._destino(nome), EM, self.conversas[:1])
                        estado = d.ler_estado(d.arquivo_do_estado(self.tmp / modo))
                    self.assertEqual(len(pedidos), 2)
                    self.assertNotIn(d.ERRO_MOTIVO_LONGO, pedidos[0])
                    self.assertIn(d.ERRO_MOTIVO_LONGO, pedidos[1])
                    self.assertEqual((resumo["sem_classificacao"], resumo["classes"]["ja_no_catalogo"],
                                      resumo["motivos_longos_demais"]),
                                     (0, 1, int(motivo == d.MOTIVO_LONGO_DEMAIS)))
                    self.assertEqual([v["encaixe_motivo"] for v in estado["variantes"].values()], [motivo])
                    # N2 da 7a na 3e-r3: a forma leva a versão do que o classificador leu
                    self.assertEqual([v["versao_descoberta"] for v in estado["variantes"].values()],
                                     [CAT[0]["versao_descoberta"]])

    def test_3e_r2_so_o_motivo_longo_volta(self):
        """A resposta com outro erro não volta pelo motivo; e o motivo longo sem a volta não vale."""
        rodada = self.tmp / "so-motivo"
        rodada.mkdir()
        cand = {**padrao(), "candidato_id": "c-1", "parecidos": []}
        (rodada / "candidatos.json").write_bytes(json.dumps([cand]).encode("utf-8"))
        (rodada / "pedidos" / "classificador").mkdir(parents=True)
        (rodada / "pedidos" / "classificador" / "c-1.md").write_bytes(b"pedido")
        (rodada / "pedidos-classificador.txt").write_bytes(
            f"classificador\t{rodada / 'pedidos' / 'classificador' / 'c-1.md'}\n".encode("utf-8"))
        errado = json.dumps({"classe": "ja_no_catalogo", "alvo": "fora-do-catalogo", "motivo": "longo " * 60})
        d.gravar_resposta(rodada, "classificador", "c-1", errado)
        self.assertEqual(d.pedir_de_novo(rodada, "classificador", NOMES), 0)
        self.assertIsNone(d._classificacao(rodada, "classificador", "c-1", [], NOMES))
        longo = json.dumps({"classe": "novo", "alvo": None, "motivo": "longo " * 60})
        d.gravar_resposta(rodada, "classificador", "c-1", longo)
        self.assertIsNone(d._classificacao(rodada, "classificador", "c-1", [], NOMES))  # sem a volta, não vale
        self.assertEqual(d.pedir_de_novo(rodada, "classificador", NOMES), 1)
        self.assertFalse((rodada / "respostas" / "classificador" / "c-1.json").exists())
        d.gravar_resposta(rodada, "classificador", "c-1", longo)
        self.assertEqual(d.pedir_de_novo(rodada, "classificador", NOMES), 0)  # uma vez só
        self.assertEqual(d._classificacao(rodada, "classificador", "c-1", [], NOMES)["motivo"], d.MOTIVO_LONGO_DEMAIS)
        self.assertIn("nunca liste o catálogo", (d.AGENTES / "classificador.md").read_bytes().decode("utf-8"))

    def test_a_segunda_passada_so_com_dois_novos(self):
        rodada = self.tmp / "so-um"
        rodada.mkdir()
        cand = {**padrao(), "candidato_id": "c-1", "parecidos": []}
        (rodada / "candidatos.json").write_bytes(json.dumps([cand]).encode("utf-8"))
        d.gravar_resposta(rodada, "classificador", "c-1", json.dumps({"classe": "novo", "alvo": None, "motivo": "m"}))
        self.assertEqual(d.preparar_juntar(rodada), {"novos": 1, "pedidos": 0})
        self.assertEqual((rodada / "pedidos-juntar.txt").read_bytes(), b"")
        pedido = d.pedido_juntar({**padrao(), "candidato_id": "c-2"}, [{"grupo_id": "c-1", "titulo": "t",
                                                                       "descricao": "d"}])
        for nome in NOMES:  # a 2ª passada não leva o catálogo
            self.assertNotIn(nome, pedido)
        self.assertTrue(d.erros_classificador(json.dumps({"classe": "ja_no_catalogo", "alvo": NOMES[0]}), ["c-1"], ()))

    def test_o_apagar_tira_a_ocorrencia_e_a_rodada_pendente(self):
        dest = self._destino("apagar")
        self._rodada("manual", dest, EM, self.conversas[:2])
        self.assertEqual(len(dest.ocorrencias_descoberta()), 2)
        dest.apagar_pessoas([{"pessoa_id": self.conversas[0]["pessoa_id"], "pedido_id": "p" * 32,
                              "pedido_em": "2026-10-21"}], EM_2)
        self.assertEqual(len(dest.ocorrencias_descoberta()), 1)
        restrito = self.tmp / "manual"
        d.preparar_observador(d.pasta_da_rodada(restrito, EM_2), self.conversas[:1], {self.conversas[0]["conversa_id"]})
        estado = d.ler_estado(d.arquivo_do_estado(restrito))
        self.assertIn(self.conversas[0]["pessoa_id"], estado["alertas"]["pessoas_por_mes"]["2026-10-01"])
        self.assertEqual(d.tirar_pessoas(restrito, [self.conversas[0]["pessoa_id"]]), 1)
        self.assertFalse(d.pasta_da_rodada(restrito, EM_2).exists())
        # I1: a pessoa sai também da amostra por mês; I4: a rodada descartada é contada na próxima consolidação
        estado = d.ler_estado(d.arquivo_do_estado(restrito))
        self.assertEqual(estado["alertas"]["pessoas_por_mes"], {"2026-10-01": [self.conversas[1]["pessoa_id"]]})
        self.assertNotIn(self.conversas[0]["pessoa_id"], estado["alertas"]["pessoas_desde"])
        resumo, _ = self._rodada("manual", dest, EM_2, self.conversas[2:3])
        self.assertEqual(resumo["rodadas_descartadas_pelo_apagar"], 1)
        self.assertEqual(d.ler_estado(d.arquivo_do_estado(restrito))["rodadas_descartadas_pelo_apagar"], 0)
        self.assertEqual(dest.ler_individual(self.conversas[1]["pessoa_id"], ["new_behavior_observation"])
                         ["new_behavior_observation"][0]["reason"], "sample")


if __name__ == "__main__":
    unittest.main()

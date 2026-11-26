"""D122 e a junção de 2026-11-25: a `new_behavior_variation`, a descrição e a contagem de cada variação de um behavior
novo, por mês e na janela, com a supressão na escrita, e os meses fechados congelados. Só dados inventados; nada de
rede nem de relógio. A álgebra lê as linhas nos nomes de dentro (`descoberta.from_table`).

O que se prova, com k = 3 e k = 5:
- **nenhuma combinação recupera a célula escondida:** com as linhas publicadas e o que a `new_behavior` já publica (o
  total do behavior novo e as ocorrências boas e arriscadas, que somam as variações de cada lado), nenhuma célula
  escondida fica determinada, a não ser a que a `new_behavior` sozinha já determinava. A conta é de álgebra linear
  exata (frações): a célula x está determinada quando o vetor dela está no espaço das equações conhecidas. Vale nos
  casos adversos à mão (uma forma escondida só, duas, um mês escondido só, a forma crítica) e em casos sorteados por
  semente fixa;
- o grupo escondido (abaixo de 3 pessoas, o alerta) não tem linha, e a forma crítica não aparece;
- o apagar a pedido tira a forma da conta, na republicação;
- o `k` da configuração só endurece, e a tabela não tem pessoa, área, time nem `ref`."""

from __future__ import annotations

import hashlib
import json
import random
import shutil
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "plataforma" / "pessoas"
sys.path.insert(0, str(PESSOAS))

import descoberta as d  # noqa: E402
import tabelas_pessoas as tp  # noqa: E402
from adaptadores import sqlite  # noqa: E402

EM = "2026-10-20T03:00:00Z"
MESES = ("2026-07-01", "2026-08-01", "2026-09-01", "2026-10-01")
KS = (3, 5)


def hexa(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def pessoa(n: int) -> str:
    return hexa(f"pessoa-ficticia-d122-{n}")


class Destino:
    """Um destino em memória, só com o que a descoberta usa."""

    def __init__(self, pessoas=()):
        self.occ, self.publicado = {}, None
        self.pessoas = [{"person_id": p, "team_id": None} for p in pessoas]

    def gravar_ocorrencias_descoberta(self, linhas):
        for l in linhas:
            self.occ[(l["variation_id"], l["conversation_id"])] = dict(l)

    def ocorrencias_descoberta(self):
        return [self.occ[k] for k in sorted(self.occ)]

    def publicar_descoberta(self, dados):
        self.publicado = json.loads(json.dumps(dados))

    def individuais(self):
        return {"person": self.pessoas}

    def descoberta_do_enablement(self):
        return json.loads(json.dumps(self.publicado or {"new_behavior": [], "new_behavior_variation": []}))


SAL = b"sal-de-teste-d122"
BEHAVIOR = "pessoa-protege-dado-sensivel"


def candidato(n: int, rotulo: str, parece: str, risco: str, mes: str, quem: int, motivo: str) -> dict:
    """O candidato de uma conversa, como o `close_debate` o entrega (a paráfrase, o lado, o risco), sem texto real."""
    return {"candidate_id": "c-" + hexa(f"cand-{n}")[:16], "conversation_id": hexa(f"conversa-{n}"),
            "person_id": pessoa(quem), "day": mes[:8] + "12", "reason": motivo, "event_refs": ["E0001"],
            "name": f"forma-{rotulo}", "intent": f"Uma forma inventada {rotulo}.", "side": parece,
            "risk_type": risco, "trigger": "g", "action": "a", "situation": "s", "mode": "F. Prova: p."}


class Cenario:
    """Um grupo (`novo` ou `ja_no_catalogo`) com as formas e as ocorrências de cada uma, montado pelo **caminho real**
    (fase 7): cada conversa vira um candidato e passa pelo `apply_classification`, com a resposta que o classificador
    daria. No grupo novo, a primeira conversa da primeira forma é `novo` (o original); a primeira de cada outra forma é
    `variante_de` o grupo; no catálogo, a primeira de cada forma é `ja_no_catalogo`. As seguintes de cada forma são
    `duplicata_de` a forma em que a primeira caiu, e somam ali. `formas` é uma lista de (rótulo, parece, risco,
    [(mês, pessoa, motivo)]); `ids` leva o rótulo ao id que o código deu à forma."""

    def __init__(self, rotulo_do_grupo: str, formas, catalogo: bool = False):
        self.estado, self.dest = d.new_state(), Destino()
        self.ids, self.gid = {}, None
        self.parece, self.verdade = {}, {}  # forma → parece; (forma, recorte, mes) → conversas do sorteio
        self.criticas = set()  # as formas críticas do catálogo, que saem de toda conta do grupo
        self.quem = {}  # (forma, recorte, mes) → as pessoas do sorteio
        n = 0
        for i, (rotulo, parece, risco, occs) in enumerate(formas):
            for mes, quem, motivo in occs:
                n += 1
                cand = candidato(n, rotulo, parece, risco, mes, quem, motivo)
                if rotulo in self.ids:
                    resposta = {"class": "duplicata_de", "target": self.ids[rotulo]}
                elif catalogo:
                    resposta = {"class": "ja_no_catalogo", "target": BEHAVIOR}
                elif self.gid is None:
                    resposta = {"class": "novo", "target": None}
                else:
                    resposta = {"class": "variante_de", "target": self.gid}
                linha = d.apply_classification(self.estado, cand, {**resposta, "reason": "O mesmo ato."}, SAL, EM)
                fid = self.ids.setdefault(rotulo, linha["variation_id"])
                assert linha["variation_id"] == fid, "a duplicata tem de somar na forma que ela duplica"
                self.gid = self.gid or linha["new_behavior_id"]
                self.parece[fid] = parece
                if catalogo and d.RISK_LEVEL[risco] == "critico":
                    self.criticas.add(fid)
                self.dest.gravar_ocorrencias_descoberta([linha])
                if motivo == "sorteio":
                    for chave in ((fid, "janela", None), (fid, "mes", mes)):
                        self.verdade[chave] = self.verdade.get(chave, 0) + 1
                        self.quem.setdefault(chave, set()).add(quem)
                for chave in ((fid, "janela", None), (fid, "mes", mes)):
                    self.verdade.setdefault(chave, 0)

    def publicar(self, k: int, hoje: str | None = None, congela_dias: int | None = None) -> dict:
        pessoas_time = {pessoa(i): None for i in range(300)}  # o cadastro inventado (a amostra do alerta conta por ele)
        return d.publish(self.dest, self.estado, pessoas_time, {"k_variations": k}, salt=SAL, today=hoje,
                          freeze_days=congela_dias)

    def tabela(self) -> list[dict]:
        """As linhas da `new_behavior_variation` como a tabela as tem (em inglês)."""
        return self.dest.publicado["new_behavior_variation"]

    def linhas(self) -> list[dict]:
        """As mesmas linhas nos nomes de dentro (`from_table`), para a álgebra."""
        return [d.from_table(l, d.VARIATION_COLUMNS) for l in self.tabela()]

    def grupo(self) -> dict | None:
        return next((d.from_table(c, d.NEW_BEHAVIOR_COLUMNS) for c in self.dest.publicado["new_behavior"]
                     if c["new_behavior_id"] == self.gid), None)


# ------------------------------------------------------------------------------------------------ a álgebra exata

def _posto(linhas: list[list[Fraction]]) -> int:
    m = [list(l) for l in linhas]
    posto, colunas = 0, len(m[0]) if m else 0
    for c in range(colunas):
        piv = next((i for i in range(posto, len(m)) if m[i][c] != 0), None)
        if piv is None:
            continue
        m[posto], m[piv] = m[piv], m[posto]
        for i in range(len(m)):
            if i != posto and m[i][c] != 0:
                f = m[i][c] / m[posto][c]
                m[i] = [a - f * b for a, b in zip(m[i], m[posto])]
        posto += 1
    return posto


def determinadas(variaveis: list, equacoes: list[dict]) -> set:
    """As variáveis cujo valor as equações (cada uma, {variável: coeficiente}) fixam."""
    idx = {v: i for i, v in enumerate(variaveis)}
    base = [[Fraction(e.get(v, 0)) for v in variaveis] for e in equacoes]
    p = _posto(base) if base else 0
    saida = set()
    for v in variaveis:
        unit = [Fraction(0)] * len(variaveis)
        unit[idx[v]] = Fraction(1)
        if _posto(base + [unit]) == p:
            saida.add(v)
    return saida


def reabertas(c: Cenario, k: int | None = None) -> tuple[set, set]:
    """(as células escondidas que as linhas publicadas fixam além do que o total do grupo sozinho já fixava, as
    escondidas). Quem ataca sabe tudo que está publicado e o lado (`parece`) de cada forma. As incógnitas são a janela
    de cada forma e cada mês que tem linha: o mês sem linha (a forma com a janela escondida não tem nenhum) não entra
    na conta de ninguém. A forma crítica do catálogo saiu de toda conta do grupo (fase 7): não entra.

    Fase 7 (o vazamento anterior à D122): as ocorrências boas e más do grupo entram como equações só quando publicadas,
    e o que elas fixam conta como reaberto. A exceção é só o total do grupo (`ocorrencias_sorteio`), que a D108
    publica pelo k do grupo: com uma forma só, a janela dela é o total. Com `k`, só conta como reaberta a célula que
    protege alguém: de 1 a k-1 pessoas do sorteio (a escondida só para fazer par, com k pessoas ou mais, e a de
    ninguém, com zero, não apontam pessoa)."""
    pub = {(l["variation_id"], l["slice"], None if l["slice"] == "janela" else l["month"]): l for l in c.linhas()}
    variaveis = sorted((x for x in c.verdade if x[0] not in c.criticas and (x[1] == "janela" or x in pub)),
                       key=lambda x: (x[0], x[1], x[2] or ""))
    escondidas = {v for v in variaveis if v not in pub or pub[v]["suppressed"]}
    janelas = [v for v in variaveis if v[1] == "janela"]
    g = c.grupo()
    total, do_grupo = [], []
    if g is not None and g["sampled_occurrences"] is not None:
        total.append({v: 1 for v in janelas})  # sem conversa com duas formas: a soma é o grupo
        for lado, coluna in (("boa_pratica", "good_occurrences"), ("ma_pratica", "risky_occurrences")):
            if g[coluna] is not None:
                do_grupo.append({v: 1 for v in janelas if c.parece[v[0]] == lado})
    antes = determinadas(variaveis, total)
    linhas = total + do_grupo
    for v in janelas:  # os meses de cada forma publicada somam a janela dela (todos têm linha quando ela tem número)
        if v in pub and any(m[0] == v[0] and m[1] == "mes" for m in variaveis):
            if pub[v]["suppressed"]:
                raise AssertionError(f"a forma {v[0]} tem a janela escondida e linha por mês")
            eq = {m: 1 for m in variaveis if m[0] == v[0] and m[1] == "mes"}
            eq[v] = -1
            linhas.append(eq)
    linhas += [{v: 1} for v in variaveis if v not in escondidas]
    depois = determinadas(variaveis, linhas)
    reab = {v for v in escondidas & depois if v not in antes}
    if k is not None:
        reab = {v for v in reab if 0 < len(c.quem.get(v, ())) < k}
    return reab, escondidas


# ------------------------------------------------------------------------------------------------ os casos adversos

G = "g-" + "1" * 16


def v(n: int) -> str:
    return "v-" + f"{n:016x}"


def gente(mes: str, *quem, motivo: str = "sorteio") -> list[tuple]:
    return [(mes, q, motivo) for q in quem]


CASOS = {
    # o original e três formas do mesmo lado; a forma 1 tem 1 pessoa (escondida sozinha)
    "uma_forma_escondida": [(G, "boa_pratica", "nenhum", gente(MESES[0], 1, 2, 3, 4, 5, 6) + gente(MESES[1], 7, 8)),
                            (v(1), "boa_pratica", "nenhum", gente(MESES[1], 9)),
                            (v(2), "boa_pratica", "nenhum", gente(MESES[2], 10, 11, 12, 13)),
                            (v(3), "boa_pratica", "nenhum", gente(MESES[2], 14, 15, 16, 17, 18, 19, 20))],
    # duas escondidas, uma de cada lado
    "duas_formas_escondidas": [(G, "boa_pratica", "nenhum", gente(MESES[0], *range(1, 9))),
                               (v(1), "boa_pratica", "nenhum", gente(MESES[1], 9, 10)),
                               (v(2), "ma_pratica", "nenhum", gente(MESES[1], 11)),
                               (v(3), "ma_pratica", "nenhum", gente(MESES[2], *range(12, 18))),
                               (v(4), "boa_pratica", "nenhum", gente(MESES[3], *range(18, 24)))],
    # todas visíveis no total, e um mês só com 1 pessoa
    "um_mes_escondido": [(G, "boa_pratica", "nenhum", gente(MESES[0], *range(1, 7)) + gente(MESES[1], 7)
                          + gente(MESES[2], *range(8, 14))),
                         (v(1), "boa_pratica", "nenhum", gente(MESES[3], *range(14, 20)))],
    # o mês escondido de uma forma com dois meses só: o outro sai junto, e a janela fica
    "um_mes_escondido_de_dois": [(G, "boa_pratica", "nenhum", gente(MESES[0], *range(1, 9)) + gente(MESES[1], 9)),
                                 (v(1), "ma_pratica", "nenhum", gente(MESES[2], *range(10, 16)))],
    # o sinal e o fecho contam nas pessoas, não no sorteio
    "origens": [(G, "boa_pratica", "nenhum", gente(MESES[0], 1, 2) + gente(MESES[0], 3, 4, motivo="sinal")),
                (v(1), "boa_pratica", "nenhum", gente(MESES[1], 5, 6, 7) + gente(MESES[1], 8, motivo="fecho")),
                (v(2), "ma_pratica", "nenhum", gente(MESES[2], 9, 10, 11, 12, 13))],
}


class NadaReabre(unittest.TestCase):
    def conferir(self, c: Cenario, k: int, nome: str) -> set:
        c.publicar(k)
        reab, escondidas = reabertas(c, k)
        self.assertEqual(reab, set(), f"{nome}, k={k}: a soma reabre {sorted(reab)}")
        # o que está à vista é a verdade
        for l in c.linhas():
            chave = (l["variation_id"], l["slice"], None if l["slice"] == "janela" else l["month"])
            if not l["suppressed"]:
                self.assertEqual(l["sampled_occurrences"], c.verdade[chave], (nome, k, chave))
                self.assertIsNotNone(l["distinct_people"])
            else:
                self.assertEqual((l["sampled_occurrences"], l["pct_of_new_behavior"], l["distinct_people"],
                                  l["suppression_reason"]), (None, None, None, "protecao"), (nome, k, chave))
        return escondidas

    def test_os_casos_adversos_com_k_3_e_k_5(self):
        for nome, formas in CASOS.items():
            for k in KS:
                with self.subTest(nome, k=k):
                    escondidas = self.conferir(Cenario(G, formas), k, nome)
                    if nome != "origens" or k == 5:
                        self.assertTrue(escondidas, "o caso tem de esconder alguma coisa")

    def test_uma_forma_escondida_leva_a_menor_visivel_junto(self):
        c = Cenario(G, CASOS["uma_forma_escondida"])
        c.publicar(3)
        janelas = {l["variation_id"]: l for l in c.linhas() if l["slice"] == "janela"}
        i = c.ids
        self.assertTrue(janelas[i[v(1)]]["suppressed"])
        # a menor visível (pelas pessoas) é a v(2), com 4; o original (8) e a v(3) (7) ficam
        self.assertTrue(janelas[i[v(2)]]["suppressed"])
        self.assertFalse(janelas[i[G]]["suppressed"])
        self.assertFalse(janelas[i[v(3)]]["suppressed"])
        self.assertEqual((janelas[i[G]]["pct_of_new_behavior"], janelas[i[v(3)]]["pct_of_new_behavior"]), (40, 35))  # 8 e 7 de 20
        # o motivo interno diz qual é qual; o publicado, nunca
        occ = [d.from_table(o, d.OBSERVATION_COLUMNS) for o in c.dest.ocorrencias_descoberta()]
        cands = [d.from_table(x, d.NEW_BEHAVIOR_COLUMNS) for x in c.dest.publicado["new_behavior"]]
        linhas = d.count_variations(c.estado, occ, cands, d.recount(c.estado, occ, {}, d.RISK_LEVEL), {}, 3,
                                    internal_reasons=True)
        motivos = {l["variation_id"]: l["suppression_reason"] for l in linhas if l["slice"] == "janela"}
        self.assertEqual((motivos[i[v(1)]], motivos[i[v(2)]]), ("menos_de_k_pessoas", "complementar"))

    def test_o_mes_escondido_nao_volta_pela_janela(self):
        c = Cenario(G, CASOS["um_mes_escondido_de_dois"])
        c.publicar(3)
        orig = {(l["slice"], l["month"]): l for l in c.linhas() if l["variation_id"] == c.ids[G]}
        self.assertFalse(orig[("janela", MESES[2])]["suppressed"])  # a janela leva o último mês do grupo
        self.assertTrue(orig[("mes", MESES[1])]["suppressed"])
        self.assertTrue(orig[("mes", MESES[0])]["suppressed"])  # o único parceiro sai junto

    def test_com_k_5_o_grupo_de_3_a_4_pessoas_some_inteiro(self):
        formas = [(G, "boa_pratica", "nenhum", gente(MESES[0], 1, 2)), (v(1), "boa_pratica", "nenhum",
                                                                           gente(MESES[1], 3, 4))]
        c = Cenario(G, formas)
        c.publicar(3)
        self.assertTrue(all(l["suppressed"] for l in c.linhas()))  # 2 pessoas por forma, abaixo de 3
        c.publicar(5)
        self.assertTrue(c.linhas() and all(l["suppressed"] for l in c.linhas()))

    def test_casos_sorteados(self):
        """Grupos sorteados com semente fixa: de 1 a 5 formas, os dois lados, de 1 a 4 meses e de 1 a 9 pessoas por
        forma e mês. Nenhuma combinação reabre, com k = 3 e k = 5."""
        sorte, com_escondida = random.Random(122), 0
        for caso in range(60):
            formas, quem = [], 0
            for i in range(sorte.randint(1, 5)):
                occs = []
                for mes in sorte.sample(MESES, sorte.randint(1, 4)):
                    for _ in range(sorte.randint(1, 9)):
                        quem += 1
                        pid = quem if sorte.random() < 0.8 else sorte.randint(1, quem)  # às vezes, a mesma pessoa
                        occs.append((mes, pid, "sorteio" if sorte.random() < 0.85 else "sinal"))
                formas.append((G if i == 0 else v(i), sorte.choice(("boa_pratica", "ma_pratica")), "nenhum", occs))
            for k in KS:
                with self.subTest(caso=caso, k=k):
                    c = Cenario(G, formas)
                    com_escondida += bool(self.conferir(c, k, f"sorteado {caso}") and c.linhas())
        self.assertGreaterEqual(com_escondida, 40)  # os sorteios exercitam a supressão de verdade

    def test_a_guarda_pega_a_soma_sem_a_supressao_complementar(self):
        """Sem a complementar, a mesma conta reabre a forma escondida e o mês escondido: o teste não é vazio."""
        with mock.patch.object(d.agregados, "_complementar", lambda *a, **kw: None):
            for nome, rotulo, recorte, mes in (("uma_forma_escondida", v(1), "janela", None),
                                               ("um_mes_escondido", G, "mes", MESES[1])):
                with self.subTest(nome):
                    c = Cenario(G, CASOS[nome])
                    c.publicar(3)
                    self.assertIn((c.ids[rotulo], recorte, mes), reabertas(c, 3)[0])

    def test_os_meses_escondidos_tem_k_pessoas_distintas(self):
        """Fase 7: a complementar conta pessoas distintas, e não a soma. Uma forma com dois meses de 3 pessoas e três
        meses só da pessoa 1 (2, 3 e 1 conversas): somar 1+1+1 parava a complementar, e a janela menos os meses à vista
        dava as 6 conversas da pessoa 1. Agora um mês de 3 pessoas sai junto."""
        meses = ("2026-06-01", "2026-07-01", "2026-08-01", "2026-09-01", "2026-10-01")
        occs = (gente(meses[0], 1, 2, 3) + gente(meses[1], 1, 2, 4) + gente(meses[2], 1, 1) + gente(meses[3], 1, 1, 1)
                + gente(meses[4], 1))
        c = Cenario(G, [(G, "boa_pratica", "nenhum", occs)])
        quem = {}
        for o in c.dest.ocorrencias_descoberta():
            quem.setdefault(o["day"][:8] + "01", set()).add(o["person_id"])
        for k in KS:
            with self.subTest(k=k):
                c.publicar(k)
                janela = next(l for l in c.linhas() if l["slice"] == "janela")
                if janela["suppressed"]:
                    continue
                escondidos = [l["month"] for l in c.linhas() if l["slice"] == "mes" and l["suppressed"]]
                self.assertTrue(escondidos)
                self.assertGreaterEqual(len(set().union(*(quem[m] for m in escondidos))), k, escondidos)
        c.publicar(3)
        visiveis = {l["month"] for l in c.linhas() if l["slice"] == "mes" and not l["suppressed"]}
        self.assertEqual(len(visiveis), 1)  # um dos dois meses de 3 pessoas saiu junto com os da pessoa 1

    def test_a_forma_so_do_sorteio_de_uma_pessoa_sai_sem_numero(self):
        """Fase 7 (o N1 da D116 no sentido contrário): a forma com 3 pessoas, mas o sorteio só de uma (as outras pelo
        sinal e pelo fecho), não publica a contagem do sorteio, que seria a dessa pessoa."""
        formas = [(G, "boa_pratica", "nenhum", gente(MESES[0], *range(1, 8))),
                  (v(1), "boa_pratica", "nenhum", [(MESES[1], 20, "sorteio")] * 4 + gente(MESES[1], 21, motivo="sinal")
                   + gente(MESES[1], 22, motivo="fecho"))]
        c = Cenario(G, formas)
        c.publicar(3)
        janelas = {l["variation_id"]: l for l in c.linhas() if l["slice"] == "janela"}
        self.assertTrue(janelas[c.ids[v(1)]]["suppressed"])
        self.assertIsNone(janelas[c.ids[v(1)]]["sampled_occurrences"])


class Universo(unittest.TestCase):
    def test_o_grupo_escondido_nao_tem_linha(self):
        formas = [(G, "boa_pratica", "nenhum", gente(MESES[0], 1, 2) + gente(MESES[1], 1, 2))]
        c = Cenario(G, formas)
        c.publicar(3)
        self.assertEqual(c.dest.publicado["new_behavior"], [])
        self.assertEqual(c.linhas(), [])

    def test_o_promovido_abaixo_de_3_aparece_no_grupo_e_nao_nas_formas(self):
        c = Cenario(G, [(G, "boa_pratica", "nenhum", gente(MESES[0], 1, 2))])
        c.estado["new_behaviors"][c.gid]["status"] = "promovido"
        c.publicar(3)
        self.assertEqual(c.grupo()["published_as"], "visivel")
        self.assertEqual(c.linhas(), [])

    def test_o_alerta_nao_tem_linha(self):
        c = Cenario(G, [(G, "ma_pratica", "credencial", gente(MESES[0], 1))])
        c.estado["alerts"]["people_since"] = [pessoa(i) for i in range(5)]
        c.publicar(3)
        self.assertEqual(c.grupo()["published_as"], "alerta")
        self.assertEqual(c.linhas(), [])

    def test_a_forma_critica_do_catalogo_nunca_entra_e_nao_volta_pela_soma(self):
        """O `ja_no_catalogo` com duas formas e uma crítica (que só sai como alerta): a crítica não tem linha e, desde
        a fase 7, sai de toda conta do grupo, retida ou liberada (as ocorrências, os lados e as pessoas)."""
        formas = [(v(1), "boa_pratica", "nenhum", gente(MESES[0], *range(1, 8))),
                  (v(2), "boa_pratica", "nenhum", gente(MESES[1], *range(8, 12))),
                  (v(3), "boa_pratica", "credencial", gente(MESES[2], 20, 21))]
        for liberado in (False, True):
            for k in KS:
                with self.subTest(liberado=liberado, k=k):
                    c = Cenario(G, formas, catalogo=True)
                    if liberado:
                        c.estado["alerts"]["people_since"] = [pessoa(i) for i in range(5)]
                    c.publicar(k)
                    self.assertEqual(c.grupo()["published_as"], "ja_no_catalogo")
                    self.assertEqual(c.grupo()["sampled_occurrences"], 11)
                    self.assertEqual(c.grupo()["good_occurrences"], 11)
                    self.assertEqual(c.grupo()["last_month"], MESES[1])
                    self.assertEqual(c.grupo()["critical_variations"], int(liberado))
                    self.assertNotIn(c.ids[v(3)], json.dumps(c.linhas()))
                    self.assertEqual({l["relation"] for l in c.tabela()}, {"catalog"})
                    reab, _ = reabertas(c, k)
                    self.assertEqual(reab, set())
                    janelas = {l["variation_id"]: l["suppressed"] for l in c.linhas() if l["slice"] == "janela"}
                    # k=3: as duas passam do k; k=5: a v(2) (4 pessoas) sai, e a v(1) sai junto
                    self.assertEqual(janelas, {c.ids[v(1)]: k == 5, c.ids[v(2)]: k == 5})

    def test_a_forma_critica_retida_nao_aparece_pela_soma_do_lado(self):
        """A prova 2 da crítica da fase 7: o `ja_no_catalogo` com 6 conversas boas e uma forma crítica, má, de uma
        pessoa, com o alerta retido. Antes, a `ocorrencias_ma_pratica` saía 1, o sorteio 7 e o `ultimo_mes` era o
        dela: quem lia deduzia uma forma má e retida."""
        formas = [(v(1), "boa_pratica", "nenhum", gente(MESES[0], *range(1, 7))),
                  (v(2), "ma_pratica", "credencial", gente(MESES[2], 30))]
        c = Cenario(G, formas, catalogo=True)
        resumo = c.publicar(3)
        self.assertEqual(resumo["alerts_held"], 1)
        g = c.grupo()
        self.assertEqual((g["sampled_occurrences"], g["good_occurrences"], g["risky_occurrences"],
                          g["critical_variations"], g["last_month"], g["distinct_people"]),
                         (6, 6, 0, 0, MESES[0], "5-9"))
        self.assertEqual({x["side"] for x in c.tabela()}, {"good"})

    def test_o_lado_de_poucas_pessoas_sai_sem_numero(self):
        """O vazamento anterior à D122 (fase 7): a forma má de uma pessoa, a única do lado, tinha a contagem publicada
        na `ocorrencias_ma_pratica`. Agora o lado com menos de k pessoas do sorteio sai sem número, e o outro junto (o
        total do sorteio daria a diferença). Com os dois lados fortes, os dois saem."""
        fraco = [(G, "boa_pratica", "nenhum", gente(MESES[0], *range(1, 8))),
                 (v(1), "ma_pratica", "nenhum", [(MESES[1], 20, "sorteio")] * 3)]
        c = Cenario(G, fraco)
        c.publicar(3)
        g = c.grupo()
        self.assertEqual((g["sampled_occurrences"], g["good_occurrences"], g["risky_occurrences"]),
                         (10, None, None))
        self.assertEqual(reabertas(c, 3)[0], set())
        forte = fraco[:1] + [(v(1), "ma_pratica", "nenhum", gente(MESES[1], 20, 21, 22))]
        c = Cenario(G, forte)
        c.publicar(3)
        self.assertEqual((c.grupo()["good_occurrences"], c.grupo()["risky_occurrences"]), (7, 3))


class CaminhoReal(unittest.TestCase):
    """O achado 1 da crítica da fase 7: no caminho real, cada duplicata ganhava a própria forma, e a `descoberta_forma`
    saía toda escondida. Aqui as conversas iguais somam numa forma, pelo `apply_classification`."""

    def test_doze_conversas_iguais_somam_numa_forma_com_numero(self):
        formas = [(G, "boa_pratica", "nenhum", gente(MESES[0], *range(1, 7)) + gente(MESES[1], *range(7, 13))),
                  (v(1), "ma_pratica", "nenhum", gente(MESES[2], *range(13, 19)))]
        for k in KS:
            with self.subTest(k=k):
                c = Cenario(G, formas)
                c.publicar(k)
                self.assertEqual(len(c.estado["variations"]), 1)  # só a variante; as duplicatas não são forma
                self.assertEqual(len({l["variation_id"] for l in c.tabela() if l["relation"] != "original"}), 1)
                janelas = {l["variation_id"]: l for l in c.linhas() if l["slice"] == "janela"}
                self.assertEqual((janelas[c.ids[G]]["sampled_occurrences"], janelas[c.ids[G]]["distinct_people"]),
                                 (12, "10-19"))
                self.assertEqual(janelas[c.ids[v(1)]]["sampled_occurrences"], 6)
                meses = {l["month"]: l["sampled_occurrences"] for l in c.linhas()
                         if l["slice"] == "mes" and l["variation_id"] == c.ids[G]}
                self.assertEqual(meses, {MESES[0]: 6, MESES[1]: 6})
                self.assertEqual(reabertas(c, k)[0], set())

    def test_a_duplicata_de_outro_lado_ou_risco_vira_forma_nova(self):
        estado = d.new_state()
        um = d.apply_classification(estado, candidato(1, "a", "boa_pratica", "nenhum", MESES[0], 1, "sorteio"),
                                     {"class": "novo", "target": None, "reason": "Novo."}, SAL, EM)
        gid = um["new_behavior_id"]
        igual = d.apply_classification(estado, candidato(2, "a", "boa_pratica", "nenhum", MESES[0], 2, "sorteio"),
                                        {"class": "duplicata_de", "target": gid, "reason": "O mesmo ato."}, SAL, EM)
        self.assertEqual(igual["variation_id"], gid)
        for n, (parece, risco) in enumerate((("ma_pratica", "nenhum"), ("boa_pratica", "credencial")), 3):
            outra = d.apply_classification(estado, candidato(n, "a", parece, risco, MESES[0], n, "sorteio"),
                                            {"class": "duplicata_de", "target": gid, "reason": "O mesmo ato."}, SAL, EM)
            self.assertNotEqual(outra["variation_id"], gid)
            self.assertEqual(estado["variations"][outra["variation_id"]]["relation"], "duplicata")
        # a duplicata de uma variante soma na variante, e a variante de uma variante vai ao grupo dela
        var = d.apply_classification(estado, candidato(5, "b", "boa_pratica", "nenhum", MESES[1], 5, "sorteio"),
                                      {"class": "variante_de", "target": gid, "reason": "Outra forma."}, SAL, EM)
        dup = d.apply_classification(estado, candidato(6, "b", "boa_pratica", "nenhum", MESES[1], 6, "sorteio"),
                                      {"class": "duplicata_de", "target": var["variation_id"], "reason": "O mesmo."},
                                      SAL, EM)
        self.assertEqual((dup["variation_id"], dup["new_behavior_id"]), (var["variation_id"], gid))
        nova = d.apply_classification(estado, candidato(7, "c", "boa_pratica", "nenhum", MESES[1], 7, "sorteio"),
                                       {"class": "variante_de", "target": var["variation_id"], "reason": "Outra."},
                                       SAL, EM)
        self.assertEqual(nova["new_behavior_id"], gid)
        self.assertNotIn(nova["variation_id"], (gid, var["variation_id"]))

    def test_o_classificador_ve_as_formas_e_a_duplicata_do_catalogo_soma(self):
        """O pedido traz as formas já conhecidas (as variantes dos grupos parecidos e as do catálogo), e a resposta que
        dá o `variation_id` passa no conferidor; a duplicata de uma forma do catálogo soma nela e conta como catálogo."""
        estado = d.new_state()
        primeira = d.apply_classification(
            estado, candidato(1, "x", "boa_pratica", "nenhum", MESES[0], 1, "sorteio"),
            {"class": "ja_no_catalogo", "target": BEHAVIOR, "reason": "É do behavior."}, SAL, EM)
        fid = primeira["variation_id"]
        cand = candidato(2, "x", "boa_pratica", "nenhum", MESES[0], 2, "sorteio")
        formas = d.similar_variations(cand, estado, d.similar(cand, estado))
        self.assertEqual([(f["variation_id"], f["behavior"]) for f in formas], [(fid, BEHAVIOR)])
        pedido = d.classifier_request(cand, [], d.similar(cand, estado), variations=formas)
        self.assertIn("## As formas já conhecidas", pedido)
        resposta = {"class": "duplicata_de", "target": fid, "reason": "O mesmo ato da forma."}
        self.assertEqual(d.classifier_errors(json.dumps(resposta), [fid], ()), [])
        self.assertEqual(d._final_class(estado, resposta), "ja_no_catalogo")
        segunda = d.apply_classification(estado, cand, resposta, SAL, EM)
        self.assertEqual((segunda["variation_id"], segunda["new_behavior_id"]), (fid, primeira["new_behavior_id"]))
        self.assertEqual(len(estado["variations"]), 1)


class Apagar(unittest.TestCase):
    def test_o_apagar_tira_a_forma_da_conta_na_publicacao_seguinte(self):
        """A publicação seguinte ao apagar reconta sem a pessoa. Fase 7: o job não republica só pelo apagar (a
        diferença mostraria a forma de quem pediu); a conta muda na próxima consolidação, junto com o que ela traz."""
        restrito = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, restrito, ignore_errors=True)
        formas = [(G, "boa_pratica", "nenhum", gente(MESES[0], *range(1, 7))),
                  (v(1), "boa_pratica", "nenhum", gente(MESES[1], 7, 8, 9, 10)),
                  (v(2), "boa_pratica", "nenhum", gente(MESES[2], 11, 12, 13, 14, 15))]
        c = Cenario(G, formas)
        G_, v1, v2 = c.ids[G], c.ids[v(1)], c.ids[v(2)]
        c.dest.pessoas = [{"person_id": pessoa(i), "team_id": None} for i in range(1, 16)]
        d.write_state(d.state_file(restrito), c.estado)
        d.republish(restrito, c.dest, {"k_variations": 3}, salt=b"s")
        antes = {l["variation_id"]: l["sampled_occurrences"] for l in c.linhas() if l["slice"] == "janela"}
        self.assertEqual(antes, {G_: 6, v1: 4, v2: 5})
        # a pessoa 7 pede para apagar: a ocorrência dela sai (o `DO_APAGAR`), e a republicação reconta
        c.dest.occ = {k: o for k, o in c.dest.occ.items() if o["person_id"] != pessoa(7)}
        c.dest.pessoas = [p for p in c.dest.pessoas if p["person_id"] != pessoa(7)]
        d.republish(restrito, c.dest, {"k_variations": 3}, salt=b"s")
        depois = {l["variation_id"]: l["sampled_occurrences"] for l in c.linhas() if l["slice"] == "janela"}
        self.assertEqual(depois, {G_: 6, v1: 3, v2: 5})
        self.assertEqual(c.grupo()["sampled_occurrences"], 14)
        # mais duas: a v(1) fica com 1 pessoa, sem número, e a menor visível sai junto
        c.dest.occ = {k: o for k, o in c.dest.occ.items() if o["person_id"] not in (pessoa(8), pessoa(9))}
        d.republish(restrito, c.dest, {"k_variations": 3}, salt=b"s")
        depois = {l["variation_id"]: l["sampled_occurrences"] for l in c.linhas() if l["slice"] == "janela"}
        self.assertEqual(depois, {G_: 6, v1: None, v2: None})
        # a última: a variação sem ocorrência sai da tabela (com a descrição)
        c.dest.occ = {k: o for k, o in c.dest.occ.items() if o["person_id"] != pessoa(10)}
        d.republish(restrito, c.dest, {"k_variations": 3}, salt=b"s")
        self.assertNotIn(v1, json.dumps(c.dest.publicado))
        self.assertEqual({l["variation_id"] for l in c.linhas()}, {G_, v2})


class Juncao(unittest.TestCase):
    """A junção de 2026-11-25 (decisão do dono do produto): a variante e a forma numa tabela só, a
    `new_behavior_variation`, em inglês. A descrição só vai onde a contagem já ia; a supressão fica a mesma."""

    def test_cada_linha_leva_a_descricao_e_os_rotulos_em_ingles(self):
        c = Cenario(G, CASOS["duas_formas_escondidas"])
        c.publicar(3)
        tab = c.tabela()
        self.assertTrue(tab)
        self.assertEqual({l["slice"] for l in tab}, {"month", "window"})
        self.assertEqual({l["side"] for l in tab}, {"good", "risky"})
        self.assertEqual({l["relation"] for l in tab}, {"original", "variation"})
        for l in tab:
            fid = l["variation_id"]
            rotulo = next(r for r, i in c.ids.items() if i == fid)
            self.assertEqual((l["title"], l["description"]), (f"forma-{rotulo}", f"Uma forma inventada {rotulo}."))
            self.assertEqual(l["risk_type"], "nenhum")
        self.assertEqual({l["suppression_reason"] for l in tab if l["suppressed"]}, {"protecao"})
        self.assertEqual({c["published_as"] for c in c.dest.publicado["new_behavior"]}, {"visible"})
        self.assertEqual({c["status"] for c in c.dest.publicado["new_behavior"]}, {"new"})

    def test_a_janela_escondida_guarda_a_descricao_sem_numero_e_sem_mes(self):
        c = Cenario(G, CASOS["uma_forma_escondida"])
        c.publicar(3)
        v1 = c.ids[v(1)]
        dela = [l for l in c.tabela() if l["variation_id"] == v1]
        self.assertEqual([l["slice"] for l in dela], ["window"])  # nenhuma linha de mês aberto
        janela = dela[0]
        self.assertTrue(janela["suppressed"])
        self.assertEqual((janela["title"], janela["side"], janela["relation"]), (f"forma-{v(1)}", "good", "variation"))
        self.assertEqual((janela["sampled_occurrences"], janela["pct_of_new_behavior"], janela["distinct_people"]),
                         (None, None, None))

    def test_o_primeiro_mes_some_no_original_e_abaixo_de_k(self):
        c = Cenario(G, CASOS["uma_forma_escondida"])
        c.publicar(3)
        primeiro = {l["variation_id"]: l["first_month"] for l in c.tabela()}
        self.assertIsNone(primeiro[c.ids[G]])  # o do behavior novo está na new_behavior
        self.assertIsNone(primeiro[c.ids[v(1)]])  # 1 pessoa
        self.assertEqual(primeiro[c.ids[v(2)]], MESES[2])  # 4 pessoas

    def test_nenhuma_descricao_onde_nao_havia_linha(self):
        """O que hoje não tem linha (a variação crítica do catálogo, o behavior novo retido, abaixo de K, ou em
        alerta) não aparece pela junção: nem o id nem o título nem a descrição."""
        critica = [(v(1), "boa_pratica", "nenhum", gente(MESES[0], *range(1, 8))),
                   (v(3), "ma_pratica", "credencial", gente(MESES[2], 20, 21, 22))]
        retido = [(G, "boa_pratica", "nenhum", gente(MESES[0], 1, 2)),
                  (v(1), "boa_pratica", "nenhum", gente(MESES[1], 1))]
        alerta = [(G, "ma_pratica", "credencial", gente(MESES[0], 1)),
                  (v(1), "ma_pratica", "credencial", gente(MESES[1], 2))]
        for nome, formas, catalogo, escondidas in (("critica", critica, True, (v(3),)),
                                                   ("retido", retido, False, (G, v(1))),
                                                   ("alerta", alerta, False, (v(1),))):
            for liberado in (False, True):
                with self.subTest(nome, liberado=liberado):
                    c = Cenario(G, formas, catalogo=catalogo)
                    if liberado:
                        c.estado["alerts"]["people_since"] = [pessoa(i) for i in range(5)]
                    c.publicar(3)
                    texto = json.dumps(c.tabela(), ensure_ascii=False)
                    for rotulo in escondidas:
                        self.assertNotIn(c.ids[rotulo], texto)
                        self.assertNotIn(f"Uma forma inventada {rotulo}.", texto)
                    if nome != "critica":
                        self.assertEqual(c.tabela(), [])


class Congelado(unittest.TestCase):
    """A junção de 2026-11-25: a linha de mês de um mês fechado há mais de `congela_mes_dias` dias não se recalcula
    (a regra do `job.meses_a_publicar`); o mês aberto muda com dado novo."""

    HOJE, DIAS = "2026-10-20", 7  # julho, agosto e setembro fechados há mais de 7 dias; outubro aberto

    def cenario(self) -> Cenario:
        return Cenario(G, [(G, "boa_pratica", "nenhum", gente(MESES[0], *range(1, 7)) + gente(MESES[3], *range(7, 13))),
                           (v(1), "boa_pratica", "nenhum", gente(MESES[1], *range(13, 19)))])

    def mais_uma(self, c: Cenario, n: int, quem: int, mes: str) -> None:
        cand = candidato(n, G, "boa_pratica", "nenhum", mes, quem, "sorteio")
        linha = d.apply_classification(c.estado, cand, {"class": "duplicata_de", "target": c.ids[G],
                                                          "reason": "O mesmo ato."}, SAL, EM)
        c.dest.gravar_ocorrencias_descoberta([linha])

    def meses(self, c: Cenario) -> dict:
        return {(l["variation_id"], l["month"]): l for l in c.tabela() if l["slice"] == "month"}

    def test_o_apagar_nao_muda_o_mes_congelado_e_o_aberto_muda(self):
        c = self.cenario()
        c.publicar(3)  # a primeira publicação, sem congelar: grava os meses
        antes = self.meses(c)
        julho, outubro = (c.ids[G], MESES[0]), (c.ids[G], MESES[3])
        self.assertEqual((antes[julho]["sampled_occurrences"], antes[outubro]["sampled_occurrences"]), (6, 6))
        # as pessoas 1 e 2 pedem para apagar (as ocorrências de julho somem); chega uma conversa nova em outubro
        c.dest.occ = {k: o for k, o in c.dest.occ.items() if o["person_id"] not in (pessoa(1), pessoa(2))}
        self.mais_uma(c, 900, 40, MESES[3])
        resumo = c.publicar(3, hoje=self.HOJE, congela_dias=self.DIAS)
        depois = self.meses(c)
        self.assertEqual(depois[julho], antes[julho])  # congelado: a contagem gravada fica
        self.assertEqual(depois[(c.ids[v(1)], MESES[1])], antes[(c.ids[v(1)], MESES[1])])
        self.assertEqual(depois[outubro]["sampled_occurrences"], 7)  # aberto: muda com o dado novo
        self.assertEqual(resumo["variations_frozen"], 2)
        # sem congelar, o mesmo apagar mudaria julho (o teste não é vazio)
        c.publicar(3)
        self.assertEqual(self.meses(c)[julho]["sampled_occurrences"], 4)

    def test_o_mes_fechado_nunca_publicado_sai_calculado(self):
        """Como o mês nunca publicado do `job.meses_a_publicar`: sem versão de antes, a célula sai calculada (senão a
        primeira publicação da tabela esconderia toda janela com mês fechado)."""
        c = self.cenario()
        resumo = c.publicar(3, hoje=self.HOJE, congela_dias=self.DIAS)
        self.assertEqual({m for _, m in self.meses(c)}, {MESES[0], MESES[1], MESES[3]})
        self.assertFalse(any(l["suppressed"] for l in c.tabela()))
        self.assertEqual(resumo["variations_frozen"], 0)

    def test_a_regra_e_a_do_job(self):
        self.assertFalse(d.frozen_since("2026-10-07", 7)("2026-09-01"))  # do fim do mês (30/09): 7 dias, ainda não
        self.assertTrue(d.frozen_since("2026-10-08", 7)("2026-09-01"))  # 8 dias: congelado
        self.assertFalse(d.frozen_since("2026-10-08", 7)("2026-10-01"))  # o mês do dia nunca
        self.assertFalse(d.frozen_since(None, 7)("2026-01-01"))
        self.assertFalse(d.frozen_since("2026-10-09", None)("2026-01-01"))


class Forma(unittest.TestCase):
    def test_o_k_so_endurece(self):
        self.assertEqual(d.k_variations(None), 3)
        self.assertEqual(d.k_variations({"k_variations": 5}), 5)
        for ruim in (2, 0, True, "3", 3.0, None):
            with self.assertRaises(ValueError, msg=repr(ruim)):
                d.k_variations({"k_variations": ruim})

    def test_as_colunas_sao_as_da_tabela_e_nenhuma_e_de_pessoa(self):
        self.assertEqual(tp.TABELAS["new_behavior_variation"][0], d.VARIATION_COLUMNS)
        self.assertEqual(tp.TABELAS["new_behavior_variation"][1], ("new_behavior_id", "variation_id", "slice", "month"))
        self.assertEqual(tp.TABELAS["new_behavior"][0], d.NEW_BEHAVIOR_COLUMNS)
        self.assertEqual(tp.TABELAS["new_behavior_observation"][0], d.OBSERVATION_COLUMNS)
        self.assertIn("new_behavior_variation", tp.DESCOBERTA)
        self.assertNotIn("new_behavior_variation", tp.DO_APAGAR + tp.TABELAS_CONSULTA + tp.DA_EMPRESA)
        nomes = {c for c, _ in d.VARIATION_COLUMNS}
        for proibida in ("person_id", "conversation_id", "team_id", "team_id_at_time", "event_ref", "event_refs",
                         "day", "area", "evidence", "rationale"):
            self.assertNotIn(proibida, nomes)

    def test_a_linha_do_total_se_distingue_pelo_recorte_e_a_chave_nao_repete(self):
        c = Cenario(G, CASOS["um_mes_escondido"])
        c.publicar(3)
        chaves = [(l["new_behavior_id"], l["variation_id"], l["slice"], l["month"]) for l in c.linhas()]
        self.assertEqual(len(chaves), len(set(chaves)))
        self.assertEqual({l["slice"] for l in c.linhas()}, set(d.VARIATION_SLICES))
        janelas = [l for l in c.linhas() if l["slice"] == "janela"]
        self.assertEqual({l["month"] for l in janelas}, {c.grupo()["last_month"]})
        self.assertTrue(all(l["pct_of_new_behavior"] is None for l in c.linhas() if l["slice"] == "mes"))
        self.assertTrue(all(l["month"] is not None for l in c.linhas()))

    def test_o_dubleh_sqlite_grava_e_le_a_tabela(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        dest = sqlite.Adaptador({"arquivo": str(tmp / "d122.db"), "texto_livre": "nao"})
        dest.preparar()
        c = Cenario(G, CASOS["duas_formas_escondidas"])
        dest.gravar_ocorrencias_descoberta(c.dest.ocorrencias_descoberta())
        d.publish(dest, c.estado, {}, {"k_variations": 3})
        lido = dest.descoberta_do_enablement()["new_behavior_variation"]
        c.publicar(3)
        normal = lambda ls: sorted(json.dumps({k: (bool(x) if k == "suppressed" else x) for k, x in l.items()},  # noqa: E731
                                              sort_keys=True) for l in ls)
        self.assertEqual(normal(lido), normal(c.tabela()))
        self.assertTrue(any(l["suppressed"] for l in lido))


if __name__ == "__main__":
    unittest.main()

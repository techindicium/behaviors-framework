"""D122: a `descoberta_forma`, a contagem de cada forma de um shadow behavior, por mês e na janela, com a supressão na
escrita. Só dados inventados; nada de rede nem de relógio.

O que se prova, com k = 3 e k = 5:
- **nenhuma combinação recupera a célula escondida:** com as linhas publicadas e o que a `descoberta_candidato` já
  publica (o total do grupo e as ocorrências boas e más, que somam as formas de cada lado), nenhuma célula escondida
  fica determinada, a não ser a que a `descoberta_candidato` sozinha já determinava. A conta é de álgebra linear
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
        self.pessoas = [{"pessoa_id": p, "time_id": None} for p in pessoas]

    def gravar_ocorrencias_descoberta(self, linhas):
        for l in linhas:
            self.occ[(l["candidato_id"], l["conversa_id"])] = dict(l)

    def ocorrencias_descoberta(self):
        return [self.occ[k] for k in sorted(self.occ)]

    def publicar_descoberta(self, dados):
        self.publicado = json.loads(json.dumps(dados))

    def individuais(self):
        return {"pessoa": self.pessoas}


def _forma(titulo: str, parece: str, risco: str = "nenhum") -> dict:
    return {"titulo": titulo, "descricao": "Uma forma inventada.", "parece": parece, "risco_tipo": risco,
            "primeiro_mes": MESES[0], "esqueleto": {"gatilho": "g", "ato": "a", "situacao": "s", "modo": "F. Prova: p."}}


class Cenario:
    """Um grupo (`novo` ou `ja_no_catalogo`) com as formas e as ocorrências de cada uma. `formas` é uma lista de
    (forma_id, parece, risco, [(mês, pessoa, motivo)]); a primeira, no grupo novo, é o original (forma_id = gid)."""

    def __init__(self, gid: str, formas, catalogo: bool = False):
        self.gid, self.estado, self.dest = gid, d.estado_novo(), Destino()
        self.parece, self.verdade = {}, {}  # forma → parece; (forma, recorte, mes) → conversas do sorteio
        if catalogo:
            self.estado["grupos"][gid] = {**_forma(None, None), "titulo": None, "descricao": None, "parece": None,
                                          "risco_tipo": None, "esqueleto": None, "situacao": "ja_no_catalogo",
                                          "relacionado_a": "pessoa-protege-dado-sensivel", "decisao_motivo": None,
                                          "decidido_em": None, "em_revisao_desde": None}
        n = 0
        for i, (fid, parece, risco, occs) in enumerate(formas):
            self.parece[fid] = parece
            if fid == gid:
                self.estado["grupos"][gid] = {**_forma("original", parece, risco), "situacao": "novo",
                                              "relacionado_a": None, "decisao_motivo": None, "decidido_em": None,
                                              "em_revisao_desde": None}
            else:
                self.estado["variantes"][fid] = {**_forma(f"forma-{i}", parece, risco), "grupo_id": gid,
                                                 "relacao": "catalogo" if catalogo else "variante",
                                                 "encaixe_motivo": None, "versao_descoberta": None}
            linhas = []
            for mes, quem, motivo in occs:
                n += 1
                linhas.append({"candidato_id": fid, "conversa_id": hexa(f"{gid}-{n}"), "grupo_id": gid,
                               "pessoa_id": pessoa(quem), "motivo": motivo, "refs": "E0001",
                               "dia": mes[:8] + "12", "carregado_em": EM})
                if motivo == "sorteio":
                    for chave in ((fid, "janela", None), (fid, "mes", mes)):
                        self.verdade[chave] = self.verdade.get(chave, 0) + 1
                for chave in ((fid, "janela", None), (fid, "mes", mes)):
                    self.verdade.setdefault(chave, 0)
            self.dest.gravar_ocorrencias_descoberta(linhas)

    def publicar(self, k: int) -> dict:
        pessoas_time = {pessoa(i): None for i in range(300)}  # o cadastro inventado (a amostra do alerta conta por ele)
        return d.publicar(self.dest, self.estado, pessoas_time, {"k_formas": k}, sal=b"sal-de-teste-d122")

    def linhas(self) -> list[dict]:
        return self.dest.publicado["descoberta_forma"]

    def grupo(self) -> dict | None:
        return next((c for c in self.dest.publicado["descoberta_candidato"] if c["grupo_id"] == self.gid), None)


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


def reabertas(c: Cenario) -> tuple[set, set]:
    """(as células escondidas que as linhas publicadas fixam além do que a `descoberta_candidato` já fixava, as
    escondidas). Quem ataca sabe tudo que está publicado e o lado (`parece`) de cada forma. As incógnitas são a janela
    de cada forma (a crítica também, que conta no grupo e não tem linha) e cada mês que tem linha: o mês sem linha
    (a forma com a janela escondida não tem nenhum) não entra na conta de ninguém."""
    pub = {(l["forma_id"], l["recorte"], None if l["recorte"] == "janela" else l["mes_ref"]): l for l in c.linhas()}
    variaveis = sorted((x for x in c.verdade if x[1] == "janela" or x in pub), key=lambda x: (x[0], x[1], x[2] or ""))
    escondidas = {v for v in variaveis if v not in pub or pub[v]["suprimida"]}
    janelas = [v for v in variaveis if v[1] == "janela"]
    g = c.grupo()
    do_grupo = []
    if g is not None and g["ocorrencias_sorteio"] is not None:
        do_grupo.append({v: 1 for v in janelas})  # sem conversa com duas formas: a soma é o grupo
        for lado in ("boa_pratica", "ma_pratica"):
            do_grupo.append({v: 1 for v in janelas if c.parece[v[0]] == lado})
    antes = determinadas(variaveis, do_grupo)
    linhas = list(do_grupo)
    for v in janelas:  # os meses de cada forma publicada somam a janela dela (todos têm linha quando ela tem número)
        if v in pub and any(m[0] == v[0] and m[1] == "mes" for m in variaveis):
            if pub[v]["suprimida"]:
                raise AssertionError(f"a forma {v[0]} tem a janela escondida e linha por mês")
            eq = {m: 1 for m in variaveis if m[0] == v[0] and m[1] == "mes"}
            eq[v] = -1
            linhas.append(eq)
    linhas += [{v: 1} for v in variaveis if v not in escondidas]
    depois = determinadas(variaveis, linhas)
    return {v for v in escondidas & depois if v not in antes}, escondidas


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
        reab, escondidas = reabertas(c)
        self.assertEqual(reab, set(), f"{nome}, k={k}: a soma reabre {sorted(reab)}")
        # o que está à vista é a verdade
        for l in c.linhas():
            chave = (l["forma_id"], l["recorte"], None if l["recorte"] == "janela" else l["mes_ref"])
            if not l["suprimida"]:
                self.assertEqual(l["ocorrencias_sorteio"], c.verdade[chave], (nome, k, chave))
                self.assertIsNotNone(l["pessoas_distintas"])
            else:
                self.assertEqual((l["ocorrencias_sorteio"], l["pct_do_grupo"], l["pessoas_distintas"],
                                  l["motivo_supressao"]), (None, None, None, "protecao"), (nome, k, chave))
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
        janelas = {l["forma_id"]: l for l in c.linhas() if l["recorte"] == "janela"}
        self.assertTrue(janelas[v(1)]["suprimida"])
        # a menor visível (pelas pessoas) é a v(2), com 4; o original (8) e a v(3) (7) ficam
        self.assertTrue(janelas[v(2)]["suprimida"])
        self.assertFalse(janelas[G]["suprimida"])
        self.assertFalse(janelas[v(3)]["suprimida"])
        self.assertEqual((janelas[G]["pct_do_grupo"], janelas[v(3)]["pct_do_grupo"]), (40, 35))  # 8 e 7 de 20
        # o motivo interno diz qual é qual; o publicado, nunca
        linhas = d.contar_formas(c.estado, c.dest.ocorrencias_descoberta(), c.dest.publicado["descoberta_candidato"],
                                 d.recontar(c.estado, c.dest.ocorrencias_descoberta(), {}, d.RISCO_NIVEL), {}, 3,
                                 motivos_internos=True)
        motivos = {l["forma_id"]: l["motivo_supressao"] for l in linhas if l["recorte"] == "janela"}
        self.assertEqual((motivos[v(1)], motivos[v(2)]), ("menos_de_k_pessoas", "complementar"))

    def test_o_mes_escondido_nao_volta_pela_janela(self):
        c = Cenario(G, CASOS["um_mes_escondido_de_dois"])
        c.publicar(3)
        orig = {(l["recorte"], l["mes_ref"]): l for l in c.linhas() if l["forma_id"] == G}
        self.assertFalse(orig[("janela", MESES[2])]["suprimida"])  # a janela leva o último mês do grupo
        self.assertTrue(orig[("mes", MESES[1])]["suprimida"])
        self.assertTrue(orig[("mes", MESES[0])]["suprimida"])  # o único parceiro sai junto

    def test_com_k_5_o_grupo_de_3_a_4_pessoas_some_inteiro(self):
        formas = [(G, "boa_pratica", "nenhum", gente(MESES[0], 1, 2)), (v(1), "boa_pratica", "nenhum",
                                                                           gente(MESES[1], 3, 4))]
        c = Cenario(G, formas)
        c.publicar(3)
        self.assertTrue(all(l["suprimida"] for l in c.linhas()))  # 2 pessoas por forma, abaixo de 3
        c.publicar(5)
        self.assertTrue(c.linhas() and all(l["suprimida"] for l in c.linhas()))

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
            for nome, alvo in (("uma_forma_escondida", (v(1), "janela", None)),
                               ("um_mes_escondido", (G, "mes", MESES[1]))):
                with self.subTest(nome):
                    c = Cenario(G, CASOS[nome])
                    c.publicar(3)
                    self.assertIn(alvo, reabertas(c)[0])


class Universo(unittest.TestCase):
    def test_o_grupo_escondido_nao_tem_linha(self):
        formas = [(G, "boa_pratica", "nenhum", gente(MESES[0], 1, 2) + gente(MESES[1], 1, 2))]
        c = Cenario(G, formas)
        c.publicar(3)
        self.assertEqual(c.dest.publicado["descoberta_candidato"], [])
        self.assertEqual(c.linhas(), [])

    def test_o_promovido_abaixo_de_3_aparece_no_grupo_e_nao_nas_formas(self):
        c = Cenario(G, [(G, "boa_pratica", "nenhum", gente(MESES[0], 1, 2))])
        c.estado["grupos"][G]["situacao"] = "promovido"
        c.publicar(3)
        self.assertEqual(c.grupo()["publicado_como"], "visivel")
        self.assertEqual(c.linhas(), [])

    def test_o_alerta_nao_tem_linha(self):
        c = Cenario(G, [(G, "ma_pratica", "credencial", gente(MESES[0], 1))])
        c.estado["alertas"]["pessoas_desde"] = [pessoa(i) for i in range(5)]
        c.publicar(3)
        self.assertEqual(c.grupo()["publicado_como"], "alerta")
        self.assertEqual(c.linhas(), [])

    def test_a_forma_critica_do_catalogo_nunca_entra_e_nao_volta_pela_soma(self):
        """O `ja_no_catalogo` com duas formas e uma crítica (que só sai como alerta): a crítica não tem linha, e a
        soma das outras não a revela (ela conta na `descoberta_candidato`)."""
        formas = [(v(1), "boa_pratica", "nenhum", gente(MESES[0], *range(1, 8))),
                  (v(2), "boa_pratica", "nenhum", gente(MESES[1], *range(8, 12))),
                  (v(3), "boa_pratica", "credencial", gente(MESES[2], 20, 21))]
        for liberado in (False, True):
            for k in KS:
                with self.subTest(liberado=liberado, k=k):
                    c = Cenario(G, formas, catalogo=True)
                    if liberado:
                        c.estado["alertas"]["pessoas_desde"] = [pessoa(i) for i in range(5)]
                    c.publicar(k)
                    self.assertEqual(c.grupo()["publicado_como"], "ja_no_catalogo")
                    self.assertEqual(c.grupo()["ocorrencias_sorteio"], 13)
                    self.assertNotIn(v(3), json.dumps(c.linhas()))
                    self.assertEqual({l["forma_tipo"] for l in c.linhas()}, {"variante"})
                    reab, _ = reabertas(c)
                    self.assertEqual(reab, set())
                    if k == 3:  # a v(1) e a v(2) passam do k, mas a menor sai junto com a crítica
                        janelas = {l["forma_id"]: l["suprimida"] for l in c.linhas() if l["recorte"] == "janela"}
                        self.assertEqual(janelas, {v(1): False, v(2): True})


class Apagar(unittest.TestCase):
    def test_o_apagar_tira_a_forma_da_conta_na_republicacao(self):
        restrito = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, restrito, ignore_errors=True)
        formas = [(G, "boa_pratica", "nenhum", gente(MESES[0], *range(1, 7))),
                  (v(1), "boa_pratica", "nenhum", gente(MESES[1], 7, 8, 9, 10)),
                  (v(2), "boa_pratica", "nenhum", gente(MESES[2], 11, 12, 13, 14, 15))]
        c = Cenario(G, formas)
        c.dest.pessoas = [{"pessoa_id": pessoa(i), "time_id": None} for i in range(1, 16)]
        d.gravar_estado(d.arquivo_do_estado(restrito), c.estado)
        d.republicar(restrito, c.dest, {"k_formas": 3}, sal=b"s")
        antes = {l["forma_id"]: l["ocorrencias_sorteio"] for l in c.linhas() if l["recorte"] == "janela"}
        self.assertEqual(antes, {G: 6, v(1): 4, v(2): 5})
        # a pessoa 7 pede para apagar: a ocorrência dela sai (o `DO_APAGAR`), e a republicação reconta
        c.dest.occ = {k: o for k, o in c.dest.occ.items() if o["pessoa_id"] != pessoa(7)}
        c.dest.pessoas = [p for p in c.dest.pessoas if p["pessoa_id"] != pessoa(7)]
        d.republicar(restrito, c.dest, {"k_formas": 3}, sal=b"s")
        depois = {l["forma_id"]: l["ocorrencias_sorteio"] for l in c.linhas() if l["recorte"] == "janela"}
        self.assertEqual(depois, {G: 6, v(1): 3, v(2): 5})
        self.assertEqual(c.grupo()["ocorrencias_sorteio"], 14)
        # mais duas: a v(1) fica com 1 pessoa, sem número, e a menor visível sai junto
        c.dest.occ = {k: o for k, o in c.dest.occ.items() if o["pessoa_id"] not in (pessoa(8), pessoa(9))}
        d.republicar(restrito, c.dest, {"k_formas": 3}, sal=b"s")
        depois = {l["forma_id"]: l["ocorrencias_sorteio"] for l in c.linhas() if l["recorte"] == "janela"}
        self.assertEqual(depois, {G: 6, v(1): None, v(2): None})
        # a última: a forma sem ocorrência sai da tabela (e da `descoberta_variante`)
        c.dest.occ = {k: o for k, o in c.dest.occ.items() if o["pessoa_id"] != pessoa(10)}
        d.republicar(restrito, c.dest, {"k_formas": 3}, sal=b"s")
        self.assertNotIn(v(1), json.dumps(c.dest.publicado))
        self.assertEqual({l["forma_id"] for l in c.linhas()}, {G, v(2)})


class Forma(unittest.TestCase):
    def test_o_k_so_endurece(self):
        self.assertEqual(d.k_formas(None), 3)
        self.assertEqual(d.k_formas({"k_formas": 5}), 5)
        for ruim in (2, 0, True, "3", 3.0, None):
            with self.assertRaises(ValueError, msg=repr(ruim)):
                d.k_formas({"k_formas": ruim})

    def test_as_colunas_sao_as_da_tabela_e_nenhuma_e_de_pessoa(self):
        self.assertEqual(tp.TABELAS["descoberta_forma"][0], d.COLUNAS_FORMA)
        self.assertEqual(tp.TABELAS["descoberta_forma"][1], ("grupo_id", "forma_id", "recorte", "mes_ref"))
        self.assertIn("descoberta_forma", tp.DESCOBERTA)
        self.assertNotIn("descoberta_forma", tp.DO_APAGAR + tp.TABELAS_CONSULTA + tp.DA_EMPRESA)
        nomes = {c for c, _ in d.COLUNAS_FORMA}
        for proibida in ("pessoa_id", "conversa_id", "candidato_id", "time_id", "time_id_no_momento", "ref", "refs",
                         "dia", "area"):
            self.assertNotIn(proibida, nomes)

    def test_a_linha_do_total_se_distingue_pelo_recorte_e_a_chave_nao_repete(self):
        c = Cenario(G, CASOS["um_mes_escondido"])
        c.publicar(3)
        chaves = [(l["grupo_id"], l["forma_id"], l["recorte"], l["mes_ref"]) for l in c.linhas()]
        self.assertEqual(len(chaves), len(set(chaves)))
        self.assertEqual({l["recorte"] for l in c.linhas()}, set(d.RECORTES_FORMA))
        janelas = [l for l in c.linhas() if l["recorte"] == "janela"]
        self.assertEqual({l["mes_ref"] for l in janelas}, {c.grupo()["ultimo_mes"]})
        self.assertTrue(all(l["pct_do_grupo"] is None for l in c.linhas() if l["recorte"] == "mes"))
        self.assertTrue(all(l["mes_ref"] is not None for l in c.linhas()))

    def test_o_dubleh_sqlite_grava_e_le_a_tabela(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        dest = sqlite.Adaptador({"arquivo": str(tmp / "d122.db"), "texto_livre": "nao"})
        dest.preparar()
        c = Cenario(G, CASOS["duas_formas_escondidas"])
        dest.gravar_ocorrencias_descoberta(c.dest.ocorrencias_descoberta())
        d.publicar(dest, c.estado, {}, {"k_formas": 3})
        lido = dest.descoberta_do_enablement()["descoberta_forma"]
        c.publicar(3)
        normal = lambda ls: sorted(json.dumps({k: (bool(x) if k == "suprimida" else x) for k, x in l.items()},  # noqa: E731
                                              sort_keys=True) for l in ls)
        self.assertEqual(normal(lido), normal(c.linhas()))
        self.assertTrue(any(l["suprimida"] for l in lido))


if __name__ == "__main__":
    unittest.main()

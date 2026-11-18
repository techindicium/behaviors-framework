"""M26, frente 3c: a guarda de privacidade dos agregados da empresa (`agregados.py`; painel §2.4). Nenhuma célula com
número tem menos de 5 pessoas elegíveis; `outros_times` fecha a conta; as contagens vão em faixa; `pessoas_com_aceite`
só na empresa; nenhuma tabela da empresa tem `pessoa_id` nem valor de 64 hexadecimais; o behavior em calibração sem
número; a medida é por pessoa (quem conversa muito não muda o número); o teto de 10; as frentes recusam campo fora da
lista. Tudo sobre dados inventados; nada de rede nem de relógio."""

from __future__ import annotations

import copy
import json
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "plataforma" / "pessoas"
sys.path.insert(0, str(PESSOAS))

import agregados  # noqa: E402
import catalogo  # noqa: E402
import contrato  # noqa: E402
import job  # noqa: E402
import tabelas_pessoas as tp  # noqa: E402
from adaptadores import sqlite  # noqa: E402
from fontes import sintetico  # noqa: E402

AGORA = "2026-12-01T06:00:00Z"
MES = "2026-11"
SAL = b"sal-de-teste-da-supressao"
HEX64 = re.compile(r"[0-9a-f]{64}")
B = "pessoa-confere-antes-de-usar"


def medido(cat=None) -> list[dict]:
    """O catálogo real com todos `medido` (o de hoje está todo em calibração)."""
    cat = copy.deepcopy(cat or catalogo.carregar())
    for c in cat:
        c["estado"] = "medido"
    return cat


CAT = catalogo.carregar()
CAT_MEDIDO = medido(CAT)


def sinteticas(semente=7, pessoas=60) -> dict:
    dados, recusadas = tp.linhas_da_carga(sintetico.gerar(semente, pessoas, conversas_max=30), AGORA, CAT_MEDIDO,
                                          "sintetico")
    assert recusadas == []
    return dados


class Montagem:
    """Linhas das tabelas individuais feitas à mão: cada gatilho numa conversa própria, dentro da janela."""

    def __init__(self):
        self.pessoas, self.conversas, self.ocorrencias, self.n = [], [], [], 0

    def pessoa(self, nome: str, time_id: str | None) -> str:
        pid = contrato.pessoa_id(nome, SAL)
        self.pessoas.append({"pessoa_id": pid, "aceite_ref": "sintetico", "time_id": time_id, "origem": "sintetico",
                             "carregado_em": AGORA})
        return pid

    def gatilhos(self, pid: str, praticou: int, oportunidade: int, behavior: str = B, conduzida: bool = False):
        for veredito in ["praticou"] * praticou + ["oportunidade"] * oportunidade:
            self.n += 1
            cid = contrato.conversa_id(f"conversa-{self.n}", SAL)
            dia = (date(2026, 9, 5) + timedelta(days=self.n % 80)).isoformat()
            self.conversas.append({"conversa_id": cid, "pessoa_id": pid, "dia": dia, "estado": "julgada",
                                   "fonte_tipo": "sintetico"})
            dim = next(c["dimensao"] for c in CAT if c["name"] == behavior)
            self.ocorrencias.append({"conversa_id": cid, "comportamento": behavior, "n": 1, "pessoa_id": pid,
                                     "dia": dia, "dimensao": dim, "veredito": veredito, "conduzida": conduzida})

    def tabelas(self) -> dict:
        return {"pessoa": self.pessoas, "conversa_julgada": self.conversas, "pessoa_ocorrencia": self.ocorrencias}


def time_de_seis() -> tuple[Montagem, list[str]]:
    """Um time de 6: três praticam B (3 de 3), três não (0 de 3). A taxa é 50."""
    m = Montagem()
    ids = [m.pessoa(f"pessoa-{i}", "time-a") for i in range(6)]
    for i, p in enumerate(ids):
        m.gatilhos(p, 3, 0) if i < 3 else m.gatilhos(p, 0, 3)
    return m, ids


def celula(agg: dict, grupo: str, item: str = B) -> dict:
    return next(l for l in agg["capacitacao_pratica"] if l["grupo"] == grupo and l["item"] == item)


class Grupos(unittest.TestCase):
    def pessoas(self, tamanhos: dict) -> list[dict]:
        return [{"pessoa_id": f"{t}-{i}", "time_id": None if t == "sem" else t}
                for t, n in tamanhos.items() for i in range(n)]

    def test_outros_puxa_o_menor_time_visivel(self):
        g = agregados.grupos(self.pessoas({"time-a": 7, "time-b": 6, "time-c": 2}))
        self.assertEqual({p for p, x in g.items() if x == agregados.OUTROS} >= {"time-b-0", "time-c-0"}, True)
        self.assertEqual(sorted(set(g.values())), ["outros_times", "time-a"])

    def test_no_empate_vai_o_primeiro_pelo_nome(self):
        g = agregados.grupos(self.pessoas({"time-b": 6, "time-a": 6, "sem": 1}))
        self.assertEqual(sorted(set(g.values())), ["outros_times", "time-b"])

    def test_outros_fecha_a_conta(self):
        """O total da empresa menos os times visíveis nunca dá de 1 a 4 (R2), em muitos tamanhos."""
        for semente in range(40):
            dados = tp.linhas_da_carga(sintetico.gerar(semente, 3 + semente % 37), AGORA, CAT, "sintetico")[0]
            g = agregados.grupos(dados["pessoa"])
            visiveis = {x for x in g.values() if x != agregados.OUTROS}
            resto = len(g) - sum(1 for x in g.values() if x in visiveis)
            with self.subTest(semente=semente):
                self.assertTrue(resto == 0 or resto >= agregados.K or not visiveis, (resto, visiveis))
                for t in visiveis:
                    self.assertGreaterEqual(sum(1 for x in g.values() if x == t), agregados.K)

    def test_sem_time_vai_para_outros(self):
        g = agregados.grupos(self.pessoas({"time-a": 5, "sem": 5}))
        self.assertEqual(sum(1 for x in g.values() if x == agregados.OUTROS), 5)


class Celulas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.agg = agregados.calcular(sinteticas(), CAT_MEDIDO, MES, AGORA)

    def test_nenhuma_celula_com_numero_abaixo_de_k(self):
        for l in self.agg["capacitacao_pratica"]:
            if l["suprimida"]:
                self.assertTrue(all(l[c] is None for c in ("pessoas_elegiveis", "pessoas_praticam", "taxa_pessoas",
                                                           "gatilhos_com_teto", "praticou_com_teto", "conduzidas")))
                self.assertIn(l["motivo_supressao"], agregados.MOTIVOS_SUPRESSAO)
            else:
                self.assertNotIn(l["pessoas_elegiveis"], (None, "<5"))
        for l in self.agg["capacitacao_nivel"]:
            self.assertEqual(l["pessoas"] is None, l["suprimida"])
            self.assertNotEqual(l["pessoas"], "<5")
        self.assertTrue(any(not l["suprimida"] for l in self.agg["capacitacao_pratica"]))

    def test_tres_pessoas_elegiveis_suprimem(self):
        m, ids = time_de_seis()
        for p in ids[3:]:
            m.ocorrencias = [o for o in m.ocorrencias if o["pessoa_id"] != p]
        c = celula(agregados.calcular(m.tabelas(), CAT_MEDIDO, MES, AGORA), "time-a")
        self.assertEqual((c["suprimida"], c["motivo_supressao"], c["taxa_pessoas"]), (True, "menos_de_k_pessoas", None))

    def test_faixas_de_contagem(self):
        casos = {0: "<5", 4: "<5", 5: "5-9", 9: "5-9", 10: "10-19", 19: "10-19", 20: "20", 137: "137"}
        self.assertEqual({n: agregados.faixa(n) for n in casos}, casos)
        for l in self.agg["capacitacao_pratica"] + self.agg["capacitacao_cobertura"] + self.agg["capacitacao_nivel"]:
            for col in ("pessoas_elegiveis", "pessoas_praticam", "pessoas_com_aceite", "pessoas_observadas",
                        "pessoas", "reavaliadas_trimestre"):
                v = l.get(col)
                self.assertTrue(v is None or v in ("<5", "5-9", "10-19") or (v.isdigit() and int(v) >= 20), (col, v))

    def test_aceite_so_na_empresa(self):
        for l in self.agg["capacitacao_cobertura"]:
            if l["recorte"] == agregados.EMPRESA:
                self.assertIsNotNone(l["pessoas_com_aceite"])
            else:
                self.assertIsNone(l["pessoas_com_aceite"])

    def test_sem_pessoa_id_nem_hex64(self):
        for nome in tp.DA_EMPRESA:
            self.assertNotIn("pessoa_id", [c for c, _ in tp.TABELAS[nome][0]])
        texto = json.dumps(self.agg)
        self.assertIsNone(HEX64.search(texto))
        for linhas in self.agg.values():
            for l in linhas:
                self.assertNotIn("pessoa_id", l)

    def test_colunas_sao_as_das_tabelas(self):
        frentes, _ = agregados.ler_frentes({"esquema": "frentes/1", "frentes": [FRENTE]}, CAT)
        agg = agregados.calcular(sinteticas(3, 20), CAT_MEDIDO, MES, AGORA, frentes, "frentes.json@teste")
        for nome, linhas in agg.items():
            self.assertTrue(linhas, nome)
            for l in linhas:
                self.assertEqual(list(l), [c for c, _ in tp.TABELAS[nome][0]], nome)

    def test_conversas_so_como_razao(self):
        """V1: a contagem de conversas é vaidade (§5); a cobertura só tem razões."""
        for nome in tp.DA_EMPRESA:
            for c, _ in tp.TABELAS[nome][0]:
                self.assertFalse(c.startswith("conversas"), (nome, c))

    def test_calibracao_sem_numero(self):
        agg = agregados.calcular(sinteticas(), CAT, MES, AGORA)
        for l in agg["capacitacao_pratica"]:
            self.assertEqual((l["suprimida"], l["motivo_supressao"], l["taxa_pessoas"]), (True, "em_calibracao", None))
            self.assertEqual(l["estado_medicao"], "em_calibracao")

    def test_dimensao_soma_so_os_medidos(self):
        m, _ = time_de_seis()
        cat = copy.deepcopy(CAT)
        dim = next(c["dimensao"] for c in cat if c["name"] == B)
        self.assertEqual(celula(agregados.calcular(m.tabelas(), cat, MES, AGORA), "time-a", dim)["motivo_supressao"],
                         "em_calibracao")
        for c in cat:
            c["estado"] = "medido" if c["name"] == B else c["estado"]
        d = celula(agregados.calcular(m.tabelas(), cat, MES, AGORA), "time-a", dim)
        self.assertEqual((d["estado_medicao"], d["taxa_pessoas"]), ("medido", 50))


class PorPessoa(unittest.TestCase):
    def test_quem_conversa_muito_nao_muda_o_numero(self):
        m, ids = time_de_seis()
        base = celula(agregados.calcular(m.tabelas(), CAT_MEDIDO, MES, AGORA), "time-a")
        self.assertEqual((base["pessoas_elegiveis"], base["taxa_pessoas"]), ("5-9", 50))
        m.gatilhos(ids[0], 100, 0)  # quem já pratica, conversando muito
        m.gatilhos(ids[5], 0, 100)  # quem não pratica, conversando muito
        depois = celula(agregados.calcular(m.tabelas(), CAT_MEDIDO, MES, AGORA), "time-a")
        self.assertEqual(depois["taxa_pessoas"], 50)
        self.assertEqual(depois["pessoas_praticam"], base["pessoas_praticam"])

    def test_teto_de_10_e_r4(self):
        m, ids = time_de_seis()
        base = celula(agregados.calcular(m.tabelas(), CAT_MEDIDO, MES, AGORA), "time-a")
        self.assertIsNone(base["gatilhos_com_teto"])  # 18 conversas: menos de 20 (R4)
        m.gatilhos(ids[0], 100, 0)
        c = celula(agregados.calcular(m.tabelas(), CAT_MEDIDO, MES, AGORA), "time-a")
        # 10 (teto) da que conversa muito + 3 de cada uma das outras 5
        self.assertEqual((c["gatilhos_com_teto"], c["praticou_com_teto"]), (25, 16))

    def test_conduzida_fica_fora_e_conta_a_parte(self):
        m, ids = time_de_seis()
        m.gatilhos(ids[5], 50, 0, conduzida=True)
        c = celula(agregados.calcular(m.tabelas(), CAT_MEDIDO, MES, AGORA), "time-a")
        self.assertEqual((c["taxa_pessoas"], c["conduzidas"]), (50, 50))

    def test_fora_da_janela_nao_conta(self):
        m, ids = time_de_seis()
        for o in m.ocorrencias:
            if o["pessoa_id"] == ids[0]:
                o["dia"] = "2026-06-01"
        c = celula(agregados.calcular(m.tabelas(), CAT_MEDIDO, MES, AGORA), "time-a")
        self.assertEqual((c["pessoas_elegiveis"], c["taxa_pessoas"]), ("5-9", 40))


FRENTE = {"frente_id": "oficina-conferencia", "tipo": "workshop", "alvo_tipo": "dimensao", "alvo": "verificar",
          "times": ["time-ficticio-1"], "inicio": "2026-08-01", "fim": "2026-08-31", "situacao": "concluida"}


class Frentes(unittest.TestCase):
    def ler(self, *frentes):
        return agregados.ler_frentes({"esquema": "frentes/1", "frentes": list(frentes)}, CAT)

    def test_frente_valida(self):
        validas, recusadas = self.ler(FRENTE)
        self.assertEqual((len(validas), recusadas), (1, 0))

    def test_campo_fora_da_lista_recusa_a_frente_inteira(self):
        for extra in ({"participantes": ["alguem"]}, {"facilitador": "alguem"}, {"nota": ""}):
            with self.subTest(extra=list(extra)):
                validas, recusadas = self.ler(FRENTE, {**FRENTE, "frente_id": "outra", **extra})
                self.assertEqual(([f["frente_id"] for f in validas], recusadas), (["oficina-conferencia"], 1))

    def test_valores_fora_do_formato(self):
        ruins = [{**FRENTE, "tipo": "palestra"}, {**FRENTE, "alvo": "pessoa-nao-existe", "alvo_tipo": "comportamento"},
                 {**FRENTE, "inicio": "2026-09-01"}, {**FRENTE, "times": []}, {**FRENTE, "times": ["Time A"]},
                 {**FRENTE, "alvo_tipo": "nenhum"}, {k: v for k, v in FRENTE.items() if k != "situacao"}]
        self.assertEqual(self.ler(*ruins), ([], len(ruins)))

    def test_arquivo_fora_do_esquema(self):
        with self.assertRaises(ValueError):
            agregados.ler_frentes({"frentes": [FRENTE]}, CAT)
        with self.assertRaises(ValueError):
            agregados.ler_frentes({"esquema": "frentes/1", "frentes": [], "pessoas": []}, CAT)

    def test_uma_linha_por_time_sem_pessoa(self):
        validas, _ = self.ler({**FRENTE, "times": ["time-ficticio-2", "time-ficticio-1"]})
        linhas = agregados.calcular({"pessoa": []}, CAT, MES, AGORA, validas, None)["capacitacao_frente"]
        self.assertEqual([l["time_id"] for l in linhas], ["time-ficticio-1", "time-ficticio-2"])


class MesRef(unittest.TestCase):
    def test_mes_e_ultimo_dia(self):
        self.assertEqual(agregados.fim_do_mes("2026-02"), date(2026, 2, 28))
        self.assertEqual(agregados.fim_do_mes("2026-11-30"), date(2026, 11, 30))
        for ruim in ("2026-11-29", "2026-13", "nov"):
            with self.assertRaises(ValueError):
                agregados.fim_do_mes(ruim)
        self.assertEqual(agregados.meses_antes(date(2026, 2, 28), 3), date(2025, 11, 30))


class SobreOdubleSqlite(unittest.TestCase):
    """Os agregados sobre o que a carga da 1c grava no dublê: as tabelas da empresa existem e as linhas cabem nelas."""

    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.pasta, ignore_errors=True)

    def test_da_carga_ao_agregado(self):
        arquivo = self.pasta / "t.db"
        job.rodar(sqlite.Adaptador({"arquivo": arquivo, "texto_livre": "nao"}), sintetico_sp="7:40", em="2026-11-30",
                  carregado_em=AGORA)
        c = sqlite3.connect(str(arquivo))
        try:
            lidas = {}
            for nome in ("pessoa", "conversa_julgada", "pessoa_ocorrencia"):
                cols = [n for n, _ in tp.TABELAS[nome][0]]
                lidas[nome] = [dict(zip(cols, r)) for r in c.execute(f"SELECT {', '.join(cols)} FROM {nome}")]
            existentes = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        finally:
            c.close()
        self.assertTrue(set(tp.DA_EMPRESA) <= existentes)
        agg = agregados.calcular(lidas, CAT_MEDIDO, MES, AGORA)
        self.assertEqual(agg["capacitacao_cobertura"][0]["pessoas_com_aceite"], "40")
        self.assertTrue(any(not l["suprimida"] for l in agg["capacitacao_pratica"]))
        self.assertIsNone(HEX64.search(json.dumps(agg)))


if __name__ == "__main__":
    unittest.main()

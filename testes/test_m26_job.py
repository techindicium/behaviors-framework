"""M26, frente 3b, etapa 2: as partes novas do job (`job.py`) no dublê SQLite, com dados inventados.

- o cadastro é dono da `pessoa`, e a conversa de quem está fora dele fica fora (`fora_do_cadastro`);
- a coleta: só a conversa fechada há 24 horas, a marca anda, a idempotência pelo par de versões, a fonte que falha
  (F3: texto fixo, sem identidade, e a marca não anda), o teto e o orçamento;
- o apagar: as tabelas, o armazenamento restrito e a volta pela entrada em duas rodadas depois do pedido;
- os agregados recalculados do que a tabela tem, sem quem saiu do cadastro ou pediu para apagar (R2);
- a retenção pelo nome da pasta; a consulta individual (o registro antes da leitura, a falha fechada); o modo manual.
Nada usa a rede nem o relógio."""

from __future__ import annotations

import json
import shutil
import socket
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "plataforma" / "pessoas"
sys.path.insert(0, str(PESSOAS))

import agregados  # noqa: E402
import cadastro as cadastro_mod  # noqa: E402
import catalogo  # noqa: E402
import contrato  # noqa: E402
import job  # noqa: E402
import tabelas_pessoas as tp  # noqa: E402
from adaptadores import sqlite  # noqa: E402
from fontes import interface  # noqa: E402
from fontes import sintetico  # noqa: E402

SAL = b"sal-de-teste-do-job"
EM = "2026-11-30"
AGORA = "2026-11-30T09:00:00Z"  # fechadas_ate = 2026-11-29T09:00:00Z
A = "pessoa-a@exemplo.invalid"
B = "pessoa-b@exemplo.invalid"
PA, PB = contrato.pessoa_id(A, SAL), contrato.pessoa_id(B, SAL)


def pessoa(identidade, apagar=None, time_id="time-1", desde="2026-10-01T12:00:00Z"):
    return {"identidade": identidade, "outras": [], "time_id": time_id, "desde": desde, "apagar": apagar}


class Cadastro(cadastro_mod.Cadastro):
    def __init__(self, *pessoas):
        self.pessoas = list(pessoas)

    def ler(self):
        return [dict(a) for a in self.pessoas]


class Fonte(interface.Fonte):
    NOME = "duble"
    TIPO = "conversa_pronta"
    FILTRA_POR_USUARIO = "sim"

    def __init__(self, sessoes, quebra=None):
        self.sessoes, self.quebra = sessoes, quebra

    def listar_sessoes(self, janela, identidades):
        if self.quebra:
            raise self.quebra
        listadas = {i.lower() for i in identidades}
        return [{k: s[k] for k in ("sessao", "identidade", "superficie", "inicio", "fim")} for s in self.sessoes
                if s["identidade"].lower() in listadas]

    def buscar_conversa(self, sessao):
        s = next(s for s in self.sessoes if s["sessao"] == sessao)
        return [{"esquema": "conversa/1", "chave": {"janela": {"inicio": s["inicio"]}}, "avisos": []},
                {"id": "E0001", "tipo": "mensagem_pessoa", "em": s["inicio"], "texto": "Quero um resumo semanal."}]


def sessao(n, identidade, fim="2026-11-28T10:00:00Z"):
    return {"sessao": f"sessao-{n}", "identidade": identidade, "superficie": "code", "inicio": "2026-11-28T09:00:00Z",
            "fim": fim}


def consolidado_de_a_e_b():
    """Um consolidado sintético de duas pessoas, com os pseudônimos de A e de B no lugar dos sintéticos."""
    linhas = sintetico.gerar(5, 2)
    p1, p2 = sorted({l["pessoa_id"] for l in linhas})
    troca = {p1: PA, p2: PB}
    for l in linhas:
        l["pessoa_id"] = troca[l["pessoa_id"]]
    return linhas


def sem_rede(*a, **k):
    raise AssertionError("o job tentou usar a rede")


class Base(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.arquivo = self.pasta / "t.db"
        self.restrito = self.pasta / "restrito"
        p = mock.patch.object(socket, "socket", sem_rede)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(shutil.rmtree, self.pasta, True)

    def destino(self):
        return sqlite.Adaptador({"arquivo": self.arquivo, "texto_livre": "nao"})

    def rodar(self, **k):
        k.setdefault("carregado_em", AGORA)
        return job.rodar(self.destino(), em=EM, sal=SAL, restrito=self.restrito, **k)

    def consulta(self, sql, parametros=()):
        c = sqlite3.connect(str(self.arquivo))
        try:
            return c.execute(sql, parametros).fetchall()
        finally:
            c.close()

    def entrada(self, linhas, nome="e.jsonl"):
        return contrato.gravar_jsonl(linhas, self.pasta / nome)


class CadastroDonoDaPessoa(Base):
    def test_o_cadastro_grava_a_pessoa_e_recusa_quem_esta_fora(self):
        r = self.rodar(cadastro=Cadastro(pessoa(A)), entrada=self.entrada(consolidado_de_a_e_b()))
        self.assertEqual(self.consulta("SELECT pessoa_id, origem_cadastro, observada_desde, time_id FROM pessoa"),
                         [(PA, "instalacao", "2026-10-01", "time-1")])
        self.assertEqual({p for (p,) in self.consulta("SELECT DISTINCT pessoa_id FROM conversa_julgada")}, {PA})
        self.assertEqual({t for (t,) in self.consulta("SELECT DISTINCT time_id_no_momento FROM conversa_julgada")},
                         {"time-1"})
        motivos = r["fontes"]["entrada"]["motivos"]
        self.assertGreater(motivos["fora_do_cadastro"], 0)
        self.assertNotIn(PB, json.dumps(r))
        self.assertEqual(r["cadastro"]["no_escopo"], 1)

    def test_sem_cadastro_que_se_leia_nada_entra(self):
        class Quebrado(cadastro_mod.Cadastro):
            def ler(self):
                raise cadastro_mod.CadastroRecusado(f"{A} sem time")

        r = self.rodar(cadastro=Quebrado(), entrada=self.entrada(consolidado_de_a_e_b()), fontes=[Fonte([])])
        self.assertEqual(r["falhas"]["cadastro"], "CadastroRecusado")
        self.assertNotIn("entrada", r["fontes"])
        self.assertNotIn("coleta", r)
        self.assertEqual(self.consulta("SELECT COUNT(*) FROM conversa_julgada"), [(0,)])
        self.assertNotIn(A, json.dumps(r))

    def test_sem_sal_no_ambiente_falha_fechado(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            r = job.rodar(self.destino(), em=EM, carregado_em=AGORA, cadastro=Cadastro(pessoa(A)),
                          entrada=self.entrada(consolidado_de_a_e_b()))
        self.assertEqual(r["falhas"]["cadastro"], "CadastroRecusado")
        self.assertEqual(self.consulta("SELECT COUNT(*) FROM pessoa"), [(0,)])


class Coleta(Base):
    def test_so_a_fechada_ha_24_horas_e_a_marca_anda(self):
        f = Fonte([sessao(1, A), sessao(2, A, fim="2026-11-29T20:00:00Z"), sessao(3, B)])
        r = self.rodar(cadastro=Cadastro(pessoa(A)), fontes=[f])
        resumo = r["coleta"]["fontes"]["coleta:duble"]
        self.assertEqual((resumo["abertas"], r["coleta"]["para_o_juiz"]), (1, 1))
        self.assertEqual(self.destino().ultima_marca("coleta:duble"), "2026-11-29T09:00:00Z")
        arquivos = sorted(p.relative_to(self.restrito).as_posix() for p in self.restrito.rglob("*.jsonl"))
        self.assertEqual(arquivos, [f"conversas/2026-11-30/{PA}/{contrato.conversa_id('sessao-1', SAL)}.jsonl"])
        conteudo = (self.restrito / arquivos[0]).read_bytes()
        self.assertNotIn(b"\r\n", conteudo)
        self.assertNotIn(A.encode(), conteudo)
        # Y1: nenhuma linha por rodada; o uso vai ao total do mês, no restrito
        self.assertEqual(self.consulta("SELECT COUNT(*) FROM capacitacao_carga_custo"), [(0,)])
        self.assertEqual(r["custo"]["acumulada_em"], "2026-11-01")

    def test_a_conversa_ja_julgada_com_as_mesmas_versoes_nao_volta(self):
        cid = contrato.conversa_id("sessao-1", SAL)
        dados, _ = tp.linhas_da_carga(sintetico.gerar(5, 1), AGORA, catalogo.carregar(None), "x")
        linha = dict(dados["conversa_julgada"][0], conversa_id=cid, pessoa_id=PA, versao_juiz=job.VERSAO_JUIZ)
        self.destino().preparar()
        self.destino().gravar("x", "m", AGORA, {"conversa_julgada": [linha]}, [])
        r = self.rodar(cadastro=Cadastro(pessoa(A)), fontes=[Fonte([sessao(1, A)])])
        self.assertEqual((r["coleta"]["fontes"]["coleta:duble"]["ja_julgadas"], r["coleta"]["para_o_juiz"]), (1, 0))
        r = self.rodar(cadastro=Cadastro(pessoa(A)), fontes=[Fonte([sessao(1, A)])], rejulgar=True)
        self.assertEqual(r["coleta"]["para_o_juiz"], 1)

    def test_o_rejulgar_recua_a_coleta_a_janela_inteira(self):
        # auditoria 0.12.2, pessoas-7: sem o rejulgar, a coleta parte da marca; com ele, da janela inteira
        class Anota(Fonte):
            def listar_sessoes(self, janela, identidades):
                self.janelas.append(janela["inicio"])
                return super().listar_sessoes(janela, identidades)
        self.destino().preparar()
        self.destino().gravar("coleta:duble", "2026-11-29T09:00:00Z", AGORA, {}, [])
        normal = Anota([sessao(1, A)])
        normal.janelas = []
        self.rodar(cadastro=Cadastro(pessoa(A)), fontes=[normal])
        self.assertEqual(normal.janelas, ["2026-11-29T09:00:00Z"])
        de_novo = Anota([sessao(1, A)])
        de_novo.janelas = []
        self.rodar(cadastro=Cadastro(pessoa(A)), fontes=[de_novo], rejulgar=True)
        self.assertEqual(de_novo.janelas, ["2026-10-30T09:00:00Z"])  # 30 dias antes das fechadas

    def test_a_fonte_que_falha_nao_anda_e_nao_mostra_a_mensagem(self):
        class Outra(Fonte):
            NOME = "outra"
        quebrada = Fonte([sessao(1, A)], quebra=RuntimeError(f"timeout ao ler {A} na sessao-1"))
        r = self.rodar(cadastro=Cadastro(pessoa(A)), fontes=[quebrada, Outra([sessao(2, A)])])
        falha = r["coleta"]["fontes"]["coleta:duble"]
        self.assertEqual(falha, {"falha": "RuntimeError", "detalhe": job.FALHA_DA_FONTE})
        self.assertEqual(r["falhas_das_fontes"], ["coleta:duble"])
        self.assertNotIn(A, json.dumps(r, ensure_ascii=False))
        self.assertNotIn("sessao-1", json.dumps(r, ensure_ascii=False))
        self.assertIsNone(self.destino().ultima_marca("coleta:duble"))
        self.assertEqual(self.destino().ultima_marca("coleta:outra"), "2026-11-29T09:00:00Z")
        self.assertEqual(r["coleta"]["para_o_juiz"], 1)

    def test_sem_cadastro_a_coleta_nao_roda(self):
        r = self.rodar(fontes=[Fonte([sessao(1, A)])])
        self.assertIn("coleta", r["falhas"])
        self.assertFalse(self.restrito.exists())


CINCO = [f"pessoa-{i}@exemplo.invalid" for i in range(5)]
PRECOS = {"esquema": "precos/1", "versao": 2, "vigencia": "2026-11-01", "origem": "api", "moeda": "USD",
          "cambio_brl": 5.0, "modelos": {"modelo-a": {"entrada": 3, "saida": 15, "cache_lido": 0.3,
                                                      "cache_gravado_5m": 3.75, "cache_gravado_1h": 6}}}
USO = [{"dimensao": "d1", "modelo": "modelo-a", "chamadas": 5, "tokens_entrada": 1_000_000, "tokens_saida": 0,
        "tokens_cache_lido": 0, "tokens_cache_gravado_5m": 0, "tokens_cache_gravado_1h": 0}]


class Custo(Base):
    """3b-custo (D106; X2, X5 e Y1 da 7a): nenhuma linha por rodada; o mês sai fechado, com k = 5, e congela."""

    def rodar_cinco(self, **k):
        f = Fonte([sessao(i, p) for i, p in enumerate(CINCO)])
        return self.rodar(cadastro=Cadastro(*(pessoa(p) for p in CINCO)), fontes=[f], **k)

    def linhas(self, onde="1 = 1"):
        cols = "mes, etapa, origem_uso, pessoas, conversas, modelo, tokens_entrada, custo_usd"
        return self.consulta(f"SELECT {cols} FROM capacitacao_carga_custo WHERE {onde} ORDER BY etapa, origem_uso")

    def test_y1_a_rodada_nao_grava_linha_so_soma_ao_mes(self):
        r = self.rodar_cinco()
        self.assertEqual(self.linhas(), [])
        self.assertEqual(r["custo"]["acumulada_em"], "2026-11-01")
        self.rodar(carregado_em="2026-12-08T09:00:00Z")
        self.assertEqual(self.linhas(), [("2026-11-01", "coleta", "contagem", "5-9", 5, "nenhum", None, None),
                                         ("2026-11-01", "juiz", "sem_uso", "5-9", None, "desconhecido", None, None)])

    def test_y1_nenhuma_combinacao_das_linhas_devolve_a_rodada_retida(self):
        """O ataque da Y1: muitas rodadas grandes e uma de uma pessoa no mesmo mês. Só o total sai."""
        import custo_rodada
        uso = [{"dimensao": "d1", "modelo": "modelo-a", "tokens_entrada": 70_000}]
        for dia in range(1, 21):
            custo_rodada.acumular(self.restrito, f"2026-11-{dia:02d}T09:00:00Z", [f"g{i}" for i in range(6)],
                                  {"conversas": 6}, uso)
        custo_rodada.acumular(self.restrito, "2026-11-25T09:00:00Z", ["sozinha"], {"conversas": 1}, uso)
        self.rodar(carregado_em="2026-12-08T09:00:00Z")
        linhas = self.consulta("SELECT carregado_em, etapa, conversas, tokens_entrada FROM capacitacao_carga_custo "
                               "ORDER BY etapa")
        self.assertEqual(linhas, [("2026-12-08T09:00:00Z", "coleta", 121, None),
                                  ("2026-12-08T09:00:00Z", "juiz", None, 21 * 70_000)])

    def test_mes_com_menos_de_cinco_pessoas_suprime_tudo_tambem_a_contagem(self):
        import custo_rodada
        custo_rodada.acumular(self.restrito, "2026-11-10T09:00:00Z", ["p1", "p2"], {"conversas": 3},
                              [{"dimensao": "d1", "modelo": "modelo-a", "tokens_entrada": 100}])
        self.rodar(carregado_em="2026-12-08T09:00:00Z")
        self.assertEqual(self.linhas(), [("2026-11-01", "coleta", "contagem", "<5", None, "nenhum", None, None),
                                         ("2026-11-01", "juiz", "modelo", "<5", None, "modelo-a", None, None)])

    def test_sem_restrito_nao_ha_custo(self):
        f = Fonte([sessao(i, p) for i, p in enumerate(CINCO)])
        r = job.rodar(self.destino(), em=EM, sal=SAL, carregado_em=AGORA, restrito=None,
                      cadastro=Cadastro(*(pessoa(p) for p in CINCO)), fontes=[f])
        self.assertTrue(r["custo"]["sem_restrito"])
        self.assertEqual(self.linhas(), [])

    def test_o_mes_sai_fechado_uma_vez_e_sem_quem(self):
        from monitoramento import custo as preco
        precos = preco.conferir_precos(PRECOS)
        self.rodar_cinco(uso_do_modelo=USO, precos=precos)
        self.rodar(carregado_em="2026-12-07T09:00:00Z", precos=precos)  # antes da folga: o mês não sai
        self.assertEqual(self.linhas(), [])
        self.rodar(carregado_em="2026-12-08T09:00:00Z", precos=precos)
        mes = self.linhas()
        self.assertEqual([m[1:] for m in mes], [("coleta", "contagem", "5-9", 5, "nenhum", None, None),
                                                ("juiz", "modelo", "5-9", None, "modelo-a", 1_000_000, 3.0)])
        self.rodar(carregado_em="2026-12-09T09:00:00Z", precos=precos)  # congelado: não volta a sair
        self.assertEqual(self.linhas(), mes)
        guardado = (self.restrito / "custo" / "2026-11.json").read_bytes().decode("utf-8")
        self.assertNotIn(contrato.pessoa_id(CINCO[0], SAL), guardado)
        # a rodada que cai num mês já publicado vai ao seguinte, marcada
        self.rodar_cinco(carregado_em="2026-11-30T10:00:00Z", rejulgar=True)
        self.assertEqual(json.loads((self.restrito / "custo" / "2026-12.json").read_bytes())["atrasado"], True)

    def test_o_apagar_tira_a_pessoa_do_total_aberto(self):
        import custo_rodada
        self.rodar_cinco()
        pid = contrato.pessoa_id(CINCO[0], SAL)
        self.assertEqual(custo_rodada.tirar_pessoas(self.restrito, {pid}), 1)
        self.assertNotIn(pid, (self.restrito / "custo" / "2026-11.json").read_bytes().decode("utf-8"))

    def test_c4_nenhum_custo_por_pessoa_conversa_ou_dia(self):
        colunas = {c for c, _ in tp.TABELAS["capacitacao_carga_custo"][0]}
        self.assertFalse(colunas & {"pessoa_id", "conversa_id", "time_id", "time_id_no_momento", "dia", "dimensao",
                                    "periodo"})
        julgada = {c for c, _ in tp.TABELAS["conversa_julgada"][0]}
        self.assertFalse({c for c in julgada if c.startswith(("tokens", "custo"))})
        for t, (cols, _) in tp.TABELAS.items():
            if t != "capacitacao_carga_custo":
                self.assertFalse({c for c, _ in cols if c.startswith("custo")}, t)

    def test_n8_toda_tabela_com_pessoa_id_esta_no_apagar(self):
        com_pessoa = {t for t, (cols, _) in tp.TABELAS.items() if "pessoa_id" in {c for c, _ in cols}}
        self.assertEqual(com_pessoa, set(tp.DO_APAGAR))


class TetoEOrcamento(Base):
    def test_teto_por_pessoa_e_orcamento_pela_ordem_do_id(self):
        cs = [{"pessoa_id": p, "conversa_id": f"{p}-{i}"} for p in ("p1", "p2") for i in range(3)]
        ficam, teto, orc = job.aplicar_teto(list(reversed(cs)), 2, None)
        self.assertEqual([c["conversa_id"] for c in ficam], ["p1-0", "p1-1", "p2-0", "p2-1"])
        self.assertEqual((teto, orc), (2, 0))
        ficam, teto, orc = job.aplicar_teto(cs, 2, 3)
        self.assertEqual(([c["conversa_id"] for c in ficam], teto, orc), (["p1-0", "p1-1", "p2-0"], 2, 1))

    def test_o_job_conta_o_que_ficou_de_fora(self):
        f = Fonte([sessao(i, A) for i in range(4)] + [sessao(9, B)])
        r = self.rodar(cadastro=Cadastro(pessoa(A), pessoa(B, time_id="time-2")), fontes=[f],
                       config={"teto_por_pessoa": 2, "orcamento_conversas": 2})
        self.assertEqual((r["coleta"]["para_o_juiz"], r["coleta"]["fora_por_teto"], r["coleta"]["fora_por_orcamento"]),
                         (2, 2, 1))
        # Y1: duas pessoas; as contagens vão só ao total do mês, e saem quando ele fechar (suprimidas, < 5)
        self.assertEqual(self.consulta("SELECT COUNT(*) FROM capacitacao_carga_custo"), [(0,)])
        self.rodar(carregado_em="2026-12-08T09:00:00Z")
        self.assertEqual(self.consulta("SELECT mes, pessoas, conversas, fora_por_teto FROM "
                                       "capacitacao_carga_custo WHERE origem_uso = 'contagem'"),
                         [("2026-11-01", "<5", None, None)])

    def test_configuracao_errada_falha_antes_de_gravar(self):
        for errado in ({"teto_por_pessoa": 0}, {"orcamento_conversas": -1}, {"retencao": {"conversas_dias": 0}}):
            with self.subTest(errado), self.assertRaises(ValueError):
                self.rodar(config=errado)
        self.assertFalse(self.arquivo.exists())


class Apagar(Base):
    def arquivos_no_restrito(self, pessoa):
        for parte, nome in (("conversas", "c.jsonl"), ("consultas", "a.json")):
            pasta = self.restrito / parte / "2026-11-29" / pessoa
            pasta.mkdir(parents=True)
            (pasta / nome).write_bytes(b"{}\n")

    def test_o_apagar_tira_tudo_e_a_pessoa_nao_volta_pela_entrada(self):
        entrada = self.entrada(consolidado_de_a_e_b())
        self.rodar(entrada=entrada)  # a fase 1, sem cadastro: as duas entram
        self.assertEqual(len(self.consulta("SELECT * FROM conversa_julgada WHERE pessoa_id = ?", (PB,))) > 0, True)
        self.arquivos_no_restrito(PA)
        self.arquivos_no_restrito(PB)
        pedido = Cadastro(pessoa(A), pessoa(B, apagar="2026-11-29"))
        for i, (quando, reler) in enumerate((("2026-12-01T09:00:00Z", False), ("2026-12-02T09:00:00Z", True))):
            r = self.rodar(cadastro=pedido, entrada=entrada, carregado_em=quando, reler=reler)
            for t in tp.INDIVIDUAIS:
                self.assertEqual(self.consulta(f"SELECT COUNT(*) FROM {t} WHERE pessoa_id = ?", (PB,)), [(0,)], t)
            self.assertEqual(r["cadastro"]["pedidos_de_apagar_executados"], 1 - i)
        restam = sorted(p.relative_to(self.restrito).as_posix() for p in self.restrito.rglob("*") if p.is_file())
        # 3e e pessoas-1: a lista da descoberta guarda só as conversas que já tiveram a vez e ainda estão no
        # restrito, sem pessoa; a `c` não foi julgada nem tem sinal, então segue candidata (a lista fica vazia)
        self.assertEqual(restam, [f"consultas/2026-11-29/{PA}/a.json", f"conversas/2026-11-29/{PA}/c.jsonl",
                                  "descoberta/vistas.txt"])
        self.assertEqual((self.restrito / "descoberta" / "vistas.txt").read_bytes(), b"")
        registro = self.consulta("SELECT pedido_em, executado_em, expurgo_ate FROM capacitacao_exclusao_registro")
        self.assertEqual(registro, [("2026-11-29", "2026-12-01T09:00:00Z", "2026-12-01T09:00:00Z")])
        self.assertNotEqual(self.consulta("SELECT COUNT(*) FROM conversa_julgada WHERE pessoa_id = ?", (PA,)), [(0,)])


class ComHistorico(sqlite.Adaptador):
    """O dublê SQLite fingindo uma plataforma com histórico de 168 h: anota cada limpeza."""
    guarda_historico = True
    retencao_historico_horas = 168

    def __init__(self, config, limpezas):
        super().__init__(config)
        self.limpezas = limpezas

    def limpar_historico(self, tabelas):
        self.limpezas.append(list(tabelas))


class Expurgo(Base):
    """B2-b.2 da 7a: a limpeza segue o registro do apagar, e não o cadastro; a confirmação só depois da retenção."""

    def setUp(self):
        super().setUp()
        self.limpezas = []

    def destino(self):
        return ComHistorico({"arquivo": self.arquivo, "texto_livre": "nao"}, self.limpezas)

    def apagar_b(self):
        self.rodar(entrada=self.entrada(consolidado_de_a_e_b()))
        pedido = Cadastro(pessoa(A), pessoa(B, apagar="2026-11-29"))
        r = self.rodar(cadastro=pedido, carregado_em="2026-12-01T09:00:00Z")
        self.assertEqual(r["cadastro"]["pedidos_de_apagar_executados"], 1)
        (ate, confirmado), = self.consulta("SELECT expurgo_ate, expurgo_confirmado_em FROM "
                                           "capacitacao_exclusao_registro")
        self.assertEqual((ate, confirmado), ("2026-12-09T09:00:00Z", None))
        self.assertEqual(r["expurgo"], {"pendentes": 1, "confirmados": 0, "retencao_horas": 168})
        return len(self.do_registro())

    def do_registro(self):
        """As limpezas que seguem o registro do apagar (com tabela individual); a das derivadas é de toda rodada."""
        return [l for l in self.limpezas if set(l) & set(tp.INDIVIDUAIS)]

    def test_a_pessoa_tirada_do_cadastro_segue_sendo_limpa_ate_a_confirmacao(self):
        antes = self.apagar_b()
        sem_b = Cadastro(pessoa(A))  # o admin tirou a pessoa do cadastro
        r = self.rodar(cadastro=sem_b, carregado_em="2026-12-05T09:00:00Z")
        self.assertEqual(r["expurgo"]["pendentes"], 1)
        self.assertEqual(len(self.do_registro()), antes + 1)
        r = self.rodar(cadastro=sem_b, carregado_em="2026-12-08T09:00:00Z")  # 168 h depois do apagar
        self.assertEqual(r["expurgo"]["confirmados"], 1)
        self.assertEqual(self.consulta("SELECT expurgo_confirmado_em FROM capacitacao_exclusao_registro"),
                         [("2026-12-08T09:00:00Z",)])
        depois = len(self.do_registro())
        r = self.rodar(cadastro=sem_b, carregado_em="2026-12-09T09:00:00Z")
        self.assertEqual((r["expurgo"], len(self.do_registro())), ({"pendentes": 0, "confirmados": 0}, depois))

    def test_o_apagar_limpa_o_historico_das_derivadas_e_a_rodada_tambem(self):
        """Fase 7 ("limpar e atrasar"): a descoberta e os agregados com mês não têm `pessoa_id`, mas a conta deles
        contava a pessoa. O apagar os põe no registro e na limpeza; e toda rodada limpa o histórico deles, para a versão
        de antes de cada publicação sumir com a retenção."""
        self.apagar_b()
        (afetadas,), = self.consulta("SELECT tabelas_afetadas FROM capacitacao_exclusao_registro")
        for t in tp.DERIVADAS_DA_PESSOA:
            self.assertIn(t, afetadas.split(","))
        # a limpeza do próprio apagar já leva as derivadas
        self.assertTrue(any(set(tp.INDIVIDUAIS) & set(l) and set(tp.DERIVADAS_DA_PESSOA) <= set(l)
                            for l in self.limpezas))
        # a rodada depois da confirmação, sem pedido pendente, ainda limpa as derivadas
        self.rodar(carregado_em="2027-01-02T09:00:00Z")
        n = len(self.limpezas)
        r = self.rodar(carregado_em="2027-01-03T09:00:00Z")
        self.assertEqual(r["expurgo"], {"pendentes": 0, "confirmados": 0})
        self.assertEqual(self.limpezas[n:], [list(tp.DERIVADAS_DA_PESSOA)])
        self.assertEqual(r["historico_derivadas"], len(tp.DERIVADAS_DA_PESSOA))

    def test_a_carga_pausada_confirma_quando_volta(self):
        self.apagar_b()
        # a carga ficou parada um mês: a confirmação é a da primeira limpeza depois de voltar, e não a estimativa
        r = self.rodar(carregado_em="2027-01-02T09:00:00Z")
        self.assertEqual(r["expurgo"]["confirmados"], 1)
        self.assertEqual(self.consulta("SELECT expurgo_ate, expurgo_confirmado_em FROM capacitacao_exclusao_registro"),
                         [("2026-12-09T09:00:00Z", "2027-01-02T09:00:00Z")])

    def sem_a_marca(self):
        """Finge a rodada que caiu entre o registro e o fim dos DELETE: o registro fica sem `linhas_apagadas_em`."""
        c = sqlite3.connect(str(self.arquivo))
        try:
            c.execute("UPDATE capacitacao_exclusao_registro SET linhas_apagadas_em = NULL")
            c.commit()
        finally:
            c.close()

    def test_o_apagar_marca_as_linhas_apagadas(self):
        self.apagar_b()
        self.assertEqual(self.consulta("SELECT linhas_apagadas_em FROM capacitacao_exclusao_registro"),
                         [("2026-12-01T09:00:00Z",)])

    def test_b5_fora_do_cadastro_sem_a_marca_nao_confirma_e_falha(self):
        """B5 da 7a: sem `linhas_apagadas_em` e fora do cadastro, a prova não sai, e o job sai falho."""
        self.apagar_b()
        self.sem_a_marca()
        sem_b = Cadastro(pessoa(A))
        for quando in ("2026-12-08T09:00:00Z", "2027-01-02T09:00:00Z"):
            r = self.rodar(cadastro=sem_b, carregado_em=quando)
            self.assertEqual(r["expurgo"]["confirmados"], 0)
            self.assertEqual(r["expurgo"][tp.EXCLUSAO_INCOMPLETA], 1)
            self.assertIn(tp.EXCLUSAO_INCOMPLETA, r["falha"])
        self.assertEqual(self.consulta("SELECT expurgo_confirmado_em FROM capacitacao_exclusao_registro"), [(None,)])

    def test_b5_com_o_pedido_no_cadastro_a_rodada_seguinte_termina(self):
        self.apagar_b()
        self.sem_a_marca()
        pedido = Cadastro(pessoa(A), pessoa(B, apagar="2026-11-29"))
        r = self.rodar(cadastro=pedido, carregado_em="2026-12-02T09:00:00Z")
        self.assertNotIn(tp.EXCLUSAO_INCOMPLETA, r["expurgo"])
        self.assertNotIn("falha", r)
        self.assertEqual(self.consulta("SELECT linhas_apagadas_em FROM capacitacao_exclusao_registro"),
                         [("2026-12-02T09:00:00Z",)])
        # a retenção conta desde a marca, e não desde o registro
        self.assertEqual(self.rodar(cadastro=pedido, carregado_em="2026-12-08T09:00:00Z")["expurgo"]["confirmados"], 0)
        self.assertEqual(self.rodar(cadastro=pedido, carregado_em="2026-12-09T09:00:00Z")["expurgo"]["confirmados"], 1)

    def test_b5_cadastro_ilegivel_nao_conta_incompleta(self):
        self.apagar_b()
        self.sem_a_marca()

        class Quebrado(cadastro_mod.Cadastro):
            def ler(self):
                raise OSError("sem acesso")
        r = self.rodar(cadastro=Quebrado(), carregado_em="2026-12-08T09:00:00Z")
        self.assertNotIn(tp.EXCLUSAO_INCOMPLETA, r["expurgo"])
        self.assertEqual(r["expurgo"]["confirmados"], 0)

    def test_o_pedido_id_e_o_mesmo_para_o_mesmo_pedido(self):
        self.assertEqual(job.pedido_id(PB, "2026-11-29", SAL), job.pedido_id(PB, "2026-11-29", SAL))
        self.assertNotEqual(job.pedido_id(PB, "2026-11-29", SAL), job.pedido_id(PB, "2026-11-30", SAL))
        self.assertNotEqual(job.pedido_id(PB, "2026-11-29", SAL), job.pedido_id(PB, "2026-11-29", b"outro-sal"))
        self.assertRegex(job.pedido_id(PB, "2026-11-29", SAL), r"^[0-9a-f]{32}$")
        self.apagar_b()
        (registrado,), = self.consulta("SELECT pedido_id FROM capacitacao_exclusao_registro")
        self.assertEqual(registrado, job.pedido_id(PB, "2026-11-29", SAL))


class Agregados(Base):
    def test_os_dois_meses_sao_recalculados_da_tabela_e_sem_quem_saiu_do_cadastro(self):
        """R2 da 7a, sem aceite: quem não está na `pessoa` (saiu do cadastro ou pediu para apagar) sai da conta,
        mesmo com linhas que ainda não saíram das outras individuais."""
        linhas = sintetico.gerar(7, 40)
        r = self.rodar(entrada=self.entrada(linhas))
        self.assertEqual(r["agregados"]["meses"], ["2026-10-31", "2026-11-30"])
        meses = {m for (m,) in self.consulta("SELECT DISTINCT mes_ref FROM capacitacao_cobertura")}
        self.assertEqual(meses, {"2026-10-31", "2026-11-30"})
        ind = self.destino().individuais()
        cat = catalogo.carregar(None)
        uma = ind["pessoa"][0]["pessoa_id"]
        fora_do_cadastro = {**ind, "pessoa": [p for p in ind["pessoa"] if p["pessoa_id"] != uma]}
        sem_ela = cadastro_mod.sem_as_pessoas(ind, [uma])
        self.assertEqual(agregados.calcular(fora_do_cadastro, cat, "2026-11", AGORA),
                         agregados.calcular(sem_ela, cat, "2026-11", AGORA))
        self.assertNotEqual(agregados.calcular(ind, cat, "2026-11", AGORA)["capacitacao_cobertura"],
                            agregados.calcular(sem_ela, cat, "2026-11", AGORA)["capacitacao_cobertura"])

    def test_a_regra_dos_meses_a_publicar(self):
        """Fase 7 ("limpar e atrasar"): o mês que nunca saiu sai; o fechado há mais de N dias congela; o aberto só sai
        com conversa nova na janela dele."""
        pub = {"2026-10-31", "2026-11-30"}
        casos = (  # (em, dias novos, publicados, N) -> (meses, os que ficaram)
            ("2026-11-30", [], set(), 7, (["2026-10-31", "2026-11-30"], {})),
            ("2026-11-30", [], pub, 7, ([], {"2026-10-31": "congelado", "2026-11-30": "sem_dado_novo"})),
            ("2026-11-30", ["2026-11-28"], pub, 7, (["2026-11-30"], {"2026-10-31": "congelado"})),
            # a conversa atrasada do mês fechado, dentro dos N dias, ainda o republica (e o aberto também: a janela
            # de 90 dias dele a contém)
            ("2026-12-05", ["2026-11-29"], {"2026-11-30"}, 7, (["2026-11-30", "2026-12-31"], {})),
            ("2026-12-05", ["2026-11-29"], {"2026-11-30", "2026-12-31"}, 7, (["2026-11-30", "2026-12-31"], {})),
            # depois dos N dias, o fechado congela, mesmo com a conversa atrasada
            ("2026-12-08", ["2026-11-29"], {"2026-11-30", "2026-12-31"}, 7,
             (["2026-12-31"], {"2026-11-30": "congelado"})),
            # a conversa fora da janela de 90 dias do mês aberto não o republica
            ("2026-12-05", ["2026-08-01"], {"2026-11-30", "2026-12-31"}, 7,
             ([], {"2026-11-30": "sem_dado_novo", "2026-12-31": "sem_dado_novo"})),
            # N = 0: o mês fechado congela no primeiro dia do mês seguinte
            ("2026-12-01", ["2026-11-29"], {"2026-11-30", "2026-12-31"}, 0,
             (["2026-12-31"], {"2026-11-30": "congelado"})),
        )
        for em, dias, publicados, n, (meses, fica) in casos:
            with self.subTest(em=em, dias=dias, n=n):
                sai, ficou = job.meses_a_publicar(em, dias, publicados, n)
                self.assertEqual(([m.isoformat() for m in sai], ficou), (meses, fica))

    def test_o_apagar_nao_republica_os_agregados_sozinho(self):
        """Fase 7: numa rodada sem conversa nova, o apagar tira a pessoa das individuais, mas os números da empresa
        não mudam (a diferença entre as duas publicações a isolaria); a conta sem ela sai com a próxima conversa."""
        self.rodar(entrada=self.entrada(consolidado_de_a_e_b()))
        sql = ("SELECT recorte, grupo, mes_ref, pessoas_observadas, cobertura_julgada, suprimida "
               "FROM capacitacao_cobertura ORDER BY mes_ref, recorte, grupo")
        antes = self.consulta(sql)
        self.assertTrue(antes)
        pedido = Cadastro(pessoa(A), pessoa(B, apagar="2026-11-29"))
        r = self.rodar(cadastro=pedido, carregado_em="2026-12-01T09:00:00Z")
        self.assertEqual(r["cadastro"]["pedidos_de_apagar_executados"], 1)
        self.assertEqual(self.consulta("SELECT COUNT(*) FROM conversa_julgada WHERE pessoa_id = ?", (PB,)), [(0,)])
        self.assertEqual(r["agregados"]["meses"], [])
        self.assertEqual(r["agregados"]["meses_que_ficaram"],
                         {"2026-10-31": "congelado", "2026-11-30": "sem_dado_novo"})
        self.assertEqual(self.consulta(sql), antes)

    def test_a_configuracao_do_congelamento(self):
        self.assertEqual(job._config(None)["congela_mes_dias"], 7)
        self.assertEqual(job._config({"congela_mes_dias": 0})["congela_mes_dias"], 0)
        for errado in (-1, True, "7", 1.5, None):
            with self.subTest(errado), self.assertRaises(ValueError):
                job._config({"congela_mes_dias": errado})


class Retencao(Base):
    def test_a_data_vem_do_nome_da_pasta(self):
        for parte, dia in (("conversas", "2026-10-30"), ("conversas", "2026-10-31"), ("consultas", "2026-11-22"),
                           ("consultas", "2026-11-23"), ("conversas", "nao-e-dia")):
            (self.restrito / parte / dia).mkdir(parents=True)
        apagadas = job.reter(self.restrito, EM, {"conversas_dias": 30, "consultas_dias": 7})
        # D116 (2): o fecho que espera a rodada é uma parte do restrito, com o prazo das conversas
        self.assertEqual(apagadas, {"rodadas_da_descoberta": 0, "conversas": 1, "consultas": 1, "julgamentos": 0,
                                    "fecho": 0})
        restam = sorted(p.relative_to(self.restrito).as_posix() for p in self.restrito.glob("*/*"))
        self.assertEqual(restam, ["consultas/2026-11-23", "conversas/2026-10-31", "conversas/nao-e-dia"])

    def test_a_pasta_do_juiz_tem_o_prazo_das_conversas_e_sai_no_apagar(self):
        """pessoas-5 da auditoria 0.12.2: `julgamentos/<dia>/<pessoa_id>/` (o dossiê e o achado do modo manual)."""
        for dia, pid in (("2026-10-30", PA), ("2026-10-31", PA), ("2026-10-31", PB)):
            p = self.restrito / "julgamentos" / dia / pid
            p.mkdir(parents=True)
            (p / "achado.json").write_bytes(b"{}")
        apagadas = job.reter(self.restrito, EM, {"conversas_dias": 30, "consultas_dias": 7})
        self.assertEqual(apagadas["julgamentos"], 1)
        self.assertEqual(job.apagar_do_restrito(self.restrito, {PB}), 1)
        restam = sorted(p.relative_to(self.restrito).as_posix() for p in self.restrito.rglob("*.json"))
        self.assertEqual(restam, [f"julgamentos/2026-10-31/{PA}/achado.json"])

    def test_o_job_aplica_a_retencao(self):
        (self.restrito / "conversas" / "2026-01-01").mkdir(parents=True)
        r = self.rodar(sintetico_sp="1:1")
        self.assertEqual(r["retencao"], {"rodadas_da_descoberta": 0, "conversas": 1, "consultas": 0,
                                         "julgamentos": 0, "fecho": 0})


class ConsultaIndividual(Base):
    def pedido(self, **troca):
        return {"pessoa_id": PA, "motivo": tp.MOTIVO_CONSULTA, "pedido_ref": "contestacao-1",
                "tabelas_lidas": ["pessoa", "conversa_julgada"], "leitor_ref": "leitor-1", **troca}

    def test_registra_antes_de_ler_e_grava_no_restrito(self):
        self.rodar(cadastro=Cadastro(pessoa(A)), entrada=self.entrada(consolidado_de_a_e_b()))
        ordem = []
        d = self.destino()
        registrar, ler = d.registrar_acesso, d.ler_individual
        d.registrar_acesso = lambda l: (ordem.append("registro"), registrar(l))[1]
        d.ler_individual = lambda p, t: (ordem.append("leitura"), ler(p, t))[1]
        r = job.consulta_individual(d, self.pedido(), self.restrito, "2026-11-30T10:00:00Z")
        self.assertEqual(ordem, ["registro", "leitura"])
        self.assertEqual(Path(r["arquivo"]).relative_to(self.restrito).as_posix(),
                         f"consultas/2026-11-30/{PA}/{r['acesso_id']}.json")
        self.assertEqual(r["linhas"]["pessoa"], 1)
        acesso, = self.destino().acessos(PA)
        self.assertEqual((acesso["tabelas_lidas"], acesso["leitor_papel"]), ("pessoa,conversa_julgada", "enablement"))

    def test_pedido_incompleto_ou_a_mais_nao_le(self):
        d = self.destino()
        d.preparar()
        sem_leitor = self.pedido()
        del sem_leitor["leitor_ref"]
        for errado in (sem_leitor, self.pedido(motivo="curiosidade"), self.pedido(tabelas_lidas=[]),
                       self.pedido(tabelas_lidas=["capacitacao_acesso_individual_registro"]),
                       self.pedido(tabelas_lidas=["pessoa", "pessoa"]), self.pedido(pessoa_id="abc"),
                       self.pedido(extra="x"), self.pedido(pedido_ref="tem espaço"), None):
            with self.subTest(errado), self.assertRaises(job.ConsultaRecusada):
                job.consulta_individual(d, errado, self.restrito, "2026-11-30T10:00:00Z")
        with self.assertRaises(job.ConsultaRecusada):
            job.consulta_individual(d, self.pedido(), None, "2026-11-30T10:00:00Z")
        self.assertEqual(self.consulta("SELECT COUNT(*) FROM capacitacao_acesso_individual_registro"), [(0,)])
        self.assertFalse(self.restrito.exists())

    def test_se_o_registro_falha_nao_le(self):
        d = self.destino()
        d.preparar()

        def falha(_l):
            raise tp.ErroDoDestino("o registro do acesso não entrou")
        d.registrar_acesso = falha
        d.ler_individual = lambda *a: self.fail("leu sem registrar")
        with self.assertRaises(tp.ErroDoDestino):
            job.consulta_individual(d, self.pedido(), self.restrito, "2026-11-30T10:00:00Z")


class Manual(Base):
    def test_o_manual_e_incremental_e_pula_a_mesma_pasta(self):
        linhas = consolidado_de_a_e_b()
        um = self.pasta / "manual-1"
        um.mkdir()
        contrato.gravar_jsonl(linhas, um / "a.jsonl")
        r = self.rodar(cadastro=Cadastro(pessoa(A), pessoa(B, time_id="time-2")), manual=um)
        antes = self.consulta("SELECT COUNT(*) FROM conversa_julgada")[0][0]
        self.assertGreater(antes, 0)
        self.assertEqual(r["fontes"]["manual"]["pulada"], False)
        # uma pasta nova só com uma conversa: nada sai (incremental), e a repetida não volta
        primeira = next(l for l in linhas if l["tipo"] == "conversa")
        dois = self.pasta / "manual-2"
        dois.mkdir()
        contrato.gravar_jsonl([primeira], dois / "b.jsonl")
        r = self.rodar(cadastro=Cadastro(pessoa(A), pessoa(B, time_id="time-2")), manual=dois)
        self.assertEqual(self.consulta("SELECT COUNT(*) FROM conversa_julgada")[0][0], antes)
        self.assertEqual(r["fontes"]["manual"]["linhas"], 0)
        r = self.rodar(cadastro=Cadastro(pessoa(A), pessoa(B, time_id="time-2")), manual=dois)
        self.assertTrue(r["fontes"]["manual"]["pulada"])

    def test_sem_cadastro_o_manual_falha_antes_de_ler(self):
        """B4 da 7a (a sonda): seis pessoas de verdade numa pasta exportada, sem cadastro. O `aceite_ref` que um
        consumidor ainda mande no consolidado é ignorado e não abre a porta."""
        linhas = sintetico.gerar(3, 6)
        for l in linhas:
            if l["tipo"] == "conversa":
                l["aceite_ref"] = "T1-2026-10-01"
        pasta = self.pasta / "manual"
        pasta.mkdir()
        contrato.gravar_jsonl(linhas, pasta / "a.jsonl")
        with mock.patch.object(job, "ler_manual", side_effect=AssertionError("leu a pasta")), \
                self.assertRaises(ValueError):
            self.rodar(manual=pasta)
        self.assertFalse(self.arquivo.exists())

    def test_quem_pediu_para_apagar_nao_volta_pelo_manual(self):
        pasta = self.pasta / "manual"
        pasta.mkdir()
        contrato.gravar_jsonl(consolidado_de_a_e_b(), pasta / "a.jsonl")
        pedido = Cadastro(pessoa(A), pessoa(B, apagar="2026-11-29"))
        r = self.rodar(cadastro=pedido, manual=pasta)
        self.assertEqual({p for (p,) in self.consulta("SELECT DISTINCT pessoa_id FROM conversa_julgada")}, {PA})
        self.assertGreater(r["fontes"]["manual"]["motivos"]["fora_do_cadastro"], 0)

    def test_pasta_vazia_falha(self):
        vazia = self.pasta / "vazia"
        vazia.mkdir()
        with self.assertRaises(ValueError):
            job.ler_manual(vazia)


if __name__ == "__main__":
    unittest.main()

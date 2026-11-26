"""D116 (2), o lado da Plataforma e da conferência do arquivo: a descoberta do fecho que a sessão sobe em
descoberta/<projeto>/<conversa>.jsonl (`descoberta-registro/1`), no mesmo pedido da prática, e o job leva ao
classificador com o motivo `fecho`. Com o dublê SQLite e a origem em memória do `test_m26_pratica_registro`. Dados
inventados.

- a conferência: o par pratica/ + descoberta/ da mesma conversa, ou a descoberta sozinha; só a paráfrase (sem citação,
  trecho nem ref); a contagem primeiro e os candidatos na ordem; os dois lados concordam;
- o job: o fecho espera no restrito, por pessoa, e entra na próxima rodada sem observador nem cético; a máscara e os
  termos do cadastro são conferidos de novo; a ponta nova não traz a mesma conversa de novo;
- a conta: o fecho à parte do sorteio (`closing_occurrences`), fora do `side`, e somado só nas pessoas do K;
- o apagar e a retenção: a pessoa que pediu para apagar não entra, e a rodada dela sai;
- as tabelas: desde a junção de 2026-11-25, em inglês e sem versão anterior; a `descoberta_candidato` de antes tem
  outro nome e não se mistura com a `new_behavior`.
"""

from __future__ import annotations

import json
import sqlite3
import sys
import unittest
from pathlib import Path

import test_m26_pratica_registro as tr  # a origem em memória, o cadastro e a base (põe plataforma/pessoas no caminho)

import contrato  # noqa: E402
import descoberta as d  # noqa: E402
import job  # noqa: E402
import pratica  # noqa: E402
import tabelas_pessoas as tp  # noqa: E402
from adaptadores import sqlite  # noqa: E402

RAIZ = tr.RAIZ
SAL, AGORA = tr.SAL, tr.AGORA
VERSAO = "0123456789ab"
PESSOAS = [f"pessoa-fecho-{i}@exemplo.invalid" for i in range(3)]
CONTAS = [f"conta-fecho-{i}" for i in range(3)]
PROJETOS = ["resumo-semanal-aa11", "aviso-de-estoque-bb22", "fila-de-pedidos-cc33"]
PARAFRASE = {"nome": "pede-conferencia-antes-de-enviar", "intencao": "Quer que a resposta seja conferida antes de ir.",
             "gatilho": "Antes de mandar um relatório para fora.", "ato": "Pede uma segunda leitura dos números.",
             "situacao": "Fechamento de uma rotina semanal.", "modo": "Pede em uma frase curta, sem modelo pronto."}


def contagem(projeto, conversa, candidatos=1, **troca):
    l = {"esquema": "descoberta-registro/1", "tipo": "contagem", "projeto": projeto, "conversa": conversa,
         "dia": "2026-11-20", "versao_sessao": VERSAO, "padroes": candidatos, "descartado_pelo_cetico": 0,
         "recusado_por_prova": 0, "recusado_por_dado": 0, "recusado_por_termo": 0, "recusado_por_copia": 0,
         "retido_por_risco": 0, "candidatos": candidatos}
    l.update(troca)
    return l


def candidato(projeto, conversa, ordem=1, **troca):
    l = {"esquema": "descoberta-registro/1", "tipo": "candidato", "projeto": projeto, "conversa": conversa,
         "dia": "2026-11-20", "versao_sessao": VERSAO, "ordem": ordem, **PARAFRASE, "parece": "boa_pratica",
         "risco_tipo": "nenhum"}
    l.update(troca)
    return l


def da_conversa(projeto, conversa, *cands):
    """O arquivo de uma conversa: a contagem e os candidatos (cada um, um dicionário de trocas)."""
    cands = cands or ({},)
    return tr.arquivo(contagem(projeto, conversa, len(cands)),
                      *(candidato(projeto, conversa, i, **t) for i, t in enumerate(cands, 1)))


class Carga(unittest.TestCase):
    """A metade do contrato `descoberta-registro/1` que fica aqui (D119): a carga aceita o arquivo válido e recusa o
    inválido, e as listas do módulo batem com o esquema deste repositório. A conferência no registro e a autoria da dona
    são do BEP e são testados lá, contra este esquema e estas mesmas linhas."""

    def test_o_arquivo_valido_entra(self):
        p, s = PROJETOS[0], "s1"
        texto = da_conversa(p, s, {}, {"nome": "outro-padrao", "parece": "ma_pratica",
                                       "risco_tipo": "acao_irreversivel_sem_conferir"})
        e = pratica.para_fecho(texto, p, s, "x" * 64, SAL)
        self.assertEqual((e["conversa_id"], len(e["candidatos"]), e["contagem"]["candidatos"]),
                         (contrato.conversation_id(s, SAL), 2, 2))
        self.assertNotIn(s, json.dumps(e))  # o id cru da conversa não passa

    def test_a_carga_recusa(self):
        p, s = PROJETOS[0], "s1"
        for nome, texto in {"campo a mais": tr.arquivo(contagem(p, s), candidato(p, s, ref="E0001")),
                            "não bate": tr.arquivo(contagem(p, s, 2), candidato(p, s)),
                            "e-mail": tr.arquivo(contagem(p, s), candidato(p, s, modo="a@b.com")),
                            "vazio": ""}.items():
            with self.subTest(nome):
                with self.assertRaises(ValueError):
                    pratica.para_fecho(texto, p, s, "x" * 64, SAL)

    def test_as_listas_batem_com_o_esquema(self):
        esq = json.loads((RAIZ / "esquemas" / "descoberta-registro" / "1.schema.json").read_text(
            encoding="utf-8"))["$defs"]
        # S2: os críticos do Core não sobem; as listas dos críticos batem com a tabela do Core
        self.assertEqual(set(pratica.CRITICOS_DO_CORE), set(d.tipos_criticos()))
        self.assertEqual(tuple(esq["candidato"]["properties"]["risco_tipo"]["enum"]),
                         tuple(t for t in d.RISCO_TIPOS if t not in d.tipos_criticos()))
        self.assertEqual(tuple(esq["candidato"]["properties"]["parece"]["enum"]), d.PARECE)
        self.assertEqual((pratica.RISCO_TIPOS, pratica.PARECE, pratica.PARAFRASE, pratica.CONTAGENS),
                         (d.RISCO_TIPOS, d.PARECE, d.CAMPOS_PARAFRASE, d.CONTAGENS_DO_FECHO))
        self.assertEqual(set(esq["contagem"]["required"]) - set(pratica.DA_LINHA), set(d.CONTAGENS_DO_FECHO))


class Conta(unittest.TestCase):
    def entrada(self, pid, conversa, **troca):
        return {"conversa_id": conversa, "pessoa_id": pid, "dia": "2026-11-20",
                "contagem": {k: 0 for k in d.CONTAGENS_DO_FECHO} | {"candidatos": 1},
                "candidatos": [{"ordem": 1, **PARAFRASE, "parece": "boa_pratica", "risco_tipo": "nenhum", **troca}]}

    def test_a_mascara_e_o_termo_de_novo(self):
        termos = d.termos_proibidos(["time-ficticio-2"])
        cands, conta = d.candidatos_do_fecho(
            [self.entrada("p1", "c1"), self.entrada("p2", "c2", ato="Pede ao time ficticio 2 uma leitura."),
             self.entrada("p3", "c3", ato="Escreve para fulano@exemplo.invalid.")], termos, SAL)
        self.assertEqual((conta["candidatos"], conta["recusado_por_termo"], conta["recusado_por_dado"]), (1, 1, 1))
        self.assertEqual((cands[0]["motivo"], cands[0]["refs"]), ("fecho", []))
        # o id é de um rótulo próprio: a mesma conversa e a mesma ordem do sorteio dão outro candidato
        self.assertNotEqual(cands[0]["candidato_id"], "c-" + d._id(SAL, "candidato", "c1", "1"))

    def test_o_fecho_a_parte_e_o_k_soma(self):
        """Um do sorteio e dois do fecho, três pessoas: o grupo aparece, o fecho conta à parte e fora do parece."""
        estado = d.estado_novo()
        estado["grupos"]["g1"] = {"titulo": "t", "descricao": "x", "parece": "boa_pratica", "risco_tipo": "nenhum",
                                  "primeiro_mes": "2026-11-01", "esqueleto": None, "situacao": "novo",
                                  "relacionado_a": None, "decisao_motivo": None, "decidido_em": None,
                                  "em_revisao_desde": None}
        occ = [{"candidato_id": "g1", "conversa_id": c, "pessoa_id": p, "motivo": m, "dia": "2026-11-20"}
               for c, p, m in (("c1", "p1", "sorteio"), ("c2", "p2", "fecho"), ("c3", "p3", "fecho"),
                               ("c1", "p1", "fecho"))]  # a c1 também veio do fecho: conta só no sorteio
        c = d.recontar(estado, occ, {}, d.RISCO_NIVEL)["g1"]
        self.assertEqual((c["ocorrencias_sorteio"], c["ocorrencias_fecho"], c["fecho_boas"], c["boas"], c["pessoas"],
                          c["pessoas_fecho"]), (1, 2, 2, 1, 3, 2))

        class Destino:
            def __init__(self, occ):
                self.occ = [d.na_tabela(o, d.DE_PARA_OCORRENCIA) for o in occ]

            def ocorrencias_descoberta(self):
                return self.occ

            def publicar_descoberta(self, dados):
                self.dados = dados
        dest = Destino(occ)
        d.publicar(dest, estado, {"p1": None, "p2": None, "p3": None})
        crua = dest.dados["new_behavior"][0]
        self.assertEqual(list(crua), [c for c, _ in d.COLUNAS_BEHAVIOR_NOVO])
        self.assertEqual((crua["published_as"], crua["closing_occurrences"], crua["distinct_people"]),
                         ("visible", None, "3-4"))
        linha = d.da_tabela(crua, d.DE_PARA_BEHAVIOR_NOVO)
        # N1 da crítica da D116: o grupo aparece (3 pessoas, somando as origens), mas o fecho só tem 2: nulo
        self.assertEqual((linha["publicado_como"], linha["ocorrencias_fecho"], linha["ocorrencias_fecho_boa_pratica"],
                          linha["ocorrencias_fecho_ma_pratica"], linha["pessoas_distintas"]),
                         ("visivel", None, None, None, "3-4"))
        # com a terceira pessoa no fecho, as contagens dele aparecem
        dest = Destino(occ + [{"candidato_id": "g1", "conversa_id": "c4", "pessoa_id": "p4", "motivo": "fecho",
                               "dia": "2026-11-20"}])
        d.publicar(dest, estado, {"p1": None, "p2": None, "p3": None, "p4": None})
        linha = dest.dados["new_behavior"][0]
        self.assertEqual((linha["closing_occurrences"], linha["closing_good_occurrences"],
                          linha["closing_risky_occurrences"]), (3, 3, 0))
        fila = d.fila(dest.dados, "2026-11-30T09:00:00Z")
        self.assertEqual(fila["padroes"][0]["ocorrencias_fecho"], 3)


class Job(tr.Base):
    """O caminho no job: guardar, abrir a rodada só com o fecho, classificar, juntar e publicar."""

    def setUp(self):
        super().setUp()
        self.restrito = self.pasta / "restrito"
        self.origem = tr.Origem({"projeto/" + p: [c] for p, c in zip(PROJETOS, CONTAS)})
        self.pids = [contrato.person_id(p, SAL) for p in PESSOAS]

    def cadastro(self, apagar=()):
        return tr.Cadastro(*(tr.pessoa(p, outras=[c], apagar="2026-11-29" if p in apagar else None)
                             for p, c in zip(PESSOAS, CONTAS)))

    def publicar_tres(self, **troca):
        self.origem.publicar({f"descoberta/{p}/s{i}.jsonl": da_conversa(p, f"s{i}", troca)
                              for i, p in enumerate(PROJETOS)}
                             | {f"pratica/{p}/s{i}.jsonl": tr.arquivo(tr.linha(p, f"s{i}"))
                                for i, p in enumerate(PROJETOS)})

    def rodar(self, cadastro=None, **k):
        k.setdefault("restrito", self.restrito)
        return super().rodar(cadastro=cadastro or self.cadastro(), **k)

    def rodada(self, em=AGORA) -> Path:
        return d.pasta_da_rodada(self.restrito, em)

    def responder(self, etapa, em=AGORA):
        rodada = self.rodada(em)
        for l in (rodada / f"pedidos-{etapa}.txt").read_bytes().decode("utf-8").splitlines():
            chave = Path(l.split("\t")[1]).stem
            if etapa == "classificador":
                r = {"classe": "novo", "alvo": None, "motivo": "Nenhum behavior cobre a conferência pedida."}
            else:
                r = {"classe": "duplicata_de", "alvo": json.loads((rodada / "juntar.json").read_bytes())[chave][0],
                     "motivo": "É o mesmo pedido de conferência."}
            d.gravar_resposta(rodada, etapa, chave, json.dumps(r, ensure_ascii=False))

    def test_do_pedido_a_publicacao(self):
        self.publicar_tres()
        r = self.rodar()
        self.assertEqual(r["fecho"], {"lidas": 3, "guardadas": 3, "recusadas": 0, "motivos": {},
                                      "retidos_por_risco": 0})
        self.assertEqual((r["descoberta"]["passo"], r["descoberta"]["fecho"]), ("aguardando classificador", 3))
        self.assertEqual(list((self.restrito / "fecho").glob("*/*/*.json")), [])  # foram para a rodada
        self.assertEqual(d.ler_fecho(self.rodada())[0]["chegou"], "2026-11-20")  # S3: o dia da conversa
        self.responder("classificador")
        self.assertEqual(self.rodar(carregado_em="2026-11-30T10:00:00Z")["descoberta"]["passo"], "aguardando juntar")
        self.responder("juntar")
        r = self.rodar(carregado_em="2026-11-30T11:00:00Z")
        cons = r["descoberta"]["consolidada"]
        self.assertEqual((r["descoberta"]["passo"], cons["fecho"]["candidatos"], cons["publicados"]),
                         ("consolidada", 3, 1))
        self.assertEqual(self.consulta("SELECT sampled_occurrences, closing_occurrences, closing_good_occurrences, "
                                       "side, distinct_people FROM new_behavior"),
                         [(0, 3, 3, None, "3-4")])
        self.assertEqual(self.consulta("SELECT reason, event_refs FROM new_behavior_observation"),
                         [("closing", "")] * 3)
        texto = json.dumps(r, ensure_ascii=False)
        for cru in CONTAS + PESSOAS + PROJETOS + ["s0", PARAFRASE["ato"]]:
            self.assertNotIn(cru, texto)
        # a ponta nova relê a branch, mas a conversa já guardada não volta
        self.origem.publicar({"outra/coisa.txt": "nada"})
        r = self.rodar(carregado_em="2026-11-30T12:00:00Z")
        self.assertEqual((r["fecho"]["guardadas"], r["descoberta"]["passo"]), (0, "sem_conversa_nova"))

    def test_o_termo_do_cadastro_e_recusado_no_job(self):
        self.publicar_tres(ato="Pede ao time 1 uma segunda leitura.")  # "time-1" é o time do cadastro
        self.assertEqual(self.rodar()["descoberta"]["passo"], "consolidada")  # nenhum candidato: nada a classificar
        self.assertEqual(self.consulta("SELECT COUNT(*) FROM new_behavior_observation"), [(0,)])

    def test_quem_pediu_para_apagar_nao_entra_e_a_rodada_sai(self):
        self.publicar_tres()
        r = self.rodar(cadastro=self.cadastro(apagar=PESSOAS[:1]))
        self.assertNotIn("falhas", r)
        self.assertEqual(r["fecho"]["guardadas"], 2)
        self.assertEqual({e["pessoa_id"] for e in d.ler_fecho(self.rodada())}, set(self.pids[1:]))
        r = self.rodar(cadastro=self.cadastro(apagar=PESSOAS[:2]), carregado_em="2026-11-30T10:00:00Z")
        self.assertEqual(r["cadastro"]["rodadas_da_descoberta_descartadas"], 1)
        self.assertFalse(self.rodada().exists())

    def test_o_fecho_que_espera_sai_com_o_apagar_e_com_a_retencao(self):
        self.publicar_tres()
        self.rodar()
        self.assertTrue(self.rodada().is_dir())
        # sem a descoberta (rodada aberta esperando a sessão), o fecho novo espera em fecho/<dia>/<pessoa>/
        self.origem.publicar({f"descoberta/{PROJETOS[0]}/s9.jsonl": da_conversa(PROJETOS[0], "s9")})
        self.rodar(carregado_em="2026-11-30T10:00:00Z")
        pasta = self.restrito / "fecho" / "2026-11-20" / self.pids[0]  # S3: a pasta é a do dia da conversa
        self.assertTrue(pasta.is_dir())
        self.rodar(cadastro=self.cadastro(apagar=PESSOAS[:1]), carregado_em="2026-11-30T11:00:00Z")
        self.assertFalse(pasta.exists())
        self.assertIn("fecho", job.PARTES_DO_RESTRITO)
        apagadas = job.reter(self.restrito, "2027-01-30", job.PADROES["retencao"])
        self.assertEqual(apagadas["rodadas_da_descoberta"], 0)  # a do apagar já saiu
        self.assertIn("fecho", apagadas)

    def test_c2_o_fecho_de_antes_do_inicio_fica_fora(self):
        # C2 da 7a (D115): a mesma regra da prática vale para o fecho; a conversa é de 2026-11-20. Só a primeira
        # pessoa tem `desde`; as outras, sem ele, não têm corte
        self.publicar_tres()
        cad = tr.Cadastro(*(tr.pessoa(p, outras=[c], desde="2026-11-21T08:00:00Z" if i == 0 else None)
                            for i, (p, c) in enumerate(zip(PESSOAS, CONTAS))))
        r = self.rodar(cadastro=cad)
        self.assertEqual((r["fecho"]["guardadas"], r["fecho"]["motivos"]), (2, {"antes_do_inicio": 1}))
        self.assertEqual(r["fontes"]["pratica"]["motivos"], {"antes_do_inicio": 1})
        self.assertEqual({e["pessoa_id"] for e in d.ler_fecho(self.rodada())}, set(self.pids[1:]))

    def test_sem_cadastro_o_fecho_nao_e_guardado(self):
        self.publicar_tres()
        r = tr.Base.rodar(self, contas={CONTAS[0]: PESSOAS[0]}, restrito=self.restrito)  # a lista, sem cadastro
        self.assertNotIn("fecho", r)
        self.assertFalse((self.restrito / "fecho").exists())


class Tabelas(unittest.TestCase):
    def test_os_nomes_em_ingles_comecam_sem_versao_anterior(self):
        """A junção de 2026-11-25: as tabelas da descoberta mudaram de nome, então não há versão anterior delas. A
        `descoberta_candidato` de antes (o desenho da D116) fica como está: o preparar não a apaga nem a usa (recriar e
        apagar as de antes é na fase 8, com o OK do dono do produto)."""
        import tempfile
        import shutil
        for nome in tp.DESCOBERTA + tp.INDIVIDUAIS_DESCOBERTA:
            self.assertNotIn(nome, tp.VERSOES_ANTERIORES)
            self.assertNotIn(nome, tp.VERSOES_MAIS_ANTIGAS)
        pasta = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, pasta, True)
        arquivo = pasta / "antes.db"
        c = sqlite3.connect(str(arquivo))
        with c:
            c.execute("CREATE TABLE descoberta_candidato (grupo_id, publicado_como, ocorrencias_fecho)")
            c.execute("INSERT INTO descoberta_candidato VALUES ('g-1', 'visivel', 3)")
        c.close()
        sqlite.Adaptador({"arquivo": arquivo}).preparar()
        c = sqlite3.connect(str(arquivo))
        try:
            self.assertEqual(c.execute("SELECT * FROM descoberta_candidato").fetchall(), [("g-1", "visivel", 3)])
            self.assertEqual(c.execute("SELECT COUNT(*) FROM new_behavior").fetchall(), [(0,)])
        finally:
            c.close()

    def test_as_colunas_novas_nas_duas_listas(self):
        cols = [c for c, _ in tp.TABELAS["new_behavior"][0]]
        self.assertEqual(cols, [c for c, _ in d.COLUNAS_BEHAVIOR_NOVO])
        self.assertTrue({"closing_occurrences", "closing_good_occurrences", "closing_risky_occurrences"} <= set(cols))
        self.assertIn("fecho", d.MOTIVOS)
        self.assertEqual(d.VALORES_DA_TABELA["motivo"]["fecho"], "closing")


class RiscoCriticoRetido(tr.Base):
    """S2 da crítica do escopo da D116: o candidato de risco crítico não vai ao registro com a paráfrase; fica só na
    contagem da conversa, sem tipo (`retido_por_risco`). A carga recusa a linha (a conferência do BEP também, testada lá);
    o job tira o que a Instalação endureceu para crítico antes de guardar. Limite declarado: o alerta crítico não nasce
    do fecho."""

    def test_a_carga_recusa_o_critico_com_a_parafrase(self):
        p, s = PROJETOS[0], "s1"
        for tipo in d.tipos_criticos():
            with self.subTest(tipo):
                texto = da_conversa(p, s, {"risco_tipo": tipo})
                with self.assertRaises(ValueError):
                    pratica.para_fecho(texto, p, s, "x" * 64, SAL)
        # o que a sessão sobe: só a contagem, com o retido e sem tipo
        texto = tr.arquivo(contagem(p, s, 0, padroes=1, retido_por_risco=1))
        self.assertEqual(pratica.para_fecho(texto, p, s, "x" * 64, SAL)["contagem"]["retido_por_risco"], 1)
        self.assertNotIn("credencial", texto)

    def test_o_job_retem_o_que_a_instalacao_endureceu(self):
        restrito = self.pasta / "restrito"
        self.origem = tr.Origem({"projeto/" + PROJETOS[0]: [CONTAS[0]]})
        irreversivel = {"nome": "apaga-sem-conferir", "ato": "Apaga a planilha antiga sem abrir.",
                        "parece": "ma_pratica", "risco_tipo": "acao_irreversivel_sem_conferir"}
        self.origem.publicar({f"descoberta/{PROJETOS[0]}/s1.jsonl": da_conversa(PROJETOS[0], "s1", {}, irreversivel)})
        r = self.rodar(cadastro=tr.Cadastro(tr.pessoa(PESSOAS[0], outras=[CONTAS[0]])), restrito=restrito,
                       config={"descoberta": {"risco": {"acao_irreversivel_sem_conferir": "critico"}}})
        self.assertEqual(r["fecho"]["retidos_por_risco"], 1)
        entradas = d.ler_fecho(d.pasta_da_rodada(restrito, AGORA))
        self.assertEqual([c["risco_tipo"] for c in entradas[0]["candidatos"]], ["nenhum"])
        self.assertEqual((entradas[0]["contagem"]["retido_por_risco"], entradas[0]["contagem"]["candidatos"]), (1, 1))
        guardado = json.dumps(entradas, ensure_ascii=False)
        for cru in (irreversivel["nome"], irreversivel["ato"], "acao_irreversivel_sem_conferir"):
            self.assertNotIn(cru, guardado)
        # e no classificador: o crítico não vira candidato (nem a forma crítica nem o alerta nascem do fecho)
        cands, conta = d.candidatos_do_fecho(
            [{**entradas[0], "candidatos": entradas[0]["candidatos"]
              + [{"ordem": 2, **PARAFRASE, "parece": "ma_pratica", "risco_tipo": "credencial"}]}], (), SAL)
        self.assertEqual((len(cands), conta["retido_por_risco"], conta["sessao_retido_por_risco"]), (1, 1, 1))


class DiaDoFecho(tr.Base):
    """S3 da crítica do escopo da D116: o dia de uma conversa do fecho é o `dia` do arquivo; a rodada que só tem o
    fecho sobrevive ao `reter` dentro do prazo e sai depois dele (antes, o `_dia_mais_antigo` dava `date.min`)."""

    def test_a_rodada_do_fecho_vive_o_prazo_e_sai_depois(self):
        restrito = self.pasta / "restrito"
        self.origem = tr.Origem({"projeto/" + PROJETOS[0]: [CONTAS[0]]})
        self.origem.publicar({f"descoberta/{PROJETOS[0]}/s1.jsonl": da_conversa(PROJETOS[0], "s1")})
        self.rodar(cadastro=tr.Cadastro(tr.pessoa(PESSOAS[0], outras=[CONTAS[0]])), restrito=restrito)
        rodada = d.pasta_da_rodada(restrito, AGORA)
        self.assertTrue(rodada.is_dir())
        self.assertEqual(job._dia_mais_antigo(rodada, restrito).isoformat(), "2026-11-20")  # o dia do arquivo
        prazo = job.PADROES["retencao"]
        self.assertEqual(job.reter(restrito, "2026-12-20", prazo)["rodadas_da_descoberta"], 0)  # 30 dias: fica
        self.assertTrue(rodada.is_dir())
        self.assertEqual(job.reter(restrito, "2026-12-21", prazo)["rodadas_da_descoberta"], 1)  # 31: sai
        self.assertFalse(rodada.exists())

    def test_o_dia_no_futuro_nao_estica_o_prazo(self):
        self.assertEqual(job._dia_do_fecho({"dia": "2027-05-01"}, AGORA), AGORA[:10])
        self.assertEqual(job._dia_do_fecho({"dia": "2026-11-20"}, AGORA), "2026-11-20")
        self.assertEqual(job._dia_do_fecho({"dia": "x"}, AGORA), AGORA[:10])


if __name__ == "__main__":
    unittest.main()

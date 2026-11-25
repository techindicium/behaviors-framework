"""D115, a ponte de teste da prática: o que o plugin publica em pratica/<projeto>/<conversa>.jsonl, na branch da
prática do registro, carregado nas tabelas de pessoas pelo job (`plataforma/pessoas/pratica.py`), com o dublê SQLite
e uma origem em memória (o formato da `Origem` da conduta). Dados inventados.

- o arquivo vira `consolidado-pessoa/1` com `ref` nulo e a conversa pelo HMAC; a proficiência fica fora;
- a dona é a conta do primeiro autor da branch do projeto; sem autor, sem aceite ou fora do formato, o arquivo é
  recusado só com o código, e o resto entra;
- incremental: a mesma ponta não é lida de novo; a ponta nova só acrescenta o que falta; `reler` relê tudo;
- fechado: sem cadastro e sem a lista de contas, nada é lido; a lista fechada é a ponte de teste sem cadastro;
- com cadastro, a conta que está nas `outras` da pessoa leva ao pseudônimo da identidade principal;
- quem pediu para apagar não entra pela prática;
- o aceite do pedido no registro (`conferir_pedido_da_conduta`) encaminha o pedido só de pratica/ à conferência dela.
"""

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

import cadastro as cadastro_mod  # noqa: E402
import catalogo  # noqa: E402
import contrato  # noqa: E402
import job  # noqa: E402
import pratica  # noqa: E402
from adaptadores import sqlite  # noqa: E402

SAL = b"sal-de-teste-da-pratica"
EM = "2026-11-30"
AGORA = "2026-11-30T09:00:00Z"
A = "pessoa-a@exemplo.invalid"
CONTA_A, CONTA_B = "conta-a", "conta-b"
PA = contrato.pessoa_id(A, SAL)
PROJ_A, PROJ_B = "resumo-semanal-ab12", "aviso-de-estoque-cd34"
CAT = catalogo.carregar(None)
ACEITE = "R115-2026-11-20"


def linha(projeto, conversa, behavior=None, n=1, veredito="true", **troca):
    comp = next(c for c in CAT if c["name"] == behavior) if behavior else CAT[0]
    l = {"esquema": "pratica-registro/1", "projeto": projeto, "conversa": conversa,
         "julgado_em": "2026-11-20T10:00:00Z", "dia": "2026-11-20", "superficie": "cowork",
         "fonte_tipo": "vereditos_prontos", "contexto_bep": "sim", "degrau": 2, "nivel_fonte": "N2", "idioma": "pt",
         "eventos": 40, "dimensoes_com_gatilho": [comp["dimensao"]], "behavior": comp["name"],
         "dimensao": comp["dimensao"], "n": n, "veredito": veredito, "motivo_na": "sem_gatilho" if veredito == "na"
         else None, "clausula_id": None, "etapa": 2, "conduzida": True, "confirmada": True, "julgado_por": "modelo",
         "versao_catalogo": comp["versao_catalogo"], "versao_juiz": "pessoas-1.0", "juizes": 1}
    l.update(troca)
    return l


def arquivo(*linhas):
    return "".join(json.dumps(l, ensure_ascii=False) + "\n" for l in linhas)


class Origem:
    """A branch da prática em memória: {commit: {caminho: texto}} e os autores de cada branch de projeto."""

    def __init__(self, autores=None):
        self.commits, self.atual, self.autores_de, self.lidos = {}, None, dict(autores or {}), []

    def publicar(self, arquivos: dict) -> str:
        anterior = dict(self.commits.get(self.atual, {}))
        anterior.update(arquivos)
        self.atual = f"{len(self.commits) + 1:040x}"
        self.commits[self.atual] = anterior
        return self.atual

    def ponta(self):
        return self.atual

    def arquivos(self, commit):
        return {c: f"blob-{c}" for c in self.commits[commit]}

    def ler(self, commit, caminhos):
        self.lidos += list(caminhos)
        return {c: self.commits[commit][c] for c in caminhos}

    def autores(self, branch):
        return [{"login": l, "nome": "Alguém"} for l in self.autores_de.get(branch, [])]


class Cadastro(cadastro_mod.Cadastro):
    def __init__(self, *aceites):
        self.aceites = list(aceites)

    def ler(self):
        return [dict(a) for a in self.aceites]


def aceite(identidade, outras=(), apagar=False, estado="ativo", revogado_em=None, em="2026-10-01T12:00:00Z"):
    return {"identidade": identidade, "outras": list(outras), "time_id": "time-1", "versao_termo": "1",
            "estado": estado, "em": em, "revogado_em": revogado_em, "apagar": apagar}


def sem_rede(*a, **k):
    raise AssertionError("o job tentou usar a rede")


class Base(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.db = self.pasta / "t.db"
        p = mock.patch.object(socket, "socket", sem_rede)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(shutil.rmtree, self.pasta, True)
        self.origem = Origem({"projeto/" + PROJ_A: [CONTA_A], "projeto/" + PROJ_B: [CONTA_B, CONTA_A]})

    def rodar(self, contas=None, **k):
        k.setdefault("carregado_em", AGORA)
        p = {"origem": self.origem, "aceite_ref": ACEITE}
        if contas is not None:
            p["contas"] = contas
        return job.rodar(sqlite.Adaptador({"arquivo": self.db, "texto_livre": "nao"}), em=EM, sal=SAL, pratica=p, **k)

    def consulta(self, sql):
        c = sqlite3.connect(str(self.db))
        try:
            return c.execute(sql).fetchall()
        finally:
            c.close()


class Conversao(unittest.TestCase):
    def test_o_arquivo_vira_consolidado_com_ref_nulo(self):
        texto = arquivo(linha(PROJ_A, "s1"), linha(PROJ_A, "s1", n=2, veredito="na"))
        saida = pratica.para_consolidado(texto, PROJ_A, "s1", PA, SAL, ACEITE)
        self.assertEqual(contrato.validar_consolidado(saida), [])
        self.assertEqual([l["tipo"] for l in saida], ["conversa", "ocorrencia", "ocorrencia"])
        self.assertEqual(saida[0]["conversa_id"], contrato.conversa_id("s1", SAL))
        self.assertTrue(all(l.get("ref", None) is None for l in saida[1:]))
        self.assertNotIn("proficiencia", json.dumps(saida))
        self.assertNotIn("s1", json.dumps(saida))  # o id cru da conversa não passa

    def test_c4_a_proficiencia_nao_sobe(self):
        # C4 da 7a: a proficiência saiu do pratica-registro/1; uma linha com ela fica fora do esquema e do arquivo
        sys.path.insert(0, str(RAIZ / "bep" / "ferramentas"))
        import registro
        self.assertNotIn("proficiencia", json.dumps(registro.esquema("pratica-registro/1")))
        texto = arquivo(linha(PROJ_A, "s1", proficiencia=2))
        self.assertTrue(registro.conferir_arquivo_da_pratica(PROJ_A, "s1", texto))
        with self.assertRaises(ValueError):
            pratica.para_consolidado(texto, PROJ_A, "s1", PA, SAL, ACEITE)

    def test_fora_do_formato_falha_sem_valor(self):
        casos = {
            "campo a mais": arquivo(linha(PROJ_A, "s1", conta="alguem")),
            "outro projeto": arquivo(linha(PROJ_B, "s1")),
            "campos da conversa mudam": arquivo(linha(PROJ_A, "s1"), linha(PROJ_A, "s1", n=2, dia="2026-11-21")),
            "não é json": "{ruim\n",
            "vazio": "",
            "versão do juiz fora": arquivo(linha(PROJ_A, "s1", versao_juiz="outro-1")),
        }
        for nome, texto in casos.items():
            with self.subTest(nome), self.assertRaises(ValueError) as e:
                pratica.para_consolidado(texto, PROJ_A, "s1", PA, SAL, ACEITE)
            self.assertNotIn("alguem", str(e.exception))

    def test_o_dono_e_o_primeiro_autor(self):
        self.assertEqual(pratica.dono([{"login": "x"}, {"login": "y"}]), "x")
        self.assertIsNone(pratica.dono([{"login": None, "nome": "Sem conta"}]))
        self.assertIsNone(pratica.dono([]))


class Carga(Base):
    def test_lista_fechada_entra_e_recusa_por_codigo(self):
        self.origem.publicar({
            f"pratica/{PROJ_A}/s1.jsonl": arquivo(linha(PROJ_A, "s1"), linha(PROJ_A, "s1", n=2, veredito="na")),
            f"pratica/{PROJ_B}/s2.jsonl": arquivo(linha(PROJ_B, "s2")),           # dona B fora da lista
            "pratica/sem-projeto/s3.jsonl": arquivo(linha(PROJ_A, "s3")),        # caminho fora do formato
            f"pratica/{PROJ_A}/s4.jsonl": arquivo(linha(PROJ_B, "s4")),           # projeto do caminho não bate
            "outra/coisa.txt": "nada",
        })
        r = self.rodar(contas={CONTA_A: A})
        f = r["fontes"]["pratica"]
        self.assertEqual(f["motivos"], {"fora_do_caminho": 1, "sem_aceite": 1, "fora_do_contrato": 1})
        self.assertEqual(self.consulta("SELECT pessoa_id, fonte_carga, adaptador FROM conversa_julgada"),
                         [(PA, "pratica", None)])
        self.assertEqual(self.consulta("SELECT COUNT(*), COUNT(ref) FROM pessoa_ocorrencia"), [(2, 0)])
        texto = json.dumps(r, ensure_ascii=False)
        for cru in (CONTA_A, CONTA_B, A, "s1", PROJ_A):
            self.assertNotIn(cru, texto)

    def test_sem_autor_recusa(self):
        self.origem.autores_de["projeto/" + PROJ_A] = []
        self.origem.publicar({f"pratica/{PROJ_A}/s1.jsonl": arquivo(linha(PROJ_A, "s1"))})
        r = self.rodar(contas={CONTA_A: A})
        self.assertEqual(r["fontes"]["pratica"]["motivos"], {"sem_autor": 1})

    def test_incremental_pela_ponta(self):
        self.origem.publicar({f"pratica/{PROJ_A}/s1.jsonl": arquivo(linha(PROJ_A, "s1"))})
        self.rodar(contas={CONTA_A: A})
        self.origem.lidos.clear()
        r = self.rodar(contas={CONTA_A: A}, carregado_em="2026-11-30T10:00:00Z")
        self.assertTrue(r["fontes"]["pratica"]["pulada"])
        self.assertEqual(self.origem.lidos, [])  # a mesma ponta nem é lida
        self.origem.publicar({f"pratica/{PROJ_A}/s5.jsonl": arquivo(linha(PROJ_A, "s5"))})
        r = self.rodar(contas={CONTA_A: A}, carregado_em="2026-11-30T11:00:00Z")
        self.assertFalse(r["fontes"]["pratica"]["pulada"])
        self.assertEqual(self.consulta("SELECT COUNT(*) FROM conversa_julgada"), [(2,)])
        r = self.rodar(contas={CONTA_A: A}, carregado_em="2026-11-30T12:00:00Z", reler=True)
        self.assertFalse(r["fontes"]["pratica"]["pulada"])
        self.assertEqual(self.consulta("SELECT COUNT(*) FROM conversa_julgada"), [(2,)])

    def test_fechado_sem_cadastro_e_sem_lista(self):
        self.origem.publicar({f"pratica/{PROJ_A}/s1.jsonl": arquivo(linha(PROJ_A, "s1"))})
        for contas in (None, {}):
            with self.subTest(contas=contas), self.assertRaises(ValueError):
                self.rodar(contas=contas)
        self.assertEqual(self.origem.lidos, [])

    def test_com_cadastro_a_conta_nas_outras(self):
        self.origem.publicar({f"pratica/{PROJ_A}/s1.jsonl": arquivo(linha(PROJ_A, "s1"))})
        self.rodar(cadastro=Cadastro(aceite(A, outras=[CONTA_A])))
        self.assertEqual(self.consulta("SELECT pessoa_id FROM conversa_julgada"), [(PA,)])

    def test_c2_a_conversa_de_antes_do_aceite_fica_fora(self):
        # C2 da 7a (D115), o lado do módulo: o dia da conversa antes do dia do aceite é recusado; o mesmo dia entra
        self.origem.publicar({f"pratica/{PROJ_A}/s1.jsonl": arquivo(linha(PROJ_A, "s1")),
                              f"pratica/{PROJ_A}/s2.jsonl": arquivo(linha(PROJ_A, "s2", dia="2026-11-21"))})
        r = self.rodar(cadastro=Cadastro(aceite(A, outras=[CONTA_A], em="2026-11-21T15:00:00Z")))
        self.assertEqual(r["fontes"]["pratica"]["motivos"], {"antes_do_aceite": 1})
        self.assertEqual(self.consulta("SELECT COUNT(*) FROM conversa_julgada"), [(1,)])
        self.assertIn("antes_do_aceite", pratica.MOTIVOS)

    def test_c2_a_regra_do_dia(self):
        desde = {"x": "2026-11-21T15:00:00Z"}.get
        self.assertTrue(pratica.antes_do_aceite("2026-11-20", "x", desde))
        self.assertFalse(pratica.antes_do_aceite("2026-11-21", "x", desde))
        self.assertTrue(pratica.antes_do_aceite("2026-11-22", "y", desde))  # sem aceite datado, fora
        self.assertTrue(pratica.antes_do_aceite("ruim", "x", desde))
        self.assertFalse(pratica.antes_do_aceite("2026-11-20", "x", None))  # a lista fechada: o plugin confere

    def test_quem_pediu_para_apagar_nao_entra(self):
        self.origem.publicar({f"pratica/{PROJ_A}/s1.jsonl": arquivo(linha(PROJ_A, "s1"))})
        r = self.rodar(cadastro=Cadastro(aceite(A, outras=[CONTA_A], estado="revogado", revogado_em="2026-11-29",
                                                apagar=True)))
        self.assertNotIn("falhas", r)  # o cadastro rodou: o "nada entrou" é pelo apagar, e não pela recusa dele
        self.assertEqual(r["fontes"]["pratica"]["motivos"], {"sem_aceite": 1})
        self.assertEqual(self.consulta("SELECT COUNT(*) FROM conversa_julgada"), [(0,)])

    def test_a_falha_da_origem_vira_so_o_tipo(self):
        class Quebrada(Origem):
            def ponta(self):
                raise OSError(f"falhou em {CONTA_A}")
        self.origem = Quebrada()
        r = self.rodar(contas={CONTA_A: A})
        self.assertEqual(r["falhas"]["pratica"], "OSError")
        self.assertNotIn(CONTA_A, json.dumps(r))


class OrigemDoServico(unittest.TestCase):
    """A `origem_github.py` com o transporte falso: as leituras, os autores e as falhas, sem o token na mensagem."""

    def setUp(self):
        from adaptadores import origem_github
        self.og = origem_github
        p = mock.patch.dict("os.environ", {"BEP_TESTE_TOKEN": "tok-secreto"})
        p.start()
        self.addCleanup(p.stop)
        texto = arquivo(linha(PROJ_A, "s1"))
        import base64
        self.respostas = {
            "": (200, b"{}"),
            "git/ref/heads/ramo-da-pratica": (200, json.dumps({"object": {"sha": "a" * 40}}).encode()),
            f"git/commits/{'a' * 40}": (200, json.dumps({"tree": {"sha": "b" * 40}}).encode()),
            f"git/trees/{'b' * 40}?recursive=1": (200, json.dumps({"tree": [
                {"path": f"pratica/{PROJ_A}/s1.jsonl", "type": "blob", "mode": "100644", "sha": "c" * 40}]}).encode()),
            f"git/blobs/{'c' * 40}": (200, json.dumps({"content": base64.b64encode(texto.encode()).decode()}).encode()),
            f"commits?sha=projeto%2F{PROJ_A}&per_page=100&page=1": (200, json.dumps([
                {"author": {"login": CONTA_B}, "commit": {"author": {"name": "B"}}},
                {"author": {"login": CONTA_A}, "commit": {"author": {"name": "A"}}}]).encode()),
        }
        self.pedidos = []

    def transporte(self, url, cabecalhos):
        self.pedidos.append(cabecalhos["Authorization"])
        caminho = url.split(f"/repos/dono/registro", 1)[1].lstrip("/")
        return self.respostas.get(caminho, (404, b"{}"))

    def origem(self):
        return self.og.Origem("dono/registro", "ramo-da-pratica", "BEP_TESTE_TOKEN", transporte=self.transporte)

    def test_le_a_branch_e_a_dona(self):
        o = self.origem()
        ponta = o.ponta()
        self.assertEqual(list(o.arquivos(ponta)), [f"pratica/{PROJ_A}/s1.jsonl"])
        linhas, recusas = pratica.ler(o, pratica.identidades_da_lista({CONTA_A: A}), SAL, ACEITE)
        self.assertEqual((len(linhas), recusas), (2, []))
        self.assertEqual(o.autores("projeto/outro-proj-zz99"), [])  # a branch que não existe: sem autor
        self.assertTrue(all(a == "Bearer tok-secreto" for a in self.pedidos))

    def test_falhas_sem_o_token(self):
        casos = {"sem acesso": ("", (403, b"{}")), "árvore cortada": (f"git/trees/{'b' * 40}?recursive=1",
                                                                       (200, b'{"truncated": true, "tree": []}'))}
        for nome, (caminho, resposta) in casos.items():
            with self.subTest(nome):
                self.respostas[caminho] = resposta
                with self.assertRaises(self.og.ErroDaOrigem) as e:
                    o = self.origem()
                    o.arquivos(o.ponta())
                self.assertNotIn("tok-secreto", str(e.exception))
                self.setUp()

    def test_formatos_recusados(self):
        for repo, ref, var in (("sem-barra", "r", "V"), ("d/n", "-r", "V"), ("d/n", "r", "minuscula")):
            with self.subTest(repo=repo, ref=ref, var=var), self.assertRaises(ValueError):
                self.og.Origem(repo, ref, var)


class JobDaPlataforma(unittest.TestCase):
    """O ponto de entrada do job: a prática só liga com tudo; o token fica no ambiente só durante a carga."""

    def setUp(self):
        from adaptadores import databricks_job
        self.dj = databricks_job
        self.pasta = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.pasta, True)
        self.contas = self.pasta / "contas.json"
        self.contas.write_bytes(json.dumps({CONTA_A: A}).encode("utf-8"))

    def args(self, *extra):
        return self.dj.argumentos(["--catalogo", "c", "--schema", "s", *extra])

    def completo(self):
        return self.args("--pratica-repo", "dono/registro", "--pratica-branch", "ramo", "--pratica-contas",
                         str(self.contas), "--pratica-aceite", ACEITE, "--segredo-escopo", "cofre",
                         "--segredo-token", "chave-t", "--segredo-sal", "chave-s")

    @staticmethod
    def cofre(escopo, chave):
        return {"chave-t": " tok-secreto\n", "chave-s": "sal-secreto"}[chave]

    def test_desligada_sem_repo(self):
        self.assertEqual(self.dj.ligar_pratica(self.args(), None), (None, None, None))

    def test_faltando_um_parametro_nao_liga(self):
        a = self.completo()
        a.segredo_sal = ""
        with self.assertRaisesRegex(ValueError, "segredo_sal"):
            self.dj.ligar_pratica(a, self.cofre)
        with self.assertRaisesRegex(ValueError, "cofre"):
            self.dj.ligar_pratica(self.completo(), None)

    def test_o_token_so_durante_a_carga(self):
        visto = {}

        def carga(destino, **k):
            visto["token"] = __import__("os").environ.get(self.dj.VAR_TOKEN)
            visto["sal"], visto["contas"] = k["sal"], k["pratica"]["contas"]
            raise RuntimeError("tok-secreto")
        with mock.patch.object(self.dj.job, "rodar", carga), \
                mock.patch.object(self.dj.databricks, "Adaptador", lambda *a, **k: object()):
            r = self.dj.rodar(self.completo(), object(), self.cofre)
        self.assertEqual(visto, {"token": "tok-secreto", "sal": b"sal-secreto", "contas": {CONTA_A: A}})
        self.assertEqual(r, {"falha": "carga: RuntimeError"})
        self.assertNotIn(self.dj.VAR_TOKEN, __import__("os").environ)

    def test_segredo_com_controle_recusa(self):
        for ruim in ("", "  ", "a\x01b", None):
            with self.subTest(ruim=ruim), self.assertRaises(ValueError):
                self.dj.segredo_limpo(ruim)


class AceiteDoPedido(unittest.TestCase):
    """O lado do registro: o pedido só de pratica/ vai à conferência da prática."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(RAIZ / "bep" / "ferramentas"))
        import registro
        cls.registro = registro

    def test_um_arquivo_novo_passa(self):
        base = {"verificacao/x.txt": "x"}
        pedido = {**base, f"pratica/{PROJ_A}/s1.jsonl": arquivo(linha(PROJ_A, "s1"))}
        caminho, erros = self.registro.conferir_pedido_da_conduta(base, pedido)
        self.assertEqual((caminho, erros), (f"pratica/{PROJ_A}/s1.jsonl", []))

    def test_recusas(self):
        base = {f"pratica/{PROJ_A}/s1.jsonl": arquivo(linha(PROJ_A, "s1"))}
        casos = {
            "muda o que existe": {f"pratica/{PROJ_A}/s1.jsonl": arquivo(linha(PROJ_A, "s1", n=3)),
                                  f"pratica/{PROJ_A}/s2.jsonl": arquivo(linha(PROJ_A, "s2"))},
            "dois arquivos": {**base, f"pratica/{PROJ_A}/s2.jsonl": arquivo(linha(PROJ_A, "s2")),
                              f"pratica/{PROJ_A}/s3.jsonl": arquivo(linha(PROJ_A, "s3"))},
            "com conta": {**base, f"pratica/{PROJ_A}/s2.jsonl": arquivo(linha(PROJ_A, "s2", conta="x"))},
            "com e-mail": {**base, f"pratica/{PROJ_A}/s2.jsonl": arquivo(linha(PROJ_A, "s2")).replace(
                "cowork", "a@b.com")},
            "repetida": {**base, f"pratica/{PROJ_A}/s2.jsonl": arquivo(linha(PROJ_A, "s2"), linha(PROJ_A, "s2"))},
            "false sem cláusula": {**base, f"pratica/{PROJ_A}/s2.jsonl": arquivo(linha(PROJ_A, "s2",
                                                                                         veredito="false"))},
            "motivo fora do na": {**base, f"pratica/{PROJ_A}/s2.jsonl": arquivo(linha(PROJ_A, "s2",
                                                                                         motivo_na="escopo"))},
        }
        for nome, pedido in casos.items():
            with self.subTest(nome):
                self.assertTrue(self.registro.conferir_pedido_da_conduta(base, pedido)[1])

    def test_o_que_o_aceite_deixa_a_carga_aceita(self):
        """Os dois lados concordam: o arquivo que passa no aceite vira consolidado sem recusa."""
        texto = arquivo(linha(PROJ_A, "s1"), linha(PROJ_A, "s1", n=2, veredito="na"),
                        linha(PROJ_A, "s1", n=3, veredito="false", clausula_id="modos:1"))
        self.assertEqual(self.registro.conferir_arquivo_da_pratica(PROJ_A, "s1", texto), [])
        self.assertEqual(len(pratica.para_consolidado(texto, PROJ_A, "s1", PA, SAL, ACEITE)), 4)

    def test_o_esquema_vai_na_verificacao(self):
        self.assertIn("verificacao/esquemas/pratica-registro/1.schema.json", self.registro.arquivos_da_verificacao())


if __name__ == "__main__":
    unittest.main()

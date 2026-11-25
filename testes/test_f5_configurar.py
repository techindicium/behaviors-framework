"""Fase 5: a skill `configurar` e o script da configuração e da verificação (`skills/configurar/scripts/verificar.py`).

O que se prova: o arquivo da skill no formato (o YAML do cabeçalho lê, com os oito passos e a verificação); o
conferidor da configuração (o exemplo passa com os campos em aberto; o segredo, o modo do modelo, o mapeamento do
genérico, o grupo mínimo, os termos, a chave dos textos e o horário são cobrados); a configuração do job que sai dele
passa no `job._config`; a verificação sintética de ponta a ponta (as sessões, a sonda, a máscara e o juiz), também no
modo de sessão; e toda saída vem do arquivo de textos. Só dados inventados; nada de rede."""

from __future__ import annotations

import copy
import io
import json
import re
import shutil
import socket
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
SKILL = RAIZ / "skills" / "configurar"
sys.path.insert(0, str(RAIZ / "plataforma" / "pessoas"))
sys.path.insert(0, str(SKILL / "scripts"))
sys.path.insert(0, str(RAIZ / "referencias" / "agent-behavior" / "validador"))

import agregados  # noqa: E402
import job  # noqa: E402
import textos  # noqa: E402
import validar_behaviors as vb  # noqa: E402
import verificar as v  # noqa: E402

EXEMPLO = SKILL / "assets" / "configuracao.exemplo.json"
FERRAMENTAS = re.compile(r"Databricks|Airflow|Jira|Atlassian|GitHub|GitLab|Snowflake|BigQuery|Redshift|Spark|"
                         r"Unity Catalog|Langfuse", re.I)
DADO_REAL = re.compile(r"R\$\s*\d|\b[\w.+-]+@[\w-]+\.[\w.]+\b")


def exemplo() -> dict:
    return json.loads(EXEMPLO.read_bytes().decode("utf-8"))


def pronta() -> dict:
    c = exemplo()
    c["plataforma"].update(perfil="perfil-ficticio", identidade_de_servico="servico-ficticio",
                           schema="catalogo_ficticio.pessoas", cofre="cofre-ficticio", chave_do_sal="sal-pessoas")
    c["origem_da_telemetria"].update(onde="monitor-ficticio", acesso="liberado pelo admin em 2026-11-20")
    c["telemetria"].update(adaptador="otlp_arquivo", parametros={"pasta": "/volume-ficticio/telemetria"})
    c["cadastro"].update(origem="arquivo fora do git", arquivo="instalacao/local/cadastro.json")
    c["job"]["arquivos"].update(cadastro="/volume-ficticio/cadastro.json", telemetria="/volume-ficticio/telemetria.json")
    c["mascara"].update(lista_local="instalacao/local/proibidos.json", termos_proibidos=["sistema de folha"],
                        arquivo_no_job="/volume-ficticio/termos.json", lista_no_job="/volume-ficticio/lista.json")
    c["job"]["agenda"] = "diaria"
    c["painel"]["onde"] = "assistente de dados"
    return c


class SemRede(unittest.TestCase):
    def setUp(self):
        def recusa(*_a, **_k):
            raise AssertionError("a configuração não usa rede")
        p = mock.patch.object(socket, "socket", recusa)
        p.start()
        self.addCleanup(p.stop)


class ArquivoDaSkill(unittest.TestCase):
    def test_o_cabecalho_le_como_yaml_e_tem_nome_e_descricao(self):
        texto = (SKILL / "SKILL.md").read_bytes().decode("utf-8")
        m = vb.FRONTMATTER.match(texto)
        fm = vb.ler_yaml(m.group(1))
        self.assertEqual(fm["name"], "configurar")
        self.assertTrue(isinstance(fm["description"], str) and 50 < len(fm["description"]) <= 1024)
        for linha in m.group(1).splitlines():  # ": " só dentro das aspas
            chave, _, valor = linha.partition(": ")
            self.assertTrue(valor.startswith('"') or ": " not in valor, linha)

    def test_os_oito_passos_e_a_verificacao(self):
        texto = (SKILL / "SKILL.md").read_bytes().decode("utf-8")
        for n in range(1, 9):
            self.assertIn(f"### {n}. ", texto)
        self.assertIn("## A verificação", texto)
        for regra in ("nunca escolhe", "num terminal à parte", "Sem consentimento", "A_CONFIRMAR"):
            self.assertIn(regra, texto)
        for ref in ("references/telemetria.md", "assets/configuracao.exemplo.json", "scripts/verificar.py"):
            self.assertTrue((SKILL / ref).is_file(), ref)

    def test_agnostica_e_sem_dado_real(self):
        for p in sorted(SKILL.rglob("*")):
            if p.is_file() and p.suffix in (".md", ".json", ".py"):
                t = p.read_bytes().decode("utf-8")
                self.assertIsNone(FERRAMENTAS.search(t), p.name)
                for m in DADO_REAL.finditer(t):
                    self.assertTrue(m.group(0).endswith("@exemplo.invalid"), p.name)


class Conferir(SemRede):
    def test_o_exemplo_passa_com_campos_em_aberto(self):
        erros, abertos = v.conferir_configuracao(exemplo())
        self.assertEqual(erros, [])
        self.assertIn("plataforma.perfil", abertos)
        self.assertIn("telemetria.adaptador", abertos)

    def test_a_pronta_passa_sem_nada_em_aberto(self):
        self.assertEqual(v.conferir_configuracao(pronta()), ([], []))

    def test_o_que_e_cobrado(self):
        def com(**mudar):
            c = pronta()
            for caminho, valor in mudar.items():
                alvo = c
                partes = caminho.split("__")
                for p in partes[:-1]:
                    alvo = alvo[p]
                alvo[partes[-1]] = valor
            return c
        token = "Bearer " + "x9" * 20
        casos = {
            "esquema": com(esquema="outro/1"),
            "idioma": com(idioma="fr"),
            "secao": com(painel="nenhum"),
            "texto": com(plataforma__schema=""),
            "segredo": com(plataforma__chave_do_sal=token),
            "modelo_modo": com(modelo__modo="local"),
            "modelo_provedor": com(modelo__modo="api", modelo__provedor=None,
                                   plataforma__chave_do_modelo="A_CONFIRMAR", job__arquivos__modelo="A_CONFIRMAR"),
            "mapeamento": com(telemetria__adaptador="generico"),
            "grupo_minimo": com(cadastro__grupo_minimo=3),
            "termos": com(mascara__termos_proibidos="sistema"),
            "textos_individuais": com(textos_individuais="sim"),
            "horario": com(job__horario="ligado"),
        }
        for caso, c in casos.items():
            with self.subTest(caso):
                erros, _ = v.conferir_configuracao(c)
                self.assertEqual(len(erros), 1, erros)
                self.assertNotIn("x9x9", erros[0])  # o segredo nunca volta na mensagem

    def test_o_segredo_cru_aninhado_e_em_lista(self):
        """Crítica da fase 7: o token cru (sem `Bearer`), em qualquer nível e em lista, e a chave com nome de segredo
        dentro de um valor aninhado (`cabecalhos`) são recusados; a mensagem nunca traz o valor. Os tokens são
        fictícios, montados aqui."""
        crus = {"dapi": "dapi" + "0a1b" * 8, "DAPI": "DAPI" + "0A1B" * 8, "pat": "git" + "hub_pat_" + "x9Y8" * 6,
                "sk": "sk-ant-" + "q7w8" * 6, "hex40": "a1" * 20}
        for nome, token in crus.items():
            with self.subTest(nome=nome):
                c = pronta()
                c["plataforma"]["cofre"] = token
                erros, _ = v.conferir_configuracao(c)
                self.assertEqual(erros, [textos.texto("configurar.erro.segredo", campo="plataforma.cofre")])
        token = crus["sk"]

        def api(**mais):
            c = pronta()
            c["modelo"] = {"modo": "api", "provedor": "anthropic", "variavel_credencial": "VAR_FICTICIA", **mais}
            c["plataforma"]["chave_do_modelo"] = "chave-do-modelo"
            c["job"]["arquivos"]["modelo"] = "/volume-ficticio/modelo.json"
            return c
        casos = {
            "telemetria aninhada": (lambda c: c["telemetria"]["parametros"].update(
                conexao={"extra": {"valor": crus["dapi"]}}), "telemetria.parametros.conexao.extra.valor"),
            "telemetria em lista": (lambda c: c["telemetria"]["parametros"].update(extras=["ok", token]),
                                    "telemetria.parametros.extras[1]"),
        }
        for caso, (mudar, campo) in casos.items():
            with self.subTest(caso):
                c = pronta()
                mudar(c)
                erros, _ = v.conferir_configuracao(c)
                self.assertIn(textos.texto("configurar.erro.segredo", campo=campo), erros)
        for caso, c, campo in (("cabecalho com o token", api(cabecalhos={"x-api-key": token}),
                                "modelo.cabecalhos.x-api-key"),
                               ("cabecalho com nome de segredo", api(cabecalhos={"x-api-key": "curto"}),
                                "modelo.cabecalhos.x-api-key"),
                               ("lista no modelo", api(extras=[token]), "modelo.extras[0]"),
                               ("hex no modelo", api(endpoint_extra=crus["hex40"]), "modelo.endpoint_extra")):
            with self.subTest(caso):
                erros, _ = v.conferir_configuracao(c)
                self.assertIn(textos.texto("configurar.erro.segredo", campo=campo), erros)
                self.assertFalse(any(token in e or "curto" in e or crus["hex40"] in e for e in erros))
        # o que é nome passa: a variável da credencial e o orçamento de tokens no primeiro nível
        self.assertEqual(v.conferir_configuracao(api(orcamento_tokens_juiz=1000))[0], [])

    def test_o_para_job_nao_imprime_o_segredo_do_mapeamento_lido(self):
        """O mapeamento no arquivo não passa pelo `conferir`: a última guarda do `para-job` o pega antes de imprimir."""
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        token = "dapi" + "0a1b" * 8
        mapa = {"esquema": "mapeamento-telemetria/1",
                "campos": {"sessao": "s", "pessoa": "p", "hora": "h", "papel": "r", "texto": "t",
                           "extras": {"x": token}},
                "papeis": {"pessoa": ["u"], "ia": ["a"]}, "superficie": {"fixa": "code"}}
        (tmp / "mapa.json").write_bytes(json.dumps(mapa).encode("utf-8"))
        c = pronta()
        c["telemetria"].update(adaptador="generico", mapeamento="mapa.json")
        arq = tmp / "configuracao.json"
        arq.write_bytes(json.dumps(c).encode("utf-8"))
        saida = io.StringIO()
        with redirect_stdout(saida):
            self.assertEqual(v.main(["para-job", "--config", str(arq)]), 1)
        self.assertNotIn(token, saida.getvalue())
        self.assertNotIn("--segredo-escopo", saida.getvalue())

    def test_o_generico_com_o_mapeamento(self):
        """Junção das fases 3 a 6: a seção `telemetria` é a que o job lê, e o mapeamento é o `mapeamento-telemetria/1`
        (inteiro, ou o caminho do arquivo dele)."""
        mapa = {"esquema": "mapeamento-telemetria/1",
                "campos": {"sessao": "sessao_id", "pessoa": "usuario", "hora": "instante", "papel": "quem",
                           "texto": "conteudo"},
                "papeis": {"pessoa": ["humano"], "ia": ["assistente"]}, "superficie": {"fixa": "code"}}
        for m in (mapa, "mapa-da-telemetria.json"):
            with self.subTest(m=m):
                c = pronta()
                c["telemetria"].update(adaptador="generico", mapeamento=m)
                self.assertEqual(v.conferir_configuracao(c), ([], []))
        sem_superficie = {k: x for k, x in mapa.items() if k != "superficie"}
        for ruim in ({"eventos": "eventos_ficticios"}, sem_superficie):
            with self.subTest(ruim=ruim):
                c = pronta()
                c["telemetria"].update(adaptador="generico", mapeamento=ruim)
                erros, _ = v.conferir_configuracao(c)
                self.assertEqual(len(erros), 1, erros)
                self.assertTrue(erros[0].startswith("telemetria.mapeamento:"), erros)

    def test_o_modo_api_deixa_o_provedor_em_aberto(self):
        c = pronta()
        c["modelo"].update(modo="api", provedor="A_CONFIRMAR")
        c["plataforma"]["chave_do_modelo"] = "A_CONFIRMAR"
        c["job"]["arquivos"]["modelo"] = "A_CONFIRMAR"
        self.assertEqual(v.conferir_configuracao(c), (
            [], ["job.arquivos.modelo", "modelo.provedor", "plataforma.chave_do_modelo"]))

    def test_o_grupo_minimo_e_o_do_job(self):
        """Crítica da fase 5: o job suprime só abaixo do `agregados.K`. Um mínimo maior seria uma promessa que ele não
        cumpre: até o job ler o valor (fase 8), é erro, como o menor."""
        for k in (agregados.K - 1, agregados.K + 1, 10, True, "5"):
            with self.subTest(k=k):
                c = pronta()
                c["cadastro"]["grupo_minimo"] = k
                erros, _ = v.conferir_configuracao(c)
                self.assertEqual(erros, [textos.texto("configurar.erro.grupo_minimo", k=agregados.K)])
        self.assertEqual(v.conferir_configuracao(pronta()), ([], []))
        self.assertFalse(hasattr(v, "avisos"))

    def test_o_job_aceita_o_que_sai_da_configuracao(self):
        for ligada in (True, False):
            c = pronta()
            c["textos_individuais"] = ligada
            saida = v.para_job(c)
            cfg = job._config(saida["config"])
            self.assertEqual((cfg["textos_individuais"], cfg["idioma"]), (ligada, "pt"))
            self.assertEqual(cfg["descoberta"], {"termos_proibidos": ["sistema de folha"]})
            sim = "sim" if ligada else "nao"
            self.assertEqual(saida["parametros"], [
                "--catalogo", "catalogo_ficticio", "--schema", "pessoas", "--segredo-escopo", "cofre-ficticio",
                "--segredo-sal", "sal-pessoas", "--termos-proibidos", "/volume-ficticio/termos.json",
                "--cadastro", "/volume-ficticio/cadastro.json", "--telemetria", "/volume-ficticio/telemetria.json",
                "--lista-local", "/volume-ficticio/lista.json", "--textos-individuais", sim, "--idioma", "pt"])
            self.assertEqual(saida["variaveis"], {
                "catalogo": "catalogo_ficticio", "schema": "pessoas", "segredo_escopo": "cofre-ficticio",
                "segredo_sal": "sal-pessoas", "termos_proibidos": "/volume-ficticio/termos.json",
                "cadastro": "/volume-ficticio/cadastro.json", "telemetria": "/volume-ficticio/telemetria.json",
                "lista_local": "/volume-ficticio/lista.json", "modelo": "", "segredo_modelo": "",
                "textos_individuais": sim, "idioma": "pt", "horario": "PAUSED"})
            # a lista local vai como o cadastro: só o caminho no volume e o de onde copiar, nunca o conteúdo
            self.assertEqual(saida["arquivo_da_lista_local"], {"caminho": "/volume-ficticio/lista.json",
                                                               "copiar_de": "instalacao/local/proibidos.json"})
            self.assertEqual(saida["arquivo_dos_termos"], {
                "caminho": "/volume-ficticio/termos.json",
                "conteudo": {"esquema": "termos-proibidos/1", "termos": ["sistema de folha"]}})
            self.assertEqual(saida["horario"], "PAUSED")

    def test_sem_termos_nao_ha_arquivo(self):
        c = pronta()
        c["mascara"].update(termos_proibidos=[], arquivo_no_job=None)
        self.assertEqual(v.conferir_configuracao(c), ([], []))
        saida = v.para_job(c)
        self.assertNotIn("descoberta", saida["config"])
        self.assertIsNone(saida["arquivo_dos_termos"])
        self.assertEqual(saida["variaveis"]["termos_proibidos"], "")
        c["plataforma"]["schema"] = "pessoas"  # a plataforma de um nível só
        self.assertNotIn("--catalogo", v.para_job(c)["parametros"])

    def test_com_termos_o_arquivo_e_cobrado(self):
        for valor, esperado in ((None, 1), ("", 1), (v.EM_ABERTO, 0)):
            with self.subTest(valor=valor):
                c = pronta()
                c["mascara"]["arquivo_no_job"] = valor
                erros, abertos = v.conferir_configuracao(c)
                self.assertEqual(len(erros), esperado, erros)
                self.assertEqual("mascara.arquivo_no_job" in abertos, valor == v.EM_ABERTO)

    def test_os_termos_chegam_ao_job(self):
        """Crítica da fase 5: os termos do passo 6 chegam à descoberta do job, pelo arquivo que o `para-job` monta."""
        from adaptadores import databricks_job
        import descoberta
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        saida = v.para_job(pronta())
        arquivo = tmp / "termos.json"
        arquivo.write_bytes(json.dumps(saida["arquivo_dos_termos"]["conteudo"]).encode("utf-8"))
        parametros = list(saida["parametros"])
        parametros[parametros.index("--termos-proibidos") + 1] = str(arquivo)
        for fora in ("--cadastro", "--telemetria", "--lista-local"):  # a coleta tem o teste dela (`test_juncao_...`)
            i = parametros.index(fora)
            del parametros[i:i + 2]
        a = databricks_job.argumentos(parametros)
        visto = {}

        def rodar(_destino, **k):
            visto.update(k)
            return {"ok": True}
        with mock.patch.object(databricks_job.databricks, "Adaptador", lambda *_a, **_k: object()), \
                mock.patch.object(databricks_job.job, "rodar", rodar):
            self.assertEqual(databricks_job.rodar(a, executor=None), {"ok": True})
        cfg = job._config(visto["config"])
        self.assertEqual(cfg["descoberta"], {"termos_proibidos": ["sistema de folha"]})
        self.assertIn(("sistema", "de", "folha"), descoberta.termos_proibidos(["time-ficticio-1"], cfg["descoberta"]))
        # o arquivo fora do formato faz o job falhar antes de rodar, sem o termo na mensagem
        arquivo.write_bytes(json.dumps({"termos": ["sistema de folha"]}).encode("utf-8"))
        r = databricks_job.rodar(a, executor=None)
        self.assertEqual(r, {"falha": "ler os termos: ValueError"})

    def test_o_para_job_com_campos_em_aberto(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        so_o_painel = pronta()
        so_o_painel["painel"]["onde"] = v.EM_ABERTO
        sem_cofre = pronta()
        sem_cofre["plataforma"]["cofre"] = v.EM_ABERTO
        for nome, c, codigo, monta in (("pronta", pronta(), 0, True), ("painel", so_o_painel, 2, True),
                                       ("cofre", sem_cofre, 2, False), ("exemplo", exemplo(), 2, False)):
            with self.subTest(nome):
                arq = tmp / f"{nome}.json"
                arq.write_bytes(json.dumps(c).encode("utf-8"))
                saida = io.StringIO()
                with redirect_stdout(saida):
                    self.assertEqual(v.main(["para-job", "--config", str(arq)]), codigo)
                self.assertEqual("--segredo-escopo" in saida.getvalue(), monta)

    def test_a_linha_de_comando(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        for nome, c, codigo in (("aberta", exemplo(), 2), ("pronta", pronta(), 0),
                                ("errada", {**pronta(), "textos_individuais": 1}, 1)):
            with self.subTest(nome):
                arq = tmp / f"{nome}.json"
                arq.write_bytes(json.dumps(c).encode("utf-8"))
                saida = io.StringIO()
                with redirect_stdout(saida):
                    self.assertEqual(v.main(["conferir", "--config", str(arq)]), codigo)
                self.assertTrue(saida.getvalue().strip())


class Verificacao(SemRede):
    def test_a_conversa_de_demonstracao_e_um_conversa_2(self):
        import contrato
        self.assertEqual(contrato.validar_conversa(v.conversa_demo()), [])

    def test_a_verificacao_sintetica_de_ponta_a_ponta(self):
        codigo, linhas = v.verificar()
        self.assertEqual(codigo, 0, linhas)
        self.assertEqual(linhas[-1], textos.texto("verificar.ok"))
        texto = "\n".join(linhas)
        self.assertIn(textos.texto("verificar.sonda_ok"), texto)
        self.assertNotIn(v.IDENTIDADE_DEMO, texto)
        self.assertTrue(any(l.startswith("3. ") for l in linhas))

    def test_o_modo_de_sessao_para_no_dossie_e_o_fechar_consolida(self):
        pasta = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, pasta, True)
        codigo, linhas = v.verificar(juiz="sessao", pasta=pasta)
        self.assertEqual(codigo, 0, linhas)
        (dossie_arq,) = sorted(pasta.rglob("dossie.json"))
        dossie = json.loads(dossie_arq.read_bytes().decode("utf-8"))
        self.assertNotIn(v.IDENTIDADE_DEMO, (pasta / "eventos.jsonl").read_bytes().decode("utf-8"))
        # a sessão escreve o julgamento (aqui, o de demonstração) e fecha
        saida = pasta / dossie["saida"]
        saida.write_bytes(json.dumps(v.julgamento_sintetico(pasta, dossie, "pt")).encode("utf-8"))
        self.assertEqual(v.fechar(pasta)[0], 0)

    def test_o_que_ainda_esta_em_aberto(self):
        """Junção das fases 3 a 6: o juiz pela conta da empresa e a fonte real ligam; sem a configuração deles, a
        verificação diz o que falta e sai com 2 (os testes de quando ligam estão em `test_juncao_configurar`)."""
        codigo, linhas = v.verificar(juiz="api")
        self.assertEqual((codigo, linhas[-1]), (2, textos.texto("verificar.juiz_api_sem_modelo")))
        saida = io.StringIO()
        with redirect_stdout(saida):
            self.assertEqual(v.main(["verificar", "--real"]), 2)
        self.assertIn(textos.texto("verificar.real_falta", campos="--config"), saida.getvalue())

    def test_a_mascara_que_falha_para_a_verificacao(self):
        with mock.patch.object(v.mascara, "mascarar_conversa", lambda linhas, nomes=None: copy.deepcopy(linhas)):
            codigo, linhas = v.verificar()
        self.assertEqual(codigo, 1)
        self.assertEqual(linhas[-2:], [textos.texto("verificar.mascara_falhou"),
                                       textos.texto("verificar.falhou", passo=2)])

    def test_toda_saida_vem_dos_textos(self):
        """Nenhuma mensagem solta no script: os `print` só imprimem textos ou o JSON do job."""
        fonte = (SKILL / "scripts" / "verificar.py").read_bytes().decode("utf-8")
        for m in re.finditer(r"print\((.+)\)", fonte):
            self.assertRegex(m.group(1), r"textos\.texto|linha|aviso|json\.dumps|f\"- \{e\}\"")
        chaves = set(re.findall(r"\"((?:verificar|configurar)\.[a-z_.]+)\"", fonte))
        self.assertTrue(chaves)
        self.assertEqual(chaves - set(textos.carregar("pt")), set())


if __name__ == "__main__":
    unittest.main()

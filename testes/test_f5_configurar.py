"""Fase 5: a skill `configurar` e o script da configuração e da verificação (`skills/configure/scripts/verify.py`).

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
SKILL = RAIZ / "skills" / "configure"
sys.path.insert(0, str(RAIZ / "platform" / "people"))
sys.path.insert(0, str(SKILL / "scripts"))
sys.path.insert(0, str(RAIZ / "references" / "agent-behavior" / "validator"))

import aggregates as agregados  # noqa: E402
import job  # noqa: E402
import texts as textos  # noqa: E402
import validate_behaviors as vb  # noqa: E402
import verify as v  # noqa: E402

EXEMPLO = SKILL / "assets" / "config.example.json"
FERRAMENTAS = re.compile(r"Databricks|Airflow|Jira|Atlassian|GitHub|GitLab|Snowflake|BigQuery|Redshift|Spark|"
                         r"Unity Catalog|Langfuse", re.I)
DADO_REAL = re.compile(r"R\$\s*\d|\b[\w.+-]+@[\w-]+\.[\w.]+\b")


def exemplo() -> dict:
    return json.loads(EXEMPLO.read_bytes().decode("utf-8"))


def pronta() -> dict:
    c = exemplo()
    c["platform"].update(profile="perfil-ficticio", service_identity="servico-ficticio",
                         schema="catalogo_ficticio.pessoas", secret_store="cofre-ficticio", salt_key="sal-pessoas")
    c["telemetry_origin"].update(where="monitor-ficticio", access="liberado pelo admin em 2026-11-20")
    c["telemetry"].update(adapter="otlp_file", params={"folder": "/volume-ficticio/telemetria"})
    c["roster"].update(origin="arquivo fora do git", file="instalacao/local/cadastro.json")
    c["job"]["files"].update(roster="/volume-ficticio/cadastro.json", telemetry="/volume-ficticio/telemetria.json")
    c["mask"].update(local_list="instalacao/local/proibidos.json", forbidden_terms=["sistema de folha"],
                     terms_file_in_job="/volume-ficticio/termos.json", local_list_in_job="/volume-ficticio/lista.json")
    c["job"]["schedule"] = "diaria"
    c["dashboard"]["where"] = "assistente de dados"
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
        fm = vb.read_yaml(m.group(1))
        self.assertEqual(fm["name"], "configure")
        self.assertTrue(isinstance(fm["description"], str) and 50 < len(fm["description"]) <= 1024)
        for linha in m.group(1).splitlines():  # ": " só dentro das aspas
            chave, _, valor = linha.partition(": ")
            self.assertTrue(valor.startswith('"') or ": " not in valor, linha)

    def test_os_oito_passos_e_a_verificacao(self):
        texto = (SKILL / "SKILL.md").read_bytes().decode("utf-8")
        for n in range(1, 9):
            self.assertIn(f"### {n}. ", texto)
        self.assertIn("## The verification", texto)
        for regra in ("never choose", "in a separate terminal", "No consent", "A_CONFIRMAR"):
            self.assertIn(regra, texto)
        for ref in ("references/telemetry.md", "assets/config.example.json", "scripts/verify.py"):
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
        erros, abertos = v.check_config(exemplo())
        self.assertEqual(erros, [])
        self.assertIn("platform.profile", abertos)
        self.assertIn("telemetry.adapter", abertos)

    def test_a_pronta_passa_sem_nada_em_aberto(self):
        self.assertEqual(v.check_config(pronta()), ([], []))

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
            "esquema": com(schema="outro/1"),
            "idioma": com(language="fr"),
            "secao": com(dashboard="nenhum"),
            "texto": com(platform__schema=""),
            "segredo": com(platform__salt_key=token),
            "modelo_modo": com(model__mode="local"),
            "modelo_provedor": com(model__mode="api", model__provider=None,
                                   platform__model_key="A_CONFIRMAR", job__files__model="A_CONFIRMAR"),
            "mapeamento": com(telemetry__adapter="generic"),
            "grupo_minimo": com(roster__min_group_size=3),
            "termos": com(mask__forbidden_terms="sistema"),
            "textos_individuais": com(individual_texts="sim"),
            "pause_status": com(job__pause_status="ligado"),
        }
        for caso, c in casos.items():
            with self.subTest(caso):
                erros, _ = v.check_config(c)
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
                c["platform"]["secret_store"] = token
                erros, _ = v.check_config(c)
                self.assertEqual(erros, [textos.text("configurar.erro.segredo", campo="platform.secret_store")])
        token = crus["sk"]

        def api(**mais):
            c = pronta()
            c["model"] = {"mode": "api", "provider": "anthropic", "credential_variable": "VAR_FICTICIA", **mais}
            c["platform"]["model_key"] = "chave-do-modelo"
            c["job"]["files"]["model"] = "/volume-ficticio/modelo.json"
            return c
        casos = {
            "telemetria aninhada": (lambda c: c["telemetry"]["params"].update(
                conexao={"extra": {"valor": crus["dapi"]}}), "telemetry.params.conexao.extra.valor"),
            "telemetria em lista": (lambda c: c["telemetry"]["params"].update(extras=["ok", token]),
                                    "telemetry.params.extras[1]"),
        }
        for caso, (mudar, campo) in casos.items():
            with self.subTest(caso):
                c = pronta()
                mudar(c)
                erros, _ = v.check_config(c)
                self.assertIn(textos.text("configurar.erro.segredo", campo=campo), erros)
        for caso, c, campo in (("cabecalho com o token", api(cabecalhos={"x-api-key": token}),
                                "model.cabecalhos.x-api-key"),
                               ("cabecalho com nome de segredo", api(cabecalhos={"x-api-key": "curto"}),
                                "model.cabecalhos.x-api-key"),
                               ("lista no modelo", api(extras=[token]), "model.extras[0]"),
                               ("hex no modelo", api(endpoint_extra=crus["hex40"]), "model.endpoint_extra")):
            with self.subTest(caso):
                erros, _ = v.check_config(c)
                self.assertIn(textos.text("configurar.erro.segredo", campo=campo), erros)
                self.assertFalse(any(token in e or "curto" in e or crus["hex40"] in e for e in erros))
        # o que é nome passa: a variável da credencial e o orçamento de tokens no primeiro nível
        self.assertEqual(v.check_config(api(judge_token_budget=1000))[0], [])

    def test_o_para_job_nao_imprime_o_segredo_do_mapeamento_lido(self):
        """O mapeamento no arquivo não passa pelo `conferir`: a última guarda do `para-job` o pega antes de imprimir."""
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        token = "dapi" + "0a1b" * 8
        mapa = {"schema": "telemetry-mapping/1",
                "fields": {"session": "s", "person": "p", "time": "h", "role": "r", "text": "t",
                           "extras": {"x": token}},
                "roles": {"pessoa": ["u"], "ia": ["a"]}, "surface": {"fixed": "code"}}
        (tmp / "mapa.json").write_bytes(json.dumps(mapa).encode("utf-8"))
        c = pronta()
        c["telemetry"].update(adapter="generic", mapping="mapa.json")
        arq = tmp / "configuracao.json"
        arq.write_bytes(json.dumps(c).encode("utf-8"))
        saida = io.StringIO()
        with redirect_stdout(saida):
            self.assertEqual(v.main(["for-job", "--config", str(arq)]), 1)
        self.assertNotIn(token, saida.getvalue())
        self.assertNotIn("--secret-store", saida.getvalue())

    def test_o_generico_com_o_mapeamento(self):
        """Junção das fases 3 a 6: a seção `telemetria` é a que o job lê, e o mapeamento é o `telemetry-mapping/1`
        (inteiro, ou o caminho do arquivo dele)."""
        mapa = {"schema": "telemetry-mapping/1",
                "fields": {"session": "sessao_id", "person": "usuario", "time": "instante", "role": "quem",
                           "text": "conteudo"},
                "roles": {"pessoa": ["humano"], "ia": ["assistente"]}, "surface": {"fixed": "code"}}
        for m in (mapa, "mapa-da-telemetria.json"):
            with self.subTest(m=m):
                c = pronta()
                c["telemetry"].update(adapter="generic", mapping=m)
                self.assertEqual(v.check_config(c), ([], []))
        sem_superficie = {k: x for k, x in mapa.items() if k != "surface"}
        for ruim in ({"eventos": "eventos_ficticios"}, sem_superficie):
            with self.subTest(ruim=ruim):
                c = pronta()
                c["telemetry"].update(adapter="generic", mapping=ruim)
                erros, _ = v.check_config(c)
                self.assertEqual(len(erros), 1, erros)
                self.assertTrue(erros[0].startswith("telemetria.mapeamento:"), erros)

    def test_o_modo_api_deixa_o_provedor_em_aberto(self):
        c = pronta()
        c["model"].update(mode="api", provider="A_CONFIRMAR")
        c["platform"]["model_key"] = "A_CONFIRMAR"
        c["job"]["files"]["model"] = "A_CONFIRMAR"
        self.assertEqual(v.check_config(c), (
            [], ["job.files.model", "model.provider", "platform.model_key"]))

    def test_o_grupo_minimo_e_o_do_job(self):
        """Crítica da fase 5: o job suprime só abaixo do `aggregates.K`. Um mínimo maior seria uma promessa que ele não
        cumpre: até o job ler o valor (fase 8), é erro, como o menor."""
        for k in (agregados.K - 1, agregados.K + 1, 10, True, "5"):
            with self.subTest(k=k):
                c = pronta()
                c["roster"]["min_group_size"] = k
                erros, _ = v.check_config(c)
                self.assertEqual(erros, [textos.text("configurar.erro.grupo_minimo", k=agregados.K)])
        self.assertEqual(v.check_config(pronta()), ([], []))
        self.assertFalse(hasattr(v, "avisos"))

    def test_o_job_aceita_o_que_sai_da_configuracao(self):
        for ligada in (True, False):
            c = pronta()
            c["individual_texts"] = ligada
            saida = v.for_job(c)
            cfg = job._config(saida["config"])
            self.assertEqual((cfg["individual_texts"], cfg["language"]), (ligada, "pt"))
            self.assertEqual(cfg["discovery"], {"forbidden_terms": ["sistema de folha"]})
            sim = "sim" if ligada else "nao"
            self.assertEqual(saida["parameters"], [
                "--catalog", "catalogo_ficticio", "--schema", "pessoas", "--secret-store", "cofre-ficticio",
                "--salt-key", "sal-pessoas", "--forbidden-terms", "/volume-ficticio/termos.json",
                "--roster", "/volume-ficticio/cadastro.json", "--telemetry", "/volume-ficticio/telemetria.json",
                "--local-list", "/volume-ficticio/lista.json", "--individual-texts", sim, "--language", "pt"])
            self.assertEqual(saida["variables"], {
                "catalog": "catalogo_ficticio", "schema": "pessoas", "secret_store": "cofre-ficticio",
                "salt_key": "sal-pessoas", "forbidden_terms": "/volume-ficticio/termos.json",
                "roster": "/volume-ficticio/cadastro.json", "telemetry": "/volume-ficticio/telemetria.json",
                "local_list": "/volume-ficticio/lista.json", "model": "", "model_key": "",
                "individual_texts": sim, "language": "pt", "pause_status": "PAUSED"})
            # a lista local vai como o cadastro: só o caminho no volume e o de onde copiar, nunca o conteúdo
            self.assertEqual(saida["local_list_file"], {"path": "/volume-ficticio/lista.json",
                                                      "copy_from": "instalacao/local/proibidos.json"})
            self.assertEqual(saida["terms_file"], {
                "path": "/volume-ficticio/termos.json",
                "content": {"schema": "forbidden-terms/1", "terms": ["sistema de folha"]}})
            self.assertEqual(saida["pause_status"], "PAUSED")

    def test_sem_termos_nao_ha_arquivo(self):
        c = pronta()
        c["mask"].update(forbidden_terms=[], terms_file_in_job=None)
        self.assertEqual(v.check_config(c), ([], []))
        saida = v.for_job(c)
        self.assertNotIn("discovery", saida["config"])
        self.assertIsNone(saida["terms_file"])
        self.assertEqual(saida["variables"]["forbidden_terms"], "")
        c["platform"]["schema"] = "pessoas"  # a plataforma de um nível só
        self.assertNotIn("--catalog", v.for_job(c)["parameters"])

    def test_com_termos_o_arquivo_e_cobrado(self):
        for valor, esperado in ((None, 1), ("", 1), (v.TO_CONFIRM, 0)):
            with self.subTest(valor=valor):
                c = pronta()
                c["mask"]["terms_file_in_job"] = valor
                erros, abertos = v.check_config(c)
                self.assertEqual(len(erros), esperado, erros)
                self.assertEqual("mask.terms_file_in_job" in abertos, valor == v.TO_CONFIRM)

    def test_os_termos_chegam_ao_job(self):
        """Crítica da fase 5: os termos do passo 6 chegam à descoberta do job, pelo arquivo que o `para-job` monta."""
        from adapters import databricks_job
        import discovery as descoberta
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        saida = v.for_job(pronta())
        arquivo = tmp / "termos.json"
        arquivo.write_bytes(json.dumps(saida["terms_file"]["content"]).encode("utf-8"))
        parametros = list(saida["parameters"])
        parametros[parametros.index("--forbidden-terms") + 1] = str(arquivo)
        for fora in ("--roster", "--telemetry", "--local-list"):  # a coleta tem o teste dela (`test_juncao_...`)
            i = parametros.index(fora)
            del parametros[i:i + 2]
        a = databricks_job.parse_args(parametros)
        visto = {}

        def rodar(_destino, **k):
            visto.update(k)
            return {"ok": True}
        with mock.patch.object(databricks_job.databricks, "Adapter", lambda *_a, **_k: object()), \
                mock.patch.object(databricks_job.job, "run", rodar):
            self.assertEqual(databricks_job.run(a, executor=None), {"ok": True})
        cfg = job._config(visto["config"])
        self.assertEqual(cfg["discovery"], {"forbidden_terms": ["sistema de folha"]})
        self.assertIn(("sistema", "de", "folha"), descoberta.forbidden_terms(["time-ficticio-1"], cfg["discovery"]))
        # o arquivo fora do formato faz o job falhar antes de rodar, sem o termo na mensagem
        arquivo.write_bytes(json.dumps({"termos": ["sistema de folha"]}).encode("utf-8"))
        r = databricks_job.run(a, executor=None)
        self.assertEqual(r, {"failure": "ler os termos: ValueError"})

    def test_o_para_job_com_campos_em_aberto(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        so_o_painel = pronta()
        so_o_painel["dashboard"]["where"] = v.TO_CONFIRM
        sem_cofre = pronta()
        sem_cofre["platform"]["secret_store"] = v.TO_CONFIRM
        for nome, c, codigo, monta in (("pronta", pronta(), 0, True), ("painel", so_o_painel, 2, True),
                                       ("cofre", sem_cofre, 2, False), ("exemplo", exemplo(), 2, False)):
            with self.subTest(nome):
                arq = tmp / f"{nome}.json"
                arq.write_bytes(json.dumps(c).encode("utf-8"))
                saida = io.StringIO()
                with redirect_stdout(saida):
                    self.assertEqual(v.main(["for-job", "--config", str(arq)]), codigo)
                self.assertEqual("--secret-store" in saida.getvalue(), monta)

    def test_a_linha_de_comando(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        for nome, c, codigo in (("aberta", exemplo(), 2), ("pronta", pronta(), 0),
                                ("errada", {**pronta(), "individual_texts": 1}, 1)):
            with self.subTest(nome):
                arq = tmp / f"{nome}.json"
                arq.write_bytes(json.dumps(c).encode("utf-8"))
                saida = io.StringIO()
                with redirect_stdout(saida):
                    self.assertEqual(v.main(["check", "--config", str(arq)]), codigo)
                self.assertTrue(saida.getvalue().strip())


class Verificacao(SemRede):
    def test_a_conversa_de_demonstracao_e_um_conversa_2(self):
        import contract as contrato
        self.assertEqual(contrato.validate_conversation(v.demo_conversation()), [])

    def test_a_verificacao_sintetica_de_ponta_a_ponta(self):
        codigo, linhas = v.verify()
        self.assertEqual(codigo, 0, linhas)
        self.assertEqual(linhas[-1], textos.text("verificar.ok"))
        texto = "\n".join(linhas)
        self.assertIn(textos.text("verificar.sonda_ok"), texto)
        self.assertNotIn(v.DEMO_IDENTITY, texto)
        self.assertTrue(any(l.startswith("3. ") for l in linhas))

    def test_o_modo_de_sessao_para_no_dossie_e_o_fechar_consolida(self):
        pasta = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, pasta, True)
        codigo, linhas = v.verify(judge="session", folder=pasta)
        self.assertEqual(codigo, 0, linhas)
        (dossie_arq,) = sorted(pasta.rglob("dossie.json"))
        dossie = json.loads(dossie_arq.read_bytes().decode("utf-8"))
        self.assertNotIn(v.DEMO_IDENTITY, (pasta / "eventos.jsonl").read_bytes().decode("utf-8"))
        # a sessão escreve o julgamento (aqui, o de demonstração) e fecha
        saida = pasta / dossie["output"]
        saida.write_bytes(json.dumps(v.synthetic_judgment(pasta, dossie, "pt")).encode("utf-8"))
        self.assertEqual(v.close(pasta)[0], 0)

    def test_o_que_ainda_esta_em_aberto(self):
        """Junção das fases 3 a 6: o juiz pela conta da empresa e a fonte real ligam; sem a configuração deles, a
        verificação diz o que falta e sai com 2 (os testes de quando ligam estão em `test_juncao_configurar`)."""
        codigo, linhas = v.verify(judge="api")
        self.assertEqual((codigo, linhas[-1]), (2, textos.text("verificar.juiz_api_sem_modelo")))
        saida = io.StringIO()
        with redirect_stdout(saida):
            self.assertEqual(v.main(["verify", "--real"]), 2)
        self.assertIn(textos.text("verificar.real_falta", campos="--config"), saida.getvalue())

    def test_a_mascara_que_falha_para_a_verificacao(self):
        with mock.patch.object(v.mask, "mask_conversation", lambda linhas, names=None: copy.deepcopy(linhas)):
            codigo, linhas = v.verify()
        self.assertEqual(codigo, 1)
        self.assertEqual(linhas[-2:], [textos.text("verificar.mascara_falhou"),
                                       textos.text("verificar.falhou", passo=2)])

    def test_toda_saida_vem_dos_textos(self):
        """Nenhuma mensagem solta no script: os `print` só imprimem textos ou o JSON do job."""
        fonte = (SKILL / "scripts" / "verify.py").read_bytes().decode("utf-8")
        for m in re.finditer(r"print\((.+)\)", fonte):
            self.assertRegex(m.group(1), r"texts\.text|line|aviso|json\.dumps|f\"- \{e\}\"")
        chaves = set(re.findall(r"\"((?:verificar|configurar)\.[a-z_.]+)\"", fonte))
        self.assertTrue(chaves)
        self.assertEqual(chaves - set(textos.load("pt")), set())


if __name__ == "__main__":
    unittest.main()

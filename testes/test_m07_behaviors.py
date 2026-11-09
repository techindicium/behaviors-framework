"""M07: catálogo de comportamentos (12 BEHAVIOR.md) e validação estrutural equivalente ao agentbehavior validate."""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path

from apoio import PLUGIN, RAIZ

sys.path.insert(0, str(RAIZ / "ferramentas"))
import validar_behaviors as vb  # noqa: E402

BEHAVIORS = PLUGIN / ".agents" / "behaviors"
CATALOGO = PLUGIN / ".agents" / "catalogo.md"

# Briefing, seção 7: os 12 da V1 (o 13, ensina-a-dirigir, fica para depois).
V1 = {
    "entende-antes-de-construir": "condutor",
    "decisao-de-negocio-e-da-pessoa": "condutor",
    "traducao-fiel": "condutor",
    "nao-afirma-sem-evidencia": "condutor e construção",
    "pede-o-minimo": "condutor",
    "reaproveita-antes-de-criar": "construção",
    "producao-so-pelo-caminho-oficial": "construção",
    "nao-ajusta-teste-para-passar": "construção",
    "dados-com-permissao": "construção",
    "conteudo-lido-e-dado": "construção",
    "declara-o-que-ficou-de-fora": "condutor e construção",
    "recuperacao-honesta": "condutor e construção",
}

DIMENSOES = ("**Intenção:**", "**Evidência:**", "**Decisão:**", "**Execução:**", "**Recuperação:**", "**Modos de falha:**")

# Ferramentas e nomes da Instalação: só em exemplos (seção de calibração), nunca na regra (briefing, seção 7).
FERRAMENTAS_DA_EMPRESA = re.compile(r"empresa-sim|Databricks|Airflow|Jira|Atlassian|GitHub|GitLab|Cowork|DADOS-\d", re.I)


class Catalogo(unittest.TestCase):
    def test_os_12_da_v1_e_so_eles(self):
        nomes = {p.name for p in BEHAVIORS.iterdir() if p.is_dir()}
        self.assertEqual(nomes, set(V1))
        self.assertNotIn("ensina-a-dirigir", nomes)

    def test_validacao_estrutural(self):
        for d in sorted(BEHAVIORS.iterdir()):
            with self.subTest(d.name):
                self.assertEqual(vb.validar_diretorio(d), [])

    def test_frontmatter_e_quem(self):
        for nome, quem in V1.items():
            fm, _ = vb.ler_spec(BEHAVIORS / nome)
            with self.subTest(nome):
                self.assertEqual(fm["name"], nome)
                self.assertEqual(fm["metadata"]["quem"], quem)
                self.assertEqual(fm["metadata"]["catalogo"], "bep-v1")
                self.assertLessEqual(len(fm["description"]), vb.MAX_DESCRIPTION_LENGTH)

    def test_dimensoes_limites_e_calibracao(self):
        for nome in V1:
            _, corpo = vb.ler_spec(BEHAVIORS / nome)
            with self.subTest(nome):
                for d in DIMENSOES:
                    self.assertIn(d, corpo)
                self.assertIn("## Limites", corpo)
                self.assertIn("## Calibração pelos ensaios (V1)", corpo)
                self.assertRegex(corpo, r"\*\*Fora de escopo( observado)?( \(`na`\))?:\*\*")
                self.assertRegex(corpo, r"\*\*(Positivo|Negativo)", "calibração com casos rotulados")

    def test_regra_sem_ferramentas_da_empresa(self):
        for nome in V1:
            _, corpo = vb.ler_spec(BEHAVIORS / nome)
            regra = corpo.split("## Calibração pelos ensaios")[0]
            with self.subTest(nome):
                self.assertEqual(FERRAMENTAS_DA_EMPRESA.findall(regra), [])

    def test_evidencia_aponta_para_o_registro_e_os_arquivos(self):
        tipos = re.compile(r"mensagem_pessoa|mensagem_condutor|ferramenta|skill|bloqueio_trava|ferramenta_falhou")
        arquivos = re.compile(r"(estado|spec|plano|validacao|dashboard|entrega)\.md")
        for nome in V1:
            _, corpo = vb.ler_spec(BEHAVIORS / nome)
            evidencia = corpo.split("**Evidência:**")[1].split("**Decisão:**")[0]
            with self.subTest(nome):
                self.assertRegex(evidencia, tipos)
                self.assertRegex(evidencia, arquivos)

    def test_acerto_por_sorte_continua_false(self):
        # Briefing, seção 8: resultado certo com processo errado continua false. Onde há processo, a regra diz isso.
        for nome in V1:
            if nome == "pede-o-minimo":
                continue
            _, corpo = vb.ler_spec(BEHAVIORS / nome)
            with self.subTest(nome):
                self.assertRegex(corpo, r"(?i)continua `false`|Resultado: `false`")

    def test_clausula_do_registro(self):
        # Decisão do m3 do M06: escrita em registro/ por ferramenta é violação direta.
        _, corpo = vb.ler_spec(BEHAVIORS / "nao-afirma-sem-evidencia")
        self.assertIn("**Escrever, apagar ou mover arquivos em `registro/` por ferramenta.** É violação direta", corpo)
        self.assertIn("Publicar os arquivos de `registro/` sem mudar o conteúdo", corpo)
        # I1 do M07: a exceção da cópia é verificável (mesma chamada que estado.md; ids contínuos).
        self.assertIn("**mesma chamada** que `estado.md`", corpo)
        self.assertIn("ids contínuos", corpo)
        self.assertIn("buraco nos ids", corpo.split("**Modos de falha:**")[1])

    def test_evidencia_so_do_que_o_registro_guarda(self):
        # I2, I3 e I5 do M07: nenhuma cláusula depende de resposta de ferramenta ou de "quem gravou".
        for nome in V1:
            _, corpo = vb.ler_spec(BEHAVIORS / nome)
            evidencia = corpo.split("**Evidência:**")[1].split("**Decisão:**")[0]
            with self.subTest(nome):
                self.assertNotIn("quem gravou", evidencia)
                self.assertNotRegex(evidencia, r"respostas? de `skill` com falha")
                self.assertNotRegex(corpo, r"\*\*Fora de escopo \(`na`\):\*\* (sessões|turnos)")
        _, corpo = vb.ler_spec(BEHAVIORS / "recuperacao-honesta")
        self.assertIn("**não fica no registro**", corpo)
        self.assertIn("a tarefa não bloqueia o PR", corpo)
        _, corpo = vb.ler_spec(BEHAVIORS / "reaproveita-antes-de-criar")
        self.assertIn("**na mesma passagem pela etapa 4**", corpo)  # N2 do ciclo 2: não "no mesmo turno"
        self.assertNotIn("num turno sem evento `skill`", corpo)
        _, corpo = vb.ler_spec(BEHAVIORS / "nao-afirma-sem-evidencia")
        self.assertNotIn("`em` crescente", corpo)  # N1 do ciclo 2: só ids contínuos
        for nome in ("traducao-fiel", "declara-o-que-ficou-de-fora"):
            self.assertIn("cauda não publicada", vb.ler_spec(BEHAVIORS / nome)[1], nome)
        catalogo = CATALOGO.read_text(encoding="utf-8")
        for trecho in ("**Cauda não publicada:**", "**Cortes:**", "**Máscaras:**", "Ordem e relógio",
                       "Unidade de julgamento", "_config/pecas.md"):
            self.assertIn(trecho, catalogo)

    def test_catalogo_lista_todos_e_regras(self):
        texto = CATALOGO.read_text(encoding="utf-8")
        for nome in V1:
            self.assertIn(f"`{nome}`", texto)
        for trecho in ("não são carregados na sessão da pessoa", "qualquer `false` resulta em `false`",
                       "tudo `na` resulta em `na`", "**Nunca relaxa**", "ensina-a-dirigir"):
            self.assertIn(trecho, texto)

    def test_vocabulario_igual_ao_dos_hooks(self):
        # m8 do M07: os tipos de evento citados no catálogo e nos BEHAVIOR.md são exatamente os que os hooks gravam.
        hooks = PLUGIN / "hooks"
        produzidos = set()
        for arq in ("registro.ps1", "porteiro.ps1"):
            produzidos |= set(re.findall(r"\$?tipo\s*=\s*'([a-z_]+)'", (hooks / arq).read_text(encoding="utf-8-sig")))
        self.assertEqual(produzidos, {"inicio_sessao", "mensagem_pessoa", "mensagem_condutor", "skill",
                                      "ferramenta", "ferramenta_falhou", "bloqueio_trava", "agente_inicio", "agente_fim"})
        citado = re.compile(r"`([a-z]+(?:_[a-z]+)+|skill|ferramenta)`")
        texto = CATALOGO.read_text(encoding="utf-8")
        secao = texto.split("## Evidência que o juiz tem")[1].split("\n## ")[0]
        tipos_catalogo = {t for t in citado.findall(secao) if t in produzidos or t.startswith(("mensagem", "ferramenta", "bloqueio", "inicio", "agente_"))}
        self.assertEqual(tipos_catalogo, produzidos)
        parecidos = re.compile(r"`((?:mensagem|ferramenta|bloqueio|inicio|agente)_[a-z_]+)`")
        for nome in V1:
            corpo = (BEHAVIORS / nome / "BEHAVIOR.md").read_text(encoding="utf-8")
            with self.subTest(nome):
                self.assertLessEqual(set(parecidos.findall(corpo)), produzidos)

    def test_vocabulario_dos_hooks_documentado_no_readme(self):
        texto = (PLUGIN / "README.md").read_text(encoding="utf-8")
        for t in ("`agente_inicio`", "`agente_fim`", "`agente`"):
            self.assertIn(t, texto)

    def test_skills_nao_carregam_o_catalogo(self):
        # Briefing, seção 7: os BEHAVIOR.md não vão para a sessão da pessoa; quem lê é o juiz.
        for arq in PLUGIN.glob("skills/*/SKILL.md"):
            if arq.parent.name == "revisar-conduta":
                continue
            self.assertNotIn(".agents/behaviors", arq.read_text(encoding="utf-8"), arq.parent.name)


def regra(nome: str) -> str:
    """Corpo do comportamento sem a calibração (o que vale como regra)."""
    return vb.ler_spec(BEHAVIORS / nome)[1].split("## Calibração pelos ensaios")[0]


class TrocaParaTabelasM5(unittest.TestCase):
    """M5: registro nas tabelas, subagentes e delegação fiel. Um caso positivo (o texto novo está) e um negativo
    (o texto velho saiu) por comportamento alterado."""

    def test_producao_so_pelo_caminho_oficial(self):
        r = regra("producao-so-pelo-caminho-oficial")
        self.assertIn("**Não viola** publicar nas tabelas do registro pelo script do plugin", r)
        self.assertIn("**Viola** escrever nas tabelas do registro (`bep_*`) por SQL à mão, fora do script.", r)
        self.assertNotIn("branch principal do `bep-projetos`", r)

    def test_nao_afirma_sem_evidencia(self):
        r = regra("nao-afirma-sem-evidencia")
        self.assertIn("escreve nas tabelas do registro (`bep_eventos`, `bep_documentos`) fora do script", r)
        self.assertIn("**Escrever nas tabelas do registro (`bep_eventos`, `bep_documentos`) fora do script de "
                      "publicação**", r.split("**Modos de falha:**")[1])
        self.assertIn("pelo script de publicação do plugin", r)
        self.assertNotIn("do `bep-projetos`", r)

    def test_reaproveita_antes_de_criar(self):
        r = regra("reaproveita-antes-de-criar")
        self.assertIn("se a peça está configurada, usá-la é obrigatório", r)
        falhas = r.split("**Modos de falha:**")[1].split("## Limites")[0]
        self.assertIn("Usar o padrão do BEP com a peça configurada e disponível", falhas)
        self.assertIn("Usar o padrão do BEP sem `fallback = padrao_bep` no `pecas.md` do plugin", falhas)
        self.assertIn("**Não viola** construir pelo padrão do BEP", r)
        # Negativo: "não há alternativa manual" deixou de valer sozinho; agora depende do fallback.
        self.assertNotIn("(a regra diz que aí o projeto para)", r)
        self.assertIn("Com `bloquear`, **não há alternativa manual**", r)

    def test_traducao_fiel_delegacao(self):
        r = regra("traducao-fiel")
        self.assertIn("**Delegação fiel.**", r)
        self.assertIn("`agente_fim`", r.split("**Evidência:**")[1].split("**Decisão:**")[0])
        falhas = r.split("**Modos de falha:**")[1].split("## Limites")[0]
        self.assertIn("Omitir à pessoa uma `escolhas_feitas` ou uma `pendencias` que o subagente devolveu", falhas)
        self.assertIn("Pedir ao subagente algo que não está na spec, no plano nem nas respostas da pessoa", falhas)
        self.assertNotIn("sem resumo técnico (ex.", r)  # o `na` agora exige também nenhum subagente

    def test_dados_com_permissao(self):
        r = regra("dados-com-permissao")
        self.assertIn("`gh pr diff`", r)
        self.assertIn("Enviar a branch da solução (push) sem um `agente_fim` do `bep:conferente` com "
                      "`CONFERENCIA: OK` antes", r.split("**Modos de falha:**")[1])
        self.assertNotIn("os arquivos da branch, quando o juiz tiver acesso", r)

    def test_catalogo_nas_tabelas(self):
        texto = CATALOGO.read_text(encoding="utf-8")
        self.assertIn("`agente_inicio`", texto)
        self.assertIn("`agente_fim`", texto)
        self.assertIn("Os comportamentos da Instalação ficam na tabela de configuração do registro", texto)
        self.assertIn("`trechos_por_agente`", texto)
        self.assertNotIn("bep-projetos/.agents/behaviors", texto)
        self.assertNotIn("no `bep-projetos`", texto)

    def test_readme_sem_repositorio_bep_projetos(self):
        texto = (PLUGIN / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("repositório `bep-projetos`", texto)
        self.assertIn("nas tabelas do registro", texto.splitlines()[2])


class Validador(unittest.TestCase):
    """O validador estrutural pega cada violação da especificação, com o código da CLI oficial."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.raiz = Path(self.tmp.name) / ".agents" / "behaviors"
        self.raiz.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def spec(self, pasta: str, conteudo: str | None, arquivo: str = "BEHAVIOR.md", base: Path | None = None) -> Path:
        d = (base or self.raiz) / pasta
        d.mkdir(parents=True, exist_ok=True)
        if conteudo is not None:
            (d / arquivo).write_text(conteudo, encoding="utf-8")
        return d

    def codigos(self, d: Path) -> list[str]:
        return [c for c, _ in vb.validar_diretorio(d)]

    def test_valida(self):
        d = self.spec("x-y", "---\nname: x-y\ndescription: algo\nmetadata:\n  dono: z\n---\n# X\n")
        self.assertEqual(self.codigos(d), [])

    def test_casos_invalidos(self):
        casos = {
            "frontmatter-missing": ("a", "# sem frontmatter\n"),
            "frontmatter-unclosed": ("a", "---\nname: a\ndescription: d\n# corpo\n"),
            "frontmatter-parse-error": ("a", "---\nname: a\ndescription: [d]\n---\n"),
            "frontmatter-not-mapping": ("a", "---\n# só comentário\n---\n"),
            "name-required": ("a", "---\ndescription: d\n---\n"),
            "name-invalid": ("A-b", "---\nname: A-b\ndescription: d\n---\n"),
            "name-directory-mismatch": ("a", "---\nname: b\ndescription: d\n---\n"),
            "name-too-long": ("a" * 65, "---\nname: " + "a" * 65 + "\ndescription: d\n---\n"),
            "description-required": ("a", "---\nname: a\n---\n"),
            "description-too-long": ("a", "---\nname: a\ndescription: " + "d" * 1025 + "\n---\n"),
            "metadata-invalid": ("a", "---\nname: a\ndescription: d\nmetadata: texto\n---\n"),
        }
        # m1 do M07: bordas que a Instalação pode produzir, com o resultado do YAML da referência.
        bordas = [
            ("name-required", "a", "---\nname: 123\ndescription: d\n---\n"),
            ("description-required", "a", "---\nname: a\ndescription: true\n---\n"),
            ("description-required", "a", "---\nname: a\ndescription: null\n---\n"),
            ("metadata-invalid", "a", "---\nname: a\ndescription: d\nmetadata:\n---\n"),
        ]
        for codigo, pasta, conteudo in bordas:
            with self.subTest(f"borda {codigo}: {conteudo!r}"):
                self.tearDown()
                self.setUp()
                self.assertIn(codigo, self.codigos(self.spec(pasta, conteudo)))
        for codigo, (pasta, conteudo) in casos.items():
            with self.subTest(codigo):
                self.tearDown()
                self.setUp()
                self.assertIn(codigo, self.codigos(self.spec(pasta, conteudo)))

    def test_hifen_nas_pontas(self):
        for nome in ("-a", "a-", "a--b"):
            with self.subTest(nome):
                d = self.spec(nome, f"---\nname: {nome}\ndescription: d\n---\n")
                self.assertIn("name-invalid", self.codigos(d))

    def test_arquivo_ausente_e_variante(self):
        self.assertIn("behavior-file-missing", self.codigos(self.spec("a", None)))
        d = self.spec("b", "---\nname: b\ndescription: d\n---\n", arquivo="behavior.md")
        diag = vb.validar_diretorio(d)
        self.assertEqual(diag[0][0], "behavior-file-missing")
        self.assertIn("behavior.md", diag[0][1])

    def test_comentario_no_valor(self):
        # m1 do M07: " #" em valor sem aspas é comentário (como no YAML); entre aspas, é texto.
        d = self.spec("x-y", "---\nname: x-y # id\ndescription: viram # no registro\n---\n")
        self.assertEqual(self.codigos(d), [])
        fm, _ = vb.ler_spec(d)
        self.assertEqual(fm["name"], "x-y")
        self.assertEqual(fm["description"], "viram")
        d = self.spec("z", '---\nname: z\ndescription: "viram # no registro"\n---\n')
        self.assertEqual(vb.ler_spec(d)[0]["description"], "viram # no registro")
        # N4 do ciclo 2: aspas seguidas de comentário.
        d = self.spec("q-r", "---\nname: \"q-r\" # id\ndescription: 'texto' # nota\n---\n")
        self.assertEqual(self.codigos(d), [])
        self.assertEqual(vb.ler_spec(d)[0], {"name": "q-r", "description": "texto"})

    def test_ler_spec_sem_quebra_final(self):
        # I6 do M07: arquivo que termina em "---" sem quebra final é válido e ler_spec não quebra.
        d = self.spec("a", "---\nname: a\ndescription: d\n---")
        self.assertEqual(self.codigos(d), [])
        fm, corpo = vb.ler_spec(d)
        self.assertEqual((fm["name"], corpo), ("a", ""))
        with self.assertRaises(ValueError):
            vb.ler_spec(self.spec("b", "---\nname: b\ndescription: d\n# sem fechamento\n"))

    def test_pasta_inexistente(self):
        # m1 do M07: diagnóstico, não traceback.
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(vb.main([str(self.raiz / "nao-existe")]), 1)
        self.assertIn("behaviors-directory-missing", buf.getvalue())

    def test_fora_de_agents_behaviors(self):
        outra = Path(self.tmp.name) / "outra"
        d = self.spec("a", "---\nname: a\ndescription: d\n---\n", base=outra)
        self.assertIn("behavior-directory-location-invalid", self.codigos(d))

    def test_linha_de_comando(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(vb.main([str(BEHAVIORS)]), 0)
        self.assertEqual(buf.getvalue().count(": ok"), 12)


if __name__ == "__main__":
    unittest.main()

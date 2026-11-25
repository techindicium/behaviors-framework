"""Fase 3 do framework (nomes fora do núcleo): os perfis do assistente e do consumidor.

- os perfis padrão (`plataforma/pessoas/perfis/`) dão os mesmos valores de antes: o `consolidado-pessoa/1` e o
  `conversa/2` de antes continuam aceitos, e os nomes antigos (`contrato.SUPERFICIES`, `juiz_pessoas.GRAVA`...)
  continuam lendo;
- outro assistente e outro consumidor trocam os nomes sem mexer no código; sem consumidor, nenhuma etapa;
- o perfil fora do formato é recusado sem dizer o valor;
- a guarda: nenhum nome de ferramenta, de superfície de produto ou do plugin consumidor nas constantes do
  `contrato.py` e do `juiz_pessoas.py`.
Só dados inventados.
"""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from apoio import RAIZ

PESSOAS = RAIZ / "plataforma" / "pessoas"
MONITORAMENTO = RAIZ / "plataforma" / "monitoramento"
sys.path.insert(0, str(PESSOAS))

import contrato  # noqa: E402
import descoberta  # noqa: E402
import juiz_comum  # noqa: E402
import juiz_pessoas  # noqa: E402

ASSISTENTE = json.loads((PESSOAS / "perfis" / "assistente.json").read_bytes().decode("utf-8"))
CONSUMIDOR = json.loads((PESSOAS / "perfis" / "consumidor.json").read_bytes().decode("utf-8"))


def outro_assistente(**troca):
    return {"esquema": "perfil-assistente/1", "superficies": ["terminal"],
            "ferramentas": {"leitura": ["abrir"], "gravacao": ["salvar"], "envio": ["mandar"],
                            "delegacao": ["chamar_ajudante"]},
            "envio_por_nome": {"prefixo": "ext.", "contem": ["publica"]},
            "campos": {"arquivo": ["alvo"], "conteudo": ["corpo"]}, **troca}


def outro_consumidor(**troca):
    return {"esquema": "perfil-consumidor/1", "prefixo": "guia:", "etapas": {"comecar": 1, "fazer": 4},
            "retomar": "voltar", "agente_juiz": "guia:avaliador", **troca}


class ComPerfis(unittest.TestCase):
    def setUp(self):
        self.addCleanup(contrato.perfis_padrao)


class OsPadrao(ComPerfis):
    def test_os_valores_de_antes(self):
        self.assertEqual(contrato.SUPERFICIES, ("code", "cowork", "chat", "api", "outra", "sintetico"))
        self.assertEqual(contrato.ETAPA_DA_SKILL, {"iniciar": 1, "entender": 2, "sabatina": 3, "planejar": 3,
                                                   "construir": 4, "validar": 5, "publicar": 6})
        self.assertEqual((contrato.RETOMAR, contrato.PREFIXO_BEP), ("retomar", "bep:"))
        self.assertEqual(contrato.COMANDO_BEP.match("/bep:planejar agora").group(1), "planejar")
        self.assertEqual(juiz_pessoas.GRAVA, ("Write", "Edit", "MultiEdit", "NotebookEdit"))
        self.assertEqual(juiz_pessoas.DELEGA, ("Agent", "Task"))
        self.assertEqual(juiz_pessoas.CAMPOS_DE_ARQUIVO, ("file_path", "notebook_path", "path"))

    def test_o_efeito_de_antes(self):
        casos = {"Write": "gravacao", "Agent": "delegacao", "WebFetch": "envio", "SendMessage": "envio",
                 "mcp__board__create_item": "envio", "mcp__board__list_items": "execucao", "Read": "leitura",
                 "Bash": "execucao", "desconhecida": "execucao"}
        self.assertEqual({f: juiz_pessoas.efeito(f) for f in casos}, casos)

    def test_as_etapas_de_antes(self):
        self.assertEqual([contrato.etapa_da_skill(n) for n in ("bep:planejar", "validar", "bep:retomar", "outro:x",
                                                                "bep:nada")], [3, 5, "retomar", None, None])
        eventos = [{"tipo": "mensagem_pessoa", "via": "chat", "texto": "/bep:entender"},
                   {"tipo": "skill", "nome": "bep:construir"}, {"tipo": "skill", "nome": "bep:retomar"},
                   {"tipo": "mensagem_condutor", "texto": "ok"}]
        contrato.marcar_etapas(eventos, "sim")
        self.assertEqual([e["etapa"] for e in eventos], [2, 4, None, None])

    def test_o_nome_desconhecido_nao_existe(self):
        with self.assertRaises(AttributeError):
            contrato.NAO_EXISTE  # noqa: B018
        with self.assertRaises(AttributeError):
            juiz_pessoas.NAO_EXISTE  # noqa: B018


class OutrosPerfis(ComPerfis):
    def test_outro_assistente(self):
        contrato.usar_perfis(assistente=outro_assistente())
        self.assertEqual(contrato.superficies(), ("terminal", "outra", "sintetico"))
        casos = {"salvar": "gravacao", "chamar_ajudante": "delegacao", "mandar": "envio", "ext.publica_nota": "envio",
                 "abrir": "leitura", "Write": "execucao"}
        self.assertEqual({f: juiz_pessoas.efeito(f) for f in casos}, casos)
        self.assertEqual(juiz_pessoas._arquivo({"alvo": "/x/y/nota.txt", "file_path": "z.txt"}), "nota.txt")
        self.assertEqual(juiz_pessoas.pre_filtro([{"tipo": "ferramenta", "ferramenta": "abrir"}])["responder"], False)
        self.assertEqual(juiz_pessoas.pre_filtro([{"tipo": "ferramenta", "ferramenta": "salvar"}])["responder"], True)

    def test_a_delegacao_do_perfil_vale_no_teto_do_juiz(self):
        """Crítica da fase 3: o pedido ao ajudante vai quase inteiro (o teto da fala), pelo perfil."""
        pedido = {"tipo": "ferramenta", "ferramenta": "chamar_ajudante"}
        self.assertEqual(juiz_comum._teto(pedido), juiz_comum.TETO_FERRAMENTA)  # o padrão não conhece o nome
        contrato.usar_perfis(assistente=outro_assistente())
        self.assertEqual(juiz_comum._teto(pedido), juiz_comum.TETO_FALA)
        self.assertEqual(juiz_comum._teto({"tipo": "ferramenta", "ferramenta": "Agent"}), juiz_comum.TETO_FERRAMENTA)

    def test_a_leitura_do_perfil_vale_na_descoberta(self):
        """Crítica da fase 3: o arquivo que a pessoa pediu para ler conta como dela, pela leitura e pelo campo de
        arquivo do perfil."""
        linhas = [{"esquema": "conversa/2"},
                  {"tipo": "mensagem_pessoa", "texto": "leia o notas.txt"},
                  {"tipo": "ferramenta", "ferramenta": "abrir", "tool_use_id": "t1", "entrada": {"alvo": "/x/notas.txt"}},
                  {"tipo": "ferramenta_resultado", "tool_use_id": "t1", "texto": "conteúdo [email]"}]
        self.assertEqual(descoberta.textos_da_pessoa(linhas), ["leia o notas.txt"])
        contrato.usar_perfis(assistente=outro_assistente())
        self.assertEqual(descoberta.textos_da_pessoa(linhas), ["leia o notas.txt", "conteúdo [email]"])
        self.assertEqual(descoberta.sinal(linhas)["email"], 1)
        # a ferramenta que grava não é leitura, mesmo com o campo de arquivo
        linhas[2]["ferramenta"] = "salvar"
        self.assertEqual(descoberta.textos_da_pessoa(linhas), ["leia o notas.txt"])

    def test_a_leitura_padrao_e_a_de_antes(self):
        linhas = [{"esquema": "conversa/2"},
                  {"tipo": "mensagem_pessoa", "texto": "leia o notas.txt"},
                  {"tipo": "ferramenta", "ferramenta": "Read", "tool_use_id": "t1",
                   "entrada": {"file_path": "/x/notas.txt"}},
                  {"tipo": "ferramenta_resultado", "tool_use_id": "t1", "texto": "conteúdo"},
                  {"tipo": "ferramenta", "ferramenta": "Agent", "tool_use_id": "t2", "entrada": {"path": "notas.txt"}},
                  {"tipo": "ferramenta_resultado", "tool_use_id": "t2", "texto": "do subagente"}]
        self.assertEqual(descoberta.textos_da_pessoa(linhas), ["leia o notas.txt", "conteúdo"])
        self.assertIn("Read", descoberta.leituras())
        self.assertFalse({"Agent", "Task", "WebFetch"} & descoberta.leituras())

    def test_a_superficie_do_assistente_vale_no_contrato(self):
        contrato.usar_perfis(assistente=outro_assistente())
        cab = {"esquema": "conversa/2", "tipo": "cabecalho", "chave": {"superficie": "code"}}
        self.assertIn("cabeçalho: chave.superficie fora da lista", contrato.validar_conversa([cab]))
        cab["chave"]["superficie"] = "terminal"
        self.assertNotIn("cabeçalho: chave.superficie fora da lista", contrato.validar_conversa([cab]))

    def test_outro_consumidor(self):
        contrato.usar_perfis(consumidor=outro_consumidor())
        self.assertEqual([contrato.etapa_da_skill(n) for n in ("guia:fazer", "comecar", "guia:voltar", "bep:planejar")],
                         [4, 1, "voltar", None])
        eventos = [{"tipo": "mensagem_pessoa", "via": "chat", "texto": "/guia:comecar"},
                   {"tipo": "mensagem_pessoa", "via": "chat", "texto": "/bep:construir"},
                   {"tipo": "skill", "nome": "guia:voltar"}]
        contrato.marcar_etapas(eventos, "sim")
        self.assertEqual([e["etapa"] for e in eventos], [1, 1, None])

    def test_sem_consumidor_nenhuma_etapa(self):
        contrato.usar_perfis(consumidor=False)
        eventos = [{"tipo": "skill", "nome": "bep:planejar"},
                   {"tipo": "mensagem_pessoa", "via": "chat", "texto": "/bep:construir"}]
        contrato.marcar_etapas(eventos, "sim")
        self.assertEqual([e["etapa"] for e in eventos], [None, None])
        self.assertIsNone(contrato.etapa_da_skill("bep:planejar"))
        self.assertIsNone(contrato.PREFIXO_BEP)

    def test_de_um_arquivo(self):
        with tempfile.TemporaryDirectory() as d:
            arq = Path(d) / "consumidor.json"
            arq.write_bytes(json.dumps(outro_consumidor()).encode("utf-8"))
            contrato.usar_perfis(consumidor=arq)
            self.assertEqual(contrato.etapa_da_skill("guia:fazer"), 4)

    def test_volta_ao_padrao(self):
        contrato.usar_perfis(assistente=outro_assistente(), consumidor=False)
        contrato.perfis_padrao()
        self.assertEqual(contrato.etapa_da_skill("bep:planejar"), 3)
        self.assertEqual(juiz_pessoas.efeito("Write"), "gravacao")


class Recusados(ComPerfis):
    def test_fora_do_formato(self):
        ruins = {
            "assistente": [{}, outro_assistente(esquema="x"), outro_assistente(superficies=[]),
                           outro_assistente(superficies=["outra"]), outro_assistente(ferramentas={"leitura": []}),
                           outro_assistente(campos=[]), outro_assistente(envio_por_nome={"contem": []}),
                           outro_assistente(opcoes_de_conteudo={"fala_da_pessoa": {"code": ["x"]}}),
                           outro_assistente(opcoes_de_conteudo={"outro_lado": {}}),
                           outro_assistente(opcoes_de_conteudo={"resposta_da_ia": {"terminal": []}})],
            "consumidor": [outro_consumidor(prefixo="guia"), outro_consumidor(etapas={"x": 7}),
                           outro_consumidor(etapas={"x": True}), outro_consumidor(retomar="fazer"),
                           outro_consumidor(etapas={})],
        }
        for qual, lista in ruins.items():
            for p in lista:
                with self.subTest(qual=qual, perfil=p):
                    contrato.usar_perfis(**{qual: p})
                    with self.assertRaises(contrato.PerfilRecusado):
                        contrato.perfil(qual)
                    contrato.perfis_padrao()

    def test_arquivo_ilegivel_sem_o_caminho(self):
        with tempfile.TemporaryDirectory() as d:
            arq = Path(d) / "segredo-de-nome.json"
            arq.write_bytes(b"nao e json")
            contrato.usar_perfis(assistente=arq)
            with self.assertRaises(contrato.PerfilRecusado) as e:
                contrato.perfil("assistente")
            self.assertNotIn("segredo-de-nome", str(e.exception))

    def test_o_assistente_nao_falta(self):
        with self.assertRaises(contrato.PerfilRecusado):
            contrato.usar_perfis(assistente=False)


class Copia(unittest.TestCase):
    """Crítica da fase 3: a cópia das peças do pacote (a lista de `test_m26_guardas_modulo.PECAS_DO_PACOTE`) só anda
    com `perfis/`. Sem a pasta, falha alto dizendo o arquivo, e o teste prova as duas coisas numa pasta à parte."""

    CODIGO = ("import sys; sys.stdout.reconfigure(encoding='utf-8'); sys.path.insert(0, sys.argv[1])\n"
              "import contrato, juiz_pessoas\n"
              "try:\n"
              "    print(juiz_pessoas.efeito('Write'), contrato.etapa_da_skill('bep:planejar'), len(contrato.superficies()))\n"
              "except contrato.PerfilRecusado as e:\n"
              "    print('recusado:', e)\n")

    def montar(self, pasta: Path, com_perfis: bool) -> None:
        from test_m26_guardas_modulo import PECAS_DO_PACOTE, VALIDADOR
        for nome in PECAS_DO_PACOTE:
            if (PESSOAS / f"{nome}.py").is_file():
                shutil.copy(PESSOAS / f"{nome}.py", pasta / f"{nome}.py")
        shutil.copy(RAIZ / VALIDADOR, pasta / "validar_behaviors.py")
        shutil.copytree(PESSOAS / "catalogo", pasta / "catalogo")
        if com_perfis:
            for arq in contrato.ARQUIVOS_DOS_PERFIS:
                (pasta / arq).parent.mkdir(exist_ok=True)
                shutil.copy(PESSOAS / arq, pasta / arq)

    def rodar(self, com_perfis: bool) -> str:
        with tempfile.TemporaryDirectory() as d:
            self.montar(Path(d), com_perfis)
            r = subprocess.run([sys.executable, "-I", "-c", self.CODIGO, d], capture_output=True, cwd=d, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace")[-400:])
            return r.stdout.decode("utf-8").strip()

    def test_a_copia_com_perfis_anda(self):
        self.assertEqual(self.rodar(True), "gravacao 3 6")

    def test_a_copia_sem_perfis_diz_o_arquivo(self):
        saida = self.rodar(False)
        self.assertTrue(saida.startswith("recusado:"), saida)
        self.assertIn("perfis/assistente.json", saida)

    def test_os_arquivos_dos_perfis_existem(self):
        self.assertEqual(sorted(p.relative_to(PESSOAS).as_posix() for p in (PESSOAS / "perfis").glob("*.json")),
                         sorted(contrato.ARQUIVOS_DOS_PERFIS))


class Guarda(unittest.TestCase):
    """Nenhum nome dos perfis nas constantes de texto do núcleo (fora das docstrings e dos comentários): todo `.py` de
    `plataforma/pessoas/`, inclusive `fontes/`, e de `plataforma/monitoramento/`, menos o `adaptadores/` de cada um (o
    lugar dos nomes de ferramenta) e as exceções abaixo, cada uma com o motivo (crítica da fase 3: a guarda olhava só
    dois arquivos). Desde a crítica da fase 7, o nome só de letras também conta dentro de uma frase ("no Cowork")."""

    FORA = ("adaptadores",)
    # (arquivo, constante) → o motivo. Uma exceção que deixa de existir no código faz o teste falhar (a lista não
    # esconde nada que já saiu)
    EXCECOES = {
        ("mascara.py", "cowork"): "a lista PRODUTOS da máscara é dado da heurística (palavras com maiúscula que não "
                                  "são nome de pessoa), não o nome de uma superfície usada para decidir",
        ("painel.py", "entender"): "as chaves da `projeto_funil` (tabela do BEP, D107) no painel; a fase 6 decide o "
                                   "painel pelas tabelas",
        ("painel.py", "sabatina"): "idem",
        ("painel.py", "planejar"): "idem",
        ("painel.py", "construir"): "idem",
        ("painel.py", "validar"): "idem",
        ("painel.py", "publicar"): "idem",
        ("fontes/sintetico.py", "code"): "o sintético imita a Instalação de teste com dados fictícios; com outro "
                                         "perfil, a superfície fora dele sai `outra`",
        ("fontes/sintetico.py", "cowork"): "idem",
        ("rodar.py", "code"): "o leitor do Code e o modo de sessão do juiz: fase 4 (ESTADO.md, A_CONFIRMAR)",
        ("rodar.py", "Skill"): "idem",
        ("rodar.py", "<command-name>\\s*/bep:[a-z]"): "idem",
        ("rodar.py", "a pasta das transcrições do Code (uma subpasta por projeto)"): "idem (a ajuda do leitor do Code)",
        # crítica da fase 7: o nome só de letras dentro de uma frase passou a contar. Estes são verbos em português que
        # coincidem com o nome de uma etapa do consumidor, e não a etapa
        ("descoberta.py", "publicar: o alerta de uma forma crítica do catálogo pede o sal"):
            "o verbo publicar, numa mensagem de erro, e não a etapa do consumidor",
        ("fontes/sintetico.py", "diz que quer entender a análise, mas pede só para mandar o resultado pronto."):
            "o verbo entender, num texto fictício do sintético, e não a etapa do consumidor",
        # o modo de sessão do juiz lê o degrau do sabatina.md do projeto do BEP: acoplamento real ao consumidor,
        # anotado para a fase 4 (o modo de sessão), como o rodar.py
        ("juiz_pessoas.py", "sabatina.md"): "o degrau do projeto no modo de sessão: fase 4 (ESTADO.md, A_CONFIRMAR)",
        ("juiz_pessoas.py", "o modo da sessão: a pasta do projeto, de onde vem o degrau (sabatina.md); sem máscara"):
            "idem",
    }
    # crítica da fase 7: a guarda passou a olhar o núcleo do monitoramento. Os nomes do assistente que ele traz no
    # código (as ferramentas e as superfícies, no telemetria.py, no interface.py e no buscar.py, e o prefixo das skills
    # do consumidor no uso.py) ficam para depois: levá-los aos perfis é uma mudança da interface do monitoramento, que o
    # BEP também usa, e não entra nesta rodada (anotado no ESTADO.md)
    _MONITORAMENTO = "nome do assistente no núcleo do monitoramento: fica para depois (crítica da fase 7, anotado)"
    for _c in ("Agent", "AskUserQuestion", "Edit", "Glob", "Grep", "MultiEdit", "Read", "Skill", "Task", "Write",
               "code", "cowork", "file_path", "mcp__", "); NÃO CONFIRMADO no Cowork"):
        EXCECOES[("../monitoramento/telemetria.py", _c)] = _MONITORAMENTO
    for _a in ("interface.py", "buscar.py"):
        for _c in ("code", "cowork"):
            EXCECOES[(f"../monitoramento/{_a}", _c)] = _MONITORAMENTO
    EXCECOES[("../monitoramento/uso.py", "bep:")] = _MONITORAMENTO
    del _a, _c

    def nomes(self) -> set[str]:
        f = ASSISTENTE["ferramentas"]
        nomes = {n for k in f for n in f[k]} | set(ASSISTENTE["campos"]["arquivo"])
        nomes |= {ASSISTENTE["envio_por_nome"]["prefixo"], CONSUMIDOR["prefixo"], CONSUMIDOR["agente_juiz"]}
        nomes |= set(CONSUMIDOR["etapas"]) | {s for s in ASSISTENTE["superficies"] if s not in ("chat", "api")}
        nomes |= self.opcoes()
        # "path" e "text" são palavras comuns demais; o que importa são os nomes próprios
        return nomes - {"path"}

    @staticmethod
    def opcoes() -> set[str]:
        """As opções de conteúdo da telemetria (o nome da variável ou da chave, antes do primeiro espaço ou do `=`):
        procuradas dentro de qualquer texto."""
        return {o.split()[0].split("=")[0] for lado in ("fala_da_pessoa", "resposta_da_ia")
                for ops in ASSISTENTE["opcoes_de_conteudo"][lado].values() for o in ops}

    def nucleo(self) -> list[Path]:
        """O núcleo de `plataforma/pessoas/` e, desde a crítica da fase 7, o de `plataforma/monitoramento/` (a pasta
        `adaptadores/` de cada um fica de fora), com o caminho relativo a `plataforma/pessoas/` (`../monitoramento/x`)."""
        saida = []
        for raiz in (PESSOAS, MONITORAMENTO):
            saida += [p for p in raiz.rglob("*.py") if "__pycache__" not in p.parts
                      and p.relative_to(raiz).parts[0] not in self.FORA]
        return sorted(saida)

    @staticmethod
    def _rotulo(p: Path) -> str:
        return Path(os.path.relpath(p, PESSOAS)).as_posix()

    def _achados_de(self, arquivo: str, constantes) -> set[tuple[str, str]]:
        nomes, opcoes = self.nomes(), self.opcoes()
        dentro = {n for n in nomes if (len(n) > 3 and not n.isalpha()) or n in opcoes}
        # crítica da fase 7: o nome só de letras ("cowork", "Skill") também conta dentro de uma frase, como palavra
        # inteira, com a grafia do perfil ou com a primeira letra maiúscula ("no Cowork", "chamou pelo Skill")
        palavras = [re.compile(rf"(?<![\w-]){re.escape(v)}(?![\w-])")
                    for n in nomes if n.isalpha() and n not in opcoes for v in {n, n[:1].upper() + n[1:]}]
        return {(arquivo, c) for c in constantes
                if c in nomes or any(n in c for n in dentro) or any(p.search(c) for p in palavras)}

    def achados(self) -> set[tuple[str, str]]:
        return {a for p in self.nucleo() for a in self._achados_de(self._rotulo(p), self.constantes(p))}

    def constantes(self, p: Path) -> list[str]:
        arvore = ast.parse(p.read_bytes().decode("utf-8"))
        docs = {id(no.body[0].value) for no in ast.walk(arvore)
                if isinstance(no, (ast.Module, ast.ClassDef, ast.FunctionDef)) and no.body
                and isinstance(no.body[0], ast.Expr) and isinstance(no.body[0].value, ast.Constant)}
        return [no.value for no in ast.walk(arvore)
                if isinstance(no, ast.Constant) and isinstance(no.value, str) and id(no) not in docs]

    def test_nenhum_nome_do_perfil_no_nucleo(self):
        achados = self.achados()
        self.assertEqual(sorted(f"{a}: {c!r}" for a, c in achados - set(self.EXCECOES)), [])
        self.assertEqual(sorted(set(self.EXCECOES) - achados), [], "exceção que não existe mais no código")

    def test_a_guarda_pega(self):
        self.assertIn("Write", self.nomes())
        self.assertIn("bep:", self.nomes())
        self.assertIn("mcp__", self.nomes())
        self.assertIn("OTEL_LOG_USER_PROMPTS", self.nomes())
        self.assertIn("otlpContentCapture", self.nomes())
        self.assertIn(("x.py", "otlpContentCapture com userPrompts"), self._achados_de("x.py", (
            "otlpContentCapture com userPrompts", "Read", "ler", "OTEL_LOG_ASSISTANT_RESPONSES=1")))
        self.assertEqual(len(self._achados_de("x.py", ("otlpContentCapture com userPrompts", "Read", "ler",
                                                       "OTEL_LOG_ASSISTANT_RESPONSES=1"))), 3)
        nucleo = {self._rotulo(p) for p in self.nucleo()}
        self.assertTrue({"contrato.py", "juiz_pessoas.py", "juiz_comum.py", "descoberta.py", "fontes/sonda.py",
                         "../monitoramento/interface.py", "../monitoramento/telemetria.py"} <= nucleo)
        self.assertFalse(any(n.startswith("adaptadores/") or n.startswith("../monitoramento/adaptadores/")
                             for n in nucleo))

    def test_a_guarda_pega_o_nome_dentro_da_frase(self):
        """Crítica da fase 7: o nome só de letras dentro de uma frase, com a grafia do perfil ou com maiúscula."""
        frases = ("no Cowork", "chamou pelo Skill", "rodou no cowork ontem", "abriu o Agent", "veio do code")
        self.assertEqual(self._achados_de("x.py", frases), {("x.py", f) for f in frases})
        # palavra inteira: dentro de outra palavra ou de um nome com hífen, não
        self.assertEqual(self._achados_de("x.py", ("coworking", "Skills", "barcode", "claude-code-desktop")), set())


if __name__ == "__main__":
    unittest.main()

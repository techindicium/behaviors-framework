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
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from apoio import RAIZ

PESSOAS = RAIZ / "plataforma" / "pessoas"
sys.path.insert(0, str(PESSOAS))

import contrato  # noqa: E402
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
                           outro_assistente(campos=[]), outro_assistente(envio_por_nome={"contem": []})],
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
    """Nenhum nome dos perfis nas constantes de texto do núcleo (fora das docstrings e dos comentários)."""

    NUCLEO = ("contrato.py", "juiz_pessoas.py")

    def nomes(self) -> set[str]:
        f = ASSISTENTE["ferramentas"]
        nomes = {n for k in f for n in f[k]} | set(ASSISTENTE["campos"]["arquivo"])
        nomes |= {ASSISTENTE["envio_por_nome"]["prefixo"], CONSUMIDOR["prefixo"], CONSUMIDOR["agente_juiz"]}
        nomes |= set(CONSUMIDOR["etapas"]) | {s for s in ASSISTENTE["superficies"] if s not in ("chat", "api")}
        # "path" e "text" são palavras comuns demais; o que importa são os nomes próprios
        return nomes - {"path"}

    def constantes(self, p: Path) -> list[str]:
        arvore = ast.parse(p.read_bytes().decode("utf-8"))
        docs = {id(no.body[0].value) for no in ast.walk(arvore)
                if isinstance(no, (ast.Module, ast.ClassDef, ast.FunctionDef)) and no.body
                and isinstance(no.body[0], ast.Expr) and isinstance(no.body[0].value, ast.Constant)}
        return [no.value for no in ast.walk(arvore)
                if isinstance(no, ast.Constant) and isinstance(no.value, str) and id(no) not in docs]

    def test_nenhum_nome_do_perfil_no_nucleo(self):
        nomes = self.nomes()
        ruins = [f"{arq}: {c!r}" for arq in self.NUCLEO for c in self.constantes(PESSOAS / arq)
                 if c in nomes or any(n in c for n in nomes if len(n) > 3 and not n.isalpha())]
        self.assertEqual(ruins, [])

    def test_a_guarda_pega(self):
        self.assertIn("Write", self.nomes())
        self.assertIn("bep:", self.nomes())
        self.assertIn("mcp__", self.nomes())


if __name__ == "__main__":
    unittest.main()

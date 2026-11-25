"""M26, frente 1a: o catálogo de behaviors de pessoas (`pessoas-v1`) em `plataforma/pessoas/`
(construcao-pmo/marcos/M26/1a-escopo.md; D76, D82, D84).

Os 10 passam no validador do formato (menos o lugar da pasta) e no validador próprio dos valores fechados; a
distribuição é a da régua; o texto citável corta em `## Calibração`; a marca `conduzida` lê os campos fechados; a pasta
se acha nas duas árvores (o repositório e o pacote de quem consome o módulo). D119: a separação dos catálogos de
conduta e de pessoas é conferida no BEP, que tem os dois.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from apoio import RAIZ

PESSOAS = RAIZ / "plataforma" / "pessoas"
VALIDADOR = RAIZ / "referencias" / "agent-behavior" / "validador" / "validar_behaviors.py"
sys.path.insert(0, str(PESSOAS))

import catalogo  # noqa: E402
import juiz_comum  # noqa: E402

PASTA = PESSOAS / "catalogo"
DEZ = (
    "pessoa-aponta-o-erro", "pessoa-confere-antes-de-usar", "pessoa-descreve-o-pedido",
    "pessoa-divide-e-acompanha-o-delegado", "pessoa-orienta-a-correcao", "pessoa-pede-o-porque-quando-quer-aprender",
    "pessoa-protege-dado-sensivel", "pessoa-reaproveita-o-que-repete", "pessoa-testa-o-que-vai-reusar",
    "pessoa-ve-antes-de-mandar-agir",
)


def _copia(destino: Path) -> Path:
    alvo = destino / "catalogo"
    shutil.copytree(PASTA, alvo)
    return alvo


def _trocar(arquivo: Path, de: str, para: str) -> None:
    texto = arquivo.read_bytes().decode("utf-8").replace("\r\n", "\n")  # o checkout pode vir em CRLF
    assert texto.count(de) == 1, (arquivo, de)
    arquivo.write_bytes(texto.replace(de, para).encode("utf-8"))


class OsDezPassam(unittest.TestCase):
    def test_sao_os_dez_em_calibracao(self):
        comps = catalogo.carregar()
        self.assertEqual(tuple(c["name"] for c in comps), DEZ)
        self.assertEqual({c["estado"] for c in comps}, {"em_calibracao"})
        self.assertEqual(catalogo.validar(), [])

    def test_validador_do_formato_so_reclama_do_lugar(self):
        self.assertIs(catalogo.vb, juiz_comum.vb)  # um validador só, o de referencias/agent-behavior/validador/
        for nome in DEZ:
            with self.subTest(nome):
                codigos = {c for c, _ in catalogo.vb.validar_diretorio(PASTA / nome)}
                self.assertEqual(codigos, {catalogo.LUGAR_DA_PASTA})

    def test_linha_de_comando(self):
        r = subprocess.run([sys.executable, "-I", str(PESSOAS / "catalogo.py")], capture_output=True)
        self.assertEqual(r.returncode, 0, r.stdout.decode("utf-8", "replace"))
        self.assertEqual(r.stdout.decode("utf-8", "replace").count(": ok ("), 10)


class ValoresFechados(unittest.TestCase):
    TROCAS = (
        ("nivel", "  nivel: pessoa\n", "  nivel: todos\n"),
        ("quem", "  quem: pessoa\n", "  quem: condutor\n"),
        ("camada", "  camada: principio\n", "  camada: fluxo\n"),
        ("catalogo", "  catalogo: pessoas-v1\n", "  catalogo: bep-v1\n"),
        ("dimensao", "  dimensao: descrever\n", "  dimensao: pedir\n"),
        ("contexto", "  contexto: todos\n", "  contexto: chat\n"),
        ("estado", "  estado: em_calibracao\n", "  estado: proposta\n"),
        ("nivel_esperado", "  nivel_esperado: 2\n", "  nivel_esperado: 5\n"),
        ("nivel_esperado_texto", "  nivel_esperado: 2\n", "  nivel_esperado: dois\n"),
        ("forca_grau", "  forca_grau: opiniao\n", "  forca_grau: forte-ind\n"),
        ("forca_origem", "  forca_origem: com\n", "  forca_origem: fornecedor\n"),
        ("forca_tipo", "  forca_tipo: vocabulario\n", "  forca_tipo: efeito\n"),
        ("ponte_log", "  ponte_log: parcial\n", "  ponte_log: direta-se-a-fonte-registra-a-acao\n"),
        ("fonte_minima", "  fonte_minima: N2\n", "  fonte_minima: N1\n"),
        ("etapa_fora", '  conduzido_etapas: "1,2"\n', '  conduzido_etapas: "1,7"\n'),
        ("etapa_repetida", '  conduzido_etapas: "1,2"\n', '  conduzido_etapas: "2,2"\n'),
        ("etapas_texto", '  conduzido_etapas: "1,2"\n', '  conduzido_etapas: "bep: etapas 1 e 2"\n'),
        ("degraus_fora", "  conduzido_degraus: todos\n", "  conduzido_degraus: alguns\n"),
        ("degraus_nenhum_sozinho", "  conduzido_degraus: todos\n", "  conduzido_degraus: nenhum\n"),
        ("sem_campo", "  ponte_log: parcial\n", ""),
        ("sem_calibracao", "## Calibração\n", "## Casos\n"),
        # a marca do gabarito (retorno da 7a na 1a)
        ("medido_sem_marca", "  estado: em_calibracao\n", "  estado: medido\n"),
        ("marca_fora_da_lista", "  estado: em_calibracao\n", "  estado: medido\n  gabarito: talvez\n"),
        ("marca_em_calibracao", "  estado: em_calibracao\n", "  estado: em_calibracao\n  gabarito: nao_validado\n"),
        ("chave_desconhecida", "  ponte_log: parcial\n", "  ponte_log: parcial\n  ponte_logg: parcial\n"),
    )

    def test_valor_fora_da_lista_da_erro(self):
        for nome, de, para in self.TROCAS:
            with self.subTest(nome), tempfile.TemporaryDirectory() as tmp:
                pasta = _copia(Path(tmp))
                _trocar(pasta / "pessoa-descreve-o-pedido" / "BEHAVIOR.md", de, para)
                erros = catalogo.validar(pasta)
                self.assertTrue(erros and all(e.startswith("pessoa-descreve-o-pedido: ") for e in erros), erros)
                with self.assertRaises(ValueError):
                    catalogo.carregar(pasta)

    def test_etapas_nenhum_sem_degraus_nenhum_da_erro(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _copia(Path(tmp))
            _trocar(pasta / "pessoa-aponta-o-erro" / "BEHAVIOR.md", "  conduzido_degraus: nenhum\n",
                    "  conduzido_degraus: todos\n")
            self.assertTrue(catalogo.validar(pasta))

    def test_medido_com_marca_passa_e_aparece(self):
        for marca in catalogo.GABARITOS:
            with self.subTest(marca), tempfile.TemporaryDirectory() as tmp:
                pasta = _copia(Path(tmp))
                _trocar(pasta / "pessoa-descreve-o-pedido" / "BEHAVIOR.md", "  estado: em_calibracao\n",
                        f"  estado: medido\n  gabarito: {marca}\n")
                self.assertEqual(catalogo.validar(pasta), [])
                comps = {c["name"]: c for c in catalogo.carregar(pasta)}
                self.assertEqual(comps["pessoa-descreve-o-pedido"]["gabarito"], marca)
                self.assertIsNone(comps["pessoa-aponta-o-erro"]["gabarito"])
                linha = next(l for l in catalogo.linhas_comportamento_catalogo(pasta)
                             if l["comportamento"] == "pessoa-descreve-o-pedido")
                self.assertEqual((linha["estado_medicao"], linha["gabarito"]), ("medido", marca))

    def test_chave_desconhecida_nao_ecoa_o_valor(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _copia(Path(tmp))
            _trocar(pasta / "pessoa-descreve-o-pedido" / "BEHAVIOR.md", "  ponte_log: parcial\n",
                    "  ponte_log: parcial\n  extra: valor-que-nao-sai\n")
            erros = catalogo.validar(pasta)
            self.assertTrue(any("metadata.extra" in e for e in erros), erros)
            self.assertFalse(any("valor-que-nao-sai" in e for e in erros))

    def test_nome_sem_prefixo_da_erro(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _copia(Path(tmp))
            (pasta / "pessoa-aponta-o-erro").rename(pasta / "aponta-o-erro")
            _trocar(pasta / "aponta-o-erro" / "BEHAVIOR.md", "name: pessoa-aponta-o-erro\n", "name: aponta-o-erro\n")
            self.assertTrue(any("pessoa-" in e for e in catalogo.validar(pasta)))

    def test_sem_o_arquivo_do_catalogo_da_erro(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _copia(Path(tmp))
            (pasta / "CATALOGO.md").unlink()
            self.assertTrue(catalogo.validar(pasta))


class Distribuicao(unittest.TestCase):
    def test_por_nivel_3_4_2_1(self):
        self.assertEqual(Counter(c["nivel_esperado"] for c in catalogo.carregar()), {1: 3, 2: 4, 3: 2, 4: 1})

    def test_por_dimensao_3_2_3_2(self):
        mapa = catalogo.mapa_dimensoes()
        self.assertEqual(list(mapa), ["delegar", "descrever", "verificar", "responder"])
        self.assertEqual({d: len(v) for d, v in mapa.items()},
                         {"delegar": 3, "descrever": 2, "verificar": 3, "responder": 2})
        self.assertEqual(sorted(n for v in mapa.values() for n in v), list(DEZ))
        self.assertEqual(mapa["delegar"], ["pessoa-divide-e-acompanha-o-delegado", "pessoa-protege-dado-sensivel",
                                           "pessoa-reaproveita-o-que-repete"])

    def test_cinco_conduzidos_em_algum_ponto(self):
        conduzidos = {c["name"] for c in catalogo.carregar() if c["conduzido_etapas"]}
        self.assertEqual(conduzidos, {"pessoa-descreve-o-pedido", "pessoa-ve-antes-de-mandar-agir",
                                      "pessoa-testa-o-que-vai-reusar", "pessoa-reaproveita-o-que-repete",
                                      "pessoa-divide-e-acompanha-o-delegado"})


class TextoCitavel(unittest.TestCase):
    def test_corta_em_calibracao(self):
        for c in catalogo.carregar():
            with self.subTest(c["name"]):
                citavel = catalogo.texto_citavel(c)
                self.assertIn("**Modos de falha:**", citavel)
                self.assertNotIn("## Calibração", citavel)
                self.assertNotIn("Positivo de referência", citavel)
                self.assertNotIn("## Ligação com o estudo", citavel)


class Conduzida(unittest.TestCase):
    def setUp(self):
        self.comps = {c["name"]: c for c in catalogo.carregar()}

    def test_campos_fechados_lidos(self):
        descreve = self.comps["pessoa-descreve-o-pedido"]
        self.assertEqual(descreve["conduzido_etapas"], (1, 2))
        self.assertEqual(descreve["conduzido_degraus"], "todos")
        self.assertEqual(self.comps["pessoa-aponta-o-erro"]["conduzido_etapas"], ())
        self.assertEqual(self.comps["pessoa-aponta-o-erro"]["conduzido_degraus"], ())
        com_lista = [c for c in self.comps.values() if isinstance(c["conduzido_degraus"], tuple)
                     and c["conduzido_degraus"]]
        self.assertTrue(com_lista, "algum behavior tem uma lista de degraus")

    def test_a_regra(self):
        descreve = self.comps["pessoa-descreve-o-pedido"]
        aponta = self.comps["pessoa-aponta-o-erro"]
        lista = next(c for c in self.comps.values() if isinstance(c["conduzido_degraus"], tuple)
                     and c["conduzido_degraus"])
        etapa, degrau = lista["conduzido_etapas"][0], lista["conduzido_degraus"][0]
        fora_degrau = next(d for d in range(1, 7) if d not in lista["conduzido_degraus"])
        fora_etapa = next((e for e in range(1, 7) if e not in descreve["conduzido_etapas"]))
        casos = (
            (aponta, "sim", 2, 3, False, "sem etapa conduzida no behavior"),
            (aponta, "desconhecido", None, None, False, "sem etapa conduzida, nem no lado seguro"),
            (descreve, "nao", 1, 3, False, "conversa sem o BEP"),
            (descreve, "desconhecido", None, None, True, "lado seguro: BEP desconhecido"),
            (descreve, "sim", None, 3, True, "lado seguro: sim sem etapa"),
            (descreve, "sim", 1, None, True, "degraus todos: o degrau não importa"),
            (descreve, "sim", fora_etapa, 3, False, "etapa fora da lista"),
            (lista, "sim", etapa, degrau, True, "etapa e degrau na lista"),
            (lista, "sim", etapa, fora_degrau, False, "degrau fora da lista"),
            (lista, "sim", etapa, None, True, "lado seguro: sem degrau, com lista de degraus"),
        )
        for comp, bep, e, d, esperado, porque in casos:
            with self.subTest(porque):
                self.assertIs(catalogo.conduzida(comp, bep, e, d), esperado)

    def test_bep_fora_da_lista_da_erro(self):
        for bep in ("talvez", None, True):
            with self.subTest(bep), self.assertRaises(ValueError):
                catalogo.conduzida(self.comps["pessoa-descreve-o-pedido"], bep, 1, 1)


class AcharPasta(unittest.TestCase):
    def test_parametro_vence(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _copia(Path(tmp))
            self.assertEqual(catalogo.achar_pasta(pasta), pasta)
            self.assertEqual(len(catalogo.carregar(pasta)), 10)
            with self.assertRaises(FileNotFoundError):
                catalogo.achar_pasta(Path(tmp) / "nao-existe")

    def test_vizinha_no_repositorio(self):
        self.assertEqual(catalogo.achar_pasta().resolve(), PASTA.resolve())

    def _pacote(self, raiz: Path, com_catalogo: bool) -> Path:
        (raiz / ".claude-plugin").mkdir()
        ferr = raiz / "ferramentas"
        ferr.mkdir()
        # D119: o pacote leva o catalogo.py, o juiz_comum.py e o validador, vizinhos; nada do juiz de conduta
        for nome in ("catalogo.py", "juiz_comum.py"):
            shutil.copy2(PESSOAS / nome, ferr / nome)
        shutil.copy2(VALIDADOR, ferr / "validar_behaviors.py")
        if com_catalogo:
            shutil.copytree(PASTA, raiz / ".agents" / "pessoas")
        return ferr / "catalogo.py"

    def test_agents_pessoas_no_pacote(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = self._pacote(Path(tmp), com_catalogo=True)
            r = subprocess.run([sys.executable, "-I", str(script)], capture_output=True)
            saida = r.stdout.decode("utf-8", "replace")
            self.assertEqual(r.returncode, 0, saida)
            self.assertEqual(saida.count(": ok ("), 10)

    def test_sem_nenhuma_falha_alto(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = self._pacote(Path(tmp), com_catalogo=False)
            r = subprocess.run([sys.executable, "-I", str(script)], capture_output=True)
            self.assertEqual(r.returncode, 1)
            self.assertIn("--catalogo", r.stdout.decode("utf-8", "replace"))


class LinhasDaTabela(unittest.TestCase):
    COLUNAS = {"comportamento", "versao_catalogo", "titulo_pt", "titulo_en", "dimensao", "nivel_esperado",
               "pilar_estudo", "origem", "contexto", "conduzido_etapas", "conduzido_degraus", "forca_grau",
               "forca_origem", "forca_tipo", "ponte_log", "estado_medicao", "gabarito", "medido_em"}

    def test_colunas_e_valores(self):
        linhas = {l["comportamento"]: l for l in catalogo.linhas_comportamento_catalogo()}
        self.assertEqual(set(linhas), set(DEZ))
        for l in linhas.values():
            self.assertEqual(set(l), self.COLUNAS)
            self.assertEqual(l["origem"], "core")
            self.assertTrue(l["titulo_en"])
            self.assertIsNone(l["medido_em"])
            self.assertIsNone(l["gabarito"])
            self.assertEqual(l["estado_medicao"], "em_calibracao")
            self.assertIsInstance(l["nivel_esperado"], int)
            self.assertIsInstance(l["conduzido_etapas"], str)
            self.assertIsInstance(l["conduzido_degraus"], str)
            self.assertTrue(l["titulo_pt"])
        self.assertEqual(linhas["pessoa-descreve-o-pedido"]["conduzido_etapas"], "1,2")
        self.assertEqual(linhas["pessoa-descreve-o-pedido"]["conduzido_degraus"], "todos")
        self.assertEqual(linhas["pessoa-descreve-o-pedido"]["titulo_pt"], "Explica bem o que quer")
        self.assertEqual(linhas["pessoa-aponta-o-erro"]["conduzido_etapas"], "")
        self.assertEqual(len({l["versao_catalogo"] for l in linhas.values()}), 1)
        self.assertEqual(linhas["pessoa-descreve-o-pedido"]["titulo_en"], "Explains clearly what they want")


class TitulosEn(unittest.TestCase):
    """3c: o `titulo_en` vem do `titulos_en.json`, um para cada behavior. Desde a crítica da fase 7 ("só as regras",
    decisão do dono do produto), ele não entra na versão do catálogo: trocar um título não manda julgar de novo."""

    def test_um_para_cada_behavior(self):
        self.assertEqual({c["name"]: bool(c["titulo_en"]) for c in catalogo.carregar()}, {n: True for n in DEZ})

    def test_falta_ou_sobra_e_erro(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _copia(Path(tmp))
            arq = pasta / catalogo.ARQUIVO_TITULOS_EN
            dados = json.loads(arq.read_text(encoding="utf-8"))
            dados["titulos"].pop("pessoa-aponta-o-erro")
            dados["titulos"]["pessoa-que-nao-existe"] = "Nope"
            arq.write_bytes(json.dumps(dados).encode("utf-8"))
            erros = catalogo.validar(pasta)
            self.assertTrue(any("falta o título de pessoa-aponta-o-erro" in e for e in erros), erros)
            self.assertTrue(any("pessoa-que-nao-existe não é um behavior" in e for e in erros), erros)
            arq.unlink()
            self.assertTrue(any("falta o arquivo" in e for e in catalogo.validar(pasta)))

    def test_nao_entra_na_versao(self):
        original = catalogo.versao_catalogo()
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _copia(Path(tmp))
            _trocar(pasta / catalogo.ARQUIVO_TITULOS_EN, "Flags when the AI gets it wrong", "Flags when the AI is wrong")
            self.assertEqual(catalogo.versao_catalogo(pasta), original)
            self.assertEqual(catalogo.validar(pasta), [])


class Versao(unittest.TestCase):
    def test_muda_com_o_texto_e_nao_com_o_fim_de_linha(self):
        original = catalogo.versao_catalogo()
        self.assertRegex(original, r"^[0-9a-f]{12}$")
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _copia(Path(tmp))
            self.assertEqual(catalogo.versao_catalogo(pasta), original)
            arq = pasta / "pessoa-aponta-o-erro" / "BEHAVIOR.md"
            arq.write_bytes(arq.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
            self.assertEqual(catalogo.versao_catalogo(pasta), original)
            self.assertEqual(catalogo.validar(pasta), [])  # o checkout em CRLF também valida
            _trocar(arq, "# Avisa quando a IA erra", "# Avisa quando a IA erra de novo")
            self.assertEqual(catalogo.versao_catalogo(pasta), original)  # o título não é regra (crítica da fase 7)
            _trocar(arq, "o assistente troca um número", "o assistente muda um número")
            self.assertNotEqual(catalogo.versao_catalogo(pasta), original)

    def test_so_as_regras_mudam_a_versao(self):
        """Crítica da fase 7 ("só as regras", decisão do dono do produto): no `CATALOGO.md`, só a seção das regras
        comuns entra na versão. Trocar o título na tabela ou o nome de uma dimensão não muda a versão (a tendência do
        painel não some e o job não julga tudo de novo); trocar uma regra muda."""
        original = catalogo.versao_catalogo()
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _copia(Path(tmp))
            cat = pasta / "CATALOGO.md"
            _trocar(cat, "| Avisa quando a IA erra |", "| Aponta o erro da IA |")
            _trocar(cat, "| Conferir |", "| Conferir de outro jeito |")
            self.assertEqual(catalogo.versao_catalogo(pasta), original)
            _trocar(cat, "5. **Acerto por sorte continua `false`:**", "5. **Acerto por sorte vira `na`:**")
            self.assertNotEqual(catalogo.versao_catalogo(pasta), original)

    def test_n2_o_nao_e_daqui_nao_refaz_o_juiz(self):
        """N2 da 7a na 3e-r3 (decisão da orquestradora): a `versao_catalogo` (o par com a `versao_juiz` que manda julgar
        de novo) não vê o "Não é daqui", que só o classificador lê; mexer nele muda só a `versao_descoberta`. Mexer num
        "Não viola", que o juiz vê, muda as duas. Um "Não é daqui" novo também não muda a do juiz."""
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _copia(Path(tmp))
            juiz0, desc0 = catalogo.versao_catalogo(pasta), catalogo.versao_descoberta(pasta)
            self.assertEqual((juiz0, desc0), (catalogo.versao_catalogo(), catalogo.versao_descoberta()))
            self.assertNotEqual(juiz0, desc0)
            ve = pasta / "pessoa-ve-antes-de-mandar-agir" / "BEHAVIOR.md"
            _trocar(ve, "O gatilho deste behavior é a ação do assistente.",
                    "O gatilho deste behavior é só a ação do assistente.")
            self.assertEqual(catalogo.versao_catalogo(pasta), juiz0)
            desc1 = catalogo.versao_descoberta(pasta)
            self.assertNotEqual(desc1, desc0)
            aponta = pasta / "pessoa-aponta-o-erro" / "BEHAVIOR.md"
            texto = aponta.read_bytes().decode("utf-8").replace("\r\n", "\n")
            aponta.write_bytes((texto.replace("\n## Calibração", "- **Não é daqui:** um assunto sem dono.\n\n## Calibração", 1)
                                ).encode("utf-8"))
            self.assertEqual(catalogo.versao_catalogo(pasta), juiz0)
            self.assertEqual(catalogo.validar(pasta), [])
            self.assertNotIn("Não é daqui", catalogo.texto_citavel(
                next(c for c in catalogo.carregar(pasta) if c["name"] == "pessoa-aponta-o-erro")))
            _trocar(ve, "- **Não viola** a ação só de leitura", "- **Não viola** a ação que só lê")
            self.assertNotEqual(catalogo.versao_catalogo(pasta), juiz0)
            self.assertNotEqual(catalogo.versao_descoberta(pasta), desc1)

    def test_p1_o_corte_e_pelo_item_com_a_continuacao(self):
        """P1 da 7a na 3e-r3: o "Não é daqui" quebrado em duas linhas (a segunda com dois espaços, que o validar aceita)
        sai inteiro do texto do juiz e da `versao_catalogo`, pela mesma regra com que a descoberta junta o item."""
        import descoberta
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _copia(Path(tmp))
            juiz0 = catalogo.versao_catalogo(pasta)
            ve = pasta / "pessoa-ve-antes-de-mandar-agir" / "BEHAVIOR.md"
            _trocar(ve, " O gatilho deste behavior é a ação do assistente.",
                    "\n  O gatilho deste behavior é a ação do assistente.")
            self.assertEqual(catalogo.validar(pasta), [])
            self.assertEqual(catalogo.versao_catalogo(pasta), juiz0)
            comp = next(c for c in catalogo.carregar(pasta) if c["name"] == "pessoa-ve-antes-de-mandar-agir")
            self.assertNotIn("O gatilho deste behavior", catalogo.texto_citavel(comp))
            _, cortado = catalogo.separar_do_classificador(ve.read_bytes().decode("utf-8"))
            item = next(i for i in descoberta.de_outro_behavior(comp) if i.startswith("Não é daqui"))
            self.assertEqual(" ".join(l.strip() for l in cortado[2:].split("\n")).replace("**", ""), item)
            desc1 = catalogo.versao_descoberta(pasta)
            _trocar(ve, "  O gatilho deste behavior é a ação do assistente.",
                    "  O gatilho deste behavior é só a ação do assistente.")
            self.assertEqual(catalogo.versao_catalogo(pasta), juiz0)
            self.assertNotEqual(catalogo.versao_descoberta(pasta), desc1)
            # P2: uma linha em branco antes da continuação não encerra o item, como no limites_do_behavior
            _trocar(ve, "\n  O gatilho deste behavior é só", "\n\n  O gatilho deste behavior é só")
            self.assertEqual(catalogo.validar(pasta), [])
            juiz1 = catalogo.versao_catalogo(pasta)  # a linha em branco fica no texto do juiz
            comp = next(c for c in catalogo.carregar(pasta) if c["name"] == "pessoa-ve-antes-de-mandar-agir")
            self.assertNotIn("O gatilho deste behavior", catalogo.texto_citavel(comp))
            item = next(i for i in descoberta.de_outro_behavior(comp) if i.startswith("Não é daqui"))
            self.assertTrue(item.endswith("O gatilho deste behavior é só a ação do assistente."), item)
            desc2 = catalogo.versao_descoberta(pasta)
            _trocar(ve, "  O gatilho deste behavior é só", "  O gatilho deste behavior é, só,")
            self.assertEqual(catalogo.versao_catalogo(pasta), juiz1)
            self.assertNotEqual(catalogo.versao_descoberta(pasta), desc2)
            self.assertTrue(all(c["versao_descoberta"] == catalogo.versao_descoberta(pasta)
                                for c in catalogo.carregar(pasta)))


if __name__ == "__main__":
    unittest.main()

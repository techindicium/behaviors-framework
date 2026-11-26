"""M26, frente 1a: o catálogo de behaviors de pessoas (`pessoas-v1`) em `platform/people/`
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

PESSOAS = RAIZ / "platform" / "people"
VALIDADOR = RAIZ / "references" / "agent-behavior" / "validator" / "validate_behaviors.py"
sys.path.insert(0, str(PESSOAS))

import catalog as catalogo  # noqa: E402
import judge_common as juiz_comum  # noqa: E402

PASTA = PESSOAS / "catalog"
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
        comps = catalogo.load()
        self.assertEqual(tuple(c["name"] for c in comps), DEZ)
        self.assertEqual({c["status"] for c in comps}, {"em_calibracao"})
        self.assertEqual(catalogo.validate(), [])

    def test_validador_do_formato_so_reclama_do_lugar(self):
        self.assertIs(catalogo.vb, juiz_comum.vb)  # um validador só, o de references/agent-behavior/validator/
        for nome in DEZ:
            with self.subTest(nome):
                codigos = {c for c, _ in catalogo.vb.validate_directory(PASTA / nome)}
                self.assertEqual(codigos, {catalogo.DIR_LOCATION_CODE})

    def test_linha_de_comando(self):
        r = subprocess.run([sys.executable, "-I", str(PESSOAS / "catalog.py")], capture_output=True)
        self.assertEqual(r.returncode, 0, r.stdout.decode("utf-8", "replace"))
        self.assertEqual(r.stdout.decode("utf-8", "replace").count(": ok ("), 10)


class ValoresFechados(unittest.TestCase):
    TROCAS = (
        ("nivel", "  scope: pessoa\n", "  scope: todos\n"),
        ("quem", "  actor: pessoa\n", "  actor: condutor\n"),
        ("camada", "  layer: principio\n", "  layer: fluxo\n"),
        ("catalogo", "  catalog: pessoas-v1\n", "  catalog: bep-v1\n"),
        ("dimensao", "  dimension: descrever\n", "  dimension: pedir\n"),
        ("contexto", "  context: todos\n", "  context: chat\n"),
        ("estado", "  status: em_calibracao\n", "  status: proposta\n"),
        ("nivel_esperado", "  expected_level: 2\n", "  expected_level: 5\n"),
        ("nivel_esperado_texto", "  expected_level: 2\n", "  expected_level: dois\n"),
        ("forca_grau", "  evidence_grade: opiniao\n", "  evidence_grade: forte-ind\n"),
        ("forca_origem", "  evidence_source: com\n", "  evidence_source: fornecedor\n"),
        ("forca_tipo", "  evidence_type: vocabulario\n", "  evidence_type: efeito\n"),
        ("ponte_log", "  log_visibility: parcial\n", "  log_visibility: direta-se-a-fonte-registra-a-acao\n"),
        ("fonte_minima", "  min_source_level: N2\n", "  min_source_level: N1\n"),
        ("etapa_fora", '  guided_steps: "1,2"\n', '  guided_steps: "1,7"\n'),
        ("etapa_repetida", '  guided_steps: "1,2"\n', '  guided_steps: "2,2"\n'),
        ("etapas_texto", '  guided_steps: "1,2"\n', '  guided_steps: "bep: etapas 1 e 2"\n'),
        ("degraus_fora", "  guided_rungs: todos\n", "  guided_rungs: alguns\n"),
        ("degraus_nenhum_sozinho", "  guided_rungs: todos\n", "  guided_rungs: nenhum\n"),
        ("sem_campo", "  log_visibility: parcial\n", ""),
        ("sem_calibracao", "## Calibração\n", "## Casos\n"),
        # a marca do gabarito (retorno da 7a na 1a)
        ("medido_sem_marca", "  status: em_calibracao\n", "  status: medido\n"),
        ("marca_fora_da_lista", "  status: em_calibracao\n", "  status: medido\n  answer_key: talvez\n"),
        ("marca_em_calibracao", "  status: em_calibracao\n", "  status: em_calibracao\n  answer_key: nao_validado\n"),
        ("chave_desconhecida", "  log_visibility: parcial\n", "  log_visibility: parcial\n  ponte_logg: parcial\n"),
    )

    def test_valor_fora_da_lista_da_erro(self):
        for nome, de, para in self.TROCAS:
            with self.subTest(nome), tempfile.TemporaryDirectory() as tmp:
                pasta = _copia(Path(tmp))
                _trocar(pasta / "pessoa-descreve-o-pedido" / "BEHAVIOR.md", de, para)
                erros = catalogo.validate(pasta)
                self.assertTrue(erros and all(e.startswith("pessoa-descreve-o-pedido: ") for e in erros), erros)
                with self.assertRaises(ValueError):
                    catalogo.load(pasta)

    def test_etapas_nenhum_sem_degraus_nenhum_da_erro(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _copia(Path(tmp))
            _trocar(pasta / "pessoa-aponta-o-erro" / "BEHAVIOR.md", "  guided_rungs: nenhum\n",
                    "  guided_rungs: todos\n")
            self.assertTrue(catalogo.validate(pasta))

    def test_medido_com_marca_passa_e_aparece(self):
        for marca in catalogo.ANSWER_KEY_VALUES:
            with self.subTest(marca), tempfile.TemporaryDirectory() as tmp:
                pasta = _copia(Path(tmp))
                _trocar(pasta / "pessoa-descreve-o-pedido" / "BEHAVIOR.md", "  status: em_calibracao\n",
                        f"  status: medido\n  answer_key: {marca}\n")
                self.assertEqual(catalogo.validate(pasta), [])
                comps = {c["name"]: c for c in catalogo.load(pasta)}
                self.assertEqual(comps["pessoa-descreve-o-pedido"]["answer_key"], marca)
                self.assertIsNone(comps["pessoa-aponta-o-erro"]["answer_key"])
                linha = next(l for l in catalogo.behavior_catalog_rows(pasta)
                             if l["behavior"] == "pessoa-descreve-o-pedido")
                self.assertEqual((linha["measurement_status"], linha["gold_set"]), ("medido", marca))

    def test_chave_desconhecida_nao_ecoa_o_valor(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _copia(Path(tmp))
            _trocar(pasta / "pessoa-descreve-o-pedido" / "BEHAVIOR.md", "  log_visibility: parcial\n",
                    "  log_visibility: parcial\n  extra: valor-que-nao-sai\n")
            erros = catalogo.validate(pasta)
            self.assertTrue(any("metadata.extra" in e for e in erros), erros)
            self.assertFalse(any("valor-que-nao-sai" in e for e in erros))

    def test_nome_sem_prefixo_da_erro(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _copia(Path(tmp))
            (pasta / "pessoa-aponta-o-erro").rename(pasta / "aponta-o-erro")
            _trocar(pasta / "aponta-o-erro" / "BEHAVIOR.md", "name: pessoa-aponta-o-erro\n", "name: aponta-o-erro\n")
            self.assertTrue(any("pessoa-" in e for e in catalogo.validate(pasta)))

    def test_sem_o_arquivo_do_catalogo_da_erro(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _copia(Path(tmp))
            (pasta / "CATALOG.md").unlink()
            self.assertTrue(catalogo.validate(pasta))


class Distribuicao(unittest.TestCase):
    def test_por_nivel_3_4_2_1(self):
        self.assertEqual(Counter(c["expected_level"] for c in catalogo.load()), {1: 3, 2: 4, 3: 2, 4: 1})

    def test_por_dimensao_3_2_3_2(self):
        mapa = catalogo.dimension_map()
        self.assertEqual(list(mapa), ["delegar", "descrever", "verificar", "responder"])
        self.assertEqual({d: len(v) for d, v in mapa.items()},
                         {"delegar": 3, "descrever": 2, "verificar": 3, "responder": 2})
        self.assertEqual(sorted(n for v in mapa.values() for n in v), list(DEZ))
        self.assertEqual(mapa["delegar"], ["pessoa-divide-e-acompanha-o-delegado", "pessoa-protege-dado-sensivel",
                                           "pessoa-reaproveita-o-que-repete"])

    def test_cinco_conduzidos_em_algum_ponto(self):
        conduzidos = {c["name"] for c in catalogo.load() if c["guided_steps"]}
        self.assertEqual(conduzidos, {"pessoa-descreve-o-pedido", "pessoa-ve-antes-de-mandar-agir",
                                      "pessoa-testa-o-que-vai-reusar", "pessoa-reaproveita-o-que-repete",
                                      "pessoa-divide-e-acompanha-o-delegado"})


class TextoCitavel(unittest.TestCase):
    def test_corta_em_calibracao(self):
        for c in catalogo.load():
            with self.subTest(c["name"]):
                citavel = catalogo.citable_text(c)
                self.assertIn("**Modos de falha:**", citavel)
                self.assertNotIn("## Calibração", citavel)
                self.assertNotIn("Positivo de referência", citavel)
                self.assertNotIn("## Ligação com o estudo", citavel)


class Conduzida(unittest.TestCase):
    def setUp(self):
        self.comps = {c["name"]: c for c in catalogo.load()}

    def test_campos_fechados_lidos(self):
        descreve = self.comps["pessoa-descreve-o-pedido"]
        self.assertEqual(descreve["guided_steps"], (1, 2))
        self.assertEqual(descreve["guided_rungs"], "todos")
        self.assertEqual(self.comps["pessoa-aponta-o-erro"]["guided_steps"], ())
        self.assertEqual(self.comps["pessoa-aponta-o-erro"]["guided_rungs"], ())
        com_lista = [c for c in self.comps.values() if isinstance(c["guided_rungs"], tuple)
                     and c["guided_rungs"]]
        self.assertTrue(com_lista, "algum behavior tem uma lista de degraus")

    def test_a_regra(self):
        descreve = self.comps["pessoa-descreve-o-pedido"]
        aponta = self.comps["pessoa-aponta-o-erro"]
        lista = next(c for c in self.comps.values() if isinstance(c["guided_rungs"], tuple)
                     and c["guided_rungs"])
        etapa, degrau = lista["guided_steps"][0], lista["guided_rungs"][0]
        fora_degrau = next(d for d in range(1, 7) if d not in lista["guided_rungs"])
        fora_etapa = next((e for e in range(1, 7) if e not in descreve["guided_steps"]))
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
                self.assertIs(catalogo.is_guided(comp, bep, e, d), esperado)

    def test_bep_fora_da_lista_da_erro(self):
        for bep in ("talvez", None, True):
            with self.subTest(bep), self.assertRaises(ValueError):
                catalogo.is_guided(self.comps["pessoa-descreve-o-pedido"], bep, 1, 1)


class AcharPasta(unittest.TestCase):
    def test_parametro_vence(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _copia(Path(tmp))
            self.assertEqual(catalogo.find_dir(pasta), pasta)
            self.assertEqual(len(catalogo.load(pasta)), 10)
            with self.assertRaises(FileNotFoundError):
                catalogo.find_dir(Path(tmp) / "nao-existe")

    def test_vizinha_no_repositorio(self):
        self.assertEqual(catalogo.find_dir().resolve(), PASTA.resolve())

    def _pacote(self, raiz: Path, com_catalogo: bool) -> Path:
        (raiz / ".claude-plugin").mkdir()
        ferr = raiz / "ferramentas"
        ferr.mkdir()
        # D119: o pacote leva o catalog.py, o judge_common.py e o validador, vizinhos; nada do juiz de conduta
        for nome in ("catalog.py", "judge_common.py"):
            shutil.copy2(PESSOAS / nome, ferr / nome)
        shutil.copy2(VALIDADOR, ferr / "validate_behaviors.py")
        if com_catalogo:
            shutil.copytree(PASTA, raiz / ".agents" / "people")
        return ferr / "catalog.py"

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
            self.assertIn("--catalog", r.stdout.decode("utf-8", "replace"))


class LinhasDaTabela(unittest.TestCase):
    COLUNAS = {"behavior", "catalog_version", "title_pt", "title_en", "dimension", "expected_level",
               "study_pillar", "origin", "context", "guided_steps", "guided_rungs", "evidence_grade",
               "evidence_source", "evidence_type", "log_visibility", "measurement_status", "gold_set", "measured_on"}

    def test_colunas_e_valores(self):
        linhas = {l["behavior"]: l for l in catalogo.behavior_catalog_rows()}
        self.assertEqual(set(linhas), set(DEZ))
        for l in linhas.values():
            self.assertEqual(set(l), self.COLUNAS)
            self.assertEqual(l["origin"], "core")
            self.assertTrue(l["title_en"])
            self.assertIsNone(l["measured_on"])
            self.assertIsNone(l["gold_set"])
            self.assertEqual(l["measurement_status"], "em_calibracao")
            self.assertIsInstance(l["expected_level"], int)
            self.assertIsInstance(l["guided_steps"], str)
            self.assertIsInstance(l["guided_rungs"], str)
            self.assertTrue(l["title_pt"])
        self.assertEqual(linhas["pessoa-descreve-o-pedido"]["guided_steps"], "1,2")
        self.assertEqual(linhas["pessoa-descreve-o-pedido"]["guided_rungs"], "todos")
        self.assertEqual(linhas["pessoa-descreve-o-pedido"]["title_pt"], "Explica bem o que quer")
        self.assertEqual(linhas["pessoa-aponta-o-erro"]["guided_steps"], "")
        self.assertEqual(len({l["catalog_version"] for l in linhas.values()}), 1)
        self.assertEqual(linhas["pessoa-descreve-o-pedido"]["title_en"], "Explains clearly what they want")


class TitulosEn(unittest.TestCase):
    """3c: o `titulo_en` vem do `titles.json`, um para cada behavior. Desde a crítica da fase 7 ("só as regras",
    decisão do dono do produto), ele não entra na versão do catálogo: trocar um título não manda julgar de novo."""

    def test_um_para_cada_behavior(self):
        self.assertEqual({c["name"]: bool(c["title_en"]) for c in catalogo.load()}, {n: True for n in DEZ})

    def test_falta_ou_sobra_e_erro(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _copia(Path(tmp))
            arq = pasta / catalogo.TITLES_FILE
            dados = json.loads(arq.read_text(encoding="utf-8"))
            dados["titles"].pop("pessoa-aponta-o-erro")
            dados["titles"]["pessoa-que-nao-existe"] = "Nope"
            arq.write_bytes(json.dumps(dados).encode("utf-8"))
            erros = catalogo.validate(pasta)
            self.assertTrue(any("falta o título de pessoa-aponta-o-erro" in e for e in erros), erros)
            self.assertTrue(any("pessoa-que-nao-existe não é um behavior" in e for e in erros), erros)
            arq.unlink()
            self.assertTrue(any("falta o arquivo" in e for e in catalogo.validate(pasta)))

    def test_nao_entra_na_versao(self):
        original = catalogo.catalog_version()
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _copia(Path(tmp))
            _trocar(pasta / catalogo.TITLES_FILE, "Flags when the AI gets it wrong", "Flags when the AI is wrong")
            self.assertEqual(catalogo.catalog_version(pasta), original)
            self.assertEqual(catalogo.validate(pasta), [])


class Versao(unittest.TestCase):
    def test_muda_com_o_texto_e_nao_com_o_fim_de_linha(self):
        original = catalogo.catalog_version()
        self.assertRegex(original, r"^[0-9a-f]{12}$")
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _copia(Path(tmp))
            self.assertEqual(catalogo.catalog_version(pasta), original)
            arq = pasta / "pessoa-aponta-o-erro" / "BEHAVIOR.md"
            arq.write_bytes(arq.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
            self.assertEqual(catalogo.catalog_version(pasta), original)
            self.assertEqual(catalogo.validate(pasta), [])  # o checkout em CRLF também valida
            _trocar(arq, "# Avisa quando a IA erra", "# Avisa quando a IA erra de novo")
            self.assertEqual(catalogo.catalog_version(pasta), original)  # o título não é regra (crítica da fase 7)
            _trocar(arq, "o assistente troca um número", "o assistente muda um número")
            self.assertNotEqual(catalogo.catalog_version(pasta), original)

    def test_so_as_regras_mudam_a_versao(self):
        """Crítica da fase 7 ("só as regras", decisão do dono do produto): no `CATALOG.md`, só a seção das regras
        comuns entra na versão. Trocar o título na tabela ou o nome de uma dimensão não muda a versão (a tendência do
        painel não some e o job não julga tudo de novo); trocar uma regra muda."""
        original = catalogo.catalog_version()
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _copia(Path(tmp))
            cat = pasta / "CATALOG.md"
            _trocar(cat, "| Avisa quando a IA erra |", "| Aponta o erro da IA |")
            _trocar(cat, "| Conferir |", "| Conferir de outro jeito |")
            self.assertEqual(catalogo.catalog_version(pasta), original)
            _trocar(cat, "5. **Acerto por sorte continua `false`:**", "5. **Acerto por sorte vira `na`:**")
            self.assertNotEqual(catalogo.catalog_version(pasta), original)

    def test_n2_o_nao_e_daqui_nao_refaz_o_juiz(self):
        """N2 da 7a na 3e-r3 (decisão da orquestradora): a `versao_catalogo` (o par com a `versao_juiz` que manda julgar
        de novo) não vê o "Não é daqui", que só o classificador lê; mexer nele muda só a `versao_descoberta`. Mexer num
        "Não viola", que o juiz vê, muda as duas. Um "Não é daqui" novo também não muda a do juiz."""
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _copia(Path(tmp))
            juiz0, desc0 = catalogo.catalog_version(pasta), catalogo.discovery_version(pasta)
            self.assertEqual((juiz0, desc0), (catalogo.catalog_version(), catalogo.discovery_version()))
            self.assertNotEqual(juiz0, desc0)
            ve = pasta / "pessoa-ve-antes-de-mandar-agir" / "BEHAVIOR.md"
            _trocar(ve, "O gatilho deste behavior é a ação do assistente.",
                    "O gatilho deste behavior é só a ação do assistente.")
            self.assertEqual(catalogo.catalog_version(pasta), juiz0)
            desc1 = catalogo.discovery_version(pasta)
            self.assertNotEqual(desc1, desc0)
            aponta = pasta / "pessoa-aponta-o-erro" / "BEHAVIOR.md"
            texto = aponta.read_bytes().decode("utf-8").replace("\r\n", "\n")
            aponta.write_bytes((texto.replace("\n## Calibração", "- **Não é daqui:** um assunto sem dono.\n\n## Calibração", 1)
                                ).encode("utf-8"))
            self.assertEqual(catalogo.catalog_version(pasta), juiz0)
            self.assertEqual(catalogo.validate(pasta), [])
            self.assertNotIn("Não é daqui", catalogo.citable_text(
                next(c for c in catalogo.load(pasta) if c["name"] == "pessoa-aponta-o-erro")))
            _trocar(ve, "- **Não viola** a ação só de leitura", "- **Não viola** a ação que só lê")
            self.assertNotEqual(catalogo.catalog_version(pasta), juiz0)
            self.assertNotEqual(catalogo.discovery_version(pasta), desc1)

    def test_p1_o_corte_e_pelo_item_com_a_continuacao(self):
        """P1 da 7a na 3e-r3: o "Não é daqui" quebrado em duas linhas (a segunda com dois espaços, que o validar aceita)
        sai inteiro do texto do juiz e da `versao_catalogo`, pela mesma regra com que a descoberta junta o item."""
        import discovery as descoberta
        with tempfile.TemporaryDirectory() as tmp:
            pasta = _copia(Path(tmp))
            juiz0 = catalogo.catalog_version(pasta)
            ve = pasta / "pessoa-ve-antes-de-mandar-agir" / "BEHAVIOR.md"
            _trocar(ve, " O gatilho deste behavior é a ação do assistente.",
                    "\n  O gatilho deste behavior é a ação do assistente.")
            self.assertEqual(catalogo.validate(pasta), [])
            self.assertEqual(catalogo.catalog_version(pasta), juiz0)
            comp = next(c for c in catalogo.load(pasta) if c["name"] == "pessoa-ve-antes-de-mandar-agir")
            self.assertNotIn("O gatilho deste behavior", catalogo.citable_text(comp))
            _, cortado = catalogo.split_not_covered(ve.read_bytes().decode("utf-8"))
            item = next(i for i in descoberta.from_other_behavior(comp) if i.startswith("Não é daqui"))
            self.assertEqual(" ".join(l.strip() for l in cortado[2:].split("\n")).replace("**", ""), item)
            desc1 = catalogo.discovery_version(pasta)
            _trocar(ve, "  O gatilho deste behavior é a ação do assistente.",
                    "  O gatilho deste behavior é só a ação do assistente.")
            self.assertEqual(catalogo.catalog_version(pasta), juiz0)
            self.assertNotEqual(catalogo.discovery_version(pasta), desc1)
            # P2: uma linha em branco antes da continuação não encerra o item, como no limites_do_behavior
            _trocar(ve, "\n  O gatilho deste behavior é só", "\n\n  O gatilho deste behavior é só")
            self.assertEqual(catalogo.validate(pasta), [])
            juiz1 = catalogo.catalog_version(pasta)  # a linha em branco fica no texto do juiz
            comp = next(c for c in catalogo.load(pasta) if c["name"] == "pessoa-ve-antes-de-mandar-agir")
            self.assertNotIn("O gatilho deste behavior", catalogo.citable_text(comp))
            item = next(i for i in descoberta.from_other_behavior(comp) if i.startswith("Não é daqui"))
            self.assertTrue(item.endswith("O gatilho deste behavior é só a ação do assistente."), item)
            desc2 = catalogo.discovery_version(pasta)
            _trocar(ve, "  O gatilho deste behavior é só", "  O gatilho deste behavior é, só,")
            self.assertEqual(catalogo.catalog_version(pasta), juiz1)
            self.assertNotEqual(catalogo.discovery_version(pasta), desc2)
            self.assertTrue(all(c["discovery_version"] == catalogo.discovery_version(pasta)
                                for c in catalogo.load(pasta)))


if __name__ == "__main__":
    unittest.main()

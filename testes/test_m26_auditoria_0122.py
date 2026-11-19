"""Auditoria Fable da 0.12.2 (construcao-pmo/marcos/M25/auditoria-fable-0122.json), os achados da c7:

- plugin-1: com a ponte, a retirada não apaga na pasta da pessoa; o que volta de antes não vale para o novo aceite, e a
  linha da retirada diz o que ela apaga à mão;
- plugin-2 e plugin-3: o `retomar` diz onde estão o juiz de pessoas, o conversor e o juiz; a revisão da prática só
  julga conversa que terminou depois do aceite, e a revisão adiada (D97) só roda com a marca `.bep/pratica-pendente`;
- plugin-4: o `mover-nivel` roda antes do conferidor, do painel e do `gravar` da fila; o painel conhece `encerrado`;
- plugin-5: o `consolidar --sessao` grava o nome do projeto também quando recebe a pasta, e a `<P>` com
  `pratica.jsonl` fora das julgadas repete só o `pratica`;
- plugin-6 e plugin-7: o leia-me cita a `.bep-perfil/` e o `.gitignore`; o 6.4 diz qual pedido repetir;
- dados-6: o GUIA conta 13 peças nos três lugares, diz como ligar o custo e manda implantar o job antes do plugin.
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
import unittest
from pathlib import Path

from apoio import PLUGIN, RAIZ
import test_m26_perfil as tp  # noqa: E402
from test_m26_juiz_pessoas import FIXTURES  # noqa: E402  (põe o juiz_pessoas.py no caminho)
import juiz_pessoas as jp  # noqa: E402


def ler(p: Path) -> str:
    return p.read_bytes().decode("utf-8").replace("\r\n", "\n")


CONDUCAO = ler(PLUGIN / "referencias" / "conducao.md")
TRILHA = ler(PLUGIN / "referencias" / "trilha.md")
RETOMAR = ler(PLUGIN / "skills" / "retomar" / "SKILL.md")


class Plugin1Retirada(tp.ComPasta):
    def antes_da_retirada(self) -> tuple[str, dict]:
        """Aceite, nível declarado e uma prática julgada; devolve o projeto e a cópia da `.bep-perfil/` (o que fica na
        pasta conectada, porque a ponte não apaga)."""
        self.aceitar()
        self.op("declarar-nivel", "--nivel", "2")
        nome = self.projeto("retira-cd34", 2, [])
        linha = tp.linha_pratica(nome, "sessao-antiga", tp.D0, "pessoa-confere-antes-de-usar", "verificar", "true")
        (self.trabalho / ".bep-perfil" / "pratica.jsonl").write_bytes((json.dumps(linha) + "\n").encode())
        pasta = self.trabalho / ".bep-perfil"
        return nome, {p.name: p.read_bytes() for p in pasta.iterdir() if p.is_file() and p.name != "perfil.json"}

    def de_volta(self, copia: dict) -> None:
        """A conversa seguinte traz da pasta conectada o que a retirada não apagou lá."""
        for n, b in copia.items():
            (self.trabalho / ".bep-perfil" / n).write_bytes(b)

    def test_a_retirada_diz_o_que_saiu(self):
        _, copia = self.antes_da_retirada()
        saida = self.op("aceite", "--resposta", "retirado", em=tp.dia(1))
        self.assertEqual(saida["apagados"], sorted(copia))

    def test_o_novo_sim_nao_herda_o_que_voltou_pela_ponte(self):
        nome, copia = self.antes_da_retirada()
        self.op("aceite", "--resposta", "retirado", em=tp.dia(1))
        self.de_volta(copia)
        self.op("aceite", "--resposta", "sim", "--versao-texto", "aviso-2", em=tp.dia(2))
        # o que voltou sai da cópia da sessão no novo sim
        self.assertEqual([p.name for p in (self.trabalho / ".bep-perfil").iterdir()], ["perfil.json"])
        # e, se voltar de novo na conversa seguinte, não vale: é de antes do aceite vigente
        self.de_volta(copia)
        ler_ = self.op("ler", em=tp.dia(3))
        self.assertIsNone(ler_["proficiencia"])
        self.assertIsNone(ler_["subida_a_lembrar"])
        self.assertEqual(ler_["aceite_em"], tp.dia(2))
        self.assertEqual(self.op("julgadas", "--projeto", nome, em=tp.dia(3))["conversas"], [])

    def test_o_pratica_tira_do_arquivo_o_que_e_de_antes(self):
        nome, copia = self.antes_da_retirada()
        self.op("aceite", "--resposta", "retirado", em=tp.dia(1))
        self.op("aceite", "--resposta", "sim", "--versao-texto", "aviso-2", em=tp.dia(2))
        self.de_volta(copia)
        nova = tp.linha_pratica(nome, "sessao-nova", tp.dia(3), "pessoa-confere-antes-de-usar", "verificar", "true")
        entrada = self.trabalho / "entrada.jsonl"
        entrada.write_bytes((json.dumps(nova) + "\n").encode())
        self.assertEqual(self.op("pratica", "--projeto", nome, "--entrada", str(entrada), em=tp.dia(3))["linhas"], 1)
        linhas = (self.trabalho / ".bep-perfil" / "pratica.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual([json.loads(l)["conversa"] for l in linhas], ["sessao-nova"])

    def test_a_linha_da_retirada_e_o_aviso_dizem_a_verdade(self):
        s2 = TRILHA.split("**A retirada.**", 1)[1].split("\n", 1)[0]
        for trecho in ("nos projetos, ficam os arquivos sobre ela (em cada projeto, `.bep/pessoa/`, "
                       "`.bep/aprendizado.md`, `.bep/atos.md` e `.bep/nivel`), que ela pode apagar à mão",
                       "**Com a ponte,** envie a `.bep-perfil/` (vai só a marca)",
                       "os nomes do `apagados` da saída (as contestações antigas, em `contestacoes/`, ficam lá "
                       "também depois de um aceite novo, porque nada as regrava)",
                       "Com a ponte, nunca diga que está tudo apagado."):
            self.assertIn(trecho, s2)
        self.assertNotIn("diga em uma linha que está feito", TRILHA)
        self.assertIn("A versão do texto é `aviso-3`", TRILHA)  # T1 a T3 da 0.12.3
        self.assertNotIn("aviso-1", TRILHA)
        self.assertIn("deixe de fora dele a pasta `.bep-perfil/` e as pastas `.bep/` dos projetos (quando grava direto "
                      "nesta pasta e vê o repositório, o BEP faz isso ou te avisa como fazer)", TRILHA)
        self.assertNotIn("o BEP deixa estes arquivos de fora", TRILHA)


class Plugin2e3RevisaoDaPratica(tp.ComPasta):
    def test_o_retomar_diz_onde_estao_as_ferramentas_do_passo_7(self):
        for linha in ("O juiz de pessoas está em `${CLAUDE_PLUGIN_ROOT}/ferramentas/juiz_pessoas.py`: é o "
                      "`<juiz de pessoas>` da seção 14.",
                      "O conversor está em `${CLAUDE_PLUGIN_ROOT}/ferramentas/conversor.py`: é o `<conversor>` da "
                      "seção 14.",
                      "O juiz de conduta está em `${CLAUDE_PLUGIN_ROOT}/ferramentas/juiz.py`: é o `<juiz>` da seção "
                      "14."):
            self.assertIn(linha, RETOMAR)

    def test_a_revisao_adiada_exige_a_marca(self):
        passo = RETOMAR[RETOMAR.index("7. **O que ficou na fila:**"):].split("\n", 1)[0]
        self.assertIn("Num projeto `concluido` com a marca `.bep/pratica-pendente` em `pendente`", passo)
        self.assertIn("sem a marca, não há revisão da prática nesta vez, nem num projeto `concluido`", passo)
        self.assertIn("Antes de abrir o primeiro juiz, grave `feita` na marca", passo)
        s7 = CONDUCAO[CONDUCAO.index("7. **A revisão da prática da pessoa**"):].split("\n", 1)[0]
        self.assertIn("grave `pendente` em `<pasta do projeto>/.bep/pratica-pendente`", s7)
        # no modo andamento, nenhum juiz
        self.assertIn("sem a revisão da prática do passo 7: no modo andamento, nenhum juiz;", RETOMAR)

    def test_o_preparar_corta_pelo_aceite(self):
        s72 = CONDUCAO[CONDUCAO.index("   2. **O preparar.**"):].split("\n", 1)[0]
        self.assertIn("--desde \"<aceite_em>\"`, com o `aceite_em` do `ler` do passo 4a. Com `ANTES_DO_ACEITE`", s72)
        # ressalva 1 da aa ao 371174f: sem DOSSIE por ANTES_DO_ACEITE, a conversa se pula (não vai ao 7.4)
        self.assertIn("pule essa conversa, sem linha nenhuma, e nada de 7.3 nem de 7.4 para ela.", s72)
        self.assertIn("Sem nenhuma linha `DOSSIE` e sem `ANTES_DO_ACEITE`, vá ao 7.4 com essa `<P>`.", s72)
        nome = self.projeto("corte-ef56", 2, [])
        P = self.trabalho / nome / ".bep" / "pessoa" / "sessao-x"

        def preparar(desde: str) -> list[str]:
            saida = io.StringIO()
            with contextlib.redirect_stdout(saida):
                self.assertEqual(jp.main(["preparar", "--projeto", str(self.trabalho / nome), "--conversa",
                                          str(FIXTURES / "conversa1-projeto.jsonl"), "--pasta", str(P),
                                          "--juizes", "1", "--desde", desde]), 0)
            return saida.getvalue().splitlines()

        # a conversa da fixture termina em 2026-10-05T14:10:00Z: o aceite depois dela corta
        self.assertEqual(preparar("2026-10-06T00:00:00Z"), ["ANTES_DO_ACEITE"])
        self.assertFalse(P.exists())
        # o aceite dado no meio dela (começou antes do sim) não corta
        self.assertEqual(preparar("2026-10-05T13:30:00Z"), [f"DOSSIE: {jp.TODAS}/dossie.json"])

    def test_depois_do_aceite_sem_hora_nao_julga(self):
        self.assertFalse(jp.depois_do_aceite([{"chave": {"janela": {"inicio": None, "fim": None}}}],
                                             "2026-10-01T00:00:00Z"))
        self.assertFalse(jp.depois_do_aceite([{"chave": {"janela": {"fim": "2026-10-05T14:10:00Z"}}}], "lixo"))


class Plugin4NivelAntigo(unittest.TestCase):
    def test_o_mover_nivel_vem_antes_do_gravar_da_fila(self):
        i5a = RETOMAR.index("5a. **A linha `nivel` antiga**")
        self.assertLess(RETOMAR.index("5. **Trazer o que mudou**"), i5a)
        self.assertLess(i5a, RETOMAR.index("7. **O que ficou na fila:**"))
        passo = RETOMAR[i5a:].split("\n", 1)[0]
        self.assertIn("Vale em todo modo desta skill (a retomada, o painel e o encerrar)", passo)
        self.assertIn("antes da seção 2 (o `mover-nivel` já rodou no passo 5a): o `ler`;", RETOMAR)
        self.assertIn("com o `mover-nivel` do 5a, o `config` e o `gravar` da fila", RETOMAR)
        self.assertIn("já rodou no passo 5a dele", TRILHA)

    def test_o_painel_conhece_encerrado(self):
        a = ler(PLUGIN / "ferramentas" / "andamento.py")
        self.assertIn('"bloqueado", "concluido", "encerrado") else None,', a)
        esquema = json.loads(ler(PLUGIN / "skills" / "retomar" / "assets" / "andamento.schema.json"))
        self.assertIn("encerrado", json.dumps(esquema))
        modelo = ler(PLUGIN / "skills" / "retomar" / "assets" / "andamento.html")
        self.assertIn('encerrado:"Encerrado"', modelo)
        self.assertIn('encerrado:"Closed"', modelo)


class Plugin5PraticaRepetivel(unittest.TestCase):
    def test_a_linha_leva_o_nome_mesmo_com_a_pasta(self):
        fonte = ler(RAIZ / "plataforma" / "pessoas" / "juiz_pessoas.py")
        self.assertIn("projeto = Path(a.projeto).name if a.projeto else a.projeto", fonte)

    def test_julgada_e_so_a_saida_do_julgadas(self):
        s72 = CONDUCAO[CONDUCAO.index("   2. **O preparar.**"):].split("\n", 1)[0]
        self.assertIn("julgada é só a que está na saída", s72)
        self.assertIn("Uma `<P>` fora dela que já tem `pratica.jsonl` não se julga de novo: rode só o `pratica` dela",
                      s72)
        self.assertNotIn("ou a que tem `<P>/pratica.jsonl`", CONDUCAO)
        self.assertIn("com `pratica.jsonl` (o `pratica` não terminou da outra vez), rode só esse `pratica`;", TRILHA)


class Plugin6e7Textos(unittest.TestCase):
    def test_o_leia_me_cita_o_perfil_e_o_gitignore(self):
        leia = ler(RAIZ / "ferramentas" / "leia-me-fatia-15.md")
        self.assertIn("com o seu aceite, a pasta `.bep-perfil/` do perfil de aprendizado, na pasta de trabalho", leia)
        self.assertIn("um `.gitignore` que deixa o perfil de fora", leia)

    def test_o_6_4_diz_qual_pedido_repetir(self):
        self.assertIn("chame o `bep:juiz` de novo, com o pedido da leitura em curso (o da primeira leitura ou, depois "
                      "do `SEGUNDA:`, o da segunda leitura)", CONDUCAO)


class Dados6Guia(unittest.TestCase):
    def test_as_pecas_e_o_custo(self):
        guia = ler(RAIZ / "instalacao" / "GUIA.md")
        self.assertIn("**As 13 peças no schema**", guia)
        self.assertIn("para cada uma das 13 peças:", guia)
        self.assertIn("além das 13 peças", guia)
        self.assertIsNone(re.search(r"\b1[01] peças\b|\bdos 11\b", guia))
        for peca in ("`projeto_custo`", "`projeto_custo_revisoes`"):
            self.assertIn(f"| {peca} |", guia)
        bloco = guia.split("### 11.5.1 O custo e o funil (o mesmo job)", 1)[1].split("### 11.6", 1)[0]
        for trecho in ("`monitoramento`", "`monitoramento_segredos`", "`VARIAVEL=chave`", "`base/precos.json`",
                       "`dias_parado`", "`agentes_de_revisao`"):
            self.assertIn(trecho, bloco)
        self.assertIn("**Implante o job das tabelas antes de distribuir o plugin (0.12).**", guia)
        yml = ler(RAIZ / "instalacao" / "tabela-conduta" / "databricks.yml")
        self.assertIn("13 peças deste job", yml)
        semantica = json.loads(ler(RAIZ / "plataforma" / "tabelas" / "semantica.json"))
        self.assertEqual(len(semantica["pecas"]), 13)


if __name__ == "__main__":
    unittest.main()

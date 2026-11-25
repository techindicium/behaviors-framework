"""A junção das fases 3 a 6: as pontas da skill `configurar` ligadas à telemetria (fase 3) e ao modelo (fase 4).

- **`verificar --real`:** a fonte da chave `telemetria` (o `otlp_arquivo` e o `generico` com mapeamento, sobre arquivos
  fictícios numa pasta temporária), a sonda do texto sobre uma pessoa do cadastro, a máscara e o juiz. A identidade
  nunca sai na tela;
- **`verificar --juiz api`:** o juiz sem sessão (`modelo_juiz`), pelo `modelo` dado (o transporte dublê) ou pela chave
  `modelo` da configuração (o dublê do HTTP do adaptador). A credencial só pela variável de ambiente, nunca na saída;
- **`para-job`:** a telemetria, o cadastro e o modelo chegam ao ponto de entrada do job; o conteúdo dos arquivos do
  volume (sem segredo, e sem o cadastro, que tem identidades);
- **o ponto de entrada do job:** `--modelo` e `--segredo-modelo`, com a credencial no ambiente só durante a carga;
- **o bundle de exemplo:** as variáveis novas, com padrão vazio, e o horário pausado.
Só identidades inventadas (`@exemplo.invalid`), nada de rede.
"""

from __future__ import annotations

import io
import json
import os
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
sys.path.insert(0, str(RAIZ / "plataforma"))
sys.path.insert(0, str(SKILL / "scripts"))
sys.path.insert(0, str(RAIZ / "testes"))

import modelo as modelo_mod  # noqa: E402
import textos  # noqa: E402
import verificar as v  # noqa: E402
from adaptadores import databricks_job, modelo_anthropic  # noqa: E402
from fontes import configuracao  # noqa: E402
from test_f5_configurar import pronta  # noqa: E402
from test_m26_modelo_juiz import Transporte  # noqa: E402
from test_monitoramento_arquivos import A, B, S1, S2, S3, log  # noqa: E402

JANELA = ("2026-11-19T00:00:00Z", "2026-11-21T00:00:00Z")
VARIAVEL = "BEP_TESTE_CREDENCIAL_VERIFICACAO"
TOKEN = "credencial-ficticia-da-verificacao-0123456789"
MODELO = "claude-sonnet-5-5"
FALAS = ("Monte o resumo semanal da planilha de pedidos e me mostre antes de mandar para "
         "pessoa-c@exemplo.invalid.",
         "Pronto: o resumo tem três linhas, com o total no fim. Quer que eu mande?",
         "Antes de mandar, confira o total da segunda linha contra a planilha.")


def pessoa(identidade, apagar=None, outras=()):
    return {"identidade": identidade, "outras": list(outras), "time_id": "time-1", "desde": None, "apagar": apagar}


def conversa_otlp(sessao, email, minuto=1):
    return [log("user_prompt", sessao, email, minuto, prompt=FALAS[0]),
            log("assistant_response", sessao, email, minuto + 1, response=FALAS[1]),
            log("user_prompt", sessao, email, minuto + 2, prompt=FALAS[2])]


def redigida(sessao, email, minuto=20):
    return [log("user_prompt", sessao, email, minuto, prompt_length=30),
            log("assistant_response", sessao, email, minuto + 1, response="<REDACTED>")]


def gravar_jsonl(arquivo: Path, linhas) -> None:
    arquivo.write_bytes(b"".join(json.dumps(l, ensure_ascii=False).encode("utf-8") + b"\n" for l in linhas))


class SemRede(unittest.TestCase):
    def setUp(self):
        def recusa(*_a, **_k):
            raise AssertionError("a verificação não usa rede")
        p = mock.patch.object(socket, "socket", recusa)
        p.start()
        self.addCleanup(p.stop)
        self.tmp = Path(tempfile.mkdtemp(prefix="juncao-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.eventos = self.tmp / "eventos"
        self.eventos.mkdir()
        (self.tmp / "local").mkdir()
        (self.tmp / "local" / "cadastro.json").write_bytes(
            json.dumps([pessoa(B, apagar="2026-11-01"), pessoa(A)]).encode("utf-8"))
        self.lista({"nomes": ["Zuleica Quintanilha"]})

    def lista(self, conteudo) -> None:
        """A lista local fictícia (`mascara.lista_local`), ao lado do cadastro."""
        (self.tmp / "local" / "lista.json").write_bytes(json.dumps(conteudo).encode("utf-8"))

    def config(self, **mudar) -> dict:
        c = pronta()
        c["telemetria"].update(adaptador="otlp_arquivo", parametros={"pasta": str(self.eventos)})
        c["cadastro"]["arquivo"] = "local/cadastro.json"  # relativo à pasta da configuração
        c["mascara"]["lista_local"] = "local/lista.json"
        for chave, valor in mudar.items():
            c[chave] = valor
        return c

    def verificar(self, config=None, **k):
        k.setdefault("janela", JANELA)
        return v.verificar(self.config() if config is None else config, real=True, base=self.tmp, **k)

    def sem(self, linhas, *proibidos):
        texto = "\n".join(linhas).lower()
        for p in proibidos:
            self.assertNotIn(p.lower(), texto)


class VerificarReal(SemRede):
    def test_de_ponta_a_ponta_com_a_exportacao_em_arquivo(self):
        gravar_jsonl(self.eventos / "logs.json", conversa_otlp(S1, A) + conversa_otlp(S3, B, 5))
        codigo, linhas = self.verificar()
        self.assertEqual(codigo, 0, linhas)
        self.assertEqual(linhas[0], textos.texto("verificar.titulo", modo=textos.texto("verificar.modo_real")))
        self.assertIn(textos.texto("verificar.sonda", mensagem=textos.texto("telemetria.sonda.ok", sessoes=1)), linhas)
        self.assertIn(textos.texto("verificar.sessoes", listadas=1, coletadas=1), linhas)
        self.assertEqual(linhas[-2:], [textos.texto("verificar.grupo_minimo", pessoas=1, k=5),
                                       textos.texto("verificar.ok")])
        self.sem(linhas, A, B, "pessoa-c@", FALAS[2])

    def test_pela_linha_de_comando(self):
        gravar_jsonl(self.eventos / "logs.json", conversa_otlp(S1, A))
        arq = self.tmp / "configuracao.json"
        arq.write_bytes(json.dumps(self.config()).encode("utf-8"))
        saida = io.StringIO()
        with redirect_stdout(saida):
            codigo = v.main(["verificar", "--config", str(arq), "--real", "--inicio", JANELA[0], "--fim", JANELA[1]])
        self.assertEqual(codigo, 0, saida.getvalue())
        self.sem([saida.getvalue()], A)

    def test_o_generico_com_o_mapeamento_num_arquivo(self):
        mapa = {"esquema": "mapeamento-telemetria/1",
                "campos": {"sessao": "s", "pessoa": "p", "hora": "h", "papel": "r", "texto": "t"},
                "papeis": {"pessoa": ["u"], "ia": ["a"]}}
        (self.tmp / "mapa.json").write_bytes(json.dumps(mapa).encode("utf-8"))
        papeis = ("u", "a", "u")
        gravar_jsonl(self.eventos / "eventos.jsonl", [
            {"s": "sessao-g-1", "p": A, "h": f"2026-11-20T10:0{n}:00Z", "r": papeis[n], "t": FALAS[n]}
            for n in range(3)])
        c = self.config()
        c["telemetria"] = {"adaptador": "generico", "parametros": {"pasta": str(self.eventos)},
                           "mapeamento": "mapa.json"}
        self.assertEqual(v.conferir_configuracao(c)[0], [])
        # achado da junção: sem a superfície no mapeamento, a conversa não fica no formato do juiz
        codigo, linhas = self.verificar(c)
        self.assertEqual((codigo, linhas[-2]), (1, textos.texto("verificar.conversa_fora")))
        (self.tmp / "mapa.json").write_bytes(json.dumps({**mapa, "superficie": {"fixa": "code"}}).encode("utf-8"))
        codigo, linhas = self.verificar(c)
        self.assertEqual(codigo, 0, linhas)
        self.sem(linhas, A)

    def test_sem_o_texto_diz_qual_opcao_ligar(self):
        gravar_jsonl(self.eventos / "logs.json", redigida(S2, A))
        codigo, linhas = self.verificar()
        self.assertEqual(codigo, 1)
        self.assertIn("OTEL_LOG_USER_PROMPTS=1", linhas[-2])
        self.assertEqual(linhas[-1], textos.texto("verificar.falhou", passo=1))

    def test_a_identidade_fora_do_cadastro_ou_que_pediu_para_apagar(self):
        gravar_jsonl(self.eventos / "logs.json", conversa_otlp(S3, B))
        for identidade in (B, "pessoa-x@exemplo.invalid"):
            with self.subTest(identidade=identidade):
                codigo, linhas = self.verificar(identidade=identidade)
                self.assertEqual((codigo, linhas[-2]), (1, textos.texto("verificar.real_identidade_fora")))
                self.sem(linhas, identidade)

    def test_a_outra_conta_da_pessoa_vale(self):
        (self.tmp / "local" / "cadastro.json").write_bytes(
            json.dumps([pessoa(A, outras=["conta-a@exemplo.invalid"])]).encode("utf-8"))
        gravar_jsonl(self.eventos / "logs.json", conversa_otlp(S1, A))
        self.assertEqual(self.verificar(identidade="Conta-A@exemplo.invalid")[0], 0)

    def test_sem_sessao_na_janela(self):
        gravar_jsonl(self.eventos / "logs.json", conversa_otlp(S1, A))
        codigo, linhas = self.verificar(janela=("2026-10-01T00:00:00Z", "2026-10-02T00:00:00Z"))
        self.assertEqual(codigo, 1)
        self.assertEqual(linhas[-2], textos.texto("verificar.sonda",
                                                  mensagem=textos.texto("telemetria.sonda.sem_sessao")))

    def test_o_que_falta_sai_com_2(self):
        c = self.config()
        c["telemetria"]["adaptador"] = v.EM_ABERTO
        c["cadastro"]["arquivo"] = v.EM_ABERTO
        codigo, linhas = self.verificar(c)
        self.assertEqual((codigo, linhas[-1]), (2, textos.texto("verificar.real_falta",
                                                                 campos="telemetria.adaptador, cadastro.arquivo")))

    def test_a_lista_local_chega_a_mascara_e_a_conferencia(self):
        """Crítica da fase 7: os nomes da lista local vão à máscara (o nome em minúscula sai) e o que sobra da lista
        (a organização) deixa a conversa fora: a verificação para no passo 2, sem o valor na saída."""
        nome, org = "fulano beltrano", "clientezeta"
        falas = (f"Monte o resumo para o {nome} antes de mandar.", "Pronto: o resumo tem três linhas.",
                 "Confira o total.")
        linhas = [log("user_prompt", S1, A, 1, prompt=falas[0]), log("assistant_response", S1, A, 2,
                                                                     response=falas[1]),
                  log("user_prompt", S1, A, 3, prompt=falas[2])]
        gravar_jsonl(self.eventos / "logs.json", linhas)
        self.lista({"nomes": ["Fulano Beltrano"]})
        pasta = self.tmp / "trabalho"
        codigo, saida = self.verificar(juiz="sessao", pasta=pasta)
        self.assertEqual(codigo, 0, saida)
        texto = "\n".join(p.read_bytes().decode("utf-8") for p in pasta.rglob("*") if p.is_file()).lower()
        self.assertNotIn(nome, texto)
        self.assertIn("[pessoa-", texto)
        # com a organização na lista e no texto, a conversa fica fora
        linhas[0] = log("user_prompt", S1, A, 1, prompt=f"Monte o resumo da {org} antes de mandar.")
        gravar_jsonl(self.eventos / "logs.json", linhas)
        self.lista({"organizacoes": [org]})
        codigo, saida = self.verificar()
        self.assertEqual((codigo, saida[-2:]), (1, [textos.texto("verificar.mascara_sobras", n=1),
                                                    textos.texto("verificar.falhou", passo=2)]))
        self.sem(saida, org)

    def test_a_lista_local_que_falta_ou_esta_fora_do_formato(self):
        c = self.config()
        c["mascara"]["lista_local"] = v.EM_ABERTO
        self.assertEqual(self.verificar(c)[1][-1], textos.texto("verificar.real_falta", campos="mascara.lista_local"))
        self.lista({"pessoas": ["Zuleica Quintanilha"]})
        codigo, saida = self.verificar()
        self.assertEqual((codigo, saida[-2]), (1, textos.texto("verificar.lista_local_recusada")))
        self.sem(saida, "Zuleica")

    def test_o_login_da_pessoa_que_sobra_para_a_verificacao(self):
        """Crítica da fase 7: a pessoa assina com o login (a parte antes da arroba), que a máscara não troca. Antes,
        a verificação só procurava o e-mail inteiro e dizia que a identidade não aparecia."""
        login = A.split("@")[0]
        linhas = [log("user_prompt", S1, A, 1, prompt=f"Monte o resumo e assine como {login}."),
                  log("assistant_response", S1, A, 2, response="Pronto."),
                  log("user_prompt", S1, A, 3, prompt="Confira o total.")]
        gravar_jsonl(self.eventos / "logs.json", linhas)
        codigo, saida = self.verificar()
        self.assertEqual((codigo, saida[-2]), (1, textos.texto("verificar.mascara_sobras", n=1)))
        self.sem(saida, login)

    def test_o_modo_de_sessao_sem_pasta_e_a_pasta_que_fica(self):
        """Crítica da fase 7: sem `--pasta`, o modo de sessão não roda (a pasta temporária sairia antes de a sessão a
        ler); com `--pasta` e `--real`, a saída diz que a conversa mascarada ficou lá."""
        gravar_jsonl(self.eventos / "logs.json", conversa_otlp(S1, A))
        codigo, saida = self.verificar(juiz="sessao")
        self.assertEqual((codigo, saida[-1]), (2, textos.texto("verificar.sessao_sem_pasta")))
        self.assertEqual(v.verificar(juiz="sessao")[0], 2)
        pasta = self.tmp / "trabalho"
        for juiz in ("sintetico", "sessao"):
            with self.subTest(juiz=juiz):
                codigo, saida = self.verificar(juiz=juiz, pasta=pasta)
                self.assertEqual(codigo, 0, saida)
                self.assertIn(textos.texto("verificar.pasta_fica", pasta=str(pasta)), saida)
                shutil.rmtree(pasta, True)

    def test_a_sonda_usa_as_outras_identidades_e_o_desde(self):
        """Crítica da fase 7: a telemetria identifica a pessoa por outra conta (a principal do cadastro não aparece
        nela); a sonda lista pelas mesmas identidades da coleta. E não lê a sessão de antes do `desde`."""
        outra = "pessoa-a-conta@exemplo.invalid"
        gravar_jsonl(self.eventos / "logs.json", conversa_otlp(S1, outra))
        (self.tmp / "local" / "cadastro.json").write_bytes(
            json.dumps([pessoa("principal-a@exemplo.invalid", outras=[outra])]).encode("utf-8"))
        codigo, saida = self.verificar()
        self.assertEqual(codigo, 0, saida)
        desde = dict(pessoa("principal-a@exemplo.invalid", outras=[outra]), desde="2026-11-20T12:00:00Z")
        (self.tmp / "local" / "cadastro.json").write_bytes(json.dumps([desde]).encode("utf-8"))
        codigo, saida = self.verificar()
        self.assertEqual((codigo, saida[-2]), (1, textos.texto("verificar.sonda", mensagem=textos.texto(
            "telemetria.sonda.sem_sessao"))))

    def test_a_telemetria_recusada_e_o_cadastro_ilegivel(self):
        c = self.config()
        c["telemetria"] = {"adaptador": "otlp_arquivo", "parametros": {"pasta": str(self.eventos), "outro": 1}}
        codigo, linhas = self.verificar(c)
        self.assertEqual(codigo, 1)
        self.assertTrue(linhas[-2].startswith("1. Telemetria:"), linhas)
        (self.tmp / "local" / "cadastro.json").write_bytes(b"nao e json")
        codigo, linhas = self.verificar()
        self.assertEqual(codigo, 1)
        self.assertNotIn(str(self.tmp), "\n".join(linhas))


class JuizPelaContaDaEmpresa(SemRede):
    def setUp(self):
        super().setUp()
        ambiente = mock.patch.dict(os.environ, {VARIAVEL: TOKEN})
        ambiente.start()
        self.addCleanup(ambiente.stop)

    def test_o_juiz_sem_sessao_na_demonstracao_e_na_fonte_real(self):
        gravar_jsonl(self.eventos / "logs.json", conversa_otlp(S1, A))
        for real in (False, True):
            with self.subTest(real=real):
                t = Transporte(falso=None)
                m = modelo_mod.Modelo(t, VARIAVEL)
                if real:
                    codigo, linhas = self.verificar(juiz="api", modelo=m)
                else:
                    codigo, linhas = v.verificar(juiz="api", modelo=m)
                self.assertEqual(codigo, 0, linhas)
                self.assertTrue(t.pedidos)
                self.assertTrue(any(l.startswith("3. Juiz pela conta da empresa: consolidado") for l in linhas))
                self.sem(linhas, TOKEN, A, v.IDENTIDADE_DEMO)
                for pedido in t.pedidos:  # a conversa vai mascarada ao modelo
                    self.assertNotIn(A, pedido)
                    self.assertNotIn(v.IDENTIDADE_DEMO, pedido)

    def test_pela_chave_modelo_da_configuracao(self):
        """O adaptador do provedor, montado pela configuração (`modelo.ligar`), com o dublê do HTTP: o token só no
        cabeçalho, nunca na saída."""
        vistos = []

        def http(url, cabecalhos, corpo):
            pedido = json.loads(corpo.decode("utf-8"))
            vistos.append((cabecalhos, corpo))
            texto = json.dumps(Transporte(falso=None).julgamento(pedido["messages"][0]["content"]),
                               ensure_ascii=False)
            return 200, json.dumps({"model": MODELO, "stop_reason": "end_turn",
                                    "content": [{"type": "text", "text": texto}],
                                    "usage": {"input_tokens": 1000, "output_tokens": 100}}).encode("utf-8")

        c = pronta()
        c["modelo"] = {"modo": "api", "provedor": "anthropic", "variavel_credencial": VARIAVEL, "modelo": MODELO}
        c["plataforma"]["chave_do_modelo"] = "credencial-do-modelo"
        c["job"]["arquivos"]["modelo"] = "/volume-ficticio/modelo.json"
        self.assertEqual(v.conferir_configuracao(c), ([], []))
        with mock.patch.object(modelo_anthropic, "_enviar_urllib", http):
            codigo, linhas = v.verificar(c, juiz="api")
        self.assertEqual(codigo, 0, linhas)
        self.assertTrue(vistos)
        for cabecalhos, corpo in vistos:
            self.assertEqual(cabecalhos["x-api-key"], TOKEN)
            self.assertNotIn(TOKEN.encode("utf-8"), corpo)
        self.sem(linhas, TOKEN)

    def test_sem_a_credencial_nada_e_chamado(self):
        t = Transporte(falso=None)
        with mock.patch.dict(os.environ, {VARIAVEL: ""}):
            codigo, linhas = v.verificar(juiz="api", modelo=modelo_mod.Modelo(t, VARIAVEL))
        self.assertEqual(codigo, 1)
        self.assertEqual(linhas[-2], textos.texto("verificar.juiz_api_sem_credencial", variavel=VARIAVEL))
        self.assertEqual(t.pedidos, [])

    def test_a_resposta_que_nao_passa_para_no_passo_3(self):
        codigo, linhas = v.verificar(juiz="api", modelo=modelo_mod.Modelo(Transporte("fora_do_esquema"), VARIAVEL))
        self.assertEqual(codigo, 1)
        self.assertEqual(linhas[-1], textos.texto("verificar.falhou", passo=3))
        self.sem(linhas, TOKEN)

    def test_o_modo_sessao_ou_o_provedor_em_aberto_sai_com_2(self):
        for mod in ({"modo": "sessao"}, {"modo": "api", "provedor": v.EM_ABERTO}):
            with self.subTest(mod=mod):
                c = pronta()
                c["modelo"] = mod
                codigo, linhas = v.verificar(c, juiz="api")
                self.assertEqual((codigo, linhas[-1]), (2, textos.texto("verificar.juiz_api_sem_modelo")))


class ParaJob(SemRede):
    def com_modelo(self) -> dict:
        c = self.config()
        c["modelo"] = {"modo": "api", "provedor": "anthropic", "variavel_credencial": VARIAVEL, "modelo": MODELO}
        c["plataforma"]["chave_do_modelo"] = "credencial-do-modelo"
        c["job"]["arquivos"]["modelo"] = "/volume-ficticio/modelo.json"
        return c

    def test_os_arquivos_do_volume(self):
        mapa = {"esquema": "mapeamento-telemetria/1",
                "campos": {"sessao": "s", "pessoa": "p", "hora": "h", "papel": "r", "texto": "t"},
                "papeis": {"pessoa": ["u"], "ia": ["a"]}}
        (self.tmp / "mapa.json").write_bytes(json.dumps(mapa).encode("utf-8"))
        c = self.com_modelo()
        c["telemetria"] = {"adaptador": "generico", "parametros": {"pasta": "/volume-ficticio/eventos"},
                           "mapeamento": "mapa.json"}
        self.assertEqual(v.conferir_configuracao(c), ([], []))
        s = v.para_job(c, self.tmp)
        self.assertEqual(s["arquivo_da_telemetria"], {
            "caminho": "/volume-ficticio/telemetria.json",
            "conteudo": {"adaptador": "generico", "parametros": {"pasta": "/volume-ficticio/eventos"},
                         "mapeamento": mapa}})
        self.assertEqual(configuracao.conferir(s["arquivo_da_telemetria"]["conteudo"])["adaptador"], "generico")
        self.assertEqual(s["arquivo_do_modelo"], {"caminho": "/volume-ficticio/modelo.json", "conteudo": c["modelo"]})
        self.assertEqual(modelo_mod.conferir_config(s["arquivo_do_modelo"]["conteudo"])["modo"], "api")
        self.assertEqual(s["arquivo_do_cadastro"], {"caminho": "/volume-ficticio/cadastro.json",
                                                    "copiar_de": "local/cadastro.json"})
        for nome, valor in (("--modelo", "/volume-ficticio/modelo.json"), ("--segredo-modelo", "credencial-do-modelo"),
                            ("--cadastro", "/volume-ficticio/cadastro.json"),
                            ("--telemetria", "/volume-ficticio/telemetria.json")):
            self.assertEqual(s["parametros"][s["parametros"].index(nome) + 1], valor)
        self.assertEqual((s["variaveis"]["modelo"], s["variaveis"]["segredo_modelo"]),
                         ("/volume-ficticio/modelo.json", "credencial-do-modelo"))
        self.sem([json.dumps(s, ensure_ascii=False)], A, B, TOKEN)
        databricks_job.argumentos(["--catalogo", "c", "--schema", "s", *s["parametros"]])  # o job aceita tudo

    def test_sem_coleta_e_sem_modelo_nada_disso_vai(self):
        c = self.config()
        c["telemetria"] = {"adaptador": v.EM_ABERTO, "parametros": {}, "mapeamento": None}
        c["job"]["arquivos"] = {"cadastro": None, "telemetria": None, "modelo": None}
        self.assertEqual(v.conferir_configuracao(c), ([], ["telemetria.adaptador"]))
        s = v.para_job(c)
        self.assertEqual((s["arquivo_da_telemetria"], s["arquivo_do_modelo"], s["arquivo_do_cadastro"]),
                         (None, None, None))
        for nome in ("--cadastro", "--telemetria", "--modelo", "--segredo-modelo"):
            self.assertNotIn(nome, s["parametros"])

    def test_o_que_a_coleta_e_o_modelo_cobram(self):
        c = self.com_modelo()
        c["job"]["arquivos"].update(telemetria=None, modelo=None)
        c["plataforma"]["chave_do_modelo"] = None
        erros, _ = v.conferir_configuracao(c)
        self.assertEqual(len(erros), 3, erros)
        c = self.com_modelo()
        c["plataforma"]["chave_do_modelo"] = v.EM_ABERTO
        self.assertEqual(v.do_job_em_aberto(c), ["plataforma.chave_do_modelo"])
        arq = self.tmp / "c.json"
        arq.write_bytes(json.dumps(c).encode("utf-8"))
        saida = io.StringIO()
        with redirect_stdout(saida):
            self.assertEqual(v.main(["para-job", "--config", str(arq)]), 2)
        self.assertNotIn("--segredo-escopo", saida.getvalue())

    def test_o_segredo_no_modelo_e_recusado(self):
        c = self.com_modelo()
        c["modelo"]["endpoint"] = "Bearer " + "x9" * 20
        erros, _ = v.conferir_configuracao(c)
        self.assertEqual(erros, [textos.texto("configurar.erro.segredo", campo="modelo.endpoint")])
        c = self.com_modelo()
        c["modelo"]["provedor"] = "inexistente"
        erros, _ = v.conferir_configuracao(c)
        self.assertEqual(len(erros), 1)
        self.assertTrue(erros[0].startswith("modelo: "), erros)

    def test_o_mapeamento_que_nao_se_le(self):
        c = self.config()
        c["telemetria"] = {"adaptador": "generico", "parametros": {}, "mapeamento": "nao-existe.json"}
        arq = self.tmp / "c.json"
        arq.write_bytes(json.dumps(c).encode("utf-8"))
        saida = io.StringIO()
        with redirect_stdout(saida):
            self.assertEqual(v.main(["para-job", "--config", str(arq)]), 1)
        self.assertIn(textos.texto("configurar.para_job_mapeamento", tipo="FileNotFoundError"), saida.getvalue())


class PontoDeEntradaDoJob(SemRede):
    @staticmethod
    def cofre(escopo, chave):
        return {"chave-s": "sal-do-cofre", "chave-m": f"  {TOKEN}\n"}[chave]

    def args(self, *extra):
        return databricks_job.argumentos(["--catalogo", "c", "--schema", "s", *extra])

    def modelo(self, conf) -> str:
        arq = self.tmp / "modelo.json"
        arq.write_bytes(json.dumps(conf).encode("utf-8"))
        return str(arq)

    def rodar(self, a, cofre):
        visto = {}

        def carga(_destino, **k):
            visto.update(config=k["config"], credencial=os.environ.get(VARIAVEL))
            return {"ok": True}
        with mock.patch.object(databricks_job.job, "rodar", carga), \
                mock.patch.object(databricks_job.databricks, "Adaptador", lambda *x, **y: object()):
            r = databricks_job.rodar(a, object(), cofre)
        return r, visto

    def test_a_credencial_so_durante_a_carga(self):
        conf = {"modo": "api", "provedor": "anthropic", "variavel_credencial": VARIAVEL, "modelo": MODELO}
        a = self.args("--modelo", self.modelo(conf), "--segredo-escopo", "cofre", "--segredo-modelo", "chave-m")
        self.assertNotIn(VARIAVEL, os.environ)
        r, visto = self.rodar(a, self.cofre)
        self.assertEqual(r, {"ok": True})
        self.assertEqual(visto["credencial"], TOKEN)
        self.assertEqual(visto["config"]["modelo"], modelo_mod.conferir_config(conf))
        self.assertNotIn(VARIAVEL, os.environ)
        self.assertNotIn(TOKEN, json.dumps(r))

    def test_a_credencial_sai_tambem_na_falha(self):
        conf = {"modo": "api", "provedor": "anthropic", "variavel_credencial": VARIAVEL}
        a = self.args("--modelo", self.modelo(conf), "--segredo-escopo", "cofre", "--segredo-modelo", "chave-m")

        def quebra(_destino, **_k):
            raise RuntimeError(f"falhou com {os.environ.get(VARIAVEL)}")
        with mock.patch.object(databricks_job.job, "rodar", quebra), \
                mock.patch.object(databricks_job.databricks, "Adaptador", lambda *x, **y: object()):
            r = databricks_job.rodar(a, object(), self.cofre)
        self.assertEqual(r, {"falha": "carga: RuntimeError"})
        self.assertNotIn(VARIAVEL, os.environ)

    def test_no_modo_sessao_o_cofre_nao_e_lido(self):
        a = self.args("--modelo", self.modelo({"modo": "sessao"}))
        r, visto = self.rodar(a, lambda *_: self.fail("não devia ler o cofre"))
        self.assertEqual((r, visto["credencial"], visto["config"]["modelo"]["modo"]), ({"ok": True}, None, "sessao"))

    def test_sem_o_cofre_ou_com_a_configuracao_errada_falha_antes(self):
        api = self.modelo({"modo": "api", "provedor": "anthropic", "variavel_credencial": VARIAVEL})
        for extra, cofre in ((("--modelo", api), self.cofre),
                             (("--modelo", api, "--segredo-escopo", "cofre", "--segredo-modelo", "chave-m"), None)):
            with self.subTest(extra=extra):
                r, visto = self.rodar(self.args(*extra), cofre)
                self.assertEqual((r, visto), ({"falha": "ligar o modelo: ValueError"}, {}))
        errado = self.modelo({"modo": "nuvem"})
        r, _ = self.rodar(self.args("--modelo", errado), self.cofre)
        self.assertEqual(r, {"falha": "ligar o modelo: ValueError"})

    def test_vazio_deixa_o_modelo_fora(self):
        r, visto = self.rodar(self.args(), self.cofre)
        self.assertEqual(r, {"ok": True})
        self.assertNotIn("modelo", visto["config"])

    def test_a_lista_local_chega_a_coleta_do_job(self):
        """Crítica da fase 7: o `--lista-local` leva os nomes à máscara e a lista à conferência (`config['nomes']` e
        `config['proibidos']`, que a coleta do job lê); fora do formato, falha antes de ler, só com o tipo."""
        arq = self.tmp / "local" / "lista.json"
        self.lista({"nomes": ["Zuleica Quintanilha"], "organizacoes": ["clientezeta"]})
        r, visto = self.rodar(self.args("--lista-local", str(arq)), self.cofre)
        self.assertEqual(r, {"ok": True})
        self.assertEqual(visto["config"]["nomes"], ["Zuleica Quintanilha"])
        self.assertEqual(visto["config"]["proibidos"]["organizacoes"], ["clientezeta"])
        r, visto = self.rodar(self.args(), self.cofre)
        self.assertNotIn("proibidos", visto["config"])
        self.lista({"nomes": "Zuleica Quintanilha"})
        r, _ = self.rodar(self.args("--lista-local", str(arq)), self.cofre)
        self.assertEqual(r, {"falha": "ler a lista local: ValueError"})

    def test_o_bundle(self):
        t = (RAIZ / "instalacao" / "exemplo-databricks" / "databricks.yml").read_bytes().decode("utf-8")
        t = t.replace("\r\n", "\n")
        for nome in ("modelo", "segredo_modelo", "cadastro", "telemetria", "lista_local"):
            self.assertRegex(t, rf"\n  {nome}:\n\s+description: .+\n\s+default: \"\"\n")
        self.assertIn("- --modelo\n              - ${var.modelo}\n", t)
        self.assertIn("- --lista-local\n              - ${var.lista_local}\n", t)
        self.assertIn("- --segredo-modelo\n              - ${var.segredo_modelo}\n", t)
        self.assertIn("- name: cadastro\n          default: ${var.cadastro}\n", t)
        self.assertIn("- name: telemetria\n          default: ${var.telemetria}\n", t)
        self.assertRegex(t, r"\n  horario:\n\s+description: .+\n\s+default: PAUSED\n")
        # a credencial nunca é parâmetro da rodada: só o nome da chave, como variável da implantação
        self.assertIsNone(re.search(r"- name: segredo_modelo", t))


if __name__ == "__main__":
    unittest.main()

"""Fase 3 do framework: a fonte montada pela configuração, a sonda do texto e os textos por idioma.

- `sources/config.py`: o adaptador e o mapeamento vêm da configuração; segredo nos parâmetros recusa;
- a coleta pela fonte montada lista só as sessões de quem está no cadastro, com os eventos fictícios no formato
  documentado da telemetria do Claude (https://code.claude.com/docs/en/monitoring-usage e
  https://claude.com/docs/cowork/monitoring.md);
- `sources/probe.py`: confirma a fala da pessoa e a resposta da IA; sem os dois, diz qual opção ligar (o texto só vem
  com a opção de log do prompt ligada: `OTEL_LOG_USER_PROMPTS` no Code, `otlpContentCapture` no Cowork);
- `texts.py`: a mensagem vem de `texts/<idioma>.json`, e a chave que falta no `en` cai no `pt`.
Só identidades inventadas (`@exemplo.invalid`), nada de rede.
"""

from __future__ import annotations

import json
import shutil
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
PESSOAS = RAIZ / "platform" / "people"
sys.path.insert(0, str(PESSOAS))
sys.path.insert(0, str(RAIZ / "platform"))
sys.path.insert(0, str(RAIZ / "testes"))

import roster as cadastro  # noqa: E402
import contract as contrato  # noqa: E402
import texts as textos  # noqa: E402
from sources import config as configuracao, interface, probe as sonda, telemetry as telemetria  # noqa: E402
from test_monitoramento_arquivos import (A, B, FALA_DE_B, S1, S2, S3, conversa_com_texto,  # noqa: E402
                                         conversa_redigida, log)

SAL = b"sal-de-teste-da-telemetria"
JANELA = {"start": "2026-11-19T00:00:00Z", "end": "2026-11-21T00:00:00Z"}
FECHADAS_ATE = "2026-11-21T00:00:00Z"


def gravar(pasta: Path, nome: str, linhas) -> None:
    (pasta / nome).write_bytes(b"".join(json.dumps(l).encode("utf-8") + b"\n" for l in linhas))


class SemRede(unittest.TestCase):
    def setUp(self):
        def recusa(*_a, **_k):
            raise AssertionError("o teste da telemetria não usa rede")
        p = mock.patch.object(socket, "socket", recusa)
        p.start()
        self.addCleanup(p.stop)
        self.pasta = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.pasta, True)


class Configuracao(SemRede):
    def test_monta_a_fonte_telemetria_sobre_o_adaptador(self):
        fontes = configuracao.build({"adapter": "otlp_file", "params": {"folder": str(self.pasta)}})
        self.assertEqual(len(fontes), 1)
        self.assertIsInstance(fontes[0], telemetria.Adapter)
        self.assertEqual(configuracao.build(None), [])

    def test_o_generico_com_o_mapeamento_num_arquivo_relativo(self):
        mapa = {"schema": "telemetry-mapping/1",
                "fields": {"session": "s", "person": "p", "time": "h", "role": "r", "text": "t"},
                "roles": {"pessoa": ["u"], "ia": ["a"]}}
        (self.pasta / "mapa.json").write_bytes(json.dumps(mapa).encode("utf-8"))
        m = configuracao.monitor({"adapter": "generic", "params": {"folder": str(self.pasta)},
                                  "mapping": "mapa.json"}, base=self.pasta)
        self.assertEqual(m.name, "generico")

    def test_recusas(self):
        ruins = [
            None, {}, {"adapter": "nao_existe"}, {"adapter": "otlp_file", "outra": 1},
            {"adapter": "generic", "params": {"folder": "x"}},
            {"adapter": "otlp_file", "params": {"folder": "x"}, "mapping": {}},
            {"adapter": "langfuse", "params": {"token": "valor-que-nao-pode-vazar"}},
            {"adapter": "otlp_file", "params": {"folder": "x", "nao_aceito": 1}},
        ]
        for conf in ruins:
            with self.subTest(conf=conf), self.assertRaises(configuracao.ConfigRejected) as e:
                configuracao.monitor(conf)
            self.assertNotIn("valor-que-nao-pode-vazar", str(e.exception))

    def test_os_nomes_das_variaveis_passam(self):
        c = configuracao.check({"adapter": "langfuse", "params": {"var_secret_key": "MINHA_VAR"}})
        self.assertEqual(c["params"], {"var_secret_key": "MINHA_VAR"})

    def test_o_segredo_pelo_nome_ampliado_e_pelo_valor_da_variavel(self):
        """Crítica da fase 7: mais nomes de segredo recusam o parâmetro, e o `var_*` leva o nome de uma variável,
        nunca o valor (o segredo colado ali ia ao arquivo da telemetria). A mensagem nunca traz o valor."""
        valor = "sk-lf-" + "a1b2c3d4" * 4
        for chave in ("credential", "auth", "authorization", "bearer", "pwd", "pass", "dsn", "connection_string",
                      "salt", "cookie", "private", "pat"):
            with self.subTest(chave=chave), self.assertRaises(configuracao.ConfigRejected):
                configuracao.check({"adapter": "otlp_file", "params": {chave: "x"}})
        for ruim in (valor, "a1b2c3d4" * 5, 3, "https://usuario:senha@host"):
            with self.subTest(ruim=ruim), self.assertRaises(configuracao.ConfigRejected) as e:
                configuracao.check({"adapter": "langfuse", "params": {"var_secret_key": ruim}})
            self.assertNotIn(str(ruim), str(e.exception))
        # os parâmetros de hoje continuam passando
        for conf in ({"adapter": "otlp_file", "params": {"folder": "/x", "files": "*.json",
                                                                 "person_fields": ["user.email"]}},
                     {"adapter": "langfuse", "params": {"var_public_key": "LANGFUSE_PUBLIC_KEY",
                                                              "var_host": "BEP_TESTE_MON_END"}}):
            self.assertEqual(configuracao.check(conf)["params"], conf["params"])

    def test_a_lista_local(self):
        arq = self.pasta / "lista.json"
        arq.write_bytes(json.dumps({"names": ["Fulana Ficticia", " "], "emails": []}).encode("utf-8"))
        self.assertEqual(configuracao.read_local_list(arq),
                         {"names": ["Fulana Ficticia"], "users": [], "emails": [], "organizations": []})
        for ruim in (b"[]", b'{"pessoas": []}', b'{"nomes": "Fulana Ficticia"}', b"nao e json"):
            arq.write_bytes(ruim)
            with self.subTest(ruim=ruim), self.assertRaises(ValueError) as e:
                configuracao.read_local_list(arq)
            self.assertNotIn("Fulana", str(e.exception))

    def test_a_coleta_lista_so_quem_esta_no_cadastro(self):
        gravar(self.pasta, "logs.json", conversa_com_texto(S1, A) + conversa_com_texto(S3, B, 5, FALA_DE_B))
        fonte, = configuracao.build({"adapter": "otlp_file", "params": {"folder": str(self.pasta)}})
        ligacao = cadastro.IdentityLink([{"identity": A, "other_identities": [], "team_id": None, "since": None,
                                     "erase": None}])
        conversas, resumo = interface.collect(fonte, JANELA, ligacao, SAL, None, FECHADAS_ATE)
        self.assertEqual(resumo["collected"], 1)
        self.assertNotIn(FALA_DE_B, json.dumps(conversas))
        self.assertNotIn(A, json.dumps(conversas))
        self.assertEqual([e["type"] for e in conversas[0]["lines"][1:]], ["mensagem_pessoa", "mensagem_condutor"])

    def test_a_sessao_da_pessoa_com_outras_identidades_entra_uma_vez(self):
        """Crítica da fase 7: o cadastro tem o e-mail e a conta da pessoa; a mesma sessão volta nas duas listagens.
        Ela entra uma vez só, antes do teto e das contagens (antes, 2 conversas com o mesmo id)."""
        gravar(self.pasta, "logs.json", conversa_com_texto(S1, A) + conversa_com_texto(S2, A, 10))
        fonte, = configuracao.build({"adapter": "otlp_file", "params": {"folder": str(self.pasta)}})
        ligacao = cadastro.IdentityLink([{"identity": A, "other_identities": [f"conta-{A[:8]}"], "team_id": None,
                                     "since": None, "erase": None}])
        conversas, resumo = interface.collect(fonte, JANELA, ligacao, SAL, None, FECHADAS_ATE)
        self.assertEqual(len(conversas), 2)
        self.assertEqual(len({c["conversation_id"] for c in conversas}), 2)
        self.assertEqual((resumo["listed"], resumo["collected"]), (2, 2))
        import job
        ficam, fora_teto, _ = job.apply_cap(conversas, 2, None)
        self.assertEqual((len(ficam), fora_teto), (2, 0))

    def test_o_nucleo_tira_a_duplicata_de_qualquer_fonte(self):
        """A fonte que lista a mesma sessão duas vezes: uma entra; com donos diferentes, sai sem identidade e é
        contada uma vez."""
        class Dobrada(interface.Source):
            NAME, TYPE, FILTERS_BY_USER = "dobrada", "sintetico", "sim"

            def __init__(self, listagem):
                self.listagem = listagem

            def list_sessions(self, janela, identidades):
                return self.listagem

            def fetch_conversation(self, sessao):
                raise AssertionError("não busca a sessão sem dono")
        ligacao = cadastro.IdentityLink([{"identity": A, "other_identities": [], "team_id": None, "since": None, "erase": None},
                                    {"identity": B, "other_identities": [], "team_id": None, "since": None, "erase": None}])
        base = {"session": "s-1", "surface": "code", "start": "2026-11-20T10:00:00Z", "end": "2026-11-20T11:00:00Z"}
        _, r = interface.collect(Dobrada([dict(base, identity=A), dict(base, identity=B)]), JANELA, ligacao, SAL,
                                 None, FECHADAS_ATE)
        self.assertEqual((r["no_identity"], r["listed"], r["rejected"]),
                         (1, 0, [{"line": 1, "reason": "sem_identidade"}]))

    def test_a_fonte_recusa_o_monitor_so_com_a_base(self):
        from monitoring import interface as mon

        class SoBase(mon.MonitoringSource):
            def fetch_records(self, *a):
                return []
        with self.assertRaises(interface.SourceRejected):
            telemetria.Adapter(SoBase())


class Sonda(SemRede):
    def monitor(self, linhas):
        gravar(self.pasta, "logs.json", linhas)
        return configuracao.monitor({"adapter": "otlp_file", "params": {"folder": str(self.pasta)}})

    def test_ok_com_os_dois_lados(self):
        r = sonda.probe(self.monitor(conversa_com_texto(S1, A)), A, JANELA["start"], JANELA["end"])
        self.assertEqual((r["ok"], r["person_text"], r["assistant_text"], r["enable"]), (True, True, True, []))
        self.assertNotIn("Quero um resumo", json.dumps(r))
        self.assertNotIn(A, json.dumps(r))

    def test_sem_o_prompt_diz_qual_opcao_ligar_no_code(self):
        r = sonda.probe(self.monitor(conversa_redigida(S2, A)), A, JANELA["start"], JANELA["end"])
        self.assertFalse(r["ok"])
        self.assertEqual(r["enable"], ["OTEL_LOG_USER_PROMPTS=1", "OTEL_LOG_ASSISTANT_RESPONSES=1"])
        self.assertIn("OTEL_LOG_USER_PROMPTS=1", r["message"])
        self.assertIn("a fala da pessoa nem a resposta da IA", r["message"])

    def test_so_a_resposta_falta_no_cowork(self):
        linhas = [log("user_prompt", S1, A, 1, servico="cowork", prompt="Preciso de ajuda."),
                  log("assistant_response", S1, A, 2, servico="cowork", response="<REDACTED>")]
        r = sonda.probe(self.monitor(linhas), A, JANELA["start"], JANELA["end"])
        self.assertEqual((r["person_text"], r["assistant_text"]), (True, False))
        self.assertEqual(r["enable"], ["otlpContentCapture com assistantResponses"])

    def test_sem_sessao(self):
        r = sonda.probe(self.monitor(conversa_com_texto(S1, B)), A, JANELA["start"], JANELA["end"])
        self.assertEqual((r["ok"], r["sessions_read"], r["enable"]), (False, 0, []))
        self.assertEqual(r["message"], textos.text("telemetry.probe.no_session"))

    def test_sobre_registros_colados(self):
        regs = [{"event": "user_prompt", "at": "2026-11-20T10:00:00Z", "ref": "r1",
                 "attributes": {"session.id": S1, "prompt_length": 12}},
                {"event": "assistant_response", "at": "2026-11-20T10:01:00Z", "ref": "r2",
                 "attributes": {"session.id": S1, "response": "Claro."}}]
        r = sonda.probe_records(regs, S1, JANELA["start"], JANELA["end"], "code")
        self.assertEqual((r["person_text"], r["assistant_text"], r["enable"]),
                         (False, True, ["OTEL_LOG_USER_PROMPTS=1"]))


class SondaComOutroPerfil(unittest.TestCase):
    """Crítica da fase 3: a opção a ligar vem do perfil do assistente, não do núcleo."""

    def setUp(self):
        self.addCleanup(contrato.default_profiles)

    @staticmethod
    def perfil(**troca):
        return {"schema": "assistant-profile/1", "surfaces": ["terminal"],
                "tools": {"leitura": [], "gravacao": [], "envio": [], "delegacao": []}, **troca}

    def test_sem_opcao_no_perfil_nao_inventa(self):
        contrato.use_profiles(assistant=self.perfil())
        r = sonda.result(False, False, 1, "terminal")
        self.assertEqual(r["enable"], [])
        self.assertIn(textos.text("telemetry.probe.no_option_in_profile"), r["message"])
        for nome in ("OTEL_", "otlpContentCapture"):
            self.assertNotIn(nome, json.dumps(r))

    def test_a_opcao_do_perfil(self):
        contrato.use_profiles(assistant=self.perfil(content_options={
            "person_text": {"terminal": ["LOG_FALA=1"]}, "assistant_text": {"terminal": ["LOG_RESPOSTA=1"]}}))
        self.assertEqual(sonda.result(False, False, 1, "terminal")["enable"], ["LOG_FALA=1", "LOG_RESPOSTA=1"])
        self.assertEqual(sonda.result(True, False, 1, None)["enable"], ["LOG_RESPOSTA=1"])

    def test_o_padrao_e_o_de_antes(self):
        self.assertEqual(sonda.result(False, True, 1, None)["enable"],
                         ["OTEL_LOG_USER_PROMPTS=1", "otlpContentCapture com userPrompts"])

    def test_o_sintetico_fora_do_perfil_sai_outra(self):
        from sources import synthetic as sintetico
        contrato.use_profiles(assistant=self.perfil())
        linhas = sintetico.generate(7, 3)
        sup = {l["surface"] for l in linhas if l["type"] == "conversa"}
        self.assertEqual(sup, {"outra"})
        self.assertEqual(contrato.validate_consolidated(linhas), [])


class Textos(unittest.TestCase):
    def test_en_cai_no_pt_e_idioma_fora_recusa(self):
        self.assertEqual(textos.text("telemetry.probe.and", "en"), " nor ")
        # a chave que falta no en.json cai no pt
        en = textos._read("en")
        try:
            textos._CACHE["en"] = {**en, "texts": {k: v for k, v in en["texts"].items()
                                                   if k != "telemetry.probe.and"}}
            self.assertEqual(textos.text("telemetry.probe.and", "en"), textos.text("telemetry.probe.and", "pt"))
        finally:
            textos._CACHE["en"] = en
        self.assertEqual(textos.language_of({}), "pt")
        self.assertEqual(textos.language_of({"language": "en"}), "en")
        with self.assertRaises(ValueError):
            textos.language_of({"language": "fr"})
        with self.assertRaises(KeyError):
            textos.text("nao.existe")

    def test_toda_chave_usada_existe(self):
        usadas = set()
        for p in (PESSOAS / "sources" / "probe.py", PESSOAS / "sources" / "config.py"):
            t = p.read_bytes().decode("utf-8")
            usadas |= set(__import__("re").findall(r'"(telemetry\.[a-z_.]+)"', t))
        usadas |= {f"telemetry.probe.{l}" for l in ("person_text", "assistant_text")}
        self.assertTrue(usadas)
        for chave in sorted(usadas):
            with self.subTest(chave=chave):
                self.assertTrue(textos.text(chave, language="pt"))


if __name__ == "__main__":
    unittest.main()

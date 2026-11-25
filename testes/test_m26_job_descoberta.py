"""M26, junção da 3e: a descoberta (D108) ligada no `job.rodar`. No manual, cada carga avança a rodada aberta até
faltar resposta, e a sessão responde entre uma carga e outra; no automático, tudo numa carga, com o uso no custo
(etapa `descoberta`). A conversa já amostrada não volta; o apagar descarta a rodada aberta; a rodada parada além da
retenção sai. Só dados inventados (e-mails em `@exemplo.invalid`), sem rede e sem relógio."""

from __future__ import annotations

import json
import os
import shutil
import socket
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_m26_descoberta as td  # os dublês da descoberta (conversas, padrões e as respostas dos três agentes)
from test_m26_job import SAL, Cadastro, pessoa, sem_rede

import contrato  # noqa: E402  (o test_m26_job já pôs plataforma/pessoas no caminho)
import descoberta as d  # noqa: E402
import job  # noqa: E402
import modelo  # noqa: E402
from adaptadores import sqlite  # noqa: E402

EM = "2026-11-30"
AGORA = "2026-11-30T09:00:00Z"
DIA = "2026-11-29"
PESSOAS = [f"pessoa-desc-{i}@exemplo.invalid" for i in range(5)]


class Base(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.pasta, True)
        self.restrito = self.pasta / "restrito"
        p = mock.patch.object(socket, "socket", sem_rede)
        p.start()
        self.addCleanup(p.stop)
        self.pids = [contrato.pessoa_id(i, SAL) for i in PESSOAS]
        # quatro conversas que o hash sorteia (julgadas, com 4 falas) e uma que entra pelo sinal da máscara
        sorteadas = td.sementes(True, 4, "job")
        self.conversas = [self.guardar(s, self.pids[i], td.eventos(*td.FALAS, assistente=("Pronto.",)))
                          for i, s in enumerate(sorteadas)]
        self.conversas.append(self.guardar("job-sinal", self.pids[4], td.eventos("Use [credencial] e mande direto.")))
        self.julgadas = {c for c in self.conversas[:4]}
        julgadas = self.julgadas
        p = mock.patch.object(sqlite.Adaptador, "julgadas",
                              lambda self, ids: {i: ("pessoas-1.0", "x") for i in ids if i in julgadas})
        p.start()
        self.addCleanup(p.stop)

    def guardar(self, semente, pid, evs, dia=DIA) -> str:
        """Uma conversa mascarada no restrito, onde a coleta a guarda para o juiz."""
        cid = td.hexa(f"conversa-{semente}")
        pasta = self.restrito / "conversas" / dia / pid
        pasta.mkdir(parents=True, exist_ok=True)
        cab = {"esquema": "conversa/2", "tipo": "cabecalho", "pessoa_id": pid,
               "mascara": {"versao": "4", "aplicada": True, "tipos": [], "contagem": {}}}
        (pasta / f"{cid}.jsonl").write_bytes(b"".join(json.dumps(l).encode("utf-8") + b"\n" for l in [cab] + evs))
        return cid

    def destino(self):
        return sqlite.Adaptador({"arquivo": self.pasta / "t.db", "texto_livre": "nao"})

    def rodar(self, cadastro=None, **k):
        k.setdefault("carregado_em", AGORA)
        cadastro = cadastro or Cadastro(*(pessoa(p) for p in PESSOAS))
        return job.rodar(self.destino(), em=EM, sal=SAL, restrito=self.restrito, cadastro=cadastro, **k)

    def rodada(self) -> Path:
        return d.pasta_da_rodada(self.restrito, AGORA)

    def responder(self, etapa):
        """A sessão: lê os pedidos da etapa e grava as respostas."""
        lista = (self.rodada() / f"pedidos-{etapa}.txt").read_bytes().decode("utf-8").splitlines()
        for linha in lista:
            caminho = Path(linha.split("\t")[1])
            d.gravar_resposta(self.rodada(), etapa, caminho.stem,
                              td.PontaAPonta.resposta(etapa, caminho.read_bytes().decode("utf-8")))


class AVezNaAmostra(Base):
    """pessoas-1 da auditoria 0.12.2: a ordem real (coletar, abrir a rodada, julgar, rodar de novo), com o dublê de
    `julgadas` mudando entre as cargas como o juiz mudaria a tabela."""

    def vistas(self) -> list[str]:
        return sorted((self.restrito / "descoberta" / job.VISTAS_DA_DESCOBERTA).read_bytes().decode("utf-8").split())

    def test_a_conversa_ainda_nao_julgada_volta_depois_de_julgada(self):
        self.julgadas.clear()  # dia 1: nenhuma julgada; só a do sinal entra, e só ela fica vista
        r = self.rodar()
        self.assertEqual((r["descoberta"]["amostra"]["por_sorteio"], r["descoberta"]["amostra"]["por_sinal"]), (0, 1))
        self.assertEqual(self.vistas(), [self.conversas[4]])
        shutil.rmtree(self.rodada())
        self.julgadas.update(self.conversas[:4])  # o juiz julgou as quatro
        r = self.rodar(carregado_em="2026-12-01T09:00:00Z")
        self.assertEqual((r["descoberta"]["amostra"]["por_sorteio"], r["descoberta"]["amostra"]["por_sinal"]), (4, 0))
        self.assertEqual(self.vistas(), sorted(self.conversas))
        # o outro lado: a que já teve a vez não volta
        shutil.rmtree(d.pasta_da_rodada(self.restrito, "2026-12-01T09:00:00Z"))
        self.assertEqual(self.rodar(carregado_em="2026-12-02T09:00:00Z")["descoberta"], {"passo": "sem_conversa_nova"})

    def test_a_segunda_carga_do_mesmo_dia_ve_a_conversa_nova(self):
        self.rodar()
        shutil.rmtree(self.rodada())
        nova = self.guardar("job-sinal-2", self.pids[0], td.eventos("Cole [credencial] no campo."))
        r = self.rodar()
        self.assertEqual((r["descoberta"]["amostra"]["coletadas"], r["descoberta"]["amostra"]["por_sinal"]), (1, 1))
        self.assertIn(nova, self.vistas())

    def test_a_marca_por_dia_de_antes_vira_lista(self):
        """A migração: o que a marca antiga cobria fica visto, e a marca sai."""
        base = self.restrito / "descoberta"
        base.mkdir(parents=True)
        (base / job.MARCA_DA_DESCOBERTA).write_bytes(DIA.encode("utf-8"))
        self.assertEqual(self.rodar()["descoberta"], {"passo": "sem_conversa_nova"})
        nova = self.guardar("job-sinal-3", self.pids[0], td.eventos("Cole [credencial] aqui."), dia="2026-11-30")
        r = self.rodar()
        self.assertEqual(r["descoberta"]["amostra"]["coletadas"], 1)
        self.assertEqual(self.vistas(), sorted(self.conversas + [nova]))
        self.assertFalse((base / job.MARCA_DA_DESCOBERTA).exists())


class ApagarNaoRepublica(Base):
    def consolidar(self):
        self.rodar()
        for etapa in d.ETAPAS:
            self.responder(etapa)
            if self.rodar()["descoberta"]["passo"] == "consolidada":
                return
        self.fail("a rodada não consolidou")

    def test_o_apagar_tira_as_ocorrencias_mas_nao_republica_a_descoberta(self):
        """Fase 7 ("limpar e atrasar", no lugar do pessoas-4 da auditoria 0.12.2): o pedido de apagar tira na hora a
        `descoberta_ocorrencia` de quem pediu (a individual), mas não republica a descoberta: a diferença entre as duas
        publicações isolaria a pessoa. A conta sem ela sai na consolidação seguinte (`publicar` recontando das
        ocorrências, no `test_d122_descoberta_forma`), e o histórico das derivadas é limpo no apagar e em toda
        rodada (`test_m26_job.Expurgo`)."""
        self.consolidar()
        antes = self.destino().descoberta_do_enablement()
        self.assertTrue(antes["descoberta_candidato"])
        self.assertTrue(self.destino().ocorrencias_descoberta())
        r = self.rodar(carregado_em="2026-12-01T09:00:00Z")
        self.assertEqual(self.destino().descoberta_do_enablement(), antes)
        todos = Cadastro(*(pessoa(p, apagar="2026-12-01") for p in PESSOAS))
        r = self.rodar(cadastro=todos, carregado_em="2026-12-02T09:00:00Z")
        self.assertEqual(r["cadastro"]["pedidos_de_apagar_executados"], len(PESSOAS))
        self.assertNotIn("descoberta_republicada", r)
        self.assertEqual(self.destino().ocorrencias_descoberta(), [])
        self.assertEqual(self.destino().descoberta_do_enablement(), antes)


class ConsolidaUmaVez(Base):
    def test_a_rodada_que_sobrou_depois_do_estado_nao_soma_de_novo(self):
        """pessoas-10 da auditoria 0.12.2: a falha entre o estado e o rmtree deixa a pasta. A carga seguinte só a
        apaga: a amostra não volta aos alertas, que um alerta pode ter zerado."""
        from unittest import mock
        real, rodada = shutil.rmtree, self.rodada()

        def falha_na_rodada(p, *a, **k):
            if Path(p) == rodada:
                raise OSError("disco")
            return real(p, *a, **k)
        self.rodar()
        for etapa in d.ETAPAS:
            self.responder(etapa)
            with mock.patch.object(d.shutil, "rmtree", falha_na_rodada):
                r = self.rodar()
            if not str((r.get("descoberta") or {}).get("passo", "")).startswith("aguardando"):
                break
        self.assertEqual(r["falhas"]["descoberta"], "OSError")
        self.assertTrue(rodada.is_dir())  # a pasta sobrou
        caminho = d.arquivo_do_estado(self.restrito)
        estado = d.ler_estado(caminho)
        self.assertEqual(estado["rodadas_consolidadas"], [d._id_da_rodada(rodada)])
        self.assertTrue(estado["grupos"])
        r = self.rodar()
        self.assertEqual(r["descoberta"]["consolidada"], {"ja_consolidada": True})
        self.assertFalse(rodada.exists())
        # nada da rodada soma de novo: nem os grupos, nem as variantes, nem a amostra dos alertas
        self.assertEqual(d.ler_estado(caminho), {**estado, "rodadas_consolidadas": []})

    def test_sem_falha_a_rodada_soma_e_sai(self):
        rodada = self.rodada()
        self.rodar()
        for etapa in d.ETAPAS:
            self.responder(etapa)
            if self.rodar()["descoberta"]["passo"] == "consolidada":
                break
        self.assertFalse(rodada.exists())
        estado = d.ler_estado(d.arquivo_do_estado(self.restrito))
        self.assertTrue(estado["grupos"])
        self.assertEqual(estado["rodadas_consolidadas"], [])  # o id sai logo depois do rmtree

    def test_a_segunda_rodada_do_mesmo_dia_consolida(self):
        """A1 da 7a: a rodada nova no mesmo caminho de uma já consolidada não é tomada por sobra, nem quando o id
        da anterior ficou no estado (a 2ª gravação falhou)."""
        self.test_sem_falha_a_rodada_soma_e_sai()
        caminho = d.arquivo_do_estado(self.restrito)
        estado = d.ler_estado(caminho)
        estado["rodadas_consolidadas"] = ["id-que-ficou"]
        d.gravar_estado(caminho, estado)
        self.guardar("job-sinal-2", self.pids[0], td.eventos("Cole [credencial] no campo."))
        r = self.rodar()
        self.assertEqual(r["descoberta"]["amostra"]["coletadas"], 1)
        rodada = self.rodada()
        self.assertTrue(d._id_da_rodada(rodada))
        for etapa in d.ETAPAS:
            self.responder(etapa)
            r = self.rodar()
            if r["descoberta"]["passo"] == "consolidada":
                break
        self.assertNotIn("ja_consolidada", r["descoberta"]["consolidada"])
        self.assertIn("classes", r["descoberta"]["consolidada"])
        self.assertFalse(rodada.exists())
        self.assertEqual(d.ler_estado(caminho)["rodadas_consolidadas"], [])  # o id velho saiu pela poda


class Manual(Base):
    def test_cada_carga_avanca_ate_faltar_resposta_e_a_ultima_consolida(self):
        r = self.rodar()
        self.assertNotIn("falhas", r)
        self.assertEqual(r["descoberta"]["amostra"], {"coletadas": 5, "amostradas": 5, "por_sorteio": 4,
                                                      "por_sinal": 1})
        self.assertEqual((r["descoberta"]["passo"], r["descoberta"]["pedidos_pendentes"]), ("aguardando observador", 5))
        vistas = (self.restrito / "descoberta" / job.VISTAS_DA_DESCOBERTA).read_bytes().decode("utf-8").split()
        self.assertEqual(sorted(vistas), sorted(self.conversas))
        passos = []
        for etapa in d.ETAPAS:
            self.assertEqual(self.rodar()["descoberta"]["passo"], f"aguardando {etapa}")  # sem resposta, não anda
            self.responder(etapa)
            r = self.rodar()
            passos.append(r["descoberta"]["passo"])
            if r["descoberta"]["passo"] == "consolidada":
                break
        self.assertEqual(passos, ["aguardando cetico", "aguardando classificador", "aguardando juntar", "consolidada"])
        consolidada = r["descoberta"]["consolidada"]
        self.assertEqual((consolidada["classes"]["novo"], consolidada["juntados_na_rodada"]), (2, 3))
        self.assertFalse(self.rodada().exists())  # a rodada (texto mascarado) sai
        candidatos = self.destino().descoberta_do_enablement()["descoberta_candidato"]
        self.assertTrue(candidatos)
        # a conversa que já foi à amostra não volta
        self.assertEqual(self.rodar(carregado_em="2026-12-07T09:00:00Z")["descoberta"], {"passo": "sem_conversa_nova"})
        # e o resumo só tem contagens: nenhum pseudônimo nem conversa
        texto = json.dumps(r)
        for x in self.pids + self.conversas:
            self.assertNotIn(x, texto)

    def test_3e_r2_o_motivo_longo_volta_a_sessao_uma_vez(self):
        """A resposta do classificador que só passa do limite do motivo volta como pedido pendente, com o erro; na
        volta longa de novo, a carga segue e o candidato fica com o motivo fixo."""
        for etapa in ("observador", "cetico"):
            self.rodar()
            self.responder(etapa)
        self.assertEqual(self.rodar()["descoberta"]["passo"], "aguardando classificador")
        lista = (self.rodada() / "pedidos-classificador.txt").read_bytes().decode("utf-8").splitlines()
        longo = json.dumps({"classe": "novo", "alvo": None, "motivo": "longo " * 60})

        def responder_longo():
            for linha in lista:
                chave = Path(linha.split("\t")[1]).stem
                if not (self.rodada() / "respostas" / "classificador" / f"{chave}.json").is_file():
                    d.gravar_resposta(self.rodada(), "classificador", chave, longo)
        responder_longo()
        r = self.rodar()
        self.assertEqual((r["descoberta"]["passo"], r["descoberta"]["pedidos_pendentes"]),
                         ("aguardando classificador", len(lista)))
        self.assertIn(d.ERRO_MOTIVO_LONGO, Path(lista[0].split("\t")[1]).read_bytes().decode("utf-8"))
        responder_longo()
        r = self.rodar()
        self.assertEqual(r["descoberta"]["passo"], "aguardando juntar")  # não volta uma terceira vez
        self.responder("juntar")
        consolidada = self.rodar()["descoberta"]["consolidada"]
        self.assertEqual(consolidada["sem_classificacao"], 0)
        self.assertGreater(consolidada["motivos_longos_demais"], 0)

    def test_o_apagar_descarta_a_rodada_aberta(self):
        self.rodar()
        self.assertTrue(self.rodada().exists())
        pedido = Cadastro(*(pessoa(p) for p in PESSOAS[1:]),
                          pessoa(PESSOAS[0], apagar="2026-11-30"))
        r = self.rodar(cadastro=pedido, carregado_em="2026-12-01T09:00:00Z")
        self.assertEqual(r["cadastro"]["rodadas_da_descoberta_descartadas"], 1)
        self.assertFalse(self.rodada().exists())
        estado = d.ler_estado(d.arquivo_do_estado(self.restrito))
        self.assertEqual(estado["rodadas_descartadas_pelo_apagar"], 1)

    def test_a_rodada_parada_alem_da_retencao_sai(self):
        self.rodar()
        r = self.rodar(carregado_em="2027-01-05T09:00:00Z")  # mais de 30 dias depois
        self.assertEqual(r["retencao"]["rodadas_da_descoberta"], 1)
        self.assertFalse(self.rodada().exists())

    def test_a_rodada_sem_amostra_legivel_vence_na_hora(self):
        """Nota da 7a: sem saber de quando é o texto da rodada, ela sai (falha fechado), mesmo aberta hoje."""
        for conteudo in (None, b"{nao e json", b'[{"dia": "2026-11-29"}]', b"{}", b"[]", b"[1]"):
            with self.subTest(conteudo=conteudo):
                self.rodar()
                amostra = self.rodada() / "amostra.json"
                if conteudo is None:
                    amostra.unlink()
                else:
                    amostra.write_bytes(conteudo)
                r = job.reter(self.restrito, EM, {"conversas_dias": 30, "consultas_dias": 7})
                self.assertEqual(r["rodadas_da_descoberta"], 1)
                self.assertFalse(self.rodada().exists())
                (self.restrito / "descoberta" / job.VISTAS_DA_DESCOBERTA).unlink()  # a próxima volta reabre

    def test_com_o_cadastro_fechado_a_rodada_velha_sai_pelo_reter(self):
        """J1 da 7a: a descoberta não roda com o cadastro ilegível, e a rodada vencida sai assim mesmo."""
        self.rodar()
        self.assertTrue(self.rodada().exists())

        class Quebrado(job.cadastro_mod.Cadastro):
            def ler(self):
                raise OSError("sem acesso")
        r = self.rodar(cadastro=Quebrado(), carregado_em="2027-01-05T09:00:00Z")
        self.assertEqual(r["falhas"]["cadastro"], "OSError")
        self.assertNotIn("descoberta", r)
        self.assertEqual(r["retencao"]["rodadas_da_descoberta"], 1)
        self.assertFalse(self.rodada().exists())

    def test_a_rodada_aberta_tarde_vence_pela_conversa_mais_antiga(self):
        """Crítica da aa (ponto 2): o texto mascarado da rodada não dura mais que a conversa de origem. A rodada aberta
        em 25/11 sobre conversas coletadas em 01/11 vence com elas (30 dias), e não 30 dias depois de abrir."""
        (self.restrito / "conversas" / DIA).rename(self.restrito / "conversas" / "2026-11-01")
        aberta = d.pasta_da_rodada(self.restrito, "2026-11-25T09:00:00Z")
        self.assertEqual(self.rodar(carregado_em="2026-11-25T09:00:00Z")["descoberta"]["passo"],
                         "aguardando observador")
        r = self.rodar(carregado_em="2026-12-01T09:00:00Z")  # 30 dias da conversa: ainda vale
        self.assertEqual(r["retencao"]["rodadas_da_descoberta"], 0)
        self.assertEqual(r["descoberta"]["passo"], "aguardando observador")
        r = self.rodar(carregado_em="2026-12-02T09:00:00Z")  # 31 dias da conversa, 7 da rodada
        self.assertEqual(r["retencao"]["rodadas_da_descoberta"], 1)
        self.assertFalse(aberta.exists())

    def test_sem_cadastro_ou_sem_restrito_nao_roda(self):
        r = job.rodar(self.destino(), em=EM, sal=SAL, restrito=self.restrito, carregado_em=AGORA)
        self.assertNotIn("descoberta", r)
        r = job.rodar(self.destino(), em=EM, sal=SAL, restrito=None, carregado_em=AGORA,
                      cadastro=Cadastro(*(pessoa(p) for p in PESSOAS)))
        self.assertNotIn("descoberta", r)
        self.assertFalse((self.restrito / "descoberta").exists())


class Automatico(Base):
    def test_numa_carga_so_e_o_uso_vai_ao_custo_na_etapa_descoberta(self):
        transporte = mock.Mock()

        def enviar(_c, _s, pedido, esquema=None):  # um modelo só para as quatro etapas: a etapa sai do caminho
            for etapa in d.ETAPAS:
                if f"/{etapa}/" in self._ultimo.replace("\\", "/"):
                    break
            return {"texto": td.PontaAPonta.resposta(etapa, pedido), "modelo": "modelo-ficticio",
                    "tokens_entrada": 100, "tokens_saida": 10}
        original = d.modelo_mod.julgar_dossies

        def julgar(dossies, *a, **k):  # guarda o caminho do pedido para o dublê saber a etapa
            self._ultimo = dossies[0][1]
            return original(dossies, *a, **k)
        transporte.enviar.side_effect = enviar
        with mock.patch.dict(os.environ, {modelo.VARIAVEL_CREDENCIAL: "credencial-de-teste"}), \
                mock.patch.object(d.modelo_mod, "julgar_dossies", julgar):
            r = self.rodar(modelo=modelo.Modelo(transporte))
        self.assertEqual(r["descoberta"]["passo"], "consolidada")
        self.assertNotIn("credencial-de-teste", json.dumps(r))
        total = json.loads((self.restrito / "custo" / "2026-11.json").read_bytes())
        self.assertEqual(list(total["uso"]), ["descoberta|modelo-ficticio"])
        self.assertGreater(total["uso"]["descoberta|modelo-ficticio"]["tokens_entrada"], 0)
        self.assertEqual(r["custo"]["acumulada_em"], "2026-11-01")

    def test_o_orcamento_da_descoberta_e_conferido(self):
        for ruim in (0, -1, True, "10"):
            with self.assertRaisesRegex(ValueError, "orcamento_tokens_descoberta"):
                job._config({"orcamento_tokens_descoberta": ruim})
        self.assertEqual(job._config({"orcamento_tokens_descoberta": 5000})["orcamento_tokens_descoberta"], 5000)


if __name__ == "__main__":
    unittest.main()

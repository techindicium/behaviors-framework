"""The load of the people tables (M26, fronts 1c and 3b; architecture §7, parts 2, 4, 5, 8 and 11).

A **Platform** piece: runs with no open session, with the company credential, through a destination (`adaptadores/`).
In order, and each part fails without hiding the other (the failure goes to the summary with its type only):
1. `preparar`: creates the tables that do not exist (and fails on one of another owner, or of a previous version,
   without deleting);
2. the catalog: the `behavior_catalog` rows of this version, on every run, as the `catalogo` source;
3. **the roster** (part 2, with `cadastro`): the salt from the environment, the people in scope, the `person` rows
   (§6.1) and the deletion requests (the module has no consent). Whoever asked for deletion leaves the four individual
   tables, including previous runs, and the request stays in `deletion_log`, without whom it was for. Without a readable
   roster, nothing is collected or loaded (the default is closed), and `--manual` without a roster fails before
   reading (B4). Purging the platform history follows the log, not the roster: every run redoes it until the purge is
   confirmed (`limpar_pendentes`, B2-b.2);
4. **collection** (part 4, with `fontes` and the roster). Phase 3: with no `fontes` given, the source comes from the
   configuration (`config["telemetry"]`: the telemetry adapter and, in the generic one, the mapping;
   `fontes/configuracao.py`), and the listing covers only the roster's identities. For each source,
   `fontes.interface.coletar` over the window from its marker (`coleta:<NOME>`) to `fechadas_ate` = `carregado_em`
   − 24 hours. A conversation already judged with the same pair (`judge_version`, `catalog_version`) is skipped.
   `rejulgar` does not skip and moves collection back to `janela_dias`, without the marker: what the source still
   keeps goes back to the judge, and a month with mixed versions comes out `mista` in the aggregates. Any adapter
   exception becomes the source's failure, with the type and a fixed text (F3 of 7a: never the message, which may
   carry the identity), and the marker does not move;
5. **the cap and the budget** (part 5): at most `teto_por_pessoa` conversations per person, in `conversa_id` order
   (which is already an HMAC: deterministic and with no date bias), and at most `orcamento_conversas` in the run. Stops
   without error and counts what was left out. What remains goes, masked, to `<restrito>/conversas/<dia>/`, for the
   judge; **the sessionless judge** (phase 4, only with `modelo.modo: api`): the restricted conversations not yet in
   the table with the pair of versions go to `modelo_juiz` (the inline dossier, the JSON answer checked as in the
   session, the second reading), up to `judge_token_budget`; the consolidated ones get in as the `juiz` source,
   incremental, and the usage goes to cost, in the `juiz` stage. In `sessao` mode (the default), nothing changes: the
   judge is the session's, and the load comes through `--manual`;
6. the consolidated sources, each with a marker: the **synthetic** (`--sintetico S:P`), the **input** (`--entrada`,
   which replaces what it brought before, C1) and the **manual** (`--manual <pasta>`: the `person-consolidated/1` files
   that the orchestrator session exported, loaded through the same path as the input, but incremental: nothing goes).
   With a roster, only the conversation of someone in the roster gets in (the other goes to the rejected ones as
   `fora_do_cadastro`), and the team comes from it. D115: the **practice** (`pratica`, `pratica.py`), what the plugin
   published on the registry's practice branch, also incremental, with the marker at the tip commit; the project
   owner gets in through the roster or through the closed list of the test bridge, and without either nothing is
   read. D116 (2): with the roster and the restricted storage, the closing discovery from the same tip
   (`descoberta/`) waits in `<restrito>/fecho/` for the next discovery run, which takes it to the classifier;
7. the observed level of each person who got in, computed **over what the table has**;
8. **retention** (part 11), before discovery: deletes from the restricted storage the expired `<dia>` folders
   (`retencao`, defaults of 30 days for conversations and 7 for queries) and the discovery runs whose oldest
   conversation has passed the conversations' deadline (J1 of 7a). The date comes from the folder name, never from the
   file's clock; and, with the restricted storage and the roster, **discovery** (3e, `descoberta.py`): the open run
   advances as far as it can, or opens one with the conversations that arrived since the last sample
   (`_parte_descoberta`);
9. **the aggregates** (part 8): always recomputed from the individual tables (`destino.individuais()`), in the month
   of `em` and the previous one, and written by `gravar_agregados`, which replaces those months' rows: deletion is
   reflected in the panel;
10. the cost (`custo_rodada.py`, D106 and Y1 of 7a): the run adds to the month's total, in the restricted storage,
   and only the months that close now go to `load_cost`; and the semantics (`semantica/`), applied by the destination.

Outside the run, **`consulta_individual`**: only with the complete request, logs the access before reading, and fails
closed.

The summary has counts only: no `pessoa_id`, no conversation, no row value.

Local command line (the test double, an adapter from `adaptadores/` that writes to a file; the load on the platform
is `adaptadores/<plataforma>_job.py`):
`python -I job.py --destino <adaptador>:<arquivo> [--sintetico 7:20] [--entrada <consolidado.jsonl>] [--manual <pasta>]
 --em AAAA-MM-DD [--reler]`
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import hmac
import json
import re
import secrets
import shutil
import sys
from pathlib import Path

_AQUI = Path(__file__).resolve().parent
if str(_AQUI) not in sys.path:
    sys.path.insert(0, str(_AQUI))

import agregados  # noqa: E402
import cadastro as cadastro_mod  # noqa: E402
import catalogo  # noqa: E402
import contrato  # noqa: E402
import custo_rodada  # noqa: E402
import descoberta  # noqa: E402
import descoberta_sintetica  # noqa: E402
import juiz_pessoas as jp  # noqa: E402
import mascara  # noqa: E402
import modelo as modelo_mod  # noqa: E402
import modelo_juiz  # noqa: E402
import nivel_observado  # noqa: E402
import pratica as pratica_mod  # noqa: E402
import semantica  # noqa: E402
import tabelas_pessoas  # noqa: E402
import textos as textos_mod  # noqa: E402
from fontes import configuracao as fontes_configuracao  # noqa: E402
from fontes import interface as fontes_interface  # noqa: E402
from fontes import sintetico  # noqa: E402

FONTE_CATALOGO = "catalogo"
FONTE_SINTETICO = "sintetico"
FONTE_ENTRADA = "entrada"
FONTE_MANUAL = "manual"
FONTE_PRATICA = "pratica"
FONTE_JUIZ = "juiz"  # phase 4: what the sessionless judge judged in this load, incremental like the manual one
PREFIXO_COLETA = "coleta:"
VERSAO_JUIZ = "pessoas-1.0"  # that of the 1d engine (`juiz_pessoas.JUDGE_VERSION`)
FECHADA_HA = dt.timedelta(hours=24)
PADROES = {"teto_por_pessoa": 20, "orcamento_conversas": None, "janela_dias": 30,
           # D117: `textos_dias`, the retention of the evidence and the rationale in `person_behavior_observation`, by
           # the conversation's `day` (the row, with its closed values, stays). 180 days by default (product decision,
           # 2026-11-25)
           "retencao": {"conversas_dias": 30, "consultas_dias": 7, "textos_dias": 180},
           "folga_dias": custo_rodada.preco.GRACE_DAYS, "limiar_divergencia": custo_rodada.preco.DIVERGENCE,
           # 3e: the discovery configuration (`termos_proibidos` and the hardening of the risk levels) and the token
           # budget of the automatic mode, for the whole discovery load, summing the four steps (null, no cap; phase 7
           # critique: it used to apply per step). When it runs out, the run waits for the next load
           "descoberta": None, "orcamento_tokens_descoberta": None,
           # phase 3: where the telemetry is ({adapter, params, mapping}); null, no conversation source
           "telemetry": None,
           # phase 4: the model through the company account (`modelo.check_config`: the `mode`, `sessao` or `api`,
           # the provider and its part, the credential variable, the judges and the judge budget)
           "model": None,
           # phase 5 (decision 4 of the repository prompt; D117, D118): the key for the individual texts, the excerpt
           # (`evidencia`) and the why (`justificativa`) of each occurrence, in the two `TABELAS_COM_TEXTO`. On here;
           # off (`False`) when the Installation promises only summed numbers, like the BEP: both come out null, and
           # what was already stored becomes null in the run
           "individual_texts": True,
           # phase 7 ("limpar e atrasar"): the days, after a month ends, during which its aggregate is still
           # republished with new data; after that, the closed month freezes (`meses_a_publicar`). 7 by default: covers
           # the conversation that arrives late, and deletion never republishes on its own
           "congela_mes_dias": 7,
           # the output language (`textos.LANGUAGES`); `en` is accepted and falls back to `pt` while there is no translation
           "language": textos_mod.DEFAULT}
_DIA = re.compile(r"\d{4}-\d{2}-\d{2}")
_REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
_HEX64 = re.compile(r"[0-9a-f]{64}")
ACESSOS = tabelas_pessoas.ACESSOS
# `julgamentos/<dia>/<pessoa_id>/`: the judge's working folder in manual mode (the dossier with the masked events and
# the finding), with the conversations' deadline (pessoas-5 of audit 0.12.2). D116 (2): `fecho/<dia>/<pessoa_id>/`, the
# closing discovery that arrived through the practice and waits for the next run, also with the conversations' deadline
PARTES_DO_RESTRITO = ("conversas", "consultas", "julgamentos", "fecho")
# the key of the individual query request; in the log row, the column is `tables_read`
TABELAS_LIDAS = "tabelas_lidas"
FALHA_DA_FONTE ="a fonte falhou; a mensagem do adaptador não é mostrada, porque pode trazer um identificador"


class ConsultaRecusada(Exception):
    """The individual query does not run: the request is not complete. Nothing was read."""


def agora_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def semente_e_pessoas(texto: str) -> tuple[int, int]:
    """`S:P` → (semente, pessoas), with both parts integers and people from 1 to 1000."""
    try:
        s, p = (int(x) for x in str(texto).split(":"))
    except ValueError:
        raise ValueError("--sintetico deve ser semente:pessoas, dois inteiros") from None
    if not 1 <= p <= 1000:
        raise ValueError("--sintetico: pessoas de 1 a 1000")
    return s, p


def sintetico_partes(texto: str) -> tuple[int, int, int | None]:
    """`S:P` or `S:P:M` → (semente, pessoas, meses or None). D118: with `M` (1 to 12), the window is `M` whole months
    and the conversations per person grow with it; without `M`, everything as before."""
    partes = str(texto).split(":")
    if len(partes) != 3:
        return (*semente_e_pessoas(texto), None)
    s, p = semente_e_pessoas(":".join(partes[:2]))
    try:
        m = int(partes[2])
    except ValueError:
        raise ValueError("--sintetico deve ser semente:pessoas ou semente:pessoas:meses, inteiros") from None
    if not 1 <= m <= sintetico.MAX_MONTHS:
        raise ValueError(f"--sintetico: meses de 1 a {sintetico.MAX_MONTHS}")
    return s, p, m


def conversas_max_dos_meses(meses: int | None) -> int:
    """8 conversations per person in the usual 3 months; with more months, in the same proportion."""
    return 8 if meses is None else max(8, -(-8 * meses // 3))


def precisa_de_sal(cadastro, pratica) -> bool:
    """Whether the run has a person to pseudonymize: the roster (the people, the deletion requests and the source
    collection, which only runs with it) or the practice. The synthetic one uses its fictitious salt; the input and the
    manual one already arrive pseudonymized."""
    return cadastro is not None or bool(pratica)


def _reter_textos(destino, cfg: dict, carregado_em: str) -> int:
    """D117 and D118: the retention of the evidence and the rationale, by the conversation's day (only the texts; the
    row stays)."""
    limite = (dt.date.fromisoformat(carregado_em[:10])
              - dt.timedelta(days=cfg["retencao"]["textos_dias"])).isoformat()
    return destino.limpar_textos(limite)


def _descoberta_sintetica(destino, linhas: list[dict], cfg: dict, carregado_em: str) -> dict:
    """D118: the discovery of the fictitious people (`descoberta_sintetica`), only in a destination with no real
    discovery: without the restricted storage and without the roster (aa, point 5: never with the closed roster, which
    is a real run that failed). The texts go through the same check as consolidation (mask, terms and S2). Counts
    only."""
    estado, ocorrencias = descoberta_sintetica.gerar(linhas, sintetico.SALT, carregado_em)
    pessoas_time = {p["person_id"]: p.get("team_id") for p in destino.individuais()["person"]}
    criticos = descoberta.tipos_criticos(cfg.get("descoberta"))
    riscos = {o["variation_id"]: descoberta.riscos_da_linha(estado, o, None) for o in ocorrencias}
    termos = descoberta.termos_proibidos(sorted({t for t in pessoas_time.values() if t}), cfg.get("descoberta"))
    textos = descoberta.textos_da_descoberta(ocorrencias, riscos, termos, criticos)
    if not cfg["individual_texts"]:
        textos["desligados"] = tabelas_pessoas.sem_textos(ocorrencias)
    destino.gravar_ocorrencias_descoberta(ocorrencias)
    publicado = descoberta.publicar(destino, estado, pessoas_time, cfg.get("descoberta"), sal=sintetico.SALT,
                                    hoje=carregado_em[:10], congela_dias=cfg["congela_mes_dias"])
    return {"ocorrencias": len(ocorrencias), "textos": textos, **publicado}


def _linhas_jsonl(conteudo: bytes) -> list:
    """A line that is not JSON becomes None, and the check rejects it (`nao_e_objeto`); blank lines are removed
    first."""
    linhas = []
    for l in conteudo.decode("utf-8").splitlines():
        if not l.strip():
            continue
        try:
            linhas.append(json.loads(l))
        except ValueError:
            linhas.append(None)
    return linhas


def ler_entrada(arquivo) -> tuple[str, list]:
    """(marca, linhas) of a consolidated file."""
    conteudo = Path(arquivo).read_bytes()
    return tabelas_pessoas.marca_de(conteudo), _linhas_jsonl(conteudo)


def ler_manual(pasta) -> tuple[str, list]:
    """(marca, linhas) of the `person-consolidated/1` files in a folder (`*.jsonl`, in name order). The marker is that
    of the content of all of them, in the same order: same folder, same marker."""
    arquivos = sorted(Path(pasta).glob("*.jsonl"))
    if not arquivos:
        raise ValueError("--manual: a pasta não tem nenhum consolidado (*.jsonl)")
    conteudos = [a.read_bytes() for a in arquivos]
    return tabelas_pessoas.marca_de(b"\n".join(conteudos)), [l for c in conteudos for l in _linhas_jsonl(c)]


def textos_da_ocorrencia(ocorrencias: list[dict], termos) -> dict[str, int]:
    """D117: the `evidence` and the `rationale` of each `person_behavior_observation` row go through the mask again
    (what it replaces comes out replaced) and through the forbidden terms check (a text with a term comes out null).
    Changes the rows and returns only the counts."""
    conta = {"mascarados": 0, "nulos_por_termo": 0}
    m = mascara.Mask()
    for o in ocorrencias:
        for campo in tabelas_pessoas.CAMPOS_DE_TEXTO:
            t = o.get(campo)
            if not isinstance(t, str) or not t.strip():
                o[campo] = None
                continue
            limpo = m.text(t)
            if limpo != t:
                conta["mascarados"] += 1
            if descoberta._tem_termo(limpo, termos):
                conta["nulos_por_termo"] += 1
                limpo = None
            o[campo] = limpo
    return conta


def _config(config: dict | None) -> dict:
    c = {**PADROES, **(config or {})}
    c["retencao"] = {**PADROES["retencao"], **((config or {}).get("retencao") or {})}
    for chave in ("conversas_dias", "consultas_dias", "textos_dias"):
        if isinstance(c["retencao"][chave], bool) or not isinstance(c["retencao"][chave], int) \
                or c["retencao"][chave] < 1:
            raise ValueError(f"retencao.{chave}: um inteiro de 1 em diante")
    if not isinstance(c["teto_por_pessoa"], int) or c["teto_por_pessoa"] < 1:
        raise ValueError("teto_por_pessoa: um inteiro de 1 em diante")
    if c["orcamento_conversas"] is not None and (not isinstance(c["orcamento_conversas"], int)
                                                 or c["orcamento_conversas"] < 0):
        raise ValueError("orcamento_conversas: um inteiro de 0 em diante, ou nulo")
    if isinstance(c["folga_dias"], bool) or not isinstance(c["folga_dias"], int) or c["folga_dias"] < 0:
        raise ValueError("folga_dias: um inteiro de 0 em diante")
    if (isinstance(c["limiar_divergencia"], bool) or not isinstance(c["limiar_divergencia"], (int, float))
            or c["limiar_divergencia"] < 0):
        raise ValueError("limiar_divergencia: uma fração de 0 em diante (0.10 é 10%)")
    o = c["orcamento_tokens_descoberta"]
    if o is not None and (isinstance(o, bool) or not isinstance(o, int) or o < 1):
        raise ValueError("orcamento_tokens_descoberta: um inteiro de 1 em diante, ou nulo")
    c["model"] = modelo_mod.check_config(c["model"])
    if c["orcamento_tokens_descoberta"] is None:  # phase 7 critique: the one from the model file, when the top-level one is missing
        c["orcamento_tokens_descoberta"] = c["model"]["discovery_token_budget"]
    n = c["congela_mes_dias"]
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        raise ValueError("congela_mes_dias: um inteiro de 0 em diante")
    if not isinstance(c["individual_texts"], bool):
        raise ValueError("individual_texts: true (o trecho e o porquê de cada ocorrência) ou false (só números)")
    if c["language"] not in textos_mod.LANGUAGES:
        raise ValueError(textos_mod.text("job.config.idioma"))
    return c


def _nivel(destino, pessoas: dict[str, str | None], cat: list[dict], versao: str, em: str,
           carregado_em: str) -> dict[str, int]:
    """Stores the observed level of each person (`{pessoa_id: time_id}`) and returns the count per status."""
    por_pessoa: dict[str, list] = {p: [] for p in pessoas}
    conversas: dict[str, list] = {p: [] for p in pessoas}
    for o in destino.ocorrencias(sorted(pessoas)):
        por_pessoa.setdefault(o["person_id"], []).append(o)
    for c in destino.conversas(sorted(pessoas)):  # the window counts by judged_conversation, as in the session
        conversas.setdefault(c["person_id"], []).append(c)
    linhas, contagem = [], {}
    for p, ocs in sorted(por_pessoa.items()):
        r = nivel_observado.calcular(ocs, cat, em, conversas=conversas.get(p))
        contagem[r["situacao"]] = contagem.get(r["situacao"], 0) + 1
        linhas.append({"person_id": p, "computed_on": r["calculado_em"], "observed_level": r["valor"],
                       "sample_status": r["situacao"], "conversations_in_window": r["conversas_na_janela"],
                       "rule_version": r["regra_versao"], "catalog_version": versao,
                       "team_id_at_time": pessoas.get(p), "loaded_at": carregado_em})
    destino.gravar_nivel(linhas)
    return contagem


# ------------------------------------------------------------------------------------------------ part 2

def pedido_id(pessoa_id: str, pedido_em: str, sal) -> str:
    """N1 of 7a: same request, same id (32 hex digits), by HMAC with the pseudonym salt and a separate label, from the
    day of the deletion request (the roster's `erase`). Without the salt, there is no way back from the id to the
    person."""
    chave = sal if isinstance(sal, bytes) else str(sal).encode("utf-8")
    return hmac.new(chave, f"exclusao|{pessoa_id}|{pedido_em}".encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def apagar_do_restrito(restrito: Path, pessoa_ids) -> int:
    """Removes the people's folders from the restricted storage (`<parte>/<dia>/<pessoa_id>`), in conversations and
    queries, before retention. Returns how many folders were removed."""
    fora, n = set(pessoa_ids), 0
    for parte in PARTES_DO_RESTRITO:
        base = restrito / parte
        if not base.is_dir():
            continue
        for dia in sorted(base.iterdir()):
            for p in (sorted(dia.iterdir()) if dia.is_dir() else ()):
                if p.is_dir() and p.name in fora:
                    shutil.rmtree(p)
                    n += 1
    return n


def _parte_cadastro(destino, cadastro, sal, carregado_em: str,
                    restrito: Path | None) -> tuple[dict, object, dict, set, set]:
    """(summary, link, {pessoa_id: time_id} of those in the roster with no deletion request, those who asked for
    deletion, the roster's `pedido_id` values). Stores `person` and applies deletion, on every run while the request is
    in the roster (running again finds nothing)."""
    do_cadastro = cadastro_mod.check(cadastro.read())
    origem = getattr(cadastro, "origin", cadastro_mod.ORIGIN)
    destino.gravar_pessoas(cadastro_mod.person_rows(do_cadastro, sal, carregado_em, origem))
    ligacao = cadastro_mod.IdentityLink(do_cadastro)
    no_cadastro = {contrato.person_id(a["identity"], sal): a["team_id"] for a in do_cadastro
                   if ligacao.canonical(a["identity"]) is not None}
    # the destinations' deletion request ({pessoa_id, pedido_em, pedido_id}), from the roster's {person_id, requested_on}
    pedidos = [{"pessoa_id": p["person_id"], "pedido_em": p["requested_on"],
                "pedido_id": pedido_id(p["person_id"], p["requested_on"], sal)}
               for p in cadastro_mod.erase_requests(do_cadastro, sal)]
    apagar = {p["pessoa_id"] for p in pedidos}
    apagados = destino.apagar_pessoas(pedidos, carregado_em) if pedidos else 0
    pastas = apagar_do_restrito(restrito, apagar) if restrito is not None and apagar else 0
    rodadas = 0
    if restrito is not None and apagar:  # the month totals still open keep who went to the judge (3b-custo)
        custo_rodada.tirar_pessoas(restrito, apagar)
        # 3e: the accumulated alert sample and the not-yet-consolidated discovery run that has their conversations
        rodadas = descoberta.tirar_pessoas(restrito, apagar)
    return ({"pessoas": len(do_cadastro), "no_escopo": len(no_cadastro), "pedidos_de_apagar": len(pedidos),
             "pedidos_de_apagar_executados": apagados, "pastas_do_restrito_apagadas": pastas,
             "rodadas_da_descoberta_descartadas": rodadas},
            ligacao, no_cadastro, apagar, {p["pedido_id"] for p in pedidos})


# ------------------------------------------------------------------------------------------------ parts 4 and 5

def aplicar_teto(conversas: list[dict], teto: int, orcamento: int | None) -> tuple[list[dict], int, int]:
    """(those that stay, out by the cap, out by the budget). Per person, the first `teto` in `conversa_id` order;
    then, the first `orcamento` of the run, in the same order. The conversations are those of `collect`."""
    por_pessoa: dict[str, int] = {}
    ficam, fora_teto = [], 0
    for c in sorted(conversas, key=lambda c: c["conversation_id"]):
        por_pessoa[c["person_id"]] = por_pessoa.get(c["person_id"], 0) + 1
        if por_pessoa[c["person_id"]] > teto:
            fora_teto += 1
        else:
            ficam.append(c)
    if orcamento is None or len(ficam) <= orcamento:
        return ficam, fora_teto, 0
    return ficam[:orcamento], fora_teto, len(ficam) - orcamento


def _gravar_conversa(restrito: Path, dia: str, conversa: dict) -> None:
    pasta = restrito / "conversas" / dia / conversa["person_id"]  # per person: deletion removes their folder
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / f"{conversa['conversation_id']}.jsonl").write_bytes(
        b"".join(json.dumps(l, ensure_ascii=False).encode("utf-8") + b"\n" for l in conversa["lines"]))


def _parte_coleta(destino, fontes, ligacao, sal, config: dict, carregado_em: str, versao_catalogo: str,
                  restrito: Path | None, rejulgar: bool) -> tuple[dict, dict]:
    """({fonte: resumo}, custo). A source that fails does not advance the marker and does not stop the others."""
    agora = contrato.utc_instant(carregado_em)
    fechadas_ate = contrato.utc_text(agora - FECHADA_HA)
    resumo, guardar = {}, []
    for fonte in fontes:
        nome = PREFIXO_COLETA + str(getattr(fonte, "NAME", "") or "sem_nome")
        # rejulgar moves collection back to the whole window, as in the first load (audit 0.12.2, pessoas-7): what the
        # source still keeps goes back to the judge; what it no longer keeps stays with the old version, and the
        # aggregate comes out `mista`
        inicio = (None if rejulgar else destino.ultima_marca(nome)) \
            or contrato.utc_text(agora - FECHADA_HA - dt.timedelta(days=config["janela_dias"]))
        try:
            conversas, r = fontes_interface.collect(fonte, {"start": inicio, "end": fechadas_ate}, ligacao, sal,
                                                    config, fechadas_ate, config.get("nomes"),
                                                    config.get("proibidos"))
        except Exception as e:  # F3: the type and a fixed text; the marker does not move
            resumo[nome] = {"falha": type(e).__name__, "detalhe": FALHA_DA_FONTE}
            continue
        ja = {} if rejulgar else destino.julgadas([c["conversation_id"] for c in conversas])
        novas = [c for c in conversas if ja.get(c["conversation_id"]) != (VERSAO_JUIZ, versao_catalogo)]
        destino.gravar(nome, fechadas_ate, carregado_em, {}, r["rejected"])
        resumo[nome] = {**{k: v for k, v in r.items() if k != "rejected"}, "recusadas": len(r["rejected"]),
                        "ja_julgadas": len(conversas) - len(novas)}
        guardar += novas
    ficam, fora_teto, fora_orcamento = aplicar_teto(guardar, config["teto_por_pessoa"],
                                                    config["orcamento_conversas"])
    if restrito is not None:
        for c in ficam:
            _gravar_conversa(restrito, carregado_em[:10], c)
    # the run's cost (3b-custo): the counts and who went to the judge, only for the suppression k (never goes to the table)
    custo = {"pessoas": sorted({c["person_id"] for c in ficam}),
             "contagens": {"conversas": len(ficam), "fora_por_teto": fora_teto, "fora_por_orcamento": fora_orcamento}}
    return {"fontes": resumo, "para_o_juiz": len(ficam) if restrito is not None else 0,
            "fora_por_teto": fora_teto, "fora_por_orcamento": fora_orcamento}, custo


# --------------------------------------------------------------------------------------------- the judge (phase 4)

def _p_da_versao(P: Path, versao_catalogo: str) -> bool:
    """The P already consolidated, with this run's pair of versions: comes back only through export, without calling
    the model."""
    arq = P / jp.RESULT_FILE
    if not arq.is_file():
        return False
    r = json.loads(arq.read_bytes().decode("utf-8"))
    return (r.get("judge_version"), r.get("catalog_version")) == (jp.JUDGE_VERSION, versao_catalogo)


def _parte_juiz(destino, restrito: Path, modelo, config: dict, carregado_em: str, versao_catalogo: str,
                no_cadastro: dict, rejulgar: bool, catalogo_pasta=None,
                usos: list | None = None) -> tuple[dict, list[dict], list[dict]]:
    """Phase 4, the `api` mode: (summary, `person-consolidated/1` lines, usage). Judges, through `modelo_juiz`, the
    masked conversations in the restricted storage (`conversas/<dia>/<pessoa_id>/<conversa_id>.jsonl`) that are not yet
    in the table with the same pair of versions, in path order, up to the run's `judge_token_budget`. The P of each
    one stays in `julgamentos/<dia>/<pessoa_id>/<conversa_id>/`, with the conversations' deadline and on the deletion
    path: one that consolidated and did not reach the table comes back only through export; one marked
    (`nao_terminou.txt`) with the same pair of versions does not go back to the judge, except in `rejulgar` (a marker
    from another pair does not count). Without a credential, it stops (`falha`), and what was already judged goes on
    to the load. Counts only in the summary. Phase 7 critique: a cut or refused answer marks the conversation
    (`sem_fim`), and so does one that does not fit in the run's whole budget (`maior_que_o_orcamento`): neither comes
    back paid on every load nor blocks the queue. `usos` (the caller's list) receives each call's usage as soon as it
    returns: the spending is not lost if the load stops afterwards."""
    usos = [] if usos is None else usos
    inicio = len(usos)
    cm = config["model"]
    sistema = modelo_juiz.judge_system_prompt(config["language"])
    pares = [(a.parent.parent.name, a.parent.name, a.stem, a)
             for a in sorted((restrito / "conversas").glob("*/*/*.jsonl"))
             if _DIA.fullmatch(a.parent.parent.name) and a.parent.name in no_cadastro and _HEX64.fullmatch(a.stem)]
    ja = {} if rejulgar else destino.julgadas([cid for _, _, cid, _ in pares])
    resumo = {**{s: 0 for s in modelo_juiz.STATUSES}, "ja_julgadas": 0, "marcadas": 0, "reexportadas": 0,
              "fora_do_conversa_2": 0, "erros": 0, "tokens": 0, "chamadas": 0, "segunda_volta": 0}
    linhas = []
    orcamento = cm["judge_token_budget"]
    for dia, pid, cid, arq in pares:
        if ja.get(cid) == (jp.JUDGE_VERSION, versao_catalogo):
            resumo["ja_julgadas"] += 1
            continue
        P = restrito / "julgamentos" / dia / pid / cid
        # the marker only counts with this run's pair of versions, and not in `rejulgar` (`judge_conversation` redoes the P)
        if not rejulgar and modelo_juiz.mark_is_valid(P, versao_catalogo, orcamento):
            resumo["marcadas"] += 1
            continue
        if not rejulgar and _p_da_versao(P, versao_catalogo):
            resumo["reexportadas"] += 1
        else:
            restante = None if orcamento is None else orcamento - resumo["tokens"]
            if restante is not None and restante <= 0:
                resumo["fora_por_orcamento"] += 1
                continue
            conversa = modelo_juiz.to_conversation_2(contrato.read_jsonl(arq), pid)
            if conversa is None:  # what is missing is not invented: it stays out, without calling the model
                resumo["fora_do_conversa_2"] += 1
                continue
            antes = len(usos)
            try:
                r = modelo_juiz.judge_conversation(conversa, P, cid, modelo, restante, cm["judges"], sistema,
                                                catalogo_pasta, whole_budget=restante == orcamento, usages=usos)
            except modelo_mod.ModelMissingCredential as e:
                shutil.rmtree(P, ignore_errors=True)
                resumo["falha"] = type(e).__name__
                break
            except Exception:  # a conversation that cannot be prepared does not stop the others; the message may carry an excerpt
                shutil.rmtree(P, ignore_errors=True)
                resumo["erros"] += 1
                # what was already spent on it counts in the budget (the usage is already in `usos`)
                gasto = sum(modelo_mod._spend(u) for u in usos[antes:])
                resumo["tokens"] += gasto
                resumo["chamadas"] += sum(int(u.get("calls") or 0) for u in usos[antes:])
                continue
            resumo[r["status"]] += 1
            for k, k_r in (("tokens", "tokens"), ("chamadas", "calls"), ("segunda_volta", "second_round")):
                resumo[k] += r[k_r]
            if r["status"] != "consolidado":
                continue
        linhas += modelo_juiz.rows_from_folder(P, pid, carregado_em)
    return resumo, linhas, modelo_mod.sum_usage(usos[inicio:], modelo_juiz.STAGE)


# ----------------------------------------------------------------------------------------------- the practice (D115)

def _parte_pratica(destino, pratica: dict, ligacao, sal, reler: bool, recusas: dict, restrito: Path | None = None,
                   apagar=(), carregado_em: str = "", fecho: dict | None = None, criticos=None) -> tuple:
    """The practice load, (fonte, marca, consolidado, substituir), incremental. The same tip is not read again
    (without `reler`). The project owner gets in through the roster (`ligacao`) or, without it, through the closed list
    `contas`. The per-file rejections go to `recusas[pratica]`. D116 (2): with `restrito` (only with a roster: without
    it, discovery does not run), the closing discovery from the same tip goes to
    `<restrito>/fecho/<dia>/<pessoa_id>/`, and the counts, to `fecho`."""
    origem = pratica["origem"]
    if hasattr(origem, "conferir_acesso"):  # T6c: a credential that cannot see the branch does not become "sem branch"
        origem.conferir_acesso()
    ponta = origem.ponta()
    marca = pratica_mod.marca(ponta)
    if not reler and destino.ultima_marca(FONTE_PRATICA) == marca:
        return FONTE_PRATICA, marca, [], False
    identidade_de = ligacao.canonical if ligacao is not None else pratica_mod.identidades_da_lista(pratica["contas"])
    # C2 of 7a (D115): with the roster, a conversation from before the observation start is left out, as in collection
    desde_de = ligacao.since if ligacao is not None else None
    sal = sal if sal is not None else cadastro_mod.read_salt()
    linhas, recusas[FONTE_PRATICA] = pratica_mod.ler(origem, identidade_de, sal, ponta, desde_de)
    if restrito is not None and fecho is not None:
        fecho.update(_guardar_fecho(restrito, *pratica_mod.ler_fecho(origem, identidade_de, sal, ponta, desde_de),
                                    apagar, carregado_em, criticos))
    return FONTE_PRATICA, marca, linhas, False


# D116 (2): in <restrito>/descoberta/, the closing `conversa_id` values already stored. A new tip rereads the whole
# branch: without the list, the same conversation would enter the run again and count twice
VISTAS_DO_FECHO = "fecho-vistas.txt"


def _dia_do_fecho(e: dict, carregado_em: str) -> str:
    """S3 of the D116 scope critique: the day of a closing conversation is the file's `dia` (the conversation's), like
    that of the collection folder; never after the day it arrived (a `dia` in the future does not stretch the
    deadline)."""
    dia = e.get("dia")
    return min(dia, carregado_em[:10]) if isinstance(dia, str) and _DIA.fullmatch(dia) else carregado_em[:10]


def _guardar_fecho(restrito: Path, entradas: list[dict], recusas: list[str], apagar, carregado_em: str,
                   criticos=None) -> dict:
    """Stores the closing conversations not yet seen, per person (deletion removes their folder), and returns counts
    only. Whoever asked for deletion does not get in. S2 of D116: a candidate of critical risk (`criticos`, the
    Installation's) does not reach the restricted storage; it stays only in `retido_por_risco`. S3: the folder is that
    of the conversation's day (`_dia_do_fecho`), and the conversations' deadline counts from there."""
    criticos = descoberta.tipos_criticos() if criticos is None else criticos
    arquivo = descoberta.arquivo_do_estado(restrito).parent / VISTAS_DO_FECHO
    vistas = set(arquivo.read_bytes().decode("utf-8").split()) if arquivo.is_file() else set()
    novas = [descoberta.reter_criticos(e, criticos) for e in entradas
             if e["conversa_id"] not in vistas and e["pessoa_id"] not in set(apagar)]
    for e in novas:
        pasta = restrito / "fecho" / _dia_do_fecho(e, carregado_em) / e["pessoa_id"]
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / f"{e['conversa_id']}.json").write_bytes(json.dumps(e, ensure_ascii=False).encode("utf-8") + b"\n")
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_bytes("\n".join(sorted(vistas | {e["conversa_id"] for e in novas})).encode("utf-8"))
    motivos: dict[str, int] = {}
    for r in recusas:
        motivos[r] = motivos.get(r, 0) + 1
    return {"lidas": len(entradas), "guardadas": len(novas), "recusadas": len(recusas), "motivos": motivos,
            "retidos_por_risco": sum(int(e["contagem"].get("retido_por_risco") or 0) for e in novas)}


def fecho_pendente(restrito: Path) -> tuple[list[dict], list[Path]]:
    """D116 (2): (the closing conversations waiting for the run, their files). Each one carries `chegou`, the folder's
    day (S3: the conversation's, `_dia_do_fecho`), which counts its deadline in the run (`_dia_mais_antigo`)."""
    entradas, arquivos = [], []
    for a in sorted((restrito / "fecho").glob("*/*/*.json")):
        if _DIA.fullmatch(a.parent.parent.name):
            entradas.append({**json.loads(a.read_bytes().decode("utf-8")), "chegou": a.parent.parent.name})
            arquivos.append(a)
    return entradas, arquivos


# ------------------------------------------------------------------------------------------------ discovery

# in <restrito>/descoberta/: the `conversa_id` values that already had their turn in the sample (pessoas-1 of audit
# 0.12.2). Only a judged one (which may come up in the draw) and one that entered the sample by signal count as seen;
# one not yet judged becomes a candidate again in the next load. The list only keeps those still in the restricted
# storage.
VISTAS_DA_DESCOBERTA = "vistas.txt"
MARCA_DA_DESCOBERTA = "ultimo_dia.txt"  # the earlier per-day marker: only for migration (what it covered counts as seen)


def _vistas(base: Path, restrito: Path) -> set[str]:
    arquivo, marca = base / VISTAS_DA_DESCOBERTA, base / MARCA_DA_DESCOBERTA
    if arquivo.is_file():
        return set(arquivo.read_bytes().decode("utf-8").split())
    if marca.is_file():
        ultimo = marca.read_bytes().decode("utf-8").strip()
        return {a.stem for a in (restrito / "conversas").glob("*/*/*.jsonl")
                if _DIA.fullmatch(a.parent.parent.name) and a.parent.parent.name <= ultimo}
    return set()


def conversas_do_restrito(restrito: Path, depois_de: str | None = None) -> list[dict]:
    """The masked conversations that collection stored (`<restrito>/conversas/<dia>/<pessoa_id>/<conversa_id>.jsonl`),
    only from the day folders after `depois_de`. The conversation's day is that of the first event with a time; without
    it, the folder's."""
    base, conversas = restrito / "conversas", []
    for pasta in (sorted(base.iterdir()) if base.is_dir() else ()):
        if not pasta.is_dir() or not _DIA.fullmatch(pasta.name) or (depois_de and pasta.name <= depois_de):
            continue
        for arquivo in sorted(pasta.glob("*/*.jsonl")):
            linhas = _linhas_jsonl(arquivo.read_bytes())
            c = {"conversa_id": arquivo.stem, "pessoa_id": arquivo.parent.name, "linhas": linhas}
            try:
                c["dia"] = descoberta._dia(c)
            except ValueError:
                c["dia"] = pasta.name
            conversas.append(c)
    return conversas


def _pendentes(rodada: Path, etapa: str) -> int:
    """How many requests of the stage still have no answer in `respostas/<etapa>/`."""
    lista = (rodada / f"pedidos-{etapa}.txt").read_bytes().decode("utf-8").splitlines()
    return sum(not (rodada / "respostas" / etapa / f"{Path(l.split(chr(9), 1)[1]).stem}.json").is_file()
               for l in lista if l.strip())


def _dia_mais_antigo(rodada: Path, restrito: Path) -> dt.date:
    """The collection folder day of the oldest conversation in the run's sample, the same one part 11 uses to delete
    the conversation (`reter`). A conversation that part 11 already deleted counts as expired, and a run with no
    readable sample expires right away (note from 7a: fails closed, because it is unknown when its text is from)."""
    pasta_de = {a.stem: a.parent.parent.name for a in (restrito / "conversas").glob("*/*/*.jsonl")
                if _DIA.fullmatch(a.parent.parent.name)}
    try:
        lida = json.loads((rodada / "amostra.json").read_bytes().decode("utf-8"))
        ids = [a["conversa_id"] for a in lida] if isinstance(lida, list) else []
    except (OSError, ValueError, KeyError, TypeError):
        ids = []
    # D116 (2), S3 of 7a: the run's closing counts from the conversation's day (the file's `dia`), never after the day
    # of the `fecho/<dia>` folder where it waited, like the collection conversation; with no readable day, the run
    # expires right away
    chegadas = [dt.date.fromisoformat(_dia_do_fecho(e, e["chegou"])) if isinstance(e.get("chegou"), str)
                and _DIA.fullmatch(e["chegou"]) else dt.date.min for e in descoberta.ler_fecho(rodada)]
    if not ids and chegadas:
        return min(chegadas + [dt.date.fromisoformat(rodada.name)])
    if not ids:  # a run with an empty sample does not stay open: one with nothing sampled goes right away (`sem_amostra`)
        return dt.date.min
    if any(not isinstance(i, str) or i not in pasta_de for i in ids):
        return dt.date.min
    return min([dt.date.fromisoformat(d) for d in [pasta_de[i] for i in ids] + [rodada.name]] + chegadas)


def _parte_descoberta(destino, restrito: Path, sal, cat: list[dict], config: dict, carregado_em: str,
                      modelo=None, usos: list | None = None) -> tuple[dict, list]:
    """3e: (summary, usage). Advances the open discovery run as far as it can, or opens one with the conversations
    that arrived since the last sample. In manual mode (without `modelo`), each step stores the requests and stops
    until the session stores the answers; the next load continues from there. With `modelo`, all steps run in the
    load, and the usage goes to cost, in the `descoberta` stage. Consolidation deletes the run (masked text) and tidies
    the drafts. An expired run already went in `reter`, which runs first. Counts only. Phase 7 critique:
    `orcamento_tokens_descoberta` applies to the whole load (the four steps summed); when it runs out, the run stops and
    continues in the next load, without paying again for what already has an answer. `usos` (the caller's list)
    receives each request's usage as soon as it returns."""
    usos = [] if usos is None else usos
    inicio = len(usos)
    base = descoberta.arquivo_do_estado(restrito).parent
    abertas = sorted(p for p in (base / "rodadas").iterdir() if p.is_dir()) if (base / "rodadas").is_dir() else []
    resumo: dict = {}
    if abertas:
        rodada = abertas[0]
        conversas = conversas_do_restrito(restrito)
    else:
        vistas = _vistas(base, restrito)
        conversas = [c for c in conversas_do_restrito(restrito) if c["conversa_id"] not in vistas]
        fecho, arquivos_do_fecho = fecho_pendente(restrito)
        if not conversas and not fecho:
            return {**resumo, "passo": "sem_conversa_nova"}, []
        rodada = descoberta.pasta_da_rodada(restrito, carregado_em)
        julgadas = set(destino.julgadas([c["conversa_id"] for c in conversas]))
        resumo["amostra"] = descoberta.preparar_observador(rodada, conversas, julgadas)
        if fecho:  # D116 (2): the closing goes to the run that opens, without observer or skeptic (the session already did them)
            descoberta.gravar_fecho(rodada, fecho)
            for a in arquivos_do_fecho:
                a.unlink()
            resumo["fecho"] = len(fecho)
        amostra = rodada / "amostra.json"
        amostradas = {a["conversa_id"] for a in json.loads(amostra.read_bytes().decode("utf-8"))} \
            if amostra.is_file() else set()
        existem = {a.stem for a in (restrito / "conversas").glob("*/*/*.jsonl")}
        base.mkdir(parents=True, exist_ok=True)
        (base / VISTAS_DA_DESCOBERTA).write_bytes("\n".join(sorted((vistas | julgadas | amostradas) & existem))
                                                  .encode("utf-8"))
        (base / MARCA_DA_DESCOBERTA).unlink(missing_ok=True)
        if not resumo["amostra"]["amostradas"] and not fecho:
            shutil.rmtree(rodada)
            return {**resumo, "passo": "sem_amostra"}, []
    nomes = [c["name"] for c in cat]
    times = sorted({p.get("team_id") for p in destino.individuais()["person"] if p.get("team_id")})
    termos = descoberta.termos_proibidos(times, config.get("descoberta"))
    orcamento = config["orcamento_tokens_descoberta"]

    def uso() -> list:
        return modelo_mod.sum_usage(usos[inicio:], "descoberta")

    for etapa in descoberta.ETAPAS:
        if not (rodada / f"pedidos-{etapa}.txt").is_file():
            if etapa == "cetico":
                descoberta.preparar_cetico(  # 3e-r1: the skeptic rewrites without them; in the critical pattern, the strict rule
                    rodada, conversas, termos, descoberta.termos_estritos(times, config.get("descoberta")),
                    descoberta.tipos_criticos(config.get("descoberta")))
            elif etapa == "classificador":
                descoberta.preparar_classificador(rodada, conversas, cat,
                                                  descoberta.ler_estado(descoberta.arquivo_do_estado(restrito)),
                                                  termos, sal, descoberta.tipos_criticos(config.get("descoberta")))
            elif etapa == "juntar":
                descoberta.preparar_juntar(rodada)
        if modelo is not None:
            restante = None if orcamento is None else orcamento - sum(modelo_mod._spend(u) for u in usos[inicio:])
            r = descoberta.responder_com_modelo(rodada, etapa, modelo, restante, nomes, usos=usos)
            if r["resumo"]["fora_por_orcamento"]:  # the load's budget ran out: the run continues in the next one
                return {**resumo, "passo": f"orcamento {etapa}",
                        "pedidos_pendentes": r["resumo"]["fora_por_orcamento"]}, uso()
        else:
            # 3e-r2: an answer that only fails on the long reason goes back to the session once
            faltam = _pendentes(rodada, etapa) or descoberta.pedir_de_novo(rodada, etapa, nomes)
            if faltam:
                return {**resumo, "passo": f"aguardando {etapa}", "pedidos_pendentes": faltam}, uso()
    resumo["consolidada"] = descoberta.consolidar(rodada, destino, descoberta.arquivo_do_estado(restrito), sal, nomes,
                                                  config.get("descoberta"), carregado_em,
                                                  textos_individuais=config.get("individual_texts", True),
                                                  congela_dias=config.get("congela_mes_dias"))
    return {**resumo, "passo": "consolidada"}, uso()


# ------------------------------------------------------------------------------------------------ the cost

def _parte_custo(destino, custo, uso_do_modelo, precos, config: dict, carregado_em: str,
                 restrito: Path | None, gasto: dict | None = None) -> dict:
    """Y1: the run only adds to the month's total (in the restricted storage); the table receives only the months that
    close now. Without the restricted storage, nothing. Counts only in the summary. `gasto` (that of `rodar`) is marked
    as soon as the usage enters the total: a failure after that (in the table) does not add it again."""
    if restrito is None:
        return {"linhas": 0, "acumulada_em": None, "meses_publicados": [], "sem_restrito": True}
    mes = None
    if custo is not None or uso_do_modelo:  # 3e: discovery usage adds up even in a run without collection
        custo = custo or {"pessoas": [], "contagens": {}}
        mes = custo_rodada.acumular(restrito, carregado_em, custo["pessoas"], custo["contagens"], uso_do_modelo)
    if gasto is not None:
        gasto["no_custo"] = True
    linhas = custo_rodada.publicar(restrito, carregado_em, precos, config["folga_dias"],
                                   config["limiar_divergencia"])
    if linhas:
        destino.gravar_custo(linhas)
    return {"linhas": len(linhas), "acumulada_em": mes, "meses_publicados": sorted({l["month"] for l in linhas}),
            "sem_preco": precos is None}


# ------------------------------------------------------------------------------------------------ part 8

def meses_a_publicar(em: str, dias_novos, publicados, congela_dias: int) -> tuple[list, dict[str, str]]:
    """Phase 7 ("limpar e atrasar", product owner's decision): which of the two months (the previous one and that of
    `em`) are published in this run, and why the others stay. In order:
    - a month never published (`publicados`, the `month` values the table already has) goes out: there is no earlier
      version to compare;
    - a month closed more than `congela_dias` days ago (from its end to `em`) is frozen: it is never republished,
      neither with new data nor after a deletion;
    - an open month is only republished together with new data: some conversation stored in this run (`dias_novos`)
      within its window (the 90 days ending at the end of the month). Deletion, a team change and leaving the roster,
      on their own, do not republish: the count changes in the next publication, mixed with what it brings.
    Returns ([the end date of each month to publish], {month: reason for staying}). Discovery freezes the variations'
    months by the same rule (`congelado`, in `descoberta.publicar`)."""
    hoje = dt.date.fromisoformat(em[:10])
    fim = agregados.fim_do_mes(em[:7])
    dias = sorted({dt.date.fromisoformat(str(d)[:10]) for d in dias_novos})
    sai, fica = [], {}
    for mes in (agregados.meses_antes(fim, 1), fim):
        inicio = mes - dt.timedelta(days=agregados.JANELA_DIAS)
        if mes.isoformat() not in publicados:
            sai.append(mes)
        elif (hoje - mes).days > congela_dias:
            fica[mes.isoformat()] = "congelado"
        elif any(inicio <= d <= mes for d in dias):
            sai.append(mes)
        else:
            fica[mes.isoformat()] = "sem_dado_novo"
    return sai, fica


def _parte_agregados(destino, cat: list[dict], em: str, carregado_em: str, frentes=(),
                     origem_frentes: str | None = None, dias_novos=(), congela_dias: int = 0) -> dict:
    """The months that `meses_a_publicar` releases; `company_training_focus`, with no month and no person, on every
    run."""
    meses, fica = meses_a_publicar(em, dias_novos, set(destino.meses_dos_agregados()), congela_dias)
    individuais = destino.individuais() if meses else None
    dados: dict[str, list] = {"company_training_focus": agregados._frentes(frentes, origem_frentes, carregado_em)}
    for mes in meses:
        for nome, linhas in agregados.calcular(individuais, cat, mes.isoformat(), carregado_em, frentes,
                                               origem_frentes).items():
            if nome != "company_training_focus":  # the front has no month: already above
                dados.setdefault(nome, []).extend(linhas)
    destino.gravar_agregados([m.isoformat() for m in meses], dados)
    return {"meses": [m.isoformat() for m in meses], "meses_que_ficaram": fica,
            "linhas": {n: len(v) for n, v in sorted(dados.items())}}


# ------------------------------------------------------------------------------------------------ part 11

def reter(restrito: Path, hoje: str, retencao: dict) -> dict[str, int]:
    """Deletes the `<restrito>/<parte>/<AAAA-MM-DD>` folders older than the part's deadline. The date is that of the
    folder name; what has no day name stays (and is not counted). First, the discovery runs whose oldest conversation
    has passed the conversations' deadline (J1 of 7a): the run's masked text does not outlast the source conversation,
    and goes here also when discovery does not run (closed roster, discovery turned off)."""
    limite_de = {"conversas": retencao["conversas_dias"], "consultas": retencao["consultas_dias"],
                 "julgamentos": retencao["conversas_dias"], "fecho": retencao["conversas_dias"]}
    hoje_d = dt.date.fromisoformat(hoje)
    rodadas = descoberta.arquivo_do_estado(restrito).parent / "rodadas"
    vencidas = [p for p in (sorted(rodadas.iterdir()) if rodadas.is_dir() else ())
                if p.is_dir() and _DIA.fullmatch(p.name)
                and (hoje_d - _dia_mais_antigo(p, restrito)).days > retencao["conversas_dias"]]
    for p in vencidas:
        shutil.rmtree(p)
    apagadas = {"rodadas_da_descoberta": len(vencidas)}
    for parte, dias in limite_de.items():
        apagadas[parte] = 0
        base = restrito / parte
        if not base.is_dir():
            continue
        for p in sorted(base.iterdir()):
            if not p.is_dir() or not _DIA.fullmatch(p.name):
                continue
            try:
                dia = dt.date.fromisoformat(p.name)
            except ValueError:
                continue
            if (hoje_d - dia).days > dias:
                shutil.rmtree(p)
                apagadas[parte] += 1
    return apagadas


# ------------------------------------------------------------------------------------------------ the run

def _guardar_uso_da_falha(gasto: dict) -> None:
    """Phase 7 critique: the load stopped on an exception (an `ErroDoDestino` after the judge, or another) before the
    cost added the model usage to the month's total. The usage the load spent (the judge's and discovery's) goes to
    the month's total now, without a person or count. The `uso_do_modelo` that came from outside stays with the caller,
    who can run again with it. A failure here does not replace the original exception."""
    if gasto["no_custo"] or gasto["restrito"] is None or gasto["carregado_em"] is None:
        return
    usos = (modelo_mod.sum_usage(gasto["juiz"], modelo_juiz.STAGE)
            + modelo_mod.sum_usage(gasto["descoberta"], "descoberta"))
    if not usos:
        return
    try:
        custo_rodada.acumular(gasto["restrito"], gasto["carregado_em"], [], {}, usos)
    except Exception:  # the exception that counts is the original one
        pass


def rodar(destino, **k) -> dict:
    """The whole load (`_carga`, which has the parameters and the summary). Phase 7 critique: if an exception escapes
    after the model answers, the usage already spent goes to the month's cost total before it propagates
    (`_guardar_uso_da_falha`)."""
    gasto = {"restrito": None, "carregado_em": None, "juiz": [], "descoberta": [], "no_custo": False}
    try:
        return _carga(destino, gasto=gasto, **k)
    except BaseException:
        _guardar_uso_da_falha(gasto)
        raise


def _carga(destino, *, sintetico_sp: str | None = None, entrada=None, em: str, catalogo_pasta=None,
           reler: bool = False, carregado_em: str | None = None, cadastro=None, fontes=(), manual=None,
           restrito=None, config: dict | None = None, rejulgar: bool = False, sal=None, frentes=None,
           precos=None, uso_do_modelo=None, modelo=None, pratica=None, gasto: dict | None = None) -> dict:
    """The whole load. `pratica` (D115): {origem, contas?}, the origin of the practice branch (in the format of the
    conduct `Origem`) and, without a roster, the closed list {conta: identidade}. Returns {fontes: {fonte: {marca,
    pulada, linhas, recusadas, motivos}}, pessoas, niveis: {situação: quantas}, custo, semantica: [tabelas]} and, when
    they run, `cadastro`, `coleta`, `descoberta`, `agregados`, `retencao` and `falhas` ({parte: tipo}). `precos` is
    the already checked `prices/1` (`monitoramento.custo`), or None; `uso_do_modelo`, the `uso` from the run's
    `modelo.judge_dossiers`, or None with no model turned on; `modelo`, the `modelo.Model` of discovery's automatic
    mode (without it, the manual one). Phase 4: without `modelo`, the configuration's applies (`config.modelo`, in
    `api` mode); and only in `api` mode does the judge run in the load (`_parte_juiz`, the `juiz` source)."""
    dt.date.fromisoformat(em)  # an invalid date fails before any write
    if manual and cadastro is None:  # B4 of 7a: the manual one brings real conversations; without a roster, nothing gets in
        raise ValueError("--manual exige o cadastro: sem ele, não há como saber quem está no escopo; nada foi lido")
    if pratica and cadastro is None and not (pratica.get("contas") or {}):  # D115: closes like the manual one
        raise ValueError("a prática exige o cadastro ou a lista de contas da ponte de teste; nada foi lido")
    carregado_em = carregado_em or agora_utc()
    if contrato.utc_instant(carregado_em) is None:
        raise ValueError("carregado_em deve ser uma data e hora")
    cfg = _config(config)
    idioma = fontes_configuracao.textos.language_of(cfg)  # a language outside the list is rejected before writing
    # phase 3: the source from the configuration is built only in the collection part (after the roster and the purge):
    # a rejected telemetry stops collection and nothing else (phase 3 critique)
    telemetria = cfg.get("telemetry") if not fontes else None
    # salt follow-up (phase 3): the salt is read whenever there is a person to pseudonymize (the roster, with
    # collection, or the practice), once, before everything; the failure closes the roster (nothing collected) and the
    # practice, without the error text
    falha_do_sal = None
    if sal is None and precisa_de_sal(cadastro, pratica):
        try:
            sal = cadastro_mod.read_salt()
        except Exception as e:
            falha_do_sal = type(e).__name__
    # phase 4: in `api` mode, the configuration's model (the provider adapter; nothing is called here) judges and
    # answers discovery; a given `modelo` (the tests, with the test-double transport) applies in its place
    if modelo is None:
        modelo = modelo_mod.connect(cfg["model"])
    restrito = Path(restrito) if restrito is not None else None
    if gasto is None:
        gasto = {"juiz": [], "descoberta": [], "no_custo": False}
    gasto["restrito"], gasto["carregado_em"] = restrito, carregado_em
    destino.preparar()
    cat = catalogo.load(catalogo_pasta)
    versao = cat[0]["catalog_version"]
    # the catalog goes in on every run, as its own source: it changes version without the input changing
    destino.gravar(FONTE_CATALOGO, f"catalogo:{versao}", carregado_em,
                   {"behavior_catalog": catalogo.behavior_catalog_rows(catalogo_pasta)}, [])
    resumo = {"fontes": {}, "pessoas": 0, "niveis": {}, "semantica": []}
    falhas: dict[str, str] = {}
    no_cadastro, ligacao, fechado, apagar, pedidos = None, None, False, set(), set()
    if cadastro is not None and falha_do_sal:  # without the salt, nothing is pseudonymized: the roster closes
        falhas["cadastro"], fechado = falha_do_sal, True
    elif cadastro is not None:
        try:
            resumo["cadastro"], ligacao, no_cadastro, apagar, pedidos = _parte_cadastro(destino, cadastro, sal,
                                                                                        carregado_em, restrito)
        except tabelas_pessoas.ErroDoDestino:
            raise
        except Exception as e:  # without a readable roster, nothing is collected or loaded
            falhas["cadastro"], fechado = type(e).__name__, True
    # B2-b.2: history purging follows the deletion log, with or without a roster, until confirmation; B5: a request
    # that started, did not finish and left the roster makes the job fail, at the end, after the other parts
    resumo["expurgo"] = destino.limpar_pendentes(carregado_em, None if fechado else pedidos)
    custo = None
    if telemetria is not None and not fechado:
        try:
            fontes = fontes_configuracao.build(telemetria, language=idioma)
        except Exception as e:  # the message may carry a mapping path: the type only
            falhas["coleta"] = type(e).__name__
    if fontes and not fechado:
        if ligacao is None:
            falhas["coleta"] = "sem cadastro: a coleta não roda"
        else:
            resumo["coleta"], custo = _parte_coleta(destino, list(fontes), ligacao, sal, cfg, carregado_em, versao,
                                                    restrito, rejulgar)
            resumo["falhas_das_fontes"] = sorted(n for n, r in resumo["coleta"]["fontes"].items() if "falha" in r)
    cargas = []
    linhas_sinteticas: list[dict] = []
    if sintetico_sp:
        s, p, m = sintetico_partes(sintetico_sp)
        linhas_sinteticas = sintetico.generate(s, p, max_conversations=conversas_max_dos_meses(m), months=m)
        marca = f"sintetico:{s}:{p}" if m is None else f"sintetico:{s}:{p}:{m}"
        cargas.append((FONTE_SINTETICO, marca, linhas_sinteticas, True))
    if entrada:
        marca, linhas = ler_entrada(entrada)
        cargas.append((FONTE_ENTRADA, marca, linhas, True))
    if manual:
        marca, linhas = ler_manual(manual)
        cargas.append((FONTE_MANUAL, marca, linhas, False))
    recusas_da_fonte: dict[str, list[str]] = {}
    if pratica and not fechado:
        fecho: dict = {}
        try:
            cargas.append(_parte_pratica(destino, pratica, ligacao, sal, reler, recusas_da_fonte,
                                         restrito if cadastro is not None else None, apagar, carregado_em, fecho,
                                         descoberta.tipos_criticos(cfg.get("descoberta"))))
            if fecho:
                resumo["fecho"] = fecho
        except tabelas_pessoas.ErroDoDestino:
            raise
        except Exception as e:  # F3: the origin's message may carry a path or an account; the type only
            falhas[FONTE_PRATICA] = type(e).__name__
    uso_juiz: list = []
    if cfg["model"]["mode"] == "api" and not fechado:  # phase 4: the sessionless judge, over what collection stored
        if restrito is None or ligacao is None:
            falhas[FONTE_JUIZ] = modelo_mod.text("job.juiz.sem_restrito", cfg["language"])
        else:
            try:
                resumo[FONTE_JUIZ], linhas_juiz, _ = _parte_juiz(
                    destino, restrito, modelo, cfg, carregado_em, versao, no_cadastro, rejulgar, catalogo_pasta,
                    usos=gasto["juiz"])
            except tabelas_pessoas.ErroDoDestino:
                raise
            except Exception as e:  # the message may carry a masked excerpt: the type only
                falhas[FONTE_JUIZ], linhas_juiz = type(e).__name__, []
            # phase 7 critique: the usage comes from the list that receives each call, not from the return value
            # (which is lost on exception)
            uso_juiz = modelo_mod.sum_usage(gasto["juiz"], modelo_juiz.STAGE)
            if resumo.get(FONTE_JUIZ, {}).get("falha"):
                falhas[FONTE_JUIZ] = resumo[FONTE_JUIZ]["falha"]
            if linhas_juiz:
                conteudo = b"".join(json.dumps(l, ensure_ascii=False, sort_keys=True).encode("utf-8") + b"\n"
                                    for l in linhas_juiz)
                cargas.append((FONTE_JUIZ, tabelas_pessoas.marca_de(conteudo), linhas_juiz, False))
    pessoas: dict[str, str | None] = {}
    textos = {"mascarados": 0, "nulos_por_termo": 0}
    dias_novos: set = set()  # phase 7: the days of the conversations stored in this run (what releases an open month)
    for fonte, marca, consolidado, substituir in cargas:
        if fechado and fonte != FONTE_SINTETICO:
            continue
        pulada = not reler and destino.ultima_marca(fonte) == marca
        escopo = None if fonte == FONTE_SINTETICO else no_cadastro
        dados, recusadas = tabelas_pessoas.linhas_da_carga(consolidado, carregado_em, cat, fonte, escopo)
        if not cfg["individual_texts"]:  # the key turned off: both texts come out null before any count
            textos["desligados"] = textos.get("desligados", 0) + tabelas_pessoas.sem_textos(
                dados["person_behavior_observation"])
        # D117: the two texts, again through the mask and the terms (the roster's teams and the load's)
        times = {t for t in (no_cadastro or {}).values() if t} | \
            {o["team_id_at_time"] for o in dados["person_behavior_observation"] if o["team_id_at_time"]}
        for k, v in textos_da_ocorrencia(dados["person_behavior_observation"],
                                         descoberta.termos_proibidos(sorted(times), cfg.get("descoberta"))).items():
            textos[k] += v
        # D115: the rejection of a whole practice file, after the lines (the rejected row's key is source, marker, line)
        recusadas += [{"line": len(consolidado) + i, "reason": m}
                      for i, m in enumerate(recusas_da_fonte.get(fonte, []), 1)]
        # whoever asked for deletion does not come back through the input, in any run while the request is in the roster
        dados = cadastro_mod.without_people(dados, apagar)
        if not substituir and not rejulgar:  # the manual one is incremental: a pair of versions already loaded does not come back
            ja = destino.julgadas([c["conversation_id"] for c in dados["judged_conversation"]])
            repetidas = {c["conversation_id"] for c in dados["judged_conversation"]
                         if ja.get(c["conversation_id"]) == (c["judge_version"], c["catalog_version"])}
            dados = {t: [l for l in v if l.get("conversation_id") not in repetidas] if t != "person" else v
                     for t, v in dados.items()}
        if not pulada:
            destino.gravar(fonte, marca, carregado_em, dados, recusadas, substituir=substituir)
            dias_novos.update(c["day"] for c in dados["judged_conversation"] if c.get("day"))
        motivos: dict[str, int] = {}
        for r in recusadas:
            motivos[r["reason"]] = motivos.get(r["reason"], 0) + 1
        resumo["fontes"][fonte] = {"marca": marca, "pulada": pulada,
                                   "linhas": len(dados["judged_conversation"])
                                   + len(dados["person_behavior_observation"]),
                                   "recusadas": len(recusadas), "motivos": motivos}
        pessoas.update({p["person_id"]: p["team_id"] for p in dados["person"]})
        pessoas.update({c["person_id"]: c["team_id_at_time"] for c in dados["judged_conversation"]})
    resumo["pessoas"] = len(pessoas)
    if any(textos.values()):
        resumo["textos"] = textos
    resumo["niveis"] = _nivel(destino, pessoas, cat, versao, em, carregado_em)
    uso_descoberta: list = []
    if restrito is not None:  # before discovery: it neither advances an expired run nor samples an expired conversation
        resumo["retencao"] = reter(restrito, carregado_em[:10], cfg["retencao"])
    # D117 and D118: text retention before discovery (if it stops on a destination error, the expired ones are already
    # gone; aa, point 3) and again after, so the excerpt stored in this run also expires right away
    vencidos = _reter_textos(destino, cfg, carregado_em)
    if restrito is not None and cadastro is not None and not fechado:  # 3e: the salt and the deletion come from the roster
        try:
            # phase 7 ("limpar e atrasar"): deletion does not republish discovery on its own (the difference between
            # the two publications would isolate the person); the count without them comes out in the next
            # consolidation, together with what it brings
            resumo["descoberta"], _ = _parte_descoberta(destino, restrito, sal, cat, cfg, carregado_em, modelo,
                                                        usos=gasto["descoberta"])
        except tabelas_pessoas.ErroDoDestino:
            raise
        except Exception as e:  # the message may carry a masked excerpt: the type only
            falhas["descoberta"] = type(e).__name__
        # phase 7 critique: the usage of the steps that answered counts, even when a later step fails
        uso_descoberta = modelo_mod.sum_usage(gasto["descoberta"], "descoberta")
    elif linhas_sinteticas and restrito is None and cadastro is None:
        # D118: the discovery of the fictitious people, only in a destination with no real discovery (aa, point 5)
        try:
            resumo["descoberta_sintetica"] = _descoberta_sintetica(destino, linhas_sinteticas, cfg, carregado_em)
        except tabelas_pessoas.ErroDoDestino:
            raise
        except Exception as e:
            falhas["descoberta_sintetica"] = type(e).__name__
    vencidos += _reter_textos(destino, cfg, carregado_em)
    if vencidos:
        resumo["textos_vencidos"] = vencidos
    if not cfg["individual_texts"]:
        # the key turned off after the Installation already stored texts: what remained becomes null, on every run (the
        # row stays, with its closed values); with history on the platform, it disappears in `limpar_historico`, as in
        # retention
        apagados = destino.limpar_textos(tabelas_pessoas.TODOS_OS_TEXTOS)
        if apagados:
            resumo["textos_desligados"] = apagados
    try:
        lidas, origem_frentes = (agregados.ler_frentes(frentes, cat)[0], "instalacao") if frentes else ((), None)
        resumo["agregados"] = _parte_agregados(destino, cat, em, carregado_em, lidas, origem_frentes,
                                               sorted(dias_novos), cfg["congela_mes_dias"])
    except tabelas_pessoas.ErroDoDestino:
        raise
    except Exception as e:
        falhas["agregados"] = type(e).__name__
    if destino.guarda_historico:
        # phase 7: the version before each publication of the derived tables (which could count whoever asked for
        # deletion) disappears from history with retention, on every run; purging never forces retention to zero
        destino.limpar_historico(tabelas_pessoas.DERIVADAS_DA_PESSOA)
        resumo["historico_derivadas"] = len(tabelas_pessoas.DERIVADAS_DA_PESSOA)
    # 3e and phase 4: the `descoberta` and `juiz` stages add to the month's total
    usos = list(uso_do_modelo or []) + uso_juiz + uso_descoberta
    resumo["custo"] = _parte_custo(destino, custo, usos or None, precos, cfg, carregado_em, restrito, gasto)
    resumo["semantica"] = destino.aplicar_semantica(semantica.carregar())
    if falhas:
        resumo["falhas"] = falhas
    if resumo["expurgo"].get(tabelas_pessoas.EXCLUSAO_INCOMPLETA):
        resumo["falha"] = (f"expurgo: {resumo['expurgo'][tabelas_pessoas.EXCLUSAO_INCOMPLETA]} "
                           f"{tabelas_pessoas.EXCLUSAO_INCOMPLETA} (devolva o pedido ao cadastro)")
    return resumo


# ------------------------------------------------------------------------------------------------ query

def conferir_pedido(pedido) -> dict:
    """The individual query request, complete: `pessoa_id` (64 hex digits), `motivo` (`contestacao_a_pedido`),
    `pedido_ref`, `tabelas_lidas` (a list without repeats from `TABELAS_CONSULTA`; goes to the log's `tables_read`
    column)
    and `leitor_ref`. Anything missing, or anything extra, rejects without reading; the error carries no value."""
    campos = {"pessoa_id", "motivo", "pedido_ref", TABELAS_LIDAS, "leitor_ref"}
    ok = (isinstance(pedido, dict) and set(pedido) == campos
          and isinstance(pedido["pessoa_id"], str) and bool(_HEX64.fullmatch(pedido["pessoa_id"]))
          and pedido["motivo"] == tabelas_pessoas.MOTIVO_CONSULTA
          and isinstance(pedido["pedido_ref"], str) and bool(_REF.fullmatch(pedido["pedido_ref"]))
          and isinstance(pedido["leitor_ref"], str) and bool(_REF.fullmatch(pedido["leitor_ref"]))
          and isinstance(pedido[TABELAS_LIDAS], list) and bool(pedido[TABELAS_LIDAS])
          and len(set(map(str, pedido[TABELAS_LIDAS]))) == len(pedido[TABELAS_LIDAS])
          and all(t in tabelas_pessoas.TABELAS_CONSULTA for t in pedido[TABELAS_LIDAS]))
    if not ok:
        raise ConsultaRecusada("a consulta individual precisa do pedido completo: pessoa_id, motivo "
                               f"{tabelas_pessoas.MOTIVO_CONSULTA}, pedido_ref, tabelas da lista e leitor_ref; "
                               "nada foi lido")
    return pedido


def consulta_individual(destino, pedido, restrito, em: str | None = None) -> dict:
    """Logs the access in `individual_access_log` and only then reads; if logging fails, it does not read. The output
    goes to `<restrito>/consultas/<dia>/<acesso_id>.json`. Returns {acesso_id, arquivo, linhas: {tabela: n}}."""
    pedido = conferir_pedido(pedido)
    if restrito is None:
        raise ConsultaRecusada("a consulta individual precisa do armazenamento restrito; nada foi lido")
    em = em or agora_utc()
    if contrato.utc_instant(em) is None:
        raise ConsultaRecusada("em deve ser uma data e hora; nada foi lido")
    acesso_id = secrets.token_hex(16)
    destino.registrar_acesso({"access_id": acesso_id, "person_id": pedido["pessoa_id"], "reader_role": "enablement",
                              "reader_ref": pedido["leitor_ref"], "reason": pedido["motivo"],
                              "request_ref": pedido["pedido_ref"], "tables_read": ",".join(pedido[TABELAS_LIDAS]),
                              "accessed_at": em})
    lido = destino.ler_individual(pedido["pessoa_id"], pedido[TABELAS_LIDAS])
    pasta = Path(restrito) / "consultas" / em[:10] / pedido["pessoa_id"]
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / f"{acesso_id}.json"
    arquivo.write_bytes(json.dumps(lido, ensure_ascii=False, indent=1).encode("utf-8") + b"\n")
    return {"acesso_id": acesso_id, "arquivo": str(arquivo), "linhas": {t: len(v) for t, v in lido.items()}}


# ------------------------------------------------------------------------------------------------ command line

_DESTINO_LOCAL = re.compile(r"([a-z][a-z0-9_]{0,39}):(.+)", re.S)


def destino_local(valor: str):
    """The command-line destination, `<adaptador>:<arquivo>`: the adapter from `adaptadores/` that writes to a local
    file (the test double). The destination's name stays in the adapter, not here."""
    m = _DESTINO_LOCAL.fullmatch(valor or "")
    if not m:
        raise ValueError("o destino é <adaptador>:<arquivo>")
    import importlib
    try:
        modulo = importlib.import_module(f"adaptadores.{m.group(1)}")
    except ImportError:
        raise ValueError("o destino não é um adaptador de adaptadores/") from None
    if not isinstance(getattr(modulo, "Adaptador", None), type) \
            or not issubclass(modulo.Adaptador, tabelas_pessoas.Destino):
        raise ValueError("o destino não é um adaptador de adaptadores/")
    return modulo.Adaptador({"arquivo": m.group(2), "texto_livre": "nao"})


def argumentos(argv=None):
    p = argparse.ArgumentParser(description="Carga local das tabelas de pessoas, num destino local (o dublê).")
    p.add_argument("--destino", required=True, help="<adaptador>:<arquivo>, um adaptador de adaptadores/")
    p.add_argument("--sintetico")
    p.add_argument("--entrada")
    p.add_argument("--manual")
    p.add_argument("--restrito")
    p.add_argument("--em", required=True)
    p.add_argument("--catalogo")
    p.add_argument("--reler", action="store_true")
    return p.parse_args(argv)


def main(argv=None) -> int:
    a = argumentos(argv)
    try:
        resumo = rodar(destino_local(a.destino), sintetico_sp=a.sintetico,
                       entrada=a.entrada, manual=a.manual, restrito=a.restrito, em=a.em, catalogo_pasta=a.catalogo,
                       reler=a.reler)
    except (ValueError, OSError, tabelas_pessoas.ErroDoDestino) as e:
        print(f"CARGA: falhou ({type(e).__name__})", file=sys.stderr)
        return 2
    print(json.dumps(resumo, ensure_ascii=False, indent=1))
    if "falha" in resumo:
        print(f"CARGA: falhou ({resumo['falha']})", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""A carga das tabelas de pessoas (M26, frentes 1c e 3b; arquitetura §7, partes 2, 4, 5, 8 e 11).

Peça da **Plataforma**: roda sem sessão aberta, com a credencial da empresa, por um destino (`adaptadores/`). Na
ordem, e cada parte falha sem esconder a outra (a falha vai ao resumo só com o tipo):
1. `preparar`: cria as tabelas que não existem (e falha na de outro dono, ou de uma versão anterior, sem apagar);
2. o catálogo: as linhas de `behavior_catalog` desta versão, em toda rodada, como a fonte `catalogo`;
3. **o cadastro** (parte 2, com `cadastro`): o sal do ambiente, as pessoas no escopo, as linhas de `person` (§6.1) e
   os pedidos de apagar (o módulo não tem aceite). Quem pediu para apagar sai das quatro individuais, também das rodadas anteriores, e o pedido fica em
   `deletion_log`, sem de quem era. Sem cadastro que se leia, nada é coletado nem carregado (o padrão
   é fechado), e o `--manual` sem cadastro falha antes de ler (B4). A limpeza do histórico da plataforma segue o
   registro, e não o cadastro: toda rodada a refaz até confirmar o expurgo (`limpar_pendentes`, B2-b.2);
4. **a coleta** (parte 4, com `fontes` e o cadastro). Fase 3: sem `fontes` dadas, a fonte sai da configuração
   (`config["telemetria"]`: o adaptador de telemetria e, no genérico, o mapeamento; `fontes/configuracao.py`), e a
   listagem é só das identidades do cadastro. Para cada fonte, `fontes.interface.coletar` na janela que vai da
   marca dela (`coleta:<NOME>`) a `fechadas_ate` = `carregado_em` − 24 horas. A conversa já julgada com o mesmo par
   (`versao_juiz`, `versao_catalogo`) é pulada. O `rejulgar` não pula e recua a coleta a `janela_dias`, sem a marca:
   o que a fonte ainda guarda volta ao juiz, e o mês com versões misturadas sai `mista` nos agregados. Qualquer exceção do adaptador vira a falha da
   fonte, com o tipo e um texto fixo (F3 da 7a: nunca a mensagem, que pode trazer a identidade), e a marca não anda;
5. **o teto e o orçamento** (parte 5): no máximo `teto_por_pessoa` conversas por pessoa, pela ordem do `conversa_id`
   (que já é um HMAC: determinístico e sem viés de data), e no máximo `orcamento_conversas` na rodada. Para sem erro
   e conta o que ficou de fora. O que sobra vai, mascarado, a `<restrito>/conversas/<dia>/`, para o juiz;
   **o juiz sem sessão** (fase 4, só com `modelo.modo: api`): as conversas do restrito que ainda não estão na tabela
   com o par de versões vão ao `modelo_juiz` (o dossiê inline, a resposta em JSON conferida como na sessão, a segunda
   leitura), até o `orcamento_tokens_juiz`; as consolidadas entram como a fonte `juiz`, incremental, e o uso vai ao
   custo, na etapa `juiz`. No modo `sessao` (o padrão), nada muda: o juiz é o da sessão, e a carga vem pelo `--manual`;
6. as fontes de consolidados, cada uma com uma marca: o **sintético** (`--sintetico S:P`), a **entrada** (`--entrada`,
   que substitui o que trouxe antes, C1) e o **manual** (`--manual <pasta>`: os `consolidado-pessoa/1` que a sessão
   da orquestradora exportou, carregados pelo mesmo caminho da entrada, mas incrementais: nada sai). Com cadastro, só
   entra a conversa de quem está no cadastro (a outra vai às recusadas como `fora_do_cadastro`), e o time vem dele.
   D115: a **prática** (`pratica`, `pratica.py`), o que o plugin publicou na branch da prática do registro, também
   incremental, com a marca no commit da ponta; a dona do projeto entra pelo cadastro ou pela lista fechada da ponte
   de teste, e sem nenhum dos dois nada é lido. D116 (2): com o cadastro e o restrito, a descoberta do fecho da mesma
   ponta (`descoberta/`) espera em `<restrito>/fecho/` a próxima rodada da descoberta, que a leva ao classificador;
7. o nível observado de cada pessoa que entrou, calculado **sobre o que a tabela tem**;
8. **a retenção** (parte 11), antes da descoberta: apaga do armazenamento restrito as pastas `<dia>` vencidas
   (`retencao`, padrões de 30 dias para as conversas e 7 para as consultas) e as rodadas da descoberta cuja conversa
   mais antiga passou do prazo das conversas (J1 da 7a). A data sai do nome da pasta, nunca do relógio do arquivo;
   e, com o restrito e o cadastro, **a descoberta** (3e, `descoberta.py`): a rodada aberta avança até onde der, ou
   abre uma com as conversas que chegaram desde a última amostra (`_parte_descoberta`);
9. **os agregados** (parte 8): recalculados sempre das individuais (`destino.individuais()`), no mês do `em` e no
   anterior, e gravados por `gravar_agregados`, que troca as linhas desses meses: o apagar reflete no painel;
10. o custo (`custo_rodada.py`, D106 e Y1 da 7a): a rodada soma ao total do mês, no restrito, e só os meses que
   fecham agora vão a `load_cost`; e a semântica (`semantica/`), aplicada pelo destino.

Fora da rodada, **`consulta_individual`**: só com o pedido completo, grava o acesso antes de ler, e falha fechada.

O resumo só tem contagens: nenhum `pessoa_id`, nenhuma conversa, nenhum valor de linha.

Linha de comando local (o dublê, um adaptador de `adaptadores/` que grava num arquivo; a carga na plataforma é
`adaptadores/<plataforma>_job.py`):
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
FONTE_JUIZ = "juiz"  # fase 4: o que o juiz sem sessão julgou nesta carga, incremental como o manual
PREFIXO_COLETA = "coleta:"
VERSAO_JUIZ = "pessoas-1.0"  # a do motor da 1d (`juiz_pessoas.versao_juiz`)
FECHADA_HA = dt.timedelta(hours=24)
PADROES = {"teto_por_pessoa": 20, "orcamento_conversas": None, "janela_dias": 30,
           # D117: `textos_dias`, a retenção da evidência e da justificativa na `person_behavior_observation`, pelo
           # `day` da conversa (a linha, com os códigos, fica). 180 dias por padrão (decisão do produto, 2026-11-25)
           "retencao": {"conversas_dias": 30, "consultas_dias": 7, "textos_dias": 180},
           "folga_dias": custo_rodada.preco.FOLGA_DIAS, "limiar_divergencia": custo_rodada.preco.DIVERGENCIA,
           # 3e: a configuração da descoberta (`termos_proibidos` e o endurecimento dos níveis de risco) e o orçamento
           # em tokens do modo automático, pela carga inteira da descoberta, somados os quatro passos (nulo, sem teto;
           # crítica da fase 7: antes valia por passo). Quando acaba, a rodada espera a carga seguinte
           "descoberta": None, "orcamento_tokens_descoberta": None,
           # fase 3: onde está a telemetria ({adaptador, parametros, mapeamento}); nulo, nenhuma fonte de conversa
           "telemetria": None,
           # fase 4: o modelo pela conta da empresa (`modelo.conferir_config`: o `modo`, `sessao` ou `api`, o provedor
           # e a parte dele, a variável da credencial, os juízes e o orçamento do juiz)
           "modelo": None,
           # fase 5 (decisão 4 do prompt do repositório; D117, D118): a chave dos textos individuais, o trecho
           # (`evidencia`) e o porquê (`justificativa`) de cada ocorrência, nas duas `TABELAS_COM_TEXTO`. Ligada aqui;
           # desligada (`False`) quando a Instalação promete só números somados, como o BEP: os dois saem nulos, e o
           # que já estava gravado vira nulo na rodada
           "textos_individuais": True,
           # fase 7 ("limpar e atrasar"): os dias, depois do fim de um mês, em que o agregado dele ainda se republica
           # com dado novo; passado isso, o mês fechado congela (`meses_a_publicar`). 7 por padrão: cobre a conversa
           # que chega atrasada, e o apagar nunca republica sozinho
           "congela_mes_dias": 7,
           # o idioma das saídas (`textos.IDIOMAS`); o `en` é aceito e cai no `pt` enquanto não houver tradução
           "idioma": textos_mod.PADRAO}
_DIA = re.compile(r"\d{4}-\d{2}-\d{2}")
_REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
_HEX64 = re.compile(r"[0-9a-f]{64}")
ACESSOS = tabelas_pessoas.ACESSOS
# `julgamentos/<dia>/<pessoa_id>/`: a pasta de trabalho do juiz no modo manual (o dossiê com os eventos mascarados e
# o achado), com o prazo das conversas (pessoas-5 da auditoria 0.12.2). D116 (2): `fecho/<dia>/<pessoa_id>/`, a
# descoberta do fecho que chegou pela prática e espera a próxima rodada, também com o prazo das conversas
PARTES_DO_RESTRITO = ("conversas", "consultas", "julgamentos", "fecho")
# a chave do pedido da consulta individual; na linha do registro, a coluna é `tables_read`
TABELAS_LIDAS = "tabelas_lidas"
FALHA_DA_FONTE ="a fonte falhou; a mensagem do adaptador não é mostrada, porque pode trazer um identificador"


class ConsultaRecusada(Exception):
    """A consulta individual não roda: o pedido não está completo. Nada foi lido."""


def agora_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def semente_e_pessoas(texto: str) -> tuple[int, int]:
    """`S:P` → (semente, pessoas), com as duas partes inteiras e pessoas de 1 a 1000."""
    try:
        s, p = (int(x) for x in str(texto).split(":"))
    except ValueError:
        raise ValueError("--sintetico deve ser semente:pessoas, dois inteiros") from None
    if not 1 <= p <= 1000:
        raise ValueError("--sintetico: pessoas de 1 a 1000")
    return s, p


def sintetico_partes(texto: str) -> tuple[int, int, int | None]:
    """`S:P` ou `S:P:M` → (semente, pessoas, meses ou None). D118: com `M` (1 a 12), a janela é de `M` meses inteiros
    e as conversas por pessoa crescem com ela; sem `M`, tudo como antes."""
    partes = str(texto).split(":")
    if len(partes) != 3:
        return (*semente_e_pessoas(texto), None)
    s, p = semente_e_pessoas(":".join(partes[:2]))
    try:
        m = int(partes[2])
    except ValueError:
        raise ValueError("--sintetico deve ser semente:pessoas ou semente:pessoas:meses, inteiros") from None
    if not 1 <= m <= sintetico.MESES_MAXIMOS:
        raise ValueError(f"--sintetico: meses de 1 a {sintetico.MESES_MAXIMOS}")
    return s, p, m


def conversas_max_dos_meses(meses: int | None) -> int:
    """8 conversas por pessoa nos 3 meses de sempre; com mais meses, na mesma proporção."""
    return 8 if meses is None else max(8, -(-8 * meses // 3))


def precisa_de_sal(cadastro, pratica) -> bool:
    """Se a rodada tem pessoa a pseudonimizar: o cadastro (as pessoas, os pedidos de apagar e a coleta das fontes, que
    só roda com ele) ou a prática. O sintético usa o sal fictício dele; a entrada e o manual já chegam pseudonimizados."""
    return cadastro is not None or bool(pratica)


def _reter_textos(destino, cfg: dict, carregado_em: str) -> int:
    """D117 e D118: a retenção da evidência e da justificativa, pelo dia da conversa (só os textos; a linha fica)."""
    limite = (dt.date.fromisoformat(carregado_em[:10])
              - dt.timedelta(days=cfg["retencao"]["textos_dias"])).isoformat()
    return destino.limpar_textos(limite)


def _descoberta_sintetica(destino, linhas: list[dict], cfg: dict, carregado_em: str) -> dict:
    """D118: a descoberta das pessoas fictícias (`descoberta_sintetica`), só num destino sem descoberta de verdade:
    sem o armazenamento restrito e sem o cadastro (aa, ponto 5: nunca no cadastro fechado, que é uma rodada de verdade
    que falhou). Os textos passam pela mesma conferência da consolidação (máscara, termos e S2). Só contagens."""
    estado, ocorrencias = descoberta_sintetica.gerar(linhas, sintetico.SAL, carregado_em)
    pessoas_time = {p["person_id"]: p.get("team_id") for p in destino.individuais()["person"]}
    criticos = descoberta.tipos_criticos(cfg.get("descoberta"))
    riscos = {o["variation_id"]: descoberta.riscos_da_linha(estado, o, None) for o in ocorrencias}
    termos = descoberta.termos_proibidos(sorted({t for t in pessoas_time.values() if t}), cfg.get("descoberta"))
    textos = descoberta.textos_da_descoberta(ocorrencias, riscos, termos, criticos)
    if not cfg["textos_individuais"]:
        textos["desligados"] = tabelas_pessoas.sem_textos(ocorrencias)
    destino.gravar_ocorrencias_descoberta(ocorrencias)
    publicado = descoberta.publicar(destino, estado, pessoas_time, cfg.get("descoberta"), sal=sintetico.SAL,
                                    hoje=carregado_em[:10], congela_dias=cfg["congela_mes_dias"])
    return {"ocorrencias": len(ocorrencias), "textos": textos, **publicado}


def _linhas_jsonl(conteudo: bytes) -> list:
    """A linha que não é JSON vira None, e a conferência a recusa (`nao_e_objeto`); as linhas em branco saem antes."""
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
    """(marca, linhas) de um consolidado."""
    conteudo = Path(arquivo).read_bytes()
    return tabelas_pessoas.marca_de(conteudo), _linhas_jsonl(conteudo)


def ler_manual(pasta) -> tuple[str, list]:
    """(marca, linhas) dos `consolidado-pessoa/1` de uma pasta (`*.jsonl`, na ordem do nome). A marca é a do
    conteúdo de todos, na mesma ordem: a mesma pasta, a mesma marca."""
    arquivos = sorted(Path(pasta).glob("*.jsonl"))
    if not arquivos:
        raise ValueError("--manual: a pasta não tem nenhum consolidado (*.jsonl)")
    conteudos = [a.read_bytes() for a in arquivos]
    return tabelas_pessoas.marca_de(b"\n".join(conteudos)), [l for c in conteudos for l in _linhas_jsonl(c)]


def textos_da_ocorrencia(ocorrencias: list[dict], termos) -> dict[str, int]:
    """D117: a `evidence` e a `rationale` de cada linha de `person_behavior_observation` passam de novo pela máscara
    (o que ela troca sai trocado) e pela conferência dos termos proibidos (o texto com um termo sai nulo). Muda as linhas e
    devolve só as contagens."""
    conta = {"mascarados": 0, "nulos_por_termo": 0}
    m = mascara.Mascara()
    for o in ocorrencias:
        for campo in tabelas_pessoas.CAMPOS_DE_TEXTO:
            t = o.get(campo)
            if not isinstance(t, str) or not t.strip():
                o[campo] = None
                continue
            limpo = m.texto(t)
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
    c["modelo"] = modelo_mod.conferir_config(c["modelo"])
    if c["orcamento_tokens_descoberta"] is None:  # crítica da fase 7: o do arquivo do modelo, quando o de topo falta
        c["orcamento_tokens_descoberta"] = c["modelo"]["orcamento_tokens_descoberta"]
    n = c["congela_mes_dias"]
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        raise ValueError("congela_mes_dias: um inteiro de 0 em diante")
    if not isinstance(c["textos_individuais"], bool):
        raise ValueError("textos_individuais: true (o trecho e o porquê de cada ocorrência) ou false (só números)")
    if c["idioma"] not in textos_mod.IDIOMAS:
        raise ValueError(textos_mod.texto("job.config.idioma"))
    return c


def _nivel(destino, pessoas: dict[str, str | None], cat: list[dict], versao: str, em: str,
           carregado_em: str) -> dict[str, int]:
    """Grava o nível observado de cada pessoa (`{pessoa_id: time_id}`) e devolve a contagem por situação."""
    por_pessoa: dict[str, list] = {p: [] for p in pessoas}
    conversas: dict[str, list] = {p: [] for p in pessoas}
    for o in destino.ocorrencias(sorted(pessoas)):
        por_pessoa.setdefault(o["person_id"], []).append(o)
    for c in destino.conversas(sorted(pessoas)):  # a janela conta pela judged_conversation, como na sessão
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


# ------------------------------------------------------------------------------------------------ parte 2

def pedido_id(pessoa_id: str, pedido_em: str, sal) -> str:
    """N1 da 7a: o mesmo pedido, o mesmo id (32 hexadecimais), por HMAC com o sal do pseudônimo e um rótulo à parte,
    do dia do pedido de apagar (o `apagar` do cadastro). Sem o sal, não se volta do id à pessoa."""
    chave = sal if isinstance(sal, bytes) else str(sal).encode("utf-8")
    return hmac.new(chave, f"exclusao|{pessoa_id}|{pedido_em}".encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def apagar_do_restrito(restrito: Path, pessoa_ids) -> int:
    """Tira do armazenamento restrito as pastas das pessoas (`<parte>/<dia>/<pessoa_id>`), nas conversas e nas
    consultas, antes da retenção. Devolve quantas pastas saíram."""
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
    """(resumo, ligação, {pessoa_id: time_id} de quem está no cadastro sem pedido de apagar, quem pediu para apagar,
    os `pedido_id` do cadastro). Grava `person` e aplica o apagar, em toda rodada enquanto o pedido estiver no
    cadastro (rodar de novo não acha nada)."""
    do_cadastro = cadastro_mod.conferir(cadastro.ler())
    origem = getattr(cadastro, "origem", cadastro_mod.ORIGEM)
    destino.gravar_pessoas(cadastro_mod.pessoas(do_cadastro, sal, carregado_em, origem))
    ligacao = cadastro_mod.Ligacao(do_cadastro)
    no_cadastro = {contrato.pessoa_id(a["identidade"], sal): a["time_id"] for a in do_cadastro
                   if ligacao.canonica(a["identidade"]) is not None}
    pedidos = [dict(p, pedido_id=pedido_id(p["pessoa_id"], p["pedido_em"], sal))
               for p in cadastro_mod.pedidos_de_apagar(do_cadastro, sal)]
    apagar = {p["pessoa_id"] for p in pedidos}
    apagados = destino.apagar_pessoas(pedidos, carregado_em) if pedidos else 0
    pastas = apagar_do_restrito(restrito, apagar) if restrito is not None and apagar else 0
    rodadas = 0
    if restrito is not None and apagar:  # os totais do mês ainda abertos guardam quem foi ao juiz (3b-custo)
        custo_rodada.tirar_pessoas(restrito, apagar)
        # 3e: a amostra acumulada dos alertas e a rodada da descoberta ainda não consolidada que tem conversa delas
        rodadas = descoberta.tirar_pessoas(restrito, apagar)
    return ({"pessoas": len(do_cadastro), "no_escopo": len(no_cadastro), "pedidos_de_apagar": len(pedidos),
             "pedidos_de_apagar_executados": apagados, "pastas_do_restrito_apagadas": pastas,
             "rodadas_da_descoberta_descartadas": rodadas},
            ligacao, no_cadastro, apagar, {p["pedido_id"] for p in pedidos})


# ------------------------------------------------------------------------------------------------ partes 4 e 5

def aplicar_teto(conversas: list[dict], teto: int, orcamento: int | None) -> tuple[list[dict], int, int]:
    """(as que ficam, fora pelo teto, fora pelo orçamento). Por pessoa, as primeiras `teto` pela ordem do
    `conversa_id`; depois, as primeiras `orcamento` da rodada, na mesma ordem."""
    por_pessoa: dict[str, int] = {}
    ficam, fora_teto = [], 0
    for c in sorted(conversas, key=lambda c: c["conversa_id"]):
        por_pessoa[c["pessoa_id"]] = por_pessoa.get(c["pessoa_id"], 0) + 1
        if por_pessoa[c["pessoa_id"]] > teto:
            fora_teto += 1
        else:
            ficam.append(c)
    if orcamento is None or len(ficam) <= orcamento:
        return ficam, fora_teto, 0
    return ficam[:orcamento], fora_teto, len(ficam) - orcamento


def _gravar_conversa(restrito: Path, dia: str, conversa: dict) -> None:
    pasta = restrito / "conversas" / dia / conversa["pessoa_id"]  # por pessoa: o apagar tira a pasta dela
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / f"{conversa['conversa_id']}.jsonl").write_bytes(
        b"".join(json.dumps(l, ensure_ascii=False).encode("utf-8") + b"\n" for l in conversa["linhas"]))


def _parte_coleta(destino, fontes, ligacao, sal, config: dict, carregado_em: str, versao_catalogo: str,
                  restrito: Path | None, rejulgar: bool) -> tuple[dict, dict]:
    """({fonte: resumo}, custo). Uma fonte que falha não avança a marca e não para as outras."""
    agora = contrato.instante_utc(carregado_em)
    fechadas_ate = contrato.texto_utc(agora - FECHADA_HA)
    resumo, guardar = {}, []
    for fonte in fontes:
        nome = PREFIXO_COLETA + str(getattr(fonte, "NOME", "") or "sem_nome")
        # o rejulgar recua a coleta à janela inteira, como na primeira carga (auditoria 0.12.2, pessoas-7): o que a
        # fonte ainda guarda volta ao juiz; o que ela já não guarda fica com a versão antiga, e o agregado sai `mista`
        inicio = (None if rejulgar else destino.ultima_marca(nome)) \
            or contrato.texto_utc(agora - FECHADA_HA - dt.timedelta(days=config["janela_dias"]))
        try:
            conversas, r = fontes_interface.coletar(fonte, {"inicio": inicio, "fim": fechadas_ate}, ligacao, sal,
                                                    config, fechadas_ate, config.get("nomes"),
                                                    config.get("proibidos"))
        except Exception as e:  # F3: o tipo e um texto fixo; a marca não anda
            resumo[nome] = {"falha": type(e).__name__, "detalhe": FALHA_DA_FONTE}
            continue
        ja = {} if rejulgar else destino.julgadas([c["conversa_id"] for c in conversas])
        novas = [c for c in conversas if ja.get(c["conversa_id"]) != (VERSAO_JUIZ, versao_catalogo)]
        destino.gravar(nome, fechadas_ate, carregado_em, {}, r["recusadas"])
        resumo[nome] = {**{k: v for k, v in r.items() if k != "recusadas"}, "recusadas": len(r["recusadas"]),
                        "ja_julgadas": len(conversas) - len(novas)}
        guardar += novas
    ficam, fora_teto, fora_orcamento = aplicar_teto(guardar, config["teto_por_pessoa"],
                                                    config["orcamento_conversas"])
    if restrito is not None:
        for c in ficam:
            _gravar_conversa(restrito, carregado_em[:10], c)
    # o custo da rodada (3b-custo): as contagens e quem foi ao juiz, só para o k da supressão (nunca vai à tabela)
    custo = {"pessoas": sorted({c["pessoa_id"] for c in ficam}),
             "contagens": {"conversas": len(ficam), "fora_por_teto": fora_teto, "fora_por_orcamento": fora_orcamento}}
    return {"fontes": resumo, "para_o_juiz": len(ficam) if restrito is not None else 0,
            "fora_por_teto": fora_teto, "fora_por_orcamento": fora_orcamento}, custo


# ------------------------------------------------------------------------------------------------ o juiz (fase 4)

def _p_da_versao(P: Path, versao_catalogo: str) -> bool:
    """A P já consolidada, com o par de versões desta rodada: volta só pela exportação, sem chamar o modelo."""
    arq = P / jp.ARQ_RESULTADO
    if not arq.is_file():
        return False
    r = json.loads(arq.read_bytes().decode("utf-8"))
    return (r.get("versao_juiz"), r.get("versao_catalogo")) == (jp.VERSAO_JUIZ, versao_catalogo)


def _parte_juiz(destino, restrito: Path, modelo, config: dict, carregado_em: str, versao_catalogo: str,
                no_cadastro: dict, rejulgar: bool, catalogo_pasta=None,
                usos: list | None = None) -> tuple[dict, list[dict], list[dict]]:
    """Fase 4, o modo `api`: (resumo, linhas do `consolidado-pessoa/1`, uso). Julga, pelo `modelo_juiz`, as conversas
    mascaradas do restrito (`conversas/<dia>/<pessoa_id>/<conversa_id>.jsonl`) que ainda não estão na tabela com o
    mesmo par de versões, na ordem do caminho, até o `orcamento_tokens_juiz` da rodada. A P de cada uma fica em
    `julgamentos/<dia>/<pessoa_id>/<conversa_id>/`, com o prazo das conversas e no caminho do apagar: a que consolidou
    e não chegou à tabela volta só pela exportação; a marcada (`nao_terminou.txt`) com o mesmo par de versões não volta
    ao juiz, a não ser no `rejulgar` (a marca de outro par não vale). Sem credencial,
    para (`falha`), e o que já foi julgado segue para a carga. Só contagens no resumo. Crítica da fase 7: a resposta
    cortada ou recusada marca a conversa (`sem_fim`), e a que não cabe no orçamento inteiro da rodada também
    (`maior_que_o_orcamento`): nenhuma das duas volta paga a toda carga nem trava a fila. `usos` (a lista de quem
    chama) recebe o uso de cada chamada assim que ela volta: o gasto não se perde se a carga parar depois."""
    usos = [] if usos is None else usos
    inicio = len(usos)
    cm = config["modelo"]
    sistema = modelo_juiz.sistema_do_juiz(config["idioma"])
    pares = [(a.parent.parent.name, a.parent.name, a.stem, a)
             for a in sorted((restrito / "conversas").glob("*/*/*.jsonl"))
             if _DIA.fullmatch(a.parent.parent.name) and a.parent.name in no_cadastro and _HEX64.fullmatch(a.stem)]
    ja = {} if rejulgar else destino.julgadas([cid for _, _, cid, _ in pares])
    resumo = {**{s: 0 for s in modelo_juiz.SITUACOES}, "ja_julgadas": 0, "marcadas": 0, "reexportadas": 0,
              "fora_do_conversa_2": 0, "erros": 0, "tokens": 0, "chamadas": 0, "segunda_volta": 0}
    linhas = []
    orcamento = cm["orcamento_tokens_juiz"]
    for dia, pid, cid, arq in pares:
        if ja.get(cid) == (jp.VERSAO_JUIZ, versao_catalogo):
            resumo["ja_julgadas"] += 1
            continue
        P = restrito / "julgamentos" / dia / pid / cid
        # a marca só vale com o par de versões desta rodada, e não no `rejulgar` (o `julgar_conversa` refaz a P)
        if not rejulgar and modelo_juiz.marca_vale(P, versao_catalogo, orcamento):
            resumo["marcadas"] += 1
            continue
        if not rejulgar and _p_da_versao(P, versao_catalogo):
            resumo["reexportadas"] += 1
        else:
            restante = None if orcamento is None else orcamento - resumo["tokens"]
            if restante is not None and restante <= 0:
                resumo["fora_por_orcamento"] += 1
                continue
            conversa = modelo_juiz.para_conversa_2(contrato.ler_jsonl(arq), pid)
            if conversa is None:  # o que falta não se inventa: fica de fora, sem chamar o modelo
                resumo["fora_do_conversa_2"] += 1
                continue
            antes = len(usos)
            try:
                r = modelo_juiz.julgar_conversa(conversa, P, cid, modelo, restante, cm["juizes"], sistema,
                                                catalogo_pasta, orcamento_inteiro=restante == orcamento, usos=usos)
            except modelo_mod.ModeloSemCredencial as e:
                shutil.rmtree(P, ignore_errors=True)
                resumo["falha"] = type(e).__name__
                break
            except Exception:  # a conversa que não se prepara não para as outras; a mensagem pode trazer um trecho
                shutil.rmtree(P, ignore_errors=True)
                resumo["erros"] += 1
                # o que já foi gasto nela conta no orçamento (o uso já está em `usos`)
                gasto = sum(modelo_mod._gasto(u) for u in usos[antes:])
                resumo["tokens"] += gasto
                resumo["chamadas"] += sum(int(u.get("chamadas") or 0) for u in usos[antes:])
                continue
            resumo[r["situacao"]] += 1
            for k in ("tokens", "chamadas", "segunda_volta"):
                resumo[k] += r[k]
            if r["situacao"] != "consolidado":
                continue
        linhas += modelo_juiz.linhas_da_pasta(P, pid, carregado_em)
    return resumo, linhas, modelo_mod.somar_uso(usos[inicio:], modelo_juiz.ETAPA)


# ------------------------------------------------------------------------------------------------ a prática (D115)

def _parte_pratica(destino, pratica: dict, ligacao, sal, reler: bool, recusas: dict, restrito: Path | None = None,
                   apagar=(), carregado_em: str = "", fecho: dict | None = None, criticos=None) -> tuple:
    """A carga da prática, (fonte, marca, consolidado, substituir), incremental. A mesma ponta não é lida de novo (sem
    `reler`). A dona do projeto entra pelo cadastro (`ligacao`) ou, sem ele, pela lista fechada `contas`. As recusas
    por arquivo vão a `recusas[pratica]`. D116 (2): com o `restrito` (só com cadastro: sem ele, a descoberta não
    roda), a descoberta do fecho da mesma ponta vai a `<restrito>/fecho/<dia>/<pessoa_id>/`, e as contagens, a
    `fecho`."""
    origem = pratica["origem"]
    if hasattr(origem, "conferir_acesso"):  # T6c: a credencial que não enxerga a branch não vira "sem branch"
        origem.conferir_acesso()
    ponta = origem.ponta()
    marca = pratica_mod.marca(ponta)
    if not reler and destino.ultima_marca(FONTE_PRATICA) == marca:
        return FONTE_PRATICA, marca, [], False
    identidade_de = ligacao.canonica if ligacao is not None else pratica_mod.identidades_da_lista(pratica["contas"])
    # C2 da 7a (D115): com o cadastro, a conversa de antes do início da observação fica fora, como na coleta
    desde_de = ligacao.desde if ligacao is not None else None
    sal = sal if sal is not None else cadastro_mod.ler_sal()
    linhas, recusas[FONTE_PRATICA] = pratica_mod.ler(origem, identidade_de, sal, ponta, desde_de)
    if restrito is not None and fecho is not None:
        fecho.update(_guardar_fecho(restrito, *pratica_mod.ler_fecho(origem, identidade_de, sal, ponta, desde_de),
                                    apagar, carregado_em, criticos))
    return FONTE_PRATICA, marca, linhas, False


# D116 (2): em <restrito>/descoberta/, os `conversa_id` do fecho que já foram guardados. A ponta nova relê a branch
# inteira: sem a lista, a mesma conversa entraria de novo na rodada e contaria duas vezes
VISTAS_DO_FECHO = "fecho-vistas.txt"


def _dia_do_fecho(e: dict, carregado_em: str) -> str:
    """S3 da crítica do escopo da D116: o dia de uma conversa do fecho é o `dia` do arquivo (o da conversa), como o da
    pasta de coleta; nunca depois do dia em que chegou (um `dia` no futuro não estica o prazo)."""
    dia = e.get("dia")
    return min(dia, carregado_em[:10]) if isinstance(dia, str) and _DIA.fullmatch(dia) else carregado_em[:10]


def _guardar_fecho(restrito: Path, entradas: list[dict], recusas: list[str], apagar, carregado_em: str,
                   criticos=None) -> dict:
    """Guarda as conversas do fecho ainda não vistas, por pessoa (o apagar tira a pasta dela), e devolve só
    contagens. Quem pediu para apagar não entra. S2 da D116: o candidato de risco crítico (`criticos`, os da
    Instalação) não chega ao restrito; fica só no `retido_por_risco`. S3: a pasta é a do dia da conversa
    (`_dia_do_fecho`), e o prazo das conversas conta dali."""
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
    """D116 (2): (as conversas do fecho que esperam a rodada, os arquivos delas). Cada uma leva `chegou`, o dia da
    pasta (S3: o da conversa, `_dia_do_fecho`), que conta o prazo dela na rodada (`_dia_mais_antigo`)."""
    entradas, arquivos = [], []
    for a in sorted((restrito / "fecho").glob("*/*/*.json")):
        if _DIA.fullmatch(a.parent.parent.name):
            entradas.append({**json.loads(a.read_bytes().decode("utf-8")), "chegou": a.parent.parent.name})
            arquivos.append(a)
    return entradas, arquivos


# ------------------------------------------------------------------------------------------------ a descoberta

# em <restrito>/descoberta/: os `conversa_id` que já tiveram a vez na amostra (pessoas-1 da auditoria 0.12.2). Só a
# julgada (que pode sair no sorteio) e a que entrou na amostra pelo sinal ficam vistas; a que ainda não foi julgada
# volta a ser candidata na carga seguinte. A lista só guarda as que ainda estão no restrito.
VISTAS_DA_DESCOBERTA = "vistas.txt"
MARCA_DA_DESCOBERTA = "ultimo_dia.txt"  # a marca por dia de antes: só para migrar (o que ela cobria fica visto)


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
    """As conversas mascaradas que a coleta guardou (`<restrito>/conversas/<dia>/<pessoa_id>/<conversa_id>.jsonl`),
    só das pastas de dia depois de `depois_de`. O dia da conversa é o do primeiro evento com hora; sem ele, o da
    pasta."""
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
    """Quantos pedidos da etapa ainda não têm resposta em `respostas/<etapa>/`."""
    lista = (rodada / f"pedidos-{etapa}.txt").read_bytes().decode("utf-8").splitlines()
    return sum(not (rodada / "respostas" / etapa / f"{Path(l.split(chr(9), 1)[1]).stem}.json").is_file()
               for l in lista if l.strip())


def _dia_mais_antigo(rodada: Path, restrito: Path) -> dt.date:
    """O dia da pasta de coleta da conversa mais antiga da amostra da rodada, o mesmo que a parte 11 usa para apagar
    a conversa (`reter`). A conversa que a parte 11 já apagou conta como vencida, e a rodada sem amostra legível
    vence na hora (nota da 7a: falha fechado, porque não se sabe de quando é o texto dela)."""
    pasta_de = {a.stem: a.parent.parent.name for a in (restrito / "conversas").glob("*/*/*.jsonl")
                if _DIA.fullmatch(a.parent.parent.name)}
    try:
        lida = json.loads((rodada / "amostra.json").read_bytes().decode("utf-8"))
        ids = [a["conversa_id"] for a in lida] if isinstance(lida, list) else []
    except (OSError, ValueError, KeyError, TypeError):
        ids = []
    # D116 (2), S3 da 7a: o fecho da rodada conta do dia da conversa (o `dia` do arquivo), nunca depois do dia da
    # pasta `fecho/<dia>` em que esperou, como a conversa da coleta; sem dia legível, a rodada vence na hora
    chegadas = [dt.date.fromisoformat(_dia_do_fecho(e, e["chegou"])) if isinstance(e.get("chegou"), str)
                and _DIA.fullmatch(e["chegou"]) else dt.date.min for e in descoberta.ler_fecho(rodada)]
    if not ids and chegadas:
        return min(chegadas + [dt.date.fromisoformat(rodada.name)])
    if not ids:  # a rodada com amostra vazia não fica aberta: a sem amostrada sai na hora (`sem_amostra`)
        return dt.date.min
    if any(not isinstance(i, str) or i not in pasta_de for i in ids):
        return dt.date.min
    return min([dt.date.fromisoformat(d) for d in [pasta_de[i] for i in ids] + [rodada.name]] + chegadas)


def _parte_descoberta(destino, restrito: Path, sal, cat: list[dict], config: dict, carregado_em: str,
                      modelo=None, usos: list | None = None) -> tuple[dict, list]:
    """3e: (resumo, uso). Avança a rodada da descoberta aberta até onde der, ou abre uma com as conversas que chegaram
    desde a última amostra. No modo manual (sem `modelo`), cada passo grava os pedidos e para até a sessão gravar as
    respostas; a carga seguinte segue dali. Com `modelo`, os passos rodam todos na carga, e o uso vai ao custo, na
    etapa `descoberta`. A consolidação apaga a rodada (texto mascarado) e arruma os rascunhos. A rodada vencida já
    saiu no `reter`, que roda antes. Só contagens. Crítica da fase 7: o `orcamento_tokens_descoberta` vale pela carga
    inteira (os quatro passos somados); quando acaba, a rodada para e segue na carga seguinte, sem pagar de novo o que
    já tem resposta. `usos` (a lista de quem chama) recebe o uso de cada pedido assim que ele volta."""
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
        if fecho:  # D116 (2): o fecho vai à rodada que abre, sem observador nem cético (a sessão já os fez)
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
        return modelo_mod.somar_uso(usos[inicio:], "descoberta")

    for etapa in descoberta.ETAPAS:
        if not (rodada / f"pedidos-{etapa}.txt").is_file():
            if etapa == "cetico":
                descoberta.preparar_cetico(  # 3e-r1: o cético reescreve sem eles; no padrão crítico, a regra estrita
                    rodada, conversas, termos, descoberta.termos_estritos(times, config.get("descoberta")),
                    descoberta.tipos_criticos(config.get("descoberta")))
            elif etapa == "classificador":
                descoberta.preparar_classificador(rodada, conversas, cat,
                                                  descoberta.ler_estado(descoberta.arquivo_do_estado(restrito)),
                                                  termos, sal, descoberta.tipos_criticos(config.get("descoberta")))
            elif etapa == "juntar":
                descoberta.preparar_juntar(rodada)
        if modelo is not None:
            restante = None if orcamento is None else orcamento - sum(modelo_mod._gasto(u) for u in usos[inicio:])
            r = descoberta.responder_com_modelo(rodada, etapa, modelo, restante, nomes, usos=usos)
            if r["resumo"]["fora_por_orcamento"]:  # o orçamento da carga acabou: a rodada segue na próxima
                return {**resumo, "passo": f"orcamento {etapa}",
                        "pedidos_pendentes": r["resumo"]["fora_por_orcamento"]}, uso()
        else:
            # 3e-r2: a resposta que só falha no motivo longo volta à sessão uma vez
            faltam = _pendentes(rodada, etapa) or descoberta.pedir_de_novo(rodada, etapa, nomes)
            if faltam:
                return {**resumo, "passo": f"aguardando {etapa}", "pedidos_pendentes": faltam}, uso()
    resumo["consolidada"] = descoberta.consolidar(rodada, destino, descoberta.arquivo_do_estado(restrito), sal, nomes,
                                                  config.get("descoberta"), carregado_em,
                                                  textos_individuais=config.get("textos_individuais", True),
                                                  congela_dias=config.get("congela_mes_dias"))
    return {**resumo, "passo": "consolidada"}, uso()


# ------------------------------------------------------------------------------------------------ o custo

def _parte_custo(destino, custo, uso_do_modelo, precos, config: dict, carregado_em: str,
                 restrito: Path | None, gasto: dict | None = None) -> dict:
    """Y1: a rodada só soma ao total do mês (no restrito); a tabela recebe só os meses que fecham agora. Sem o
    restrito, nada. Só contagens no resumo. `gasto` (o do `rodar`) fica marcado assim que o uso entra no total: uma
    falha depois disso (na tabela) não o soma de novo."""
    if restrito is None:
        return {"linhas": 0, "acumulada_em": None, "meses_publicados": [], "sem_restrito": True}
    mes = None
    if custo is not None or uso_do_modelo:  # 3e: o uso da descoberta soma mesmo na rodada sem coleta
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


# ------------------------------------------------------------------------------------------------ parte 8

def meses_a_publicar(em: str, dias_novos, publicados, congela_dias: int) -> tuple[list, dict[str, str]]:
    """Fase 7 ("limpar e atrasar", decisão do dono do produto): quais dos dois meses (o anterior e o do `em`) se
    publicam nesta rodada, e por que os outros ficam. Em ordem:
    - o mês que nunca foi publicado (`publicados`, os `month` que a tabela já tem) sai: não há versão de antes para
      comparar;
    - o mês fechado há mais de `congela_dias` dias (do fim dele ao `em`) está congelado: não se republica nunca, nem
      com dado novo nem depois de um apagar;
    - o mês aberto só se republica junto com dado novo: alguma conversa gravada nesta rodada (`dias_novos`) dentro da
      janela dele (os 90 dias que terminam no fim do mês). O apagar, a troca de time e a saída do cadastro, sozinhos,
      não republicam: a conta muda na publicação seguinte, misturada com o que ela traz.
    Devolve ([as datas do fim de cada mês a publicar], {month: motivo de ficar}). A descoberta congela os meses das
    variações pela mesma regra (`congelado`, em `descoberta.publicar`)."""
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
    """Os meses que `meses_a_publicar` libera; a `company_training_focus`, sem mês e sem pessoa, em toda rodada."""
    meses, fica = meses_a_publicar(em, dias_novos, set(destino.meses_dos_agregados()), congela_dias)
    individuais = destino.individuais() if meses else None
    dados: dict[str, list] = {"company_training_focus": agregados._frentes(frentes, origem_frentes, carregado_em)}
    for mes in meses:
        for nome, linhas in agregados.calcular(individuais, cat, mes.isoformat(), carregado_em, frentes,
                                               origem_frentes).items():
            if nome != "company_training_focus":  # a frente não tem mês: já está acima
                dados.setdefault(nome, []).extend(linhas)
    destino.gravar_agregados([m.isoformat() for m in meses], dados)
    return {"meses": [m.isoformat() for m in meses], "meses_que_ficaram": fica,
            "linhas": {n: len(v) for n, v in sorted(dados.items())}}


# ------------------------------------------------------------------------------------------------ parte 11

def reter(restrito: Path, hoje: str, retencao: dict) -> dict[str, int]:
    """Apaga as pastas `<restrito>/<parte>/<AAAA-MM-DD>` mais velhas que o prazo da parte. A data é a do nome da
    pasta; o que não tem nome de dia fica (e não é contado). Antes, as rodadas da descoberta cuja conversa mais antiga
    passou do prazo das conversas (J1 da 7a): o texto mascarado da rodada não dura mais que a conversa de origem, e
    sai aqui também quando a descoberta não roda (cadastro fechado, descoberta desligada)."""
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


# ------------------------------------------------------------------------------------------------ a rodada

def _guardar_uso_da_falha(gasto: dict) -> None:
    """Crítica da fase 7: a carga parou numa exceção (um `ErroDoDestino` depois do juiz, ou outra) antes de o custo
    somar o uso do modelo ao total do mês. O uso que a carga gastou (o do juiz e o da descoberta) vai ao total do mês
    agora, sem pessoa nem contagem. O `uso_do_modelo` que veio de fora fica com quem chamou, que pode rodar de novo
    com ele. Uma falha aqui não troca a exceção de origem."""
    if gasto["no_custo"] or gasto["restrito"] is None or gasto["carregado_em"] is None:
        return
    usos = (modelo_mod.somar_uso(gasto["juiz"], modelo_juiz.ETAPA)
            + modelo_mod.somar_uso(gasto["descoberta"], "descoberta"))
    if not usos:
        return
    try:
        custo_rodada.acumular(gasto["restrito"], gasto["carregado_em"], [], {}, usos)
    except Exception:  # a exceção que vale é a de origem
        pass


def rodar(destino, **k) -> dict:
    """A carga inteira (`_carga`, que tem os parâmetros e o resumo). Crítica da fase 7: se uma exceção escapa depois
    de o modelo responder, o uso já gasto vai ao total do mês do custo antes de ela subir (`_guardar_uso_da_falha`)."""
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
    """A carga inteira. `pratica` (D115): {origem, contas?}, a origem da branch da prática (pelo formato da
    `Origem` da conduta) e, sem cadastro, a lista fechada {conta: identidade}. Devolve {fontes: {fonte: {marca, pulada, linhas, recusadas, motivos}}, pessoas,
    niveis: {situação: quantas}, custo, semantica: [tabelas]} e, quando rodam, `cadastro`, `coleta`, `descoberta`,
    `agregados`, `retencao` e `falhas` ({parte: tipo}). `precos` é o `precos/1` já conferido (`monitoramento.custo`),
    ou None; `uso_do_modelo`, o `uso` do `modelo.julgar_dossies` da rodada, ou None sem modelo ligado; `modelo`, o
    `modelo.Modelo` do modo automático da descoberta (sem ele, o manual). Fase 4: sem `modelo`, vale o da configuração
    (`config.modelo`, no modo `api`); e só no modo `api` o juiz roda na carga (`_parte_juiz`, a fonte `juiz`)."""
    dt.date.fromisoformat(em)  # a data inválida falha antes de qualquer gravação
    if manual and cadastro is None:  # B4 da 7a: o manual traz conversas reais; sem cadastro, nada entra
        raise ValueError("--manual exige o cadastro: sem ele, não há como saber quem está no escopo; nada foi lido")
    if pratica and cadastro is None and not (pratica.get("contas") or {}):  # D115: fecha como o manual
        raise ValueError("a prática exige o cadastro ou a lista de contas da ponte de teste; nada foi lido")
    carregado_em = carregado_em or agora_utc()
    if contrato.instante_utc(carregado_em) is None:
        raise ValueError("carregado_em deve ser uma data e hora")
    cfg = _config(config)
    idioma = fontes_configuracao.textos.idioma_de(cfg)  # o idioma fora da lista recusa antes de gravar
    # fase 3: a fonte pela configuração é montada só na parte da coleta (depois do cadastro e do expurgo): a telemetria
    # recusada para a coleta e mais nada (crítica da fase 3)
    telemetria = cfg.get("telemetria") if not fontes else None
    # pendência do sal (fase 3): o sal é lido sempre que há pessoa a pseudonimizar (o cadastro, com a coleta, ou a
    # prática), uma vez, antes de tudo; a falha fecha o cadastro (nada coletado) e a prática, sem o texto do erro
    falha_do_sal = None
    if sal is None and precisa_de_sal(cadastro, pratica):
        try:
            sal = cadastro_mod.ler_sal()
        except Exception as e:
            falha_do_sal = type(e).__name__
    # fase 4: no modo `api`, o modelo da configuração (o adaptador do provedor; nada é chamado aqui) julga e responde
    # a descoberta; o `modelo` dado (os testes, com o transporte dublê) vale no lugar dele
    if modelo is None:
        modelo = modelo_mod.ligar(cfg["modelo"])
    restrito = Path(restrito) if restrito is not None else None
    if gasto is None:
        gasto = {"juiz": [], "descoberta": [], "no_custo": False}
    gasto["restrito"], gasto["carregado_em"] = restrito, carregado_em
    destino.preparar()
    cat = catalogo.carregar(catalogo_pasta)
    versao = cat[0]["versao_catalogo"]
    # o catálogo entra em toda rodada, como fonte própria: muda de versão sem que a entrada mude
    destino.gravar(FONTE_CATALOGO, f"catalogo:{versao}", carregado_em,
                   {"behavior_catalog": catalogo.linhas_comportamento_catalogo(catalogo_pasta)}, [])
    resumo = {"fontes": {}, "pessoas": 0, "niveis": {}, "semantica": []}
    falhas: dict[str, str] = {}
    no_cadastro, ligacao, fechado, apagar, pedidos = None, None, False, set(), set()
    if cadastro is not None and falha_do_sal:  # sem o sal, nada é pseudonimizado: o cadastro fecha
        falhas["cadastro"], fechado = falha_do_sal, True
    elif cadastro is not None:
        try:
            resumo["cadastro"], ligacao, no_cadastro, apagar, pedidos = _parte_cadastro(destino, cadastro, sal,
                                                                                        carregado_em, restrito)
        except tabelas_pessoas.ErroDoDestino:
            raise
        except Exception as e:  # sem cadastro que se leia, nada é coletado nem carregado
            falhas["cadastro"], fechado = type(e).__name__, True
    # B2-b.2: a limpeza do histórico segue o registro do apagar, com ou sem cadastro, até a confirmação; B5: o pedido
    # que começou, não terminou e saiu do cadastro deixa o job falho, no fim, depois das outras partes
    resumo["expurgo"] = destino.limpar_pendentes(carregado_em, None if fechado else pedidos)
    custo = None
    if telemetria is not None and not fechado:
        try:
            fontes = fontes_configuracao.montar(telemetria, idioma=idioma)
        except Exception as e:  # a mensagem pode trazer um caminho do mapeamento: só o tipo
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
        linhas_sinteticas = sintetico.gerar(s, p, conversas_max=conversas_max_dos_meses(m), meses=m)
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
        except Exception as e:  # F3: a mensagem da origem pode trazer um caminho ou uma conta; só o tipo
            falhas[FONTE_PRATICA] = type(e).__name__
    uso_juiz: list = []
    if cfg["modelo"]["modo"] == "api" and not fechado:  # fase 4: o juiz sem sessão, sobre o que a coleta guardou
        if restrito is None or ligacao is None:
            falhas[FONTE_JUIZ] = modelo_mod.texto("job.juiz.sem_restrito", cfg["idioma"])
        else:
            try:
                resumo[FONTE_JUIZ], linhas_juiz, _ = _parte_juiz(
                    destino, restrito, modelo, cfg, carregado_em, versao, no_cadastro, rejulgar, catalogo_pasta,
                    usos=gasto["juiz"])
            except tabelas_pessoas.ErroDoDestino:
                raise
            except Exception as e:  # a mensagem pode trazer um trecho mascarado: só o tipo
                falhas[FONTE_JUIZ], linhas_juiz = type(e).__name__, []
            # crítica da fase 7: o uso sai da lista que recebe cada chamada, e não do retorno (que some na exceção)
            uso_juiz = modelo_mod.somar_uso(gasto["juiz"], modelo_juiz.ETAPA)
            if resumo.get(FONTE_JUIZ, {}).get("falha"):
                falhas[FONTE_JUIZ] = resumo[FONTE_JUIZ]["falha"]
            if linhas_juiz:
                conteudo = b"".join(json.dumps(l, ensure_ascii=False, sort_keys=True).encode("utf-8") + b"\n"
                                    for l in linhas_juiz)
                cargas.append((FONTE_JUIZ, tabelas_pessoas.marca_de(conteudo), linhas_juiz, False))
    pessoas: dict[str, str | None] = {}
    textos = {"mascarados": 0, "nulos_por_termo": 0}
    dias_novos: set = set()  # fase 7: os dias das conversas gravadas nesta rodada (o que libera um mês aberto)
    for fonte, marca, consolidado, substituir in cargas:
        if fechado and fonte != FONTE_SINTETICO:
            continue
        pulada = not reler and destino.ultima_marca(fonte) == marca
        escopo = None if fonte == FONTE_SINTETICO else no_cadastro
        dados, recusadas = tabelas_pessoas.linhas_da_carga(consolidado, carregado_em, cat, fonte, escopo)
        if not cfg["textos_individuais"]:  # a chave desligada: os dois textos saem nulos antes de qualquer conta
            textos["desligados"] = textos.get("desligados", 0) + tabelas_pessoas.sem_textos(
                dados["person_behavior_observation"])
        # D117: os dois textos, de novo pela máscara e pelos termos (os times do cadastro e os da carga)
        times = {t for t in (no_cadastro or {}).values() if t} | \
            {o["team_id_at_time"] for o in dados["person_behavior_observation"] if o["team_id_at_time"]}
        for k, v in textos_da_ocorrencia(dados["person_behavior_observation"],
                                         descoberta.termos_proibidos(sorted(times), cfg.get("descoberta"))).items():
            textos[k] += v
        # D115: a recusa de um arquivo inteiro da prática, depois das linhas (a chave da recusada é fonte, marca, linha)
        recusadas += [{"line": len(consolidado) + i, "reason": m}
                      for i, m in enumerate(recusas_da_fonte.get(fonte, []), 1)]
        # quem pediu para apagar não volta pela entrada, em nenhuma rodada enquanto o pedido estiver no cadastro
        dados = cadastro_mod.sem_as_pessoas(dados, apagar)
        if not substituir and not rejulgar:  # o manual é incremental: o par de versões já carregado não volta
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
    if restrito is not None:  # antes da descoberta: ela não avança rodada vencida nem amostra conversa vencida
        resumo["retencao"] = reter(restrito, carregado_em[:10], cfg["retencao"])
    # D117 e D118: a retenção dos textos antes da descoberta (se ela parar num erro do destino, os vencidos já saíram;
    # aa, ponto 3) e de novo depois, para o trecho gravado nesta rodada também vencer já
    vencidos = _reter_textos(destino, cfg, carregado_em)
    if restrito is not None and cadastro is not None and not fechado:  # 3e: o sal e o apagar vêm do cadastro
        try:
            # fase 7 ("limpar e atrasar"): o apagar não republica a descoberta sozinho (a diferença entre as duas
            # publicações isolaria a pessoa); a conta sem ela sai na consolidação seguinte, junto com o que ela traz
            resumo["descoberta"], _ = _parte_descoberta(destino, restrito, sal, cat, cfg, carregado_em, modelo,
                                                        usos=gasto["descoberta"])
        except tabelas_pessoas.ErroDoDestino:
            raise
        except Exception as e:  # a mensagem pode trazer um trecho mascarado: só o tipo
            falhas["descoberta"] = type(e).__name__
        # crítica da fase 7: o uso dos passos que responderam conta, mesmo quando um passo depois falha
        uso_descoberta = modelo_mod.somar_uso(gasto["descoberta"], "descoberta")
    elif linhas_sinteticas and restrito is None and cadastro is None:
        # D118: a descoberta das pessoas fictícias, só num destino sem descoberta de verdade (aa, ponto 5)
        try:
            resumo["descoberta_sintetica"] = _descoberta_sintetica(destino, linhas_sinteticas, cfg, carregado_em)
        except tabelas_pessoas.ErroDoDestino:
            raise
        except Exception as e:
            falhas["descoberta_sintetica"] = type(e).__name__
    vencidos += _reter_textos(destino, cfg, carregado_em)
    if vencidos:
        resumo["textos_vencidos"] = vencidos
    if not cfg["textos_individuais"]:
        # a chave desligada depois de a Instalação já ter gravado textos: o que ficou vira nulo, em toda rodada (a
        # linha fica, com os códigos); com histórico na plataforma, ele some no `limpar_historico`, como na retenção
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
        # fase 7: a versão de antes de cada publicação das derivadas (que podia contar quem pediu para apagar) some do
        # histórico com a retenção, em toda rodada; a limpeza nunca força a retenção a zero
        destino.limpar_historico(tabelas_pessoas.DERIVADAS_DA_PESSOA)
        resumo["historico_derivadas"] = len(tabelas_pessoas.DERIVADAS_DA_PESSOA)
    # 3e e fase 4: as etapas `descoberta` e `juiz` somam ao total do mês
    usos = list(uso_do_modelo or []) + uso_juiz + uso_descoberta
    resumo["custo"] = _parte_custo(destino, custo, usos or None, precos, cfg, carregado_em, restrito, gasto)
    resumo["semantica"] = destino.aplicar_semantica(semantica.carregar())
    if falhas:
        resumo["falhas"] = falhas
    if resumo["expurgo"].get(tabelas_pessoas.EXCLUSAO_INCOMPLETA):
        resumo["falha"] = (f"expurgo: {resumo['expurgo'][tabelas_pessoas.EXCLUSAO_INCOMPLETA]} "
                           f"{tabelas_pessoas.EXCLUSAO_INCOMPLETA} (devolva o pedido ao cadastro)")
    return resumo


# ------------------------------------------------------------------------------------------------ consulta

def conferir_pedido(pedido) -> dict:
    """O pedido da consulta individual, completo: `pessoa_id` (64 hexadecimais), `motivo` (`contestacao_a_pedido`),
    `pedido_ref`, `tabelas_lidas` (uma lista sem repetição de `TABELAS_CONSULTA`; vai à coluna `tables_read` do
    registro)
    e `leitor_ref`. Qualquer falta, ou algo a mais, recusa sem ler; o erro não traz valor."""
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
    """Grava o acesso em `individual_access_log` e só então lê; se a gravação falha, não lê. A saída
    vai a `<restrito>/consultas/<dia>/<acesso_id>.json`. Devolve {acesso_id, arquivo, linhas: {tabela: n}}."""
    pedido = conferir_pedido(pedido)
    if restrito is None:
        raise ConsultaRecusada("a consulta individual precisa do armazenamento restrito; nada foi lido")
    em = em or agora_utc()
    if contrato.instante_utc(em) is None:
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


# ------------------------------------------------------------------------------------------------ linha de comando

_DESTINO_LOCAL = re.compile(r"([a-z][a-z0-9_]{0,39}):(.+)", re.S)


def destino_local(valor: str):
    """O destino da linha de comando, `<adaptador>:<arquivo>`: o adaptador de `adaptadores/` que grava num arquivo
    local (o dublê). O nome do destino fica no adaptador, não aqui."""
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

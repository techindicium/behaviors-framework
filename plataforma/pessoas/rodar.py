"""The command line for phase 1 of the people module (M26, front 1d; `construcao-pmo/marcos/M26/1d-escopo.md`).

`selecionar` picks, programmatically, the Code sessions in which the person used BEP, and only the interactive ones
(those from `claude -p` belong to a simulated person and stay out, counted). For each one, in this order: extracts
(the meter's extractor, in strict mode), converts to `conversation/2`, masks (with the names from the local list) and
checks (the whole local list). Only then does it save, in `<saida>/conversas/<conversa_id>.jsonl`, and only the
masked version.

Privacy (D85; 7a review, P1 and P2):
  - nothing is shown on screen beyond counts per reason: not the session id, nor the file name, nor the message of an
    exception (the extractor's one carries the file name, which is the raw id);
  - a session with leftovers in the check is skipped and counted, and the run goes on. No one opens the raw session to
    find the value: the way is to add values to the list and run again;
  - the local list, the salt and the exclusion folder stay outside git.

Usage:
  python -I rodar.py selecionar --raiz <projects> --saida <fase1-local> --proibidos <json> --sal <arquivo>
                                [--excluir-pasta <pasta>]... [--de-pasta <pasta>]...
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

AQUI = Path(__file__).resolve().parent
if str(AQUI) not in sys.path:
    sys.path.insert(0, str(AQUI))
_MEDIDOR = AQUI.parents[1] / "medidor"
if str(_MEDIDOR) not in sys.path:
    sys.path.insert(0, str(_MEDIDOR))

import catalogo  # noqa: E402
import contrato  # noqa: E402
import extrator  # noqa: E402
import juiz_pessoas as jp  # noqa: E402
import mascara  # noqa: E402
import medidor_pessoas as mp  # noqa: E402
import modelo_juiz as mj  # noqa: E402
import relatorio  # noqa: E402

INTERATIVA = "cli"
COMANDO_BEP = re.compile(r"<command-name>\s*/bep:[a-z]")


# ------------------------------------------------------------------------------------------------ selecionar (select)

def perfil_da_sessao(arquivo: Path) -> tuple[bool, bool]:
    """(used BEP, is interactive), by structure only: the `Skill` call with `bep:` or a typed `/bep:`; the
    `entrypoint` of the lines. No text is kept."""
    bep = interativa = False
    for linha in arquivo.read_bytes().decode("utf-8", "replace").splitlines():
        try:
            d = json.loads(linha)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        interativa = interativa or d.get("entrypoint") == INTERATIVA
        msg = d.get("message")
        if bep or not isinstance(msg, dict):
            continue
        c = msg.get("content")
        blocos = c if isinstance(c, list) else [{"type": "text", "text": c}] if isinstance(c, str) else []
        for b in blocos:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use" and b.get("name") == "Skill" and \
                    str((b.get("input") or {}).get("skill") or "").startswith(contrato.consumer_prefix()):
                bep = True
            elif d.get("type") == "user" and b.get("type") == "text":
                t = str(b.get("text") or "")
                bep = bep or bool(COMANDO_BEP.search(t)) or bool(contrato.consumer_command().match(t))
    return bep, interativa


def ler_proibidos(arquivo) -> dict:
    """The local list (`names`, `users`, `emails`, `organizations`), each key a list of texts."""
    d = json.loads(Path(arquivo).read_bytes().decode("utf-8"))
    if not isinstance(d, dict) or set(d) - set(mascara.FORBIDDEN_KEYS) or \
            not all(isinstance(d.get(k, []), list) for k in mascara.FORBIDDEN_KEYS):
        raise SystemExit("a lista de valores proibidos deve ter só as chaves names, users, emails e organizations")
    return {k: [str(v) for v in d.get(k, [])] for k in mascara.FORBIDDEN_KEYS}


def ler_sal(arquivo) -> bytes:
    sal = Path(arquivo).read_bytes().strip()
    if not sal:
        raise SystemExit("o arquivo do sal está vazio")
    return sal


def candidatas(raiz: Path | None, de_pastas: list[Path], excluir: set[str]) -> list[Path]:
    """The `.jsonl` files in `<raiz>/*/`, without the excluded ones (by file name, without opening it), plus those of
    the given folders. The exclusion only applies to the root: the session 1 folder comes in via `--de-pasta` and is
    removed from the root via `--excluir-pasta`."""
    achados = [a for a in (sorted(raiz.glob("*/*.jsonl")) if raiz else []) if a.stem not in excluir]
    for p in de_pastas:
        achados += sorted(p.glob("*.jsonl"))
    return achados


PESSOA_N = re.compile(r"\[pessoa-(\d+)\]")


def numeros_da_mascara(antes: list[dict], depois: list[dict], nomes: list[str]) -> dict[str, int]:
    """R5-2 of 7a, numbers only: how many `[pessoa-N]` came out (and how many distinct N) and how many distinct names
    from the local list were in the conversation before the mask. A high ratio of N per list name is noise for the
    judge."""
    marcas = PESSOA_N.findall(json.dumps(depois, ensure_ascii=False))
    da_lista = sum(1 for n in nomes if mascara.check(antes, {"names": [n]}) > 0)
    return {"pessoa_n": len(marcas), "pessoa_n_distintos": len(set(marcas)), "nomes_da_lista": da_lista}


GRUPOS_DA_PARADA = ("cabecalho", "pessoa", "assistente", "ferramenta", "subagente", "outro")


def grupo_do_evento(ev: dict) -> str:
    """Where the leftover is: the person's words, the assistant's, the tool (the call, the result or the failure), what
    the subagent did inside or the rest (thinking, notification, widget, skill)."""
    if ev.get("agent_id") and ev.get("type") not in ("agente_inicio", "agente_fim"):
        return "subagente"
    tipo = ev.get("type")
    if tipo == "mensagem_pessoa":
        return "pessoa"
    if tipo == "mensagem_condutor":
        return "assistente"
    if tipo in ("ferramenta", "ferramenta_resultado", "ferramenta_falhou"):
        return "ferramenta"
    return "outro"


def diagnosticar_parada(conversa: list[dict], proibidos: dict) -> dict:
    """Orchestrator decision (c): where the check found leftovers, as counts only, with no value or position.
    {"por_categoria": {categoria: {grupo: sobras}}, "no_enxuto": sobras}. `no_enxuto` is what would remain in the
    events of the slim dossier with the excerpts (what the judge would read)."""
    grupos = {"cabecalho": [conversa[0]]}
    for ev in conversa[1:]:
        grupos.setdefault(grupo_do_evento(ev), []).append(ev)
    por_categoria = {}
    for cat in sorted(proibidos):
        so = {cat: proibidos[cat]}
        por_categoria[cat] = {g: mascara.check(grupos[g], so) for g in GRUPOS_DA_PARADA if g in grupos}
    return {"por_categoria": por_categoria, "no_enxuto": mascara.check(jp.enxugar(conversa[1:], True), proibidos)}


def preparar_uma(arquivo: Path, proibidos: dict, numeros: list | None = None,
                 paradas: list | None = None) -> tuple[list[dict] | None, str, str | None]:
    """(the masked and slim `conversation/2`, "gravada", the raw session id) or (None, the reason, None). The check applies
    to what the judge reads (`jp.enxugar` with the excerpts); the whole conversation is not saved. The raw id only
    serves the HMAC of the file name and is read before the mask. It never returns error text. For a saved
    conversation, the mask numbers go to `numeros`; for a stop by the check, the diagnosis goes to `paradas`."""
    try:
        bruta = extrator.ler_code(arquivo, estrito=True)
    except extrator.FormatoMudou:
        return None, "formato_mudou", None
    except Exception as e:  # the type only (the message may carry the raw id)
        return None, f"erro_na_extracao:{type(e).__name__}", None
    try:  # D6 of 7a: the rest of the preparation also skips and counts, by error type only
        sessao = bruta["header"]["key"]["claude_session"]
        linhas = [bruta["header"]] + bruta["events"]
        fonte = {"type": "conversa_pronta", "adapter": "arquivo", "adapter_version": extrator.VERSAO}
        conversa = contrato.convert_1_to_2(linhas, {"bep": "sim", "rung": None, "source": fonte,
                                                   "surface": "code"})
        antes = conversa
        inteira = mascara.mask_conversation(conversa, names=proibidos["names"])
        # orchestrator decision: saves and checks what the judge reads, the slim version with the excerpts
        conversa = [inteira[0]] + jp.enxugar(inteira[1:], True)
        if mascara.check(conversa, proibidos):
            if paradas is not None:
                paradas.append(diagnosticar_parada(inteira, proibidos))
            return None, "parada_pela_conferencia", None
        if contrato.validate_conversation(conversa):
            return None, "fora_do_conversa_2", None
        if numeros is not None:
            numeros.append(numeros_da_mascara(antes, conversa, proibidos["names"]))
    except Exception as e:
        return None, f"erro_no_preparo:{type(e).__name__}", None
    return conversa, "gravada", sessao


def selecionar(raiz: Path | None, saida: Path, proibidos: dict, sal: bytes, excluir_pastas: list[Path],
               de_pastas: list[Path], numeros: list | None = None,
               paradas: list | None = None) -> Counter:
    """The count per reason. Saves only what is masked and checked, by `conversa_id` (HMAC). The mask numbers of each
    saved conversation go to `numeros`, and the diagnosis of each stop to `paradas`, in order, without its name."""
    excluir = {p.stem for pasta in excluir_pastas for p in pasta.glob("*.jsonl")}
    conta: Counter = Counter()
    conta["excluidas_pela_pasta"] = sum(1 for a in (sorted(raiz.glob("*/*.jsonl")) if raiz else [])
                                        if a.stem in excluir)
    for arq in candidatas(raiz, de_pastas, excluir):
        bep, interativa = perfil_da_sessao(arq)
        if not bep:
            continue
        conta["com_o_bep"] += 1
        if not interativa:
            conta["simuladas_fora"] += 1
            continue
        conversa, motivo, sessao = preparar_uma(arq, proibidos, numeros, paradas)
        conta[motivo] += 1
        if conversa is not None:
            contrato.write_jsonl(conversa, saida / "conversas" / f"{contrato.conversation_id(sessao, sal)}.jsonl")
    return conta


# ------------------------------------------------------------------------------------------------ the run answer key

DOMINIO_CASO = "caso"
RESTO_DO_ID = re.compile(r"-[tfn][12]\b")  # the end of the case id, which states the expected verdict


def gabarito_neutro(conversas: Path, sal: bytes, mapa: Path) -> int:
    """D1 of 7a: copies the 60 conversations from `pessoas-v1` to `conversas/`, each with a neutral name (the first 12
    hex digits of the HMAC of the case id with the run salt), also in the header `claude_session`. The map
    {nome: caso}, which only `pontuar` reads, goes to `mapa`, outside git. Refuses a copy that still carries the case id."""
    if relatorio.dentro_de_git(mapa):
        raise SystemExit("o mapa dos casos fica fora de git")
    nomes = {}
    for c in mp.ler_gabarito()["casos"]:
        nome = contrato._hmac(DOMINIO_CASO, c["caso"], sal)[:12]
        linhas = contrato.read_jsonl(mp.GABARITO / c["arquivo"])
        linhas[0]["key"]["claude_session"] = f"gabarito-{nome}"
        # the case id is also in the fictitious ids (the subagents' `agent_id`, `ag-divide-t1-03`): it becomes the name
        linhas = [json.loads(json.dumps(l, ensure_ascii=False).replace(c["caso"], nome)) for l in linhas]
        bruto = json.dumps(linhas, ensure_ascii=False)
        if c["caso"] in bruto or RESTO_DO_ID.search(bruto):
            raise SystemExit("uma conversa do gabarito ainda traz o id do caso")
        contrato.write_jsonl(linhas, conversas / f"{nome}.jsonl")
        nomes[nome] = c["caso"]
    if len(nomes) != len(mp.ler_gabarito()["casos"]):
        raise SystemExit("dois casos com o mesmo nome neutro: troque o sal da rodada")
    mapa.parent.mkdir(parents=True, exist_ok=True)
    mapa.write_bytes((json.dumps(nomes, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    return len(nomes)


# ------------------------------------------------------------------------------------------------ prepare and consolidate

ARQ_DOSSIES, ARQ_SEGUNDAS = "dossies.txt", "segundas.txt"
SEM_SEGUNDA_NAO_CARREGA = "rodada sem segunda leitura: só para medição, não carrega"


def preparar_todas(conversas: Path, saida: Path, juizes: int) -> Counter:
    """One folder P per conversation (`<saida>/<nome do arquivo>/`) and the list of dossiers in `<saida>/dossies.txt`,
    with the path of each P and the dimension: it is from this list that the orchestrator builds the requests. The
    conversation is already masked."""
    conta, linhas = Counter(), []
    for arq in sorted(conversas.glob("*.jsonl")):
        P = saida / arq.stem
        for d in jp.preparar(contrato.read_jsonl(arq), P, juizes, arq.stem):
            linhas.append(f"{d.parent.name}\t{P.resolve()}")
        conta["conversas"] += 1
    conta["dossies"] = len(linhas)
    saida.mkdir(parents=True, exist_ok=True)
    (saida / ARQ_DOSSIES).write_bytes("".join(l + "\n" for l in linhas).encode("utf-8"))
    return conta


def consolidar_todas(saida: Path, fechar: bool = False, sem_segunda: str | None = None) -> Counter:
    """Consolidates each P of `saida`; the missing second readings go to `<saida>/segundas.txt`, like the dossiers.
    With `sem_segunda` (the reason), no second reading is requested (the measurement run under the cap)."""
    conta, segundas = Counter(), []
    for P in mp._pastas_p(saida):
        r = jp.consolidar(P, fechar, sem_segunda=sem_segunda)
        conta[r["situacao"]] += 1
        segundas += [f"{d}\t{P.resolve()}" for d in r[jp.SEGUNDA]]
        if sem_segunda and r["situacao"] == "consolidado":
            # 3e-r1: what was left out for lack of the second reading, for the measurement report
            fora = [o for o in jp._ler_json(P / jp.ARQ_RESULTADO)["ocorrencias"] if not o["confirmada"]]
            conta["nao_confirmadas_sem_segunda"] += len(fora)
            conta["falsos_sem_segunda"] += sum(1 for o in fora if o["veredito"] == "false")
    (saida / ARQ_SEGUNDAS).write_bytes("".join(l + "\n" for l in segundas).encode("utf-8"))
    conta["segundas_pedidas"] = len(segundas)
    return conta


# ------------------------------------------------------------------------------------------------ exportar (export)

# D117: the evidence and justification of each occurrence, and the consolidation of a P, live in `modelo_juiz.py`, the
# same path as the session-less judge (phase 4); the earlier names stay here
JUSTIFICATIVA_DO_CODIGO = mj.JUSTIFICATIVA_DO_CODIGO
_cortar = mj._cortar
textos_do_julgamento = mj.textos_do_julgamento
_textos_da_ocorrencia = mj._textos_da_ocorrencia


def exportar(saida: Path, pessoa_id: str, julgado_em: str) -> list[dict]:
    """The `person-consolidated/1` of all consolidated P of `saida` (`modelo_juiz.linhas_da_pasta`, one per P): the
    conversation row and only the confirmed occurrences, with text only in the evidence and the justification (D117;
    the conversation already came masked). The name of each P is the `conversa_id` (the HMAC); one that is not an HMAC,
    or is not complete, stays out.

    3e-r1 (orchestrator decision C): a result consolidated with `sem_segunda` is for measurement only and never loads;
    exportar refuses it entirely, and nothing goes to the tables or the dashboard."""
    linhas = []
    for P in mp._pastas_p(saida):
        try:
            linhas += mj.linhas_da_pasta(P, pessoa_id, julgado_em)
        except mj.SemSegunda:
            raise SystemExit(SEM_SEGUNDA_NAO_CARREGA) from None
    erros = contrato.validate_consolidated(linhas)
    if erros:
        raise SystemExit(f"o consolidado não passou no contrato ({len(erros)} erro(s)); nada foi gravado")
    return linhas


def relatorios(consolidado: Path, pasta: Path) -> int:
    """One 1c report per consolidated conversation, numbered in file order (the name does not carry the HMAC).
    `relatorio.gravar` refuses a folder inside git."""
    linhas = contrato.read_jsonl(consolidado)
    comps = catalogo.carregar()
    ids = list(dict.fromkeys(l["conversation_id"] for l in linhas if l["type"] == "conversa"))
    for n, cid in enumerate(ids, 1):
        texto = relatorio.relatorio_conversa([l for l in linhas if l["conversation_id"] == cid], comps, n)
        relatorio.gravar(texto, pasta / f"conversa-{n:02d}.md")
    return len(ids)


def pontuar_na_tela(saidas: list[Path], consumo: Path | None, mapa: Path | None, resultado: Path | None,
                    fora_por_custo: list[str] | None = None) -> int:
    """The `medidor_pessoas.pontuar` scoreboard and the M1 recommendation. On screen, only behavior names and numbers
    (and the ids of the answer key cases cut for cost, which are fictitious)."""
    if not saidas:
        raise SystemExit("medir --pontuar: dê ao menos uma --saida")
    raizes = {p.name: p for p in saidas}
    linhas = contrato.read_jsonl(consumo) if consumo else None
    nomes = jp._ler_json(mapa) if mapa else None
    r = mp.pontuar(raizes, mp.ler_gabarito(), consumo_linhas=linhas, mapa=nomes, fora_por_custo=fora_por_custo)
    print(f"casos: {r['casos']} (prova: {r['casos_prova']}); rodadas: {r['rodadas']}; marca: {r['marca']}")
    if r["fora_por_custo"]:
        print(f"fora da rodada por custo: {', '.join(r['fora_por_custo'])}")
    for chave, t in r["por_behavior"].items():
        p = r["por_behavior_prova"].get(chave) or {"acertos": 0, "casos": 0}
        marca = f"; medido provisório ({r['marca']}, gabarito não validado)" if chave in r["medido_provisorio"] \
            else ""
        print(f"{chave}: {t['acertos']}/{t['casos']} (prova {p['acertos']}/{p['casos']}; false errado "
              f"{t['false_errado']}, ato certo {t['ato_certo']}, sem resultado {t['sem_resultado']}){marca}")
    rec = r["recall_pre_filtro"]
    print(f"recall do pré-filtro: {rec.get('com_gatilho', 0)}/{rec.get('casos', 0)}")
    for chave, g in r["gasto"].items():
        print(f"gasto {chave}: {g['agentes']} agentes, custo {g['custo']}, espera média {g['espera_media']} s")
    if set(mp.CONFIGS) <= set(raizes):
        r["recomendacao"] = mp.recomendar(r)
        juizes = r["recomendacao"]["juizes"]
        print(f"recomendação (o dono do produto escolhe): {'nenhuma' if juizes is None else f'{juizes} juiz(es)'}; "
              f"{r['recomendacao']['porque']}")
    if resultado:
        resultado.parent.mkdir(parents=True, exist_ok=True)
        resultado.write_bytes((json.dumps(r, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    return 0


# ------------------------------------------------------------------------------------------------ the command line

def _agora() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="A fase 1 do módulo de pessoas (só contagens na tela)")
    sub = ap.add_subparsers(dest="comando", required=True)
    p = sub.add_parser("preparar")
    p.add_argument("--conversas", type=Path, required=True, help="a pasta das conversas mascaradas")
    p.add_argument("--saida", type=Path, required=True, help="a pasta da configuração (uma P por conversa)")
    p.add_argument("--juizes", type=int, choices=jp.JUIZES, required=True)
    c = sub.add_parser("consolidar")
    c.add_argument("--saida", type=Path, required=True)
    c.add_argument("--fechar", action="store_true")
    c.add_argument("--sem-segunda", metavar="MOTIVO",
                   help="consolida sem pedir a segunda leitura; os escolhidos ficam com confirmada falso e o motivo")
    e = sub.add_parser("exportar")
    e.add_argument("--saida", type=Path, required=True)
    e.add_argument("--sal", type=Path, required=True)
    e.add_argument("--pessoa", type=Path, required=True, help="um arquivo com o identificador da pessoa (uma linha)")
    e.add_argument("--arquivo", type=Path, required=True, help="onde gravar o person-consolidated/1")
    e.add_argument("--julgado-em")
    r = sub.add_parser("relatorio")
    r.add_argument("--consolidado", type=Path, required=True)
    r.add_argument("--pasta", type=Path, required=True, help="onde gravar um relatório por conversa (fora de git)")
    m = sub.add_parser("medir")
    m.add_argument("--estimar", action="store_true", help="só o previsto, antes de rodar (M4)")
    m.add_argument("--so-primeira", action="store_true", help="com --estimar, a rodada sem a segunda leitura")
    m.add_argument("--tipo-agente", choices=sorted(mp.FIXO_POR_TIPO), default=mp.TIPO_PADRAO,
                   help="com --estimar, o tipo de agente que vai rodar (o custo fixo de cada um)")
    m.add_argument("--produto-por-agente", type=int,
                   help="com --estimar, o modo calibrado: o produto medido por agente numa rodada anterior")
    m.add_argument("--saida", type=Path, action="append", default=[], help="uma pasta de configuração (repetível)")
    m.add_argument("--subagentes", type=Path, help="a pasta subagents/ da sessão que rodou os juízes")
    m.add_argument("--precos", type=Path, help="a tabela de preços (JSON com data e por_milhao)")
    m.add_argument("--consumo", type=Path, help="onde gravar o consumo, uma linha por agente (com --pontuar, lê)")
    m.add_argument("--pontuar", action="store_true",
                   help="o placar contra o gabarito pessoas-v1 nas --saida (o nome da pasta é a configuração)")
    m.add_argument("--mapa", type=Path, help="com --pontuar, o mapa dos nomes neutros (o do comando gabarito)")
    m.add_argument("--fora-por-custo", help="com --pontuar, os casos da prova cortados por custo (ids, por vírgula)")
    g = sub.add_parser("gabarito", help="as conversas do pessoas-v1 com nomes neutros, para a rodada (D1)")
    g.add_argument("--conversas", type=Path, required=True)
    g.add_argument("--sal-rodada", type=Path, required=True)
    g.add_argument("--mapa", type=Path, required=True, help="o mapa {nome: caso}, fora de git")
    m.add_argument("--resultado", type=Path, help="com --pontuar, onde gravar o placar inteiro (JSON)")
    s = sub.add_parser("selecionar")
    s.add_argument("--raiz", type=Path, help="a pasta das transcrições do Code (uma subpasta por projeto)")
    s.add_argument("--de-pasta", type=Path, action="append", default=[], help="uma pasta de `.jsonl` a mais")
    s.add_argument("--excluir-pasta", type=Path, action="append", default=[],
                   help="as sessões cujos `.jsonl` estão nesta pasta ficam fora da --raiz (pelo nome)")
    s.add_argument("--saida", type=Path, required=True)
    s.add_argument("--proibidos", type=Path, required=True)
    s.add_argument("--sal", type=Path, required=True)
    a = ap.parse_args(argv)
    if a.comando == "selecionar":
        if not a.raiz and not a.de_pasta:
            raise SystemExit("dê a --raiz ou uma --de-pasta")
        numeros: list = []
        paradas: list = []
        conta = selecionar(a.raiz, a.saida, ler_proibidos(a.proibidos), ler_sal(a.sal), a.excluir_pasta,
                           a.de_pasta, numeros, paradas)
        for motivo in sorted(conta):
            print(f"{motivo}: {conta[motivo]}")
        for i, n in enumerate(numeros, 1):  # R5-2: numbers only, without the conversation name
            print(f"conversa {i}: [pessoa-N] {n['pessoa_n']} ({n['pessoa_n_distintos']} distintos); "
                  f"nomes da lista achados {n['nomes_da_lista']}")
        for i, p in enumerate(paradas, 1):  # decision (c): counts only, with no value, position or conversation name
            partes = [f"{cat} " + ", ".join(f"{g} {n}" for g, n in grupos.items() if n)
                      for cat, grupos in p["por_categoria"].items() if any(grupos.values())]
            print(f"parada {i}: {'; '.join(partes) or 'nenhuma categoria sozinha'}; no dossiê enxuto {p['no_enxuto']}")
        return 1 if conta["parada_pela_conferencia"] else 0
    if a.comando in ("preparar", "consolidar"):
        conta = preparar_todas(a.conversas, a.saida, a.juizes) if a.comando == "preparar" else \
            consolidar_todas(a.saida, a.fechar, a.sem_segunda)
        for k in sorted(conta):
            print(f"{k}: {conta[k]}")
        return 0
    if a.comando == "exportar":
        ident = Path(a.pessoa).read_bytes().decode("utf-8").strip()
        linhas = exportar(a.saida, contrato.person_id(ident, ler_sal(a.sal)), a.julgado_em or _agora())
        contrato.write_jsonl(linhas, a.arquivo)
        print(f"conversas: {sum(l['type'] == 'conversa' for l in linhas)}")
        print(f"ocorrencias: {sum(l['type'] == 'ocorrencia' for l in linhas)}")
        return 0
    if a.comando == "gabarito":
        print(f"casos: {gabarito_neutro(a.conversas, ler_sal(a.sal_rodada), a.mapa)}")
        return 0
    if a.comando == "relatorio":
        print(f"relatorios: {relatorios(a.consolidado, a.pasta)}")
        return 0
    if a.estimar:
        r = mp.estimar(a.saida, AQUI / "juiz-pessoas.md", a.so_primeira, a.tipo_agente, a.produto_por_agente)
        print(f"subagentes, {'só a primeira leitura' if a.so_primeira else 'no pior caso'}: {r['subagentes']}")
        print(f"tokens da rodada: {r['tokens']} (teto {mp.TETO_TOKENS})")
        print(f"tokens em 3 rodadas: {r['tokens_3_rodadas']}")
        print("teto: passou, não rode" if r["passou"] else "teto: ok")
        return 2 if r["passou"] else 0
    if a.pontuar:
        return pontuar_na_tela(a.saida, a.consumo, a.mapa, a.resultado,
                               [c for c in (a.fora_por_custo or "").split(",") if c])
    if not (a.subagentes and a.precos and a.consumo):
        raise SystemExit("medir: --subagentes, --precos e --consumo (ou --estimar com --saida)")
    precos = json.loads(a.precos.read_bytes().decode("utf-8"))
    linhas = mp.consumo(a.subagentes, precos)
    contrato.write_jsonl(linhas, a.consumo)
    print(f"agentes: {len(linhas)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

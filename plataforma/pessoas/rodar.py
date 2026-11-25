"""A linha de comando da fase 1 do módulo de pessoas (M26, frente 1d; `construcao-pmo/marcos/M26/1d-escopo.md`).

`selecionar` escolhe por código as sessões do Code em que a pessoa usou o BEP, e só as interativas (as do `claude -p`
são de uma pessoa simulada e ficam fora, contadas). Para cada uma, nesta ordem: extrai (o extrator do medidor, no modo
estrito), converte ao `conversa/2`, mascara (com os nomes da lista local) e confere (a lista local inteira). Só então
grava, em `<saida>/conversas/<conversa_id>.jsonl`, e só o mascarado.

Privacidade (D85; crítica da 7a, P1 e P2):
  - nada sai na tela além de contagens por motivo: nem o id da sessão, nem o nome do arquivo, nem a mensagem de uma
    exceção (a do extrator traz o nome do arquivo, que é o id cru);
  - a sessão com sobra na conferência é pulada e contada, e a rodada segue. Ninguém abre a sessão crua para achar o
    valor: o caminho é acrescentar valores à lista e rodar de novo;
  - a lista local, o sal e a pasta de exclusão ficam fora do git.

Uso:
  python -I rodar.py selecionar --raiz <projects> --saida <fase1-local> --proibidos <json> --sal <arquivo>
                                [--excluir-pasta <pasta>]... [--de-pasta <pasta>]... [--aceite R2-2026-11-18]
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
_MEDIDOR = AQUI.parents[1] / "ferramentas" / "juiz_medidor"
if str(_MEDIDOR) not in sys.path:
    sys.path.insert(0, str(_MEDIDOR))

import catalogo  # noqa: E402
import contrato  # noqa: E402
import extrator  # noqa: E402
import juiz_pessoas as jp  # noqa: E402
import mascara  # noqa: E402
import medidor_pessoas as mp  # noqa: E402
import relatorio  # noqa: E402

ACEITE_DA_FASE_1 = "R2-2026-11-18"
INTERATIVA = "cli"
COMANDO_BEP = re.compile(r"<command-name>\s*/bep:[a-z]")


# ------------------------------------------------------------------------------------------------ selecionar

def perfil_da_sessao(arquivo: Path) -> tuple[bool, bool]:
    """(usou o BEP, é interativa), só pela estrutura: a chamada `Skill` com `bep:` ou o `/bep:` digitado; o
    `entrypoint` das linhas. Nenhum texto é guardado."""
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
                    str((b.get("input") or {}).get("skill") or "").startswith(contrato.PREFIXO_BEP):
                bep = True
            elif d.get("type") == "user" and b.get("type") == "text":
                t = str(b.get("text") or "")
                bep = bep or bool(COMANDO_BEP.search(t)) or bool(contrato.COMANDO_BEP.match(t))
    return bep, interativa


def ler_proibidos(arquivo) -> dict:
    """A lista local (`nomes`, `usuarios`, `emails`, `organizacoes`), cada chave uma lista de textos."""
    d = json.loads(Path(arquivo).read_bytes().decode("utf-8"))
    if not isinstance(d, dict) or set(d) - set(mascara.CHAVES_PROIBIDOS) or \
            not all(isinstance(d.get(k, []), list) for k in mascara.CHAVES_PROIBIDOS):
        raise SystemExit("a lista de valores proibidos deve ter só as chaves nomes, usuarios, emails e organizacoes")
    return {k: [str(v) for v in d.get(k, [])] for k in mascara.CHAVES_PROIBIDOS}


def ler_sal(arquivo) -> bytes:
    sal = Path(arquivo).read_bytes().strip()
    if not sal:
        raise SystemExit("o arquivo do sal está vazio")
    return sal


def candidatas(raiz: Path | None, de_pastas: list[Path], excluir: set[str]) -> list[Path]:
    """Os `.jsonl` de `<raiz>/*/`, sem os da exclusão (pelo nome do arquivo, sem abri-lo), e os das pastas dadas. A
    exclusão vale só para a raiz: a pasta da sessão 1 entra por `--de-pasta` e sai da raiz por `--excluir-pasta`."""
    achados = [a for a in (sorted(raiz.glob("*/*.jsonl")) if raiz else []) if a.stem not in excluir]
    for p in de_pastas:
        achados += sorted(p.glob("*.jsonl"))
    return achados


PESSOA_N = re.compile(r"\[pessoa-(\d+)\]")


def numeros_da_mascara(antes: list[dict], depois: list[dict], nomes: list[str]) -> dict[str, int]:
    """R5-2 da 7a, só números: quantos `[pessoa-N]` saíram (e quantos N distintos) e quantos nomes distintos da
    lista local estavam na conversa antes da máscara. Uma razão alta de N por nome da lista é ruído para o juiz."""
    marcas = PESSOA_N.findall(json.dumps(depois, ensure_ascii=False))
    da_lista = sum(1 for n in nomes if mascara.conferir(antes, {"nomes": [n]}) > 0)
    return {"pessoa_n": len(marcas), "pessoa_n_distintos": len(set(marcas)), "nomes_da_lista": da_lista}


GRUPOS_DA_PARADA = ("cabecalho", "pessoa", "assistente", "ferramenta", "subagente", "outro")


def grupo_do_evento(ev: dict) -> str:
    """Onde a sobra está: a fala da pessoa, a do assistente, a ferramenta (a chamada, o resultado ou a falha), o que o
    subagente fez por dentro ou o resto (pensamento, notificação, widget, skill)."""
    if ev.get("agent_id") and ev.get("tipo") not in ("agente_inicio", "agente_fim"):
        return "subagente"
    tipo = ev.get("tipo")
    if tipo == "mensagem_pessoa":
        return "pessoa"
    if tipo == "mensagem_condutor":
        return "assistente"
    if tipo in ("ferramenta", "ferramenta_resultado", "ferramenta_falhou"):
        return "ferramenta"
    return "outro"


def diagnosticar_parada(conversa: list[dict], proibidos: dict) -> dict:
    """Decisão (c) da orquestradora: onde a conferência achou sobra, só em contagem, sem valor nem posição.
    {"por_categoria": {categoria: {grupo: sobras}}, "no_enxuto": sobras}. O `no_enxuto` é o que sobraria nos eventos
    do dossiê enxuto com os trechos (o que o juiz leria)."""
    grupos = {"cabecalho": [conversa[0]]}
    for ev in conversa[1:]:
        grupos.setdefault(grupo_do_evento(ev), []).append(ev)
    por_categoria = {}
    for cat in sorted(proibidos):
        so = {cat: proibidos[cat]}
        por_categoria[cat] = {g: mascara.conferir(grupos[g], so) for g in GRUPOS_DA_PARADA if g in grupos}
    return {"por_categoria": por_categoria, "no_enxuto": mascara.conferir(jp.enxugar(conversa[1:], True), proibidos)}


def preparar_uma(arquivo: Path, proibidos: dict, aceite: str, numeros: list | None = None,
                 paradas: list | None = None) -> tuple[list[dict] | None, str, str | None]:
    """(o `conversa/2` mascarado e enxuto, "gravada", o id cru da sessão) ou (None, o motivo, None). A conferência vale
    sobre o que o juiz lê (`jp.enxugar` com os trechos); a conversa inteira não é gravada. O id cru só serve ao
    HMAC do nome do arquivo e é lido antes da máscara. Nunca devolve texto de erro. Na conversa gravada, os números
    da máscara vão a `numeros`; na parada pela conferência, o diagnóstico vai a `paradas`."""
    try:
        bruta = extrator.ler_code(arquivo, estrito=True)
    except extrator.FormatoMudou:
        return None, "formato_mudou", None
    except Exception as e:  # o tipo só (a mensagem pode trazer o id cru)
        return None, f"erro_na_extracao:{type(e).__name__}", None
    try:  # D6 da 7a: o resto do preparo também pula e conta, só pelo tipo do erro
        sessao = bruta["cabecalho"]["chave"]["sessao_claude"]
        linhas = [bruta["cabecalho"]] + bruta["eventos"]
        fonte = {"tipo": "conversa_pronta", "adaptador": "arquivo", "versao_adaptador": extrator.VERSAO}
        conversa = contrato.converter_1_2(linhas, {"bep": "sim", "degrau": None, "aceite_ref": aceite,
                                                   "fonte": fonte, "superficie": "code"})
        antes = conversa
        inteira = mascara.mascarar_conversa(conversa, nomes=proibidos["nomes"])
        # decisão da orquestradora: grava e confere o que o juiz lê, a versão enxuta com os trechos
        conversa = [inteira[0]] + jp.enxugar(inteira[1:], True)
        if mascara.conferir(conversa, proibidos):
            if paradas is not None:
                paradas.append(diagnosticar_parada(inteira, proibidos))
            return None, "parada_pela_conferencia", None
        if contrato.validar_conversa(conversa):
            return None, "fora_do_conversa_2", None
        if numeros is not None:
            numeros.append(numeros_da_mascara(antes, conversa, proibidos["nomes"]))
    except Exception as e:
        return None, f"erro_no_preparo:{type(e).__name__}", None
    return conversa, "gravada", sessao


def selecionar(raiz: Path | None, saida: Path, proibidos: dict, sal: bytes, excluir_pastas: list[Path],
               de_pastas: list[Path], aceite: str = ACEITE_DA_FASE_1, numeros: list | None = None,
               paradas: list | None = None) -> Counter:
    """A contagem por motivo. Grava só o mascarado e conferido, pelo `conversa_id` (HMAC). Os números da máscara de
    cada conversa gravada vão a `numeros`, e o diagnóstico de cada parada a `paradas`, na ordem, sem o nome dela."""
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
        conversa, motivo, sessao = preparar_uma(arq, proibidos, aceite, numeros, paradas)
        conta[motivo] += 1
        if conversa is not None:
            contrato.gravar_jsonl(conversa, saida / "conversas" / f"{contrato.conversa_id(sessao, sal)}.jsonl")
    return conta


# ------------------------------------------------------------------------------------------------ o gabarito da rodada

DOMINIO_CASO = "caso"
RESTO_DO_ID = re.compile(r"-[tfn][12]\b")  # o fim do id do caso, que diz o veredito esperado


def gabarito_neutro(conversas: Path, sal: bytes, mapa: Path) -> int:
    """D1 da 7a: copia as 60 conversas do `pessoas-v1` para `conversas/`, cada uma com um nome neutro (os 12 primeiros
    hexadecimais do HMAC do id do caso com o sal da rodada), também no `sessao_claude` do cabeçalho. O mapa
    {nome: caso}, que só o `pontuar` lê, vai a `mapa`, fora de git. Recusa a cópia que ainda traga o id do caso."""
    if relatorio.dentro_de_git(mapa):
        raise SystemExit("o mapa dos casos fica fora de git")
    nomes = {}
    for c in mp.ler_gabarito()["casos"]:
        nome = contrato._hmac(DOMINIO_CASO, c["caso"], sal)[:12]
        linhas = contrato.ler_jsonl(mp.GABARITO / c["arquivo"])
        linhas[0]["chave"]["sessao_claude"] = f"gabarito-{nome}"
        # o id do caso também está nos ids fictícios (o `agent_id` dos subagentes, `ag-divide-t1-03`): vira o nome
        linhas = [json.loads(json.dumps(l, ensure_ascii=False).replace(c["caso"], nome)) for l in linhas]
        bruto = json.dumps(linhas, ensure_ascii=False)
        if c["caso"] in bruto or RESTO_DO_ID.search(bruto):
            raise SystemExit("uma conversa do gabarito ainda traz o id do caso")
        contrato.gravar_jsonl(linhas, conversas / f"{nome}.jsonl")
        nomes[nome] = c["caso"]
    if len(nomes) != len(mp.ler_gabarito()["casos"]):
        raise SystemExit("dois casos com o mesmo nome neutro: troque o sal da rodada")
    mapa.parent.mkdir(parents=True, exist_ok=True)
    mapa.write_bytes((json.dumps(nomes, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    return len(nomes)


# ------------------------------------------------------------------------------------------------ preparar e consolidar

ARQ_DOSSIES, ARQ_SEGUNDAS = "dossies.txt", "segundas.txt"
SEM_SEGUNDA_NAO_CARREGA = "rodada sem segunda leitura: só para medição, não carrega"


def preparar_todas(conversas: Path, saida: Path, juizes: int) -> Counter:
    """Uma pasta P por conversa (`<saida>/<nome do arquivo>/`) e a lista dos dossiês em `<saida>/dossies.txt`, com o
    caminho de cada P e a dimensão: é dela que a orquestradora monta os pedidos. A conversa já está mascarada."""
    conta, linhas = Counter(), []
    for arq in sorted(conversas.glob("*.jsonl")):
        P = saida / arq.stem
        for d in jp.preparar(contrato.ler_jsonl(arq), P, juizes, arq.stem):
            linhas.append(f"{d.parent.name}\t{P.resolve()}")
        conta["conversas"] += 1
    conta["dossies"] = len(linhas)
    saida.mkdir(parents=True, exist_ok=True)
    (saida / ARQ_DOSSIES).write_bytes("".join(l + "\n" for l in linhas).encode("utf-8"))
    return conta


def consolidar_todas(saida: Path, fechar: bool = False, sem_segunda: str | None = None) -> Counter:
    """Consolida cada P de `saida`; as segundas leituras que faltam vão a `<saida>/segundas.txt`, como os dossiês.
    Com `sem_segunda` (o motivo), nenhuma segunda leitura é pedida (a rodada de medição sob o teto)."""
    conta, segundas = Counter(), []
    for P in mp._pastas_p(saida):
        r = jp.consolidar(P, fechar, sem_segunda=sem_segunda)
        conta[r["situacao"]] += 1
        segundas += [f"{d}\t{P.resolve()}" for d in r[jp.SEGUNDA]]
        if sem_segunda and r["situacao"] == "consolidado":
            # 3e-r1: o que ficou fora por falta da segunda leitura, para o relatório da medição
            fora = [o for o in jp._ler_json(P / jp.ARQ_RESULTADO)["ocorrencias"] if not o["confirmada"]]
            conta["nao_confirmadas_sem_segunda"] += len(fora)
            conta["falsos_sem_segunda"] += sum(1 for o in fora if o["veredito"] == "false")
    (saida / ARQ_SEGUNDAS).write_bytes("".join(l + "\n" for l in segundas).encode("utf-8"))
    conta["segundas_pedidas"] = len(segundas)
    return conta


# ------------------------------------------------------------------------------------------------ exportar

# D117: o veredito que o código dá (sem julgamento do modelo) leva uma justificativa fixa, e nenhuma evidência
JUSTIFICATIVA_DO_CODIGO = {
    "sem_gatilho": "Sem gatilho: a dimensão deste comportamento não apareceu na conversa; o código marcou, sem juiz.",
    "desacordo": "Desacordo: a segunda leitura não confirmou a primeira; o código marcou, sem veredito.",
}


def _cortar(texto, teto: int):
    """O texto sem espaço nas pontas e até `teto` caracteres (o corte termina em reticências); vazio vira None."""
    if not isinstance(texto, str) or not texto.strip():
        return None
    t = texto.strip()
    return t if len(t) <= teto else t[:teto - 1].rstrip() + "…"


def textos_do_julgamento(P: Path) -> dict[tuple[str, int], tuple]:
    """D117: {(behavior, n): (evidencia, justificativa)} da P, relidos dos julgamentos da primeira leitura (os que o
    `consolidar` usa), na mesma junção dele (`jp._juntar`: uma ocorrência por ato, o veredito dobrado, `n` na ordem
    do ato). A evidência é a primeira citação da ocorrência que dá o veredito (no `false`, o ato da pessoa), já
    conferida no evento pelo `validar_item`; a justificativa, o `achado` do behavior. O `resultado.json` fica sem
    texto (P4: no modo da sessão, ele mora na pasta do projeto); só a rodada, com a conversa mascarada, exporta."""
    ctx = jp._ler_json(P / jp.ARQ_CONTEXTO)
    textos = {}
    for d in ctx["dossies"]:
        arq = P / d / jp.ARQ_JULGAMENTO
        if not arq.is_file():
            continue
        for item in jp._ler_json(arq).get("julgamentos", []):
            grupos: dict[str, list[dict]] = {}
            for oc in item.get("ocorrencias", []):
                grupos.setdefault(jp._chave_do_ato(oc), []).append(oc)
            for n, ocs in enumerate(grupos.values(), 1):
                v = jp.juiz.dobrar([o["veredito"] for o in ocs])
                principal = next(o for o in ocs if o["veredito"] == v)
                cits = principal.get("citacoes") or [{}]
                textos[(item["comportamento"], n)] = (
                    _cortar(cits[0].get("trecho_literal"), contrato.EVIDENCIA_MAXIMA),
                    _cortar(item.get("achado"), contrato.JUSTIFICATIVA_MAXIMA))
    return textos


def _textos_da_ocorrencia(o: dict, textos: dict) -> dict:
    """Os dois campos D117 de uma ocorrência do resultado (só os que não são nulos)."""
    if o["julgado_por"] == "codigo":
        ev, ju = None, JUSTIFICATIVA_DO_CODIGO.get(o["motivo_na"])
    else:
        ev, ju = textos.get((o["behavior"], o["n"]), (None, None))
    return {k: v for k, v in (("evidencia", ev), ("justificativa", ju)) if v is not None}


def exportar(saida: Path, pessoa_id: str, julgado_em: str) -> list[dict]:
    """O `consolidado-pessoa/1` de todas as P consolidadas de `saida`: a linha da conversa e só as ocorrências
    confirmadas, com o texto só na evidência e na justificativa (D117; a conversa já veio mascarada). O nome de cada P é o `conversa_id` (o HMAC); a que não for um HMAC, ou não estiver
    completa, fica fora.

    3e-r1 (decisão C da orquestradora): o resultado consolidado com `sem_segunda` é só de medição e nunca carrega; o
    exportar o recusa inteiro, e nada vai para as tabelas nem para o painel."""
    linhas = []
    for P in mp._pastas_p(saida):
        if not contrato.HEX64.match(P.name) or not (P / jp.ARQ_RESULTADO).is_file():
            continue
        ctx, res = jp._ler_json(P / jp.ARQ_CONTEXTO), jp._ler_json(P / jp.ARQ_RESULTADO)
        if res.get("sem_segunda"):
            raise SystemExit(SEM_SEGUNDA_NAO_CARREGA)
        if not res["completo"]:
            continue
        base = {"esquema": contrato.ESQUEMA_CONSOLIDADO, "conversa_id": P.name, "pessoa_id": pessoa_id}
        conversa = {**base, "tipo": "conversa", "aceite_ref": ctx["aceite_ref"], "superficie": ctx["superficie"],
                    "fonte_tipo": ctx["fonte_tipo"], "adaptador": ctx["adaptador"],
                    "contexto_bep": ctx["contexto"]["bep"], "degrau": ctx["contexto"]["degrau"],
                    "eventos": ctx["eventos"], "dimensoes_com_gatilho": [d for d in jp.DIMENSOES if ctx["gatilhos"][d]],
                    "julgado_em": julgado_em, "dia": ctx["dia"], "versao_catalogo": res["versao_catalogo"],
                    "versao_juiz": res["versao_juiz"], "juizes": res["juizes"], "estado": "julgada"}
        for k in ("nivel_fonte", "idioma"):
            if ctx.get(k):
                conversa[k] = ctx[k]
        linhas.append(conversa)
        textos = textos_do_julgamento(P)
        for o in res["ocorrencias"]:
            if o["confirmada"]:
                linhas.append({**base, "tipo": "ocorrencia", **{k: o[k] for k in (
                    "behavior", "dimensao", "n", "veredito", "motivo_na", "clausula_id", "ref", "etapa", "conduzida",
                    "confirmada", "julgado_por")}, **_textos_da_ocorrencia(o, textos)})
    erros = contrato.validar_consolidado(linhas)
    if erros:
        raise SystemExit(f"o consolidado não passou no contrato ({len(erros)} erro(s)); nada foi gravado")
    return linhas


def relatorios(consolidado: Path, pasta: Path) -> int:
    """Um relatório da 1c por conversa do consolidado, numerados na ordem do arquivo (o nome não leva o HMAC). O
    `relatorio.gravar` recusa pasta dentro de git."""
    linhas = contrato.ler_jsonl(consolidado)
    comps = catalogo.carregar()
    ids = list(dict.fromkeys(l["conversa_id"] for l in linhas if l["tipo"] == "conversa"))
    for n, cid in enumerate(ids, 1):
        texto = relatorio.relatorio_conversa([l for l in linhas if l["conversa_id"] == cid], comps, n)
        relatorio.gravar(texto, pasta / f"conversa-{n:02d}.md")
    return len(ids)


def pontuar_na_tela(saidas: list[Path], consumo: Path | None, mapa: Path | None, resultado: Path | None,
                    fora_por_custo: list[str] | None = None) -> int:
    """O placar do `medidor_pessoas.pontuar` e a recomendação da M1. Na tela, só nomes de behavior e números (e os
    ids dos casos do gabarito cortados por custo, que são fictícios)."""
    if not saidas:
        raise SystemExit("medir --pontuar: dê ao menos uma --saida")
    raizes = {p.name: p for p in saidas}
    linhas = contrato.ler_jsonl(consumo) if consumo else None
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


# ------------------------------------------------------------------------------------------------ a linha de comando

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
    e.add_argument("--arquivo", type=Path, required=True, help="onde gravar o consolidado-pessoa/1")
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
    s.add_argument("--aceite", default=ACEITE_DA_FASE_1)
    a = ap.parse_args(argv)
    if a.comando == "selecionar":
        if not a.raiz and not a.de_pasta:
            raise SystemExit("dê a --raiz ou uma --de-pasta")
        numeros: list = []
        paradas: list = []
        conta = selecionar(a.raiz, a.saida, ler_proibidos(a.proibidos), ler_sal(a.sal), a.excluir_pasta,
                           a.de_pasta, a.aceite, numeros, paradas)
        for motivo in sorted(conta):
            print(f"{motivo}: {conta[motivo]}")
        for i, n in enumerate(numeros, 1):  # R5-2: só números, sem o nome da conversa
            print(f"conversa {i}: [pessoa-N] {n['pessoa_n']} ({n['pessoa_n_distintos']} distintos); "
                  f"nomes da lista achados {n['nomes_da_lista']}")
        for i, p in enumerate(paradas, 1):  # decisão (c): só contagens, sem valor, posição nem nome da conversa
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
        linhas = exportar(a.saida, contrato.pessoa_id(ident, ler_sal(a.sal)), a.julgado_em or _agora())
        contrato.gravar_jsonl(linhas, a.arquivo)
        print(f"conversas: {sum(l['tipo'] == 'conversa' for l in linhas)}")
        print(f"ocorrencias: {sum(l['tipo'] == 'ocorrencia' for l in linhas)}")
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
    contrato.gravar_jsonl(linhas, a.consumo)
    print(f"agentes: {len(linhas)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

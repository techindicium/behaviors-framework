"""The people judge without a session, through the company's account (phase 4; item 2 of the inventory's pending list).

In session mode, the judge is a subagent that reads the files of folder P with the read tool and stores the judgment
with the write tool. Here, inside the job, there is no session and no tool: the same folder P (`juiz_pessoas.preparar`),
the same rules and the same check, but **the dossier and the conversation go whole in the call**, and **the response
is only the judgment's JSON**, which the program checks before storing:
- **the request** (`pedido_do_dossie`): the dossier without the paths and the events file it points to, one line per
  event, in order (the "linha N do eventos.jsonl" of the errors is the N-th line there), with the whole text of each
  event;
- **the system** (`sistema_do_juiz`): the whole `juiz-pessoas.md`, with the sessionless-mode preamble in front and the
  `achado` language line at the end (from `textos/`). It is the same on every call of the run: it is the prefix the
  cache keeps;
- **the output** has a schema (`esquema_do_julgamento`, `julgamento-pessoa/1` in JSON Schema, with the dossier's
  behaviors), which the adapter asks the service for when it can; and it goes through **the same check as session
  mode** (`juiz_pessoas.validar_arquivo`: the literal excerpt in the cited event, the `false` with the person's act and
  the literal clause, the `na` with the reason), plus the dossier's `conversa`. A response that does not pass comes
  back once, with the errors (the two-round ceiling of `modelo.julgar_dossies`); one that does not pass on the second
  is not stored;
- **the second reading** is that of `juiz_pessoas.consolidar`: the behaviors it picks go to a new dossier, judged the
  same way, without the first reading in the request;
- **the usage** of each call is added up per model, in the cost's `juiz` stage (D106), without person or conversation.

`julgar_conversa` returns only the situation and counts. The masked text stays in folder P (in the restricted
storage, with the conversations' retention); `linhas_da_pasta` builds the `person-consolidated/1` of the consolidated
P, with the evidence and the justification (D117), along the same path as session mode's `rodar.exportar`.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import catalogo
import contrato
import juiz_pessoas as jp
import modelo as modelo_mod

ETAPA = "juiz"
SITUACOES = ("consolidado", "recusado", "falhou", "fora_por_orcamento", "nao_terminou", "sem_fim",
             "maior_que_o_orcamento")
# the P that did not finish for a reason that repeats (the response out of format twice, the consolidation that does
# not close) gets this mark and does not go back to the judge in the next run: the cost does not repeat on every load.
# The mark keeps the pair (`versao_juiz`, `versao_catalogo`) and only holds with it (`marca_vale`): with a new catalog
# or judge, or on the job's `rejulgar`, the conversation goes back to the judge (phase 4 critique). Phase 7 critique:
# also the response the service charged for and is of no use (cut at the token limit or refused: `sem_fim`) and the
# conversation that did not fit in the run's whole budget (`maior_que_o_orcamento`); this one keeps the budget and
# comes back when the run has a bigger one (or none)
MARCA_NAO_TERMINOU = "nao_terminou.txt"
MARCADAS = ("recusado", "nao_terminou", "sem_fim", "maior_que_o_orcamento")
_SEM_CAMINHO = ("eventos", "resto", "faixas", "partes", "saida", "volta")

PREAMBULO = """# Modo sem sessão

Você roda dentro de um job, sem ferramentas. Valem as regras do texto abaixo, com estas trocas:
- **não há arquivos para ler nem para gravar:** o dossiê e o arquivo de eventos inteiro vêm nesta mensagem, na seção
  "O arquivo de eventos", uma linha por evento, na ordem, cada uma com o texto inteiro (nenhuma tem `continua`);
- **a resposta é só o objeto JSON do julgamento** do passo 4, sem cercas de código, sem texto antes nem depois. Não
  responda `ok <n>`;
- **a volta de correção** vem na mesma mensagem, depois do pedido, com os erros: responda o julgamento inteiro de novo,
  corrigindo só o que os erros apontam;
- na segunda leitura, o dossiê traz só os behaviors a ler de novo, e a primeira leitura não vem.

---

"""


def _ler_json(p: Path):
    return json.loads(p.read_bytes().decode("utf-8-sig"))


def sistema_do_juiz(idioma: str = modelo_mod.IDIOMA_PADRAO) -> str:
    origem = next(p for p in jp.PEDIDO_ORIGEM if p.is_file())
    return (PREAMBULO + origem.read_bytes().decode("utf-8").replace("\r\n", "\n").rstrip() + "\n\n## O idioma\n\n"
            + modelo_mod.texto("modelo.juiz.idioma_do_achado", idioma) + "\n")


def _eventos_do_dossie(P: Path, dossie: dict) -> list[dict]:
    """The events of the file the dossier points to, with the whole text (the parts of the rest joined), without the
    `id` or the continuation marks: what the session judge would read through the bands."""
    partes: dict[str, list] = {}
    for l in (P / dossie["resto"]).read_bytes().decode("utf-8").splitlines():
        if l.strip():
            p = json.loads(l)
            partes.setdefault(p["ref"], []).append((p["parte"], p["texto"]))
    eventos = []
    for l in (P / dossie["eventos"]).read_bytes().decode("utf-8").splitlines():
        if not l.strip():
            continue
        e = json.loads(l)
        for k in ("continua", "resto_em", "id"):
            e.pop(k, None)
        e["texto"] = str(e.get("texto") or "") + "".join(t for _, t in sorted(partes.get(e["ref"], [])))
        eventos.append(e)
    return eventos


def pedido_do_dossie(P: Path, dossie: dict) -> str:
    sem_caminho = {k: v for k, v in dossie.items() if k not in _SEM_CAMINHO}
    linhas = [json.dumps(e, ensure_ascii=False) for e in _eventos_do_dossie(P, dossie)]
    return ("## O dossiê\n\n" + json.dumps(sem_caminho, ensure_ascii=False, indent=1)
            + "\n\n## O arquivo de eventos (eventos.jsonl), uma linha por evento, na ordem\n\n" + "\n".join(linhas)
            + "\n")


def _talvez_nulo(esquema: dict) -> dict:
    return {"anyOf": [esquema, {"type": "null"}]}


def esquema_do_julgamento(dossie: dict) -> dict:
    """The `julgamento-pessoa/1` of this dossier in JSON Schema (the subset that structured output accepts: every
    object closed, no length limits). The rest (the excerpt in the event, the clause, the act) only the program checks."""
    fechado = {"type": "object", "additionalProperties": False}
    citacao = {**fechado, "required": ["ref", "trecho_literal"],
               "properties": {"ref": {"type": "string"}, "trecho_literal": {"type": "string"}}}
    ocorrencia = {**fechado, "required": sorted(jp.CAMPOS_OCORRENCIA), "properties": {
        "responsavel": {"type": "string", "enum": ["pessoa"]},
        "veredito": {"type": "string", "enum": list(contrato.VERDICTS)},
        "ref": {"type": "string"},
        "ato_ref": _talvez_nulo({"type": "string"}),
        "clausula": _talvez_nulo({"type": "string"}),
        "motivo_na": _talvez_nulo({"type": "string", "enum": list(jp.MOTIVOS_DO_JUIZ)}),
        "citacoes": {"type": "array", "items": citacao}}}
    item = {**fechado, "required": ["comportamento", "achado", "ocorrencias"], "properties": {
        "comportamento": {"type": "string", "enum": [c["name"] for c in dossie["comportamentos"]]},
        "achado": {"type": "string"},
        "ocorrencias": {"type": "array", "items": ocorrencia}}}
    return {**fechado, "required": sorted(jp.CAMPOS_ARQUIVO), "properties": {
        "esquema": {"type": "string", "enum": [jp.ESQUEMA_JULGAMENTO]},
        "conversa": {"type": "string", "enum": [dossie["conversa"]]},
        "dimensao": {"type": "string", "enum": [dossie["dimensao"]]},
        "leitura": {"type": "string", "enum": [dossie["leitura"]]},
        "versao_catalogo": {"type": "string", "enum": [dossie["versao_catalogo"]]},
        "versao_juiz": {"type": "string", "enum": [jp.VERSAO_JUIZ]},
        "julgamentos": {"type": "array", "items": item}}}


_CERCA = re.compile(r"^```[a-z]*\s*|\s*```$")


def ler_resposta(texto) -> tuple[object, list[str]]:
    """(the object, []) or (None, [the error]). A fence around it is tolerated; anything else is not."""
    if not isinstance(texto, str):
        return None, ["a resposta não é texto"]
    try:
        return json.loads(_CERCA.sub("", texto.strip())), []
    except ValueError:
        return None, ["a resposta não é um JSON válido: responda só o objeto do julgamento"]


def validador(P: Path, dossie: dict, comps: list[dict], eventos: list[dict]):
    """The check of a response: that of `jp.validar_arquivo` (the same as session mode) and the dossier's `conversa`.
    The errors say where, never the excerpt."""
    def validar(texto) -> list[str]:
        obj, erros = ler_resposta(texto)
        if erros:
            return erros
        erros = jp.validar_arquivo(obj, comps, eventos, dossie["dimensao"], dossie["leitura"],
                                   dossie["versao_catalogo"])
        if isinstance(obj, dict) and obj.get("conversa") != dossie["conversa"]:
            erros.append("conversa deve ser a do dossiê")
        return erros
    return validar


def julgar_dossie(P: Path, arq_dossie: Path, modelo, orcamento: int | None, sistema: str,
                  catalogo_pasta=None) -> dict:
    """One dossier of P, through the model: stores the judgment only when it passes. Returns the result of
    `modelo.julgar_dossies` (summary and usage)."""
    dossie = _ler_json(arq_dossie)
    por_nome = {c["name"]: c for c in catalogo.carregar(catalogo_pasta)}
    comps = [por_nome[c["name"]] for c in dossie["comportamentos"]]
    pedido = pedido_do_dossie(P, dossie)
    validar = validador(P, dossie, comps, jp.ler_eventos(P))
    r = modelo_mod.julgar_dossies([(dossie["dimensao"], str(arq_dossie))], modelo, validar, orcamento, sistema,
                                  ler=lambda _c: pedido, esquema=esquema_do_julgamento(dossie))
    for j in r["julgados"]:
        jp._gravar_json(P / dossie["saida"], ler_resposta(j["texto"])[0])
    return r


def _fonte_do_cabecalho(cab: dict) -> dict:
    """The source of a `conversation/1` by the header's reader: the monitoring one (`monitoramento:<ferramenta>`) is the
    telemetry; the other is a ready conversation, with the adapter only when it is one on the list."""
    origem = cab.get("origin") if isinstance(cab.get("origin"), dict) else {}
    leitor = str(origem.get("reader") or "")
    if leitor.startswith("monitoramento:"):
        return {"type": "telemetria", "adapter": "telemetria", "adapter_version": origem.get("reader_version")}
    return {"type": "conversa_pronta", "adapter": leitor if leitor in contrato.ADAPTERS else None,
            "adapter_version": origem.get("reader_version")}


def para_conversa_2(linhas: list[dict], pessoa_id: str) -> list[dict] | None:
    """The conversation the collection kept (masked, in `conversation/1` or `conversation/2`) in the `conversation/2` the judge
    reads, with the folder's `pessoa_id`; None when it does not become valid (what is missing is not invented: the
    conversation is left out). The job does not know whether the conversation was with the BEP: in `conversation/1`, the
    context is `desconhecido`."""
    if not linhas or not isinstance(linhas[0], dict):
        return None
    if linhas[0].get("schema") == contrato.SCHEMA_1:
        mascara = linhas[0].get("mask")  # the mask the collection applied: the conversion does not undo it
        try:
            linhas = contrato.convert_1_to_2(linhas, {"bep": "desconhecido", "rung": None, "person_id": pessoa_id,
                                                     "source": _fonte_do_cabecalho(linhas[0])})
        except ValueError:
            return None
        if isinstance(mascara, dict):
            linhas = [{**linhas[0], "mask": mascara}] + linhas[1:]
    elif linhas[0].get("person_id") is None:
        linhas = [{**linhas[0], "person_id": pessoa_id}] + linhas[1:]
    return None if contrato.validate_conversation(linhas) else linhas


def marca_vale(P: Path, versao_catalogo: str, orcamento: int | None = None) -> bool:
    """P has the `nao_terminou.txt` mark with this run's pair of versions. The mark of another pair, or the old one
    (only the situation, without the pair), does not hold: the conversation goes back to the judge. The one of
    `maior_que_o_orcamento` only holds while the run's `orcamento` (the `orcamento_tokens_juiz`) does not exceed what it
    kept: with a bigger one, or without a ceiling, it comes back."""
    arq = P / MARCA_NAO_TERMINOU
    if not arq.is_file():
        return False
    try:
        m = json.loads(arq.read_bytes().decode("utf-8"))
    except ValueError:
        return False
    if not isinstance(m, dict) or (m.get("versao_juiz"), m.get("versao_catalogo")) != (jp.VERSAO_JUIZ,
                                                                                          versao_catalogo):
        return False
    if m.get("situacao") == "maior_que_o_orcamento":
        guardado = m.get("orcamento")
        return (orcamento is not None and isinstance(guardado, int) and not isinstance(guardado, bool)
                and orcamento <= guardado)
    return True


def julgar_conversa(linhas: list[dict], P: Path, conversa_id: str, modelo, orcamento: int | None = None,
                    juizes: int = 1, sistema: str | None = None, catalogo_pasta=None,
                    orcamento_inteiro: bool = False, usos: list | None = None) -> dict:
    """Prepares P, judges the first reading, the second one the consolidation asks for, and consolidates. Returns
    {situacao, tokens, chamadas, segunda_volta, uso}, without text. The earlier P (a run that stopped in the middle) is
    removed and redone. `ModeloSemCredencial` propagates: without a credential, nothing runs. `orcamento_inteiro`: the
    `orcamento` is that of the whole run (nothing was spent before); if it still runs out, the conversation does not fit
    in it and gets marked (`maior_que_o_orcamento`). `usos`, when given, receives the usage of each call as soon as it
    returns (the caller's is not lost in an exception)."""
    if P.exists():
        shutil.rmtree(P)
    sistema = sistema if sistema is not None else sistema_do_juiz()
    conta = {"tokens": 0, "chamadas": 0, "segunda_volta": 0}
    usos = [] if usos is None else usos
    inicio = len(usos)

    def um(arq: Path) -> str | None:
        restante = None if orcamento is None else max(orcamento - conta["tokens"], 0)
        r = julgar_dossie(P, arq, modelo, restante, sistema, catalogo_pasta)
        conta["tokens"] += r["resumo"]["tokens"]
        conta["chamadas"] += sum(u["chamadas"] for u in r["uso"])
        conta["segunda_volta"] += r["resumo"]["segunda_volta"]
        usos.extend(r["uso"])
        if r["julgados"]:
            return None
        for chave, situacao in (("fora_por_orcamento", "fora_por_orcamento"), ("sem_fim", "sem_fim"),
                                ("falhas", "falhou"), ("recusados", "recusado")):
            if r["resumo"].get(chave):
                if situacao == "fora_por_orcamento" and orcamento_inteiro and orcamento is not None:
                    return "maior_que_o_orcamento"  # not even the run's whole budget is enough: it does not come back on every load
                return situacao
        return "nao_terminou"

    def fim(situacao: str) -> dict:
        if situacao in MARCADAS:
            marca = {"situacao": situacao, "versao_juiz": jp.VERSAO_JUIZ,
                     "versao_catalogo": catalogo.versao_catalogo(catalogo_pasta)}
            if situacao == "maior_que_o_orcamento":
                marca["orcamento"] = orcamento
            P.mkdir(parents=True, exist_ok=True)
            (P / MARCA_NAO_TERMINOU).write_bytes(json.dumps(marca, sort_keys=True).encode("utf-8"))
        elif situacao != "consolidado":  # the service failure and the budget try again on the next load
            shutil.rmtree(P, ignore_errors=True)
        return {"situacao": situacao, **conta, "uso": modelo_mod.somar_uso(usos[inicio:], ETAPA)}

    for arq in jp.preparar(linhas, P, juizes, conversa_id, catalogo_pasta):
        parou = um(arq)
        if parou:
            return fim(parou)
    c = jp.consolidar(P, catalogo_pasta=catalogo_pasta)
    if c["situacao"] == jp.SEGUNDA:
        for d in c[jp.SEGUNDA]:
            parou = um(P / d / jp.SEGUNDA / jp.ARQ_DOSSIE)
            if parou:
                return fim(parou)
        c = jp.consolidar(P, catalogo_pasta=catalogo_pasta)
    return fim("consolidado" if c["situacao"] == "consolidado" else "nao_terminou")


# ------------------------------------------------------------------------------------------------ the consolidated result

# D117: the verdict the program gives (without the model's judgment) carries a fixed justification, and no evidence
JUSTIFICATIVA_DO_CODIGO = {
    "sem_gatilho": "Sem gatilho: a dimensão deste comportamento não apareceu na conversa; o código marcou, sem juiz.",
    "desacordo": "Desacordo: a segunda leitura não confirmou a primeira; o código marcou, sem veredito.",
}


def _cortar(texto, teto: int):
    """The text without surrounding spaces and up to `teto` characters (the cut ends in an ellipsis); empty becomes None."""
    if not isinstance(texto, str) or not texto.strip():
        return None
    t = texto.strip()
    return t if len(t) <= teto else t[:teto - 1].rstrip() + "…"


def textos_do_julgamento(P: Path) -> dict[tuple[str, int], tuple]:
    """D117: {(behavior, n): (evidencia, justificativa)} of P, reread from the first reading's judgments (the ones
    `consolidar` uses), with the same join as it (`jp._juntar`: one occurrence per act, the folded verdict, `n` in the
    act's order). The evidence is the first citation of the occurrence that gives the verdict (on `false`, the person's
    act), already checked in the event by `validar_item`; the justification, the behavior's `achado`. The
    `resultado.json` stays without text (P4: in session mode, it lives in the project folder); only the run, with the
    masked conversation, exports."""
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
                    _cortar(cits[0].get("trecho_literal"), contrato.MAX_EVIDENCE),
                    _cortar(item.get("achado"), contrato.MAX_RATIONALE))
    return textos


def _textos_da_ocorrencia(o: dict, textos: dict) -> dict:
    """The two D117 fields of an occurrence of the result (only the ones that are not null)."""
    if o["julgado_por"] == "codigo":
        ev, ju = None, JUSTIFICATIVA_DO_CODIGO.get(o["motivo_na"])
    else:
        ev, ju = textos.get((o["behavior"], o["n"]), (None, None))
    return {k: v for k, v in (("evidence", ev), ("rationale", ju)) if v is not None}


class SemSegunda(Exception):
    """The consolidated result without the second reading is for measurement only and never loads (3e-r1, decision C)."""


def linhas_da_pasta(P: Path, pessoa_id: str, julgado_em: str) -> list[dict]:
    """The `person-consolidated/1` of a consolidated P: the conversation row and only the confirmed occurrences, with
    text only in the evidence and the justification (D117; the conversation already came masked). P's name is the
    `conversa_id` (the HMAC); one that is not an HMAC, or is not complete, gives []. A result with `sem_segunda` fails
    (`SemSegunda`)."""
    if not contrato.HEX64.match(P.name) or not (P / jp.ARQ_RESULTADO).is_file():
        return []
    ctx, res = jp._ler_json(P / jp.ARQ_CONTEXTO), jp._ler_json(P / jp.ARQ_RESULTADO)
    if res.get("sem_segunda"):
        raise SemSegunda("rodada sem segunda leitura: só para medição, não carrega")
    if not res["completo"]:
        return []
    base = {"schema": contrato.CONSOLIDATED_SCHEMA, "conversation_id": P.name, "person_id": pessoa_id}
    conversa = {**base, "type": "conversa", "surface": ctx["superficie"],
                "source_type": ctx["fonte_tipo"], "adapter": ctx["adaptador"],
                "bep_context": ctx["contexto"]["bep"], "rung": ctx["contexto"]["degrau"],
                "events": ctx["eventos"], "triggered_dimensions": [d for d in jp.DIMENSOES if ctx["gatilhos"][d]],
                "judged_at": julgado_em, "day": ctx["dia"], "catalog_version": res["versao_catalogo"],
                "judge_version": res["versao_juiz"], "judges": res["juizes"], "status": "julgada"}
    for k, chave in (("nivel_fonte", "source_level"), ("idioma", "language")):
        if ctx.get(k):
            conversa[chave] = ctx[k]
    linhas = [conversa]
    textos = textos_do_julgamento(P)
    # the result's occurrence keys (the judge's) become the `person-consolidated/1` ones
    da_ocorrencia = (("behavior", "behavior"), ("dimensao", "dimension"), ("n", "n"), ("veredito", "verdict"),
                     ("motivo_na", "na_reason"), ("clausula_id", "clause_id"), ("ref", "ref"), ("etapa", "step"),
                     ("conduzida", "guided"), ("confirmada", "confirmed"), ("julgado_por", "judged_by"))
    for o in res["ocorrencias"]:
        if o["confirmada"]:
            linhas.append({**base, "type": "ocorrencia", **{novo: o[k] for k, novo in da_ocorrencia},
                           **_textos_da_ocorrencia(o, textos)})
    return linhas

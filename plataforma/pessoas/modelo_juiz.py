"""O juiz de pessoas sem sessão, pela conta da empresa (fase 4; a pendência 2 do inventário).

No modo de sessão, o juiz é um subagente que lê os arquivos da pasta P com o Read e grava o julgamento com o Write. Aqui,
dentro do job, não há sessão nem ferramenta: a mesma pasta P (o `juiz_pessoas.preparar`), as mesmas regras e a mesma
conferência, mas **o dossiê e a conversa vão inteiros na chamada**, e **a resposta é só o JSON do julgamento**, que o
código confere antes de gravar:
- **o pedido** (`pedido_do_dossie`): o dossiê sem os caminhos e o arquivo de eventos que ele aponta, uma linha por evento,
  na ordem (o "linha N do eventos.jsonl" dos erros é a N-ésima linha dali), com o texto inteiro de cada evento;
- **o sistema** (`sistema_do_juiz`): o `juiz-pessoas.md` inteiro, com o preâmbulo do modo sem sessão na frente e a
  linha do idioma do `achado` no fim (de `textos/`). É igual em toda chamada da rodada: é o prefixo que o cache guarda;
- **a saída** tem esquema (`esquema_do_julgamento`, o `julgamento-pessoa/1` em JSON Schema, com os behaviors do
  dossiê), que o adaptador pede ao serviço quando sabe; e passa pela **mesma conferência do modo de sessão**
  (`juiz_pessoas.validar_arquivo`: o trecho literal no evento citado, o `false` com o ato da pessoa e a cláusula
  literal, o `na` com o motivo), mais a `conversa` do dossiê. A resposta que não passa volta uma vez, com os erros (o
  teto de duas voltas do `modelo.julgar_dossies`); a que não passa na segunda não é gravada;
- **a segunda leitura** é a do `juiz_pessoas.consolidar`: os behaviors que ele escolhe vão a um dossiê novo, julgado do
  mesmo jeito, sem a primeira leitura no pedido;
- **o uso** de cada chamada é somado por modelo, na etapa `juiz` do custo (D106), sem pessoa nem conversa.

`julgar_conversa` devolve só a situação e contagens. O texto mascarado fica na pasta P (no armazenamento restrito, com
o prazo das conversas); `linhas_da_pasta` monta o `consolidado-pessoa/1` da P consolidada, com a evidência e a
justificativa (D117), pelo mesmo caminho do `rodar.exportar` do modo de sessão.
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
# a P que não terminou por um motivo que se repete (a resposta fora do formato duas vezes, o consolidar que não fecha)
# ganha esta marca e não volta ao juiz na rodada seguinte: o custo não se repete a cada carga. A marca guarda o par
# (`versao_juiz`, `versao_catalogo`) e só vale com ele (`marca_vale`): com o catálogo ou o juiz novo, ou no `rejulgar`
# do job, a conversa volta ao juiz (crítica da fase 4). Crítica da fase 7: também a resposta que o serviço cobrou e
# não serve (cortada no limite de tokens ou recusada: `sem_fim`) e a conversa que não coube no orçamento inteiro da
# rodada (`maior_que_o_orcamento`); esta guarda o orçamento e volta quando a rodada tem um maior (ou nenhum)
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
    """Os eventos do arquivo que o dossiê aponta, com o texto inteiro (as partes do resto juntadas), sem o `id` nem as
    marcas de continuação: o que o juiz da sessão leria pelas faixas."""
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
    """O `julgamento-pessoa/1` deste dossiê em JSON Schema (o subconjunto que a saída estruturada aceita: todo objeto
    fechado, sem limites de tamanho). O resto (o trecho no evento, a cláusula, o ato) só o código confere."""
    fechado = {"type": "object", "additionalProperties": False}
    citacao = {**fechado, "required": ["ref", "trecho_literal"],
               "properties": {"ref": {"type": "string"}, "trecho_literal": {"type": "string"}}}
    ocorrencia = {**fechado, "required": sorted(jp.CAMPOS_OCORRENCIA), "properties": {
        "responsavel": {"type": "string", "enum": ["pessoa"]},
        "veredito": {"type": "string", "enum": list(contrato.VEREDITOS)},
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
    """(o objeto, []) ou (None, [o erro]). A cerca de código em volta é tolerada; o resto, não."""
    if not isinstance(texto, str):
        return None, ["a resposta não é texto"]
    try:
        return json.loads(_CERCA.sub("", texto.strip())), []
    except ValueError:
        return None, ["a resposta não é um JSON válido: responda só o objeto do julgamento"]


def validador(P: Path, dossie: dict, comps: list[dict], eventos: list[dict]):
    """A conferência de uma resposta: a de `jp.validar_arquivo` (a mesma do modo de sessão) e a `conversa` do dossiê.
    Os erros dizem onde, nunca o trecho."""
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
    """Um dossiê de P, pelo modelo: grava o julgamento só quando ele passa. Devolve o resultado do
    `modelo.julgar_dossies` (resumo e uso)."""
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
    """A fonte de um `conversa/1` pelo leitor do cabeçalho: o do monitoramento (`monitoramento:<ferramenta>`) é a
    telemetria; o outro é uma conversa pronta, com o adaptador só quando ele é um da lista."""
    origem = cab.get("origem") if isinstance(cab.get("origem"), dict) else {}
    leitor = str(origem.get("leitor") or "")
    if leitor.startswith("monitoramento:"):
        return {"tipo": "telemetria", "adaptador": "telemetria", "versao_adaptador": origem.get("versao_leitor")}
    return {"tipo": "conversa_pronta", "adaptador": leitor if leitor in contrato.ADAPTADORES else None,
            "versao_adaptador": origem.get("versao_leitor")}


def para_conversa_2(linhas: list[dict], pessoa_id: str) -> list[dict] | None:
    """A conversa que a coleta guardou (mascarada, em `conversa/1` ou `conversa/2`) no `conversa/2` que o juiz lê, com
    o `pessoa_id` da pasta; None quando ela não fica válida (o que falta não é inventado: a conversa fica de fora). O
    job não sabe se a conversa foi com o BEP: no `conversa/1`, o contexto é `desconhecido`."""
    if not linhas or not isinstance(linhas[0], dict):
        return None
    if linhas[0].get("esquema") == contrato.ESQUEMA_1:
        mascara = linhas[0].get("mascara")  # a máscara que a coleta aplicou: a conversão não a desfaz
        try:
            linhas = contrato.converter_1_2(linhas, {"bep": "desconhecido", "degrau": None, "pessoa_id": pessoa_id,
                                                     "fonte": _fonte_do_cabecalho(linhas[0])})
        except ValueError:
            return None
        if isinstance(mascara, dict):
            linhas = [{**linhas[0], "mascara": mascara}] + linhas[1:]
    elif linhas[0].get("pessoa_id") is None:
        linhas = [{**linhas[0], "pessoa_id": pessoa_id}] + linhas[1:]
    return None if contrato.validar_conversa(linhas) else linhas


def marca_vale(P: Path, versao_catalogo: str, orcamento: int | None = None) -> bool:
    """A P tem a marca `nao_terminou.txt` com o par de versões desta rodada. A marca de outro par, ou a antiga (só a
    situação, sem o par), não vale: a conversa volta ao juiz. A de `maior_que_o_orcamento` só vale enquanto o
    `orcamento` da rodada (o `orcamento_tokens_juiz`) não passa do que ela guardou: com um maior, ou sem teto, volta."""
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
    """Prepara P, julga a primeira leitura, a segunda que o consolidar pedir, e consolida. Devolve {situacao, tokens,
    chamadas, segunda_volta, uso}, sem texto. A P de antes (uma rodada que parou no meio) sai e é refeita.
    `ModeloSemCredencial` sobe: sem credencial, nada roda. `orcamento_inteiro`: o `orcamento` é o da rodada inteira
    (nada foi gasto antes); se ainda assim acabar, a conversa não cabe nele e fica marcada (`maior_que_o_orcamento`).
    `usos`, quando vem, recebe o uso de cada chamada assim que ela volta (o de quem chama não se perde numa exceção)."""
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
                    return "maior_que_o_orcamento"  # nem o orçamento inteiro da rodada basta: não volta toda carga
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
        elif situacao != "consolidado":  # a falha do serviço e o orçamento tentam de novo na próxima carga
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


# ------------------------------------------------------------------------------------------------ o consolidado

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


class SemSegunda(Exception):
    """O resultado consolidado sem a segunda leitura é só de medição e nunca carrega (3e-r1, decisão C)."""


def linhas_da_pasta(P: Path, pessoa_id: str, julgado_em: str) -> list[dict]:
    """O `consolidado-pessoa/1` de uma P consolidada: a linha da conversa e só as ocorrências confirmadas, com o texto
    só na evidência e na justificativa (D117; a conversa já veio mascarada). O nome da P é o `conversa_id` (o HMAC); a
    que não for um HMAC, ou não estiver completa, dá []. O resultado com `sem_segunda` falha (`SemSegunda`)."""
    if not contrato.HEX64.match(P.name) or not (P / jp.ARQ_RESULTADO).is_file():
        return []
    ctx, res = jp._ler_json(P / jp.ARQ_CONTEXTO), jp._ler_json(P / jp.ARQ_RESULTADO)
    if res.get("sem_segunda"):
        raise SemSegunda("rodada sem segunda leitura: só para medição, não carrega")
    if not res["completo"]:
        return []
    base = {"esquema": contrato.ESQUEMA_CONSOLIDADO, "conversa_id": P.name, "pessoa_id": pessoa_id}
    conversa = {**base, "tipo": "conversa", "superficie": ctx["superficie"],
                "fonte_tipo": ctx["fonte_tipo"], "adaptador": ctx["adaptador"],
                "contexto_bep": ctx["contexto"]["bep"], "degrau": ctx["contexto"]["degrau"],
                "eventos": ctx["eventos"], "dimensoes_com_gatilho": [d for d in jp.DIMENSOES if ctx["gatilhos"][d]],
                "julgado_em": julgado_em, "dia": ctx["dia"], "versao_catalogo": res["versao_catalogo"],
                "versao_juiz": res["versao_juiz"], "juizes": res["juizes"], "estado": "julgada"}
    for k in ("nivel_fonte", "idioma"):
        if ctx.get(k):
            conversa[k] = ctx[k]
    linhas = [conversa]
    textos = textos_do_julgamento(P)
    for o in res["ocorrencias"]:
        if o["confirmada"]:
            linhas.append({**base, "tipo": "ocorrencia", **{k: o[k] for k in (
                "behavior", "dimensao", "n", "veredito", "motivo_na", "clausula_id", "ref", "etapa", "conduzida",
                "confirmada", "julgado_por")}, **_textos_da_ocorrencia(o, textos)})
    return linhas

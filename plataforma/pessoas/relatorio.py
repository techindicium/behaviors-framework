"""O relatório por conversa e o retrato de uma pessoa (M26, frente 1c; FORMATO.md, `retrato-pessoa/1`), em Markdown,
gravados fora de git.

- **Nada da conversa:** nem trecho, nem nome, nem `pessoa_id`, nem `conversa_id`. A conversa aparece pelo número que
  o chamador dá; a prova, pelo `ref` do evento. O texto que aparece é o do catálogo: a cláusula do modo de falha, lida
  do `BEHAVIOR.md` pelo `clausula_id`.
- **As palavras:** "praticou" e "oportunidade"; nunca a palavra do fracasso, nem o nome da seção do catálogo de onde
  sai a cláusula (o relatório diz "o ponto do catálogo").
- **Em calibração:** o behavior mostra as contagens com o rótulo "em calibração: não decide nada", sem taxa. O `medido`
  com `gabarito: nao_validado` leva "(gabarito não validado)", também ao lado do valor do nível observado (E5 da 7a).
- **Sem agregado:** o retrato é de uma pessoa, sem comparação com colegas nem média de time.
- **Fora de git:** `gravar` recusa o caminho dentro de um repositório (uma pasta acima com `.git`, pasta ou arquivo,
  como numa worktree; E3 da 7a).
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from pathlib import Path

import catalogo as _catalogo
import nivel_observado

ESQUEMA_RETRATO = "retrato-pessoa/1"
EM_CALIBRACAO = "em calibração: não decide nada"
NAO_VALIDADO = "(gabarito não validado)"
SEM_EVIDENCIA = "sem evidência"
PALAVRA = {"true": "praticou", "false": "oportunidade", "na": "não se aplica"}
_VEREDITO = {"true": "true", "false": "false", "na": "na", "practiced": "true", "missed": "false"}
_ITEM = re.compile(r"^(?:- |\d+\. )(.+)$")
_ROTULO = re.compile(r"^\*\*(.+?):\*\*\s*$")


def _slug(texto: str) -> str:
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", texto) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", sem_acento.lower()).strip("-")


def clausula(comp: dict, clausula_id: str | None) -> str | None:
    """O texto do item `n` da seção do `clausula_id` (`modos-de-falha:1`) no texto citável do behavior, sem a parte
    da prova ("Prova: ..."). None quando a seção ou o item não existe."""
    if not clausula_id or ":" not in clausula_id:
        return None
    secao, n = clausula_id.rsplit(":", 1)
    itens, dentro = [], False
    for linha in _catalogo.texto_citavel(comp).split("\n"):
        r = _ROTULO.match(linha.strip())
        if r:
            if dentro:
                break
            dentro = _slug(r.group(1)) == secao
            continue
        if not dentro:
            continue
        m = _ITEM.match(linha.strip())
        if m:
            itens.append(m.group(1))
        elif linha.strip() and itens:
            break
    if not n.isdigit() or not 1 <= int(n) <= len(itens):
        return None
    return itens[int(n) - 1].split(" Prova:")[0].strip()


def ponto(clausula_id: str | None) -> str:
    """O que a pessoa lê quando a cláusula não é achada: "o ponto N do catálogo", nunca o `clausula_id` cru (C6)."""
    n = str(clausula_id or "").rsplit(":", 1)[-1]
    return f"o ponto {int(n)} do catálogo" if n.isdigit() else "um ponto do catálogo"


def _por_nome(catalogo) -> dict[str, dict]:
    return {c["name"]: c for c in catalogo}


def _marca(comp: dict) -> str:
    if comp["estado"] != "medido":
        return f" ({EM_CALIBRACAO})"
    return f" {NAO_VALIDADO}" if comp.get("gabarito") == "nao_validado" else ""


def relatorio_conversa(linhas: list[dict], catalogo: list[dict], numero: int) -> str:
    """O relatório de uma conversa, das linhas `consolidado-pessoa/1` dela (a da conversa e as ocorrências). Só as
    ocorrências confirmadas aparecem."""
    cat = _por_nome(catalogo)
    conversa = next((l for l in linhas if l.get("tipo") == "conversa"), {})
    saida = [f"## Conversa {int(numero)}", ""]
    if conversa:
        saida += [f"- Dia: {conversa.get('dia')}; superfície: {conversa.get('superficie')}; com o BEP: "
                  f"{conversa.get('contexto_bep')}; estado: {conversa.get('estado')}", ""]
    ocs = sorted((l for l in linhas if l.get("tipo") == "ocorrencia" and l.get("confirmada")),
                 key=lambda l: (l["behavior"], l["n"]))
    if not ocs:
        saida.append("Nenhuma ocorrência confirmada.")
    for o in ocs:
        comp = cat.get(o["behavior"])
        titulo = comp.get("titulo_pt", o["behavior"]) if comp else o["behavior"]
        linha = f"- **{titulo}**{_marca(comp) if comp else ''}: {PALAVRA[o['veredito']]}"
        if o["veredito"] == "false" and comp:
            texto = clausula(comp, o.get("clausula_id"))
            linha += f" (o ponto do catálogo: {texto.rstrip('.')})" if texto else f" ({ponto(o.get('clausula_id'))})"
        if o["veredito"] == "na" and o.get("motivo_na"):
            linha += f" ({o['motivo_na']})"
        if o.get("conduzida"):
            linha += "; conduzida pelo BEP, conta à parte"
        saida.append(linha + f". Prova: evento {o['ref']}.")
    return "\n".join(saida) + "\n"


def _normalizar(l: dict) -> dict:
    """Uma linha de `pratica/1` ou de `person_behavior_observation` (as colunas em inglês) no mesmo formato."""
    if "conversation_id" in l:
        return {"conversa": l["conversation_id"], "behavior": l["behavior"], "dia": str(l["day"])[:10],
                "veredito": _VEREDITO.get(str(l.get("verdict"))), "conduzida": l.get("guided") is True,
                "confirmada": True, "clausula_id": l.get("clause_id"), "ref": l.get("event_ref"),
                "superficie": l.get("superficie"), "fonte_tipo": l.get("fonte_tipo")}
    return {"conversa": l.get("conversa", l.get("conversa_id")), "behavior": l["behavior"],
            "dia": str(l.get("dia") or l.get("em"))[:10], "veredito": _VEREDITO.get(str(l.get("veredito"))),
            "conduzida": l.get("conduzida") is True, "confirmada": l.get("confirmada", True) is not False,
            "clausula_id": l.get("clausula_id"), "ref": l.get("ref"), "superficie": l.get("superficie"),
            "fonte_tipo": l.get("fonte_tipo")}


def retrato(linhas: list[dict], catalogo: list[dict], em: str, nao_confiaveis: int = 0, conversas=None) -> dict:
    """O `retrato-pessoa/1` de uma pessoa, das linhas dela (`pratica/1` ou `person_behavior_observation`) na janela de
    90 dias até `em`. No módulo, `conversas` são as linhas de `judged_conversation` dela (a janela conta por elas)."""
    fim = date.fromisoformat(em)
    inicio = fim - timedelta(days=nivel_observado.JANELA_DIAS)
    ls = [n for n in map(_normalizar, linhas) if n["confirmada"] and inicio.isoformat() <= n["dia"] <= em]
    nivel = nivel_observado.calcular(linhas, catalogo, em, conversas=conversas)
    medidos = [c for c in catalogo if c["estado"] == "medido"]
    comportamentos, dimensoes = [], {}
    for c in catalogo:
        dele = [n for n in ls if n["behavior"] == c["name"]]
        julgadas = [n for n in dele if not n["conduzida"] and n["veredito"] in ("true", "false")]
        praticou = sum(1 for n in julgadas if n["veredito"] == "true")
        item = {"behavior": c["name"], "dimensao": c["dimensao"], "estado": c["estado"],
                "conversas_com_gatilho": len({n["conversa"] for n in julgadas}), "praticou": praticou,
                "oportunidade": len(julgadas) - praticou, "conduzidas": sum(1 for n in dele if n["conduzida"]),
                "oportunidades": [{"clausula_id": n["clausula_id"], "dia": n["dia"], "superficie": n["superficie"],
                                   "ref": n["ref"]} for n in julgadas if n["veredito"] == "false"]}
        if c.get("gabarito"):
            item["gabarito"] = c["gabarito"]
        if c["estado"] == "medido":
            item["taxa"] = round(praticou / len(julgadas), 3) if julgadas else None
            d = dimensoes.setdefault(c["dimensao"], [0, 0])
            d[0] += praticou
            d[1] += len(julgadas)
        comportamentos.append(item)
    return {
        "esquema": ESQUEMA_RETRATO, "janela": {"inicio": inicio.isoformat(), "fim": em},
        "versao_catalogo": catalogo[0]["versao_catalogo"] if catalogo else None,
        "nivel_observado": {"valor": nivel["valor"], "situacao": nivel["situacao"],
                            "calculado_em": nivel["calculado_em"], "regra_versao": nivel["regra_versao"],
                            "gabarito_nao_validado": any(c.get("gabarito") == "nao_validado" for c in medidos)},
        "comportamentos": comportamentos,
        "dimensoes": {d: {"taxa": round(p / t, 3) if t else None} for d, (p, t) in sorted(dimensoes.items())},
        "cobertura": {"conversas": len({n["conversa"] for n in ls}),
                      "fontes": sorted({n["fonte_tipo"] for n in ls if n["fonte_tipo"]}),
                      "nao_confiaveis": int(nao_confiaveis)},
        "acessos": [],
    }


def retrato_md(r: dict, catalogo: list[dict]) -> str:
    """O retrato em Markdown."""
    cat = _por_nome(catalogo)
    n = r["nivel_observado"]
    valor = SEM_EVIDENCIA if n["valor"] is None else str(n["valor"])
    if n["gabarito_nao_validado"]:
        valor += f" {NAO_VALIDADO}"
    saida = ["# O seu retrato de prática", "",
             f"Janela: de {r['janela']['inicio']} a {r['janela']['fim']}.", "",
             f"**Nível observado:** {valor}; amostra {n['situacao']} (regra {n['regra_versao']}).", "",
             "## Comportamentos", ""]
    for b in r["comportamentos"]:
        comp = cat.get(b["behavior"], {})
        linha = (f"- **{comp.get('titulo_pt', b['behavior'])}**{_marca(comp) if comp else ''}: praticou "
                 f"{b['praticou']}, oportunidade {b['oportunidade']}, em {b['conversas_com_gatilho']} conversas")
        if b.get("taxa") is not None:
            linha += f"; taxa {b['taxa']:.0%}"
        if b["conduzidas"]:
            linha += f"; {b['conduzidas']} conduzidas pelo BEP, à parte"
        saida.append(linha + ".")
        for o in b["oportunidades"]:
            texto = clausula(comp, o["clausula_id"]) if comp else None
            saida.append(f"  - {o['dia']}, evento {o['ref']}: {texto or ponto(o['clausula_id'])}")
    saida += ["", "## Dimensões", ""]
    for d, v in r["dimensoes"].items():
        saida.append(f"- {d}: " + ("sem ocorrência" if v["taxa"] is None else f"taxa {v['taxa']:.0%}"))
    c = r["cobertura"]
    saida += ["", f"Cobertura: {c['conversas']} conversas; fontes: {', '.join(c['fontes']) or 'nenhuma'}; "
                  f"{c['nao_confiaveis']} não confiáveis, fora."]
    return "\n".join(saida) + "\n"


def dentro_de_git(caminho) -> bool:
    """Se o caminho fica dentro de um repositório: alguma pasta acima dele (ou ele mesmo) tem `.git`, pasta ou
    arquivo (o `.git` de uma worktree é um arquivo)."""
    p = Path(caminho).resolve()
    return any((d / ".git").exists() for d in (p, *p.parents))


def gravar(texto: str, arquivo) -> Path:
    """Grava o relatório em UTF-8 com LF, só fora de git (ValueError dentro)."""
    arquivo = Path(arquivo)
    if dentro_de_git(arquivo):
        raise ValueError("o relatório não se grava dentro de um repositório git; escolha uma pasta fora")
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_bytes(texto.replace("\r\n", "\n").encode("utf-8"))
    return arquivo

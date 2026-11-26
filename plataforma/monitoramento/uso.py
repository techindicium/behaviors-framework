"""Model usage and skill calls, through the Claude telemetry (D106, D107): two operations of the monitoring module,
over the same normalized adapter records (`interface.conferir_registro`).

- **`uso(fonte, sessao_claude, inicio, fim)`:** the `api_request` events of a Claude session in the window, one per
  request to the model: `{em, recebido_em, modelo, the five tokens, custo_usd_fonte, agente}`, and the sum per model.
  It never returns conversation text. With no `api_request`, `situacao = sem_uso`. When the telemetry carries the
  cache write without the split into 5 minutes and 1 hour, everything goes to 5 minutes, and the output says
  `cache_sem_divisao`. `agente` is the type of the subagent that made the request, when the telemetry states it (the
  matching sends the review one to the `revisoes` bucket, X1 of 7a).
- **`chamadas_de_skill(fonte, inicio, fim)`:** how many sessions called each BEP skill (`bep:*`), per month, from the
  `tool_result` events of the `Skill` tool across **all** sessions. Counts only. The suppression is here (X4 of 7a): a
  cell with fewer than 5 distinct people (counted by the telemetry user, which never comes out) goes without a
  number; so does a cell with any record lacking the user, because k cannot be checked. It asks the adapter for the
  `listar_registros_por_evento(evento, inicio, fim)` method; without it, `situacao = sem_dado`.

The session rules are those of `telemetria.montar`: only a record with positive session confirmation goes in.
"""

from __future__ import annotations

from . import custo as custo_mod
from .interface import SESSAO_VALIDA, RespostaForaDoFormato, conferir_registro, hora_iso, ler_hora
from .telemetria import SKILL, _attr, _bool, _json

ESQUEMA_USO = "monitoramento-uso/1"
ESQUEMA_SKILLS = "monitoramento-chamadas-de-skill/1"
COM_USO, SEM_USO = "com_uso", "sem_uso"
COM_DADO, SEM_DADO = "com_dado", "sem_dado"
CACHE_SEM_DIVISAO = "cache_sem_divisao"
PREFIXO_DO_BEP = "bep:"
METODO_DE_LISTAGEM = "listar_registros_por_evento"
SEM_LISTAGEM = "o adaptador não lista os registros de todas as sessões (listar_registros_por_evento)"


def _janela(inicio, fim):
    ini, fi = ler_hora(inicio, "início da janela"), ler_hora(fim, "fim da janela")
    if fi <= ini:
        raise ValueError("a janela termina antes de começar")
    return ini, fi


def _registros(lista) -> list:
    if not isinstance(lista, list):
        raise RespostaForaDoFormato("o adaptador não devolveu uma lista de registros")
    for i, r in enumerate(lista, 1):
        conferir_registro(r, i)
    return lista


def _inteiro(v, onde: str, obrigatorio: bool) -> int:
    """The number of tokens: a non-negative integer, as a number or as text (the telemetry sends text). Missing counts
    as zero when not required; otherwise, fails loudly."""
    if v is None and not obrigatorio:
        return 0
    if isinstance(v, str) and v.strip().isdigit():
        return int(v.strip())
    if isinstance(v, int) and not isinstance(v, bool) and v >= 0:
        return v
    raise RespostaForaDoFormato(f"{onde}: não é um número de tokens")


def _dinheiro(v, onde: str):
    if v is None or v == "":
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise RespostaForaDoFormato(f"{onde}: o custo não é número") from None
    if x < 0 or isinstance(v, bool):
        raise RespostaForaDoFormato(f"{onde}: o custo não é número")
    return x


def uso(fonte, sessao_claude: str, inicio, fim, superficie: str | None = None) -> dict:
    """A session's requests to the model, in the window, and the sum per model (`monitoramento-uso/1`)."""
    if not isinstance(sessao_claude, str) or not SESSAO_VALIDA.fullmatch(sessao_claude):
        raise ValueError("id da sessão do Claude vazio ou fora do formato")
    ini, fi = _janela(inicio, fim)
    registros = _registros(fonte.buscar_registros(sessao_claude, ini, fi, superficie))
    pedidos, marcas = [], set()
    fora = sem_sessao = outra = aceitos = 0
    for r in registros:
        em = ler_hora(r["em"])
        if em < ini or em > fi:
            fora += 1
            continue
        ditas = {str(s) for s in (_attr(r["atributos"], "sessao"), r.get("sessao")) if s is not None}
        if not ditas:
            sem_sessao += 1
            continue
        if ditas != {sessao_claude}:
            outra += 1
            continue
        aceitos += 1
        if r["evento"].rsplit(".", 1)[-1] != "api_request":
            continue
        a, onde = r["atributos"], f"registro {r['ref']}"
        modelo = _attr(a, "modelo")
        if not isinstance(modelo, str) or not modelo.strip():
            raise RespostaForaDoFormato(f"{onde}: pedido ao modelo sem o modelo")
        g5, g1 = _attr(a, "tokens_cache_gravado_5m"), _attr(a, "tokens_cache_gravado_1h")
        if g5 is None and g1 is None:
            g5, g1 = _inteiro(_attr(a, "tokens_cache_gravado"), onde, False), 0
            if g5:
                marcas.add(CACHE_SEM_DIVISAO)
        else:
            g5, g1 = _inteiro(g5, onde, False), _inteiro(g1, onde, False)
        agente = _attr(a, "agente_tipo")
        pedidos.append({
            "em": hora_iso(em),
            "recebido_em": hora_iso(ler_hora(r["recebido_em"])) if r.get("recebido_em") is not None else None,
            "modelo": modelo.strip(),
            "tokens_entrada": _inteiro(_attr(a, "tokens_entrada"), onde, True),
            "tokens_saida": _inteiro(_attr(a, "tokens_saida"), onde, True),
            "tokens_cache_lido": _inteiro(_attr(a, "tokens_cache_lido"), onde, False),
            "tokens_cache_gravado_5m": g5, "tokens_cache_gravado_1h": g1,
            "custo_usd_fonte": _dinheiro(_attr(a, "custo_usd"), onde),
            "agente": str(agente) if agente is not None else None})
    if not aceitos and (sem_sessao or outra):
        raise RespostaForaDoFormato(f"nenhum registro confirmado da sessão pedida ({sem_sessao} sem o id da sessão, "
                                    f"{outra} de outra sessão)")
    pedidos.sort(key=lambda p: p["em"])
    por_modelo = {}
    for m in sorted({p["modelo"] for p in pedidos}):
        por_modelo[m] = custo_mod.somar([p for p in pedidos if p["modelo"] == m])
    return {"esquema": ESQUEMA_USO, "sessao_claude": sessao_claude,
            "janela_pedida": {"inicio": hora_iso(ini), "fim": hora_iso(fi)},
            "situacao": COM_USO if pedidos else SEM_USO, "pedidos": pedidos, "por_modelo": por_modelo,
            "marcas": sorted(marcas),
            "registros": {"lidos": len(registros), "pedidos": len(pedidos), "fora_da_janela": fora,
                          "sem_sessao": sem_sessao, "de_outra_sessao": outra}}


def _skill(a) -> str | None:
    entrada = _json(_attr(a, "entrada"))
    if not isinstance(entrada, dict):
        return None
    nome = entrada.get("skill_name") or entrada.get("skill")
    return nome if isinstance(nome, str) else None


def chamadas_de_skill(fonte, inicio, fim, prefixo: str = PREFIXO_DO_BEP) -> dict:
    """The sessions per BEP skill and per month, with suppression by distinct people
    (`monitoramento-chamadas-de-skill/1`). Without the listing in the adapter, `sem_dado`."""
    ini, fi = _janela(inicio, fim)
    janela = {"inicio": hora_iso(ini), "fim": hora_iso(fi)}
    listar = getattr(fonte, METODO_DE_LISTAGEM, None)
    if not callable(listar):
        return {"esquema": ESQUEMA_SKILLS, "situacao": SEM_DADO, "motivo": SEM_LISTAGEM, "janela_pedida": janela,
                "contagens": []}
    registros = _registros(listar("tool_result", ini, fi))
    celulas: dict[tuple[str, str], dict] = {}
    fora = sem_sessao = 0
    for r in registros:
        em = ler_hora(r["em"])
        if em < ini or em > fi:
            fora += 1
            continue
        a = r["atributos"]
        if r["evento"].rsplit(".", 1)[-1] != "tool_result" or _attr(a, "ferramenta") != SKILL:
            continue
        if _bool(_attr(a, "sucesso")) is False:
            continue
        nome = _skill(a)
        if not nome or not nome.startswith(prefixo):
            continue
        sessao = _attr(a, "sessao") or r.get("sessao")
        if sessao is None:
            sem_sessao += 1
            continue
        c = celulas.setdefault((nome, hora_iso(em)[:7]), {"sessoes": set(), "usuarios": set(), "sem_usuario": False})
        c["sessoes"].add(str(sessao))
        usuario = _attr(a, "usuario")
        if usuario is None:
            c["sem_usuario"] = True
        else:
            c["usuarios"].add(str(usuario))
    contagens = []
    for (nome, mes), c in sorted(celulas.items()):
        vale = not c["sem_usuario"] and len(c["usuarios"]) >= custo_mod.K_MINIMO
        contagens.append({"skill": nome, "mes": mes, "sessoes": len(c["sessoes"]) if vale else None,
                          "usuarios_distintos": len(c["usuarios"]) if vale else None, "suprimida": not vale})
    return {"esquema": ESQUEMA_SKILLS, "situacao": COM_DADO, "janela_pedida": janela, "contagens": contagens,
            "registros": {"lidos": len(registros), "fora_da_janela": fora, "sem_sessao": sem_sessao}}

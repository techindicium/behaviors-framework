"""O uso de modelo e as chamadas de skill, pela telemetria do Claude (D106, D107): duas operações do módulo de
monitoramento, sobre os mesmos registros normalizados do adaptador (`interface.conferir_registro`).

- **`uso(fonte, sessao_claude, inicio, fim)`:** os `api_request` de uma sessão do Claude na janela, um por pedido ao
  modelo: `{em, recebido_em, modelo, os cinco tokens, custo_usd_fonte, agente}`, e a soma por modelo. Nunca devolve
  texto da conversa. Sem nenhum `api_request`, `situacao = sem_uso`. Quando a telemetria traz o cache gravado sem a
  divisão em 5 minutos e 1 hora, tudo vai para 5 minutos, e a saída diz `cache_sem_divisao`. O `agente` é o tipo do
  subagente que fez o pedido, quando a telemetria o diz (o casamento manda o de revisão ao balde `revisoes`, X1 da 7a).
- **`chamadas_de_skill(fonte, inicio, fim)`:** quantas sessões chamaram cada skill do BEP (`bep:*`), por mês, a partir
  dos `tool_result` da ferramenta `Skill` de **todas** as sessões. Só contagens. A supressão está aqui (X4 da 7a): a
  célula com menos de 5 pessoas distintas (contadas pelo usuário da telemetria, que nunca sai) vai sem número; a
  célula com algum registro sem o usuário também, porque o k não se confere. Pede ao adaptador o método
  `listar_registros_por_evento(evento, inicio, fim)`; sem ele, `situacao = sem_dado`.

As regras de sessão são as do `telemetria.montar`: só entra o registro com a confirmação positiva da sessão.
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
    """O número de tokens: inteiro não negativo, como número ou como texto (a telemetria manda texto). Ausente vale
    zero quando não é obrigatório; fora disso, falha alto."""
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
    """Os pedidos ao modelo de uma sessão, na janela, e a soma por modelo (`monitoramento-uso/1`)."""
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
    """As sessões por skill do BEP e por mês, com a supressão por pessoas distintas
    (`monitoramento-chamadas-de-skill/1`). Sem a listagem no adaptador, `sem_dado`."""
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

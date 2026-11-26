"""The interface of the conversation sources and the core of the collection (M26, front 3a; D86, architecture §2.2).

One adapter per source, each in a file in this folder, with an `Adaptador(Fonte)` class. The tool name only appears
in the adapter file (D4). Each adapter declares three constants, checked by `conferir_adaptador`:
- `NOME`: the adapter name (lowercase letters, digits and `_`);
- `TIPO`: one of `TIPOS`;
- `FILTRA_POR_USUARIO`: `"sim"` (the source lists only the sessions of the given identities) or `"nao"` (it delivers
  everyone's text). With `"nao"`, the source only turns on if the configuration has, for it, the admin step with the
  phrase `PASSO_DO_ADMIN`.

**The order that protects whoever is out of scope (`coletar`):**
1. the adapter receives only the identities of those in the registry with no deletion request (`cadastro.Ligacao`)
   and lists their sessions;
2. each session goes in only once, even when listed by more than one identity of the person; listed with different
   owners, it is left without identity. A session without identity stays out and is counted, with no value; one with
   an identity outside the list is discarded without counting anything (with `"nao"`) or brings the collection down
   (with `"sim"`: it is a breach of the adapter contract);
3. with the start of the person's observation (`Ligacao.desde`, when the registry gives it), a session that starts
   before it (both in UTC) is discarded with no fetch and no count (§5.2), and one that comes with no readable start
   stays out with no fetch, with the reason `data_ilegivel`. Without `desde`, there is no cutoff;
4. an open conversation (ends after `fechadas_ate`, or has no end) stays out and is counted;
5. only then does the core compute `pessoa_id` and `conversa_id` (the adapter never computes a pseudonym) and fetch
   the text. Before the mask, with `desde`, the `chave.janela.inicio` of the fetched header is checked against it
   again: before it, the conversation stays out with the reason `antes_do_inicio`; with no readable start, with
   `data_ilegivel`. If the header states the owner and it is not the person from the listing, it stays out with
   `identidade_diferente`. Then it masks and, with the list of forbidden values, checks; with leftovers, it stays out.

No error message and no summary carries an identity, a session or text. The adapter error propagates as it came.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

_PESSOAS = Path(__file__).resolve().parents[1]
if str(_PESSOAS) not in sys.path:
    sys.path.insert(0, str(_PESSOAS))

TIPOS = ("conversa_pronta", "telemetria", "vereditos_prontos", "sintetico")
FILTRA = ("sim", "nao")
PASSO_DO_ADMIN = "esta fonte entrega o texto de todos; o módulo descarta o de quem não está no cadastro antes de gravar"
_NOME = re.compile(r"[a-z][a-z0-9_]{0,39}")
IDENTIDADE_NO_CABECALHO = ("identidade", "usuario", "email")  # the owner, if the fetched header carries it


class FonteRecusada(Exception):
    """The source cannot be used as it is (missing configuration, identity outside the registry). The message never
    carries an identifier or text."""


class Fonte:
    """The interface of a source. `listar_sessoes` returns `[{sessao, identidade, superficie, inicio, fim}]`, without
    content and only for the given identities; `buscar_conversa` returns the lines of a `conversa/1` or `conversa/2`."""

    NOME = ""
    TIPO = ""
    FILTRA_POR_USUARIO = ""
    VERSAO = "1"

    def listar_sessoes(self, janela: dict | None, identidades) -> list[dict]:
        raise NotImplementedError

    def buscar_conversa(self, sessao: str) -> list[dict]:
        raise NotImplementedError


def conferir_adaptador(fonte) -> None:
    """The adapter's three constants. Outside the format, `FonteRecusada`."""
    if not isinstance(fonte.NOME, str) or not _NOME.fullmatch(fonte.NOME):
        raise FonteRecusada("o adaptador não declara um NOME válido")
    if fonte.TIPO not in TIPOS:
        raise FonteRecusada(f"o adaptador declara um TIPO fora de {TIPOS}")
    if fonte.FILTRA_POR_USUARIO not in FILTRA:
        raise FonteRecusada(f"o adaptador declara FILTRA_POR_USUARIO fora de {FILTRA}")


def ligar(fonte, config: dict | None) -> None:
    """Checks the adapter and, with `"nao"`, the admin step: `config["fontes"][NOME]["passo_do_admin"]` with the exact
    phrase. Without it, the source does not turn on."""
    conferir_adaptador(fonte)
    if fonte.FILTRA_POR_USUARIO == "sim":
        return
    da_fonte = (((config or {}).get("fontes") or {}).get(fonte.NOME) or {})
    if not isinstance(da_fonte, dict) or da_fonte.get("passo_do_admin") != PASSO_DO_ADMIN:
        raise FonteRecusada("esta fonte entrega o texto de todos e só liga com o passo do admin na configuração: "
                            f"\"{PASSO_DO_ADMIN}\"")


def _aberta(fim, fechadas_ate: str) -> bool:
    return not isinstance(fim, str) or not fim or fim > fechadas_ate


def _antes_do_inicio(inicio, desde) -> str | None:
    """None without `desde` (no cutoff), or if the start is at `desde` or later, both in UTC (P6: by instant, not by
    day). Otherwise, the reason: `data_ilegivel` (no start, or outside the format: the end does not say when the
    conversation started; F1-b) or `antes_do_inicio`."""
    import contrato
    if desde is None:
        return None
    comeco, marco = contrato.instante_utc(inicio), contrato.instante_utc(desde)
    if comeco is None or marco is None:
        return "data_ilegivel"
    return "antes_do_inicio" if comeco < marco else None


def _inicio_do_cabecalho(linhas):
    """The `chave.janela.inicio` of the fetched conversation header (`conversa/1`), or None."""
    cabecalho = linhas[0] if isinstance(linhas, list) and linhas and isinstance(linhas[0], dict) else {}
    chave = cabecalho.get("chave") if isinstance(cabecalho.get("chave"), dict) else {}
    janela = chave.get("janela") if isinstance(chave.get("janela"), dict) else {}
    return janela.get("inicio")


def _dono_confere(linhas, ligacao, canonica: str) -> bool:
    """Reinforcement: if the fetched conversation header states the owner (in one of the keys of
    `IDENTIDADE_NO_CABECALHO`), it must be the person from the listing. Today's `conversa/1` does not carry the owner,
    and then only the listing check applies."""
    cabecalho = linhas[0] if isinstance(linhas, list) and linhas and isinstance(linhas[0], dict) else {}
    for chave in IDENTIDADE_NO_CABECALHO:
        if chave in cabecalho and ligacao.canonica(cabecalho[chave]) != canonica:
            return False
    return True


def _uma_por_sessao(sessoes: list[dict], ligacao) -> list[tuple[int, dict]]:
    """(position in the listing, session), one per session id, before the cap, the counts and the refusals (phase 7
    review: a person with other identities had the same session listed once per identity). The first one stays, at its
    position. If the listings of the same session state different owners (two people from the registry, or one with
    and another without an owner), the session comes out without identity: it stays out and is counted once."""
    import copy
    ordem, por_id = [], {}
    for posicao, s in enumerate(sessoes, 1):
        sid = s["sessao"]
        if sid not in por_id:
            por_id[sid] = (posicao, s, set())
            ordem.append(sid)
        identidade = s.get("identidade")
        tem = isinstance(identidade, str) and identidade.strip()
        por_id[sid][2].add(ligacao.canonica(identidade) if tem else None)
    saida = []
    for sid in ordem:
        posicao, s, donos = por_id[sid]
        if len(donos) > 1:
            s = dict(copy.deepcopy(s), identidade=None)
        saida.append((posicao, s))
    return saida


def coletar(fonte, janela: dict | None, ligacao, sal, config: dict | None, fechadas_ate: str, nomes=None,
            proibidos: dict | None = None) -> tuple[list[dict], dict]:
    """(conversations, summary) from a source, in the order that protects whoever is out of scope.

    `ligacao` is the current `cadastro.Ligacao`; `fechadas_ate` (ISO, UTC) separates a closed conversation from an open
    one. Each conversation is `{pessoa_id, conversa_id, sessao_fim, linhas}`, with the lines already masked. The
    summary only has counts: `listadas`, `sem_identidade`, `abertas`, `sobras_da_mascara`, `coletadas`, and `recusadas`
    (`[{linha, motivo}]`, the line is the session's position in the listing, for `load_rejected`, in the `line` and
    `reason` columns)."""
    import contrato
    import mascara

    ligar(fonte, config)
    identidades = ligacao.identidades()
    sessoes = fonte.listar_sessoes(janela, sorted(identidades)) if identidades else []
    if not isinstance(sessoes, list):
        raise FonteRecusada("o adaptador não devolveu uma lista de sessões")
    # the whole listing is checked before any fetch: a contract breach stops the collection without reading anything
    for s in sessoes:
        if not isinstance(s, dict) or not isinstance(s.get("sessao"), str) or not s["sessao"].strip():
            raise FonteRecusada("o adaptador listou uma sessão fora do formato")
        identidade = s.get("identidade")
        if fonte.FILTRA_POR_USUARIO == "sim" and isinstance(identidade, str) and identidade.strip() \
                and ligacao.canonica(identidade) is None:
            raise FonteRecusada("o adaptador diz que filtra por usuário e listou uma sessão de quem não está na "
                                "lista: a coleta para")
    resumo = {"listadas": 0, "sem_identidade": 0, "abertas": 0, "sobras_da_mascara": 0, "coletadas": 0,
              "recusadas": []}
    conversas = []
    for posicao, s in _uma_por_sessao(sessoes, ligacao):
        identidade = s.get("identidade")
        if not isinstance(identidade, str) or not identidade.strip():
            resumo["sem_identidade"] += 1
            resumo["recusadas"].append({"linha": posicao, "motivo": "sem_identidade"})
            continue
        canonica = ligacao.canonica(identidade)
        if canonica is None:
            continue  # whoever is outside the registry (only in a `nao` source): no count, no pseudonym, no fetch
        desde = ligacao.desde(canonica)
        motivo = _antes_do_inicio(s.get("inicio"), desde)
        if motivo == "antes_do_inicio":
            continue  # F1: a conversation from before the start of the observation is out of scope; not even counted
        if motivo:  # no readable start: out, no fetch, counted with no value
            resumo["recusadas"].append({"linha": posicao, "motivo": motivo})
            continue
        resumo["listadas"] += 1
        if _aberta(s.get("fim"), fechadas_ate):
            resumo["abertas"] += 1
            continue
        pid = contrato.pessoa_id(canonica, sal)
        cid = contrato.conversa_id(s["sessao"], sal)
        brutas = fonte.buscar_conversa(s["sessao"])
        # F1-b: the list and the header may diverge; the start that counts is also that of the fetched conversation
        motivo = _antes_do_inicio(_inicio_do_cabecalho(brutas), desde)
        if motivo:
            resumo["recusadas"].append({"linha": posicao, "motivo": motivo})
            continue
        if not _dono_confere(brutas, ligacao, canonica):
            resumo["recusadas"].append({"linha": posicao, "motivo": "identidade_diferente"})
            continue
        linhas = mascara.mascarar_conversa(brutas, nomes)
        if proibidos and mascara.conferir(linhas, proibidos):
            resumo["sobras_da_mascara"] += 1
            continue
        conversas.append({"pessoa_id": pid, "conversa_id": cid, "sessao_fim": s["fim"], "linhas": linhas})
        resumo["coletadas"] += 1
    return conversas, resumo

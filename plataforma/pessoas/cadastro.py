"""The module's people roster (M26, front 3a; architecture §5.2, §6.1 and §9; no consent since 2026-11-25).

The module has no consent: the company says who is in scope, and the roster is that list. The roster adapter only
reads; the core decides. `Cadastro.ler()` returns one row per person: `{identidade, outras, time_id, desde, apagar}`,
where:
- `identidade` is the person's main identity, and `outras`, their identities in other sources (the same person, the
  same pseudonym);
- `desde` is the observation start the company may give, a date and time (`AAAA-MM-DDTHH:MM:SSZ`: only a conversation
  that starts at it or later gets in), or null (everything the source keeps, within the collection window);
- `apagar` is the deletion request, with its day (`AAAA-MM-DD`), or null. The right to deletion does not depend on
  consent.

Without a roster, nothing is collected (closed by default). From here come, in memory only:
- the `Ligacao`: the identities of those in the roster with no deletion request, so the source adapter lists only
  their sessions;
- the `person` rows, by pseudonym (`contrato.pessoa_id`, HMAC with the Installation's salt);
- the deletion requests: stop collecting and delete from the individual tables.

The raw identifier does not leave here: no row, no error message and no summary carries it. The salt comes from the
environment, read at each call, never from a file.
"""

from __future__ import annotations

import os
import re

import contrato
import tabelas_pessoas as tp

CAMPOS = ("identidade", "outras", "time_id", "desde", "apagar")
ORIGEM = "instalacao"  # the Installation's roster; `bep` is the roster that a consuming plugin (the BEP) delivers
SAL_VARIAVEL = "BEP_PESSOAS_SAL"
_DIA = re.compile(r"\d{4}-\d{2}-\d{2}")
_TIME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")


class CadastroRecusado(Exception):
    """The roster cannot be used as it is. The message states only the person's position, never the identity."""


class Cadastro:
    """The interface of a people roster. `nome` identifies the adapter."""

    nome = ""

    def ler(self) -> list[dict]:
        raise NotImplementedError


def _chave(identidade: str) -> str:
    return identidade.strip().lower()


def conferir(do_cadastro) -> list[dict]:
    """The people in the roster, checked. Outside the format, or with the same identity in two people,
    `CadastroRecusado`."""
    if not isinstance(do_cadastro, list):
        raise CadastroRecusado("o cadastro não devolveu uma lista de pessoas")
    vistas: set[str] = set()
    for i, a in enumerate(do_cadastro, 1):
        onde = f"pessoa {i}"
        if not isinstance(a, dict) or set(a) != set(CAMPOS):
            raise CadastroRecusado(f"{onde}: os campos devem ser {', '.join(CAMPOS)}")
        ids = [a["identidade"], *(a["outras"] if isinstance(a["outras"], list) else [None])]
        if not all(isinstance(x, str) and x.strip() for x in ids):
            raise CadastroRecusado(f"{onde}: identidade vazia, ou outras fora de uma lista de textos")
        if a["time_id"] is not None and not (isinstance(a["time_id"], str) and _TIME.fullmatch(a["time_id"])):
            raise CadastroRecusado(f"{onde}: time_id fora do formato")
        if a["desde"] is not None and (not isinstance(a["desde"], str) or _DIA.fullmatch(a["desde"])
                                       or contrato.instante_utc(a["desde"]) is None):
            raise CadastroRecusado(f"{onde}: desde é nulo ou uma data e hora (AAAA-MM-DDTHH:MM:SSZ)")
        if a["apagar"] is not None and not (isinstance(a["apagar"], str) and _DIA.fullmatch(a["apagar"])):
            raise CadastroRecusado(f"{onde}: apagar é nulo ou o dia do pedido (AAAA-MM-DD)")
        chaves = {_chave(x) for x in ids}
        if chaves & vistas:
            raise CadastroRecusado(f"{onde}: uma identidade dela já está noutra pessoa")
        vistas |= chaves
    return do_cadastro


class Ligacao:
    """The identities of those in the roster with no deletion request, in memory only, with each person's observation
    start (when the company gave it)."""

    def __init__(self, do_cadastro):
        self._de: dict[str, str] = {}
        self._desde: dict[str, str] = {}
        for a in conferir(do_cadastro):
            if a["apagar"] is not None:
                continue
            principal = _chave(a["identidade"])
            if a["desde"] is not None:
                self._desde[principal] = contrato.texto_utc(contrato.instante_utc(a["desde"]))
            for x in [a["identidade"], *a["outras"]]:
                self._de[_chave(x)] = principal

    def identidades(self) -> set[str]:
        """All identities of the people in scope, with each one's other identities."""
        return set(self._de)

    def canonica(self, bruta) -> str | None:
        """The person's main identity, or None if the identity belongs to nobody in scope."""
        return self._de.get(_chave(bruta)) if isinstance(bruta, str) and bruta.strip() else None

    def desde(self, canonica: str) -> str | None:
        """The person's observation start, in UTC (`AAAA-MM-DDTHH:MM:SSZ`), or None (no cutoff): only a session that
        starts at it or later gets in."""
        return self._desde.get(canonica)

    def __repr__(self) -> str:
        return f"Ligacao({len(set(self._de.values()))} pessoas)"


def pessoas(do_cadastro, sal, carregado_em: str, origem: str = ORIGEM) -> list[dict]:
    """The `person` rows, in the columns of §6.1: those in the roster with no deletion request, by pseudonym.
    No column with the identity. `observed_since` carries only the day, in UTC; the instant stays here, for the
    collection."""
    if origem not in tp.ORIGENS_CADASTRO:
        raise ValueError(f"origem do cadastro fora de {tp.ORIGENS_CADASTRO}")
    linhas = []
    for a in conferir(do_cadastro):
        if a["apagar"] is not None:
            continue
        desde = contrato.instante_utc(a["desde"]).date().isoformat() if a["desde"] is not None else None
        linhas.append({"person_id": contrato.pessoa_id(a["identidade"], sal), "team_id": a["time_id"],
                       "observed_since": desde, "roster_origin": origem, "updated_at": carregado_em})
    return sorted(linhas, key=lambda l: l["person_id"])


def pedidos_de_apagar(do_cadastro, sal) -> list[dict]:
    """[{pessoa_id, pedido_em}] of those who asked for deletion (collection stops and the rows go), in pseudonym
    order. `pedido_em` is the day of the request."""
    return sorted(({"pessoa_id": contrato.pessoa_id(a["identidade"], sal), "pedido_em": a["apagar"]}
                   for a in conferir(do_cadastro) if a["apagar"] is not None), key=lambda p: p["pessoa_id"])


def sem_as_pessoas(individuais: dict[str, list[dict]], pessoa_ids) -> dict[str, list[dict]]:
    """The individual tables without these people's rows (deletion). The other tables pass through as they came."""
    fora = set(pessoa_ids)
    return {t: ([l for l in linhas if l.get("person_id") not in fora] if t in tp.INDIVIDUAIS else linhas)
            for t, linhas in individuais.items()}


def ler_sal(variavel: str = SAL_VARIAVEL) -> bytes:
    """The pseudonym salt, from the environment, at each call. Without it, nothing is pseudonymized."""
    valor = os.environ.get(variavel)
    if not valor:
        raise CadastroRecusado("o sal do pseudônimo não está no ambiente: sem ele, a carga não roda")
    return valor.encode("utf-8")


# ------------------------------------------------------------------------------------------------ the adapters

class AdaptadorSintetico(Cadastro):
    """Fictitious people, with the same identities as `fontes.sintetico` and the uneven fictitious teams."""

    nome = "sintetico"

    def __init__(self, semente: int, quantas: int, desde: str | None = "2026-09-01T00:00:00Z"):
        self.semente, self.quantas, self.desde = semente, quantas, desde

    def ler(self) -> list[dict]:
        times = [t for t, _ in tp.TIMES_FICTICIOS]
        return [{"identidade": f"ficticia-{self.semente}-{n}", "outras": [], "time_id": times[n % len(times)],
                 "desde": self.desde, "apagar": None}
                for n in range(1, self.quantas + 1)]


class AdaptadorArquivo(Cadastro):
    """The Installation's roster in a JSON file (a list of people, in the `CAMPOS`), in a restricted place on the
    platform (a volume), never in git. Phase 3: it is what the platform job reads to list the sessions of those in
    scope. The path does not appear in the `repr` nor in an error."""

    nome = "arquivo"

    def __init__(self, caminho):
        self._caminho = caminho

    def ler(self) -> list[dict]:
        import json
        from pathlib import Path
        try:
            return json.loads(Path(self._caminho).read_bytes().decode("utf-8"))
        except (OSError, ValueError, UnicodeDecodeError):
            raise CadastroRecusado("o arquivo do cadastro não se lê como uma lista JSON") from None

    def __repr__(self) -> str:
        return "AdaptadorArquivo()"


class AdaptadorUmaPessoa(Cadastro):
    """The roster of a single person (the pilot): the data comes from the job configuration, never from a file in
    git."""

    nome = "uma_pessoa"

    def __init__(self, identidade: str, desde: str | None = None, outras=(), time_id: str | None = None):
        self._pessoa = {"identidade": identidade, "outras": list(outras), "time_id": time_id, "desde": desde,
                        "apagar": None}

    def ler(self) -> list[dict]:
        return [dict(self._pessoa, outras=list(self._pessoa["outras"]))]

    def __repr__(self) -> str:
        return "AdaptadorUmaPessoa()"

"""The module's people roster (M26, front 3a; architecture §5.2, §6.1 and §9; no consent since 2026-11-25).

The module has no consent: the company says who is in scope, and the roster is that list. The roster adapter only
reads; the core decides. `Roster.read()` returns one row per person: `{identity, other_identities, team_id, since, erase}`,
where:
- `identity` is the person's main identity, and `other_identities`, their identities in other sources (the same person, the
  same pseudonym);
- `since` is the observation start the company may give, a date and time (`AAAA-MM-DDTHH:MM:SSZ`: only a conversation
  that starts at it or later gets in), or null (everything the source keeps, within the collection window);
- `erase` is the deletion request, with its day (`AAAA-MM-DD`), or null. The right to deletion does not depend on
  consent.

Without a roster, nothing is collected (closed by default). From here come, in memory only:
- the `IdentityLink`: the identities of those in the roster with no deletion request, so the source adapter lists only
  their sessions;
- the `person` rows, by pseudonym (`contrato.person_id`, HMAC with the Installation's salt);
- the deletion requests: stop collecting and delete from the individual tables.

The raw identifier does not leave here: no row, no error message and no summary carries it. The salt comes from the
environment, read at each call, never from a file.
"""

from __future__ import annotations

import os
import re

import contrato
import tabelas_pessoas as tp

FIELDS = ("identity", "other_identities", "team_id", "since", "erase")
ORIGIN = "instalacao"  # the Installation's roster; `bep` is the roster that a consuming plugin (the BEP) delivers
SALT_VARIABLE = "BEHAVIORS_SALT"
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_TEAM = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")


class RosterRejected(Exception):
    """The roster cannot be used as it is. The message states only the person's position, never the identity."""


class Roster:
    """The interface of a people roster. `name` identifies the adapter."""

    name = ""

    def read(self) -> list[dict]:
        raise NotImplementedError


def _key(identity: str) -> str:
    return identity.strip().lower()


def check(roster_rows) -> list[dict]:
    """The people in the roster, checked. Outside the format, or with the same identity in two people,
    `RosterRejected`."""
    if not isinstance(roster_rows, list):
        raise RosterRejected("o cadastro não devolveu uma lista de pessoas")
    seen: set[str] = set()
    for i, a in enumerate(roster_rows, 1):
        where = f"pessoa {i}"
        if not isinstance(a, dict) or set(a) != set(FIELDS):
            raise RosterRejected(f"{where}: os campos devem ser {', '.join(FIELDS)}")
        ids = [a["identity"], *(a["other_identities"] if isinstance(a["other_identities"], list) else [None])]
        if not all(isinstance(x, str) and x.strip() for x in ids):
            raise RosterRejected(f"{where}: identidade vazia, ou outras fora de uma lista de textos")
        if a["team_id"] is not None and not (isinstance(a["team_id"], str) and _TEAM.fullmatch(a["team_id"])):
            raise RosterRejected(f"{where}: time_id fora do formato")
        if a["since"] is not None and (not isinstance(a["since"], str) or _DAY.fullmatch(a["since"])
                                       or contrato.utc_instant(a["since"]) is None):
            raise RosterRejected(f"{where}: desde é nulo ou uma data e hora (AAAA-MM-DDTHH:MM:SSZ)")
        if a["erase"] is not None and not (isinstance(a["erase"], str) and _DAY.fullmatch(a["erase"])):
            raise RosterRejected(f"{where}: apagar é nulo ou o dia do pedido (AAAA-MM-DD)")
        keys = {_key(x) for x in ids}
        if keys & seen:
            raise RosterRejected(f"{where}: uma identidade dela já está noutra pessoa")
        seen |= keys
    return roster_rows


class IdentityLink:
    """The identities of those in the roster with no deletion request, in memory only, with each person's observation
    start (when the company gave it)."""

    def __init__(self, roster_rows):
        self._by_identity: dict[str, str] = {}
        self._since: dict[str, str] = {}
        for a in check(roster_rows):
            if a["erase"] is not None:
                continue
            main = _key(a["identity"])
            if a["since"] is not None:
                self._since[main] = contrato.utc_text(contrato.utc_instant(a["since"]))
            for x in [a["identity"], *a["other_identities"]]:
                self._by_identity[_key(x)] = main

    def identities(self) -> set[str]:
        """All identities of the people in scope, with each one's other identities."""
        return set(self._by_identity)

    def canonical(self, raw) -> str | None:
        """The person's main identity, or None if the identity belongs to nobody in scope."""
        return self._by_identity.get(_key(raw)) if isinstance(raw, str) and raw.strip() else None

    def since(self, canonical: str) -> str | None:
        """The person's observation start, in UTC (`AAAA-MM-DDTHH:MM:SSZ`), or None (no cutoff): only a session that
        starts at it or later gets in."""
        return self._since.get(canonical)

    def __repr__(self) -> str:
        return f"IdentityLink({len(set(self._by_identity.values()))} pessoas)"


def person_rows(roster_rows, salt, loaded_at: str, origin: str = ORIGIN) -> list[dict]:
    """The `person` rows, in the columns of §6.1: those in the roster with no deletion request, by pseudonym.
    No column with the identity. `observed_since` carries only the day, in UTC; the instant stays here, for the
    collection."""
    if origin not in tp.ORIGENS_CADASTRO:
        raise ValueError(f"origem do cadastro fora de {tp.ORIGENS_CADASTRO}")
    lines = []
    for a in check(roster_rows):
        if a["erase"] is not None:
            continue
        since = contrato.utc_instant(a["since"]).date().isoformat() if a["since"] is not None else None
        lines.append({"person_id": contrato.person_id(a["identity"], salt), "team_id": a["team_id"],
                      "observed_since": since, "roster_origin": origin, "updated_at": loaded_at})
    return sorted(lines, key=lambda l: l["person_id"])


def erase_requests(roster_rows, salt) -> list[dict]:
    """[{person_id, requested_on}] of those who asked for deletion (collection stops and the rows go), in pseudonym
    order. `requested_on` is the day of the request."""
    return sorted(({"person_id": contrato.person_id(a["identity"], salt), "requested_on": a["erase"]}
                   for a in check(roster_rows) if a["erase"] is not None), key=lambda p: p["person_id"])


def without_people(individual: dict[str, list[dict]], person_ids) -> dict[str, list[dict]]:
    """The individual tables without these people's rows (deletion). The other tables pass through as they came."""
    excluded = set(person_ids)
    return {t: ([l for l in lines if l.get("person_id") not in excluded] if t in tp.INDIVIDUAIS else lines)
            for t, lines in individual.items()}


def read_salt(variable: str = SALT_VARIABLE) -> bytes:
    """The pseudonym salt, from the environment, at each call. Without it, nothing is pseudonymized."""
    value = os.environ.get(variable)
    if not value:
        raise RosterRejected("o sal do pseudônimo não está no ambiente: sem ele, a carga não roda")
    return value.encode("utf-8")


# ------------------------------------------------------------------------------------------------ the adapters

class SyntheticRoster(Roster):
    """Fictitious people, with the same identities as `fontes.sintetico` and the uneven fictitious teams."""

    name = "sintetico"

    def __init__(self, seed: int, count: int, since: str | None = "2026-09-01T00:00:00Z"):
        self.seed, self.count, self.since = seed, count, since

    def read(self) -> list[dict]:
        teams = [t for t, _ in tp.TIMES_FICTICIOS]
        return [{"identity": f"ficticia-{self.seed}-{n}", "other_identities": [], "team_id": teams[n % len(teams)],
                 "since": self.since, "erase": None}
                for n in range(1, self.count + 1)]


class FileRoster(Roster):
    """The Installation's roster in a JSON file (a list of people, in the `FIELDS`), in a restricted place on the
    platform (a volume), never in git. Phase 3: it is what the platform job reads to list the sessions of those in
    scope. The path does not appear in the `repr` nor in an error."""

    name = "arquivo"

    def __init__(self, path):
        self._path = path

    def read(self) -> list[dict]:
        import json
        from pathlib import Path
        try:
            return json.loads(Path(self._path).read_bytes().decode("utf-8"))
        except (OSError, ValueError, UnicodeDecodeError):
            raise RosterRejected("o arquivo do cadastro não se lê como uma lista JSON") from None

    def __repr__(self) -> str:
        return "FileRoster()"


class SinglePersonRoster(Roster):
    """The roster of a single person (the pilot): the data comes from the job configuration, never from a file in
    git."""

    name = "uma_pessoa"

    def __init__(self, identity: str, since: str | None = None, other_identities=(), team_id: str | None = None):
        self._person = {"identity": identity, "other_identities": list(other_identities), "team_id": team_id,
                        "since": since, "erase": None}

    def read(self) -> list[dict]:
        return [dict(self._person, other_identities=list(self._person["other_identities"]))]

    def __repr__(self) -> str:
        return "SinglePersonRoster()"

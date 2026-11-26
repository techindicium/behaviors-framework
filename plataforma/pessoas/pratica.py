"""D115, the practice test bridge: what the plugin publishes in the registry, loaded into the people tables.

The plugin pushes, through an accepted request, a `pratica/<projeto>/<conversa>.jsonl` to the practice branch of the
registry repository, one `practice-record/1` line per judged occurrence (`bep/esquemas/pratica-registro/1.schema.json`):
no excerpt, no event id and no record of who wrote it. Here:
- **the origin** comes from outside, through the format (`ponta`, `arquivos`, `ler` and `autores`, those of the conduct
  origin): the module does not import `plataforma/tabelas/` nor `registro.py` (D-P1, D-P23) and repeats in its own
  source what it needs;
- **the marker** is the tip commit: the same tip is not read again (`job.rodar`, `reler` rereads everything); since
  the request only appends, reading the whole branch at each new tip is incremental through what the destination
  already has (a conversation already judged with the same pair of versions does not come back, the `--manual` path);
- **the person** is the project owner: the account (`login`) of the first author of the `projeto/<projeto>` branch,
  the same owner rule as in the funnel (repeated here, D-P23). Only someone `identity_of` recognizes gets in (the
  roster, or the closed list of the test bridge, account → identity); the pseudonym is the HMAC of the identity with
  the salt, as in the rest of the module. The account does not leave here. The module has no consent (2026-11-25):
  consent on the plugin side belongs to the plugin;
- **the file** becomes `person-consolidated/1` (one line for the conversation and one per occurrence, `ref` null,
  `adaptador` null, `estado` julgada) and goes through `contrato.validate_consolidated`. The `proficiencia` is not
  pushed (C4 of 7a): it comes back with a column, a decision and a notice.

D116 (2): the same request may carry `descoberta/<projeto>/<conversa>.jsonl`, the discovery from the closing
(`discovery-record/1`, the paraphrase only). `read_closing` reads it with the same owner and the same cutoff; the job
takes it to discovery, which checks the mask and the forbidden terms again.

Rejections per file, with the reason name only: `fora_do_caminho`, `sem_autor`, `fora_do_cadastro`,
`fora_do_contrato` and `antes_do_inicio`. No message carries a line value, account or path.
"""

from __future__ import annotations

import json
import re

import contrato

DIR = "pratica/"
PROJECT_BRANCH_PREFIX = "projeto/"
SCHEMA = "practice-record/1"
MARK = "pratica:"
PATH_RE = re.compile(r"pratica/([a-z0-9]+(?:-[a-z0-9]+)*-[a-z0-9]{4})/([A-Za-z0-9][A-Za-z0-9._-]{0,79})\.jsonl")
# the conversation fields, equal in every line of the file (those of `registro.CAMPOS_DA_CONVERSA_NA_PRATICA`)
CONVERSATION_FIELDS = ("project", "conversation", "judged_at", "day", "surface", "source_type", "bep_context", "rung",
                       "source_level", "language", "events", "triggered_dimensions", "catalog_version",
                       "judge_version", "judges")
# the occurrence fields, with the same names as in `person-consolidated/1`
OBSERVATION_FIELDS = ("behavior", "dimension", "n", "verdict", "na_reason", "clause_id", "step", "guided",
                      "confirmed", "judged_by")
FIELDS = frozenset(("schema",) + CONVERSATION_FIELDS + OBSERVATION_FIELDS)
REASONS = ("fora_do_caminho", "sem_autor", "fora_do_cadastro", "fora_do_contrato", "antes_do_inicio")


def mark(tip: str | None) -> str:
    """The source marker: the tip commit, or `pratica:sem_branch`."""
    return MARK + (tip or "sem_branch")


def owner(authors) -> str | None:
    """The account (`login`) of the branch's first author, or None (the rule of `funil.dono_da_branch`, repeated,
    D-P23)."""
    first = (list(authors or []) or [None])[0] or {}
    return str(first["login"]) if isinstance(first, dict) and first.get("login") else None


def to_consolidated(text: str, project: str, conversation: str, person_id: str, salt) -> list[dict]:
    """The `person-consolidated/1` lines of a practice file. Outside the format, `ValueError` with no value."""
    try:
        lines = [json.loads(l) for l in text.replace("\r\n", "\n").split("\n") if l.strip()]
    except ValueError:
        raise ValueError("não é JSON") from None
    if not lines or any(not isinstance(l, dict) or set(l) != FIELDS or l["schema"] != SCHEMA for l in lines):
        raise ValueError(f"fora do {SCHEMA}")
    if any((l["project"], l["conversation"]) != (project, conversation) for l in lines):
        raise ValueError("o projeto ou a conversa não são os do caminho")
    if len({json.dumps({k: l[k] for k in CONVERSATION_FIELDS}, sort_keys=True) for l in lines}) != 1:
        raise ValueError("os campos da conversa mudam de uma linha para outra")
    c = lines[0]
    cid = contrato.conversation_id(conversation, salt)
    out = [{"schema": contrato.CONSOLIDATED_SCHEMA, "type": "conversa", "conversation_id": cid, "person_id": person_id,
            "surface": c["surface"], "source_type": c["source_type"],
            "adapter": None, "bep_context": c["bep_context"], "rung": c["rung"], "events": c["events"],
            "triggered_dimensions": c["triggered_dimensions"], "judged_at": c["judged_at"], "day": c["day"],
            "catalog_version": c["catalog_version"], "judge_version": c["judge_version"], "judges": c["judges"],
            "source_level": c["source_level"], "language": c["language"], "status": "julgada"}]
    out += [{"schema": contrato.CONSOLIDATED_SCHEMA, "type": "ocorrencia", "conversation_id": cid,
             "person_id": person_id, **{k: l[k] for k in OBSERVATION_FIELDS}, "ref": None}
            for l in lines]
    if contrato.validate_consolidated(out):
        raise ValueError("fora do person-consolidated/1")
    return out


def _owned_files(origin, tip: str, folder: str, path_re, identity_of, salt) -> tuple[list[tuple], list[str]]:
    """([(path, project, conversation, person_id, identity)], rejections) of the files in `folder` at the tip: the path in
    the format and the project with an owner in the roster (or in the test bridge list)."""
    paths = sorted(c for c, s in origin.arquivos(tip).items() if c.startswith(folder) and s)
    rejections, valid, owners = [], [], {}
    for path in paths:
        m = path_re.fullmatch(path)
        if not m:
            rejections.append("fora_do_caminho")
            continue
        project = m.group(1)
        if project not in owners:
            owners[project] = owner(origin.autores(PROJECT_BRANCH_PREFIX + project))
        if owners[project] is None:
            rejections.append("sem_autor")
            continue
        identity = identity_of(owners[project])
        if not identity:
            rejections.append("fora_do_cadastro")
            continue
        valid.append((path, project, m.group(2), contrato.person_id(identity, salt), identity))
    return valid, rejections


def before_start(day, identity, since_of) -> bool:
    """C2 of the D115 critique, the module side: a conversation whose day is before the day observation starts
    (`since_of(identity)`, the roster's `since`) is left out, like the collection one (`fontes.interface`). By day.
    Without `since_of` (the closed list of the test bridge) or without the person's `since`, there is no cutoff. With
    `since`, an unreadable day is also left out."""
    if since_of is None:
        return False
    since = since_of(identity)
    if since is None:
        return False
    return not (isinstance(since, str) and isinstance(day, str) and bool(_DAY.fullmatch(day)) and day >= since[:10])


def read(origin, identity_of, salt, tip: str | None = None, since_of=None) -> tuple[list[dict], list[str]]:
    """(the consolidated lines, the rejection reasons, one per rejected file, in path order) of the practice branch
    at `tip` (without it, the origin's). `identity_of(account)` returns the person's identity in the roster, or
    None; `since_of(identity)`, the start of their observation, and a conversation before it is rejected
    (`before_start`). The origin's failures propagate (the job counts them as a source failure, by type only)."""
    tip = tip or origin.ponta()
    if not tip:
        return [], []
    lines = []
    valid, rejections = _owned_files(origin, tip, DIR, PATH_RE, identity_of, salt)
    texts = origin.ler(tip, [v[0] for v in valid]) if valid else {}
    for path, project, conversation, pid, identity in valid:
        try:
            new_lines = to_consolidated(texts.get(path, ""), project, conversation, pid, salt)
        except ValueError:
            rejections.append("fora_do_contrato")
            continue
        if before_start(new_lines[0]["day"], identity, since_of):
            rejections.append("antes_do_inicio")
            continue
        lines += new_lines
    return lines, rejections


# --------------------------------------------------------------------------------------------- D116 (2), the closing

DISCOVERY_DIR = "descoberta/"
DISCOVERY_SCHEMA = "discovery-record/1"
DISCOVERY_PATH_RE = re.compile(
    r"descoberta/([a-z0-9]+(?:-[a-z0-9]+)*-[a-z0-9]{4})/([A-Za-z0-9][A-Za-z0-9._-]{0,79})\.jsonl")
LINE_FIELDS = ("schema", "type", "project", "conversation", "day", "session_version")
COUNTS = ("patterns", "discarded_by_skeptic", "rejected_by_evidence", "rejected_by_data", "rejected_by_term",
          "rejected_by_copy", "held_by_risk", "candidates")
PARAPHRASE = ("name", "intent", "trigger", "action", "situation", "mode")
# those of `descoberta.RISK_TYPES` and `descoberta.SIDES` (the plugin's schema fixes them; there is a test)
RISK_TYPES = ("exposicao_de_dados", "credencial", "acao_irreversivel_sem_conferir", "decisao_sem_verificacao",
              "regra_da_empresa", "nenhum")
# S2 of D116: the critical ones from the Core table (`descoberta.critical_types()`, `registro.TIPOS_CRITICOS_DA_DESCOBERTA`)
# are not pushed with the paraphrase; a file that carries one of them is outside the contract, as in the registry check
CORE_CRITICAL_TYPES = ("credencial", "exposicao_de_dados")
SIDES = ("boa_pratica", "ma_pratica")
MAX_TEXT = 400
_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_VERSION = re.compile(r"[0-9a-f]{12}")
_REAL_DATA = re.compile(r"R\$\s*\d|\b[\w.+-]+@[\w-]+\.[\w.]+\b")  # the registry's (`registro.DADO_REAL`), repeated


def _is_count(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def to_closing(text: str, project: str, conversation: str, person_id: str, salt) -> dict:
    """{conversation_id, person_id, day, count, candidates} of a `discovery-record/1` file, with the registry's
    request check repeated (D-P23): the count first, the candidates in order and as many as it says, the closed
    fields, the project and conversation from the path, the same day and version. Otherwise, `ValueError` with no
    value."""
    try:
        lines = [json.loads(l) for l in text.replace("\r\n", "\n").split("\n") if l.strip()]
    except ValueError:
        raise ValueError("não é JSON") from None
    if not lines or not all(isinstance(l, dict) for l in lines) or _REAL_DATA.search(text):
        raise ValueError(f"fora do {DISCOVERY_SCHEMA}")
    count_line, candidate_lines = lines[0], lines[1:]
    ok = (set(count_line) == set(LINE_FIELDS + COUNTS) and count_line["type"] == "count"
          and all(_is_count(count_line[k]) for k in COUNTS) and count_line["candidates"] == len(candidate_lines)
          and all(set(c) == set(LINE_FIELDS + ("order",) + PARAPHRASE + ("side", "risk_type"))
                  and c["type"] == "candidate" and c["order"] == i
                  and all(isinstance(c[k], str) and c[k].strip() and len(c[k]) <= MAX_TEXT for k in PARAPHRASE)
                  and _NAME.fullmatch(c["name"]) and c["side"] in SIDES and c["risk_type"] in RISK_TYPES
                  and c["risk_type"] not in CORE_CRITICAL_TYPES
                  for i, c in enumerate(candidate_lines, 1))
          and all(l["schema"] == DISCOVERY_SCHEMA and (l["project"], l["conversation"]) == (project, conversation)
                  for l in lines)
          and len({(l["day"], l["session_version"]) for l in lines}) == 1
          and isinstance(count_line["day"], str) and _DAY.fullmatch(count_line["day"])
          and isinstance(count_line["session_version"], str) and _VERSION.fullmatch(count_line["session_version"]))
    if not ok:
        raise ValueError(f"fora do {DISCOVERY_SCHEMA}")
    return {"conversation_id": contrato.conversation_id(conversation, salt), "person_id": person_id,
            "day": count_line["day"], "count": {k: count_line[k] for k in COUNTS},
            "candidates": [{k: c[k] for k in ("order",) + PARAPHRASE + ("side", "risk_type")}
                           for c in candidate_lines]}


def read_closing(origin, identity_of, salt, tip: str | None = None, since_of=None) -> tuple[list[dict], list[str]]:
    """D116 (2): (the closing conversations, the rejections per file) from the `descoberta/` folder of the same
    branch, with the same owner and the same cutoff by the practice's observation start. The job takes them to
    discovery, which checks the mask and the terms again."""
    tip = tip or origin.ponta()
    if not tip:
        return [], []
    valid, rejections = _owned_files(origin, tip, DISCOVERY_DIR, DISCOVERY_PATH_RE, identity_of, salt)
    texts = origin.ler(tip, [v[0] for v in valid]) if valid else {}
    entries = []
    for path, project, conversation, pid, identity in valid:
        try:
            e = to_closing(texts.get(path, ""), project, conversation, pid, salt)
        except ValueError:
            rejections.append("fora_do_contrato")
            continue
        if before_start(e["day"], identity, since_of):
            rejections.append("antes_do_inicio")
            continue
        entries.append(e)
    return entries, rejections


def identities_from_list(accounts: dict):
    """The test bridge without a roster: the closed list {account: identity} of who is in scope (with the product
    owner's OK). An account outside it does not get in. Without a list, nobody gets in."""
    if not isinstance(accounts, dict) or any(not isinstance(k, str) or not isinstance(v, str) or not v.strip()
                                             for k, v in accounts.items()):
        raise ValueError("a lista de contas deve ser um objeto conta → identidade, com textos")
    keys = {k.strip().lower(): v for k, v in accounts.items()}
    return lambda account: keys.get(str(account).strip().lower())

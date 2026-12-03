"""The folders of the restricted storage (the job's `--restricted`): one name per folder, defined here and used by every
module that reads or writes there.

```
<restricted>/
  conversations/<day>/<person_id>/<conversation_id>.jsonl   the masked conversations collection stored (job.py)
  judgments/<day>/<person_id>/<conversation_id>/            the judge's working folder (job.py, model_judge.py)
  judgments/<day>/<person_id>/<conversation_id>.staging/    a new judgment in progress, swapped in only when complete
  judgments/<day>/<person_id>/<conversation_id>.swap        the staging folder is complete and replacing it (a file)
  queries/<day>/<person_id>/<access_id>.json                the result of each individual read (job.py)
  cost/<YYYY-MM>.json                                       the month's accumulated cost (run_cost.py)
  discovery/                                                the discovery state and its drafts (discovery.py)
    runs/<day>/requests/<stage>/                            a round's requests to the agents
    runs/<day>/responses/<stage>/                           the agents' answers
    candidates/<new_behavior_id>/BEHAVIOR.md                the draft of a promoted new behavior
  audit/<YYYY-MM>/sample.json                               the month's blind sample for the human audit (audit.py)
  audit/<YYYY-MM>/answers.json                              the auditor's answers to that sample
  audit/<YYYY-MM>/key.json                                  the job's check of each item, never handed out
```

The files inside these folders are named here too (`*_FILE`).

A storage that an earlier version of the job wrote has some of these folders and files under other names (`EARLIER_*`).
The job never renames by itself: `check` stops before anything is written, with a fixed message that says what to
rename to what (`LayoutError`). The message has names only, with placeholders for the day, person, conversation and
dimension folders, never an id or a file's content."""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import people_judge as jp  # noqa: E402

CONVERSATIONS = "conversations"
JUDGMENTS = "judgments"
QUERIES = "queries"
COST = "cost"
DISCOVERY = "discovery"
RUNS = "runs"
CANDIDATES = "candidates"
REQUESTS = "requests"
RESPONSES = "responses"
AUDIT = "audit"
# next to each working folder P, in the same person's folder (so deletion and retention reach them with P): the new
# judgment is written in the folder P + STAGING_SUFFIX and replaces P only when complete; the file P + SWAP_SUFFIX says
# the staging folder is complete and the swap is under way, and in which phase (model_judge.py)
STAGING_SUFFIX = ".staging"
SWAP_SUFFIX = ".swap"

# the files, per folder
# in `discovery/` (discovery.py, job.py)
STATE_FILE = "state.json"                  # the discovery state
SEEN_FILE = "seen.txt"                     # the conversations that already had their turn in the sample
LEGACY_LAST_DAY_FILE = "last_day.txt"      # the earlier per-day marker, read only to migrate to SEEN_FILE
# in each round, `discovery/runs/<day>/` (discovery.py, job.py)
SAMPLE_FILE = "sample.json"                # the round's sample
REQUEST_LIST_PREFIX = "requests-"          # `requests-<stage>.txt`: the list of a stage's requests
CANDIDATES_FILE = "candidates.json"        # the candidates the debate closed
COUNTS_FILE = "counts.json"                # the counts of the classifier step
MERGE_FILE = "merge.json"                  # the siblings of each candidate, for the merge step
ASKED_AGAIN_FILE = "asked_again.json"      # the requests that went back to the agent because of the long reason
DISCOVERY_VERSION_FILE = "discovery_version.txt"  # the version of what the classifier read
# in each conversation's working folder P, `judgments/<day>/<person_id>/<conversation_id>/` (people_judge.py,
# model_judge.py). The judge's own files are named in people_judge, a piece that imports only the package and the
# standard library (D76); they are taken from there.
CONTEXT_FILE = jp.CONTEXT_FILE             # what the program keeps for the consolidation (no text)
EVENTS_FILE = jp.EVENTS_FILE               # one line per event
EVENTS_REST_FILE = jp.REST_FILE            # the parts of a long message
EXCERPT_EVENTS_FILE = jp.EXCERPT_EVENTS_FILE
EXCERPT_EVENTS_REST_FILE = jp.EXCERPT_REST_FILE
CODE_EVENTS_FILE = "code-events.jsonl"
RETRY_FILE = jp.RETRY_FILE                 # what the consolidation returns to the judge
RESULT_FILE = jp.RESULT_FILE               # the consolidated occurrences, without text
UNFINISHED_FILE = "unfinished.txt"         # the mark of a conversation the judge did not finish
# in each dimension folder of P, `P/<dimension>/` and `P/<dimension>/second/`
DOSSIER_FILE = jp.DOSSIER_FILE             # a judge's request
JUDGMENT_FILE = jp.JUDGMENT_FILE           # the judge's answer
SECOND = jp.SECOND                         # the second reading's folder inside a dimension folder
# in a configuration folder of `run.py` (outside the restricted storage)
DOSSIERS_LIST_FILE = "dossiers.txt"
SECOND_READINGS_FILE = "second_readings.txt"

# the earlier name of each folder, per level: at the root, inside `discovery/` and inside each round
EARLIER_ROOT = {"conversas": CONVERSATIONS, "julgamentos": JUDGMENTS, "consultas": QUERIES, "custo": COST,
                "descoberta": DISCOVERY}
EARLIER_DISCOVERY = {"rodadas": RUNS, "candidatos": CANDIDATES}
EARLIER_RUN = {"pedidos": REQUESTS, "respostas": RESPONSES}
# the earlier name of each file, per folder
EARLIER_DISCOVERY_FILES = {"estado.json": STATE_FILE, "vistas.txt": SEEN_FILE, "ultimo_dia.txt": LEGACY_LAST_DAY_FILE}
EARLIER_RUN_FILES = {"amostra.json": SAMPLE_FILE, "candidatos.json": CANDIDATES_FILE, "contagens.json": COUNTS_FILE,
                     "juntar.json": MERGE_FILE, "de-novo.json": ASKED_AGAIN_FILE,
                     "versao_descoberta.txt": DISCOVERY_VERSION_FILE}
EARLIER_REQUEST_LIST_PREFIX = "pedidos-"  # `pedidos-<stage>.txt`, now `requests-<stage>.txt`
EARLIER_P_FILES = {"contexto.json": CONTEXT_FILE, "eventos.jsonl": EVENTS_FILE, "eventos-resto.jsonl": EVENTS_REST_FILE,
                   "eventos-trechos.jsonl": EXCERPT_EVENTS_FILE,
                   "eventos-trechos-resto.jsonl": EXCERPT_EVENTS_REST_FILE, "codigo-eventos.jsonl": CODE_EVENTS_FILE,
                   "volta.json": RETRY_FILE, "resultado.json": RESULT_FILE, "nao_terminou.txt": UNFINISHED_FILE}
EARLIER_DIMENSION_FILES = {"dossie.json": DOSSIER_FILE, "julgamento.json": JUDGMENT_FILE}
DAY = "<day>"  # the round folders are listed by this placeholder, never by their name
# the folders below `judgments/` are listed by placeholders too, never by their name
P = f"{DAY}/<person_id>/<conversation_id>"
DIMENSION = "<dimension>"

MESSAGE = ("the restricted storage has folders or files under names this job does not read; nothing was written. "
           "Rename each one, in this order (in every folder the placeholder stands for), and run the job again: ")


class LayoutError(Exception):
    """The restricted storage has a folder or file under an earlier name. Nothing was written; the message is fixed
    text with names only, never an id or a file's content."""


def _found(base: Path, earlier: dict[str, str]) -> list[tuple[str, str]]:
    """The (earlier, current) pairs of `base` whose earlier folder exists and whose current one does not."""
    return [(old, new) for old, new in earlier.items() if (base / old).is_dir() and not (base / new).exists()]


def _found_files(base: Path, earlier: dict[str, str]) -> set[tuple[str, str]]:
    """The (earlier, current) pairs of `base` whose earlier file exists and whose current one does not."""
    return {(old, new) for old, new in earlier.items() if (base / old).is_file() and not (base / new).exists()}


def _found_lists(run: Path) -> set[tuple[str, str]]:
    """The `pedidos-<stage>.txt` lists of a round without their `requests-<stage>.txt`."""
    out = set()
    for f in run.glob(f"{EARLIER_REQUEST_LIST_PREFIX}*.txt"):
        new = REQUEST_LIST_PREFIX + f.name[len(EARLIER_REQUEST_LIST_PREFIX):]
        if f.is_file() and not (run / new).exists():
            out.add((f.name, new))
    return out


def _dirs(base: Path) -> list[Path]:
    return sorted(p for p in base.iterdir() if p.is_dir()) if base.is_dir() else []


def _judgment_files(judgments: Path) -> list[tuple[str, str]]:
    """The earlier file names in the working folders P below `judgments/` (P itself, each dimension folder and its
    second reading), once each, with placeholders in place of the folder names."""
    in_p: set[tuple[str, str]] = set()
    in_dimension: set[tuple[str, str]] = set()
    in_second: set[tuple[str, str]] = set()
    for day in _dirs(judgments):
        for person in _dirs(day):
            for p in _dirs(person):
                in_p |= _found_files(p, EARLIER_P_FILES)
                for d in _dirs(p):
                    in_dimension |= _found_files(d, EARLIER_DIMENSION_FILES)
                    in_second |= _found_files(d / SECOND, EARLIER_DIMENSION_FILES)
    return ([(f"{P}/{DIMENSION}/{SECOND}/{old}", new) for old, new in sorted(in_second)]
            + [(f"{P}/{DIMENSION}/{old}", new) for old, new in sorted(in_dimension)]
            + [(f"{P}/{old}", new) for old, new in sorted(in_p)])


def _present(base: Path, name: str, earlier: dict[str, str]) -> str | None:
    """The folder of `name` in `base`: under the current name, or else under the earlier one, or None."""
    if (base / name).is_dir():
        return name
    return next((o for o, n in earlier.items() if n == name and (base / o).is_dir()), None)


def renames(restricted) -> list[tuple[str, str]]:
    """The renames the storage needs, as (path relative to `restricted`, new name), the deepest first, so that they
    can be done in the listed order. The round folders come once, as `<day>`, when any round has the folder."""
    root = Path(restricted)
    out: list[tuple[str, str]] = []
    disc = _present(root, DISCOVERY, EARLIER_ROOT)
    if disc is not None:
        runs = _present(root / disc, RUNS, EARLIER_DISCOVERY)
        if runs is not None:
            in_runs: set[tuple[str, str]] = set()
            run_files: set[tuple[str, str]] = set()
            for run in _dirs(root / disc / runs):
                in_runs.update(_found(run, EARLIER_RUN))
                run_files |= _found_files(run, EARLIER_RUN_FILES) | _found_lists(run)
            out += [(f"{disc}/{runs}/{DAY}/{old}", new) for old, new in sorted(in_runs)]
            out += [(f"{disc}/{runs}/{DAY}/{old}", new) for old, new in sorted(run_files)]
        out += [(f"{disc}/{old}", new) for old, new in sorted(_found_files(root / disc, EARLIER_DISCOVERY_FILES))]
        out += [(f"{disc}/{old}", new) for old, new in _found(root / disc, EARLIER_DISCOVERY)]
    judgments = _present(root, JUDGMENTS, EARLIER_ROOT)
    if judgments is not None:
        out += [(f"{judgments}/{path}", new) for path, new in _judgment_files(root / judgments)]
    out += _found(root, EARLIER_ROOT)
    return out


def message(pairs: list[tuple[str, str]]) -> str:
    return MESSAGE + "; ".join(f"{path} -> {new}" for path, new in pairs) + "."


def check(restricted) -> None:
    """Stops (`LayoutError`) when the restricted storage has a folder or file under an earlier name and not under the current
    one. Without the storage, or with it still empty, nothing to check."""
    if restricted is None or not Path(restricted).is_dir():
        return
    pairs = renames(restricted)
    if pairs:
        raise LayoutError(message(pairs))

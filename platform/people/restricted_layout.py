"""The folders of the restricted storage (the job's `--restricted`): one name per folder, defined here and used by every
module that reads or writes there.

```
<restricted>/
  conversations/<day>/<person_id>/<conversation_id>.jsonl   the masked conversations collection stored (job.py)
  judgments/<day>/<person_id>/<conversation_id>/            the judge's working folder (job.py, model_judge.py)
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

A storage that an earlier version of the job wrote has some of these folders under other names (`EARLIER_*`). The job
never renames a folder by itself: `check` stops before anything is written, with a fixed message that says which folder
to rename to which (`LayoutError`). The message has folder names only, never a file or its content."""

from __future__ import annotations

from pathlib import Path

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

# the earlier name of each folder, per level: at the root, inside `discovery/` and inside each round
EARLIER_ROOT = {"conversas": CONVERSATIONS, "julgamentos": JUDGMENTS, "consultas": QUERIES, "custo": COST,
                "descoberta": DISCOVERY}
EARLIER_DISCOVERY = {"rodadas": RUNS, "candidatos": CANDIDATES}
EARLIER_RUN = {"pedidos": REQUESTS, "respostas": RESPONSES}
DAY = "<day>"  # the round folders are listed by this placeholder, never by their name

MESSAGE = ("the restricted storage has folders under names this job does not read; nothing was written. Rename each "
           "one, in this order, and run the job again: ")


class LayoutError(Exception):
    """The restricted storage has a folder under an earlier name. Nothing was written; the message is fixed text with
    folder names only."""


def _found(base: Path, earlier: dict[str, str]) -> list[tuple[str, str]]:
    """The (earlier, current) pairs of `base` whose earlier folder exists and whose current one does not."""
    return [(old, new) for old, new in earlier.items() if (base / old).is_dir() and not (base / new).exists()]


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
            for run in sorted(p for p in (root / disc / runs).iterdir() if p.is_dir()):
                in_runs.update(_found(run, EARLIER_RUN))
            out += [(f"{disc}/{runs}/{DAY}/{old}", new) for old, new in sorted(in_runs)]
        out += [(f"{disc}/{old}", new) for old, new in _found(root / disc, EARLIER_DISCOVERY)]
    out += _found(root, EARLIER_ROOT)
    return out


def message(pairs: list[tuple[str, str]]) -> str:
    return MESSAGE + "; ".join(f"{path} -> {new}" for path, new in pairs) + "."


def check(restricted) -> None:
    """Stops (`LayoutError`) when the restricted storage has a folder under an earlier name and not under the current
    one. Without the storage, or with it still empty, nothing to check."""
    if restricted is None or not Path(restricted).is_dir():
        return
    pairs = renames(restricted)
    if pairs:
        raise LayoutError(message(pairs))

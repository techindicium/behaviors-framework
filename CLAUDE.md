# CLAUDE.md

Guidance for Claude Code in this repository.

## What this is

`behaviors-framework` (remote `techindicium/behaviors-framework`) measures how people in a company use AI, against a catalog of good-practice behaviors, from the AI tool's telemetry. It is its own product and runs alone; other products can consume it pinned to a commit. Start with `README.md`, then `STATUS.md` (state, decisions, what is next), then the top of `JOURNAL.md` (the latest changes).

## Keeping the project up to date

Every pull request, in the same pull request:
1. **`JOURNAL.md`:** adds one entry at the top, under the day. The entry says what changed for someone using the framework, the decisions and why, and the PR number.
2. **`STATUS.md`:** updates the current state. Remove what is done from "What comes next", and add what is now known to be missing.
3. **`CLAUDE.md`:** updated whenever the change touches a rule, a command, the folder layout or the test count stated here.

Before opening the pull request, read the three again against the diff. A change that leaves any of them out of date is not finished.

## Rules that are never broken

- **No real data in git:** no names, e-mails, business values or conversations. Examples are synthetic.
- **Never print the salt or any secret.** Never read `.env`, `*.pem`, `*.key` or other secret files.
- **Python standard library only, 3.9 or newer.** Every `open`/`read_text`/`write_text` takes `encoding`. Tests never depend on the clock.
- **No tool or vendor name in the core.** It appears only in the adapter file for that tool (`platform/monitoring/adapters/`, `platform/people/adapters/`).
- **Every table is born with a semantic layer** (grain, key, relations, description of each column), in `platform/people/semantics/`.
- **The model never writes a number** in a table; numbers come from code.
- **Minimum group for company-level numbers: 3** (an Installation may raise it, never lower it).
- **Both English and Portuguese conversations** must work; the mask recognizes both.
- **Git:** never rewrite history; `main` only by PR, merged by the product owner (the adev merge-guard blocks agents; do not bypass it). Commit messages start with `construtora frame: `, then say in English what changed in the code, for someone reading the file history (no work-process talk: no stage, layer or workflow names). One commit per finished piece of work; squash local checkpoint commits before pushing. Pause mid-work only with a green commit, or a marked stash restored by SHA, never `pop`.
- **Bash:** one command per call, no `&&` or `;` (pipes are fine).

## Commands (from the repo root, or with absolute paths)

```
python -I -m unittest discover -s tests -t tests            # full suite (~1120 tests, ~9 min)
python -I -m unittest discover -s tests -t tests -p "test_x.py"   # one file
python -I skills/configure/scripts/verify.py verify           # end-to-end demo on synthetic data
python -I meter/answer_keys/people-v1/generate.py --check     # answer key unchanged
python -I platform/people/catalog.py                          # catalog validator
python -I dashboard/build.py verify                           # dashboard queries
```

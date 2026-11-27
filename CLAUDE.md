# CLAUDE.md

Guidance for Claude Code in this repository.

## What this is

`behaviors-framework` (remote `techindicium/behaviors-framework`) measures how people in a company use AI, against a catalog of good-practice behaviors, from the AI tool's telemetry. It is its own product: it runs alone, and can be plugged into other products (the BEP, the Command Centre) without depending on them. Start with `README.md`, then `STATUS.md` (state, decisions, what is next).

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
python -I -m unittest discover -s testes -t testes            # full suite (~1085 tests, ~6 min)
python -I -m unittest discover -s testes -t testes -p "test_x.py"   # one file
python -I skills/configure/scripts/verify.py verify           # end-to-end demo on synthetic data
python -I meter/answer_keys/people-v1/generate.py --check     # answer key unchanged
python -I platform/people/catalog.py                          # catalog validator
python -I dashboard/build.py verify                           # dashboard queries
```

## The BEP

The BEP (Business Enablement Plugin) consumes this repo pinned to a commit and adapts to it through a migration guide. Do not edit BEP files from here; tell the BEP orchestrator session what changed.

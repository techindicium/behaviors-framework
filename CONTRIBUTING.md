# Contributing

The framework improves with every company that sets it up. If something got stuck, was missing or was confusing, the fix helps the next one.

## First of all: no real data

Nothing from your company goes into the repository: no names, no e-mails, no values, no conversation excerpts, no local configuration (`installation/local/` stays outside git). If you need to show a case, build a similar fictitious example. Secrets and the salt never appear, not even in an error screenshot.

## The path

1. Create a branch from `main`, with a name that says the subject (for example, `telemetria-exportacao-csv`).
2. Make the change. If it is code, add a test with fictitious data in `testes/`.
3. Run the suite (about 6 minutes; it must pass in full):
   ```
   python -I -m unittest discover -s testes -t testes
   ```
4. If you changed a behavior, validate the catalog (and follow the skill `skills/build-behavior/SKILL.md`):
   ```
   python -I platform/people/catalog.py
   ```
5. Open the PR to `main`, filling in the template: what got stuck, what changed and how you tested it.

Don't know how to fix it? Open an issue with the same content: where it stopped, what you expected and what happened.

## The rules the tests enforce

- **Only the Python standard library, 3.9 or newer.** No external packages.
- **No tools in the core:** the name of a product (a data platform, a telemetry tool) only appears in its adapter's file, in `platform/monitoring/` or in `installation/example-*`.
- **Every new table is born with a semantic layer** in `platform/people/semantics/`: grain, key, relationships and the description of each column. Tables and columns in English, with names a layperson understands.
- **Changing a behavior's rule changes the catalog version**, and the measurer's answer key must be regenerated (`meter/answer_keys/people-v1/generate.py`).
- **Changing the mask's output bumps the `VERSAO`** in `platform/people/mask.py`.

## A new telemetry adapter

If your telemetry is not read by any adapter, start with the generic one, driven by a mapping (see `skills/configure/references/telemetry.md`). If even that does not work, create an adapter in `platform/monitoring/`, following the interface of the existing ones, with tests on a fictitious file in the tool's format.

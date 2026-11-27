---
name: build-behavior
description: "Builds a new behavior for the people catalog, in the Agent Behavior format, from a proposal or from a candidate draft that the blind discovery promoted. Runs the seven entry filters, writes the BEHAVIOR.md, runs the validator, updates the index, the English titles and the catalog tests, and leaves the behavior in calibration. Use when someone proposes a new behavior or when the enablement team promotes a discovery group."
---

# Build a behavior for the people catalog

A behavior is the yardstick for a practice that can be observed in the person's conversation with the AI. The catalog only grows when it makes sense: two overlapping behaviors make the judge give two labels to the same act. That is why the path is this one, always in this order, and the step into the catalog is human: you build and show; the catalog owner approves.

## When to use

- Someone proposes a new practice for the catalog.
- The enablement team promoted a discovery group (`discovery.decide(..., "promoted", ...)`). The group's draft is in the restricted storage, at `<restrito>/descoberta/candidatos/<grupo_id>/BEHAVIOR.md`, with `status: candidate`, the fields in `TO_CONFIRM` and the variations found at the end.

## 1. Read before writing

Read, in this order, and do not skip:
1. `references/agent-behavior/especificacao/writing-agent-behavior/SKILL.md` and its three references (`agent-behavior-specification.md`, `deciding-what-to-save.md`, `calibrating-with-trajectories.md`);
2. `references/agent-behavior/entry-filters.md` (the seven filters and the states);
3. the annotated example, `platform/people/catalog/person-checks-before-using/BEHAVIOR.md`, and `platform/people/catalog/CATALOG.md` (the closed values of the `metadata` and the dictionary of dimensions);
4. the neighboring behaviors: those in the same dimension and those that can give `false` on the same act.

## 2. The draft

- **From the candidate:** check that it is in the format before anything else:

  ```
  python -I references/agent-behavior/validator/validate_behaviors.py --candidate <draft folder>
  ```

  The variations found and the reason for the fit help write the clauses; no conversation text goes into the behavior. The draft may be in Portuguese (the discovery writes in the Installation's output language): the BEHAVIOR.md is written in English all the same (step 4).
- **From a proposal:** write it in the empty template, `platform/people/agents/behavior-template.md`, and check it the same way.

## 3. The seven filters

Run the draft through the filters in `entry-filters.md`, in this order, and write the answer to each one. Stop at the first one that fails and say why:
- **filter 1 (does it fit in an existing one?)** is the most common. If it fits, the result is not a new behavior: it is one more clause, failure mode or limit in the neighbor, proposed to the catalog owner, and the path continues at step 6 with the neighbor;
- in **filter 3**, classify each pair with a neighbor (duplicate, specific versus generic, different questions) and write the "Elsewhere" that splits the ground, on both sides.

## 4. The BEHAVIOR.md

In the folder `platform/people/catalog/person-<name>/BEHAVIOR.md`, following the example's mold. The catalog is in English: the BEHAVIOR.md is written in English, like its neighbors (the conversations it judges can be in English or in Portuguese).
- **the header:** `name` equal to the folder name, with the `person-` prefix; `description` in quotes; the whole `metadata`, without any `TO_CONFIRM`, with the closed values from `CATALOG.md`, and `status: calibrating`. The fields that only the candidate has (`origin`, `side`, `risk_type`) are removed;
- **the body:** the `# ` title in English, Intent (why it matters and when it triggers), Evidence (the event types), Decision (what decides `true`, `false` and `na` in the log; `false` requires the opposite act to be visible), Failure modes (each one with its proof in the log), `## Limits` (the "Elsewhere" from filter 3 and the "Out of scope"), `## Calibration` (at least one positive and one negative case, constructed, never from a real conversation), `## Link to the study` (the pillar, the strength and what is opinion) and `## Entry filters` (the answer to each filter);
- **removed:** the draft's `## Variations found` section, which belongs to the discovery.

## 5. Validate

```
python -I references/agent-behavior/validator/validate_behaviors.py platform/people/catalog/person-<name>
python -I platform/people/catalog.py
```

The first only complains about the folder's location (the catalog is not in `.agents/behaviors/`). The second validates the whole catalog and prints the two versions. Fix until it passes.

## 6. What changes along with it

- `platform/people/catalog/CATALOG.md`: the count ("These are **N** good practices"), the list and the new behavior's dimension;
- `platform/people/catalog/titles.json`: the title in English and in Portuguese, `{"en": ..., "pt": ...}`, the `en` equal to the `# ` heading of the BEHAVIOR.md (the dashboard is PT | EN; without it, the catalog does not load);
- the neighbors that gained an "Elsewhere" in filter 3 (each change to an existing BEHAVIOR.md belongs to the catalog owner and changes the version);
- the tests that count the catalog: `testes/test_validador.py`, `testes/test_m26_catalogo.py`, `testes/test_m26_job_carga.py` and `testes/test_m26_juiz_pessoas.py` (the dossier with all the behaviors);
- the answer key: the new behavior's constructed cases in `meter/answer_keys/people-v1/generate.py` (6 per behavior), the note on the version change, and the answer key generated again (`python -I meter/answer_keys/people-v1/generate.py`, then `--check`).

Run the tests of each file that changed, one at a time.

## 7. The calibration and the version

- The new behavior is born `calibrating`: it enters the judgment, with the portrait marked, and decides nothing (it does not count in the observed level, in the promotion rule or in the dashboard).
- The `catalog_version` changes by itself (it is the hash of the catalog). Note the version before and the version after in `STATUS.md`. With the new version, the judge judges the conversations in the window again; the job does this when the admin runs it with the new version (and with `--rejudge yes`, when they want to redo what was already judged). You do not run the job.
- It becomes `measured` only when the measurement against the answer key passes the threshold in `CATALOG.md`, with the mark `answer_key: not_validated` (provisional) or `validated`. The catalog owner is the one who changes it.
- The candidate draft stays in the restricted storage, with the group `promoted`; it never goes into the catalog as it is.

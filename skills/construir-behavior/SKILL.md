---
name: construir-behavior
description: "Builds a new behavior for the people catalog, in the Agent Behavior format, from a proposal or from a candidate draft that the blind discovery promoted. Runs the seven entry filters, writes the BEHAVIOR.md, runs the validator, updates the index, the English titles and the catalog tests, and leaves the behavior in calibration. Use when someone proposes a new behavior or when the enablement team promotes a discovery group."
---

# Build a behavior for the people catalog

A behavior is the yardstick for a practice that can be observed in the person's conversation with the AI. The catalog only grows when it makes sense: two overlapping behaviors make the judge give two labels to the same act. That is why the path is this one, always in this order, and the step into the catalog is human: you build and show; the catalog owner approves.

## When to use

- Someone proposes a new practice for the catalog.
- The enablement team promoted a discovery group (`descoberta.decidir(..., "promovido", ...)`). The group's draft is in the restricted storage, at `<restrito>/descoberta/candidatos/<grupo_id>/BEHAVIOR.md`, with `estado: candidato`, the fields in `A_CONFIRMAR` and the forms found at the end.

## 1. Read before writing

Read, in this order, and do not skip:
1. `referencias/agent-behavior/especificacao/writing-agent-behavior/SKILL.md` and its three references (`agent-behavior-specification.md`, `deciding-what-to-save.md`, `calibrating-with-trajectories.md`);
2. `referencias/agent-behavior/filtros-de-entrada.md` (the seven filters and the states);
3. the annotated example, `plataforma/pessoas/catalogo/pessoa-confere-antes-de-usar/BEHAVIOR.md`, and `plataforma/pessoas/catalogo/CATALOGO.md` (the closed values of the `metadata` and the dictionary of dimensions);
4. the neighboring behaviors: those in the same dimension and those that can give `false` on the same act.

## 2. The draft

- **From the candidate:** check that it is in the format before anything else:

  ```
  python -I referencias/agent-behavior/validador/validar_behaviors.py --candidato <pasta do rascunho>
  ```

  The forms found and the reason for the fit help write the clauses; no conversation text goes into the behavior.
- **From a proposal:** write it in the empty template, `plataforma/pessoas/agentes/modelo-behavior.md`, and check it the same way.

## 3. The seven filters

Run the draft through the filters in `filtros-de-entrada.md`, in this order, and write the answer to each one. Stop at the first one that fails and say why:
- **filter 1 (does it fit in an existing one?)** is the most common. If it fits, the result is not a new behavior: it is one more clause, failure mode or limit in the neighbor, proposed to the catalog owner, and the path continues at step 6 with the neighbor;
- in **filter 3**, classify each pair with a neighbor (duplicate, specific versus generic, different questions) and write the "Fora daqui" (out of here) that splits the ground, on both sides.

## 4. The BEHAVIOR.md

In the folder `plataforma/pessoas/catalogo/pessoa-<nome>/BEHAVIOR.md`, following the example's mold. While the catalog is in Portuguese, the BEHAVIOR.md is still written in Portuguese, like its neighbors.
- **the header:** `name` equal to the folder name, with the `pessoa-` prefix; `description` in quotes; the whole `metadata`, without any `A_CONFIRMAR`, with the closed values from `CATALOGO.md`, and `estado: em_calibracao`. The fields that only the candidate has (`origem`, `parece`, `risco_tipo`) are removed;
- **the body:** Intenção (why it matters and when it triggers), Evidência (the event types), Decisão (what decides `true`, `false` and `na` in the log; `false` requires the opposite act to be visible), Modos de falha (each one with its proof in the log), `## Limites` (the "Fora daqui" from filter 3 and the "Fora de escopo"), `## Calibração` (at least one positive and one negative case, constructed, never from a real conversation), `## Ligação com o estudo` (the pillar, the strength and what is opinion) and `## Filtros D36 e D58` (the answer to each filter);
- **removed:** the draft's `## Formas encontradas` section, which belongs to the discovery.

## 5. Validate

```
python -I referencias/agent-behavior/validador/validar_behaviors.py plataforma/pessoas/catalogo/pessoa-<nome>
python -I plataforma/pessoas/catalogo.py
```

The first only complains about the folder's location (the catalog is not in `.agents/behaviors/`). The second validates the whole catalog and prints the two versions. Fix until it passes.

## 6. What changes along with it

- `plataforma/pessoas/catalogo/CATALOGO.md`: the count ("São **N** boas práticas"), the list and the new behavior's dimension;
- `plataforma/pessoas/catalogo/titulos_en.json`: the English title (the dashboard is PT | EN; without it, the catalog does not load);
- the neighbors that gained a "Fora daqui" in filter 3 (each change to an existing BEHAVIOR.md belongs to the catalog owner and changes the version);
- the tests that count the catalog: `testes/test_validador.py`, `testes/test_m26_catalogo.py`, `testes/test_m26_job_carga.py` and `testes/test_m26_juiz_pessoas.py` (the dossier with all the behaviors);
- the answer key: the new behavior's constructed cases in `medidor/gabaritos/pessoas-v1/gerar.py` (6 per behavior), the note on the version change, and the answer key generated again (`python -I medidor/gabaritos/pessoas-v1/gerar.py`, then `--conferir`).

Run the tests of each file that changed, one at a time.

## 7. The calibration and the version

- The new behavior is born `em_calibracao`: it enters the judgment, with the portrait marked, and decides nothing (it does not count in the observed level, in the promotion rule or in the dashboard).
- The `versao_catalogo` changes by itself (it is the hash of the catalog). Note the version before and the version after in `ESTADO.md`. With the new version, the judge judges the conversations in the window again; the job does this when the admin runs it with the new version (and with `--rejulgar sim`, when they want to redo what was already judged). You do not run the job.
- It becomes `medido` only when the measurement against the answer key passes the threshold in `CATALOGO.md`, with the mark `gabarito: nao_validado` (provisional) or `validado`. The catalog owner is the one who changes it.
- The candidate draft stays in the restricted storage, with the group `promovido`; it never goes into the catalog as it is.

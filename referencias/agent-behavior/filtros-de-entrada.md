# Entry filters for a people behavior

A people behavior is the yardstick for a practice that can be observed in the person's conversation with the AI. It is not an eval or a grade for the person. The catalog only grows when it makes sense: two overlapping behaviors make the judge give two labels to the same act and confuse whoever reads the portrait.

Every new behavior, including one that arrives from the blind discovery as a `estado: candidato` draft, goes through the seven filters below, in this order. The answer to each one is written in a filters section in the `BEHAVIOR.md` itself (in the `pessoas-v1` catalog, it is called `## Filtros D36 e D58`, after the decisions of the originating project).

## The seven filters

1. **Does it fit in an existing one?** One more clause, failure mode or limit in an existing behavior is the default. Only continue if none covers it.
2. **Is it the person's practice, visible in the text?** The question is whether the person acted in a certain way, and whether that can be seen in their messages, in the AI's responses and in the recorded tools. What the tool already prevents, or what can only be seen outside the conversation, does not become a behavior.
3. **Is it a distinct failure?** For each neighbor that can give `false` on the same act (the cited event, not the situation), classify the pair:
   - **duplicate** (the same clause about the same act): do not create it; adjust the neighbor;
   - **specific versus generic** (the same question, and one is more specific): only create it if the specific one explains the failure better; it becomes the main one in the portrait;
   - **different questions** (the act, what was said about the act, the cause): both can exist, with a "Fora daqui" (out of here) in each one that splits the ground.
4. **Does it pay its cost?** Every behavior enters every judgment and requires positive and negative cases in calibration. The gain (the strength of the practice in the study, the cost of the error) has to pay for that.
5. **Layer:** declare `metadata.layer: principio` (applies to any conversation) or `fluxo` (a step in a process). A new principle is rare and requires the catalog owner's OK.
6. **Observable proof:** state which conversation events decide `true`, `false` and `na`. Without observable proof, the behavior does not enter.
7. **Case in the answer key:** at least one positive and one negative reference case, constructed (never from a real conversation), in the `## Calibração` section.

The criteria of the Agent Behavior framework (frequent, high impact, defines the agent, ambiguous unless stated, spread across the context, useful for debugging; see `especificacao/writing-agent-behavior/references/deciding-what-to-save.md`) also apply to keeping a behavior: what becomes a procedure, or is guaranteed by the tool, becomes a clause of another one or is removed.

## The states

| State | Who sets it | What it means |
|---|---|---|
| `candidato` | the blind discovery (the observer, checked by the skeptic and consolidated by the classifier) | a draft in the format, with fields in `A_CONFIRMAR` and without the filters answered; it does not enter judgment or the catalog versions. The validator checks it with `--candidate` |
| `em_calibracao` | the `construir-behavior` skill, after the seven filters | enters judgment, with the portrait marked as in calibration; changes the `versao_catalogo`, and the judge judges again |
| `medido` | the catalog owner, after the measurement against the answer key | enters judgment without a mark; carries `gabarito: validado` or `gabarito: nao_validado` (the provisional one) |

## The annotated example

`plataforma/pessoas/catalogo/pessoa-confere-antes-de-usar/BEHAVIOR.md` is the reference example. Read in it:

- the **header**: `metadata.actor: pessoa`, the `layer`, the `catalog`, the `dimension`, the `status` and the strengths of the practice (`evidence_*`, `log_visibility`). The fields and the accepted values are in the validator (`validador/validar_behaviors.py`);
- the **Intenção** (intent), which says why the practice matters and when it triggers (the adoption of checkable content);
- the **Decisão** (decision), which says what the judge does not need to decide. For example, the lack of checking in the conversation does not prove that the person did not check elsewhere, and that is why `false` requires explicit adoption;
- the **Limites** (limits), with the "Fora daqui" that split the ground with the neighbors (filter 3);
- the **Calibração** (calibration), only with constructed cases, including the boundary and the lucky hit;
- the **filters** section, with the answer to each one.

The other nine behaviors of the `pessoas-v1` catalog, next to it, follow the same mold. The folder's `CATALOGO.md` has the list and the dimensions.

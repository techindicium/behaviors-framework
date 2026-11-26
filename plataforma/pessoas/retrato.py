"""A person's portrait from the module tables (M26, front 3b; architecture §5.3; FORMATO.md,
`person-portrait/1`).

`retrato_do_modulo(destino, pessoa_id, catalogo, em)` uses 1c's `relatorio.retrato` over the person's rows in
`person_behavior_observation` and `judged_conversation`, and adds:
- in each behavior, the dimension and the **expected level** from the catalog; the observed level already comes at the top;
- `accesses`: the reads of her individual data by the enablement team (`individual_access_log`), with when, the role,
  the reason, the dispute and the tables read. **Never who read** (`reader_ref`). The output keys are the table's
  column names (`ACCESS_FIELDS`).

Never carries a conversation excerpt, a judge finding, a name, `pessoa_id`, `conversa_id` nor the BEP level (step or
source level). It is the person's own view: it does not log an access, because no one on the team reads it.
"""

from __future__ import annotations

from datetime import date, timedelta

import nivel_observado
import relatorio

ACCESS_FIELDS = ("accessed_at", "reader_role", "reason", "request_ref", "tables_read")


def retrato_do_modulo(destino, pessoa_id: str, catalogo: list[dict], em: str) -> dict:
    lido = destino.ler_individual(pessoa_id, ["person_behavior_observation", "judged_conversation"])
    conversas = lido["judged_conversation"]
    da_conversa = {c["conversation_id"]: c for c in conversas}
    # the surface and the source type come from the conversation; the occurrence does not have them
    ocorrencias = [{**o, "superficie": da_conversa.get(o["conversation_id"], {}).get("surface"),
                    "fonte_tipo": da_conversa.get(o["conversation_id"], {}).get("source_type")}
                   for o in lido["person_behavior_observation"]]
    inicio = (date.fromisoformat(em) - timedelta(days=nivel_observado.WINDOW_DAYS)).isoformat()
    nao_confiaveis = sum(1 for c in conversas
                         if c.get("status") == "nao_confiavel" and inicio <= str(c["day"])[:10] <= em)
    r = relatorio.retrato(ocorrencias, catalogo, em, nao_confiaveis,
                          conversas=[{"person_id": c["person_id"], "conversation_id": c["conversation_id"],
                                      "day": c["day"]} for c in conversas])
    esperado = {c["name"]: c.get("expected_level") for c in catalogo}
    for item in r["behaviors"]:
        item["expected_level"] = esperado.get(item["behavior"])
    r["accesses"] = [{c: a.get(c) for c in ACCESS_FIELDS} for a in destino.acessos(pessoa_id)]
    return r

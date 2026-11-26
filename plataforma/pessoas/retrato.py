"""A person's portrait from the module tables (M26, front 3b; architecture §5.3; FORMATO.md,
`person-portrait/1`).

`module_portrait(destination, person_id, catalog, as_of)` uses 1c's `relatorio.portrait` over the person's rows in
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


def module_portrait(destination, person_id: str, catalog: list[dict], as_of: str) -> dict:
    read_rows = destination.read_individual(person_id, ["person_behavior_observation", "judged_conversation"])
    conversations = read_rows["judged_conversation"]
    by_conversation = {c["conversation_id"]: c for c in conversations}
    # the surface and the source type come from the conversation; the occurrence does not have them
    observations = [{**o, "superficie": by_conversation.get(o["conversation_id"], {}).get("surface"),
                    "fonte_tipo": by_conversation.get(o["conversation_id"], {}).get("source_type")}
                   for o in read_rows["person_behavior_observation"]]
    start = (date.fromisoformat(as_of) - timedelta(days=nivel_observado.WINDOW_DAYS)).isoformat()
    unreliable = sum(1 for c in conversations
                         if c.get("status") == "nao_confiavel" and start <= str(c["day"])[:10] <= as_of)
    r = relatorio.portrait(observations, catalog, as_of, unreliable,
                          conversations=[{"person_id": c["person_id"], "conversation_id": c["conversation_id"],
                                      "day": c["day"]} for c in conversations])
    expected = {c["name"]: c.get("expected_level") for c in catalog}
    for item in r["behaviors"]:
        item["expected_level"] = expected.get(item["behavior"])
    r["accesses"] = [{c: a.get(c) for c in ACCESS_FIELDS} for a in destination.accesses(person_id)]
    return r

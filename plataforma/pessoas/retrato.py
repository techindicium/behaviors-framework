"""A person's portrait from the module tables (M26, front 3b; architecture §5.3; FORMATO.md,
`retrato-pessoa/1`).

`retrato_do_modulo(destino, pessoa_id, catalogo, em)` uses 1c's `relatorio.retrato` over the person's rows in
`person_behavior_observation` and `judged_conversation`, and adds:
- in each behavior, the dimension and the **expected level** from the catalog; the observed level already comes at the top;
- `acessos`: the reads of her individual data by the enablement team (`individual_access_log`), with when, the role,
  the reason, the dispute and the tables read. **Never who read** (`reader_ref`). The output keys are those of
  `retrato-pessoa/1` (`CAMPO_DO_ACESSO`: the key → the table column).

Never carries a conversation excerpt, a judge finding, a name, `pessoa_id`, `conversa_id` nor the BEP level (step or
source level). It is the person's own view: it does not log an access, because no one on the team reads it.
"""

from __future__ import annotations

from datetime import date, timedelta

import nivel_observado
import relatorio

CAMPO_DO_ACESSO = {"em": "accessed_at", "leitor_papel": "reader_role", "motivo": "reason",
                   "pedido_ref": "request_ref", "tabelas_lidas": "tables_read"}
CAMPOS_DO_ACESSO = tuple(CAMPO_DO_ACESSO)


def retrato_do_modulo(destino, pessoa_id: str, catalogo: list[dict], em: str) -> dict:
    lido = destino.ler_individual(pessoa_id, ["person_behavior_observation", "judged_conversation"])
    conversas = lido["judged_conversation"]
    da_conversa = {c["conversation_id"]: c for c in conversas}
    # the surface and the source type come from the conversation; the occurrence does not have them
    ocorrencias = [{**o, "superficie": da_conversa.get(o["conversation_id"], {}).get("surface"),
                    "fonte_tipo": da_conversa.get(o["conversation_id"], {}).get("source_type")}
                   for o in lido["person_behavior_observation"]]
    inicio = (date.fromisoformat(em) - timedelta(days=nivel_observado.JANELA_DIAS)).isoformat()
    nao_confiaveis = sum(1 for c in conversas
                         if c.get("status") == "nao_confiavel" and inicio <= str(c["day"])[:10] <= em)
    r = relatorio.retrato(ocorrencias, catalogo, em, nao_confiaveis,
                          conversas=[{"pessoa_id": c["person_id"], "conversa_id": c["conversation_id"],
                                      "dia": c["day"]} for c in conversas])
    esperado = {c["name"]: c.get("nivel_esperado") for c in catalogo}
    for item in r["comportamentos"]:
        item["nivel_esperado"] = esperado.get(item["behavior"])
    r["acessos"] = [{k: a.get(c) for k, c in CAMPO_DO_ACESSO.items()} for a in destino.acessos(pessoa_id)]
    return r

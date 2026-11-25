"""O retrato de uma pessoa a partir das tabelas do módulo (M26, frente 3b; arquitetura §5.3; FORMATO.md,
`retrato-pessoa/1`).

`retrato_do_modulo(destino, pessoa_id, catalogo, em)` usa o `relatorio.retrato` da 1c sobre as linhas da pessoa em
`person_behavior_observation` e `judged_conversation`, e acrescenta:
- em cada behavior, a dimensão e o **nível esperado** do catálogo; o nível observado já vem no topo;
- `acessos`: as leituras do individual dela pelo time de enablement (`individual_access_log`), com quando, o papel,
  o motivo, a contestação e as tabelas lidas. **Nunca quem leu** (`reader_ref`). As chaves da saída são as do
  `retrato-pessoa/1` (`CAMPO_DO_ACESSO`: a chave → a coluna da tabela).

Nunca leva trecho de conversa, achado do juiz, nome, `pessoa_id`, `conversa_id` nem o nível do BEP (degrau ou nível da
fonte). É a vista da própria pessoa: não registra acesso, porque ninguém do time lê.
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
    # a superfície e o tipo da fonte vêm da conversa; a ocorrência não os tem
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

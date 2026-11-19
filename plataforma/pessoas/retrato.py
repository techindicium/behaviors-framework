"""O retrato de uma pessoa a partir das tabelas do módulo (M26, frente 3b; arquitetura §5.3; FORMATO.md,
`retrato-pessoa/1`).

`retrato_do_modulo(destino, pessoa_id, catalogo, em)` usa o `relatorio.retrato` da 1c sobre as linhas da pessoa em
`pessoa_ocorrencia` e `conversa_julgada`, e acrescenta:
- em cada behavior, a dimensão e o **nível esperado** do catálogo; o nível observado já vem no topo;
- `acessos`: as leituras do individual dela pelo time de enablement (`capacitacao_acesso_individual_registro`), com
  quando, o papel, o motivo, a contestação e as tabelas lidas. **Nunca quem leu** (`leitor_ref`).

Nunca leva trecho de conversa, achado do juiz, nome, `pessoa_id`, `conversa_id` nem o nível do BEP (degrau ou nível da
fonte). É a vista da própria pessoa: não registra acesso, porque ninguém do time lê.
"""

from __future__ import annotations

from datetime import date, timedelta

import nivel_observado
import relatorio

CAMPOS_DO_ACESSO = ("em", "leitor_papel", "motivo", "pedido_ref", "tabelas_lidas")


def retrato_do_modulo(destino, pessoa_id: str, catalogo: list[dict], em: str) -> dict:
    lido = destino.ler_individual(pessoa_id, ["pessoa_ocorrencia", "conversa_julgada"])
    conversas = lido["conversa_julgada"]
    da_conversa = {c["conversa_id"]: c for c in conversas}
    # a superfície e o tipo da fonte vêm da conversa; a ocorrência não os tem
    ocorrencias = [{**o, "superficie": da_conversa.get(o["conversa_id"], {}).get("superficie"),
                    "fonte_tipo": da_conversa.get(o["conversa_id"], {}).get("fonte_tipo")}
                   for o in lido["pessoa_ocorrencia"]]
    inicio = (date.fromisoformat(em) - timedelta(days=nivel_observado.JANELA_DIAS)).isoformat()
    nao_confiaveis = sum(1 for c in conversas if c.get("estado") == "nao_confiavel" and inicio <= c["dia"] <= em)
    r = relatorio.retrato(ocorrencias, catalogo, em, nao_confiaveis,
                          conversas=[{"pessoa_id": c["pessoa_id"], "conversa_id": c["conversa_id"], "dia": c["dia"]}
                                     for c in conversas])
    esperado = {c["name"]: c.get("nivel_esperado") for c in catalogo}
    for item in r["comportamentos"]:
        item["nivel_esperado"] = esperado.get(item["behavior"])
    r["acessos"] = [{k: a.get(k) for k in CAMPOS_DO_ACESSO} for a in destino.acessos(pessoa_id)]
    return r

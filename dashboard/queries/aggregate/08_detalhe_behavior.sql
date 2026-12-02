-- query: 08_detalhe_behavior
-- visual: a visão detalhada de um behavior (a taxa por área, as conversas com a situação e a comparação com 3 meses antes)
-- access: aggregate
-- Um behavior em todos os grupos, no mês de referência e três meses antes. A taxa (practice_rate) é por conversa:
-- das conversas em que a situação apareceu, em quantas a pessoa praticou. A taxa por pessoa (people_practice_rate,
-- com eligible_people e practicing_people) vem nula com menos elegíveis que o grupo mínimo
-- (people_rate_suppressed); a célula escondida vem sem número nenhum. O painel mostra como está, sem completar.
SELECT p.group_type,
       p.group_code,
       p.item AS behavior,
       p.month,
       p.catalog_version,
       p.measurement_status,
       p.practice_rate,
       p.situation_rate,
       p.conversations_with_situation,
       p.conversations_practiced,
       p.conversations_missed,
       p.eligible_people,
       p.practicing_people,
       p.people_practice_rate,
       p.people_rate_suppressed,
       p.suppressed,
       p.suppression_reason
FROM {catalog}.{schema}.company_behavior_practice AS p
WHERE p.item_type = 'behavior'
  AND p.item = '{{behavior}}'
  AND p.month IN (DATE '{{month}}', DATE '{{month_before}}')
ORDER BY p.group_type, p.group_code, p.month

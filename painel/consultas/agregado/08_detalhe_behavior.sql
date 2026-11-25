-- consulta: 08_detalhe_behavior
-- visual: a visão detalhada de um behavior (a taxa por área, a base por conversa e a comparação com 3 meses antes)
-- acesso: agregado
-- Um behavior em todos os grupos, no mês de referência e três meses antes. A base por conversa (capped_triggers e
-- capped_practiced, com no máximo 10 gatilhos por pessoa) vem nula com menos de 20 conversas e na célula escondida;
-- o painel a mostra como está, sem completar.
SELECT p.group_type,
       p.group_code,
       p.item AS behavior,
       p.month,
       p.catalog_version,
       p.measurement_status,
       p.practice_rate,
       p.eligible_people,
       p.practicing_people,
       p.capped_triggers,
       p.capped_practiced,
       p.guided,
       p.suppressed,
       p.suppression_reason
FROM {catalogo}.{schema}.company_behavior_practice AS p
WHERE p.item_type = 'comportamento'
  AND p.item = '{{behavior}}'
  AND p.month IN (DATE '{{month}}', DATE '{{month_before}}')
ORDER BY p.group_type, p.group_code, p.month

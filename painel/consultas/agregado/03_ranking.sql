-- consulta: 03_ranking
-- visual: o ranking dos behaviors, os menos praticados primeiro (de behaviors, nunca de times)
-- acesso: agregado
-- A célula escondida (protecao) e a do behavior em calibração vêm sem número e vão para o fim da lista.
SELECT p.item AS behavior,
       p.group_code,
       p.month,
       p.catalog_version,
       p.measurement_status,
       p.practice_rate,
       p.eligible_people,
       p.suppressed,
       p.suppression_reason
FROM {catalogo}.{schema}.company_behavior_practice AS p
WHERE p.item_type = 'comportamento'
  AND p.group_code = '{{group_code}}'
  AND p.month = DATE '{{month}}'
ORDER BY CASE WHEN p.practice_rate IS NULL THEN 1 ELSE 0 END,
         p.practice_rate,
         p.item

-- query: 03_ranking
-- visual: o ranking dos behaviors, os menos praticados primeiro (de behaviors, nunca de times)
-- access: aggregate
-- A taxa é por conversa: das conversas em que a situação apareceu, em quantas a pessoa praticou; situation_rate diz
-- em quantas das conversas julgadas a situação apareceu. A célula escondida (protection) e a do behavior em
-- calibração vêm sem número e vão para o fim da lista.
SELECT p.item AS behavior,
       p.group_code,
       p.month,
       p.catalog_version,
       p.measurement_status,
       p.practice_rate,
       p.situation_rate,
       p.suppressed,
       p.suppression_reason
FROM {catalog}.{schema}.company_behavior_practice AS p
WHERE p.item_type = 'behavior'
  AND p.group_code = '{{group_code}}'
  AND p.month = DATE '{{month}}'
ORDER BY CASE WHEN p.practice_rate IS NULL THEN 1 ELSE 0 END,
         p.practice_rate,
         p.item

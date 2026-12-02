-- query: 02_areas
-- visual: as áreas lado a lado (a taxa de cada dimensão por time, com o traço da empresa)
-- access: aggregate
-- A taxa é por conversa: dos pares conversa × behavior da dimensão em que a situação apareceu, em quantos a pessoa
-- praticou. Os times pequenos já vêm juntos em other_teams, e a célula escondida vem sem número (suppressed, motivo
-- protection ou calibrating). Esta consulta só lê; nada de soma de faixas nem diferença entre células.
SELECT p.group_type,
       p.group_code,
       p.item AS dimension,
       p.month,
       p.catalog_version,
       p.measurement_status,
       p.practice_rate,
       p.situation_rate,
       p.suppressed,
       p.suppression_reason,
       c.people_observed,
       c.judged_coverage,
       c.suppressed AS coverage_suppressed
FROM {catalog}.{schema}.company_behavior_practice AS p
LEFT JOIN {catalog}.{schema}.company_coverage AS c
  ON c.group_type = p.group_type
 AND c.group_code = p.group_code
 AND c.month = p.month
WHERE p.item_type = 'dimension'
  AND p.month = DATE '{{month}}'
ORDER BY p.group_type, p.group_code, p.item

-- consulta: 02_areas
-- visual: as áreas lado a lado (a taxa de cada dimensão por time, com o traço da empresa)
-- acesso: agregado
-- A taxa é a de pessoas: das elegíveis (3 gatilhos ou mais na janela de 90 dias), quantas praticam. Os times
-- pequenos já vêm juntos em outros_times, e a célula escondida vem sem número (suppressed, motivo protecao ou
-- em_calibracao). Esta consulta só lê; nada de soma de faixas nem diferença entre células.
SELECT p.group_type,
       p.group_code,
       p.item AS dimension,
       p.month,
       p.catalog_version,
       p.measurement_status,
       p.practice_rate,
       p.eligible_people,
       p.suppressed,
       p.suppression_reason,
       c.people_observed,
       c.judged_coverage,
       c.suppressed AS coverage_suppressed
FROM {catalogo}.{schema}.company_behavior_practice AS p
LEFT JOIN {catalogo}.{schema}.company_coverage AS c
  ON c.group_type = p.group_type
 AND c.group_code = p.group_code
 AND c.month = p.month
WHERE p.item_type = 'dimensao'
  AND p.month = DATE '{{month}}'
ORDER BY p.group_type, p.group_code, p.item

-- consulta: 05_insights
-- visual: os insights e a visão detalhada de uma área (pontos fortes, melhoria, riscos, atenção)
-- acesso: agregado
-- Os behaviors do grupo escolhido e da empresa, no mês de referência e três meses antes (janelas que não se
-- sobrepõem). A comparação é feita no painel, e só entre células com número e com a mesma versão do catálogo.
SELECT p.item AS behavior,
       p.group_code,
       p.month,
       p.catalog_version,
       p.measurement_status,
       p.practice_rate,
       p.suppressed,
       p.suppression_reason
FROM {catalogo}.{schema}.company_behavior_practice AS p
WHERE p.item_type = 'comportamento'
  AND p.group_code IN ('{{group_code}}', 'empresa')
  AND p.month IN (DATE '{{month}}', DATE '{{month_before}}')
ORDER BY p.group_code, p.item, p.month

-- query: 05_insights
-- visual: os insights e a visão detalhada de uma área (pontos fortes, melhoria, riscos, atenção)
-- access: aggregate
-- Os behaviors do grupo escolhido e da empresa, no mês de referência e três meses antes (com a janela padrão,
-- aggregate_window_days de 90, as duas janelas quase não se sobrepõem; com uma janela maior, se sobrepõem). A comparação é feita no painel, e só entre células com número e com a mesma versão do catálogo.
SELECT p.item AS behavior,
       p.group_code,
       p.month,
       p.catalog_version,
       p.measurement_status,
       p.practice_rate,
       p.suppressed,
       p.suppression_reason
FROM {catalog}.{schema}.company_behavior_practice AS p
WHERE p.item_type = 'behavior'
  AND p.group_code IN ('{{group_code}}', 'company')
  AND p.month IN (DATE '{{month}}', DATE '{{month_before}}')
ORDER BY p.group_code, p.item, p.month

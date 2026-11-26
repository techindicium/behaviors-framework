-- consulta: 04_mapa
-- visual: o mapa de calor (behaviors e dimensões × mês) e a evolução mês a mês do detalhe
-- acesso: agregado
-- Cada mês é a janela de 90 dias que termina nele: meses vizinhos se sobrepõem. O painel só compara dois meses
-- quando os dois têm a mesma versão do catálogo (e nenhuma é "mista"), e nunca tira um número de uma célula
-- escondida a partir de outras.
SELECT p.group_code,
       p.item_type,
       p.item,
       p.month,
       p.catalog_version,
       p.measurement_status,
       p.practice_rate,
       p.suppressed,
       p.suppression_reason
FROM {catalogo}.{schema}.company_behavior_practice AS p
WHERE p.group_code = '{{group_code}}'
  AND p.month >= DATE '{{month_start}}'
  AND p.month <= DATE '{{month}}'
ORDER BY p.item_type, p.item, p.month

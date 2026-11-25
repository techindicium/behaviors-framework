-- consulta: 05_insights
-- visual: os insights e a visão detalhada de uma área (pontos fortes, melhoria, riscos, atenção)
-- acesso: agregado
-- Os behaviors do grupo escolhido e da empresa, no mês de referência e três meses antes (janelas que não se
-- sobrepõem). A comparação é feita no painel, e só entre células com número e com a mesma versão do catálogo.
SELECT p.item AS comportamento,
       p.grupo,
       p.mes_ref,
       p.versao_catalogo,
       p.estado_medicao,
       p.taxa_pessoas,
       p.suprimida,
       p.motivo_supressao
FROM {catalogo}.{schema}.capacitacao_pratica AS p
WHERE p.item_tipo = 'comportamento'
  AND p.grupo IN ('{{grupo}}', 'empresa')
  AND p.mes_ref IN (DATE '{{mes_ref}}', DATE '{{mes_ref_antes}}')
ORDER BY p.grupo, p.item, p.mes_ref

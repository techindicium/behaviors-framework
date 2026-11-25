-- consulta: 08_detalhe_behavior
-- visual: a visão detalhada de um behavior (a taxa por área, a base por conversa e a comparação com 3 meses antes)
-- acesso: agregado
-- Um behavior em todos os grupos, no mês de referência e três meses antes. A base por conversa (gatilhos_com_teto e
-- praticou_com_teto, com no máximo 10 gatilhos por pessoa) vem nula com menos de 20 conversas e na célula escondida;
-- o painel a mostra como está, sem completar.
SELECT p.recorte,
       p.grupo,
       p.item AS comportamento,
       p.mes_ref,
       p.versao_catalogo,
       p.estado_medicao,
       p.taxa_pessoas,
       p.pessoas_elegiveis,
       p.pessoas_praticam,
       p.gatilhos_com_teto,
       p.praticou_com_teto,
       p.conduzidas,
       p.suprimida,
       p.motivo_supressao
FROM {catalogo}.{schema}.capacitacao_pratica AS p
WHERE p.item_tipo = 'comportamento'
  AND p.item = '{{comportamento}}'
  AND p.mes_ref IN (DATE '{{mes_ref}}', DATE '{{mes_ref_antes}}')
ORDER BY p.recorte, p.grupo, p.mes_ref

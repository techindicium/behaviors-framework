-- consulta: 03_ranking
-- visual: o ranking dos behaviors, os menos praticados primeiro (de behaviors, nunca de times)
-- acesso: agregado
-- A célula escondida (protecao) e a do behavior em calibração vêm sem número e vão para o fim da lista.
SELECT p.item AS comportamento,
       p.grupo,
       p.mes_ref,
       p.versao_catalogo,
       p.estado_medicao,
       p.taxa_pessoas,
       p.pessoas_elegiveis,
       p.suprimida,
       p.motivo_supressao
FROM {catalogo}.{schema}.capacitacao_pratica AS p
WHERE p.item_tipo = 'comportamento'
  AND p.grupo = '{{grupo}}'
  AND p.mes_ref = DATE '{{mes_ref}}'
ORDER BY CASE WHEN p.taxa_pessoas IS NULL THEN 1 ELSE 0 END,
         p.taxa_pessoas,
         p.item

-- consulta: 02_areas
-- visual: as áreas lado a lado (a taxa de cada dimensão por time, com o traço da empresa)
-- acesso: agregado
-- A taxa é a de pessoas: das elegíveis (3 gatilhos ou mais na janela de 90 dias), quantas praticam. Os times
-- pequenos já vêm juntos em outros_times, e a célula escondida vem sem número (suprimida, motivo protecao ou
-- em_calibracao). Esta consulta só lê; nada de soma de faixas nem diferença entre células.
SELECT p.recorte,
       p.grupo,
       p.item AS dimensao,
       p.mes_ref,
       p.versao_catalogo,
       p.estado_medicao,
       p.taxa_pessoas,
       p.pessoas_elegiveis,
       p.suprimida,
       p.motivo_supressao,
       c.pessoas_observadas,
       c.cobertura_julgada,
       c.suprimida AS cobertura_suprimida
FROM {catalogo}.{schema}.capacitacao_pratica AS p
LEFT JOIN {catalogo}.{schema}.capacitacao_cobertura AS c
  ON c.recorte = p.recorte
 AND c.grupo = p.grupo
 AND c.mes_ref = p.mes_ref
WHERE p.item_tipo = 'dimensao'
  AND p.mes_ref = DATE '{{mes_ref}}'
ORDER BY p.recorte, p.grupo, p.item

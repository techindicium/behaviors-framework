-- consulta: 04_mapa
-- visual: o mapa de calor (behaviors e dimensões × mês) e a evolução mês a mês do detalhe
-- acesso: agregado
-- Cada mês é a janela de 90 dias que termina nele: meses vizinhos se sobrepõem. O painel só compara dois meses
-- quando os dois têm a mesma versão do catálogo (e nenhuma é "mista"), e nunca tira um número de uma célula
-- escondida a partir de outras.
SELECT p.grupo,
       p.item_tipo,
       p.item,
       p.mes_ref,
       p.versao_catalogo,
       p.estado_medicao,
       p.taxa_pessoas,
       p.suprimida,
       p.motivo_supressao
FROM {catalogo}.{schema}.capacitacao_pratica AS p
WHERE p.grupo = '{{grupo}}'
  AND p.mes_ref >= DATE '{{mes_inicio}}'
  AND p.mes_ref <= DATE '{{mes_ref}}'
ORDER BY p.item_tipo, p.item, p.mes_ref

-- consulta: 01_custo
-- visual: os três números do alto (custo da análise, tokens, dólares por milhão de tokens)
-- acesso: agregado
-- O custo do mês, sem pessoa nem rodada. O mês com menos de 5 pessoas já sai todo suprimido na tabela (tokens e
-- custos vazios), e o painel o conta como suprimido, sem estimar. O mês só aparece depois de fechar, com a folga.
-- O painel soma, no navegador, os tokens e o custo das linhas de um mesmo mês; a coluna pessoas (faixa) nunca entra
-- numa conta.
SELECT c.mes,
       c.etapa,
       c.origem_uso,
       c.modelo,
       c.pessoas,
       c.conversas,
       c.tokens_entrada,
       c.tokens_saida,
       c.tokens_cache_lido,
       c.tokens_cache_gravado_5m,
       c.tokens_cache_gravado_1h,
       c.custo_usd,
       c.atrasado
FROM {catalogo}.{schema}.capacitacao_carga_custo AS c
WHERE c.mes >= DATE '{{mes_inicio_custo}}'
  AND c.mes <= DATE '{{mes_ref}}'
ORDER BY c.mes, c.etapa, c.modelo

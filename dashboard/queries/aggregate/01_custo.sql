-- query: 01_custo
-- visual: os três números do alto (custo da análise, tokens, dólares por milhão de tokens)
-- access: aggregate
-- O custo do mês, sem pessoa nem rodada. O mês com menos pessoas que o grupo mínimo (3 por padrão) já sai todo
-- suprimido na tabela (tokens e custos vazios), e o painel o conta como suprimido, sem estimar. O mês só aparece depois de fechar, com a folga.
-- O painel soma, no navegador, os tokens e o custo das linhas de um mesmo mês; a coluna people (faixa) nunca entra
-- numa conta.
SELECT c.month,
       c.stage,
       c.usage_origin,
       c.model,
       c.people,
       c.conversations,
       c.input_tokens,
       c.output_tokens,
       c.cache_read_tokens,
       c.cache_write_5m_tokens,
       c.cache_write_1h_tokens,
       c.cost_usd,
       c.late
FROM {catalog}.{schema}.load_cost AS c
WHERE c.month >= DATE '{{cost_month_start}}'
  AND c.month <= DATE '{{month}}'
ORDER BY c.month, c.stage, c.model

-- consulta: 07_shadow_formas
-- visual: a visão detalhada de um behavior novo (as variações dele)
-- acesso: agregado
-- As variações que o classificador juntou ao behavior novo, em paráfrase, sem pessoa nem conversa: as linhas do
-- total da janela (slice window) da new_behavior_variation, fora a do original.
SELECT v.variation_id,
       v.new_behavior_id,
       v.relation,
       v.title,
       v.description,
       v.side,
       v.risk_type,
       v.first_month,
       v.fit_reason
FROM {catalogo}.{schema}.new_behavior_variation AS v
WHERE v.new_behavior_id = '{{new_behavior_id}}'
  AND v.slice = 'window'
  AND v.relation <> 'original'
ORDER BY v.first_month, v.variation_id

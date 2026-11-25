-- consulta: 07b_shadow_formas_contagem
-- visual: a contagem de cada variação dos behaviors novos (a seta do ranking e as variações no detalhe)
-- acesso: agregado
-- D122: quantas vezes cada variação de um behavior novo apareceu no sorteio, no total da janela, e a parte dela no
-- behavior novo. A célula oculta (menos de k pessoas, ou a que sai junto para a soma não revelar a escondida) vem
-- sem número e com a marca, e o painel a mostra como as outras células protegidas. O original tem o próprio
-- new_behavior_id em variation_id; as outras variações, o variation_id da 07_shadow_formas. Sem pessoa, conversa,
-- área nem dia.
SELECT f.new_behavior_id,
       f.variation_id,
       f.relation,
       f.sampled_occurrences,
       f.pct_of_new_behavior,
       f.distinct_people,
       f.suppressed,
       f.suppression_reason
FROM {catalogo}.{schema}.new_behavior_variation AS f
WHERE f.slice = 'window'
ORDER BY f.new_behavior_id, f.variation_id

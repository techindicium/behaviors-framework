-- consulta: 07b_shadow_formas_contagem
-- visual: a contagem de cada forma dos shadow behaviors (a seta do ranking e as formas agrupadas no detalhe)
-- acesso: agregado
-- D122: quantas vezes cada forma de um padrão apareceu no sorteio, no total da janela, e a parte dela no grupo. A
-- célula oculta (menos de k pessoas, ou a que sai junto para a soma não revelar a escondida) vem sem número e com a
-- marca, e o painel a mostra como as outras células protegidas. O original tem o próprio grupo_id em forma_id; as
-- outras formas, a variante_id da 07_shadow_formas. Sem pessoa, conversa, área nem dia.
SELECT f.grupo_id,
       f.forma_id,
       f.forma_tipo,
       f.ocorrencias_sorteio,
       f.pct_do_grupo,
       f.pessoas_distintas,
       f.suprimida,
       f.motivo_supressao
FROM {catalogo}.{schema}.descoberta_forma AS f
WHERE f.recorte = 'janela'
ORDER BY f.grupo_id, f.forma_id

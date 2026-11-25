-- consulta: 07_shadow_formas
-- visual: a visão detalhada de um shadow behavior (as formas alternativas do grupo)
-- acesso: agregado
-- As formas que o classificador juntou ao grupo, em paráfrase, sem pessoa nem conversa.
SELECT v.variante_id,
       v.grupo_id,
       v.relacao,
       v.titulo,
       v.descricao,
       v.parece,
       v.risco_tipo,
       v.primeiro_mes,
       v.encaixe_motivo
FROM {catalogo}.{schema}.descoberta_variante AS v
WHERE v.grupo_id = '{{grupo_id}}'
ORDER BY v.primeiro_mes, v.variante_id

-- consulta: 06_shadow
-- visual: os shadow behaviors (o ranking, o mapa de presença e o alerta de risco)
-- acesso: agregado
-- A fila da descoberta cega, sem pessoa, conversa, área nem dia: só o grupo publicado (3 pessoas ou mais), o já no
-- catálogo e o alerta de risco crítico (só a paráfrase, o tipo, o nível e o mês). Não tem área, então o filtro de
-- área do painel não vale aqui. As contagens de pessoas e times vêm em faixa.
SELECT d.grupo_id,
       d.publicado_como,
       d.titulo,
       d.descricao,
       d.parece,
       d.situacao,
       d.relacionado_a,
       d.risco_tipo,
       d.risco_nivel,
       d.ocorrencias_sorteio,
       d.ocorrencias_sinal,
       d.ocorrencias_boa_pratica,
       d.ocorrencias_ma_pratica,
       d.ocorrencias_fecho,
       d.pessoas_distintas,
       d.times_distintos,
       d.primeiro_mes,
       d.desde_mes,
       d.ultimo_mes
FROM {catalogo}.{schema}.descoberta_candidato AS d
WHERE d.situacao IS NULL
   OR d.situacao <> 'descartado'
ORDER BY CASE WHEN d.ocorrencias_sorteio IS NULL THEN 1 ELSE 0 END,
         d.ocorrencias_sorteio DESC,
         d.grupo_id

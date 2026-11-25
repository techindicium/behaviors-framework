-- consulta: 11_trechos_shadow
-- visual: o exemplo da visão detalhada de um shadow behavior (o trecho e o porquê do observador ou do cético)
-- acesso: individual
-- Exige o grupo de leitura individual: lê a descoberta_ocorrencia, que tem o trecho (evidencia) e o porquê
-- (justificativa), com acesso restrito (D118). Nunca compartilhe esta consulta ao vivo com o time de enablement: o
-- resultado compartilhado roda com o acesso de quem compartilhou.
-- O que sai: só o motivo da amostra, o trecho e o porquê. Nunca a pessoa, a conversa, o time, o dia nem os ids dos
-- eventos, e nunca a conversa inteira. Só traz trechos quando o grupo tem 5 pessoas distintas ou mais com trecho. A
-- linha sem trecho sai antes da conta (no base), e não depois: o fecho e o padrão de risco crítico não têm os dois
-- textos (vêm nulos), e os textos vencem pela retenção. Uma pessoa sem trecho não ajuda a esconder outra.
-- As linhas que saem também vêm de 5 pessoas ou mais (crítica da fase 7): cada pessoa dá no máximo 2 trechos (os mais
-- recentes dela), e o corte é de 20 linhas, então a saída cheia tem 10 pessoas ou mais, e a que não enche tem todas
-- as pessoas do base (5 ou mais). A pessoa só ordena; não sai.
-- Fora do registro de acessos: o registro é de cada leitura do individual de uma pessoa, e esta consulta não cita
-- pessoa nem traz menos de 5. O detalhe até o trecho fica neste framework (decisão do produto de 2026-11-25, opção c);
-- registrar também esta leitura está em A_CONFIRMAR (painel/README.md).
WITH base AS (
  SELECT o.grupo_id,
         o.motivo,
         o.evidencia,
         o.justificativa,
         o.dia,
         o.pessoa_id
  FROM {catalogo}.{schema}.descoberta_ocorrencia AS o
  WHERE o.grupo_id = '{{grupo_id}}'
    AND o.evidencia IS NOT NULL
),
suficiente AS (
  SELECT b.grupo_id
  FROM base AS b
  GROUP BY b.grupo_id
  HAVING COUNT(DISTINCT b.pessoa_id) >= 5
),
por_pessoa AS (
  SELECT b.grupo_id,
         b.motivo,
         b.evidencia,
         b.justificativa,
         b.dia,
         ROW_NUMBER() OVER (PARTITION BY b.pessoa_id ORDER BY b.dia DESC, b.evidencia) AS ordem_na_pessoa
  FROM base AS b
  JOIN suficiente AS s
    ON s.grupo_id = b.grupo_id
)
SELECT p.grupo_id,
       p.motivo,
       p.evidencia,
       p.justificativa
FROM por_pessoa AS p
WHERE p.ordem_na_pessoa <= 2
ORDER BY p.dia DESC, p.ordem_na_pessoa
FETCH FIRST 20 ROWS ONLY

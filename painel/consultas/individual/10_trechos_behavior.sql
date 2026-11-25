-- consulta: 10_trechos_behavior
-- visual: os exemplos da visão detalhada de um behavior (o trecho e o porquê do juiz)
-- acesso: individual
-- Exige o grupo de leitura individual: lê a pessoa_ocorrencia, que tem o trecho (evidencia) e o porquê
-- (justificativa), com acesso restrito (D117). Nunca compartilhe esta consulta ao vivo com o time de enablement: o
-- resultado compartilhado roda com o acesso de quem compartilhou.
-- O que sai: só o veredito, o modo de falha (clausula_id), o trecho e o porquê. Nunca a pessoa, a conversa, o time,
-- o dia nem o id do evento, e nunca a conversa inteira (ela não está em tabela nenhuma).
-- Só traz trechos quando o behavior tem 5 pessoas distintas ou mais com trecho na janela, para um trecho não apontar
-- alguém por exclusão. A linha sem trecho sai antes da conta (no base), e não depois: os textos vencem pela retenção
-- (180 dias no padrão) ou saem anulados pela máscara, e uma pessoa sem trecho não ajuda a esconder outra. A ocorrência
-- conduzida pelo BEP fica de fora. A leitura do individual de uma pessoa não é por aqui: é a consulta individual do
-- módulo, que registra o acesso antes de ler (instalacao/GUIA.md).
-- As linhas que saem também vêm de 5 pessoas ou mais (crítica da fase 7): cada pessoa dá no máximo 2 trechos (os mais
-- recentes dela), e o corte é de 40 linhas, então a saída cheia tem 20 pessoas ou mais, e a que não enche tem todas
-- as pessoas do base (5 ou mais). A pessoa só ordena; não sai.
-- A janela não é um filtro livre: o mes_ref é só o último dia de um mês (o padrão do filtro), e o começo da janela
-- (90 dias antes) sai dele aqui, e não de um parâmetro. Duas rodadas não diferem de um dia só.
-- Fora do registro de acessos: o registro é de cada leitura do individual de uma pessoa, e esta consulta não cita
-- pessoa nem traz menos de 5. O detalhe até o trecho fica neste framework (decisão do produto de 2026-11-25, opção c);
-- registrar também esta leitura está em A_CONFIRMAR (painel/README.md).
WITH base AS (
  SELECT o.comportamento,
         o.veredito,
         o.clausula_id,
         o.evidencia,
         o.justificativa,
         o.dia,
         o.pessoa_id
  FROM {catalogo}.{schema}.pessoa_ocorrencia AS o
  WHERE o.comportamento = '{{comportamento}}'
    AND o.dia > DATE '{{mes_ref}}' - INTERVAL '90' DAY
    AND o.dia <= DATE '{{mes_ref}}'
    AND o.conduzida = FALSE
    AND o.veredito IN ('praticou', 'oportunidade')
    AND o.evidencia IS NOT NULL
),
suficiente AS (
  SELECT b.comportamento
  FROM base AS b
  GROUP BY b.comportamento
  HAVING COUNT(DISTINCT b.pessoa_id) >= 5
),
por_pessoa AS (
  SELECT b.comportamento,
         b.veredito,
         b.clausula_id,
         b.evidencia,
         b.justificativa,
         b.dia,
         ROW_NUMBER() OVER (PARTITION BY b.pessoa_id ORDER BY b.dia DESC, b.evidencia) AS ordem_na_pessoa
  FROM base AS b
  JOIN suficiente AS s
    ON s.comportamento = b.comportamento
)
SELECT p.comportamento,
       p.veredito,
       p.clausula_id,
       p.evidencia,
       p.justificativa
FROM por_pessoa AS p
WHERE p.ordem_na_pessoa <= 2
ORDER BY p.dia DESC, p.ordem_na_pessoa
FETCH FIRST 40 ROWS ONLY

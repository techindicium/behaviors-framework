---
name: pessoa-<nome-em-kebab-case>
description: "<quando o padrão se aplica e o que a pessoa faz, em uma ou duas frases, com as suas palavras>"
metadata:
  actor: pessoa
  scope: pessoa
  layer: TO_CONFIRM
  catalog: pessoas-v1
  expected_level: TO_CONFIRM
  dimension: TO_CONFIRM
  context: todos
  guided_steps: TO_CONFIRM
  guided_rungs: TO_CONFIRM
  study_pillar: TO_CONFIRM
  evidence_grade: TO_CONFIRM
  evidence_source: TO_CONFIRM
  evidence_type: TO_CONFIRM
  log_visibility: TO_CONFIRM
  min_source_level: N2
  status: candidate
  origin: descoberta
  side: <boa_pratica | ma_pratica>
  risk_type: <um da lista do pedido>
---

# <Título curto>

**Intenção:** <por que isso importa no trabalho, em uma frase>. <Quando o padrão dispara: o gatilho, a situação em que a pessoa escolhe>.

**Evidência:**
- <os tipos de evento da conversa que mostram o ato (a mensagem da pessoa, a resposta do assistente, a ferramenta), nunca o texto deles>

**Decisão:** <a situação de trabalho, genérica, e o ato da pessoa que o padrão olha>

O que decide no log:
- **sim (`true`):** <o que, na conversa, mostra a prática>
- **não (`false`):** <o ato contrário visível; a falta de algo não basta>
- **`na`:** <quando o padrão não se aplica à conversa>

**Modos de falha:**
- <o modo de falha ou de acerto, em uma frase que se sustenta sozinha>. Prova: <o que no log mostra isso>

## Limites

- **Fora de escopo (`na`):** <quando o padrão não se aplica>

## Calibração

TO_CONFIRM

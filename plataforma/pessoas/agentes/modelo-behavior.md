---
name: pessoa-<nome-em-kebab-case>
description: "<quando o padrão se aplica e o que a pessoa faz, em uma ou duas frases, com as suas palavras>"
metadata:
  quem: pessoa
  nivel: pessoa
  camada: A_CONFIRMAR
  catalogo: pessoas-v1
  nivel_esperado: A_CONFIRMAR
  dimensao: A_CONFIRMAR
  contexto: todos
  conduzido_etapas: A_CONFIRMAR
  conduzido_degraus: A_CONFIRMAR
  pilar_estudo: A_CONFIRMAR
  forca_grau: A_CONFIRMAR
  forca_origem: A_CONFIRMAR
  forca_tipo: A_CONFIRMAR
  ponte_log: A_CONFIRMAR
  fonte_minima: N2
  estado: candidato
  origem: descoberta
  parece: <boa_pratica | ma_pratica>
  risco_tipo: <um da lista do pedido>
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

A_CONFIRMAR

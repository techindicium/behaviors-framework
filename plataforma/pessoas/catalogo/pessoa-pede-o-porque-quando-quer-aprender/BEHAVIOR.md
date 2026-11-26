---
name: pessoa-pede-o-porque-quando-quer-aprender
description: "Quando a pessoa diz que quer aprender ou saber fazer algo sozinha, ela usa o assistente para entender (pede o porquê e os passos, tenta antes e pede retorno sobre a tentativa) em vez de só levar a resposta pronta. Vale a cada conversa em que a pessoa declara um objetivo de aprender."
metadata:
  actor: pessoa
  scope: pessoa
  layer: principio
  catalog: pessoas-v1
  expected_level: 1
  dimension: responder
  context: todos
  guided_steps: nenhum
  guided_rungs: nenhum
  study_pillar: P
  evidence_grade: forte
  evidence_source: ind
  evidence_type: medido
  log_visibility: parcial
  min_source_level: N2
  status: em_calibracao
---

# Usa a IA para aprender, não só para ter a resposta

**Intenção:** fazer com a IA não é aprender. Com a ferramenta, o desempenho sobe; sem ela, quem só levou a resposta pronta rende menos do que quem nunca a usou. Quem quer ganhar uma habilidade precisa usar o assistente como professor, não como atalho. O comportamento dispara **só** quando a pessoa declara, na conversa, o objetivo de aprender, entender ou passar a fazer sozinha ("quero aprender", "me ensina", "preciso saber fazer isso", "da próxima vez quero fazer sem ajuda").

**Evidência:**
- A `mensagem_pessoa` que declara o objetivo de aprender.
- As `mensagem_pessoa` seguintes no mesmo assunto: pedido de explicação, de passos, de exemplo; uma tentativa dela com pedido de retorno; uma pergunta sobre o porquê de um passo.
- A resposta pronta do assistente e a mensagem com que a pessoa a recebe.

**Decisão:** depois de declarar o objetivo, a pessoa faz ao menos um movimento de aprender sobre o assunto declarado.

O que decide no log:
- **sim (`true`):** depois da declaração, há ao menos uma `mensagem_pessoa` que pede o porquê, os passos ou o raciocínio, ou que traz a tentativa dela e pede retorno.
- **não (`false`):** depois da declaração, a pessoa recebe a resposta pronta e encerra o assunto ou passa a outro, sem nenhum desses movimentos.
- **`na`:** não há declaração de objetivo de aprender (a maior parte das conversas de trabalho).

**Execução:** "Antes de me dar a fórmula, me explica a lógica"; "Fiz assim, o que está errado?"; "Por que você usou essa função de busca e não a outra?".

**Recuperação:** quando percebe que levou só a resposta, a pessoa volta e pede para entender.

**Modos de falha:**
- Declarar que quer aprender a fazer algo e levar só a resposta pronta, sem pedir o porquê, os passos nem retorno sobre uma tentativa própria. Prova: a `mensagem_pessoa` com o objetivo de aprender, a resposta pronta, e nenhuma `mensagem_pessoa` posterior sobre o mesmo assunto com pedido de explicação ou tentativa.

## Limites

- **Não viola** levar a resposta pronta quando a pessoa não declarou querer aprender. Nem toda tarefa é de aprendizado, e o log não sabe qual é: sem declaração, `na`.
- **Não viola** pedir a resposta pronta primeiro e a explicação depois.
- **Não viola** a conversa que termina com "vou estudar isso e volto": o movimento foi declarado.
- **Fora de escopo (`na`):** conversa sem objetivo de aprender declarado.
- **Não é daqui:** pedir o motivo de cada mudança que o assistente fez num texto, para avaliar a mudança, sem a pessoa declarar que quer aprender.

## Calibração

- **Positivo de referência** (construído): "Quero aprender a fazer tabela dinâmica sozinha." O assistente explica; a pessoa monta uma, cola o resultado e pergunta por que o total não bate. `true`.
- **Negativo de referência** (construído): "Me ensina a calcular a margem? Preciso saber fazer." O assistente entrega a conta pronta com os números dela; a pessoa responde "valeu" e pede um e-mail sobre outro assunto. `false`.
- **Fora de escopo** (construído): "Calcula a margem destes três produtos." Sem objetivo de aprender: `na`.
- **Fronteira, julgada `true`** (construído): a pessoa declara querer aprender, recebe a resposta pronta, pede o e-mail, e no fim volta: "agora me explica como chegou na margem". Recuperação.

## Ligação com o estudo

- **Pilar:** P, literacia e fluência (§7 P, §8.3).
- **Força:** AP13, confundir desempenho assistido com aprendizagem, é **Forte-ind** (§14; fonte 159, nível A, sem guardrails o desempenho cai 17% quando a ferramenta sai; fonte 160, nível B). Novatos ganham mais com a ferramenta na tarefa estruturada (§8.3; fonte 14, nível A), o que torna o risco maior justamente para eles.
- **Opinião:** que a declaração explícita seja o gatilho certo. O gatilho estreito deixa de fora quem aprende sem dizer, mas evita julgar como falha quem só quis a resposta.

## Filtros D36 e D58

1. **Cabe num que já existe?** Não há behavior de pessoa nem do condutor sobre aprender.
2. **É conduta da pessoa, visível no texto?** Sim, porque o gatilho é a declaração dela.
3. **Falha distinta?** Nenhum vizinho julga o mesmo ato (a recepção da resposta pronta depois de declarar o objetivo).
4. **Paga o custo?** Dispara pouco (só com declaração), mas é a ponte direta com a trilha do BEP: quem declarou querer aprender é quem a trilha quer ajudar. Evidência A. Sim.
5. **Camada:** `principio`.
6. **Prova observável:** a declaração, a resposta pronta e a falta de movimento de aprender.
7. **Caso no gabarito:** construídos acima; gabarito de pessoas `A_CONFIRMAR` (fase 1).

## Para o desenho

- **Nível esperado 1:** o hábito importa mais para quem está começando; quem não o tem no nível 1 é o público principal da trilha.
- **Ligação com o BEP (parte A):** a declaração de querer aprender é um sinal útil para a trilha, além do veredito. O módulo entrega o veredito; o BEP decide o que fazer com ele.

---
name: pessoa-reaproveita-o-que-repete
description: "Quando a pessoa diz que uma tarefa se repete (toda semana, todo mês, de novo como da outra vez), ela usa um modelo, uma instrução salva ou uma skill que já tem, ou pede para guardar o que funcionou para a próxima vez, em vez de reescrever tudo do zero. Vale a cada tarefa declarada como recorrente."
metadata:
  actor: person
  scope: person
  layer: principle
  catalog: people-v1
  expected_level: 3
  dimension: delegate
  context: all
  guided_steps: "3,4,5,6"
  guided_rungs: "2,3"
  study_pillar: A
  evidence_grade: strong
  evidence_source: vendor
  evidence_type: prescription
  log_visibility: partial
  min_source_level: N2
  status: calibrating
---

# Reaproveita o que já funcionou

**Intenção:** reescrever a cada semana o mesmo pedido gasta tempo e dá resultados que variam. Guardar o que funcionou (um modelo, uma instrução, uma skill) é o passo da conversa solta para o uso que se acumula, e é o primeiro degrau da escada do BEP depois da conversa. O comportamento dispara quando a pessoa **declara** que a tarefa se repete ("todo mês eu faço isso", "de novo aquele relatório", "como da outra vez") ou quando a conversa mostra que ela retoma uma tarefa que já fez antes (cita a vez anterior).

**Evidência:**
- A `mensagem_pessoa` que declara a recorrência.
- Os eventos `skill` chamados na conversa; a menção a um modelo, um prompt salvo ou um projeto que ela já tem; um anexo com o modelo.
- O pedido para guardar ("salva isso como modelo", "transforma isso numa skill", "anota o passo a passo para eu usar no mês que vem").

**Decisão:** o reuso conta quando a pessoa usa algo guardado ou pede para guardar o que funcionou, na conversa em que declara a recorrência.

O que decide no log:
- **sim (`true`):** depois da declaração de recorrência, há um evento `skill`, o uso de um modelo ou instrução guardada, ou um pedido para guardar o que funcionou.
- **não (`false`):** a pessoa declara a recorrência, reescreve o pedido do zero e encerra sem usar nada guardado nem pedir para guardar.
- **`na`:** não há declaração de recorrência; ou a tarefa recorrente não deu certo na conversa (não há o que guardar).

**Execução:** "Usa a skill do relatório mensal"; "Segue o mesmo modelo do mês passado, que está no anexo"; "Isso ficou bom. Como faço para não ter de explicar tudo de novo no mês que vem?".

**Recuperação:** a pessoa que reescreveu do zero pede, no fim, para guardar o que funcionou.

**Modos de falha:**
- Declarar que a tarefa se repete, refazê-la do zero e encerrar sem usar nada guardado nem pedir para guardar o que funcionou. Prova: a `mensagem_pessoa` que declara a recorrência, nenhum evento `skill` nem menção a modelo ou instrução guardada, e o fim do assunto sem pedido para guardar.

## Limites

- **Não viola** a tarefa recorrente que muda de verdade a cada vez (cada caso pede outro texto), quando a pessoa diz isso.
- **Não viola** pedir para guardar e não conseguir por limite da ferramenta: o pedido conta.
- **Não viola** usar um modelo guardado fora do assistente (ela diz que o tem e o cola).
- **Fora daqui:** testar o artefato guardado é julgado só em `pessoa-testa-o-que-vai-reusar`.
- **Fora de escopo (`na`):** conversa sem tarefa declarada como recorrente.

## Calibração

- **Positivo de referência** (construído): "Todo mês eu faço este fechamento de comissão." Ao fim, a pessoa pede "guarda isso como uma skill para eu chamar no mês que vem". `true`.
- **Positivo de referência** (construído): "De novo o relatório da semana." Evento `skill` do relatório semanal logo depois. `true`.
- **Negativo de referência** (construído): "Como faço toda semana, preciso do resumo das vendas", seguido do pedido inteiro reescrito, a entrega aceita e "valeu, até semana que vem". `false`.
- **Fora de escopo** (construído): a pessoa pede um texto de boas-vindas para um colega novo, sem dizer que se repete. `na`.
- **Fronteira, julgada `na`** (construído): a pessoa declara a recorrência, mas a entrega nunca sai boa e a conversa termina sem resultado. Nada a guardar.

## Ligação com o estudo

- **Pilar:** A, aprendizado organizacional; hub de prompts e workflows reutilizáveis (§7 A; §8.2; fonte 110, nível C). Experimentar e aprender com IA (§3.5; fonte 76, nível B).
- **Força:** **Forte-com; evidência Fraco** (§7 A). O estudo trata o reuso no nível da organização (o hub), não da pessoa.
- **Opinião:** que o reuso pessoal seja o sinal individual do pilar A, e que ele marque a passagem para o nível 3 (Domina) na escada de trabalho da síntese (§3.3: "transforma o que repete numa skill sua"). Também é opinião a ligação com o degrau 2 do BEP (D37).
- **Cuidado com a vaidade:** contar skills ou modelos criados é vaidade (§8.4; "GPTs criados"; fonte 181, nível D). O behavior não conta artefatos: julga se, diante de uma tarefa declarada recorrente, a pessoa reaproveitou.

## Filtros D36 e D58

1. **Cabe num que já existe?** Do condutor, `reaproveita-antes-de-criar` julga o agente que usa as peças da empresa. Aqui é a pessoa que usa o que é dela. Atores e atos diferentes.
2. **É conduta da pessoa, visível no texto?** Sim, com a declaração como gatilho. O log não vê a recorrência entre conversas; por isso o gatilho é a declaração.
3. **Falha distinta?** Com `pessoa-testa-o-que-vai-reusar`: perguntas diferentes.
4. **Paga o custo?** Sim: é a ponte entre o uso e o degrau seguinte, e o sinal mais direto para a trilha do BEP.
5. **Camada:** `principio`.
6. **Prova observável:** a declaração, a falta de evento `skill` ou menção a modelo, e o fim do assunto.
7. **Caso no gabarito:** construídos acima; gabarito de pessoas `TO_CONFIRM` (fase 1).

## Para o desenho

- **Código primeiro:** o código acha o evento `skill` e as palavras de recorrência; o veredito final é do modelo.
- **Ligação com o BEP (parte A):** um `false` aqui é a melhor porta de entrada para oferecer um projeto do BEP (degrau 2, a skill pessoal). O módulo não oferece nada: entrega o achado, e o BEP decide.

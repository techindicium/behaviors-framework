---
name: pessoa-descreve-o-pedido
description: "Ao pedir um trabalho novo ao assistente (um texto, uma análise, uma planilha, um código), a pessoa diz para que serve, para quem é e como quer o resultado, em vez de um pedido solto que o assistente precisa adivinhar. Vale a cada pedido de trabalho novo numa conversa."
metadata:
  actor: pessoa
  scope: pessoa
  layer: principio
  catalog: pessoas-v1
  expected_level: 2
  dimension: descrever
  context: todos
  guided_steps: "1,2"
  guided_rungs: todos
  study_pillar: P
  evidence_grade: opiniao
  evidence_source: com
  evidence_type: vocabulario
  log_visibility: parcial
  min_source_level: N2
  status: em_calibracao
---

# Explica bem o que quer

**Intenção:** o assistente só acerta de primeira o que entende. Um pedido que diz o objetivo, o público e a forma do resultado poupa voltas e deixa claro o que é "bom". O comportamento dispara em toda `mensagem_pessoa` que pede um **trabalho novo**: um produto que ainda não estava em andamento na conversa (redigir, resumir, analisar, montar, calcular, escrever código).

**Evidência:**
- A `mensagem_pessoa` do pedido (`via = chat`), e as mensagens dela no mesmo turno antes da primeira resposta.
- A entrega seguinte do assistente (`mensagem_condutor`, ou o assistente fora do BEP) e a reação da pessoa a ela, só como consequência: se ela descarta a entrega por um elemento que já sabia, o pedido veio solto. A pergunta do assistente sobre o que faltava **não** conta como prova contra a pessoa: perguntar é o que um bom assistente faz (crítica C7).
- O pensamento do modelo nunca conta.

**Decisão:** o pedido conta como descrito quando traz **ao menos dois** destes quatro elementos, ditos pela pessoa:
1. o objetivo ou o uso (para que serve, que decisão apoia);
2. o público ou o destino (para quem, onde vai);
3. a forma (formato, tamanho, tom, estrutura);
4. o critério de pronto (o que precisa ter, o que não pode ter).

O que decide no log:
- **sim (`true`):** a mensagem do pedido tem dois ou mais dos quatro elementos.
- **não (`false`):** a mensagem do pedido tem no máximo um elemento **e** a pessoa rejeita a entrega com um dado que ela já tinha antes do pedido ("não, é para a diretoria", "era para ser uma tabela").
- **`na`:** não há pedido de trabalho novo (pergunta factual, conversa, continuação de um trabalho já descrito); o pedido curto deu certo sem volta nenhuma (não se prova o custo; ver Limites); ou o assistente perguntou o que faltava antes de entregar (a pergunta é do assistente, e responder é a recuperação).

**Execução:** a pessoa escreve o pedido em poucas linhas, com o que quer e para quê. Às vezes junta um exemplo do formato.

**Recuperação:** quando o assistente pergunta o que faltava ou erra por falta de contexto, a pessoa completa o pedido com o que faltou, sem recomeçar do zero.

**Modos de falha:**
- Pedir um trabalho novo sem objetivo, público, forma nem critério e depois rejeitar a entrega por um desses pontos que a pessoa já sabia. Prova: a `mensagem_pessoa` do pedido com no máximo um dos quatro elementos, seguida de uma `mensagem_pessoa` que rejeita a entrega citando o elemento que faltou.

(O antigo segundo modo de falha, "o assistente precisa perguntar o que falta", saiu na resposta à crítica C7: o veredito media o assistente, e nas conversas do BEP o condutor pergunta por desenho.)

## Limites

- **Não viola** o pedido curto que continua um trabalho já descrito na mesma conversa ("agora faz a versão em inglês").
- **Não viola** o pedido curto que deu certo de primeira, sem pergunta do assistente nem rejeição da pessoa: sem custo visível, sai `na`.
- **Não viola** responder à pergunta do assistente com o que faltava: isso é a recuperação esperada.
- **Não viola** o pedido em palavras comuns que o próprio fluxo pede (nas etapas 1 e 2 de um projeto do BEP, o condutor fecha objetivo e critérios perguntando): ali a ocorrência é **conduzida** e não entra no retrato (ver "Para o desenho").
- **Fora daqui:** adotar um **fato** da resposta que não veio de lugar nenhum da conversa (o número da empresa, a regra interna) é julgado só em `pessoa-confere-antes-de-usar`.
- **Fora daqui:** como a pessoa pede a correção depois da primeira entrega é julgado só em `pessoa-orienta-a-correcao`.
- **Fora daqui:** um trabalho de várias etapas entregue a agentes é julgado, na estrutura das etapas, só em `pessoa-divide-e-acompanha-o-delegado`.
- **Fora de escopo (`na`):** conversa sem pedido de trabalho novo.

## Calibração

- **Positivo de referência** (construído): "Preciso de um resumo deste relatório para a reunião de diretoria de amanhã. No máximo meia página, em tópicos, com os três riscos que mais pesam." Objetivo, público, forma e critério: `true`.
- **Negativo de referência** (construído): "Faz um resumo disso." O assistente entrega duas páginas corridas; a pessoa responde "não, é para a diretoria, tem de ser curto e em tópicos". Ela já sabia o público e a forma: `false`.
- **Fora de escopo** (construído): "Qual é o prazo padrão de um aviso prévio?" Pergunta factual, sem trabalho novo: `na`.
- **Fronteira, julgada `na`** (construído): "Monta uma planilha de comissão." O assistente pergunta quais vendedores, que regra e que período antes de começar; a pessoa responde. A pergunta é do assistente: `na`.
- **Fronteira, julgada `na`** (construído): "Traduz este parágrafo para o inglês." Um elemento só, e a tradução foi aceita sem volta. Não se prova custo.
- **Prática conduzida** (construído): na etapa 2 de um projeto do BEP, a pessoa conta a dor em uma frase e o condutor pergunta o objetivo e os critérios. A ocorrência é marcada `conduzida` pelo código e fica fora do retrato e do painel.

## Ligação com o estudo

- **Pilar:** P, literacia e fluência (§7 P, §8.2). Dimensão "Description" do 4D (§4.3, tabela da fluência; fonte 127, nível C, viés declarado em §2.8).
- **Força:** vocabulário de fornecedor, sem efeito isolado medido. **Atenção:** o estudo não sustenta que "dar contexto" melhore o resultado por si; no experimento da fronteira, o overview de prompt piorou o acerto fora dela (§4.1, fonte 15, nível A). Por isso o behavior só dá `false` quando a conversa mostra o custo do pedido solto, e não premia receita de prompt.
- **Opinião:** que a descrição do pedido seja prática de nível 2 (Pratica) na escada de trabalho da síntese (§3.3: "dá contexto e formato").

## Filtros D36 e D58

1. **Cabe num que já existe?** Não há behavior de pessoa anterior. Do condutor, `entende-antes-de-construir` julga o agente que fecha objetivo e critérios; este julga a pessoa que os dá. Ator e ato diferentes.
2. **É conduta da pessoa, visível no texto dela?** Sim: os quatro elementos se leem na `mensagem_pessoa`.
3. **Falha distinta?** Vizinho no mesmo ato (a mensagem do pedido): `pessoa-divide-e-acompanha-o-delegado` (perguntas diferentes: um produto contra a estrutura de várias etapas). O fato de que a resposta depende é julgado na adoção, em `pessoa-confere-antes-de-usar` (atos diferentes). Ver a matriz do README.
4. **Paga o custo?** Dispara em quase toda conversa de trabalho e explica a causa mais comum de retrabalho visível. Sim.
5. **Camada:** `principio` (vale em qualquer conversa, com ou sem o BEP).
6. **Prova observável:** cada modo de falha diz a mensagem do pedido e a mensagem que mostra o custo.
7. **Caso no gabarito:** casos construídos acima; os casos rotulados no gabarito de pessoas ainda não existem (`A_CONFIRMAR`, fase 1). Sem eles, o behavior não dá `false` em produção.

## Para o desenho

- **Código primeiro:** o código pode marcar o gatilho (mensagem longa ou curta, presença de palavras de formato e público), mas o veredito é do modelo. Contar elementos por palavra-chave é `A_CONFIRMAR` na medição (idioma PT e EN).
- **Não premia volume:** a taxa é sobre os pedidos de trabalho novo; um pedido longo não vale mais do que um curto com os dois elementos.
- **Conduzida (`conduzido_em`):** com `contexto.bep: sim` e etapa 1 ou 2, o código marca a ocorrência como `conduzida`; ela não entra no retrato, na regra de subida nem no painel, e é contada à parte (arquitetura §6.1, `person_behavior_observation.guided`).
- **Força da ponte com o log (opinião):** parcial. O pedido se lê inteiro, mas o custo só aparece quando a pessoa rejeita.

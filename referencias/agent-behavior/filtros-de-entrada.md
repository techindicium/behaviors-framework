# Filtros de entrada de um behavior das pessoas

Um behavior das pessoas é a régua de uma prática observável na conversa da pessoa com a IA. Não é um eval nem uma nota da pessoa. O catálogo só cresce quando faz sentido: dois behaviors que se sobrepõem fazem o juiz dar dois rótulos ao mesmo ato e confundem quem lê o retrato.

Todo behavior novo, inclusive o que chega da descoberta cega como rascunho `estado: candidato`, passa pelos sete filtros abaixo, nesta ordem. A resposta a cada um fica escrita numa seção dos filtros no próprio `BEHAVIOR.md` (no catálogo `pessoas-v1`, ela se chama `## Filtros D36 e D58`, das decisões do projeto de origem).

## Os sete filtros

1. **Cabe num que já existe?** Uma cláusula, um modo de falha ou um limite a mais num behavior existente é o padrão. Só siga se nenhum cobrir.
2. **É prática da pessoa, visível no texto?** A pergunta é se a pessoa agiu de um jeito, e se dá para ver isso nas mensagens dela, nas respostas da IA e nas ferramentas registradas. O que a ferramenta já impede, ou o que só se vê fora da conversa, não vira behavior.
3. **É falha distinta?** Para cada vizinho que pode dar `false` no mesmo ato (o evento citado, não a situação), classifique o par:
   - **duplicata** (a mesma cláusula sobre o mesmo ato): não crie; ajuste o vizinho;
   - **específico contra genérico** (a mesma pergunta, e um é mais específico): só crie se o específico explicar a falha melhor; ele vira o principal no retrato;
   - **perguntas diferentes** (o ato, o que se disse sobre o ato, a causa): os dois podem existir, com um "Fora daqui" em cada um que parta o terreno.
4. **Paga o custo?** Todo behavior entra em todo julgamento e pede casos positivo e negativo na calibração. O ganho (a força da prática no estudo, o custo do erro) tem de pagar isso.
5. **Camada:** declare `metadata.camada: principio` (vale para qualquer conversa) ou `fluxo` (um passo de um processo). Princípio novo é raro e pede o OK do dono do catálogo.
6. **Prova observável:** diga quais eventos da conversa decidem `true`, `false` e `na`. Sem prova observável, o behavior não entra.
7. **Caso no gabarito:** pelo menos um positivo e um negativo de referência, construídos (nunca de uma conversa real), na seção `## Calibração`.

Os critérios do framework Agent Behavior (frequente, alto impacto, define o agente, ambíguo sem ser dito, espalhado pelo contexto, útil para depurar; ver `especificacao/writing-agent-behavior/references/deciding-what-to-save.md`) valem também para manter um behavior: o que vira procedimento, ou fica garantido pela ferramenta, passa a ser cláusula de outro ou sai.

## Os estados

| Estado | Quem põe | O que quer dizer |
|---|---|---|
| `candidato` | a descoberta cega (o observador, conferido pelo cético e consolidado pelo classificador) | um rascunho no formato, com campos em `A_CONFIRMAR` e sem os filtros respondidos; não entra em julgamento nem nas versões do catálogo. O validador o confere com `--candidato` |
| `em_calibracao` | a skill `construir-behavior`, depois dos sete filtros | entra no julgamento, com o retrato marcado como em calibração; muda a `versao_catalogo`, e o juiz julga de novo |
| `medido` | o dono do catálogo, depois da medição contra o gabarito | entra no julgamento sem marca; leva `gabarito: validado` ou `gabarito: nao_validado` (o provisório) |

## O exemplo comentado

O `plataforma/pessoas/catalogo/pessoa-confere-antes-de-usar/BEHAVIOR.md` é o exemplo de referência. Leia nele:

- o **cabeçalho**: `metadata.quem: pessoa`, a `camada`, o `catalogo`, a `dimensao`, o `estado` e as forças da prática (`forca_*`, `ponte_log`). Os campos e os valores aceitos estão no validador (`validador/validar_behaviors.py`);
- a **Intenção**, que diz por que a prática importa e quando dispara (a adoção de um conteúdo conferível);
- a **Decisão**, que diz o que o juiz não precisa decidir. Por exemplo, a falta de conferência na conversa não prova que a pessoa não conferiu fora, e por isso o `false` exige adoção explícita;
- os **Limites**, com os "Fora daqui" que partem o terreno com os vizinhos (o filtro 3);
- a **Calibração**, só com casos construídos, incluindo a fronteira e o acerto por sorte;
- a seção dos **filtros**, com a resposta a cada um.

Os outros nove behaviors do catálogo `pessoas-v1`, ao lado dele, seguem o mesmo molde. O `CATALOGO.md` da pasta traz a lista e as dimensões.

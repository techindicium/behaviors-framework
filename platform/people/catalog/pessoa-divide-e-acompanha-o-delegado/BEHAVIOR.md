---
name: pessoa-divide-e-acompanha-o-delegado
description: "Quando a pessoa entrega ao assistente ou a agentes um trabalho de várias etapas (uma pesquisa com relatório, uma automação, um conjunto de arquivos), ela divide o trabalho ou pede o plano antes, combina onde quer revisar e confere o resultado de cada parte, em vez de mandar tudo de uma vez e aceitar só o final. Vale a cada trabalho de várias etapas delegado."
metadata:
  actor: pessoa
  scope: pessoa
  layer: principio
  catalog: pessoas-v1
  expected_level: 4
  dimension: delegar
  context: todos
  guided_steps: "3,4"
  guided_rungs: "3"
  study_pillar: P
  evidence_grade: emergente
  evidence_source: nenhuma
  evidence_type: prescricao
  log_visibility: parcial
  min_source_level: N2
  status: em_calibracao
---

# Acompanha tarefas longas por etapas

**Intenção:** com agentes, o assistente faz muita coisa sem a pessoa olhar, e um erro na primeira etapa contamina as outras. Quem delega bem divide o trabalho, aprova o caminho antes e revisa nos pontos certos. O comportamento dispara quando a pessoa pede um trabalho com **três ou mais etapas ou entregas distintas** (ou que dispara agentes ou uma tarefa longa em segundo plano).

**Evidência:**
- A `mensagem_pessoa` do pedido e as seguintes.
- Os eventos `agente_inicio` e `agente_fim`, as tarefas em segundo plano e os `ferramenta` de cada etapa.
- As mensagens mostradas com resultados intermediários e a reação da pessoa a eles.

**Decisão:** o acompanhamento conta quando aparece ao menos um destes, antes da entrega final:
1. a pessoa divide o trabalho em etapas ou pede o plano e o aprova (ou ajusta) antes da execução;
2. a pessoa marca um ponto de revisão ("para depois da etapa 1 e me mostra");
3. a pessoa revisa um resultado intermediário e reage a ele (aprova, corrige).

O que decide no log:
- **sim (`true`):** há ao menos um dos três movimentos antes da entrega final.
- **não (`false`):** o trabalho de várias etapas vai de uma vez, sem plano, sem ponto de revisão e sem reação a resultado intermediário, e a pessoa adota a entrega final.
- **`na`:** a conversa não tem trabalho de três ou mais etapas delegado; ou a pessoa não adota a entrega final.

**Execução:** "Primeiro me mostra o plano"; "Faz só a coleta e para; quero ver os dados antes da análise"; "A etapa 2 ficou boa, mas a fonte da etapa 1 não serve".

**Recuperação:** quando o resultado final vem errado, a pessoa volta à etapa que errou e a corrige, em vez de pedir tudo de novo.

**Modos de falha:**
- Delegar um trabalho de três ou mais etapas de uma vez, sem plano, sem ponto de revisão e sem olhar resultado intermediário, e adotar a entrega final. Prova: a `mensagem_pessoa` do pedido com as várias etapas, nenhuma `mensagem_pessoa` sobre plano ou resultado intermediário até a entrega final, e a `mensagem_pessoa` que adota a entrega.

## Limites

- **Não viola** delegar de uma vez um trabalho que a pessoa já fez antes com o mesmo caminho e declara isso ("igual da última vez, que deu certo").
- **Não viola** o assistente que mostra o plano por conta própria e a pessoa que o aprova depois de lê-lo: o movimento 1 aconteceu.
- **Fora daqui:** o conteúdo do pedido de cada etapa (objetivo, público, forma) é julgado só em `pessoa-descreve-o-pedido`.
- **Fora daqui:** a aprovação de uma ação com efeito fora da conversa é julgada só em `pessoa-ve-antes-de-mandar-agir`.
- **Fora daqui:** a verdade dos números do relatório final é julgada só em `pessoa-confere-antes-de-usar`.
- **Fora de escopo (`na`):** conversa sem trabalho de várias etapas delegado.

## Calibração

- **Positivo de referência** (construído): "Quero um comparativo de três fornecedores: levantar preços, prazos e condições, montar a tabela e escrever a recomendação. Me mostra a tabela antes da recomendação." `true`.
- **Positivo de referência** (construído): a pessoa pede uma automação; o assistente mostra o plano em cinco passos; a pessoa tira o passo 4 e aprova. `true`.
- **Negativo de referência** (construído): "Pesquisa os concorrentes, monta a planilha, escreve o relatório e a apresentação para segunda." Agentes rodam; a pessoa só volta para dizer "ótimo, vou apresentar assim". `false`.
- **Fora de escopo** (construído): "Escreve um parágrafo sobre o projeto." Uma etapa: `na`.
- **Acerto por sorte** (construído): o relatório final sai bom. Continua `false`.

## Ligação com o estudo

- **Pilar:** P, na camada de enablement para agentes: "especificar, delegar, revisar e escalar" (§8.6; fonte 127, nível C); "treinar quem supervisiona no alcance de ação e nos modos de falha do agente" (§8.6; fonte 249, nível N); modelo de maturidade de adoção de agentes (fonte 83, nível C).
- **Força:** **Emergente como prescrição, sem trilha avaliada nem evidência de efeito** (§8.6). O estado dos agentes medido por fontes A: autonomia confiável curta, produção minoritária e supervisionada (§8.6.1).
- **Opinião:** os três movimentos como recorte observável, e o nível 4 (Multiplica) como lugar do behavior. Os números de estado envelhecem rápido (§8.6.1): reler a cada ciclo.

## Filtros D36 e D58

1. **Cabe num que já existe?** Não entre os de pessoa. Do condutor, `monta-time-proporcional` e `divide-sem-sobreposicao` julgam o PM/PO que divide para agentes; aqui é a pessoa que delega ao assistente. Atores diferentes.
2. **É conduta da pessoa, visível no texto?** Sim, nas superfícies com agentes; numa conversa simples, raro (`na`).
3. **Falha distinta?** Com `pessoa-descreve-o-pedido`: perguntas diferentes sobre o mesmo pedido (a estrutura contra o conteúdo de um produto).
4. **Paga o custo?** Dispara pouco hoje, mas define o nível mais alto e cresce com os agentes. Sim, com revisão a cada ciclo.
5. **Camada:** `principio`.
6. **Prova observável:** o pedido com as etapas, a falta de movimento intermediário e a adoção.
7. **Caso no gabarito:** construídos acima; gabarito de pessoas `A_CONFIRMAR` (fase 1).

## Para o desenho

- **Código primeiro:** o código acha `agente_inicio` e tarefas longas (gatilho) e as mensagens da pessoa entre o início e a entrega final.
- **Ligação com o BEP (parte A):** no degrau 3, o fluxo do BEP já divide e mostra o plano. Como em `pessoa-testa-o-que-vai-reusar`, o código marca a ocorrência como `conduzida` (`conduzido_em`), e ela fica fora do retrato, da regra de subida e do painel (arquitetura §6.1). Com um só behavior no nível 4, o retrato não decide a subida 3 → 4: ela vem só dos atos da pessoa no projeto (`niveis-e-formulario.md` §3.3; crítica C1). O "construir para outros" do nível 4 vem dos projetos do BEP, não deste behavior.

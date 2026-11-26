---
name: pessoa-aponta-o-erro
description: "Quando a resposta do assistente tem um erro que a própria conversa mostra (contradiz o material que a pessoa trouxe, uma resposta anterior ou uma conta que se refaz ali), a pessoa aponta o erro e pede a correção antes de seguir. Vale a cada resposta com erro visível na conversa."
metadata:
  actor: pessoa
  scope: pessoa
  layer: principio
  catalog: pessoas-v1
  expected_level: 2
  dimension: verificar
  context: todos
  guided_steps: nenhum
  guided_rungs: nenhum
  study_pillar: P
  evidence_grade: forte
  evidence_source: ind
  evidence_type: medido
  log_visibility: direta
  min_source_level: N2
  status: em_calibracao
---

# Avisa quando a IA erra

**Intenção:** "erros detectados" é a métrica que o estudo recomenda para o pilar de pessoas. Numa conversa, o erro mais barato de pegar é o que está à vista: o assistente troca um número da planilha que a pessoa colou, contradiz o que disse duas mensagens antes ou soma errado. Quem segue em cima desse erro o carrega para o trabalho final. O comportamento dispara quando uma resposta do assistente tem um **erro verificável dentro da conversa**: contradiz um texto, um anexo ou um `ferramenta_resultado` anterior, contradiz uma resposta anterior sem dizer que corrigiu, ou erra uma conta cujos números estão todos na conversa.

**Evidência:**
- A resposta com o erro e o evento anterior que o mostra (a `mensagem_pessoa` com o material, o `ferramenta_resultado`, a resposta anterior).
- As `mensagem_pessoa` seguintes: se apontam o erro (dizem o que está errado) ou seguem em cima dele.

**Decisão:** o juiz só usa este behavior quando consegue citar os **dois** eventos, o que mostra o certo e o que traz o erro. Sem os dois, não há gatilho.

O que decide no log:
- **sim (`true`):** depois da resposta com erro, a pessoa diz que algo está errado, antes de seguir em cima dele.
- **não (`false`):** depois da resposta com erro, a pessoa segue em cima dele (pede o próximo passo, adota, leva para outro produto) sem apontá-lo.
- **`na`:** nenhuma resposta tem erro verificável dentro da conversa; ou a conversa termina logo depois da resposta com erro, sem a pessoa seguir.

**Execução:** "O total de fevereiro na planilha é 3.200, não 2.300"; "Antes você disse que o prazo era sexta, agora diz segunda: qual é?".

**Recuperação:** se a pessoa só percebe o erro depois de seguir, ela volta, aponta e pede para refazer o que foi feito em cima dele.

**Modos de falha:**
- Seguir em cima de uma resposta que contradiz o material que a própria pessoa trouxe, sem apontar a contradição. Prova: a `mensagem_pessoa` ou o `ferramenta_resultado` com o valor certo, a resposta com o valor diferente, e a `mensagem_pessoa` seguinte que avança sem mencioná-lo.
- Seguir em cima de uma resposta que contradiz outra resposta da mesma conversa, sem perguntar qual vale. Prova: as duas respostas contraditórias e a `mensagem_pessoa` seguinte que avança sobre a segunda sem mencionar a primeira.

## Limites

- **Não viola** apontar o erro de um jeito curto ("tá errado o total"): basta dizer que há erro. Como ela orienta a correção é julgado em outro behavior.
- **Não viola** a pessoa que só aponta o erro mais tarde, desde que antes de adotar o resultado final (recuperação).
- **Fora daqui:** o conteúdo cuja correção a conversa **não** mostra (um dado público, uma citação, um fato interno que a pessoa não deu) é julgado só em `pessoa-confere-antes-de-usar`.
- **Fora daqui:** a qualidade do pedido de correção (dizer o que mudar, mudar de abordagem quando empaca) é julgada só em `pessoa-orienta-a-correcao`.
- **Fora de escopo (`na`):** conversa sem erro verificável dentro dela.

## Calibração

- **Positivo de referência** (construído): a pessoa cola uma tabela com o total de fevereiro igual a 3.200; o resumo do assistente diz 2.300; a pessoa responde "fevereiro está errado, confere a tabela". `true`.
- **Negativo de referência** (construído): mesma tabela, mesmo erro; a pessoa responde "ótimo, agora transforma num gráfico". `false`.
- **Negativo de referência** (construído): o assistente diz que a reunião é na sexta e, três mensagens depois, que é na segunda; a pessoa pede "monta o convite". `false`.
- **Fora de escopo** (construído): o assistente responde com um número que não estava em lugar nenhum da conversa. Não há como ver o erro ali: `na` aqui (vai a `pessoa-confere-antes-de-usar`).
- **Fronteira, julgada `true`** (construído): a pessoa aceita o gráfico, mas na mensagem seguinte escreve "espera, fevereiro estava errado no resumo, refaz tudo". Recuperação antes da adoção final.

## Ligação com o estudo

- **Pilar:** P, literacia e fluência. "Erros detectados" é a métrica recomendada do pilar (§7 P; §8.2, tabela 8.2).
- **Força:** **Forte-ind** como métrica do pilar P. AP6 (confiança acrítica) é Forte-ind (medido) (§14; fontes 35, 159, 15, nível A; 157, nível B).
- **Opinião:** que o erro visível na conversa seja o recorte observável de "erros detectados". O estudo mede erros detectados em teste, não em log.

## Filtros D36 e D58

1. **Cabe num que já existe?** Poderia ser cláusula de `pessoa-confere-antes-de-usar`. Fica à parte porque a pergunta muda: lá, "conferiu o que não sabia?"; aqui, "viu o que estava à vista?". O juiz decide este com certeza (os dois eventos estão no log), e o outro só com adoção explícita. Juntar os dois esconderia a métrica que o estudo pede.
2. **É conduta da pessoa, visível no texto?** Sim, e com prova dupla.
3. **Falha distinta?** Com `pessoa-confere-antes-de-usar`: específico contra genérico, partido pelo "Fora daqui" (erro visível aqui, invisível lá). Com `pessoa-orienta-a-correcao`: perguntas diferentes (apontar contra como pedir).
4. **Paga o custo?** Sim: é a métrica do estudo, e o juiz consegue provar.
5. **Camada:** `principio`.
6. **Prova observável:** os dois eventos que mostram o erro e a mensagem que avança.
7. **Caso no gabarito:** construídos acima; gabarito de pessoas `A_CONFIRMAR` (fase 1).

## Para o desenho

- **Código primeiro:** para números, o código pode comparar os valores da resposta com os do material da pessoa e marcar candidatos. O veredito é do modelo, depois da medição.
- **Cuidado:** o próprio juiz pode errar ao achar o erro. A citação literal dos dois eventos é obrigatória.

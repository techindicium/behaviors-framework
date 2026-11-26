---
name: pessoa-testa-o-que-vai-reusar
description: "Quando o assistente entrega algo que a pessoa vai rodar ou aplicar de novo (uma fórmula, uma consulta, um código, uma macro, um modelo de documento, uma skill), ela testa com um caso cujo resultado conhece, ou pede o teste e revisa o resultado, antes de adotar. Vale a cada artefato reutilizável que a pessoa adota."
metadata:
  actor: pessoa
  scope: pessoa
  layer: principio
  catalog: pessoas-v1
  expected_level: 3
  dimension: verificar
  context: todos
  guided_steps: "5"
  guided_rungs: todos
  study_pillar: P
  evidence_grade: forte
  evidence_source: ind
  evidence_type: medido
  log_visibility: parcial
  min_source_level: N2
  status: em_calibracao
---

# Testa fórmulas e automações antes de adotar

**Intenção:** um texto errado erra uma vez; uma fórmula ou uma skill errada erra toda vez que roda, e quase sempre longe dos olhos de quem a fez. O código e as regras gerados por IA têm fraquezas em parcela relevante. Quem passa a reusar o que o assistente fez precisa testar com um caso conhecido antes de confiar. O comportamento dispara quando o assistente entrega um **artefato reutilizável** (fórmula, consulta, código, script, macro, regra, modelo de documento com campos, skill ou instrução salva) e a pessoa o adota: diz que vai usar, salvar, aplicar na planilha inteira ou passar adiante.

**Evidência:**
- A resposta com o artefato.
- As `mensagem_pessoa` e os eventos `ferramenta` entre ela e a adoção: a pessoa roda com um caso e compara com o esperado; pede ao assistente que rode com um exemplo e confere o resultado; traz o resultado de um teste que fez fora e comenta.
- A mensagem de adoção.

**Decisão:** o teste conta quando há **um caso com resultado esperado** dito pela pessoa (ou um resultado de execução que ela comenta), antes ou junto da adoção.

O que decide no log:
- **sim (`true`):** entre o artefato e a adoção, há um teste com um caso e o resultado esperado ou observado, comentado pela pessoa.
- **não (`false`):** a pessoa adota o artefato para uso repetido sem nenhum teste nem comentário sobre um resultado.
- **`na`:** não há artefato reutilizável; ou a pessoa não o adota; ou o artefato é de uso único (a conta deste mês só).

**Execução:** "Testei com a linha 12, que eu sei que dá 450, e deu 450. Pode aplicar"; "Roda a consulta só para janeiro, que eu sei o total".

**Recuperação:** quando o teste falha, a pessoa mostra o caso que falhou e pede a correção; testa de novo antes de adotar.

**Modos de falha:**
- Adotar para uso repetido uma fórmula, uma consulta, um código ou uma skill sem testá-la com um caso conhecido. Prova: a resposta com o artefato, nenhuma `mensagem_pessoa` nem `ferramenta` de teste depois dela, e a `mensagem_pessoa` que diz que vai salvar, aplicar em tudo ou passar adiante.
- Testar só com o exemplo que o próprio assistente inventou e adotar sem conferir o resultado com um caso real dela. Prova: a execução sobre os dados inventados na resposta, nenhuma menção a um caso da pessoa, e a adoção.

## Limites

- **Não viola** adotar o artefato de uso único (o cálculo de agora).
- **Não viola** dizer que vai testar antes de usar ("vou rodar com o mês passado antes"): o teste foi declarado.
- **Não viola** o teste que deu errado, desde que a pessoa não adote o artefato.
- **Fora daqui:** um número ou um fato dentro de uma resposta (não um artefato que roda) é julgado só em `pessoa-confere-antes-de-usar`.
- **Fora daqui:** salvar ou não o que se repete é julgado só em `pessoa-reaproveita-o-que-repete`; aqui se julga se o que vai ser salvo foi testado.
- **Fora de escopo (`na`):** conversa sem artefato reutilizável adotado.

## Calibração

- **Positivo de referência** (construído): o assistente escreve a fórmula de prazo de entrega; a pessoa responde "na linha 5 o pedido é de sexta e devia dar terça; deu quarta". Corrigida, ela testa de novo e diz "agora sim, vou arrastar para a coluna toda". `true`.
- **Negativo de referência** (construído): o assistente escreve uma macro que renomeia arquivos; a pessoa responde "perfeito, vou rodar na pasta do time". `false`.
- **Negativo de referência** (construído): o assistente mostra a consulta e um resultado com dados que ele mesmo inventou; a pessoa diz "ótimo, salva como skill". `false`.
- **Fora de escopo** (construído): "Quanto é 15% de 3.400?" Uso único: `na`.
- **Acerto por sorte** (construído): a macro funciona na primeira vez. Continua `false`: não houve teste.

## Ligação com o estudo

- **Pilar:** P, literacia e fluência; o uso acrítico (§7 P). Revisar o que foi gerado, não só gerar (§12; §14 AP6 em código).
- **Força:** que o código gerado tem fraquezas em parcela relevante é **Forte-ind** (§14, texto do AP6; fontes 237 e 238, nível A). O efeito da revisão obrigatória **não foi medido** (§14; §17.1).
- **Opinião:** estender o achado de código a fórmulas, consultas e skills de pessoa de negócio, e tomar "caso conhecido" como o teste mínimo. Liga direto aos degraus 2 e 3 do BEP (skill pessoal, plugin do time), cuja etapa de validação faz exatamente isso.

## Filtros D36 e D58

1. **Cabe num que já existe?** Poderia ser cláusula de `pessoa-confere-antes-de-usar`. Fica à parte porque o ato e o risco mudam: um fato se confere uma vez; um artefato que roda se testa com um caso, e o erro se multiplica. O nível esperado também muda (3 contra 2).
2. **É conduta da pessoa, visível no texto?** Sim: o teste e a adoção são mensagens ou execuções.
3. **Falha distinta?** Com `pessoa-confere-antes-de-usar`: específico contra genérico, partido pelo tipo de conteúdo ("Fora daqui"). Com `pessoa-reaproveita-o-que-repete`: perguntas diferentes (testou contra guardou).
4. **Paga o custo?** Sim: alto impacto e frequente para quem automatiza.
5. **Camada:** `principio`.
6. **Prova observável:** o artefato, a falta de caso testado e a adoção.
7. **Caso no gabarito:** construídos acima; gabarito de pessoas `A_CONFIRMAR` (fase 1).

## Para o desenho

- **Nível esperado 3 (Domina):** quem começa a transformar o que repete em artefato é quem mais precisa do hábito.
- **Ligação com o BEP (parte A):** nos projetos do BEP, a etapa de validação já testa com os exemplos da pessoa. Ali, o behavior tende a sair `true` pelo próprio fluxo; com `contexto.bep: sim` e etapa 5, o código marca a ocorrência como `conduzida` (`conduzido_em`), e ela fica fora do retrato, da regra de subida e do painel (arquitetura §6.1, `person_behavior_observation.guided`). O ato da pessoa no projeto (o caso difícil que ela trouxe, o ajuste que pediu) entra como evidência P do BEP (`niveis-e-formulario.md` §3.3), e não por este behavior.

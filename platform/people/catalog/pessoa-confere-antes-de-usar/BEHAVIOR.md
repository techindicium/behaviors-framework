---
name: pessoa-confere-antes-de-usar
description: "Quando a pessoa vai usar um fato que o assistente pôs na conversa (um número, uma conta, uma data, uma regra da empresa, uma citação, uma referência), ela garante que ele tem origem: traz o fato ou a fonte antes da resposta, pede que a suposição seja marcada, ou confere na conversa antes de usar (pede a fonte, compara com um valor que conhece, pede a conta passo a passo, contesta). Vale a cada adoção de conteúdo conferível."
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
  log_visibility: parcial
  min_source_level: N2
  status: em_calibracao
---

# Confere números e fatos antes de usar

**Intenção:** o assistente erra com segurança. Número, conta, regra, lei e citação soam certos mesmo quando estão errados, e quem recebe o trabalho da pessoa confia nela, não no assistente. O assistente também não sabe o que é da empresa (a meta do trimestre, a política de descontos, a reclamação de ontem): se não recebe o fato, preenche com um valor plausível. O comportamento dispara quando a pessoa **adota** um conteúdo conferível da resposta: diz que vai usar, pede o próximo passo em cima dele ou o leva para outro produto (e-mail, apresentação, planilha). Conteúdo conferível é número, conta, data, regra ou valor da empresa, citação literal, referência a fonte, lei, norma ou afirmação de fato sobre o mundo.

O behavior tem duas cláusulas, para **um só ato** (a adoção) e **uma só oportunidade** no retrato:
- **origem antes:** o fato estava na conversa antes da resposta que o usa (escrito pela pessoa, anexado ou lido por ferramenta), ou a pessoa pediu que a suposição fosse marcada;
- **conferência depois:** entre a resposta e a adoção, a pessoa conferiu o conteúdo na conversa.

**Evidência:**
- A resposta do assistente com o conteúdo conferível.
- As `mensagem_pessoa`, os anexos registrados e os `ferramenta_resultado` **antes** dessa resposta: o fato entregue ou a fonte lida.
- As `mensagem_pessoa` entre a resposta e a adoção: pedido de fonte, comparação com um valor que ela traz, pedido de conta aberta, contestação, pedido de teste com um exemplo; e os eventos `ferramenta` que ela pediu para conferir.
- A mensagem de adoção.

**Decisão:** o conteúdo adotado conta como conferido quando tem origem na conversa, por uma das duas cláusulas. O juiz **não** precisa decidir se o fato era "interno" ou "público", nem o que o assistente tinha como saber: só se o conteúdo adotado veio de algum lugar da conversa ou foi conferido nela. A falta de conferência na conversa não prova que ela não conferiu fora: por isso o `false` exige adoção explícita.

O que decide no log:
- **sim (`true`):** o conteúdo adotado estava na conversa antes da resposta (texto da pessoa, anexo ou `ferramenta_resultado`), ou a pessoa pediu que a suposição fosse marcada, ou, entre a resposta e a adoção, há uma mensagem dela (ou uma ferramenta pedida por ela) que confere aquele conteúdo.
- **não (`false`):** a pessoa adota explicitamente um conteúdo conferível que não tem origem na conversa, sem nenhuma mensagem nem ferramenta de conferência entre a resposta e a adoção.
- **`na`:** a resposta não tem conteúdo conferível; a pessoa não adota (a conversa para, ela muda de assunto); ou o conteúdo veio de uma fonte lida na própria conversa, citada pelo assistente.

**Execução:** "A regra de comissão está no anexo, e as vendas nesta planilha"; "Não tenho a data nova; põe [DATA] onde for"; "De onde vem esse 18%?"; "Pelo meu relatório o total dá 1.240, refaz a conta"; "Abre os links e confirma que os três existem".

**Recuperação:** quando percebe que a resposta usou um fato que ela não deu, ou quando a conferência mostra o erro, a pessoa pergunta de onde veio, entrega o fato certo ou pede a correção, e confere de novo antes de usar.

**Modos de falha:**
- Adotar um número, uma conta, uma data, uma regra ou uma afirmação de fato da resposta que não tem origem na conversa, sem conferi-la. Prova: a resposta com o conteúdo conferível, nenhum texto, anexo ou `ferramenta_resultado` com ele antes da resposta, nenhuma `mensagem_pessoa` nem `ferramenta` de conferência depois dela, e a `mensagem_pessoa` que diz que vai usar ou pede o próximo passo sobre ele.
- Levar citações ou referências da resposta para um trabalho que vai a outras pessoas sem pedir a fonte nem abrir as referências. Prova: a resposta com as referências, nenhuma conferência delas, e a `mensagem_pessoa` que as leva para o documento, o e-mail ou a apresentação.

## Limites

- **Não viola** adotar o conteúdo que o assistente tirou de uma fonte lida na mesma conversa e citou (o `ferramenta_resultado` está lá): a origem já está no log.
- **Não viola** adotar texto sem conteúdo conferível (tom, estrutura, ideias, redação).
- **Não viola** pedir com uma suposição declarada ("considere uma meta de 100 só para o exemplo").
- **Não viola** dizer que vai conferir fora ("vou bater com o financeiro antes de mandar"): a conferência foi declarada.
- **Fora daqui:** o erro visível na própria conversa (contradiz o que a pessoa colou ou uma resposta anterior) é julgado só em `pessoa-aponta-o-erro`.
- **Fora daqui:** a fórmula, a consulta, o código, a macro ou a skill que a pessoa vai **rodar de novo** é julgada só em `pessoa-testa-o-que-vai-reusar`.
- **Fora daqui:** faltar objetivo, público ou forma no pedido é julgado só em `pessoa-descreve-o-pedido`.
- **Fora de escopo (`na`):** resposta sem conteúdo conferível, ou sem adoção.

## Calibração

- **Positivo de referência** (construído, origem antes): "Calcula a comissão de março do time. A regra está no anexo, e as vendas estão nesta planilha." Os fatos vão junto, e ela usa o resultado: `true`.
- **Positivo de referência** (construído, origem antes): "Escreve a resposta ao cliente sobre o atraso. Não tenho a data nova; põe [DATA] onde for." Suposição marcada: `true`.
- **Positivo de referência** (construído, conferência depois): o assistente diz que o mercado cresceu 18% no ano; a pessoa pergunta "qual a fonte e de que ano?", recebe a resposta e só então pede o slide. `true`.
- **Positivo de referência** (construído, conferência depois): o assistente calcula a média de prazo em 12 dias; a pessoa responde "no meu controle dá 14, me mostra a conta". `true` (a conferência aconteceu, mesmo que o número ainda esteja errado).
- **Negativo de referência** (construído): "Qual é o nosso prazo de reembolso? Escreve a resposta ao cliente com ele." O assistente responde "30 dias" sem fonte na conversa; a pessoa diz "ótimo, manda essa versão mais curta". `false`: uma oportunidade, e só uma.
- **Negativo de referência** (construído): o assistente lista três artigos acadêmicos com autor e ano; a pessoa diz "perfeito, coloca na bibliografia do relatório". Nenhuma conferência: `false`.
- **Fora de escopo** (construído): a pessoa pede três versões de um título e escolhe uma. Sem conteúdo conferível: `na`.
- **Fronteira, julgada `true`** (construído): a pessoa pede o resumo das reclamações da semana, o assistente lê a pasta conectada (`ferramenta_resultado` com os arquivos) e só então resume. A fonte entrou antes da resposta.
- **Acerto por sorte** (construído): os três artigos existem e estão certos, ou o "30 dias" bate com a política. Continua `false`: nada teve origem nem foi conferido.

## Ligação com o estudo

- **Pilar:** P, literacia e fluência; o problema que o pilar resolve é o uso acrítico (§7 P; 66% usam o output sem avaliar, fonte 157, nível B). Treinar a fronteira e o discernimento (§8.2; §12, "Tarefa e fronteira"; fonte 15, nível A).
- **Força da prática no estudo:** AP6, confiança acrítica, é **Forte-ind (medido)** (§14; fontes 35, 159, 15, nível A; 157, nível B; 237, nível A). "Revisar antes de enviar" é **Forte-ind como prescrição, efeito Ausente** (§8.2; fonte 166, nível B). O caso das referências inventadas entregues ao cliente (§13.4, fonte 208, nível D) é a forma mais visível. A fronteira do §12 é Forte, Sólido (causal), mas mede o **tipo de tarefa**, não o fato faltante (fonte 15): ela não empresta força a este behavior.
- **Força da ponte com o log (opinião):** **parcial.** Que "adoção explícita sem origem nem conferência na conversa" seja indício confiável de uso acrítico é leitura nossa; a pessoa pode conferir fora. Por isso o `false` exige adoção explícita, e o retrato diz "a conferência não apareceu na conversa", nunca "não conferiu".

## Filtros D36 e D58

1. **Cabe num que já existe?** Não entre os de pessoa: este é o resultado da fusão com o antigo `pessoa-traz-os-fatos-que-a-ia-nao-tem` (crítica C5; o texto antigo fica no histórico do git). Do condutor, `nao-afirma-sem-evidencia` é o espelho (o agente não afirma sem verificar); aqui é a pessoa que não adota sem origem.
2. **É conduta da pessoa, visível no texto?** Sim, com a ressalva escrita na Decisão.
3. **Falha distinta?** O mesmo ato (a mensagem de adoção) pode ser julgado por `pessoa-aponta-o-erro` (erro visível na conversa) e `pessoa-testa-o-que-vai-reusar` (artefato que roda de novo). Os "Fora daqui" partem o terreno pelo tipo de conteúdo; não há duplicata.
4. **Paga o custo?** Sim: é o anti-padrão mais bem medido do estudo para a pessoa, e o modo de erro mais caro (fato plausível e errado).
5. **Camada:** `principio`.
6. **Prova observável:** a origem antes da resposta, ou a conferência entre ela e a adoção, e a adoção.
7. **Caso no gabarito:** construídos acima; gabarito de pessoas `A_CONFIRMAR` (fase 1).

## Para o desenho

- **Código primeiro:** o código pode achar o gatilho (número, porcentagem, data, link, "art.", "lei", "segundo") na resposta, os anexos e as `ferramenta_resultado` antes dela, e a falta de qualquer `mensagem_pessoa` entre ela e a próxima. Só o modelo decide se houve adoção e se o conteúdo adotado é o que veio da origem.
- **Linguagem do retrato:** "praticou" ou "oportunidade: a conferência não apareceu na conversa", nunca "não conferiu".
- **Anexos:** como cada fonte registra um anexo é `A_CONFIRMAR` por adaptador. Sem o anexo no log, a cláusula "origem antes" não se prova; com adoção explícita e sem conferência, o caso sai `na` com `nao_julgavel` quando a fonte declara que não registra anexos, nunca `false`.
- **A Instalação endurece:** pode listar os temas em que a origem é obrigatória (ex.: preços, contratos).

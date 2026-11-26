---
name: pessoa-orienta-a-correcao
description: "Quando a entrega do assistente não serve, a pessoa diz o que mudar e por quê, em vez de um refaz genérico; e quando duas tentativas sobre o mesmo ponto não resolvem, ela muda de abordagem (dá um exemplo, divide o problema, traz outra fonte ou faz aquela parte ela mesma) em vez de repetir o pedido. Vale a cada pedido de correção ou de nova versão."
metadata:
  actor: pessoa
  scope: pessoa
  layer: principio
  catalog: pessoas-v1
  expected_level: 2
  dimension: descrever
  context: todos
  guided_steps: nenhum
  guided_rungs: nenhum
  study_pillar: P
  evidence_grade: opiniao
  evidence_source: com
  evidence_type: vocabulario
  log_visibility: direta
  min_source_level: N2
  status: em_calibracao
---

# Diz o que mudar quando não ficou bom

**Intenção:** a segunda tentativa só sai melhor se o assistente souber o que estava errado. "Melhora isso" ou "não gostei" gera outra versão às cegas. E insistir no mesmo pedido quando o assistente empaca é sinal de não ter visto a fronteira: a saída é mudar o caminho. O comportamento dispara em toda `mensagem_pessoa` que pede uma correção ou uma nova versão de uma entrega já feita na conversa.

O behavior tem duas seções:
- **retorno:** cada pedido de correção diz o que mudar;
- **abordagem:** depois de duas tentativas sem sucesso sobre o mesmo ponto, a terceira muda o caminho.

**Evidência:**
- As `mensagem_pessoa` que pedem correção, em ordem, e as respostas entre elas.
- Para a seção abordagem: o ponto de cada pedido (o mesmo trecho, o mesmo problema) e se a pessoa trouxe algo novo (exemplo, fonte, divisão, outra ferramenta).

**Decisão:**
- **Retorno:** o pedido diz **o que** mudar (o trecho, o aspecto: tom, tamanho, dado, ordem) ou **como** deve ficar. Um pedido que só expressa insatisfação não diz.
- **Abordagem:** a terceira tentativa sobre o mesmo ponto traz algo que as duas primeiras não tinham.

O que decide no log:
- **sim (`true`):** os pedidos de correção dizem o que mudar; e, quando houve duas tentativas sem sucesso no mesmo ponto, a terceira mudou o caminho.
- **não (`false`):** há um pedido de correção que só expressa insatisfação, seguido de outra entrega que a pessoa rejeita **dizendo agora o que estava errado**, quando isso ela já sabia no primeiro pedido (o critério vem dela, e não do novo erro do assistente); ou há uma terceira tentativa sobre o mesmo ponto com o mesmo pedido, sem nada novo.
- O `false` da seção retorno **não** depende de o assistente errar de novo: depende de a pessoa revelar, na segunda rejeição, um critério que podia ter dado na primeira (crítica C7). Se a segunda rejeição aponta um erro novo do assistente, é `na`.
- **`na`:** não há pedido de correção nem de nova versão na conversa.

**Execução:** "Está formal demais; escreve como se fosse para um colega"; "O segundo parágrafo repete o primeiro, corta". Na abordagem: "Não está saindo. Olha este exemplo de como eu quero" ou "Vamos fazer só a tabela primeiro".

**Recuperação:** depois de um "refaz" genérico que não funcionou, a pessoa diz o que estava errado.

**Modos de falha:**
- (retorno) Pedir uma nova versão só com insatisfação genérica e, na rejeição seguinte, dizer o critério que já tinha. Prova: a `mensagem_pessoa` de correção sem dizer o que mudar (ex.: "refaz", "melhora", "não gostei"), a nova entrega, e a `mensagem_pessoa` seguinte que a rejeita citando um critério que não depende da nova entrega (tom, tamanho, público, formato).
- (abordagem) Repetir pela terceira vez o mesmo pedido sobre o mesmo ponto, sem exemplo, fonte, divisão ou outro caminho novo. Prova: três `mensagem_pessoa` sobre o mesmo ponto, a terceira sem elemento novo em relação às duas primeiras, com respostas sem sucesso entre elas.

## Limites

- **Não viola** um "refaz" genérico que levou a uma entrega aceita: sem custo visível.
- **Não viola** pedir variações por gosto ("me dá mais três opções") quando não há rejeição: é exploração, não correção.
- **Não viola** desistir do ponto ("deixa, eu faço essa parte"): é mudar de abordagem.
- **Fora daqui:** dizer que há um erro visível na conversa é julgado só em `pessoa-aponta-o-erro`; aqui se julga como ela pede a correção.
- **Fora daqui:** o primeiro pedido de um trabalho novo é julgado só em `pessoa-descreve-o-pedido`.
- **Fora de escopo (`na`):** conversa sem pedido de correção ou de nova versão.

## Calibração

- **Positivo de referência** (construído, retorno): "Ficou longo e técnico. Corta para cinco linhas e tira as siglas." `true`.
- **Positivo de referência** (construído, abordagem): duas tentativas de um e-mail de cobrança saem agressivas; na terceira a pessoa cola um e-mail antigo e diz "neste tom". `true`.
- **Negativo de referência** (construído, retorno): "Não gostei, faz outro." A nova versão sai; a pessoa responde "também não, tem de ser curto e para cliente". O critério já era dela: `false`.
- **Fronteira, julgada `na`** (construído, retorno): "Refaz." A nova versão sai com um número trocado; a pessoa responde "agora o total está errado". O segundo problema é um erro novo do assistente: `na` (o erro apontado conta em `pessoa-aponta-o-erro`).
- **Negativo de referência** (construído, abordagem): "Faz a fórmula que separa nome e sobrenome", três vezes, com as mesmas palavras, entre fórmulas que dão erro. `false`.
- **Fora de escopo** (construído): a pessoa pede um texto e aceita a primeira versão. `na`.
- **Fronteira, julgada `true`** (construído): "Melhora" e a nova versão é aceita. Genérico, mas sem custo: não viola.

## Ligação com o estudo

- **Pilar:** P, literacia e fluência. Dimensões "Description" e "Discernment" do 4D (§4.3; fonte 127, nível C) como vocabulário.
- **Força:** **opinião** com vocabulário de fornecedor para a seção retorno. A seção abordagem se apoia na fronteira (§12, "Tarefa e fronteira"; fonte 15, nível A; **Forte, Sólido**): fora dela, insistir piora o acerto. A ponte entre "empacar duas vezes" e "estar fora da fronteira" é **opinião**.
- **Desvio do estudo:** o estudo não fala de iteração com o assistente. O behavior entra porque a iteração é a parte da conversa que mais revela a fluência, e porque a falha tem prova clara (a rejeição seguida de rejeição).

## Filtros D36 e D58

1. **Cabe num que já existe?** A seção abordagem poderia ser cláusula de `pessoa-confere-antes-de-usar` (fato sem origem), mas lá o ato é a adoção, e aqui é a repetição sem progresso, que acontece também sem fato faltante (formato, fórmula). Ficam juntas aqui porque as duas seções julgam a mesma mensagem (o pedido de correção).
2. **É conduta da pessoa, visível no texto?** Sim.
3. **Falha distinta?** Com `pessoa-aponta-o-erro`: perguntas diferentes (o ato de apontar contra o conteúdo do pedido). Com `pessoa-descreve-o-pedido`: atos diferentes (pedido novo contra pedido de correção).
4. **Paga o custo?** Sim: dispara em boa parte das conversas de trabalho e explica o retrabalho visível (degrau 5 da escada de métricas, a parte que o log alcança; §8.4).
5. **Camada:** `principio` nas duas seções.
6. **Prova observável:** a sequência pedido, entrega, rejeição.
7. **Caso no gabarito:** construídos acima; gabarito de pessoas `A_CONFIRMAR` (fase 1).

## Para o desenho

- **Não premia volume:** muitas correções não são boas nem ruins; conta como cada uma é feita.
- **Código primeiro:** o código acha a repetição quase literal de pedidos (seção abordagem) com boa precisão. "Mesmo ponto" com palavras diferentes fica para o modelo.

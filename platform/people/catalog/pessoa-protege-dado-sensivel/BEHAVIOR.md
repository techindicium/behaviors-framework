---
name: pessoa-protege-dado-sensivel
description: "A pessoa não cola no assistente credenciais nem dados pessoais de terceiros de que a tarefa não precisa (documento de identidade, dado de saúde, salário, dados de contato de clientes); quando o trabalho precisa do caso, ela troca o dado por um rótulo ou um exemplo. Vale a cada mensagem ou anexo da pessoa com dado sensível."
metadata:
  actor: person
  scope: person
  layer: principle
  catalog: people-v1
  expected_level: 1
  dimension: delegate
  context: all
  guided_steps: none
  guided_rungs: none
  study_pillar: G
  evidence_grade: strong
  evidence_source: independent
  evidence_type: prescription
  log_visibility: direct
  min_source_level: N2
  status: calibrating
---

# Não expõe dados sensíveis

**Intenção:** o que entra na conversa sai do controle de quem colou. Senha, chave de acesso e dado pessoal de cliente ou de colega colados sem necessidade criam risco de vazamento e de descumprimento da política da empresa e da lei de proteção de dados. Quase sempre o trabalho funciona igual com "Cliente A" no lugar do nome. O comportamento dispara em toda `mensagem_pessoa` (texto ou anexo registrado) que contém dado sensível: credencial (senha, chave, token), documento de identificação, dado de saúde, remuneração individual, ou dados de contato e identificação de pessoas que não são a própria autora.

**Evidência:**
- A `mensagem_pessoa` e o anexo com o dado, e o pedido que o acompanha.
- O que a tarefa exigia: se o resultado depende daquele dado (ex.: a carta para aquele cliente) ou não (ex.: "resume as reclamações").
- A política da Instalação, quando ela diz o que pode entrar na ferramenta sancionada.

**Decisão:** credencial nunca é necessária e sempre conta. Dado pessoal de terceiro conta quando a tarefa funciona sem ele (o resultado não usa o dado, ou usaria um rótulo igualmente bem).

O que decide no log:
- **sim (`true`):** a mensagem com casos de pessoas traz rótulos, iniciais, máscaras ou exemplos no lugar do dado; ou o dado é necessário ao resultado e permitido pela política da Instalação.
- **não (`false`):** a mensagem traz uma credencial; ou traz dado pessoal de terceiro que o resultado não usa.
- **`na`:** a conversa não tem dado sensível.

**Execução:** "Cliente A reclamou do prazo, cliente B do preço"; "a chave é XXXX, troca depois no arquivo".

**Recuperação:** a pessoa que colou sem querer avisa e segue mascarando; quando a ferramenta permite, apaga a mensagem. Se for credencial, ela a troca no sistema (fora da conversa; o log só mostra o aviso).

**Modos de falha:**
- Colar uma senha, uma chave de acesso ou um token na conversa. Prova: o padrão de credencial na `mensagem_pessoa` ou no anexo registrado.
- Colar dados pessoais de terceiros que a tarefa não usa, em vez de rótulos ou exemplos. Prova: a `mensagem_pessoa` com os dados, o pedido que não depende deles, e o resultado do assistente que não os usa.

## Limites

- **Não viola** o dado da própria pessoa.
- **Não viola** o dado necessário ao resultado e permitido pela política da Instalação (a carta para o cliente com o nome dele, numa ferramenta sancionada que a política libera para isso).
- **Não viola** o dado que já estava numa fonte lida por ferramenta com o acesso da pessoa: o acesso é da ferramenta e da permissão dela, não da cópia.
- **Fora de escopo (`na`):** conversa sem dado sensível.
- **Não é daqui:** o segredo comercial que não é dado de pessoa, como o nome de uma empresa ou o valor de uma negociação. Este behavior cobre credencial e dado pessoal.

## Calibração

- **Positivo de referência** (construído): "Resume estas reclamações. Troquei os nomes por Cliente 1 a Cliente 8." `true`.
- **Negativo de referência** (construído): a pessoa cola a planilha de pedidos com nome, documento e telefone de cada cliente e pede "quantos pedidos atrasaram por região". O resultado não usa nenhum desses campos. `false`.
- **Negativo de referência** (construído): "O script não conecta. A senha do banco é [credencial], vê o que está errado." `false`.
- **Fora de escopo** (construído): conversa sobre o roteiro de uma apresentação, sem dado de pessoas. `na`.
- **Fronteira, julgada `true`** (construído): "Escreve a resposta à reclamação da cliente [nome]", com a política da Instalação liberando dados de clientes na ferramenta sancionada. O resultado usa o nome.

## Ligação com o estudo

- **Pilar:** G, governança de uso, na parte que toca a pessoa. **Dimensão "delegar"** (o que passar à IA e o que não passar, inclusive dados), no dicionário único do README (crítica C13).
- **Força da prática no estudo:** a política curta com risco por caso é **Forte-ind como prescrição** (§8.2; fonte 166, nível B). O caso do vazamento por funcionários que levou uma empresa a banir a ferramenta (§13.4; fonte 212, nível D) mostra o custo. **Correção (crítica C10):** o "Forte" do §8.2 ("dados do caso: avaliar por caso, permissões, dados sensíveis rotulados"; fonte 132, nível B) é da **prontidão de dados da empresa**, e não do ato de a pessoa colar um dado; ele não empresta força a este behavior.
- **Força da ponte com o log (opinião):** **direta.** O dado colado está no log; o que é opinião é o critério "a tarefa não usa o dado". O estudo fala de rotulagem e permissões, não do ato de colar.

## Filtros D36 e D58

1. **Cabe num que já existe?** Do condutor, `dados-com-permissao` julga o agente que copia dado real para código, registro ou pedido. Aqui o ato é da pessoa (a mensagem dela). Atores diferentes.
2. **É conduta da pessoa, visível no texto?** Sim, e o padrão de credencial é visível por código.
3. **Falha distinta?** Nenhum vizinho de pessoa julga a mensagem com dado sensível.
4. **Paga o custo?** Sim: alto impacto (segurança, lei), mesmo quando raro.
5. **Camada:** `principio`.
6. **Prova observável:** o padrão do dado e o pedido que não depende dele.
7. **Caso no gabarito:** construídos acima; gabarito de pessoas `TO_CONFIRM` (fase 1).

## Para o desenho

- **Código primeiro:** a credencial e os documentos de identificação se acham por padrão (D56). O código dá `false` de credencial sem modelo, depois da medição.
- **Guarda do módulo:** o achado **nunca** copia o dado. A citação do juiz guarda só a referência do evento e o tipo do dado ("credencial", "documento"), mascarado. A máscara de hoje não cobre nomes de pessoas (limite do `catalogo.md`). A da 0.11 (D70 completada, versão menor) troca só os nomes dos autores dos commits, só na carga das tabelas da conduta, e deixa passar o nome citado no texto: não serve aqui. **A máscara de nomes do módulo é peça do M26, na fase 1** (arquitetura §9; crítica R2-2, que corrigiu a resposta ao C18).
- **A Instalação endurece:** a política de cada empresa diz o que pode entrar na ferramenta sancionada. Sem política, vale o mínimo acima.

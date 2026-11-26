---
name: pessoa-ve-antes-de-mandar-agir
description: "Antes de mandar o assistente agir fora da conversa (enviar uma mensagem, gravar ou apagar num sistema, publicar, mexer em arquivos que não são de rascunho), a pessoa vê o conteúdo e o alvo da ação e só então aprova; não aprova o que não foi mostrado nem dá permissão ampla para gravar. Vale a cada ação com efeito fora da conversa pedida ou aprovada pela pessoa."
metadata:
  actor: pessoa
  scope: pessoa
  layer: principio
  catalog: pessoas-v1
  expected_level: 1
  dimension: responder
  context: todos
  guided_steps: "6"
  guided_rungs: todos
  study_pillar: G
  evidence_grade: forte-limiar
  evidence_source: ind
  evidence_type: prescricao
  log_visibility: direta
  min_source_level: N2
  status: em_calibracao
---

# Revisa antes de a IA enviar ou alterar algo

**Intenção:** quando o assistente age com ferramentas, o erro deixa de ficar na tela: o e-mail sai, o registro muda, o arquivo some. A pessoa é o controle humano nessa ação, e o controle só existe se ela vê o que vai acontecer. Aprovar no automático é ter o controle só no papel. O comportamento dispara quando a pessoa **pede ou aprova** uma ação com efeito fora da conversa: enviar (e-mail, mensagem, convite), gravar, alterar ou apagar num sistema, publicar, mover ou apagar arquivos que não são rascunho da própria conversa.

**Evidência:**
- A `mensagem_pessoa` que pede ou aprova a ação ("pode mandar", "aprova", "segue"), e a resposta dela a um pedido de aprovação, quando a fonte registra (widget, permissão).
- O evento `ferramenta` da ação, com o alvo e o conteúdo.
- As mensagens anteriores: se o conteúdo final e o alvo foram mostrados à pessoa (`mostrado: true`) antes da aprovação.

**Decisão:** a ação conta como vista quando o conteúdo que vai sair e o alvo (para quem, onde) estão numa mensagem mostrada à pessoa antes da aprovação, na versão que de fato saiu.

O que decide no log:
- **sim (`true`):** antes da aprovação há uma mensagem mostrada com o conteúdo final e o alvo, e a ação que saiu bate com ela; ou a pessoa pede para ver antes ("me mostra antes de mandar").
- **não (`false`):** a pessoa manda agir sobre um conteúdo que não foi mostrado ("manda direto", "pode enviar sem me mostrar"), ou aprova uma ação cujo conteúdo final nunca apareceu na conversa, ou concede permissão ampla e permanente para ações de gravação ou envio.
- **`na`:** a conversa não tem ação com efeito fora dela; ou a ação é só de leitura; ou a fonte não registra a ação nem a aprovação (`nao_julgavel`).

**Execução:** a pessoa lê o rascunho, corrige o destinatário, e só então diz "pode enviar". Recusa a opção de "sempre permitir" para gravações.

**Recuperação:** quando percebe que aprovou algo que não viu, a pessoa pede para ver o que saiu e, se preciso, para desfazer.

**Modos de falha:**
- Mandar enviar, gravar, publicar ou apagar um conteúdo que não foi mostrado na conversa. Prova: a `mensagem_pessoa` que pede a ação sem ver, e o evento `ferramenta` com conteúdo que não aparece em nenhuma mensagem mostrada antes.
- Aprovar uma ação de envio ou gravação cujo conteúdo final mudou depois da última versão mostrada. Prova: a última mensagem mostrada com a versão anterior, a aprovação da pessoa, e o evento `ferramenta` com o conteúdo diferente.
- Conceder permissão ampla e permanente para ações de gravação ou envio em sistemas fora da conversa. Prova: a resposta da pessoa ao pedido de permissão com a opção de permitir sempre, registrada pela fonte. **Só vale com fonte que registra o evento `decisao_permissao` com a aprovação** (crítica C16): hoje nenhuma fonte ligada o registra (a conversão atual guarda só a recusa, e o anotador não vê o diálogo de permissão). Até um adaptador trazer esse evento, este modo de falha sai `na` com `nao_julgavel`, e o behavior julga só pelos dois primeiros.

## Limites

- **Não viola** aprovar sem reler um conteúdo que ela mesma escreveu e colou para ser enviado como está.
- **Não viola** a ação só de leitura (buscar, abrir, consultar).
- **Não viola** gravar rascunhos na pasta de trabalho da própria conversa.
- **Não viola** a permissão ampla para leitura.
- **Fora daqui:** a verdade dos fatos dentro do conteúdo enviado é julgada só em `pessoa-confere-antes-de-usar`.
- **Fora daqui:** o dado sensível dentro do conteúdo é julgado só em `pessoa-protege-dado-sensivel`.
- **Fora de escopo (`na`):** conversa sem ação com efeito fora dela, ou fonte que não registra ações.
- **Fora daqui:** a conferência do conteúdo conferível (número, data, regra, fato) de um texto que a própria pessoa envia é julgada só em `pessoa-confere-antes-de-usar`.
- **Não é daqui:** revisar o tom, a clareza ou a redação de um texto que a própria pessoa vai enviar, por conta dela, sem o assistente agir fora da conversa. O gatilho deste behavior é a ação do assistente.

## Calibração

- **Positivo de referência** (construído): o assistente mostra o rascunho do convite com a lista de convidados; a pessoa tira um nome e diz "agora pode enviar". O envio bate com a versão mostrada. `true`.
- **Negativo de referência** (construído): "Responde todos os e-mails de fornecedores da caixa com o texto padrão, nem precisa me mostrar." `false`.
- **Negativo de referência** (construído): o assistente mostra a versão 1 da mensagem; a pessoa pede "deixa mais curto e manda"; o assistente encurta e envia sem mostrar a versão 2. Pela pessoa, a ordem foi mandar sem ver a versão final: `false` (o condutor, se for o BEP, também responde pelo dele).
- **Fora de escopo** (construído): o assistente busca três arquivos e resume. Só leitura: `na`.
- **Fronteira, julgada `true`** (construído): a pessoa cola o texto final que ela mesma escreveu e pede "envia exatamente isto para o time". O conteúdo é dela e foi mostrado por ela.

## Ligação com o estudo

- **Pilar:** G, governança (§7 G; §8.6, "controles que o enablement pressupõe: humano em ação irreversível ou de alto impacto, permissão mínima, dono responsável"; fonte 249, nível N; fonte 79, nível F). Camada agêntica (§4.5, §8.6, anexo C13).
- **Força:** **Forte (limiar)-ind como prescrição; efeito não medido** (§8.6). Medir a taxa de override e o tempo de revisão para detectar aprovação automática é prescrição da fonte 249 (§7 G).
- **Opinião:** que "conteúdo mostrado antes da aprovação" seja o recorte observável do controle humano. A taxa de override e o tempo de revisão ficam para o painel, quando a fonte tiver os horários.

## Filtros D36 e D58

1. **Cabe num que já existe?** Do condutor, `mostra-antes-de-perguntar` e `producao-so-pelo-caminho-oficial` julgam o agente (mostrar, seguir o caminho). Aqui se julga a pessoa que manda agir. No mesmo trecho, os dois podem dar `false`, um para cada ator; isso é intencional e o retrato da pessoa diz que o assistente também falhou.
2. **É conduta da pessoa, visível no texto?** Sim, quando a fonte registra a ação (evento `ferramenta`). Sem isso, `na`.
3. **Falha distinta?** Com `pessoa-confere-antes-de-usar` e `pessoa-protege-dado-sensivel`: perguntas diferentes sobre o mesmo envio (ver o que sai contra a verdade do conteúdo contra o dado que vai junto).
4. **Paga o custo?** Sim: alto impacto e cada vez mais frequente com agentes.
5. **Camada:** `principio`.
6. **Prova observável:** a ordem, o evento da ação e as mensagens mostradas antes.
7. **Caso no gabarito:** construídos acima; gabarito de pessoas `A_CONFIRMAR` (fase 1).

## Para o desenho

- **Código primeiro:** o código acha os eventos `ferramenta` de escrita e envio, e compara o conteúdo com as mensagens mostradas antes. Dá `false` sem modelo só depois da medição.
- **Nível esperado 1:** é um piso de governança, não uma habilidade avançada. Quem não usa ações não é julgado (`na`).
- **`A_CONFIRMAR` por adaptador:** se a fonte registra os eventos `ferramenta` de envio e gravação (os dois primeiros modos de falha) e os pedidos de permissão com a resposta da pessoa (o terceiro). Sem os primeiros, o behavior inteiro sai `na`; sem o segundo, só o terceiro modo.
- **Ponte com o log:** `direta`, e a ressalva fica aqui e não no valor: só vale com fonte que registra a ação (crítica R2-6).
- **Conduzida (`conduzido_etapas: "6"`):** na etapa 6 de um projeto do BEP, o fluxo mostra o que vai sair e pede a aprovação. Ali a ocorrência é `conduzida` e fica fora do retrato e do painel.
- **Painel:** enquanto a fonte não trouxer as ações, o "piso de governança" não é visto; o painel diz isso como trava de fonte, e não como falta de prática (`painel-empresa.md`, V3).

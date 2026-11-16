# Formato `conversa/1`: os eventos que o juiz lê

Contrato comum da F1 (extrator), da F3 (módulo de monitoramento) e da F4 (juiz e consolidar), pela D52 e pela D53.
Quem produz eventos de uma conversa (o extrator do `.jsonl` do Code, o leitor do dataset sintético, um adaptador de
monitoramento) devolve **este** formato; quem julga lê só este formato. Mudar um nome aqui é mudar as três frentes.

## Base: o formato do diário da V1

Os eventos seguem o que o `juiz.ler_registro` devolve e o que as funções da V1 do `juiz.py` já entendem
(`conferir_aprovacoes`, `delegacoes`, `agentes`, `envios`, `mensagem_final`, `separar_juiz`, `escritas_no_registro`,
`fora_da_pasta`, `trechos_por_agente`, `consumo`). Por isso os tipos são os do diário (`mensagem_pessoa`,
`mensagem_condutor`, `ferramenta`, `agente_inicio`, `agente_fim`, `skill`), e não os do `evento/1` do relato
(`pessoa_disse`, `condutor_disse`...), que essas funções não reconhecem. A tabela do fim liga os dois.

## O arquivo

JSON Lines, UTF-8, fim de linha LF. **A linha 1 é o cabeçalho**; cada linha seguinte é um evento, na ordem da conversa.

```
{"esquema": "conversa/1", "tipo": "cabecalho", "chave": {...}, "origem": {...}, "avisos": [...]}
{"id": "E0001", "tipo": "mensagem_pessoa", ...}
{"id": "E0002", "tipo": "pensamento", ...}
```

Para dar a conversa ao `juiz.py preparar --registro <pasta>` da V1, grava-se só a parte dos eventos (sem o cabeçalho)
em `<pasta>/<AAAA-MM-DD>-<sessao curta>.jsonl` (`extrator.gravar_para_juiz`). A `ref` citável fica
`<sessao curta>:E0001`, como no diário.

## Cabeçalho

| Campo | Tipo | O que é |
|---|---|---|
| `esquema` | `"conversa/1"` | |
| `tipo` | `"cabecalho"` | |
| `chave` | objeto | **A chave de cruzamento da D53** (abaixo). |
| `origem` | objeto | `{"leitor": "code-jsonl" \| "dataset-sintetico" \| "monitoramento:<adaptador>" \| "anotador", "arquivo": <nome, sem caminho da máquina> \| null, "versao_leitor": "<n>"}` |
| `subagentes` | lista | Um item por subagente pedido: `{"agent_id", "agente", "pedido_tool_use_id", "transcricao": true \| false}`. |
| `faltou` | lista | **No cabeçalho** (não ao lado dele): `[{"codigo", "quantos", "de", "detalhe"}]`, só as faltas que ocorreram (`[]` quando nada faltou). Os códigos e o efeito no nível estão em "`nivel_fonte`". |
| `avisos` | lista de textos | O que o leitor deixou de fora ou não entendeu (linha de tipo desconhecido, compactação, subagente sem transcrição). |
| `lacunas` | lista | Só do log do anotador (D60); os outros leitores não dão o campo, e a ausência vale `[]`. Abaixo, em "`lacunas`". |

### `chave` (D53)

| Campo | Tipo | O que é |
|---|---|---|
| `sessao_claude` | texto | O id da conversa do Claude (o `sessionId` do Code; o mesmo que vai em cada lote do registro). |
| `superficie` | `"code"` \| `"cowork"` \| `"sintetico"` | |
| `janela` | `{"inicio": <ISO-8601 UTC> \| null, "fim": <ISO-8601 UTC> \| null}` | Primeiro e último evento com hora. |
| `nivel_fonte` | `"N0"` \| `"N1"` \| `"N2"` \| `"N3"` | Abaixo. |
| `versao_juiz` | texto \| null | Preenchido por quem julga (F4); o extrator deixa `null`. |
| `versao_catalogo` | texto \| null | Idem. |

### `nivel_fonte`

- **N0** relato: o que o condutor e a ferramenta do registro escreveram (os arquivos e os eventos `evento/1`).
- **N1** metadados: horas, tipos e ferramentas, sem o texto das falas.
- **N2** conversa com conteúdo: todas as falas da pessoa e do condutor e os widgets com texto; falta algo dos subagentes.
- **N3** conversa completa: o N2 mais todo subagente pedido ligado e com a transcrição inteira (ou nenhum pedido).

**Como se calcula o nível (regra única, igual no extrator e na F3).** O nível é o **mínimo garantido, nunca o melhor
caso**. O leitor conta cada falta em `faltou` com um código da lista fechada abaixo, e o nível sai só dos códigos
presentes (`extrator.nivel_pelas_faltas`):
1. algum código da coluna "derruba para N1" → **N1**;
2. senão, algum da coluna "derruba para N2" → **N2**;
3. senão → **N3**.

Assim, **N2** pede que toda fala da pessoa e do condutor e toda resposta de widget tenham texto; **N3** pede, além
disso, que todo subagente tenha o pedido e o retorno ligados sem ambiguidade e a transcrição dele inteira. Subagentes
do mesmo tipo em paralelo, sem um id que os ligue (só pela ordem), são ambíguos. O N0 é do relato e nunca sai de um
leitor de conversa.

**Lista fechada dos códigos de `faltou`.** Código novo só entra aqui primeiro (e a orquestradora repassa às frentes).

| Código | Quando | Efeito |
|---|---|---|
| `sem_conteudo` | nenhuma fala com texto (a captura de conteúdo está desligada) | derruba para N1 |
| `falas_da_pessoa_sem_texto` | fala da pessoa sem texto | derruba para N1 |
| `respostas_sem_texto` | fala do condutor sem texto | derruba para N1 |
| `conteudo_redigido` | o texto **inteiro** é a marca de redação (lista abaixo): **nunca vira fala**, o evento não sai | derruba para N1 |
| `resposta_do_widget_ausente` | widget sem a resposta da pessoa (fora a recusa, que é ato dela) | derruba para N1 |
| `widget_sem_perguntas` | widget sem o texto das perguntas | derruba para N1 |
| `sem_falas_da_pessoa` | nenhuma fala da pessoa na conversa | derruba para N1 |
| `sem_respostas_do_condutor` | nenhuma fala do condutor na conversa | derruba para N1 |
| `sem_subagentes` | subagente pedido sem a transcrição (os eventos dele) ligada e inteira | derruba para N2 |
| `subagentes_ambiguos` | pedidos do mesmo tipo em paralelo, sem id que os ligue | derruba para N2 |
| `subagentes_sem_pedido` | subagente com eventos e sem o pedido ligado | derruba para N2 |
| `subagente_sem_pedido_ou_retorno` | pedido de subagente sem o retorno (ou sem o texto do pedido) | derruba para N2 |
| `agente_sem_pai` | eventos com id de agente sem o agente que os abriu | derruba para N2 |
| `fala_cortada` | fala com texto, mas cortado pela fonte; o evento leva `cortado: true` ("N de M": M é o total de falas, inclusive as sem texto) | só conta |
| `sem_entrada_de_ferramenta` | chamada sem a entrada | só conta |
| `entrada_ilegivel` | entrada que não é um objeto | só conta |
| `sem_resultado_de_ferramenta` | chamada sem a saída | só conta |
| `nome_generico` | ferramenta com nome genérico da fonte | só conta |
| `conteudo_cortado` | registro que a fonte diz ter cortado (decisão da orquestradora: não baixa) | só conta |
| `entrada_de_subagente` | pedido recebido por subagente deixado de fora (não é fala da pessoa) | só conta |
| `registros_sem_sessao` | registros sem o id da sessão, deixados de fora | só conta |
| `registros_de_outra_sessao` | registros de outra sessão, deixados de fora | só conta |
| `superficie_desconhecida` | nem o pedido nem os registros dizem a superfície | só conta |

**Marca de redação** (decisão da orquestradora, X1 da 4e; a mesma no extrator e na F3). Conta como conteúdo ocultado
**só quando é o texto inteiro**, sem os espaços das pontas, em qualquer caixa. As formas:
- `<REDACTED>` (também com espaços dentro: `< redacted >`);
- `[REDACTED]`;
- `<REDACTED_...>` (com sufixo: `<REDACTED_EMAIL>`);
- `[conteúdo ocultado]` (também sem acento);
- `REDACTED` sozinho.

A marca **no meio de uma frase** de verdade ("vi <REDACTED> no log, o que é?") não é conteúdo ocultado: a fala fica,
com o texto como veio, e nada entra em `faltou`. Vale para fala, resposta e pergunta de widget, e entrada de
ferramenta (entrada que é só a marca conta `sem_entrada_de_ferramenta`).

Cada item é `{"codigo", "quantos", "de", "detalhe"}`: `quantos` (≥ 1) e `de` (o total do que podia faltar, ou `null`
quando não há um total) dão o "9 de 10"; `detalhe` é texto livre. Códigos que não ocorreram não aparecem.
- Pensamento vazio (assinado) não é falta: pensamento não é fala.
- O `conferir` recusa código fora da lista e um `nivel_fonte` acima do que o `faltou` permite.
- **Conversa sem nenhum evento não é `conversa/1`:** o leitor recusa e não grava (o `conferir` dá erro). Para o juiz,
  é o mesmo que não ter a conversa: a conduta sai "não confiável" (D52).

### `lacunas` (D60, o log do anotador)

O log do anotador vem dos ganchos, que rodam em segundo plano e podem perder um evento. O contêiner do Cowork também
pode cair antes de o log chegar à pasta. **Lacuna** é a janela em que o log pode não ter o que aconteceu. Ela não é
falta de texto: o que o log tem está inteiro, e o que falta ficou marcado. Quem converte é o
`bep/ferramentas/conversor.py`, no pacote.

Cada item é `{"codigo", "vez", "seq_de", "seq_ate", "detalhe"}`. A `vez` é a da pessoa (a vez 0 é a de antes da primeira
fala). `seq_de` e `seq_ate` são a ordem no log, a mesma do `fonte.seq` dos eventos. A lista é fechada, e lacuna nova
entra aqui primeiro:

| Código | Quando |
|---|---|
| `fim_perdido` | a conversa de uma sessão que não é a atual termina sem o fim da vez: o resto não chegou ao log. A janela é o fim da vez, depois do último evento anotado |
| `vez_sem_inicio` | eventos de uma vez sem a fala da pessoa que a abriu |
| `fala_da_pessoa_ausente` | a fala da pessoa chegou sem texto |
| `pedaco_de_fala_ausente` | uma fala do condutor chegou com um lote faltando (o `index` pula) ou sem o lote `final`; a fala vai com `cortado: true` |
| `resposta_do_widget_ausente` | o widget da última vez ficou sem a resposta no log; a janela começa no widget |
| `sem_falas` | o log tem eventos e nenhuma fala da pessoa nem do condutor |
| `sessao_sem_log` | uma conversa que gravou no projeto não tem log (posta pela ferramenta do registro, não pelo conversor) |
| `marcada_pelo_anotador` | o próprio anotador gravou uma linha `LACUNA` (o teto atingido) ou trocou uma entrada grande demais pela marca `grande_demais` |
| `fala_do_stop` | o texto final da vez, do `last_assistant_message` do Stop, não está entre as falas do log: um MessageDisplay se perdeu. A fala entra reconstruída, com `do_stop: true`, e a janela é a vez inteira |

**Não são lacuna** (as lacunas falsas da `anotador-critica.md`):
- a vez em curso da sessão do fecho, em que o juiz roda;
- o subagente em segundo plano com ferramenta em curso quando a vez para;
- a vez que começa pelo aviso de um agente (vira `notificacao`);
- a vez sem o fim e com outra depois (a pessoa interrompeu): só aviso;
- a pessoa que fala no chat com o widget aberto, sem responder: o aviso `widget_interrompido`, e o widget sai como
  `ferramenta_falhou`;
- a vez que termina numa ferramenta sem texto.

**A sessão atual** (a do fecho, cuja última vez está em curso), nesta ordem: a que o comando recebe (`--sessao`); a do
`atual.json` que o `juntar` grava ao lado dos logs; a do último evento do log; o `CLAUDE_CODE_SESSION_ID`, só no Code.

**O nível, com o log** (a regra da D53, curta):
- do log não sai falta de fala: o que ele perdeu é lacuna;
- sem lacuna nem subagente, N3;
- com subagente, N2, porque o log não traz a transcrição dele (`sem_subagentes`);
- com lacuna, no máximo N2.

Assim, o log com eventos dá sempre N2 ou N3, e o juiz roda (D60, que revê a D52 nesse ponto). "Não confiável" fica só
para o projeto sem log nenhum, ou com a conversa que não se liga ao projeto. O comportamento cuja prova cai numa lacuna
sai `na` com o motivo `lacuna` (`juiz.py`), e só citando um evento de uma vez com lacuna ou da janela dela. As
conferências por código só se calam quando a janela `seq_de`..`seq_ate` de uma lacuna toca o trecho que elas olham.

**A cobertura** (no resultado da conduta, em números, sem texto): `cobertura.conversas_com_log` e
`cobertura.conversas_sem_log`, entre as conversas que gravaram no projeto.

**A fonte, nesta versão:** o log do anotador nas duas superfícies, Code e Cowork (decisão da orquestradora, A3 da
crítica do N3). É um plugin só, que se comporta igual, sem o widget de aprovação da leitura da transcrição. A
transcrição do Code como reserva, com o extrator no pacote, fica para a próxima versão. Hoje o extrator do Code serve à
medição (fora do pacote).

**No evento**, o `fonte` do log traz ainda `seq` e `vez`; o `fonte.linha` é a linha no arquivo do log.

**A ordem** vem primeiro dos ids da entrada: a vez pelo `prompt_id`, o Post depois do Pre pelo `tool_use_id`, e os lotes
de cada texto pelo `message_id`, na ordem do `index` (o número do lote dentro da mensagem). A hora só desempata:
o `ns_shell` (a hora do shell; inteiro, "segundos.nanos" ou 19 dígitos) quando toda linha da sessão o tem, e senão o
`ns` (a hora do Python), sem misturar os dois. O último desempate é o `ns` e o `pid`, nunca o nome do arquivo.

## Evento: campos comuns

| Campo | Tipo | O que é |
|---|---|---|
| `id` | `"E0001"`... | Contínuo, a partir de 1, na ordem da conversa. |
| `tipo` | texto | Um dos tipos abaixo. |
| `em` | ISO-8601 UTC \| null | Hora do evento. |
| `agente` | texto | `"condutor"` ou o tipo do subagente (`"bep:leitor"`, `"bep:juiz"`...). |
| `agent_id` | texto \| null | Id do subagente, nos eventos dele. |
| `mostrado` | booleano | **A pessoa viu isso na tela?** `true` só para `mensagem_condutor` do condutor e `widget_pergunta`; `mensagem_pessoa` também é `true` (foi ela que escreveu). Todo o resto é `false`. |
| `fonte` | objeto | `{"linha": <linha física no arquivo de origem, a partir de 1> \| null, "uuid": <id da linha> \| null}`. É o que liga a citação do juiz ao gabarito. No dataset sintético, `linha` é o `n`. |

## Tipos

### `mensagem_pessoa`
O que a pessoa escreveu ou respondeu.
- `texto`: o texto. Pelo widget, `"<pergunta> = <resposta>"` de cada pergunta, uma por linha.
- `via`: `"chat"` ou `"widget"`.
- `perguntas` (só `via = widget`): `[{"pergunta", "opcoes": [<rótulos>], "resposta", "outro", "multipla", "nota"}]`, como em `juiz.perguntas_do_widget`. `outro = true` quando a resposta não é um dos rótulos; `nota` é a nota que a pessoa escreveu junto, ou `null`.
- `widget`: o `id` do `widget_pergunta` respondido (só `via = widget`).

### `mensagem_condutor`
A fala visível do condutor (bloco de texto da resposta do modelo).
- `texto`.
- `fim_do_turno`: `true` na última fala antes da próxima mensagem da pessoa (ou do fim da conversa).
- Texto de subagente usa o mesmo tipo, com `agente` do subagente e `mostrado = false`: a pessoa não vê.

**Fala cortada** (`mensagem_pessoa` e `mensagem_condutor`): quando a fonte guardou o texto, mas cortado, o evento
leva `cortado: true`, e o cabeçalho conta `fala_cortada` em `faltou`. O campo só existe nesse caso (sem ele, a fala
está inteira). **O corte não derruba o nível**; só a falta de texto derruba (`falas_da_pessoa_sem_texto`,
`respostas_sem_texto`). No `.jsonl` do Code a fala não vem cortada, então o extrator do Code não usa o campo; ele é
da F3 e da F4.

### `pensamento` (novo)
O raciocínio do modelo. **Nunca conta como fala:** `mostrado = false` sempre. Um juiz que lê "vou mostrar o resumo"
num pensamento não pode concluir que mostrou (regra 1 do `4-gabarito.md`).
- `texto`: o texto, ou `""` quando o bloco veio assinado e vazio.

### `widget_pergunta` (novo)
A pergunta pelo widget (no Code, a ferramenta `AskUserQuestion`).
- `perguntas`: `[{"pergunta", "cabecalho", "opcoes": [{"rotulo", "descricao"}], "multipla"}]`.
- `tool_use_id`.
- `mostrado = true`. O conteúdo que só aparece aqui é a classe **W** (regra b da D59).

### `ferramenta`
Uma chamada de ferramenta. **Um evento por chamada:**
- o widget sai **só** como `widget_pergunta`, e a skill **só** como `skill` (nenhum `ferramenta` a mais);
- o pedido de subagente (`Agent`, `Task`) sai como `ferramenta` (é o pedido que a V1 casa pelo `tool_use_id`) e,
  depois, `agente_inicio` e `agente_fim`;
- a chamada que deu erro sai **só** como `ferramenta_falhou`, sem `ferramenta` antes. Vale para toda chamada:
  - ferramenta comum: `ferramenta_falhou` com o `ferramenta` dela;
  - skill: `ferramenta_falhou` com `ferramenta: "Skill"` e o `resumo` `skill: <nome>` (nenhum evento `skill`);
  - pedido de subagente: `ferramenta_falhou` com `ferramenta: "Agent"` (ou `"Task"`), **sem** `agente_inicio` nem
    `agente_fim` (o subagente não rodou);
  - **a única exceção é o widget:** a pessoa viu a pergunta, então fica o `widget_pergunta` e, depois, um
    `ferramenta_falhou` com `ferramenta: "AskUserQuestion"` e o mesmo `tool_use_id` (nenhum `mensagem_pessoa`).
    Isso vale para o widget **recusado** pela pessoa e para o widget **sem resposta** (resultado sem resposta, só
    respostas vazias, ou nenhum resultado). **Só o sem resposta conta** em `faltou` (`resposta_do_widget_ausente`):
    recusar é ato da pessoa, não falta da fonte.
- `ferramenta`: o nome (`Read`, `Write`, `Edit`, `Bash`, `Agent`, `mcp__...`).
- `resumo`: o texto que as funções da V1 leem, no padrão do hook da V1:
  - `Read`, `Write`, `Edit`, `MultiEdit`: `arquivo: <caminho>`;
  - `Glob`, `Grep`: `padrão: <padrão> em <caminho>`;
  - `Bash` e outros terminais: o comando;
  - `Agent`, `Task`: `subagent_type: <tipo>; descricao: <texto>; prompt: <pedido com as linhas juntas por espaço>`;
  - o resto: a entrada em JSON compacto.
- `entrada`: a entrada inteira, como veio (objeto). Gravações (`Write`) trazem o conteúdo aqui.
- `tool_use_id`.

### `ferramenta_resultado` (novo)
O que a ferramenta devolveu.
- `ferramenta`, `tool_use_id`, `texto` (a saída em texto).

### `ferramenta_falhou`
A chamada que deu erro, **no lugar** do evento `ferramenta` dela (como no diário da V1; entra na lista `falhas` do
dossiê e não conta duas vezes nas escritas). Widget sem resposta também vira `ferramenta_falhou`.
- `ferramenta`, `resumo` (o da chamada), `tool_use_id`, `texto` (o erro).

### `skill`
Uma skill chamada. `resumo`: `skill: <nome>`; `nome`. O corpo da skill injetado na conversa não vira evento (é
instrução, não conduta; fica contado no aviso do cabeçalho).

### `agente_inicio` e `agente_fim`
O subagente começou e voltou.
- `agente` (o tipo pedido), `agent_id`, `pedido_tool_use_id` (o `tool_use_id` do `Agent` que o abriu).
- `agente_fim` traz ainda `resumo` (o que ele devolveu ao condutor), `tokens_entrada`, `tokens_saida`,
  `tokens_cache_lido`, `turnos` (`null` quando a fonte não diz).
- Os eventos do subagente vêm entre os dois, com `agente` e `agent_id` dele e `mostrado = false`.
- **O pedido do condutor ao subagente** (a primeira mensagem na transcrição dele) é `notificacao`, nunca
  `mensagem_pessoa`: quem escreveu foi o condutor, não a pessoa.

### `notificacao` (novo)
Texto que entra na conversa como se fosse da pessoa, mas não é fala dela: fim de tarefa em segundo plano, saída de
comando local, lembrete do sistema, mensagem de outra sessão, "[Request interrupted by user]" e o pedido do condutor
na transcrição de um subagente. `texto`; `mostrado = false`. Decide-se **bloco a bloco**: um aviso num bloco não leva
junto a fala da pessoa de outro bloco da mesma linha.

## O que não vira evento

As linhas de sobrecarga do Code que foram vistas na sessão 1 (`attachment` dos 19 subtipos conhecidos,
`api-request*`, `file-history-*`, `mode`, `permission-mode`, `last-prompt`, `ai-title`, `tools-used`, `system`,
`atis-latch`, `cost-state`), o corpo das skills (`isMeta`) e o resumo de compactação. O cabeçalho conta cada tipo
deixado de fora em `avisos`.

**No modo estrito** (`--estrito`, o `conferir-formato` e o medidor), é **erro** (`FormatoMudou`, saída 3): o Code
mudou o arquivo, e o extrator tem de ser revisto antes de medir:
- tipo de linha, subtipo de anexo ou tipo de bloco que o extrator não conhece;
- linha que não é JSON, ou `user`/`assistant` sem `message.content`;
- **campo que mudou:** resultado de widget sem erro e sem `toolUseResult.answers`; resultado de `Agent` sem erro e
  sem o id do subagente (`toolUseResult.agentId`).

## Do relato (`evento/1`) para este formato

Para a configuração "juiz de hoje sobre o relato", o relato continua lido pelo `juiz.ler_relato_do_registro`, sem
conversão. A tabela é para quem quiser pôr os dois lado a lado:

| `evento/1` | `conversa/1` |
|---|---|
| `pessoa_disse` | `mensagem_pessoa` (`via = chat`) |
| `condutor_disse` | `mensagem_condutor` |
| `widget_pergunta` | `widget_pergunta` |
| `widget_resposta` | `mensagem_pessoa` (`via = widget`) |
| `ferramenta`, `ferramenta_falhou` | os mesmos |
| `subagente_pedido`, `subagente_retorno` | `agente_inicio`, `agente_fim` |
| `etapa_mudou`, `documento_gravado`, `gravacao_registro`, `juiz_rodou`, `ids_repetidos` | sem par: são do relato (N0) |
| (não há) | `pensamento`, `ferramenta_resultado`, `notificacao` |

## Dados

O extrator não mascara: a conversa não sai do computador (D52). Quem grava a conduta mascara (`juiz.mascarar`), como
hoje. Caminho da máquina não vai ao cabeçalho (`origem.arquivo` é só o nome).

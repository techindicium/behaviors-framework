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
| `origem` | objeto | `{"leitor": "code-jsonl" \| "dataset-sintetico" \| "monitoramento:<adaptador>", "arquivo": <nome, sem caminho da máquina> \| null, "versao_leitor": "<n>"}` |
| `subagentes` | lista | Um item por subagente pedido: `{"agent_id", "agente", "pedido_tool_use_id", "transcricao": true \| false}`. |
| `faltou` | objeto | `{<falta>: <contagem>}`, só as que ocorreram (`{}` quando nada faltou). As faltas e o efeito no nível estão em "`nivel_fonte`". |
| `avisos` | lista de textos | O que o leitor deixou de fora ou não entendeu (linha de tipo desconhecido, compactação, subagente sem transcrição). |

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
- **N2** conversa com conteúdo: as falas da pessoa e do condutor, o pensamento, os widgets e as chamadas de ferramenta com entrada e saída, **mas falta a transcrição de algum subagente pedido**.
- **N3** conversa completa: o N2 mais a transcrição de todo subagente pedido (ou nenhum subagente pedido).

**O nível é o mínimo garantido, nunca o melhor caso** (regra da orquestradora, crítica I3 da F3; vale igual no
extrator e na F3). Cada falta é contada em `faltou`, e o nível sai das faltas (`extrator.nivel_pelas_faltas`):
- **N2** só se **toda** fala da pessoa e do condutor e **toda** resposta de widget tiver texto. Uma falta de fala
  (`fala_sem_texto`, `resposta_widget_sem_texto`, `conteudo_ocultado`) derruba para **N1**.
- **N3** só se, além disso, **todo** subagente tiver o pedido e o retorno ligados sem ambiguidade e a transcrição dele
  inteira. `subagente_sem_transcricao`, `subagente_sem_retorno` ou `subagente_ligacao_ambigua` derrubam para **N2**.
  Subagentes do mesmo tipo em paralelo, sem um id que os ligue (só pela ordem), são ambíguos.
- **Ferramenta sem entrada ou saída** (`ferramenta_sem_entrada`, `ferramenta_sem_saida`) **não** derruba o N2: um
  tracing sem elas ainda mostra o que a pessoa viu e disse. Mas entra em `faltou` com a contagem.
- **Conteúdo ocultado** pela fonte (marcadores como `<REDACTED>`, `[REDACTED]`): **nunca vira fala**. O evento não
  sai, e a falta é contada.
- Pensamento vazio (assinado) não é falta: pensamento não é fala.
- O `conferir` recusa um `nivel_fonte` acima do que o `faltou` permite.
- **Conversa sem nenhum evento não é `conversa/1`:** o leitor recusa e não grava (o `conferir` dá erro). Para o juiz,
  é o mesmo que não ter a conversa: a conduta sai "não confiável" (D52).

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
- a chamada que deu erro sai **só** como `ferramenta_falhou`, sem `ferramenta` antes.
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

### `notificacao` (novo)
Aviso do sistema que entra na conversa como se fosse da pessoa (fim de tarefa em segundo plano, saída de comando
local). `texto`; `mostrado = false`; não é fala da pessoa.

## O que não vira evento

As linhas de sobrecarga do Code (`attachment`, `api-request*`, `file-history-*`, `mode`, `permission-mode`,
`last-prompt`, `ai-title`, `tools-used`, `system`), o corpo das skills (`isMeta`) e o resumo de compactação. O
cabeçalho conta cada tipo deixado de fora em `avisos`. Tipo de linha que o extrator não conhece é **erro** no modo
estrito (`--estrito`, e sempre no teste de formato): o Code mudou o arquivo, e o extrator tem de ser revisto antes de
medir.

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

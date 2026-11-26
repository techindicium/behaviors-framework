# Os contratos do módulo de enablement de pessoas

Contrato comum do conversor, da máscara, do juiz de pessoas, da regra do nível observado, do job e do relatório. Quem produz uma conversa, um julgamento ou uma linha para o job entrega **este** formato; quem lê, lê só este. Mudar um nome aqui é mudar todas as frentes. A conferência por código está em `contrato.py`.

Campos podem ser acrescentados; nenhum dos mínimos sai. Em todo arquivo: JSON Lines, UTF-8, fim de linha LF.

## `conversa/2`: uma conversa

O superconjunto do `conversa/1` (o contrato do juiz de conduta, em `ferramentas/juiz_medidor/FORMATO.md`). Tudo o que lá vale, aqui vale também: os tipos de evento, `mostrado`, "o pensamento nunca é fala", `cortado`, `faltou`, `lacunas`, `nivel_fonte` e a marca de redação. O juiz de conduta continua no `conversa/1`. O conversor `contrato.converter_1_2` não perde evento.

### Cabeçalho (linha 1)

| Campo | O que é |
|---|---|
| `esquema` | `"conversa/2"` |
| `tipo` | `"cabecalho"` |
| `chave` | a chave da D53, como no `conversa/1`. `superficie` é uma lista aberta: as do perfil do assistente (no padrão, `code`, `cowork`, `chat`, `api`; "Os perfis", abaixo), mais `outra` (e `sintetico` só em teste) |
| `pessoa_id` | o pseudônimo, com 64 hexadecimais (`contrato.pessoa_id`), ou nulo. É nulo na sessão do BEP, porque ali nada sai da pasta e o plugin não calcula pseudônimo |
| `aceite_ref` | opcional e ignorado: o módulo não tem aceite (2026-11-25). Um plugin consumidor (o BEP) pode mandar o dele; quando vem, só se confere o formato (`R<n>-AAAA-MM-DD`, `T<n>-AAAA-MM-DD` ou `sintetico`), e nada vai às tabelas |
| `fonte` | `{tipo, adaptador, versao_adaptador}`. O `tipo` é `telemetria`, `conversa_pronta`, `vereditos_prontos` ou `sintetico`. O nome da ferramenta só aparece em `adaptador` |
| `contexto` | `{bep, degrau}`, e nada mais. `bep` vale `sim`, `nao` ou `desconhecido`; `degrau` é inteiro ou nulo e vem do projeto (o `degrau` do `sabatina.md`), nunca da conversa. A etapa não fica aqui: vai em cada evento |
| `mascara` | `{versao, aplicada, tipos, contagem}`. `aplicada: false` até passar pela `mascara.py`. A `contagem` só tem números por tipo (`credencial`, `email`, `usuario`, `caminho_usuario`, `documento`, `numero_longo`, `nome`; versão `2` desde o retorno da 7a) |
| `idioma` | `pt`, `en` ou `outro`, achado por código nas falas da pessoa (`contrato.detectar_idioma`) |
| `subagentes`, `faltou`, `lacunas`, `avisos` | os mesmos do `conversa/1` |

O `origem` do `conversa/1` sai; o leitor de origem passa a `fonte.adaptador`.

**A conferência depois da máscara** (retorno da 7a na 1b, M2). Uma conversa real só é lida depois de passar por
duas barreiras:
1. a máscara (`mascara.mascarar_conversa`);
2. a conferência (`mascara.conferir(conversa, proibidos)`). Ela procura no resultado inteiro uma lista local de
   valores que não podem sobrar, sem caixa nem acento e também dentro de identificadores, e devolve **só a
   contagem**.

Com qualquer sobra, quem chama (o `rodar.py selecionar`, da 1d) **para, não grava nada e imprime só a contagem**, sem
o valor nem a sessão.

A lista é um JSON com as chaves `nomes`, `usuarios`, `emails` e `organizacoes`, cada uma uma lista de textos. Ela fica
fora do git; na fase 1, em `construcao-pmo/marcos/M26/fase1-local/valores-proibidos.json`, escrita pela
orquestradora. Os testes usam uma lista fictícia. Sem a lista, a conversa real não se lê.

Na Instalação (crítica da fase 7), a lista é a `mascara.lista_local` da configuração. A verificação real da skill
`configurar` a lê da máquina de quem configura; o job lê a cópia dela num volume (`--lista-local`,
`fontes/configuracao.ler_lista_local`). Nos dois, os `nomes` vão à máscara e a lista inteira à conferência da coleta
(`config['nomes']` e `config['proibidos']`): a conversa com uma sobra fica fora e é contada em `sobras_da_mascara`. A
verificação real confere também as identidades da pessoa (o e-mail inteiro, a parte antes da arroba e as outras).

A máscara também passa pelos campos `ferramenta`, `nome` e `agente` (o nome comum volta igual), e troca o
`fonte.uuid` que não é um UUID (na telemetria, a referência ao arquivo de origem, `<caminho>:<linha>`, que pode ter o
e-mail na pasta) por `ref-<n>`, um número por conversa.

**Os mesmos `nomes` vão à máscara** (`Mascara(nomes)` e `mascarar_conversa(linhas, nomes)`). Ela troca o nome inteiro e
cada parte dele sozinha ("Carla", ou "Mendes", de "Carla Mendes"), com o mesmo `[pessoa-N]`. A conferência procura cada
parte com 3 letras ou mais, como palavra; com 4 ou mais, também dentro de outras palavras. Usuários, e-mails e
organizações são comparados sem separador (rodada 2 da 7a, R2-1).

### Eventos

Os mesmos tipos e campos do `conversa/1`, com quatro mudanças:
- **`agente`:** o `condutor` passa a `assistente`, e os tipos de subagente ficam como estão. Numa conversa sem o BEP, `condutor` enganaria;
- **`etapa`, em todo evento:** de 1 a 6, ou nula. A regra está abaixo;
- **o evento novo `decisao_permissao`:** `{ferramenta, decisao, tool_use_id}`, com `decisao` igual a `aceitou`, `recusou` ou `automatica`. Nenhuma fonte o traz hoje: sem ele, o modo de falha que pede a aprovação sai `na` (`nao_julgavel`);
- **`mensagem_pessoa.anexos`:** uma lista de `{tipo, quantos}`, com o tipo `documento`, `imagem`, `planilha` ou `outro`. Nunca leva o conteúdo nem o nome do arquivo.

### A etapa (D84)

Cada evento leva a etapa da **última skill de etapa do plugin consumidor chamada até ele, inclusive o evento da própria chamada**. As skills, o prefixo e a skill que zera vêm do perfil do consumidor (`perfis/consumidor.json`, "Os perfis", abaixo); sem consumidor, nenhum evento tem etapa. No perfil padrão, o do BEP:

| Skill | Etapa |
|---|---|
| `iniciar` | 1 |
| `entender` | 2 |
| `sabatina`, `planejar` | 3 |
| `construir` | 4 |
| `validar` | 5 |
| `publicar` | 6 |
| `retomar` | zera: o evento dele e os seguintes ficam sem etapa até a próxima skill de etapa |

- **O que conta como chamada:**
  - o evento `skill` do assistente principal (`agent_id` nulo), com `nome` `bep:<skill>` ou só `<skill>`. No Code, o nome vem com o prefixo, como na ferramenta Skill; no Cowork, o nome é A_CONFIRMAR;
  - a `mensagem_pessoa` `via: chat` cujo texto começa por `/bep:<skill>`. É o comando digitado, que no Code não gera evento `skill`.

  Skill com outro prefixo (`outro:planejar`) não conta.
- **Skill chamada por subagente não muda a etapa.** Os eventos do subagente levam a etapa corrente do assistente principal.
- **Antes da primeira skill de etapa,** o evento fica sem etapa.
- **Com `contexto.bep` diferente de `sim`,** todo evento fica sem etapa.
- **O lado seguro** (o evento sem etapa conta como conduzido) é do juiz de pessoas, com a regra `catalogo.conduzida`, e não deste contrato.

## `julgamento-pessoa/1`: o JSON de um juiz sobre um dossiê

Fica só na pasta do projeto (na sessão) ou na pasta local da fase 1. Nunca vai a git, tabela nem registro.

- **Cabeçalho:**
  - `esquema`: `"julgamento-pessoa/1"`;
  - `conversa`: o id local da conversa;
  - `dimensao`: `delegar`, `descrever`, `verificar`, `responder` ou `todas`;
  - `leitura`: `primeira` ou `segunda`;
  - `versao_catalogo` e `versao_juiz`;
  - `julgamentos`: a lista dos itens, um por behavior do dossiê, nem a mais nem a menos.
- **Itens:** só `comportamento`, `achado` e `ocorrencias` (ao menos uma; no `na`, onde o julgamento parou). Cada ocorrência leva só:
  - `responsavel: "pessoa"`;
  - `veredito`: `true`, `false` ou `na`;
  - `ref`: o id do evento;
  - `ato_ref`: o evento do ato da pessoa (a fala dela, a resposta a um widget ou a decisão de permissão), obrigatório em `false`, e é a primeira citação;
  - `clausula`: o texto literal do catálogo, obrigatório em `false`, com 20 caracteres ou mais, de dentro de um item de "Modos de falha" ou de "Limites" (aspas, travessões e negrito não contam);
  - `motivo_na`: `escopo`, `sem_gatilho`, `lacuna` ou `nao_julgavel`, obrigatório em `na` e proibido fora dele;
  - `citacoes`: `[{ref, trecho_literal}]`, cada trecho com até 200 caracteres e de dentro do texto do evento da `ref`.

A validação é a do `juiz_pessoas.validar_arquivo`. O erro diz onde está o problema (o behavior, a ocorrência, o evento e a linha), nunca o texto.

## `consolidado-pessoa/1`: o que o job carrega

JSON Lines, uma linha por item, com dois tipos. Sai do `rodar.py exportar` (ou do `fontes/sintetico.py`) e só leva números, códigos e pseudônimos. **O `contrato.validar_consolidado` recusa:**
- toda chave fora da lista. Isso pega `texto`, `achado`, `trecho_literal`, `trecho`, `clausula` em texto, `citacoes`, `nome`, `identificador`, `email`, `sessao` e `conteudo`;
- todo valor fora do formato. Cada código tem o seu formato, e nenhum aceita o UUID de uma sessão, um nome de usuário
  ou um apelido (retorno da 7a na 1b).

**Linha `tipo: conversa`**. Todo campo é obrigatório, menos os marcados "opcional".

| Campo | Formato |
|---|---|
| `esquema` | `"consolidado-pessoa/1"` |
| `conversa_id` | 64 hexadecimais: o HMAC de `conversa:<id da sessão>` com o sal (`contrato.conversa_id`; o do `pessoa_id` é de `pessoa:<identificador>`) |
| `pessoa_id` | 64 hexadecimais |
| `aceite_ref` | opcional e ignorado (o módulo não tem aceite, 2026-11-25): nulo ou, quando um plugin consumidor manda o dele, `R<n>-AAAA-MM-DD`, `T<n>-AAAA-MM-DD` ou `sintetico`. Nunca vai às tabelas. A tabela `pessoa` leva o que vem do cadastro (§6.1: `time_id`, `observada_desde`, `origem_cadastro`) |
| `superficie` | a lista do `conversa/2` |
| `fonte_tipo` | a lista do `conversa/2` |
| `adaptador` | um `NOME` de `fontes/` (`contrato.ADAPTADORES`: `arquivo`, `sintetico`, `telemetria`), ou nulo (opcional) |
| `contexto_bep` | `sim`, `nao`, `desconhecido` |
| `degrau` | inteiro de 1 em diante, ou nulo |
| `eventos` | inteiro |
| `dimensoes_com_gatilho` | lista sem repetição de `delegar`, `descrever`, `verificar`, `responder` |
| `julgado_em` | data e hora UTC, `AAAA-MM-DDTHH:MM:SSZ` |
| `dia` | `AAAA-MM-DD`, o dia da conversa (a janela do nível observado sai daqui) |
| `versao_catalogo` | 12 hexadecimais (`catalogo.versao_catalogo`) |
| `versao_juiz` | `<prefixo>-<versão>`, com o prefixo de `contrato.PREFIXOS_VERSAO_JUIZ` (`sintetico`, `pessoas`) e a versão numérica (`pessoas-1.0`). A 1d fixa o do motor |
| `juizes` | `1` ou `4` |
| `estado` | `julgada`, `nao_confiavel`, `erro` |
| `nivel_fonte` | `N0` a `N3` (opcional) |
| `idioma` | `pt`, `en`, `outro` (opcional) |

**Linha `tipo: ocorrencia`**. A chave é (`conversa_id`, `behavior`, `n`).

| Campo | Formato |
|---|---|
| `esquema`, `conversa_id`, `pessoa_id` | como na conversa; a conversa tem de estar no mesmo arquivo, com o mesmo `pessoa_id` |
| `behavior` | `pessoa-...` |
| `dimensao` | a do behavior |
| `n` | o número da ocorrência do behavior na conversa, de 1 em diante |
| `veredito` | `true`, `false`, `na` |
| `motivo_na` | só em `na`, e aí obrigatório: `escopo`, `sem_gatilho`, `lacuna`, `nao_julgavel`, `desacordo` (o `na` que a segunda leitura gera quando discorda da primeira; o juiz não o escreve no `julgamento-pessoa/1`, a consolidação o põe) |
| `clausula_id` | obrigatório em `false`: a seção e o número do modo de falha (`modos-de-falha:2`), nunca o texto |
| `ref` | o id do evento (`E0012`) |
| `etapa` | 1 a 6 ou nulo |
| `conduzida`, `confirmada` | lógicos. O job só grava em `person_behavior_observation` a ocorrência confirmada |
| `julgado_por` | `codigo` ou `modelo` (opcional) |
| `evidencia` | D117 (opcional): a primeira citação literal da ocorrência que dá o veredito (no `false`, o ato da pessoa), até 200 caracteres, da conversa já mascarada. Nula, ou ausente, no `na` que o código marca. Sai do `rodar.exportar`, que a relê do `julgamento.json`; o `resultado.json` não a guarda |
| `justificativa` | D117 (opcional): o `achado` do julgamento do behavior, até 1000 caracteres; no `na` que o código marca, o motivo fixo. O job mascara os dois textos de novo e tira o que tem termo proibido |

## `pratica/1`: o `.bep-perfil/pratica.jsonl` da pessoa

Uma linha por ocorrência de um behavior julgado numa conversa (o grão da `person_behavior_observation`, que o `nivel_observado` conta), sem trecho nem achado. Sai do `juiz_pessoas.py consolidar --sessao`, em `P/pratica.jsonl`. A regra do nível observado lê este formato na sessão, e lê as linhas de `person_behavior_observation` no módulo.

| Campo | O que é |
|---|---|
| `esquema` | `"pratica/1"` |
| `em` | data e hora UTC do fecho |
| `conversa` | o `sessao_claude` da conversa julgada, que é o nome da pasta `<P>`; o `preparar --projeto` e o `consolidar --sessao` o tiram do nome da `<P>`, e é por ele que o `julgadas` do perfil casa a conversa com a `<P>` (sem isso, a prática contaria duas vezes) |
| `projeto` | o id do projeto |
| `behavior`, `dimensao`, `veredito`, `clausula_id`, `ref` | como no consolidado |
| `conduzida`, `confirmada` | lógicos |
| `gatilho` | verdadeiro em `true` e `false` |
| `versao_catalogo`, `versao_juiz` | versões |
| `juizes` | `1` ou `4` |
| `n`, `motivo_na`, `etapa` | opcionais no esquema, como no consolidado; o `consolidar` grava os três |

O esquema JSON é o `bep/esquemas/pratica/1.schema.json` (2a, fatia 15). O `projeto` é texto obrigatório nele; na fase 1, sem projeto, o `pratica.jsonl` sai com `projeto` nulo e fica só em `fase1-local/`, fora do registro. O teste confere as linhas contra uma cópia do esquema (`testes/fixtures/pessoas/pratica-1.schema.json`).

**Conversa julgada, para o nível observado** (E4 da 7a): é a conversa com pelo menos uma linha na janela, **qualquer que seja a linha**: conta também a só com linhas `conduzida`, a só com behavior `em_calibracao` e a só com `na`. É essa contagem, com as semanas, que decide entre `completa` e `parcial`. **Os dois lados contam a mesma janela:** na sessão, pelas linhas do `pratica/1` (que traz também as não confirmadas); no módulo, pela `judged_conversation` da pessoa, mesmo a conversa sem nenhuma ocorrência confirmada na `person_behavior_observation` (o `job.py` passa essas linhas ao `nivel_observado.calcular`, no parâmetro `conversas`). Já o gatilho, o contado e o praticado de cada behavior usam só as linhas confirmadas, não conduzidas, de behavior `medido`, com `true` ou `false` (`nivel_observado.py`).

**A oportunidade sustentada vale só no behavior contado** (N1 da 7a, decisão da orquestradora). Isso **aperta a letra da §3.1 da spec**, que não pedia amostra: a sustentada só existe com a mesma amostra mínima do contado (gatilho em 3 conversas na `completa`, em 2 na `parcial`). Um `false` isolado, de um behavior sem amostra para contar, não derruba o nível: o caso 3 da spec, com V `false` na única conversa dele, continua 1.

**Cada fonte da carga substitui o que trouxe antes** (C1 da 7a): a `judged_conversation` guarda a fonte (`load_source`), e a conversa que não vem mais na entrada sai da `judged_conversation`, da `person_behavior_observation` e do nível observado (o nível de quem perdeu conversa é recalculado no `em`; o histórico dela, nos dias anteriores, sai). A pessoa sem nenhuma conversa julgada sai da `person`. Retirar uma conversa ou uma pessoa é mandar a entrada sem ela. Na carga, a conversa repetida sai inteira (as duas linhas, `conversa_repetida`), e a ocorrência cujo par (behavior, dimensão) não está no catálogo é recusada (`behavior_fora_do_catalogo`).

**As fontes da carga** (`load_source`): `sintetico` e `entrada` substituem; `manual` (o consolidado que a sessão exportou), `pratica` (D115) e `juiz` (fase 4: o que o juiz sem sessão julgou na própria carga, com `modelo.modo: api`) são incrementais, e o par de versões já carregado não volta. A linha da fonte `juiz` é o mesmo `consolidado-pessoa/1` da exportação da sessão (`modelo_juiz.linhas_da_pasta`), com `julgado_em` na hora da carga.

## `retrato-pessoa/1`: o retrato de uma pessoa

O que a pessoa vê de si, sem agregado e sem comparação com colegas. Na fase 1, o relatório o grava fora do git.

- **Cabeçalho:**
  - `esquema`: `"retrato-pessoa/1"`;
  - `janela`: `{inicio, fim}`, com 90 dias por padrão;
  - `versao_catalogo`.
- **`nivel_observado`:** `{valor, situacao, calculado_em, regra_versao, gabarito_nao_validado}`.
  - `valor`: `1`, `2` ou nulo ("sem evidência");
  - `situacao`: `completa`, `parcial`, `poucos_dados` ou `sem_medidos`;
  - `gabarito_nao_validado`: lógico, verdadeiro quando algum behavior `medido` do catálogo tem `gabarito: nao_validado` (o `medido` provisório conta como `medido`). O retrato em Markdown põe "(gabarito não validado)" ao lado do valor (E5 da 7a).
- **`comportamentos`:** um item por behavior, com:
  - `behavior`, `dimensao` e `estado` (`medido` ou `em_calibracao`), mais a marca do gabarito quando ela existe;
  - `conversas_com_gatilho`, `praticou`, `oportunidade` e `conduzidas` (as conduzidas contam à parte);
  - `taxa`: praticou / (praticou + oportunidade). Só existe para o behavior `medido`: o behavior em calibração mostra as contagens com o rótulo "em calibração: não decide nada";
  - `oportunidades`: `[{clausula_id, dia, superficie, ref}]`, nunca o trecho.
- **`dimensoes`:** a mesma taxa, somada pelas dimensões do catálogo.
- **`cobertura`:** quantas conversas entraram, de quais fontes, e quantas ficaram de fora como não confiáveis.
- **`acessos`:** `[{em, motivo, leitor_papel}]`, sem o identificador de quem leu. Fica vazio até a Plataforma.

**O retrato nunca leva:** nível do BEP, nome, `pessoa_id`, trecho, achado nem agregado.

## A ocorrência da descoberta (`new_behavior_observation`, D118)

A linha de cada candidato da descoberta cega numa conversa. É individual, como a `judged_conversation`. Desde a D118 (decisão do produto, em continuidade à D117), ela leva mais três colunas:

| Coluna | O que é |
|---|---|
| `team_id_at_time` | o time da pessoa no dia da conversa: o da `judged_conversation`; sem ela (a conversa só do sinal ou do fecho), o da `person` na consolidação. Nulo sem time |
| `evidence` | o trecho que sustenta o padrão: a primeira citação do observador ou do cético, conferida no evento, do texto já mascarado, até 200 caracteres (`descoberta.EVIDENCIA_MAXIMA`, o teto da `person_behavior_observation`) |
| `rationale` | o porquê curto do padrão (`por_que`), do observador ou do cético, até 1000 caracteres |

**As regras dos dois textos são as da D117:**
- a consolidação (`descoberta.textos_da_descoberta`) os passa de novo pela máscara e pelos termos proibidos, no texto inteiro, e só depois os corta nos tetos; o texto com termo sai nulo;
- os dois saem nulos no padrão de risco crítico (S2) e no fecho, que não sobe a citação. O crítico é o pior entre o tipo do candidato, o da variação e o do behavior novo de destino;
- vencem pela `retencao.textos_dias` (180 no padrão), contados do `day`. A linha fica, e o apagar a tira inteira;
- o acesso é restrito, como o da `person_behavior_observation` (o GUIA diz como).

**A chave dos textos individuais** (`textos_individuais` na configuração do job; fase 5, decisão 4 do prompt do repositório): vale para as duas tabelas com texto (`tabelas_pessoas.TABELAS_COM_TEXTO`).
- **ligada** (`true`, o padrão deste repositório): a `evidence` e a `rationale` entram, pelas regras acima;
- **desligada** (`false`, a Instalação que promete só números somados, como o BEP): as duas saem nulas antes de qualquer conta, na `person_behavior_observation` e na `new_behavior_observation`, e o que já estava gravado vira nulo na rodada (`limpar_textos` com `TODOS_OS_TEXTOS`). A linha fica, com os códigos. O resumo traz só as contagens (`textos.desligados`, `textos_desligados`).

O idioma das saídas é a chave `idioma` (`pt`, o padrão, ou `en`). Os textos de saída que o código monta moram em `textos/<idioma>.json` (`textos.py`); sem tradução, o `en` cai no `pt`.

**A conversa inteira nunca entra nas tabelas.** A tabela da versão anterior, sem as três colunas, faz o job falhar sem apagar. Recriá-la é decisão do admin.

**O rascunho do candidato** (fase 5, decisão 7 do prompt do repositório): não é coluna de tabela nenhuma. O observador escreve cada padrão como um `BEHAVIOR.md` com `estado: candidato`, a partir do modelo vazio (`agentes/modelo-behavior.md`), e o rascunho mora só no armazenamento restrito: no estado da descoberta (`grupos.<id>.rascunho`, o consolidado do behavior novo, e `variantes.<id>.rascunho`) e em `<restrito>/descoberta/candidatos/<grupo_id>/BEHAVIOR.md`, com as variações encontradas no fim. O formato é o modo candidato do validador (`validar_behaviors.py --candidato`, `catalogo.erros_do_candidato`): o esqueleto do catálogo, com `A_CONFIRMAR` aceito, e nada fora dele: no topo do frontmatter, só `name`, `description` e `metadata`; no corpo, só o título e os cabeçalhos do esqueleto (o rascunho dos agentes não traz as seções do catálogo nem a das variações, que a skill e o código escrevem). A máscara, os termos proibidos e a cópia valem em todo texto livre do rascunho (`descoberta.textos_do_rascunho`): todo valor de texto do frontmatter fora das listas fechadas e cada linha do corpo, também a dos cabeçalhos. O rascunho fora do formato não entra e conta em `recusado_por_formato` (no resumo da rodada); o consolidado que o classificador devolve e não passa conta em `rascunhos_consolidados_recusados`, e o behavior novo segue com o que tinha. O padrão no formato de antes (os campos da paráfrase, o do fecho) sai escrito no modelo pelo código.

**A descoberta sintética** (`descoberta_sintetica.py`) preenche essas linhas, para a demonstração, com padrões, variações, trechos e porquês fictícios, escolhidos por hash. O job a roda com `--sintetico S:P[:M]` só num destino sem descoberta de verdade, sem restrito **e** sem cadastro. Nunca com o cadastro fechado. Com `M` (de 1 a 12), a janela é de `M` meses inteiros, até 2026-11-30. Sem `M`, as linhas do sintético são as de antes.

## As variações e a contagem delas (`new_behavior_variation`, D122 e a junção de 2026-11-25)

O que o time de enablement lê de cada variação de um behavior novo publicado, junto com o `new_behavior`: a descrição dela e quantas vezes ela apareceu, sem pessoa, área, time, conversa nem `event_ref`. Até 2026-11-25 eram duas tabelas, a da variante (a descrição) e a da forma (a contagem); a junção (decisão do dono do produto) as pôs numa só, com a descrição repetida em cada linha da variação. A conta sai da `new_behavior_observation`, que guarda a variação em `variation_id` (o `new_behavior_id` no original, o id da variação numa variação juntada). Ela é recalculada a cada publicação (`descoberta.publicar`, pela `contar_variacoes`), fora os meses congelados (abaixo). Fase 7 ("limpar e atrasar"): o apagar tira na hora as ocorrências de quem pediu, mas não republica; a variação dela sai da conta na consolidação seguinte, e o histórico da tabela é limpo no apagar e em toda carga.

| Coluna | O que é |
|---|---|
| `new_behavior_id`, `variation_id` | o behavior novo e a variação: o próprio `new_behavior_id` no original, o id da variação numa variação juntada |
| `slice`, `month` | `month`: o mês (o primeiro dia dele); `window`: o total de tudo que a descoberta guarda (todas as ocorrências guardadas, não 90 dias), com o `month` igual ao `last_month` do behavior novo. **A linha do total se distingue pelo `slice`**, nunca pelo `month` |
| `relation` | `original`, `duplicate` (o mesmo ato com outro lado ou outro risco), `variation` ou `catalog` (variação de um behavior do catálogo) |
| `title`, `description`, `side`, `risk_type` | a paráfrase da variação, o lado (`good` ou `risky`) e o tipo de risco; à vista também na linha suprimida, como antes (D108) |
| `first_month` | o mês em que a variação apareceu; nulo no original (o do behavior novo está na `new_behavior`) e com menos de *k* pessoas distintas, de todas as origens |
| `fit_reason`, `discovery_version` | só na variação de um behavior do catálogo, o motivo do encaixe; a versão do que o classificador leu |
| `sampled_occurrences` | as conversas do sorteio em que a variação apareceu (E3). Uma conversa com duas variações conta nas duas |
| `pct_of_new_behavior` | só na janela: a parte da variação no `sampled_occurrences` do behavior novo, em pontos inteiros |
| `distinct_people` | as pessoas de todas as origens, na faixa da `new_behavior` |
| `suppressed`, `suppression_reason` | a célula oculta sai sem os três números, e o motivo publicado é sempre `protecao` |

**O universo:** só o behavior novo `visible` ou `catalog_variation` com 3 pessoas ou mais. O alerta, o behavior novo retido e o promovido abaixo de 3 não têm linha (e as variações do promovido abaixo de 3, que antes saíam só com a descrição na tabela da variante, também não). A variação crítica de um behavior do catálogo, que só sai como alerta, nunca tem linha e saiu de toda conta do behavior novo (fase 7). A variação sem ocorrência não tem linha.

**A supressão é na escrita** (`k` = `descoberta.k_formas`, padrão 3; só endurece):
- a célula com menos de *k* pessoas distintas do sorteio fica sem número;
- a complementar, com a regra dos agregados (`agregados._complementar`: as escondidas somam *k* pessoas distintas e são ao menos duas), repetida até nada mudar: entre as variações de cada lado (`side`), porque a `new_behavior` publica as ocorrências boas e arriscadas do behavior novo, que são as somas das variações de cada lado; entre as variações do behavior novo, cuja soma é o behavior novo; e entre os meses de uma variação, com a janela como total;
- a variação com a janela escondida não tem linha de mês aberto: a janela dela pode já ser pública, e os meses a repartiriam.

**Os meses fechados congelam** (a junção de 2026-11-25): a linha de mês de um mês fechado há mais de `congela_mes_dias` dias (a chave e a regra do `job.meses_a_publicar`, contados do fim do mês ao dia da carga) não se recalcula; sai com a contagem que a tabela já tinha, nem com dado novo nem depois de um apagar, e só a descrição se renova. Na complementar entre os meses, a congelada visível não se esconde junto e a congelada escondida conta como escondida. A janela e o mês aberto continuam recalculados.

O teste (`testes/test_d122_descoberta_forma.py`) prova, por álgebra exata, que nenhuma combinação das linhas publicadas com o que a `new_behavior` publica fixa uma célula escondida que ela sozinha já não fixasse.

## Os nomes das tabelas e das colunas (o de-para de 2026-11-25)

Decisão do dono do produto: as tabelas e as colunas em inglês, em snake_case, curtas, claras para quem não conhece o projeto e iguais para o mesmo conceito em todas. Os rótulos de leitura da descoberta também vão para o inglês; os ids, os hashes e os números não mudam. Os contratos de entrada (o `consolidado-pessoa/1`, o `pratica/1`, o cadastro, os pedidos) e o estado restrito da descoberta seguem nos nomes de antes; a troca é na fronteira (`tabelas_pessoas.linhas_da_carga`, `descoberta.na_tabela` e `descoberta.da_tabela`, `custo_rodada.COLUNA_DA_TABELA`). As descrições da camada semântica seguem em português.

**Ficam em português, por ora** (a confirmar pelo dono do produto): os rótulos das tabelas da empresa (`empresa`, `time`, `outros_times`, `comportamento`, `dimensao`, as faixas de nível, `medido` e `em_calibracao`), os motivos de supressão (`protecao`, `complementar`, `menos_de_k_pessoas`), os que vêm do contrato (o `status` da `judged_conversation`, a fonte, a dimensão) e o `risk_type`, que a configuração da Instalação define.

| Tabela antiga | Tabela nova |
|---|---|
| `comportamento_catalogo` | `behavior_catalog` |
| `pessoa` | `person` |
| `conversa_julgada` | `judged_conversation` |
| `pessoa_ocorrencia` | `person_behavior_observation` |
| `pessoa_nivel_observado` | `person_level` |
| `capacitacao_pratica` | `company_behavior_practice` |
| `capacitacao_nivel` | `company_level` |
| `capacitacao_cobertura` | `company_coverage` |
| `capacitacao_frente` | `company_training_focus` |
| `capacitacao_carga_estado` | `load_state` |
| `capacitacao_carga_recusada` | `load_rejected` |
| `capacitacao_carga_custo` | `load_cost` |
| `capacitacao_exclusao_registro` | `deletion_log` |
| `capacitacao_acesso_individual_registro` | `individual_access_log` |
| `descoberta_candidato` | `new_behavior` |
| `descoberta_variante` + `descoberta_forma` | `new_behavior_variation` (uma tabela só) |
| `descoberta_ocorrencia` | `new_behavior_observation` |

**As colunas** (a antiga → a nova, na ordem da tabela):
- `behavior_catalog`: comportamento → behavior; versao_catalogo → catalog_version; titulo_pt → title_pt; titulo_en → title_en; dimensao → dimension; nivel_esperado → expected_level; pilar_estudo → study_pillar; origem → origin; contexto → context; conduzido_etapas → guided_steps; conduzido_degraus → guided_rungs; forca_grau → evidence_grade; forca_origem → evidence_source; forca_tipo → evidence_type; ponte_log → log_visibility; estado_medicao → measurement_status; gabarito → gold_set; medido_em → measured_on.
- `person`: pessoa_id → person_id; time_id → team_id; observada_desde → observed_since; origem_cadastro → roster_origin; atualizado_em → updated_at.
- `judged_conversation`: conversa_id → conversation_id; pessoa_id → person_id; time_id_no_momento → team_id_at_time; fonte_tipo → source_type; adaptador → adapter; superficie → surface; contexto_bep → bep_context; degrau → rung; nivel_fonte → source_level; dia → day; idioma → language; estado → status; eventos → events; dimensoes_com_gatilho → triggered_dimensions; juizes → judges; julgado_em → judged_at; versao_juiz → judge_version; versao_catalogo → catalog_version; fonte_carga → load_source; carregado_em → loaded_at.
- `person_behavior_observation`: conversa_id → conversation_id; comportamento → behavior; n → n; pessoa_id → person_id; time_id_no_momento → team_id_at_time; dia → day; dimensao → dimension; veredito → verdict (`praticou` → `practiced`, `oportunidade` → `missed`, `na` → `na`); motivo_na → na_reason; clausula_id → clause_id; ref → event_ref; etapa → step; conduzida → guided; julgado_por → judged_by; evidencia → evidence; justificativa → rationale; carregado_em → loaded_at.
- `person_level`: pessoa_id → person_id; em → computed_on; nivel_observado → observed_level; situacao → sample_status; conversas_na_janela → conversations_in_window; regra_versao → rule_version; versao_catalogo → catalog_version; time_id_no_momento → team_id_at_time; carregado_em → loaded_at.
- `company_behavior_practice`: recorte → group_type; grupo → group_code; item_tipo → item_type; item → item; mes_ref → month; janela_inicio → window_start; versao_catalogo → catalog_version; estado_medicao → measurement_status; pessoas_elegiveis → eligible_people; pessoas_praticam → practicing_people; taxa_pessoas → practice_rate; gatilhos_com_teto → capped_triggers; praticou_com_teto → capped_practiced; conduzidas → guided; suprimida → suppressed; motivo_supressao → suppression_reason; gravado_em → written_at.
- `company_level`: recorte → group_type; grupo → group_code; faixa → level_band; mes_ref → month; pessoas → people; reavaliadas_trimestre → reassessed_quarter; movimento_trimestre → moved_up_quarter; suprimida → suppressed; motivo_supressao → suppression_reason; regra_versao → rule_version; gravado_em → written_at.
- `company_coverage`: recorte → group_type; grupo → group_code; mes_ref → month; janela_inicio → window_start; pessoas_no_cadastro → people_in_roster; pessoas_observadas → people_observed; cobertura_julgada → judged_coverage; nao_confiaveis → unreliable; fontes → sources; conduzidas → guided; suprimida → suppressed; gravado_em → written_at.
- `company_training_focus`: frente_id → focus_id; time_id → team_id; tipo → focus_type; alvo_tipo → target_type; alvo → target; inicio → starts_on; fim → ends_on; situacao → status; origem → origin; gravado_em → written_at.
- `load_state`: fonte → source; marca → mark; linhas → rows_loaded; recusadas → rows_rejected; carregado_em → loaded_at.
- `load_rejected`: fonte → source; marca → mark; linha → line; motivo → reason; carregado_em → loaded_at.
- `load_cost`: carregado_em → loaded_at; mes → month; etapa → stage; origem_uso → usage_origin; pessoas → people; atrasado → late; conversas → conversations; fora_por_teto → excluded_by_cap; fora_por_orcamento → excluded_by_budget; modelo → model; tokens_entrada → input_tokens; tokens_saida → output_tokens; tokens_cache_lido → cache_read_tokens; tokens_cache_gravado_5m → cache_write_5m_tokens; tokens_cache_gravado_1h → cache_write_1h_tokens; custo_usd → cost_usd; custo_entrada_brl → input_cost_brl; custo_saida_brl → output_cost_brl; custo_cache_lido_brl → cache_read_cost_brl; custo_cache_gravado_brl → cache_write_cost_brl; custo_brl → cost_brl; economia_cache_usd → cache_savings_usd; economia_cache_brl → cache_savings_brl; precos_versao → price_version; cambio → exchange_rate; custo_usd_fonte → source_cost_usd; diverge_da_fonte → differs_from_source.
- `deletion_log`: pedido_id → request_id; pedido_em → requested_on; executado_em → executed_at; tabelas_afetadas → affected_tables; linhas_apagadas_em → rows_deleted_at; expurgo_ate → purge_by; expurgo_confirmado_em → purge_confirmed_at.
- `individual_access_log`: acesso_id → access_id; pessoa_id → person_id; leitor_papel → reader_role; leitor_ref → reader_ref; motivo → reason; pedido_ref → request_ref; tabelas_lidas → tables_read; em → accessed_at.
- `new_behavior`: grupo_id → new_behavior_id; publicado_como → published_as; titulo → title; descricao → description; parece → side; situacao → status; relacionado_a → catalog_behavior; risco_tipo → risk_type; risco_nivel → risk_level; ocorrencias_sorteio → sampled_occurrences; ocorrencias_sinal → signal_occurrences; ocorrencias_boa_pratica → good_occurrences; ocorrencias_ma_pratica → risky_occurrences; variantes_criticas → critical_variations; ocorrencias_fecho → closing_occurrences; ocorrencias_fecho_boa_pratica → closing_good_occurrences; ocorrencias_fecho_ma_pratica → closing_risky_occurrences; pessoas_distintas → distinct_people; times_distintos → distinct_teams; primeiro_mes → first_month; desde_mes → since_month; ultimo_mes → last_month; decisao_motivo → decision_reason; decidido_em → decided_on; em_revisao_desde → in_review_since.
- `new_behavior_variation` (da forma e da variante): grupo_id → new_behavior_id; forma_id e variante_id → variation_id; recorte → slice; mes_ref → month; forma_tipo e relacao → relation; titulo → title; descricao → description; parece → side; risco_tipo → risk_type; primeiro_mes → first_month; encaixe_motivo → fit_reason; versao_descoberta → discovery_version; ocorrencias_sorteio → sampled_occurrences; pct_do_grupo → pct_of_new_behavior; pessoas_distintas → distinct_people; suprimida → suppressed; motivo_supressao → suppression_reason.
- `new_behavior_observation`: candidato_id → variation_id; conversa_id → conversation_id; grupo_id → new_behavior_id; pessoa_id → person_id; time_id_no_momento → team_id_at_time; motivo → reason; refs → event_refs; dia → day; evidencia → evidence; justificativa → rationale; carregado_em → loaded_at.

**Os rótulos da descoberta** (o código de dentro → o valor na tabela): `side` boa_pratica → good, ma_pratica → risky, misto → mixed; `published_as` visivel → visible, alerta → alert, ja_no_catalogo → catalog_variation; `status` novo → new, em_revisao → in_review, promovido → promoted, descartado → discarded, ja_no_catalogo → catalog_variation; `relation` original, duplicata → duplicate, variante → variation, catalogo → catalog; `slice` mes → month, janela → window; `risk_level` critico → critical, alto → high, medio → medium, baixo → low; `reason` sorteio → sample, sinal → signal, fecho → closing.

## A telemetria (fase 3 do framework)

A coleta lê as conversas da telemetria, pela interface de `plataforma/monitoramento` (`interface.Fonte`). Todo adaptador tem as duas operações:
- `listar_sessoes_do_usuario(identidade, inicio, fim)`: as sessões de **uma** pessoa na janela, `[{sessao, identidade, superficie, inicio, fim}]`. O job a chama uma identidade por vez, só para quem está no cadastro;
- `buscar_registros(sessao, inicio, fim)`: os eventos de uma sessão, que o `telemetria.montar` decodifica em `conversa/1` (níveis N1 a N3 e os códigos de `faltou`).

Os adaptadores de hoje, em `plataforma/monitoramento/adaptadores/` (cada um cita no topo a documentação oficial do formato que lê):
- `otlp_arquivo`: a exportação OpenTelemetry em arquivo (logs OTLP em JSON, como a telemetria do Claude Code e do Cowork emite; `resourceLogs → scopeLogs → logRecords`). A pessoa sai, na ordem, de `user.email`, `user.account_uuid`, `user.account_id` e `enduser.id`; a superfície, do `service.name`;
- `generico`: qualquer JSON ou JSONL numa pasta, guiado pelo mapeamento abaixo;
- o de rastreamento de modelos (o que já existia), que lista as sessões pelo `userId` do rastro (A_CONFIRMAR na Instalação de teste).

**O texto só vem com a opção ligada.** Sem ela, a telemetria traz o evento sem o texto (`<REDACTED>` ou nada), e a conversa sai N1. A opção é do assistente e fica no perfil dele (`opcoes_de_conteudo`, em "Os perfis"); no do Claude: no Code, `OTEL_LOG_USER_PROMPTS=1` traz a fala da pessoa, e `OTEL_LOG_ASSISTANT_RESPONSES=1`, a resposta da IA; no Cowork, `otlpContentCapture` com `userPrompts` e `assistantResponses`. A sonda (`sonda-texto/1`, abaixo) diz qual falta.

### `mapeamento-telemetria/1`: o mapeamento do adaptador genérico

Um JSON; um destino novo é um mapeamento novo, sem código. Os caminhos são textos com `/` entre as chaves (`attributes/session.id`), ou listas de chaves; a chave numérica num nível que é lista é o índice.

| Chave | O que é |
|---|---|
| `esquema` | `"mapeamento-telemetria/1"` |
| `descricao` | opcional, texto livre |
| `origem` | `{pasta, arquivos}`: a pasta (ou o parâmetro `pasta` do adaptador) e o padrão dos arquivos, relativo a ela (padrão `*.jsonl`, sem `..`). `.jsonl` e `.ndjson` são um objeto por linha; `.json`, um valor só ou um objeto por linha |
| `lista` | opcional: o caminho da lista de eventos dentro de cada objeto |
| `campos` | `sessao`, `pessoa` (um caminho ou uma lista; vale o primeiro que vier) e `hora`, obrigatórios; **um** de `papel` (com `papeis`) ou `evento` (o nome do evento como a telemetria do Claude o diz); opcionais `texto`, `ferramenta`, `entrada`, `saida`, `sucesso`, `sequencia`, `superficie`, `atributos` (um objeto que passa inteiro) e `extras` (`{atributo: caminho}`) |
| `papeis` | com `campos.papel`: `{pessoa: [...], ia: [...], ferramenta: [...]}`, os valores do campo em cada papel. O mesmo valor em dois papéis é recusado; o valor fora vira `outro`, que o núcleo conta e deixa de fora |
| `hora` | `iso` (padrão), `unix_s`, `unix_ms` ou `unix_ns` |
| `superficie` | `{fixa: <superfície>}` ou `{valores: {<valor do campo>: <superfície>}}` (este pede `campos.superficie`) |

Registro sem sessão é de outro sinal e fica de fora; com sessão e sem hora legível, a leitura falha alto. Nenhuma mensagem de erro leva valor de campo: só a chave, o arquivo e a linha. Uma sessão que não é de uma pessoa só sai sem identidade, e a coleta a deixa de fora. Os campos de pessoa são olhados juntos: duas pessoas no mesmo campo, duas em campos diferentes sem um registro que as ligue (a A em um campo e a B só no outro), ou a fala da pessoa sem nenhum campo de pessoa. O registro sem campo de pessoa que não é a fala da pessoa (a resposta da IA, a ferramenta) fica na sessão do dono.

### A configuração da telemetria

Na configuração do job, a chave `telemetria` (ou um arquivo JSON com ela, o parâmetro `telemetria` do job):

| Chave | O que é |
|---|---|
| `adaptador` | o nome de um arquivo de `plataforma/monitoramento/adaptadores/` |
| `parametros` | os argumentos do adaptador (a pasta, os **nomes** das variáveis da credencial, `var_*`). Um parâmetro com cara de segredo (token, senha, chave, credential, auth, pwd, pass, dsn, salt, cookie, pat...) que não comece por `var_` recusa a configuração, sem dizer o valor; o valor de um `var_*` tem de ser um nome de variável (letras, números e `_`), nunca o segredo |
| `mapeamento` | só do `generico`, e nele obrigatório: o `mapeamento-telemetria/1`, inline ou num arquivo (o caminho relativo parte da pasta do arquivo da configuração) |

E a chave `idioma` da configuração (`pt` no padrão; `en` aceito, com volta ao `pt` no texto que ainda não tem tradução) escolhe o arquivo de `textos/` das mensagens que uma pessoa ou a empresa leem.

Com a `telemetria` e o cadastro, o job monta a fonte (`fontes/configuracao.montar`), lista as sessões de cada identidade do cadastro (com as `outras`) e busca só essas. A telemetria sem o cadastro não liga: sem cadastro, nada é coletado. A fonte é montada na parte da coleta, depois do cadastro e do expurgo: a configuração recusada (ou o mapeamento que não se lê) falha só a coleta (`falhas.coleta`, só o tipo do erro), e o cadastro, o apagar e o expurgo rodam. **O sal** do pseudônimo é lido sempre que há pessoa a pseudonimizar (o cadastro ou a prática); sem ele, o cadastro fecha e nada é coletado.

### `sonda-texto/1`: a prova de que o texto vem

`fontes/sonda.sondar(monitor, identidade, inicio, fim, idioma)` lê até 5 sessões da pessoa e confere se vêm **as duas** falas: a da pessoa e a resposta da IA. Devolve `{esquema, ok, fala_da_pessoa, resposta_da_ia, sessoes_lidas, superficie, ligar, mensagem}`: as duas falas dizem o que veio, e `ligar`, qual opção da telemetria ligar, pela superfície, lida do perfil do assistente (`opcoes_de_conteudo`; a superfície fora do perfil leva as de todas; sem opção no perfil, `ligar` vem vazio e a mensagem diz só que falta ligar o texto); a `mensagem` vem dos textos, no idioma da configuração. Nunca leva o texto da conversa nem a identidade.

## Os perfis (fase 3 do framework)

O núcleo não tem nome de ferramenta, de superfície de produto nem de plugin. Vêm de dois arquivos em `perfis/`, lidos na primeira vez que se usam (`contrato.perfil`), e trocáveis por `contrato.usar_perfis`:

**`perfil-assistente/1`** (`perfis/assistente.json`, o do Claude):

| Chave | O que é |
|---|---|
| `superficies` | as superfícies do assistente; o núcleo soma `outra` e `sintetico` |
| `ferramentas` | `{leitura, gravacao, envio, delegacao}`, cada uma a lista dos nomes. O efeito é conferido nessa ordem: gravação, delegação, envio, leitura; o nome fora de todas é `execucao` (na dúvida, tem efeito) |
| `envio_por_nome` | `{prefixo, contem}`: a ferramenta com o prefixo e uma das palavras no nome é envio |
| `campos` | `{arquivo, conteudo}`: os campos da entrada da ferramenta com o nome do arquivo e com o que ela grava ou envia |
| `opcoes_de_conteudo` | opcional: `{fala_da_pessoa, resposta_da_ia}`, cada um `{superfície do perfil: [opção]}`, o que ligar na telemetria do assistente para o texto vir (a sonda do texto lê daqui), mais uma `descricao` com as fontes |

Quem lê o perfil do assistente, além do `contrato` e do `juiz_pessoas`: o `juiz_comum._teto` (a `delegacao`: o pedido ao subagente vai com o teto da fala), a `descoberta` (as ferramentas que só leem, `leitura` menos as de gravação, delegação e envio, e os `campos.arquivo`: o resultado da leitura de um arquivo que a pessoa nomeou conta como dela), a sonda do texto (`opcoes_de_conteudo`) e o sintético (a superfície fora do perfil sai `outra`). Uma guarda (`test_m26_perfis.Guarda`) recusa nome do perfil em todo `.py` do módulo fora de `adaptadores/`, com as exceções listadas e o motivo de cada uma.

**`perfil-consumidor/1`** (`perfis/consumidor.json`, o do BEP):

| Chave | O que é |
|---|---|
| `prefixo` | o prefixo das skills do plugin (`<plugin>:`); o comando digitado é `/<prefixo><skill>` |
| `etapas` | `{skill: etapa de 1 a 6}` (a tabela da D84, acima) |
| `retomar` | a skill que zera a etapa, ou nulo |
| `agente_juiz` | o agente que o modo de sessão do juiz de pessoas manda abrir, ou nulo |

Sem consumidor (`usar_perfis(consumidor=False)`), nenhum evento tem etapa. Os nomes antigos (`contrato.SUPERFICIES`, `ETAPA_DA_SKILL`, `RETOMAR`, `PREFIXO_BEP`, `COMANDO_BEP`; `juiz_pessoas.SO_LEITURA`, `GRAVA`, `ENVIA`, `DELEGA`, `CAMPOS_DE_ARQUIVO`, `CAMPOS_DE_CONTEUDO`) seguem como atributos, calculados dos perfis; com os perfis padrão, os valores são os de antes, e o `consolidado-pessoa/1` e o `conversa/2` de antes continuam aceitos. Perfil fora do formato é recusado (`PerfilRecusado`) dizendo o campo, nunca o valor.

**Toda cópia do módulo leva `perfis/`** ao lado do `contrato.py` (`contrato.ARQUIVOS_DOS_PERFIS`), inclusive a cópia que o pacote de um plugin consumidor leva: não há padrão embutido, de propósito, porque os nomes voltariam ao núcleo. Sem o arquivo, o primeiro uso falha alto (`PerfilRecusado`, dizendo `perfis/<qual>.json`). Um teste (`test_m26_perfis.Copia`) monta as peças do pacote numa pasta à parte e prova os dois lados.

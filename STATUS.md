# Estado da construção

**Última atualização:** 2026-11-25, a crítica da fase 7 e as correções na `construcao`, com as tabelas e as colunas em inglês; a fase 8 (o teste na Instalação de teste, com o dono do produto) é a próxima.

## Onde está

- **Branch:** `construcao`, a partir da `main` (o histórico extraído do `techindicium/bep`, branch `fatia-15`, commit 1a9a872, por `git filter-repo`).
- **Remoto:** `techindicium/behaviors-framework` (privado; criado como behaviors-pessoas e renomeado em 2026-11-25). A `main` só recebe por PR, mesclado pelo dono do produto.
- **Suíte:** 1085 testes, OK (Python 3.13, Windows), com as correções da fase 7 e os nomes em inglês.
- **Pasta local:** `behaviors-framework/` (renomeada da `behaviors-pessoas/` em 2026-11-25).

## As fases

| Fase | O quê | Estado |
|---|---|---|
| 1 | Inventário | feita (fora deste repositório, na pasta de construção do BEP) |
| 2 | Extração, local, suíte verde | **feita**, no GitHub |
| 3 | Adaptadores de telemetria agnósticos e o genérico por mapeamento | **feita**; a telemetria real fica na fase 8 |
| 4 | O modelo pela conta da empresa, com o modo de sessão e o custo por rodada | **feita**; a prova real fica na fase 8 |
| 5 | Skills `configure` (8 passos, terminando na verificação) e `build-behavior` | **feita**; a verificação real fica na fase 8 |
| 6 | O painel no assistente de dados, com as consultas prontas | **feita**; a ligação ao vivo fica para a fase 8 |
| 7 | Crítica adversarial por outra sessão (pedido abaixo) | **feita**: 0 bloqueantes, 12 importantes e 32 menores, corrigidos (seção abaixo) |
| 8 | O teste na Instalação de teste, com o dono do produto | a fazer |

## O que a fase 2 fez

- `platform/people/judge_common.py`: as seis peças puras do juiz de conduta do BEP (`fold_verdicts`, `visible_text`, `event_lines`, `chunks`, `_is_whole_event`, `MIN_LITERAL_EXCERPT`), copiadas sem mudança do commit 1a9a872. O BEP pode conferir a paridade pelo hash das funções.
- O módulo não importa nada do BEP; uma guarda nos testes (`test_m26_guardas_modulo`) recusa o import.
- Os testes que eram do lado do BEP (a conferência do pedido no registro, os textos do plugin, o pacote) saíram e ficam no BEP.
- `references/agent-behavior/`: a cópia da especificação (`especificacao/ORIGEM.md`), o validador com os testes, os filtros de entrada (`entry-filters.md`).
- `installation/GUIDE.md`: o guia do admin, recortado do guia do BEP, com a correção do segredo (o job lê o sal e o token do cofre).
- Os nomes de pessoas saíram da árvore; o histórico extraído ainda os tem nas mensagens e nos textos antigos.

## O que a fase 4 fez (2026-11-25, branch `f4-modelo`)

- **Uma interface, um adaptador por provedor** (`platform/people/model.py`): a chave `model` da configuração escolhe o `mode` (`session`, o padrão, ou `api`), o `provider` (o nome de `adapters/model_<provider>.py`), a `credential_variable` (o nome da variável de ambiente; o valor nunca vai na configuração), os `judges` (1 ou 4) e o `judge_token_budget`; o resto vai ao adaptador. `connect` monta o `Model` só no modo `api`, sem chamar nada.
  - `adapters/model_anthropic.py` (completado): a saída estruturada (`output_config.format`, ligada por padrão), o `esforco` opcional, o recuo e o cache do prefixo; versão da API e beta conferidos na referência de 2026-11-25;
  - `adapters/model_databricks.py` (novo): o Claude servido pela plataforma de dados, por HTTP com o token no `Authorization`, o endpoint da configuração e o `modelo` que vai à tabela de preços.
- **O juiz sem sessão** (`model_judge.py`, a pendência 2): a mesma pasta P do modo de sessão; o dossiê e os eventos vão inteiros na chamada, a resposta é só o JSON (com o esquema do `person-judgment/1`), conferida pela mesma `validate_file` (o trecho literal no evento, a cláusula, o motivo do `na`), com uma volta de correção e a segunda leitura. A exportação do `person-consolidated/1` por P saiu do `run.py` para cá (o job não importa o medidor).
- **No job** (`job.py`, só o modelo e o custo): no modo `api`, as conversas que a coleta guardou e que ainda não estão na tabela com o par de versões vão ao juiz, até o orçamento; as consolidadas entram como a fonte `juiz` (incremental; nova em `fonte_carga`, na semântica e no `FORMAT.md`), e o uso vai ao total do mês na etapa `juiz` do `capacitacao_carga_custo`. A conversa em `conversation/1` vira `conversation/2` com a máscara da coleta e o contexto `desconhecido`; a que não fica válida fica de fora, sem chamada. Os agentes cegos da descoberta usam o mesmo modelo. No modo `sessao`, nada muda.
- **Os textos de saída** num lugar só: `platform/people/texts/pt.json` (as mensagens da configuração do modelo e a linha do idioma do `achado`), e a chave `language` da configuração (`pt`, padrão; `en` aceito, cai no `pt` sem a tradução).
- **Testes** com o transporte dublê, sem rede: `test_m26_modelo.py`, `test_m26_modelo_juiz.py` e `test_m26_job_juiz.py` (o token nunca no erro, no resumo nem na saída; a resposta fora do esquema e a citação fora do evento recusadas; o custo somado certo).
- **As correções da crítica da fase 4:**
  - a marca `nao_terminou.txt` guarda o par (`versao_juiz`, `versao_catalogo`) e só vale com o par da rodada e fora do `rejulgar` (`model_judge.mark_is_valid`); a marca antiga, sem o par, não vale. Antes, a conversa marcada nunca voltava ao juiz, nem com o catálogo novo;
  - os agentes cegos da descoberta pedem a saída com esquema (`discovery.stage_schema`: o observador, o cético, o classificador e o juntar, com os campos que os `erros_*` conferem); os `erros_*` continuam conferindo depois. Teste da carga só com a configuração `api` (sem `modelo` dado), pelo dublê do `_enviar_urllib`: o esquema em cada pedido e o uso na etapa `descoberta`;
  - achado no caminho: a descoberta chama sem sistema, e o adaptador do serviço mandava o bloco de texto vazio (com o cache), que o serviço recusa; agora o corpo vai sem `system` (e, no da plataforma de dados, sem a mensagem de sistema).

**TO_CONFIRM na fase 8:**
- que o serviço aceita os esquemas da descoberta como saída estruturada (o `anyOf` com nulo e os `enum`), na primeira chamada real;
- a primeira chamada real à Messages API (a versão `2026-10-21`, o beta do recuo e o `claude-sonnet-5-5`), com o OK do dono do produto;
- no Claude servido pela plataforma de dados: o formato da resposta (o `content` em texto ou em blocos, os campos de cache no `usage`) e se o `response_format` é aceito (desligado por padrão); o preço (a cobrança da plataforma não é o preço de API da tabela `prices/1`: o custo calculado é estimativa);
- o `en.json` dos textos (a tradução vem depois da validação);
- o `contexto_bep` das conversas da telemetria (hoje `desconhecido`) e o `degrau` (nulo).

## O que a fase 5 fez (2026-11-25, branch `f5-skills`)

- **A chave dos textos individuais** (`individual_texts`, decisão 4): ligada por padrão; desligada, a `evidencia` e a `justificativa` saem nulas na `pessoa_ocorrencia` e na `descoberta_ocorrencia`, e o que já estava gravado vira nulo na rodada (`people_tables.without_texts`, `ALL_TEXTS`; `job.py`; `discovery.consolidate`). No bundle, `--individual-texts` e a variável `individual_texts`.
- **O idioma das saídas:** a chave `language` (`pt`, o padrão, ou `en`, que cai no `pt`). Os textos que o código monta moram em `platform/people/texts/pt.json` (`texts.py`). No bundle, `--language`.
- **O estado `candidato`** (pendência 4, resolvida): o validador ganhou o modo `--candidate` (aceita `TO_CONFIRM`, cobra o esqueleto do catálogo); o `catalog.STATUSES` aceita `candidato`, que nunca entra no `load` nem nas duas versões (`JUDGED_STATUSES`); `catalog.candidate_errors`.
- **A descoberta fala Agent Behavior** (decisão 7): o observador recebe só o modelo vazio (`agents/behavior-template.md`) e devolve rascunhos `estado: candidato`; o cético os confere campo a campo; o classificador recebe o rascunho do candidato e o de cada grupo e pode devolver o consolidado (`consolidate_draft`). O rascunho fora do formato não entra (`recusado_por_formato`). A máscara, os termos e a cópia valem no texto inteiro do rascunho. O formato de antes (o do fecho do BEP) continua aceito e sai escrito no modelo. O rascunho do grupo (`behavior_draft`) nasce `candidato`, com as formas encontradas no fim.
- **A skill `configure`** (`skills/configure/`): os oito passos e a verificação; o `scripts/verify.py` (`check`, `for-job`, `verify`, `close`) confere a configuração (`people-config/1`; o exemplo em `assets/`, a de verdade em `installation/local/`, fora do git), recusa o valor que parece segredo e roda a verificação sintética de ponta a ponta (as sessões, a sonda do texto, a máscara e o juiz de demonstração, ou o da sessão).
- **A skill `build-behavior`** (`skills/build-behavior/`): da proposta ou do candidato promovido ao catálogo, pelos sete filtros, até `calibrating`.
- **Fora do escopo, a menor mudança:** `adapters/databricks_job.py` e `installation/example-databricks/databricks.yml` (os dois parâmetros novos e, na crítica, o `--forbidden-terms`); a guarda do Python 3.9 passou a ler `skills/`; na crítica, também `installation/GUIDE.md` (uma linha) e `references/agent-behavior/validator/validate_behaviors.py` (os dois códigos do modo candidato).
- **Testes novos:** `test_f5_textos_individuais` (12), `test_f5_candidato` (11), `test_f5_descoberta_rascunho` (16), `test_f5_configurar` (17), `test_f5_construir_behavior` (5).
- **A crítica da fase 5** (quatro achados; três corrigidos, um recusado):
  - **o rascunho sem texto fora do esqueleto** (bloqueante): o modo candidato do validador recusa a chave de topo fora de `name`, `description` e `metadata` (`candidate-key-unknown`) e o cabeçalho fora do título e do esqueleto (`candidate-heading-unknown`; depois da `## Calibração`, só os do catálogo e o das formas). O rascunho dos agentes tem só as seções do modelo. Por defesa, o `draft_texts` lê também os cabeçalhos e todo valor livre do frontmatter;
  - **o `for-job`** leva ao job o schema, o escopo do cofre, a chave do sal e os termos proibidos, estes por um arquivo `forbidden-terms/1` fora do git (`mask.terms_file_in_job`; no ponto de entrada do job, `--forbidden-terms`, que vai a `config['discovery']`). Com o schema, o cofre, a chave do sal ou o arquivo dos termos em aberto, não monta nada e sai com 2; com outro campo em aberto, sai com 2;
  - **o grupo mínimo:** diferente do `aggregates.K` é erro, e não aviso (sai o `avisos`);
  - **recusado: o `BEHAVIOR.md` do catálogo ao classificador.** O pedido do classificador continua com o resumo da 3e-r3 (`name`, intenção e `from_other_behavior`). A 3e-r3 é decisão da orquestradora, medida com o modelo (na r2b, os Limites inteiros no pedido mandaram ao `novo` atos que o catálogo cobre) e presa no `test_m26_descoberta.test_3e_r3_o_classificador_decide_pelo_assunto`, que exige essas três chaves e nenhum "Não viola" nem "Fora de escopo" no pedido. Mudar o pedido sem medir com o modelo (que esta fase não chama) seria contradizer a decisão às cegas. Fica para a orquestradora (abaixo).
- **Testes da crítica:** `test_f5_candidato` (12), `test_f5_descoberta_rascunho` (19), `test_f5_configurar` (21), `test_f5_textos_individuais` (12, com o bundle e o `--forbidden-terms`).

### TO_CONFIRM da fase 5 para a fase 8

- ~~A fonte real na verificação, o juiz pela conta da empresa, o painel, o cadastro por arquivo e o sal do cofre no job~~: ligados na junção (abaixo, "A junção das fases 3 a 6"). O que falta deles é a prova real, na fase 8.
- **O grupo mínimo:** fixo em 5 (`aggregates.K`); a configuração só aceita 5. Um mínimo maior pede que o job o leia (os agregados e a supressão), com o teste de que um grupo de 6 com mínimo 10 sai suprimido.
- **Os arquivos do volume:** o `for-job` monta o conteúdo dos termos, da telemetria e do modelo; gravá-los no lugar que o job lê, e copiar o cadastro, é do admin, na implantação.
- **O `en.json`:** a chave `idioma: en` é aceita e cai no `pt`; falta a tradução.
- **O classificador e o catálogo (decisão da orquestradora):** a decisão 7 pede "rascunho com `BEHAVIOR.md`, no mesmo formato"; a 3e-r3 tirou do pedido tudo menos a intenção e os "Fora daqui"/"Não é daqui". A saída proposta, sem reabrir a 3e-r3: dar a cada behavior do catálogo um recorte no formato (o cabeçalho, a Intenção, a Decisão só com o `sim` e o `não`, e os Limites só com os "Fora daqui" e "Não é daqui"), sem o `na`, os "Não viola" e o "Fora de escopo". Só entra medido com o modelo (as rodadas da 3e), e com o `test_3e_r3` revisto pela orquestradora.
- **O rascunho consolidado** mantém o `name`, o `parece` e o `risco_tipo` do grupo; o título publicado do grupo não muda com ele.
- **Os títulos em inglês dos candidatos:** o `titles.json` aceita o título de um candidato, mas a `versao_catalogo` lê o arquivo inteiro: pôr o título antes da promoção muda a versão.
- **A medição da descoberta com o modelo de verdade:** o formato novo do observador só foi provado com respostas escritas à mão.

## Decisão de 2026-11-25: o módulo sai sem consentimento

O dono do produto decidiu: "o consentimento pode ser retirado do frame, não vamos precisar dele". O que mudou:
- **o cadastro** deixou de ser de aceites: cada pessoa tem `{identity, other_identities, team_id, since, erase}`. O `since` (opcional) corta a coleta, a prática e o fecho; sem ele, não há corte. O `erase` leva o dia do pedido, que entra no `request_id` no lugar do `revogado_em`. O expurgo e a prova não mudaram;
- **o contrato** `person-consolidated/1`: o `aceite_ref` ficou opcional e é ignorado (só o formato é conferido). O `run.py` e o sintético não o gravam mais;
- **as tabelas mudam de colunas:**
  - `pessoa`: saem `aceite_estado`, `aceite_versao_termo`, `aceite_ref`, `aceite_em` e `revogado_em`; entra `observada_desde` (o dia do `desde`, ou nulo). Quem pediu para apagar não tem linha;
  - `capacitacao_cobertura`: `pessoas_com_aceite` vira `pessoas_no_cadastro`;
  - `capacitacao_carga_recusada`: os motivos `sem_aceite` e `antes_do_aceite` viram `not_in_roster` e `before_start`;
- **a tabela já criada** com as colunas antigas faz o job falhar sem apagar nada (as duas estão em `VERSOES_ANTERIORES`). Recriar é com o OK do dono do produto;
- **a prática:** saiu o parâmetro `pratica_aceite` do job e do bundle;
- **o juiz de pessoas:** o `--desde` é o início da observação; sem ele, a conversa é julgada. A linha impressa quando a conversa é de antes passou de `ANTES_DO_ACEITE` a `ANTES_DO_INICIO`: o lado do BEP que lê essa linha precisa acompanhar.

## O que a fase 3 fez (2026-11-25, branch `f3-telemetria`)

- **As duas operações em todo adaptador** (`platform/monitoring/interface.py`): `list_user_sessions(identity, start, end)` e `fetch_records(claude_session, start, end, surface)`; `lists_by_user(source)` diz se o adaptador lista por pessoa. Um teste confere as duas em todos.
- **Os adaptadores** (cada um cita no topo a documentação oficial do formato e diz que o texto só vem com a opção de log do prompt ligada):
  - `otlp_file.py` (novo): a exportação OpenTelemetry em arquivo, logs OTLP em JSON, como a telemetria do Claude Code e do Cowork emite;
  - `generic.py` (novo): qualquer JSON/JSONL numa pasta, guiado pelo `telemetry-mapping/1` (onde estão os eventos, a sessão, a pessoa, o papel pessoa/IA/ferramenta, o texto e a hora);
  - o de rastreamento de modelos ficou, com a listagem por `userId` (não confirmada numa conta real).
- **A fonte pela configuração** (`sources/config.py`, pendência 3): a chave `telemetry` (`{adapter, params, mapping}`) monta a fonte; parâmetro com cara de segredo é recusado. O job (`job.run`) a usa quando não recebe fontes; na plataforma, `--roster` e `--telemetry` (JSON num volume) ligam a coleta, e a telemetria sem cadastro não liga (`roster.FileRoster`).
- **O sal** (pendência 1): lido sempre que há pessoa a pseudonimizar (o cadastro ou a prática); sem ele, o cadastro fecha e nada é coletado. Na plataforma, sai do cofre.
- **A sonda do texto** (`sources/probe.py`, `text-probe/1`): lê até 5 sessões de uma pessoa e confere se vêm a fala da pessoa e a resposta da IA; sem as duas, diz qual opção ligar, pelo perfil do assistente (no do Claude: no Code, `OTEL_LOG_USER_PROMPTS=1` e `OTEL_LOG_ASSISTANT_RESPONSES=1`; no Cowork, `otlpContentCapture`). Nunca leva texto nem identidade.
- **Os textos num lugar só** (`texts.py`, `texts/pt.json`), com a chave `language` da configuração (`pt` no padrão; `en` aceito, volta ao `pt` sem tradução). Hoje, só os da telemetria (configuração e sonda).
- **Os nomes fora do núcleo** (pendência 6): os perfis `profiles/assistant.json` (`assistant-profile/1`: superfícies e efeito de cada ferramenta) e `profiles/consumer.json` (`consumer-profile/1`: o prefixo, as etapas, a skill que zera e o agente juiz). O `contrato` e o `juiz_pessoas` os leem; os nomes antigos seguem como atributos, com os mesmos valores, e o `person-consolidated/1` de antes continua aceito. O `job.main` troca o `--sqlite` por `--destination <adaptador>:<arquivo>`. Uma guarda (`test_m26_perfis`) recusa nome do perfil nas constantes do núcleo.
- **Formatos** no `platform/people/FORMAT.md` ("A telemetria" e "Os perfis"); o `GUIDE.md` (§1 e §5) e o bundle de exemplo (parâmetros `cadastro` e `telemetria`) acompanham. Nenhuma tabela nem coluna nova.

### Correções da crítica da fase 3 (2026-11-25)

- **A telemetria recusada falha só a coleta.** O job monta a fonte na parte da coleta, depois do cadastro e do `clear_pending`; a configuração recusada ou o mapeamento ilegível vira `falhas.coleta` (só o tipo), e o apagar e o expurgo rodam (teste: `test_o_apagar_roda_com_a_telemetria_recusada`). O idioma fora da lista ainda recusa a rodada inteira (é da configuração, não da telemetria).
- **As opções de conteúdo da telemetria saíram da sonda** para o perfil do assistente (`opcoes_de_conteudo`, por lado e por superfície). Sem a opção no perfil, a sonda não inventa: `ligar` vazio e a mensagem `telemetry.probe.no_option_in_profile`.
- **O resto da pendência 6:** o `judge_common._teto` lê a delegação do perfil (a única diferença das linhas copiadas do BEP; o import do `contrato` é dentro da função, para o catálogo seguir usando o arquivo sem o perfil); a `descoberta` lê as ferramentas que só leem e os campos de arquivo do perfil (no padrão, o resultado de um `Grep` ou `Glob` sobre um arquivo que a pessoa nomeou passa a contar como dela, além do `Read`); o sintético põe `outra` na superfície fora do perfil.
- **A guarda** (`test_m26_perfis.Guarda`) olha todo `.py` de `platform/people/` menos `adapters/`, inclusive `sources/`, e pega também as opções de conteúdo. As exceções ficam listadas com o motivo (a lista `PRODUTOS` da máscara, as etapas do funil no painel, o `SUPERFICIES` do sintético, o `run.py`); uma exceção que some do código faz o teste falhar.
- **Os perfis sem padrão embutido** (recusado, de propósito: os nomes voltariam ao núcleo). No lugar: `contract.ARQUIVOS_DOS_PERFIS` diz o que toda cópia leva, a falta falha alto dizendo `profiles/<qual>.json`, e `test_m26_perfis.Copia` monta as peças do pacote numa pasta à parte e prova os dois lados.

### TO_CONFIRM para a fase 8 (com o dono do produto, na Instalação de teste)

- O destino real da telemetria da Instalação (arquivo OTLP num volume, outro coletor com o `generic`, ou o de rastreamento) e o mapeamento dele.
- Se a telemetria real traz as duas falas com as opções ligadas: rodar a sonda numa sessão de teste do dono do produto.
- Qual atributo identifica a pessoa na telemetria real (`user.email`, `user.account_uuid`...) e se casa com a `identity` do cadastro.
- O de rastreamento de modelos: o filtro por `userId` e o `sessionId` numa conta real.
- O nome da skill no evento do Cowork (o `bep:<skill>` só está confirmado no Code).
- **Decisão do BEP:** o pacote precisa levar `profiles/assistant.json` e `profiles/consumer.json` ao lado do `contract.py` (`contract.PROFILE_FILES`; a lista fechada da D76 ganha os dois JSON). Sem eles, o modo de sessão do juiz de pessoas para com `ProfileRejected`. A mudança da lista da D76 tem de ser registrada no BEP.
- **Paridade do `juiz_comum` com o `juiz.py` do BEP:** o `_teto` difere da origem (lê a delegação do perfil). A conferência por hash do BEP deixa o `_teto` de fora, ou compara o resultado.
- O `run.py` (o leitor do Code e o modo de sessão do juiz) ainda tem o comando `/bep:` numa expressão própria, o `"code"` e o `"Skill"`, e lê o prefixo do perfil sem tratar a falta de consumidor: fase 4 (o modo de sessão). Estão nas exceções da guarda.
- O painel (`training_dashboard.py`) tem as etapas do funil do BEP (`projeto_funil`, D107) como chaves: fase 6. Está nas exceções da guarda.
- No ponto de entrada da plataforma (`databricks_job.connect_collection`), o arquivo da telemetria que nem se lê como JSON ainda para a rodada antes do job ("ligar a coleta"); o mapeamento ilegível e a configuração fora do formato já falham só a coleta. Ler o arquivo dentro da coleta é ajuste pequeno, se o dono do produto quiser.

## O que a fase 6 fez (2026-11-25, branch `f6-painel`)

O painel c1 dos behaviors, pronto para o Claude Data (`dashboard/`, com o passo a passo no `dashboard/README.md`). Nada foi certificado nem compartilhado.
- **As consultas** (`dashboard/queries/`, SQL padrão, `{catalog}.{schema}` e filtros `{{name}}`):
  - dez agregadas, uma por visual, sobre a prática, a cobertura, o catálogo, o custo e a descoberta sem pessoa. Nenhuma agrega nem faz conta: a célula sai como a tabela a publicou, com a supressão e o motivo;
  - duas individuais, os trechos de um behavior e de um shadow behavior. Elas exigem o grupo de leitura individual, não devolvem pessoa, conversa, time nem dia, e só trazem trecho com 5 pessoas distintas ou mais com trecho (a linha sem trecho sai antes da conta). Não se certificam nem se compartilham ao vivo, e não entram no registro de acessos, que é da leitura do individual de uma pessoa: o detalhe até o trecho fica no framework pela decisão do produto de 2026-11-25 (opção c), e a semântica da `pessoa_ocorrencia` e da `descoberta_ocorrencia` descreve as duas leituras.
- **O manifesto** `dashboard/queries.json` prende cada filtro com um padrão.
- **O dialeto** da plataforma do exemplo fica em `installation/example-databricks/dashboard-dialect.json` (hoje, só o `LIMIT`).
- **O HTML** `dashboard/c1-behaviors.html` tem o desenho do protótipo, as colunas reais e dados fictícios embutidos, sem rede e sem `innerHTML`.
- **O `dashboard/build.py`** gera os blocos, confere se estão em dia (`verify`) e grava as consultas com os nomes da Instalação (`queries`).
- **Os textos:** os rótulos e os títulos das consultas ficam num lugar só, `platform/people/texts/pt.json` (seções `dashboard` e `dashboard_queries`). É o primeiro arquivo de textos do módulo; o das skills (fase 5) entra no mesmo arquivo.
- **Os testes:** `testes/test_painel_claude_data.py` (40).
  - As consultas citam só tabelas e colunas da semântica e rodam num banco de teste.
  - Nada soma faixa nem lê versão antiga de tabela.
  - O HTML não usa rede e está em dia com o `build.py`.
- **O núcleo:** não mudou. Entrou a pasta `platform/people/texts/`, e a descrição da `pessoa_ocorrencia` e da `descoberta_ocorrencia` (`semantics/individual.json`) passou a dizer as duas leituras (muda a versão da semântica).
- **Depois da crítica da fase 6:** o mínimo de 5 pessoas das consultas 10 e 11 contava também as linhas sem trecho, e os trechos podiam ser de uma pessoa só. O filtro passou para antes da conta, com testes do caso "4 sem trecho e 1 com trecho".

**TO_CONFIRM para a fase 8:**
- a ligação ao vivo no Claude Data: o conector, a forma de cada chamada e a regra de cada filtro. O HTML isola isso na função `consulta()`;
- o dialeto na plataforma de teste: o `DATE '...'` e o nome em três partes, ainda não provados;
- a conta que compartilha o painel: ela tem de ler só as tabelas da empresa, porque o resultado ao vivo roda com o acesso dela;
- os limiares do painel (50% no tracejado, 60% para "ponto forte", queda de 8 pontos para "atenção"), que vêm do protótipo;
- o mínimo de 5 pessoas para os trechos, escolhido nesta fase;
- quem lê os trechos e se a leitura fica registrada: pela opção c, o detalhe até o trecho fica no framework e basta o grupo de leitura individual. Se o dono do produto quiser o registro também desta leitura, é uma peça que grave antes de rodar e uma coluna nova no registro, sem pessoa;
- a chave dos textos individuais (ligada aqui, desligada no BEP), que ainda não existe no núcleo. Com os textos desligados, as duas consultas devolvem nada;
- "Concordo" e "Discordo" sobre um trecho, que saíram por falta de tabela;
- os nomes dos times na Instalação;
- a chave `language` da configuração, que o `build.py` ainda não lê (ele recebe `--language`), e o `en.json`, que falta;
- com os dados reais, os 10 behaviors estão em calibração, e o painel mostra "cal." em toda célula de prática.

## A junção das fases 3 a 6 (2026-11-25, branch `integracao-3a6`)

As pontas que a fase 5 deixou esperando as fases 3, 4 e 6, ligadas:
- **Um formato só da configuração** (`people-config/1`, sem mudar o número, porque nenhuma Instalação a usou ainda): a seção `telemetry` é a que o job lê (`{adapter, params, mapping}`, conferida por `sources/config.check` e, no genérico, pelo `telemetry-mapping/1`); o `where` e o `access` foram para `telemetry_origin`. A seção `model` é a do `model.check_config` (e o adaptador do provedor é montado, sem chamar nada); o nome da chave da credencial no cofre foi para `platform.model_key`. Novos: `roster.file` (a cópia local da lista, para a verificação) e `job.files` (`roster`, `telemetry`, `model`: os caminhos no volume, cobrados só com a coleta ou o modo `api` ligados).
- **`verify --real`:** monta a fonte pela seção `telemetry`, escolhe a primeira pessoa do `roster.file` sem pedido de apagar (ou `--identity`), roda a sonda do texto (`sources/probe.probe`), coleta uma conversa fechada pela fonte `telemetria` (só essa pessoa na `IdentityLink`), confere a máscara e julga. O sal é novo a cada verificação e não sai dela. A identidade nunca vai à saída.
- **`verify --judge api`:** o juiz sem sessão (`model_judge.judge_conversation`) pelo `model.connect` da seção `modelo`, sobre a conversa mascarada (a de demonstração ou a real). Sem a credencial na variável, para no passo 3 sem chamar nada; a resposta fora do formato para no passo 3.
- **`for-job`:** leva `--roster`, `--telemetry`, `--model` e `--model-key` (só quando ligados) e devolve o conteúdo do `telemetry_file` (com o mapeamento do genérico dentro) e do `model_file`; do cadastro, só o caminho e o de onde copiar (tem identidades). Com um caminho ou a chave do modelo em aberto, não monta.
- **O ponto de entrada do job** (`databricks_job.py`): `--model` (o JSON da seção `modelo` num volume) e `--model-key`. No modo `api`, a credencial sai do cofre e fica na variável que a configuração nomeia só durante a carga (sai no `finally`, também na falha); faltando o cofre ou com a configuração errada, `ligar o modelo: ValueError` antes de rodar. No modo `session`, o cofre não é lido.
- **O bundle de exemplo:** as variáveis `roster`, `telemetry`, `model` e `model_key`, de padrão vazio. As duas primeiras viram o padrão dos parâmetros da rodada (a rodada do horário coleta sem `--params`). O horário continua pausado. A guarda do bundle (`test_m26_guardas_modulo`) aceita o `model_key` com as regras das outras chaves do cofre.
- **Achado:** no genérico sem a `superficie` no mapeamento, a conversa coletada não vira `conversation/2` e sai calada do juiz (no job, também). O `check` passa a cobrá-la no mapeamento inteiro, e a verificação diz onde olhar.
- **A skill, o guia e a referência da telemetria** acompanham (SKILL.md passos 3, 4, 5, 7, 8 e a verificação; GUIA §1 e §5).
- **Testes:** `test_juncao_configurar` (25: a verificação real com a exportação em arquivo e com o genérico, a sonda sem texto, a identidade fora, o juiz pelo dublê e pelo HTTP dublê do adaptador, o `for-job`, o ponto de entrada e o bundle); `test_f5_configurar` (21) no formato novo.

**TO_CONFIRM na fase 8 (da junção):**
- a verificação real com a telemetria da Instalação de teste e uma sessão do dono do produto (a janela padrão de 30 dias, a identidade da telemetria contra a do cadastro);
- a primeira `verify --judge api` real, com o OK do dono do produto (chama o modelo e tem custo);
- no `bundle validate`, o `${var.cadastro}` e o `${var.telemetria}` como padrão dos parâmetros do job;
- o mapeamento lido de arquivo (caminho) não é conferido pelo `check` (ele não lê arquivos); só o `for-job` e a verificação real o leem;
- a configuração de verdade em `installation/local/`, se já existir no formato da fase 5, precisa das seções novas.

## D122: a contagem por forma de cada shadow behavior (2026-11-25, branch `d122-forma`)

*Escrita com os nomes antigos. Desde a fase 7, a `descoberta_forma` e a `descoberta_variante` são uma tabela só, a `new_behavior_variation`, e a `descoberta_candidato` é a `new_behavior` (o de-para está no `platform/people/FORMAT.md`). O vazamento anotado no fim desta seção foi corrigido na fase 7.*

Decisão do dono do produto, pedida pela orquestradora do BEP (texto em `docs/02-decisoes-de-design.md` do BEP). Commits 73d493b e b5fb606.
- **A tabela publicada `descoberta_forma`** (18 tabelas no total): uma linha por grupo × forma × recorte (`mes`, ou `janela`, o total, que se distingue pelo `recorte`), com as ocorrências do sorteio, a % no grupo (só na janela), as pessoas em faixa e a supressão na escrita (`discovery.contar_formas`, chamada pela publicação e pela republicação do apagar). Sem pessoa, área, time, conversa nem ref. Camada semântica em pt e en.
- **O universo:** só os grupos `visible` ou `catalog_variation` com 3 pessoas ou mais; o grupo escondido, o promovido abaixo de 3 e o alerta não têm linha. A forma crítica do catálogo nunca tem linha, mas conta escondida na supressão (ela soma no total do grupo).
- **A supressão:** o `k` é `discovery.k_variations`, padrão 3 (só aceita 3 ou mais). A complementar (`aggregates._complement`, que ganhou o parâmetro `order`) roda entre as formas de cada lado (`parece`), entre as formas do grupo e entre os meses, até nada mudar.
- **Dois desvios da letra da D122, a favor da privacidade** (o teste de álgebra exata pegou os dois): a complementar também dentro de cada `parece`, porque a `descoberta_candidato` publica as ocorrências boas e más, que são somas exatas das formas de cada lado; e a forma com a janela escondida não tem linha por mês, porque os meses repartiriam um total que pode ser público.
- **O painel:** a consulta `07b_shadow_formas_contagem` e a contagem e a % de cada forma na seta do ranking e nas formas agrupadas do detalhe.
- **Testes:** `test_d122_descoberta_forma` (15, com k=3 e k=5): prova por álgebra exata (frações e posto) que nenhuma combinação das linhas publicadas, com o total, a soma boa e a soma má do grupo, fixa uma célula escondida que a `descoberta_candidato` sozinha já não fixasse; 60 grupos sorteados com semente fixa; e um teste que mostra que o checador pega o vazamento com a complementar desligada.

**TO_CONFIRM (dono do produto):**
- o `k` das formas: 3 (o recomendado) ou 5 (com 5, quase toda forma de um grupo de 3 a 4 pessoas fica oculta). O exemplo de implantação não tem variável para ele;
- o filtro dos trechos por forma (proposta da D122): não construído. É barato: a `descoberta_ocorrencia` já guarda a forma em `variation_id`; o filtro iria só no caminho restrito e só para forma publicada;
- **um vazamento anterior à D122:** quando uma forma é a única do seu lado (`parece`) num grupo, a contagem dela já sai na `descoberta_candidato` (as ocorrências boas ou más), mesmo abaixo de k; o mesmo pode valer para a forma crítica do catálogo. A tabela nova não piora isso. Corrigir pede mudar a `descoberta_candidato` (por exemplo, suprimir as ocorrências boas e más com a mesma regra).

## A crítica da fase 7 e as correções (2026-11-25)

A crítica (outra sessão, sobre cd45328) achou 0 bloqueantes, 12 importantes e 32 menores; a lista ficou fora do repositório. As correções vieram em cinco frentes, juntas na `crit-juncao` e depois na `construcao`. O dono do produto decidiu quatro pontos: reescrever o histórico (o nome do cliente e o dele saem), "limpar e atrasar" no apagar, a versão do catálogo só pelas regras e os nomes das tabelas e das colunas em inglês.

**O modelo (`crit-modelo`):**
- o uso cobrado nunca some: a resposta cortada ou recusada leva o uso na exceção, vai ao custo e ao orçamento, e a conversa fica marcada (`sem_fim`), sem voltar paga a toda carga; a resposta de tipo inesperado é recusada pela conferência, sem `TypeError`;
- a carga que para numa exceção guarda o uso do juiz e o da descoberta no total do mês;
- a conversa maior que o orçamento inteiro fica marcada (`maior_que_o_orcamento`) e não trava a fila;
- a `credential_variable` não aceita nome reservado nem, no job, nome que já existe no ambiente;
- o `orcamento_tokens_descoberta` chega ao job (arquivo do modelo ou `--discovery-budget`) e vale pela carga inteira.

**As skills e a telemetria (`crit-skills`):**
- a `mask.local_list` chega à verificação real e ao job (cópia no volume, `mask.local_list_in_job` → `--local-list`; o conteúdo não passa pela conversa); a verificação confere também a parte local do e-mail e as outras identidades;
- o `check` acha segredo em qualquer nível, inclusive em listas; o `for-job` não imprime nada com segredo; o núcleo confere mais nomes de segredo e o valor do `var_*`;
- a coleta tira a sessão duplicada antes do teto e das contagens; no genérico, o dono olha todos os campos de pessoa juntos, e a fala sem pessoa deixa a sessão sem dono;
- a máscara passa por `tool`, `name` e `agent` e troca o caminho no `source.uuid` por `ref-<n>`; a sonda usa as identidades e o `since` da coleta;
- o `--judge session` exige `--folder`, e o real com pasta avisa que a conversa ficou no disco; o validador recusa `## Variations found` (antes `## Formas encontradas`) fora do modo candidato.

**O painel, o catálogo e as guardas (`crit-painel`):**
- a `versao_catalogo` olha só a seção das regras comuns do `CATALOG.md` e cada `BEHAVIOR.md` sem o título;
- os nomes das dimensões que a pessoa lê estão no `CATALOG.md` e nos dois painéis; os textos do `training_dashboard.py` estão no `pt.json`;
- o "O que fazer agora" respeita os limiares (60%, 50%, 8 p.p.) e diz o que é da empresa; a lógica tem teste que roda no node;
- os trechos saem de 5 pessoas ou mais, no máximo 2 por pessoa, e o mês de referência é só o fim do mês;
- as guardas pegam nome de ferramenta e de fornecedor dentro de frase e em mais pastas e tipos de arquivo; uma guarda nova barra, pelo hash, o nome do dono do produto e o usuário local.

**A descoberta, as tabelas e o apagar (`crit-descoberta`):**
- a duplicata soma na variação que duplica (mesmo lado e mesmo risco); antes, cada conversa virava uma variação de uma pessoa, e a contagem nunca aparecia;
- a variação crítica do catálogo sai de todas as somas; a supressão conta pessoas distintas do sorteio; o lado com menos de k pessoas esconde os dois lados; a cobertura aplica o k às pessoas observadas;
- apagar, "limpar e atrasar": o apagar tira as linhas da pessoa e limpa o histórico das individuais e das derivadas (`PERSON_DERIVED`); nada se republica só pelo apagar; o mês fechado congela depois de `month_freeze_days` (padrão 7), e o mês aberto só se republica com conversa nova; o risco que fica está no `installation/GUIDE.md`.

**Os nomes (`crit-nomes`, decisão do dono do produto):**
- as 17 tabelas e as colunas em inglês, com o de-para no `platform/people/FORMAT.md` (por exemplo, `descoberta_candidato` → `new_behavior`, `pessoa_ocorrencia` → `person_behavior_observation`, `capacitacao_pratica` → `company_behavior_practice`, `parece` → `side` com `good` e `risky`);
- a `descoberta_variante` e a `descoberta_forma` viraram uma tabela só, a `new_behavior_variation`, com a mesma supressão; os meses fechados dela congelam como os agregados;
- no que a pessoa lê, o vocabulário é: behavior novo (o shadow behavior), variação, variação de um behavior do catálogo, bom e arriscado;
- os contratos de entrada e o estado restrito seguem em português, traduzidos na borda.

### TO_CONFIRM da fase 7

Com o dono do produto:
1. ~~**A versão da máscara.**~~ Subiu de 6 para 7 (o `fonte.uuid` e os três campos), sem dado real; o gabarito foi regenerado, e os rótulos continuam valendo. Na tradução (estágio 4), de 7 para 8: os marcadores e os tipos em inglês (`[person-N]`, `[credential]`, `[long-id]`, `[email]`, `[user]`, `[document]`, `[number]`; `credential`, `long_id`, `email`, `user`, `user_path`, `document`, `long_number`, `name`) e a máscara bilíngue (apresentação, saudação, rótulo e assinatura em inglês e em português; primeiros nomes ingleses; CPF sem pontuação com dígito verificador, RG, SSN, NINO, IBAN, IPv4, data de nascimento, JWT), com padrões portados do Command Centre (Apache 2.0; aviso no `NOTICE`). O gabarito foi regenerado só com a troca dos marcadores.
2. **Os rótulos de valor ainda em português** nos agregados (empresa, time, medido, em_calibracao), nos motivos de supressão e no `risk_type`: vão para o inglês na rodada da tradução (decidido).
3. **As tabelas antigas, em português,** continuam na plataforma de dados, porque o job do BEP (0.12.7) ainda grava nelas. Na fase 8, nesta ordem e cada passo com o OK do dono do produto: implantar o job deste repositório, criar as tabelas em inglês, apontar o BEP para ele e só então apagar as antigas.
4. **Os limiares** do "O que fazer agora" (60, 50, 8 p.p.), o limite de 2 trechos por pessoa e o `month_freeze_days` (7).

Na fase 8, com a Instalação de teste:
5. A taxa de falso alarme da conferência da lista local, com a lista real.
6. Se o job também confere o login da própria pessoa na conversa.
7. Como a exportação real grava a resposta da IA sem campo de pessoa (o genérico a deixa na sessão do dono).
8. Se o serviço manda o uso também na recusa e no filtro de conteúdo.
9. Os prefixos de variável reservados no ambiente do job.
10. O `DATE ... - INTERVAL '90' DAY` das consultas de trechos, provado só no sqlite.

Para depois:
11. O risco que fica no apagar: quem vê o painel antes e depois ainda compara, com a diferença misturada às conversas novas; o mês congelado guarda a soma com a pessoa; a versão antiga se lê pelo histórico até a retenção passar.
12. A "janela" da descoberta são todas as ocorrências guardadas, não 90 dias.
13. Levar aos perfis os nomes do assistente no núcleo do monitoramento (`telemetry.py`, `interface.py`, `fetch.py`, `usage.py`).
14. A camada semântica em inglês (só a `new_behavior_variation` tem o en), junto com o `en.json`.

## Pendências conhecidas (do inventário)

1. ~~**O sal só com cadastro.**~~ Resolvida na fase 3: lido sempre que há pessoa a pseudonimizar.
2. ~~**O modelo.**~~ Resolvida na fase 4 (`model_judge.py`: o dossiê inline e a resposta em JSON conferida).
3. ~~**As fontes.**~~ Resolvida na fase 3: os adaptadores listam as sessões de uma pessoa, e o job monta a fonte pela configuração.
4. ~~**O estado `candidato`.**~~ Resolvida na fase 5 (o modo candidato do validador, o `catalog.STATUSES` e a descoberta que devolve o rascunho nesse estado).
5. ~~**O painel.**~~ Resolvida na fase 6: o painel mostra só o que as tabelas têm, e cada diferença está em `dashboard/README.md`.
6. ~~**Nomes de ferramenta no núcleo.**~~ Resolvida na fase 3 (os perfis e o `--destination`; depois da crítica, também a sonda, o `juiz_comum` e a descoberta); o que sobra no `run.py` e no painel está no TO_CONFIRM acima e nas exceções da guarda.
7. **O `usage.py`** ficou no `monitoramento` (o BEP o usa preso a este repositório).
8. **A versão do catálogo** passou de `666c907b65c1` (a do BEP em 1a9a872) a `693704dcc6e4`: saiu a referência a uma pasta que não existe, no `person-checks-before-using`. O gabarito foi regerado, e os rótulos continuam valendo. Depois, de `693704dcc6e4` a `58f86448e65f` (2026-11-25): os títulos dos dez behaviors ficaram mais simples, em pt e en, por decisão do dono do produto ("Descreve o pedido" virou "Explica bem o que quer", e assim por diante; a tabela está no `CATALOG.md`). Os ids, as regras e os rótulos do gabarito não mudaram. Na fase 7, de `58f86448e65f` a `a5e0e0d35eb0`: a versão passou a olhar só as regras (decisão do dono do produto), e não mais os títulos, o `titles.json` nem as tabelas do `CATALOG.md`. Depois, de `a5e0e0d35eb0` a `dddbd75e623b`: o catálogo cita as tabelas com os nomes em inglês. O BEP passa a usar esta versão quando consumir o repositório.
9. **Os behaviors conduzidos precisam da etapa (pedido da orquestradora do BEP, 2026-11-26).** Na 0.12.9 do BEP, o `person-checks-before-using` passou a ser conduzido na etapa 5, como o `person-tests-before-reuse`; são 6 conduzidos. Quando a fonte não diz se a conversa é do BEP, ou não traz a etapa, esses 6 saem do retrato, e a dimensão verificar fica só com o aponta e o orienta. **Requisito do adaptador de telemetria:** cada conversa diz se é do BEP (sim ou não) e a etapa de cada evento, a partir das chamadas de skill; se a telemetria não der isso, o painel diz claramente que esses behaviors ficaram fora. Ao atualizar a cópia do catálogo pelo BEP, a versão passa a `eac57e61c929` (branch `m26-0129` do BEP, 1ddc272); fica para um passo próprio, fora da tradução.
10. **A tradução para inglês (2026-11-26, branch `traducao-ingles`).** Passos 1 e 2 feitos: comentários e docstrings do Python e a documentação humana (o `README.pt.md` guarda a versão em português), com a prova de que o código não mudou. O resto (prompts, catálogo, valores gravados, nomes públicos e arquivos que o BEP importa, chaves de configuração, SQL e HTML, este `STATUS.md`, o `meter/FORMAT.md`, os testes) espera decisão do dono do produto; a lista está no PR.

## O pedido da crítica adversarial (fase 7)

> Leia este repositório inteiro como adversária. Procure: dado real no git (nome, e-mail, valor, conversa) inclusive no histórico; o nome de uma ferramenta fora do adaptador dela; tabela sem camada semântica; caminho em que o sal ou um segredo apareça; caminho em que um texto sem máscara chegue ao juiz, à descoberta ou a uma tabela; supressão de grupo pequeno que se fure por soma ou por diferença entre versões; teste que passa sem provar o que diz. Para cada achado: arquivo e linha, o cenário que falha e a gravidade. Não corrija; devolva a lista.

**O que ler:** a branch `construcao` no `techindicium/behaviors-framework` (o commit está no aviso do dono do produto ao abrir a sessão), inteira, com o histórico (`git log -p`), a começar por este `STATUS.md`, o `README.md`, o `installation/GUIDE.md` e o `platform/people/FORMAT.md`. Rodar a suíte (`python -I -m unittest discover -s testes -t testes`) e o validador do catálogo é permitido; chamar rede, modelo ou a plataforma de dados não.

**Onde as fases 3 a 6 e a D122 pedem mais atenção:**
- **a telemetria** (`platform/monitoring/adapters/otlp_file.py` e `generic.py`, `platform/people/sources/config.py` e `probe.py`): um mapeamento ou um arquivo que traga texto sem máscara até o juiz, uma identidade que escape da `IdentityLink` (gente fora do cadastro), a sonda levando texto ou identidade na saída;
- **o modelo** (`model.py`, `model_judge.py`, `adapters/model_*.py`, a parte do juiz no `job.py`): a credencial em erro, log, resumo, teste ou corpo de pedido; o dossiê que vai ao modelo sem a máscara; a resposta do modelo aceita sem conferência; o custo que some numa falha;
- **as skills** (`skills/configure/scripts/verify.py`, os modos `--real` e `--judge api`, e o `for-job`): segredo ou identidade na saída; um valor que parece segredo e passa no `check`; o que o `for-job` devolve para gravar no volume;
- **a descoberta e a D122** (`discovery.py`, `contar_formas`, a `descoberta_forma`, a `descoberta_candidato`): o rascunho `candidato` com texto fora da máscara; a supressão das formas furada por soma entre formas, entre meses, entre os lados (`parece`) ou entre duas publicações (antes e depois de um apagar); o vazamento anterior anotado na seção da D122;
- **o painel** (`dashboard/queries/`, `c1-behaviors.html`, `build.py`): uma consulta agregada que leia tabela individual, ou que some faixa; os trechos com menos de 5 pessoas; o que a conta que compartilha o painel enxerga;
- **os textos** (`platform/people/texts/pt.json`, `texts.py`): texto de saída solto no código, ou que carregue dado.

**Como devolver:** uma lista; para cada achado, o arquivo e a linha, o cenário que falha, a gravidade (bloqueante, importante, menor) e se já está anotado como TO_CONFIRM neste arquivo. Não corrija.

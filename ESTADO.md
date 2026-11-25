# Estado da construção

**Última atualização:** 2026-11-25, fim da fase 3 (branch `f3-telemetria`).

## Onde está

- **Branch:** `construcao`, a partir da `main` (o histórico extraído do `techindicium/bep`, branch `fatia-15`, commit 1a9a872, por `git filter-repo`).
- **Remoto:** `techindicium/behaviors-framework` (privado; criado como behaviors-pessoas e renomeado em 2026-11-25). A `main` só recebe por PR, mesclado pelo dono do produto.
- **Suíte:** 750 testes, OK (Python 3.13, Windows), depois da saída do consentimento.

## As fases

| Fase | O quê | Estado |
|---|---|---|
| 1 | Inventário | feita (fora deste repositório, na pasta de construção do BEP) |
| 2 | Extração, local, suíte verde | **feita**; falta o OK para o GitHub |
| 3 | Adaptadores de telemetria agnósticos e o genérico por mapeamento | **feita**; a telemetria real fica na fase 8 |
| 4 | O modelo pela conta da empresa, com o modo de sessão e o custo por rodada | **feita**; a prova real fica na fase 8 |
| 5 | Skills `configurar` (8 passos, terminando na verificação) e `construir-behavior` | a fazer |
| 6 | O painel no assistente de dados, com as consultas prontas | **feita** na branch `f6-painel`; a ligação ao vivo fica para a fase 8 |
| 7 | Crítica adversarial por outra sessão (pedido abaixo) | a fazer |
| 8 | O teste na Instalação de teste, com o dono do produto | a fazer |

## O que a fase 2 fez

- `plataforma/pessoas/juiz_comum.py`: as seis peças puras do juiz de conduta do BEP (`dobrar`, `texto_visivel`, `linhas_do_evento`, `faixas`, `_e_o_evento_inteiro`, `TRECHO_LITERAL_MINIMO`), copiadas sem mudança do commit 1a9a872. O BEP pode conferir a paridade pelo hash das funções.
- O módulo não importa nada do BEP; uma guarda nos testes (`test_m26_guardas_modulo`) recusa o import.
- Os testes que eram do lado do BEP (a conferência do pedido no registro, os textos do plugin, o pacote) saíram e ficam no BEP.
- `referencias/agent-behavior/`: a cópia da especificação (`especificacao/ORIGEM.md`), o validador com os testes, os filtros de entrada (`filtros-de-entrada.md`).
- `instalacao/GUIA.md`: o guia do admin, recortado do guia do BEP, com a correção do segredo (o job lê o sal e o token do cofre).
- Os nomes de pessoas saíram da árvore; o histórico extraído ainda os tem nas mensagens e nos textos antigos.

## O que a fase 4 fez

- **Uma interface, um adaptador por provedor** (`plataforma/pessoas/modelo.py`): a chave `modelo` da configuração escolhe o `modo` (`sessao`, o padrão, ou `api`), o `provedor` (o nome de `adaptadores/modelo_<provedor>.py`), a `variavel_credencial` (o nome da variável de ambiente; o valor nunca vai na configuração), os `juizes` (1 ou 4) e o `orcamento_tokens_juiz`; o resto vai ao adaptador. `ligar` monta o `Modelo` só no modo `api`, sem chamar nada.
  - `adaptadores/modelo_anthropic.py` (completado): a saída estruturada (`output_config.format`, ligada por padrão), o `esforco` opcional, o recuo e o cache do prefixo; versão da API e beta conferidos na referência de 2026-11-25;
  - `adaptadores/modelo_databricks.py` (novo): o Claude servido pela plataforma de dados, por HTTP com o token no `Authorization`, o endpoint da configuração e o `modelo` que vai à tabela de preços.
- **O juiz sem sessão** (`modelo_juiz.py`, a pendência 2): a mesma pasta P do modo de sessão; o dossiê e os eventos vão inteiros na chamada, a resposta é só o JSON (com o esquema do `julgamento-pessoa/1`), conferida pela mesma `validar_arquivo` (o trecho literal no evento, a cláusula, o motivo do `na`), com uma volta de correção e a segunda leitura. A exportação do `consolidado-pessoa/1` por P saiu do `rodar.py` para cá (o job não importa o medidor).
- **No job** (`job.py`, só o modelo e o custo): no modo `api`, as conversas que a coleta guardou e que ainda não estão na tabela com o par de versões vão ao juiz, até o orçamento; as consolidadas entram como a fonte `juiz` (incremental; nova em `fonte_carga`, na semântica e no `FORMATO.md`), e o uso vai ao total do mês na etapa `juiz` do `capacitacao_carga_custo`. A conversa em `conversa/1` vira `conversa/2` com a máscara da coleta e o contexto `desconhecido`; a que não fica válida fica de fora, sem chamada. Os agentes cegos da descoberta usam o mesmo modelo. No modo `sessao`, nada muda.
- **Os textos de saída** num lugar só: `plataforma/pessoas/textos/pt.json` (as mensagens da configuração do modelo e a linha do idioma do `achado`), e a chave `idioma` da configuração (`pt`, padrão; `en` aceito, cai no `pt` sem a tradução).
- **Testes** com o transporte dublê, sem rede: `test_m26_modelo.py`, `test_m26_modelo_juiz.py` e `test_m26_job_juiz.py` (o token nunca no erro, no resumo nem na saída; a resposta fora do esquema e a citação fora do evento recusadas; o custo somado certo).
- **As correções da crítica da fase 4:**
  - a marca `nao_terminou.txt` guarda o par (`versao_juiz`, `versao_catalogo`) e só vale com o par da rodada e fora do `rejulgar` (`modelo_juiz.marca_vale`); a marca antiga, sem o par, não vale. Antes, a conversa marcada nunca voltava ao juiz, nem com o catálogo novo;
  - os agentes cegos da descoberta pedem a saída com esquema (`descoberta.esquema_da_etapa`: o observador, o cético, o classificador e o juntar, com os campos que os `erros_*` conferem); os `erros_*` continuam conferindo depois. Teste da carga só com a configuração `api` (sem `modelo` dado), pelo dublê do `_enviar_urllib`: o esquema em cada pedido e o uso na etapa `descoberta`;
  - achado no caminho: a descoberta chama sem sistema, e o adaptador do serviço mandava o bloco de texto vazio (com o cache), que o serviço recusa; agora o corpo vai sem `system` (e, no da plataforma de dados, sem a mensagem de sistema).

**A_CONFIRMAR na fase 8:**
- que o serviço aceita os esquemas da descoberta como saída estruturada (o `anyOf` com nulo e os `enum`), na primeira chamada real;
- a primeira chamada real à Messages API (a versão `2026-10-21`, o beta do recuo e o `claude-sonnet-5-5`), com o OK do dono do produto;
- no Claude servido pela plataforma de dados: o formato da resposta (o `content` em texto ou em blocos, os campos de cache no `usage`) e se o `response_format` é aceito (desligado por padrão); o preço (a cobrança da plataforma não é o preço de API da tabela `precos/1`: o custo calculado é estimativa);
- o bundle da carga: os parâmetros do modelo (a configuração e o nome do segredo no cofre, posto no ambiente só durante a carga) ficam para a junção com a fase 3, que liga o cadastro e as fontes no bundle;
- o `en.json` dos textos (a tradução vem depois da validação);
- o `contexto_bep` das conversas da telemetria (hoje `desconhecido`) e o `degrau` (nulo).

## Decisão de 2026-11-25: o módulo sai sem consentimento

O dono do produto decidiu: "o consentimento pode ser retirado do frame, não vamos precisar dele". O que mudou:
- **o cadastro** deixou de ser de aceites: cada pessoa tem `{identidade, outras, time_id, desde, apagar}`. O `desde` (opcional) corta a coleta, a prática e o fecho; sem ele, não há corte. O `apagar` leva o dia do pedido, que entra no `pedido_id` no lugar do `revogado_em`. O expurgo e a prova não mudaram;
- **o contrato** `consolidado-pessoa/1`: o `aceite_ref` ficou opcional e é ignorado (só o formato é conferido). O `rodar.py` e o sintético não o gravam mais;
- **as tabelas mudam de colunas:**
  - `pessoa`: saem `aceite_estado`, `aceite_versao_termo`, `aceite_ref`, `aceite_em` e `revogado_em`; entra `observada_desde` (o dia do `desde`, ou nulo). Quem pediu para apagar não tem linha;
  - `capacitacao_cobertura`: `pessoas_com_aceite` vira `pessoas_no_cadastro`;
  - `capacitacao_carga_recusada`: os motivos `sem_aceite` e `antes_do_aceite` viram `fora_do_cadastro` e `antes_do_inicio`;
- **a tabela já criada** com as colunas antigas faz o job falhar sem apagar nada (as duas estão em `VERSOES_ANTERIORES`). Recriar é com o OK do dono do produto;
- **a prática:** saiu o parâmetro `pratica_aceite` do job e do bundle;
- **o juiz de pessoas:** o `--desde` é o início da observação; sem ele, a conversa é julgada. A linha impressa quando a conversa é de antes passou de `ANTES_DO_ACEITE` a `ANTES_DO_INICIO`: o lado do BEP que lê essa linha precisa acompanhar.

## O que a fase 3 fez (2026-11-25, branch `f3-telemetria`)

- **As duas operações em todo adaptador** (`plataforma/monitoramento/interface.py`): `listar_sessoes_do_usuario(identidade, inicio, fim)` e `buscar_registros(sessao, inicio, fim)`; `lista_por_usuario(fonte)` diz se o adaptador lista por pessoa. Um teste confere as duas em todos.
- **Os adaptadores** (cada um cita no topo a documentação oficial do formato e diz que o texto só vem com a opção de log do prompt ligada):
  - `otlp_arquivo.py` (novo): a exportação OpenTelemetry em arquivo, logs OTLP em JSON, como a telemetria do Claude Code e do Cowork emite;
  - `generico.py` (novo): qualquer JSON/JSONL numa pasta, guiado pelo `mapeamento-telemetria/1` (onde estão os eventos, a sessão, a pessoa, o papel pessoa/IA/ferramenta, o texto e a hora);
  - o de rastreamento de modelos ficou, com a listagem por `userId` (não confirmada numa conta real).
- **A fonte pela configuração** (`fontes/configuracao.py`, pendência 3): a chave `telemetria` (`{adaptador, parametros, mapeamento}`) monta a fonte; parâmetro com cara de segredo é recusado. O job (`job.rodar`) a usa quando não recebe fontes; na plataforma, `--cadastro` e `--telemetria` (JSON num volume) ligam a coleta, e a telemetria sem cadastro não liga (`cadastro.AdaptadorArquivo`).
- **O sal** (pendência 1): lido sempre que há pessoa a pseudonimizar (o cadastro ou a prática); sem ele, o cadastro fecha e nada é coletado. Na plataforma, sai do cofre.
- **A sonda do texto** (`fontes/sonda.py`, `sonda-texto/1`): lê até 5 sessões de uma pessoa e confere se vêm a fala da pessoa e a resposta da IA; sem as duas, diz qual opção ligar, pelo perfil do assistente (no do Claude: no Code, `OTEL_LOG_USER_PROMPTS=1` e `OTEL_LOG_ASSISTANT_RESPONSES=1`; no Cowork, `otlpContentCapture`). Nunca leva texto nem identidade.
- **Os textos num lugar só** (`textos.py`, `textos/pt.json`), com a chave `idioma` da configuração (`pt` no padrão; `en` aceito, volta ao `pt` sem tradução). Hoje, só os da telemetria (configuração e sonda).
- **Os nomes fora do núcleo** (pendência 6): os perfis `perfis/assistente.json` (`perfil-assistente/1`: superfícies e efeito de cada ferramenta) e `perfis/consumidor.json` (`perfil-consumidor/1`: o prefixo, as etapas, a skill que zera e o agente juiz). O `contrato` e o `juiz_pessoas` os leem; os nomes antigos seguem como atributos, com os mesmos valores, e o `consolidado-pessoa/1` de antes continua aceito. O `job.main` troca o `--sqlite` por `--destino <adaptador>:<arquivo>`. Uma guarda (`test_m26_perfis`) recusa nome do perfil nas constantes do núcleo.
- **Formatos** no `plataforma/pessoas/FORMATO.md` ("A telemetria" e "Os perfis"); o `GUIA.md` (§1 e §5) e o bundle de exemplo (parâmetros `cadastro` e `telemetria`) acompanham. Nenhuma tabela nem coluna nova.

### Correções da crítica da fase 3 (2026-11-25)

- **A telemetria recusada falha só a coleta.** O job monta a fonte na parte da coleta, depois do cadastro e do `limpar_pendentes`; a configuração recusada ou o mapeamento ilegível vira `falhas.coleta` (só o tipo), e o apagar e o expurgo rodam (teste: `test_o_apagar_roda_com_a_telemetria_recusada`). O idioma fora da lista ainda recusa a rodada inteira (é da configuração, não da telemetria).
- **As opções de conteúdo da telemetria saíram da sonda** para o perfil do assistente (`opcoes_de_conteudo`, por lado e por superfície). Sem a opção no perfil, a sonda não inventa: `ligar` vazio e a mensagem `telemetria.sonda.sem_opcao_no_perfil`.
- **O resto da pendência 6:** o `juiz_comum._teto` lê a delegação do perfil (a única diferença das linhas copiadas do BEP; o import do `contrato` é dentro da função, para o catálogo seguir usando o arquivo sem o perfil); a `descoberta` lê as ferramentas que só leem e os campos de arquivo do perfil (no padrão, o resultado de um `Grep` ou `Glob` sobre um arquivo que a pessoa nomeou passa a contar como dela, além do `Read`); o sintético põe `outra` na superfície fora do perfil.
- **A guarda** (`test_m26_perfis.Guarda`) olha todo `.py` de `plataforma/pessoas/` menos `adaptadores/`, inclusive `fontes/`, e pega também as opções de conteúdo. As exceções ficam listadas com o motivo (a lista `PRODUTOS` da máscara, as etapas do funil no painel, o `SUPERFICIES` do sintético, o `rodar.py`); uma exceção que some do código faz o teste falhar.
- **Os perfis sem padrão embutido** (recusado, de propósito: os nomes voltariam ao núcleo). No lugar: `contrato.ARQUIVOS_DOS_PERFIS` diz o que toda cópia leva, a falta falha alto dizendo `perfis/<qual>.json`, e `test_m26_perfis.Copia` monta as peças do pacote numa pasta à parte e prova os dois lados.

### A_CONFIRMAR para a fase 8 (com o dono do produto, na Instalação de teste)

- O destino real da telemetria da Instalação (arquivo OTLP num volume, outro coletor com o `generico`, ou o de rastreamento) e o mapeamento dele.
- Se a telemetria real traz as duas falas com as opções ligadas: rodar a sonda numa sessão de teste do dono do produto.
- Qual atributo identifica a pessoa na telemetria real (`user.email`, `user.account_uuid`...) e se casa com a `identidade` do cadastro.
- O de rastreamento de modelos: o filtro por `userId` e o `sessionId` numa conta real.
- O nome da skill no evento do Cowork (o `bep:<skill>` só está confirmado no Code).
- **Decisão do BEP:** o pacote precisa levar `perfis/assistente.json` e `perfis/consumidor.json` ao lado do `contrato.py` (`contrato.ARQUIVOS_DOS_PERFIS`; a lista fechada da D76 ganha os dois JSON). Sem eles, o modo de sessão do juiz de pessoas para com `PerfilRecusado`. A mudança da lista da D76 tem de ser registrada no BEP.
- **Paridade do `juiz_comum` com o `juiz.py` do BEP:** o `_teto` difere da origem (lê a delegação do perfil). A conferência por hash do BEP deixa o `_teto` de fora, ou compara o resultado.
- O `rodar.py` (o leitor do Code e o modo de sessão do juiz) ainda tem o comando `/bep:` numa expressão própria, o `"code"` e o `"Skill"`, e lê o prefixo do perfil sem tratar a falta de consumidor: fase 4 (o modo de sessão). Estão nas exceções da guarda.
- O painel (`painel.py`) tem as etapas do funil do BEP (`projeto_funil`, D107) como chaves: fase 6. Está nas exceções da guarda.
- No ponto de entrada da plataforma (`databricks_job.ligar_coleta`), o arquivo da telemetria que nem se lê como JSON ainda para a rodada antes do job ("ligar a coleta"); o mapeamento ilegível e a configuração fora do formato já falham só a coleta. Ler o arquivo dentro da coleta é ajuste pequeno, se o dono do produto quiser.
- `textos/pt.json` pode ganhar chaves das fases 5 e 6: a junção mescla por chave (as desta fase estão sob `telemetria.`).

## O que a fase 6 fez (2026-11-25, branch `f6-painel`)

O painel c1 dos behaviors, pronto para o Claude Data (`painel/`, com o passo a passo no `painel/README.md`). Nada foi certificado nem compartilhado.
- **As consultas** (`painel/consultas/`, SQL padrão, `{catalogo}.{schema}` e filtros `{{nome}}`):
  - dez agregadas, uma por visual, sobre a prática, a cobertura, o catálogo, o custo e a descoberta sem pessoa. Nenhuma agrega nem faz conta: a célula sai como a tabela a publicou, com a supressão e o motivo;
  - duas individuais, os trechos de um behavior e de um shadow behavior. Elas exigem o grupo de leitura individual, não devolvem pessoa, conversa, time nem dia, e só trazem trecho com 5 pessoas distintas ou mais com trecho (a linha sem trecho sai antes da conta). Não se certificam nem se compartilham ao vivo, e não entram no registro de acessos, que é da leitura do individual de uma pessoa: o detalhe até o trecho fica no framework pela decisão do produto de 2026-11-25 (opção c), e a semântica da `pessoa_ocorrencia` e da `descoberta_ocorrencia` descreve as duas leituras.
- **O manifesto** `painel/consultas.json` prende cada filtro com um padrão.
- **O dialeto** da plataforma do exemplo fica em `instalacao/exemplo-databricks/painel-dialeto.json` (hoje, só o `LIMIT`).
- **O HTML** `painel/c1-behaviors.html` tem o desenho do protótipo, as colunas reais e dados fictícios embutidos, sem rede e sem `innerHTML`.
- **O `painel/montar.py`** gera os blocos, confere se estão em dia (`verificar`) e grava as consultas com os nomes da Instalação (`consultas`).
- **Os textos:** os rótulos e os títulos das consultas ficam num lugar só, `plataforma/pessoas/textos/pt.json` (seções `painel` e `painel_consultas`). É o primeiro arquivo de textos do módulo; o das skills (fase 5) entra no mesmo arquivo.
- **Os testes:** `testes/test_painel_claude_data.py` (40).
  - As consultas citam só tabelas e colunas da semântica e rodam num banco de teste.
  - Nada soma faixa nem lê versão antiga de tabela.
  - O HTML não usa rede e está em dia com o `montar.py`.
- **O núcleo:** não mudou. Entrou a pasta `plataforma/pessoas/textos/`, e a descrição da `pessoa_ocorrencia` e da `descoberta_ocorrencia` (`semantica/individuais.json`) passou a dizer as duas leituras (muda a versão da semântica).
- **Depois da crítica da fase 6:** o mínimo de 5 pessoas das consultas 10 e 11 contava também as linhas sem trecho, e os trechos podiam ser de uma pessoa só. O filtro passou para antes da conta, com testes do caso "4 sem trecho e 1 com trecho".

**A_CONFIRMAR para a fase 8:**
- a ligação ao vivo no Claude Data: o conector, a forma de cada chamada e a regra de cada filtro. O HTML isola isso na função `consulta()`;
- o dialeto na plataforma de teste: o `DATE '...'` e o nome em três partes, ainda não provados;
- a conta que compartilha o painel: ela tem de ler só as tabelas da empresa, porque o resultado ao vivo roda com o acesso dela;
- os limiares do painel (50% no tracejado, 60% para "ponto forte", queda de 8 pontos para "atenção"), que vêm do protótipo;
- o mínimo de 5 pessoas para os trechos, escolhido nesta fase;
- quem lê os trechos e se a leitura fica registrada: pela opção c, o detalhe até o trecho fica no framework e basta o grupo de leitura individual. Se o dono do produto quiser o registro também desta leitura, é uma peça que grave antes de rodar e uma coluna nova no registro, sem pessoa;
- a chave dos textos individuais (ligada aqui, desligada no BEP), que ainda não existe no núcleo. Com os textos desligados, as duas consultas devolvem nada;
- "Concordo" e "Discordo" sobre um trecho, que saíram por falta de tabela;
- os nomes dos times na Instalação;
- a chave `idioma` da configuração, que o `montar.py` ainda não lê (ele recebe `--idioma`), e o `en.json`, que falta;
- com os dados reais, os 10 behaviors estão em calibração, e o painel mostra "cal." em toda célula de prática.

## Pendências conhecidas (do inventário)

1. ~~**O sal só com cadastro.**~~ Resolvida na fase 3: lido sempre que há pessoa a pseudonimizar.
2. ~~**O modelo.**~~ Resolvida na fase 4 (`modelo_juiz.py`: o dossiê inline e a resposta em JSON conferida).
3. ~~**As fontes.**~~ Resolvida na fase 3: os adaptadores listam as sessões de uma pessoa, e o job monta a fonte pela configuração.
4. **O estado `candidato`:** o `catalogo.ESTADOS` recusa `candidato`. A descoberta precisa devolver o rascunho nesse estado (fase 5).
5. ~~**O painel.**~~ Resolvida na fase 6: o painel mostra só o que as tabelas têm, e cada diferença está em `painel/README.md`.
6. ~~**Nomes de ferramenta no núcleo.**~~ Resolvida na fase 3 (os perfis e o `--destino`; depois da crítica, também a sonda, o `juiz_comum` e a descoberta); o que sobra no `rodar.py` e no painel está no A_CONFIRMAR acima e nas exceções da guarda.
7. **O `uso.py`** ficou no `monitoramento` (o BEP o usa preso a este repositório).
8. **A versão do catálogo** passou de `666c907b65c1` (a do BEP em 1a9a872) a `693704dcc6e4`: saiu a referência a uma pasta que não existe, no `pessoa-confere-antes-de-usar`. O gabarito foi regerado, e os rótulos continuam valendo. O BEP passa a usar esta versão quando consumir o repositório.

## O pedido da crítica adversarial (fase 7)

> Leia este repositório inteiro como adversária. Procure: dado real no git (nome, e-mail, valor, conversa) inclusive no histórico; o nome de uma ferramenta fora do adaptador dela; tabela sem camada semântica; caminho em que o sal ou um segredo apareça; caminho em que um texto sem máscara chegue ao juiz, à descoberta ou a uma tabela; supressão de grupo pequeno que se fure por soma ou por diferença entre versões; teste que passa sem provar o que diz. Para cada achado: arquivo e linha, o cenário que falha e a gravidade. Não corrija; devolva a lista.

(A ser completado ao fim da fase 6, com o que as fases 3 a 6 trouxerem.)

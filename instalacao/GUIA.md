# Guia do admin: o módulo de behaviors das pessoas

Este guia é para o admin da Instalação. Ele diz o que o job do módulo grava, o que protege e como operar o apagar. A configuração passo a passo (o destino da telemetria, a conta da empresa, o schema, o sal) fica na skill `configurar` deste repositório.

## 1. O job da carga

É um job da plataforma de dados, com o código de `plataforma/pessoas/` e a interface de `plataforma/monitoramento/`. Ele roda com a **identidade de serviço** da Instalação, num **schema próprio**, e lê do cofre da plataforma:
- **o sal**, que gera o pseudônimo de cada pessoa. O job o lê sempre que há pessoa a pseudonimizar (o cadastro ou a prática); sem ele, o cadastro fecha e nada é coletado;
- **o token de leitura do registro**, só quando a prática que sobe pelo registro está ligada;
- **a credencial do modelo**, só no modo `api` (o modelo pela conta da empresa). Ela fica no ambiente do job só durante a carga, na variável que a configuração do modelo nomeia.

Só o admin grava esses segredos, num terminal à parte, e ninguém lê o valor. Os nomes do cofre são variáveis da implantação, não parâmetros da rodada: quem roda o job não troca o cofre.

**O modelo:** no modo `sessao` (o padrão), a sessão de quem opera julga e responde a descoberta entre uma carga e outra. No modo `api`, o job julga as conversas que a coleta guardou e roda a descoberta na carga, até o orçamento, e o uso de cada rodada vai à `load_cost`.

**O horário sobe pausado** e fica assim até o admin ligar.

## 2. As 17 tabelas

Os nomes das tabelas e das colunas estão em inglês, curtos e iguais para o mesmo conceito em todas (desde 2026-11-25; o de-para com os nomes antigos está no `plataforma/pessoas/FORMATO.md`). As descrições da camada semântica seguem em português. O job cria as que faltam, todas com camada semântica (`plataforma/pessoas/semantica/`):
- **o catálogo:** `behavior_catalog`, os behaviors das pessoas;
- **as quatro individuais**, só pelo pseudônimo: `person`, `judged_conversation`, `person_behavior_observation` e `person_level`;
- **as quatro da empresa**, sem pessoa, com os grupos pequenos suprimidos: `company_behavior_practice`, `company_level`, `company_coverage` e `company_training_focus`;
- **as cinco de controle:** a carga (`load_state`), as recusadas (`load_rejected`), a prova da exclusão (`deletion_log`, §4), o registro de cada leitura individual (`individual_access_log`) e o custo de cada mês (`load_cost`);
- **as três da descoberta:** `new_behavior` (o behavior novo) e `new_behavior_variation` (as variações dele, com a descrição, o lado, bom ou arriscado, e quantas vezes cada uma apareceu, por mês e na janela, com a supressão na escrita), o que o time de enablement lê, sem pessoa nem conversa, e `new_behavior_observation`, individual, que entra no apagar.

**O k das variações** (`descoberta.k_formas` na configuração do job; padrão 3, o mesmo do behavior novo, a confirmar pelo dono do produto): a variação com menos de *k* pessoas distintas sai sem número na `new_behavior_variation`. Só aceita 3 ou mais. Com 5, quase toda variação de um behavior novo de 3 a 4 pessoas fica oculta. O exemplo de implantação não tem variável para ele: fica o padrão.

**Toda medida diz o que não mede:** não é proficiência testada, desempenho nem valor de negócio. Isso vai ao comentário da coluna, que o assistente de dados lê.

## 3. O que protege

- **O que não guarda:** nome, e-mail e texto de conversa, fora o trecho abaixo. O texto livre fica desligado. A linha fora do contrato vai para as recusadas com um código fechado, nunca com o valor.
- **A máscara antes da análise:** a conversa é mascarada antes de o juiz ou a descoberta a lerem, com os nomes da lista local da Instalação; o que sobra da lista depois dela deixa a conversa fora.
- **O pseudônimo com sal:** a pessoa só aparece pelo pseudônimo.
- **O grupo mínimo:** as tabelas da empresa suprimem os grupos pequenos.
- **O trecho e o porquê:** a `person_behavior_observation` e a `new_behavior_observation` levam o trecho citado (`evidence`, até 200 caracteres) e o porquê dele (`rationale`). Os dois vêm da conversa mascarada e passam de novo pela máscara e pelos termos proibidos na carga; o texto com termo sai nulo. Vencem pela retenção `textos_dias` (padrão 180, contados do dia da conversa), e a linha, com os códigos, fica. O padrão de risco crítico fica sem os dois textos.
- **A chave dos textos individuais** (`textos_individuais`, variável da implantação; no exemplo, `--var textos_individuais=nao`): ligada por padrão neste repositório. Desligue-a quando a Instalação promete aos colaboradores "só números somados": o trecho e o porquê saem nulos nas duas tabelas, e o que já estava gravado vira nulo na rodada seguinte. **O BEP consome este módulo com ela desligada.**
- **O acesso restrito:** quem restringe é o admin, na plataforma; o job não restringe nada. Todas as tabelas vão para o mesmo schema, e quem lê o schema lê também as individuais. Escolha um dos dois caminhos:
  - **permissões por tabela:** só o grupo da leitura individual lê as quatro individuais e a `new_behavior_observation`; o time de enablement lê só as da empresa, as da descoberta sem pessoa e o catálogo;
  - **ou um schema só do módulo,** lido só pelo grupo da leitura individual, com as tabelas da empresa expostas ao time por visões noutro schema.
- **Sem consentimento** (ver o `README.md`): o escopo é o cadastro da empresa. Fora dele, nada é coletado; com o `desde` da pessoa, nada de antes dele. O que a empresa deve aos colaboradores (aviso, base legal) é da política dela, fora do módulo.

**O armazenamento restrito** (parâmetro `restrito`) guarda as conversas mascaradas que o juiz lê, a pasta de trabalho do juiz e o resultado de cada leitura individual, por dia e por pessoa. A carga apaga o que passou do prazo. Vazio, ele fica de fora, e as conversas também.

**A descoberta:** com o armazenamento restrito e o cadastro, cada carga avança a rodada aberta até onde der, ou abre uma com as conversas que chegaram desde a última amostra. Sem modelo ligado no job, é o modo de sessão: a sessão grava as respostas entre uma carga e outra. A rodada sai sem consolidar quando a conversa mais antiga dela passa da retenção.

**O `sintetico` é só para a demonstração,** num destino sem descoberta de verdade: as pessoas fictícias entram nas tabelas individuais e nos agregados.

**O custo** (`load_cost`): o valor é o do preço de API da tabela de preços da Instalação (parâmetro `precos`; vazio, os tokens ficam e o custo fica vazio), não a fatura. Só o total do mês é publicado; um mês com menos de 5 pessoas sai todo suprimido. O total sai depois de o mês fechar, com a folga (`folga_dias`, padrão 7).

## 4. Uma pessoa pede para apagar o que o módulo guardou

O pedido entra no cadastro no campo `apagar` da pessoa, com o dia do pedido (`AAAA-MM-DD`). A coleta da pessoa para, e ela sai da `person`. A carga seguinte:
- tira as linhas da pessoa das quatro tabelas individuais e da `new_behavior_observation`, e os arquivos dela no armazenamento restrito (as conversas, as consultas, a pasta de trabalho do juiz);
- limpa o histórico das tabelas individuais e também das derivadas, que não têm a pessoa mas a contavam (as duas da descoberta e as três da empresa com mês);
- deixa o registro de acessos com a linha, mas sem o pseudônimo;
- grava a prova em `deletion_log`, sem de quem era. As tabelas derivadas entram em `affected_tables`.

**Limpar e atrasar.** O apagar **não republica** nada sozinho. Se a carga republicasse só por causa dele, bastaria comparar o número de antes com o de depois para saber quanto vinha da pessoa. A conta sem ela sai na publicação normal seguinte, misturada com as conversas novas:
- **a descoberta** só é republicada quando uma rodada consolida, e as linhas de mês da `new_behavior_variation` seguem a mesma regra dos meses: a do mês fechado há mais de `congela_mes_dias` dias congela e sai como estava;
- **as tabelas da empresa** seguem a regra dos meses. O mês que nunca saiu sai. O mês fechado há mais de `congela_mes_dias` dias (padrão 7, contados do fim do mês) congela e não se republica mais, nem com dado novo nem depois de um apagar. O mês aberto só se republica quando a carga grava uma conversa nova dentro da janela de 90 dias dele. O resumo da carga diz os meses que saíram e por que os outros ficaram (`congelado`, `sem_dado_novo`). A `company_training_focus`, sem mês e sem pessoa, sai em toda carga;
- **o histórico das derivadas** é limpo em toda carga, com a retenção da plataforma, para que a versão de antes de cada publicação também suma.

O `congela_mes_dias` está na configuração do job (um inteiro de 0 em diante). O exemplo de implantação não tem variável para ele, então vale o padrão.

**O risco que fica** (a confirmar pelo dono do produto):
- Quem viu o painel antes do apagar e o vê depois da publicação seguinte ainda compara os dois números. A diferença, porém, vem misturada com as conversas novas, e as células pequenas continuam suprimidas.
- O mês congelado guarda para sempre a conta com a pessoa: só a soma, nunca a pessoa.
- Se nenhuma rodada da descoberta consolidar (sem conversa nova, sem amostra ou à espera da sessão), a descoberta publicada guarda a conta com a pessoa até a próxima consolidação. Os rascunhos de behavior, no armazenamento restrito, seguem o mesmo prazo.
- As linhas de meses fechados da `new_behavior_variation` congelam como os agregados (desde 2026-11-25). O total da janela da variação e as linhas do mês aberto continuam a ser recalculados a cada consolidação, como o próprio behavior novo.
- Até a retenção passar, a versão de antes da publicação se lê pelo histórico.

**O que veio de fora do módulo fica fora do apagar.** A prática que sobe pelo registro de um plugin (como o BEP) continua no registro dele, com o apagar de lá.

**O prazo:** se a plataforma guarda as versões anteriores das tabelas, a linha apagada ainda se lê pela versão antiga até a limpeza do histórico.
- Quando a tabela só marca a linha como apagada, sem reescrever o arquivo, a limpeza começa por reescrevê-lo. O adaptador lê isso da própria tabela.
- A carga faz a limpeza no apagar e em toda rodada seguinte, até confirmar, mesmo que a pessoa saia do cadastro.
- A limpeza usa **a retenção que a plataforma já tem** (`retencao_historico_horas`, padrão 168), e nunca a força a zero nem muda propriedade de tabela. Se a tabela tiver uma retenção maior, vale a dela.
- **O pseudônimo nos metadados:** o log de transações da tabela guarda o mínimo e o máximo de cada coluna por arquivo, o pseudônimo também, pelo prazo do log, e a limpeza não encurta isso. O prazo vale a maior entre a retenção dos arquivos e a do log.

**Não tire do cadastro o pedido de apagar antes do `expurgo_confirmado_em`.** Se o pedido saiu antes, o resumo traz `exclusao_incompleta` e o job sai falho: devolva o pedido ao cadastro, **com o mesmo dia do pedido** (`apagar`), e rode a carga.

**Trocar o sal com um pedido de apagar ainda não feito:** o pseudônimo muda com o sal, e as linhas gravadas com o antigo ficam. Antes de trocar o sal, rode a carga com todos os pedidos de apagar no cadastro e espere o `expurgo_confirmado_em` de cada um.

**As duas colunas do prazo:**
- `expurgo_ate` é a estimativa: o apagar, mais a retenção (a maior entre a dos arquivos e a do log), mais um dia, se a carga rodar todo dia. Se a política da empresa promete um prazo aos colaboradores, ele tem de caber nesse.
- `expurgo_confirmado_em` é a prova: a primeira limpeza depois de passada a retenção desde que as linhas saíram (`linhas_apagadas_em`).

Na plataforma sem histórico, as duas colunas trazem o próprio apagar.

## 5. O exemplo de implantação

A pasta `instalacao/exemplo-databricks/` é um exemplo para uma plataforma de dados específica:
- o bundle `databricks.yml`, com `validate`, `deploy` e `run capacitacao_carga`, e os nomes da Instalação em `--var catalogo=<catalogo> --var schema=<schema>`;
- os parâmetros da rodada: `sintetico`, `entrada`, `em`, `reler`, `rejulgar`, `restrito`, `retencao_historico_horas`, `precos`, `folga_dias` e `limiar_divergencia`, e os da prática (`pratica_repo`, `pratica_branch` e `pratica_contas`), e os da coleta (`cadastro` e `telemetria`, abaixo);
- os nomes do cofre (`--var segredo_escopo=… --var segredo_token=… --var segredo_sal=… --var segredo_modelo=…`);
- o que vem da configuração: `textos_individuais`, `idioma` e os caminhos, num volume e fora do git, dos arquivos que o job lê (`termos_proibidos`, `cadastro`, `telemetria`, `lista_local` e `modelo`). O `para-job` da skill `configurar` monta essas variáveis, as do schema e as do cofre, e o conteúdo dos arquivos (o cadastro e a lista local, o admin copia do lugar deles);
- **a lista local** (`--var lista_local=…`): a cópia, no volume restrito, da lista de valores que não podem sobrar depois da máscara (`{nomes, usuarios, emails, organizacoes}`, cada um uma lista de textos). Os nomes vão à máscara da coleta; a lista inteira vai à conferência depois dela, e a conversa com uma sobra fica fora da carga, contada em `sobras_da_mascara`. Fora do formato, o job falha antes de ler (`ler a lista local: ValueError`). Vazia, só a máscara por padrão roda;
- sobem para o workspace só o módulo de pessoas, a interface de monitoramento e o validador do formato. Um teste confere a lista.

**A coleta pela telemetria** (fase 3): dois arquivos JSON num volume restrito, nunca no git:
- `cadastro`: a lista de pessoas no escopo, cada uma `{identidade, outras, time_id, desde, apagar}`;
- `telemetria`: `{adaptador, parametros, mapeamento}` (o formato está no `plataforma/pessoas/FORMATO.md`, "A configuração da telemetria"; é a mesma seção `telemetria` da configuração da skill). O adaptador é um de `plataforma/monitoramento/adaptadores/`: `otlp_arquivo` para a exportação OpenTelemetry em arquivo, `generico` com um mapeamento para qualquer outro JSON (com a `superficie` dita). Nenhum segredo vai nos parâmetros: só o nome da variável que o tem.

Os dois caminhos são variáveis da implantação (`--var cadastro=… --var telemetria=…`) e viram o padrão dos parâmetros da rodada: o horário diário coleta sem `--params`. Com os dois, o job lista as sessões de quem está no cadastro e busca só essas; a telemetria sem o cadastro não liga. **O texto da conversa só vem com a opção da telemetria ligada** (no Code, `OTEL_LOG_USER_PROMPTS=1` e `OTEL_LOG_ASSISTANT_RESPONSES=1`; no Cowork, `otlpContentCapture` com `userPrompts` e `assistantResponses`). A sonda (`plataforma/pessoas/fontes/sonda.py`) lê uma sessão e diz qual opção falta; a skill `configurar` a roda na verificação real.

**O modelo pela conta da empresa** (fase 4): `--var modelo=<JSON num volume>` (a seção `modelo` da configuração: `modo`, `provedor`, `variavel_credencial`...) e `--var segredo_modelo=<chave no cofre>`. No modo `api`, o job lê a credencial do cofre e a põe no ambiente só durante a carga; faltando a chave, falha antes de ler (`ligar o modelo: ValueError`). Vazio, ou no modo `sessao`, a rodada grava a linha `sem_uso` no custo. A primeira rodada no modo `api` chama o modelo e tem custo: só com o OK do dono do produto.

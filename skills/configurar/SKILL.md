---
name: configurar
description: "Configura o módulo de behaviors de pessoas numa Instalação, com o admin, em oito passos (o idioma e a plataforma de dados, a identidade e o cofre, a telemetria, o modelo, o cadastro, a máscara e os textos, o job e o painel) e termina numa verificação de ponta a ponta. Use quando o admin pede para instalar, configurar ou conferir o módulo de pessoas, ou quando a verificação precisa rodar de novo."
---

# Configurar o módulo de pessoas

Você conduz o admin da Instalação pelos oito passos abaixo, um de cada vez, e termina na verificação. O resultado é um arquivo de configuração (`configuracao-pessoas/1`) fora do git, em `instalacao/local/configuracao.json`, a partir do exemplo `assets/configuracao.exemplo.json`. O que ainda não se sabe fica `A_CONFIRMAR`, nunca inventado.

## Regras que valem em todos os passos

- **Você nunca escolhe pelo admin** o perfil da plataforma de dados, o schema, o cofre nem a fonte. Pergunte, mostre o que achou e espere a resposta.
- **Segredo nunca passa pela conversa.** O sal, o token da plataforma e a credencial do modelo são gravados pelo admin, num terminal à parte, direto no cofre. A configuração guarda só o nome da chave. Nunca leia `.env`, `*.pem`, `*.key`, `credentials.json` nem `secrets.*`, e nunca imprima um segredo. O `conferir` recusa o valor que parece um segredo.
- **Nada externo sem o OK do admin:** nenhuma implantação, nenhuma tabela criada, nenhum job rodado, nenhuma chamada ao modelo pela conta da empresa. Você mostra o comando e espera.
- **Nenhum dado real** (nome, e-mail, conversa) entra no git. O cadastro e a lista de valores proibidos ficam fora dele.
- **Sem consentimento neste módulo:** o cadastro diz só quem está no escopo. Não pergunte por aceite.
- Depois de cada passo, rode o conferidor e mostre o que ficou em aberto:

```
python -I skills/configurar/scripts/verificar.py conferir --config instalacao/local/configuracao.json
```

Ele sai com 0 (pronto), 1 (há erro; corrija) ou 2 (passa, com campos `A_CONFIRMAR`).

## Os oito passos

### 1. O idioma e a plataforma de dados

- `idioma`: o das saídas do módulo, `pt` (o padrão) ou `en`. Enquanto não houver tradução, o `en` cai no `pt`; os textos moram em `plataforma/pessoas/textos/<idioma>.json`.
- `plataforma.perfil`: o perfil de acesso à plataforma de dados que o admin usa. Liste os perfis que a ferramenta da plataforma conhece e **pergunte qual**; nunca escolha sozinho.

### 2. A identidade de serviço, o schema, o cofre e o sal

- `plataforma.identidade_de_servico`: a identidade com que o job roda (nunca a pessoa do admin).
- `plataforma.schema`: onde as tabelas do módulo nascem. Cada tabela nasce com a camada semântica (`plataforma/pessoas/semantica/`).
- `plataforma.cofre` e `plataforma.chave_do_sal`: o cofre de segredos e o nome da chave do sal do pseudônimo. O admin cria o sal e o grava no cofre num terminal à parte; o job o lê do cofre a cada rodada. Diga ao admin que o sal não muda depois da primeira carga (mudar o sal muda todos os pseudônimos).

### 3. A telemetria

Leia `references/telemetria.md` antes deste passo.

1. Descubra com o admin onde a telemetria das conversas está (`origem_da_telemetria.onde`): a ferramenta de monitoramento, a exportação em arquivo, ou uma tabela na plataforma de dados.
2. Peça o acesso de leitura da identidade de serviço a ela (`origem_da_telemetria.acesso`: quem deu e quando).
3. Preencha a seção `telemetria`, no formato que o job lê (`{adaptador, parametros, mapeamento}`): o `adaptador` é um de `plataforma/monitoramento/adaptadores/`; os `parametros` são os dele (a pasta, os **nomes** das variáveis da credencial, nunca o valor); o `mapeamento` só no `generico` (o `mapeamento-telemetria/1`, inteiro ou o caminho do arquivo a partir da pasta da configuração).
4. Rode a sonda do texto na verificação real (abaixo): a telemetria tem de trazer a fala da pessoa e a resposta da IA, e não só contagens. Sem o texto, a sonda diz qual opção ligar; o admin liga e roda de novo.

### 4. O modelo

A seção `modelo` é a que o job lê:
- `modo`: `sessao` (o padrão: a sessão de quem opera lê os dossiês e escreve os julgamentos) ou `api` (o job chama o modelo pela conta da empresa, e o custo de cada rodada vai à tabela de custo).
- No `api`: `provedor` (o nome de um adaptador `plataforma/pessoas/adaptadores/modelo_<provedor>.py`), `variavel_credencial` (o **nome** da variável de ambiente da credencial), e os opcionais `juizes`, `orcamento_tokens_juiz`, `orcamento_tokens_descoberta` (o teto da descoberta pela carga inteira; quando acaba, a rodada segue na carga seguinte) e os do adaptador (`modelo`, `endpoint`...). A `variavel_credencial` não pode ser um nome que já existe no ambiente do job (o do token da prática, os do sistema, os da plataforma): o job recusa antes de ler o cofre. A credencial fica no cofre, gravada pelo admin num terminal à parte; a configuração guarda só o nome da chave, em `plataforma.chave_do_modelo`.

### 5. O cadastro de quem está no escopo

- `cadastro.origem`: de onde vem a lista (um arquivo fora do git, ou o sistema de pessoas da empresa, por um adaptador). Cada pessoa tem `identidade`, `outras` (as outras contas dela), `time_id`, `desde` (opcional, o início da observação) e `apagar` (o dia do pedido de apagar, ou nulo).
- `cadastro.arquivo`: o caminho, fora do git, da cópia da lista na máquina de quem configura. A verificação real escolhe a pessoa dali; você nunca lê nem mostra o conteúdo.
- `cadastro.grupo_minimo`: o menor grupo com número da empresa, hoje fixo em 5 (o `agregados.K`, o que o job aplica). Outro valor é erro: o menor nunca vale, e um maior ainda não chega ao job (`A_CONFIRMAR`, fase 8). Não prometa aos colaboradores um mínimo acima de 5.

### 6. A máscara e os textos individuais

- `mascara.termos_proibidos`: os termos que nunca podem aparecer numa paráfrase da descoberta (um sistema interno, um projeto). Os códigos dos times do cadastro já entram sozinhos.
- `mascara.arquivo_no_job`: com algum termo, o caminho, no lugar que o job lê e fora do git, do arquivo deles. Os termos só chegam ao job por esse arquivo: o `para-job` (passo 7) monta o conteúdo, e o admin o grava lá. Sem termos, fica `null`.
- `mascara.lista_local`: o caminho, fora do git, da lista de valores que não podem sobrar depois da máscara: um JSON com `nomes`, `usuarios`, `emails` e `organizacoes`, cada um uma lista de textos. Os nomes vão à máscara; a lista inteira, à conferência depois dela (a conversa com uma sobra fica fora). Você nunca lê nem mostra o conteúdo.
- `mascara.lista_no_job`: com a coleta ligada, o caminho, no lugar que o job lê e fora do git, da cópia da lista local. O admin copia o arquivo para lá, como o cadastro; ele não passa pela conversa. Sem a coleta, fica `null`.
- `textos_individuais`: `true` (o padrão; o trecho e o porquê de cada ocorrência entram nas tabelas individuais, com 180 dias e acesso restrito) ou `false` (a Instalação que promete só números somados; os dois saem nulos, e o que já estava gravado vira nulo).

### 7. O job

Gere os parâmetros e mostre ao admin:

```
python -I skills/configurar/scripts/verificar.py para-job --config instalacao/local/configuracao.json
```

Antes, preencha `job.arquivos`: os caminhos, no lugar que o job lê e fora do git, do `cadastro` e da `telemetria` (com a coleta ligada) e do `modelo` (no modo `api`); nulo no que não se usa.

A saída traz:
- `variaveis`: as da implantação, fixas nela. São o schema (com o nível de cima, quando o nome é `<nível de cima>.<schema>`), o escopo do cofre e as chaves do sal e do modelo (`plataforma.cofre`, `plataforma.chave_do_sal` e `plataforma.chave_do_modelo`), os caminhos dos arquivos no volume (os termos, o cadastro, a telemetria, a lista local e o modelo), os textos individuais, o idioma e o horário. Vazio deixa a peça fora;
- `parametros`: os mesmos valores, como o ponto de entrada do job os recebe;
- `arquivo_dos_termos`, `arquivo_da_telemetria` e `arquivo_do_modelo`: o caminho e o conteúdo que o admin grava no lugar que o job lê, fora do git (o mapeamento do genérico já vai dentro da telemetria). Nenhum leva segredo;
- `arquivo_do_cadastro` e `arquivo_da_lista_local`: só o caminho no volume e o de onde copiar. O conteúdo tem identidades e nomes: o admin copia os arquivos, e eles não passam pela conversa.

O `para-job` não imprime nada se o que vai aos arquivos do volume tiver um valor que pareça segredo, em qualquer nível.

Com um campo do job em `A_CONFIRMAR` (o schema, o cofre, a chave do sal, o arquivo dos termos, a cópia da lista local e, com a coleta ou o modo `api` ligados, os caminhos e a chave do modelo), o `para-job` não monta nada e sai com 2. Com outro campo em aberto, monta e sai com 2.

O job lê do cofre o sal (sempre que há cadastro) e, no modo `api`, a credencial do modelo, que fica no ambiente só durante a carga.

A implantação usa o exemplo da plataforma em `instalacao/` e o `instalacao/GUIA.md`. O job sobe pausado (`job.horario: PAUSED`); só o admin liga, e só depois da verificação. Você nunca implanta nem roda o job: mostra o comando e espera o OK.

### 8. O painel

`painel.onde`: onde o painel da empresa fica (o assistente de dados da plataforma, com as consultas prontas). O passo a passo está em `painel/README.md`: o `painel/montar.py` grava as consultas com os nomes da Instalação, e a ligação ao vivo é do admin, com o OK dele. O painel lê só as tabelas da empresa, com a supressão do grupo pequeno; os trechos individuais só com o grupo da leitura individual.

## A verificação

O fim da configuração: listar as sessões de uma pessoa, mascarar uma conversa e julgá-la.

```
python -I skills/configurar/scripts/verificar.py verificar --config instalacao/local/configuracao.json
```

- Sem `--real`, roda no modo sintético: a fonte, a pessoa e a conversa são de demonstração, e nada sai da máquina. O que se prova é o caminho (a listagem, a sonda do texto, a máscara, o dossiê e o consolidar), não a medida. Comece por ele.
- `--real`: a fonte da seção `telemetria` e a primeira pessoa do `cadastro.arquivo` sem pedido de apagar (peça ao admin que ponha no topo da cópia local ele mesmo ou um voluntário), nos últimos 30 dias ou em `--inicio <iso> --fim <iso>`. Precisa da `mascara.lista_local`: os nomes vão à máscara, e a conversa em que sobra um valor da lista ou uma identidade da pessoa (o e-mail, a parte antes da arroba, as outras contas) fica fora, e a verificação para no passo 2. Roda a sonda do texto, com as mesmas identidades e o mesmo início da observação da coleta, e para nela se faltar um lado. A identidade nunca sai na tela. O `--identidade <id>` põe a identidade na linha de comando: só o admin o usa, no terminal dele, nunca você.
- `--juiz sessao --pasta <dir>`: para depois do dossiê. Você lê o `dossie.json` e o `juiz-pessoas.md` da pasta, escreve o `julgamento.json` e fecha com `fechar --pasta <dir>`. Sem `--pasta`, o modo de sessão não roda.
- Com `--pasta` e `--real`, em qualquer juiz, a conversa mascarada fica na pasta, e a saída diz isso. Use uma pasta fora do git e peça ao admin que a apague inteira ao terminar.
- `--juiz api`: o modelo da seção `modelo`, pela conta da empresa. Chama o modelo e tem custo: só com o OK do admin. A credencial tem de estar na variável de ambiente que `modelo.variavel_credencial` nomeia, posta pelo admin num terminal à parte; você nunca a pede nem a mostra.

Mostre ao admin cada linha da saída. Se parar num passo, volte ao passo da configuração que ele aponta.

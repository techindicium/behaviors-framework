# A telemetria (passo 3)

O módulo julga a conversa da pessoa com a IA. A conversa vem da telemetria: os eventos que a ferramenta de IA registra (a fala da pessoa, a resposta da IA, as ferramentas usadas), exportados para uma ferramenta de monitoramento ou para a plataforma de dados.

## O que perguntar ao admin

1. **Onde a telemetria está:** a ferramenta de monitoramento, a exportação em arquivo, ou uma tabela na plataforma de dados. Se ninguém sabe, peça ao time que administra a ferramenta de IA da empresa.
2. **Se o texto vem junto:** muitas ferramentas registram só contagens por padrão. O módulo precisa do texto das mensagens; sem ele, não há o que julgar. A sonda do texto (abaixo) confere isso.
3. **Se a fonte lista as sessões por pessoa:** a fonte que filtra por pessoa (`FILTRA_POR_USUARIO = "sim"`) recebe só as identidades do cadastro. A que entrega o texto de todos (`"nao"`) só liga com o passo do admin escrito na configuração, e o módulo descarta o texto de quem está fora do cadastro antes de gravar (`plataforma/pessoas/fontes/interface.py`).

## O acesso

A identidade de serviço do job lê a telemetria; a pessoa do admin, não. Peça o acesso de leitura, só ao que o módulo precisa, e anote em `origem_da_telemetria.acesso` quem deu e quando (sem token).

## O adaptador

A seção `telemetria` da configuração é a mesma que o job lê (`plataforma/pessoas/fontes/configuracao.py`; o formato está no `plataforma/pessoas/FORMATO.md`, "A configuração da telemetria"): `{adaptador, parametros, mapeamento}`.

- O `adaptador` é um de `plataforma/monitoramento/adaptadores/` (um arquivo por destino; o nome da ferramenta só aparece ali): a exportação em arquivo da telemetria, o genérico por mapeamento, ou o de uma ferramenta de monitoramento. Todos listam as sessões de uma pessoa e buscam os eventos de uma sessão.
- Os `parametros` são os do adaptador (a pasta, por exemplo). Credencial nunca: só o **nome** da variável de ambiente que a tem (os parâmetros `var_*`). O `conferir` recusa o parâmetro com cara de segredo.
- **O genérico por mapeamento:** para qualquer outro JSON ou JSONL numa pasta, o `mapeamento` (`mapeamento-telemetria/1`) diz onde estão os eventos e qual campo é o quê: a sessão, a pessoa (a mesma identidade do cadastro), a hora, o papel (pessoa, IA ou ferramenta) e o texto. Ele vai inteiro na configuração, ou como o caminho de um arquivo a partir da pasta dela. **Diga a superfície** (`superficie`, fixa ou por valores): sem ela, a conversa não chega ao juiz, e o `conferir` cobra.

## A sonda do texto

A verificação real (`verificar --real`) lista as sessões de uma pessoa do cadastro, lê até cinco e confere que vieram a fala da pessoa e a resposta da IA (`plataforma/pessoas/fontes/sonda.py`). Sem uma delas, a configuração para ali, e a mensagem diz qual opção da telemetria ligar (vem do perfil do assistente). A sonda nunca mostra o texto nem a identidade.

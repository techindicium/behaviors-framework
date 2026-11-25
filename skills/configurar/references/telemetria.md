# A telemetria (passo 3)

O módulo julga a conversa da pessoa com a IA. A conversa vem da telemetria: os eventos que a ferramenta de IA registra (a fala da pessoa, a resposta da IA, as ferramentas usadas), exportados para uma ferramenta de monitoramento ou para a plataforma de dados.

## O que perguntar ao admin

1. **Onde a telemetria está:** a ferramenta de monitoramento, a exportação em arquivo, ou uma tabela na plataforma de dados. Se ninguém sabe, peça ao time que administra a ferramenta de IA da empresa.
2. **Se o texto vem junto:** muitas ferramentas registram só contagens por padrão. O módulo precisa do texto das mensagens; sem ele, não há o que julgar. A sonda do texto (abaixo) confere isso.
3. **Se a fonte lista as sessões por pessoa:** a fonte que filtra por pessoa (`FILTRA_POR_USUARIO = "sim"`) recebe só as identidades do cadastro. A que entrega o texto de todos (`"nao"`) só liga com o passo do admin escrito na configuração, e o módulo descarta o texto de quem está fora do cadastro antes de gravar (`plataforma/pessoas/fontes/interface.py`).

## O acesso

A identidade de serviço do job lê a telemetria; a pessoa do admin, não. Peça o acesso de leitura, só ao que o módulo precisa, e anote em `telemetria.acesso` quem deu e quando (sem token).

## O adaptador

- Os adaptadores prontos ficam em `plataforma/monitoramento/adaptadores/` (um arquivo por ferramenta; o nome da ferramenta só aparece ali) e em `plataforma/pessoas/fontes/` (as fontes da coleta: `arquivo`, `telemetria`, `sintetico`).
- **O genérico por mapeamento** (fase 3, `A_CONFIRMAR`): para a telemetria que já está numa tabela, a configuração diz qual coluna é qual:

| Campo | O que é |
|---|---|
| `eventos` | a tabela ou a pasta dos eventos |
| `sessao` | a coluna do id da sessão |
| `pessoa` | a coluna da identidade da pessoa (a mesma do cadastro) |
| `texto` | a coluna do texto da mensagem |
| `hora` | a coluna do instante do evento |

O `conferir` exige os cinco quando `telemetria.adaptador` é `generico`.

## A sonda do texto

Depois de ligar, a verificação lista as sessões de uma pessoa do cadastro, busca uma conversa fechada e confere que vieram a fala da pessoa e a resposta da IA. Sem uma delas, a configuração para ali. Com a fonte real, a sonda é da fase 3 (`A_CONFIRMAR`: o nome do módulo e a assinatura); até lá, o modo sintético prova o caminho.

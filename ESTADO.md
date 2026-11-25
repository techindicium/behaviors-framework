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
| 3 | Adaptadores de telemetria agnósticos e o genérico por mapeamento | **feita** na branch `f3-telemetria` (local; falta a junção) |
| 4 | O modelo pela conta da empresa, com o modo de sessão e o custo por rodada | a fazer |
| 5 | Skills `configurar` (8 passos, terminando na verificação) e `construir-behavior` | a fazer |
| 6 | O painel no assistente de dados, com as consultas prontas | a fazer |
| 7 | Crítica adversarial por outra sessão (pedido abaixo) | a fazer |
| 8 | O teste na Instalação de teste, com o dono do produto | a fazer |

## O que a fase 2 fez

- `plataforma/pessoas/juiz_comum.py`: as seis peças puras do juiz de conduta do BEP (`dobrar`, `texto_visivel`, `linhas_do_evento`, `faixas`, `_e_o_evento_inteiro`, `TRECHO_LITERAL_MINIMO`), copiadas sem mudança do commit 1a9a872. O BEP pode conferir a paridade pelo hash das funções.
- O módulo não importa nada do BEP; uma guarda nos testes (`test_m26_guardas_modulo`) recusa o import.
- Os testes que eram do lado do BEP (a conferência do pedido no registro, os textos do plugin, o pacote) saíram e ficam no BEP.
- `referencias/agent-behavior/`: a cópia da especificação (`especificacao/ORIGEM.md`), o validador com os testes, os filtros de entrada (`filtros-de-entrada.md`).
- `instalacao/GUIA.md`: o guia do admin, recortado do guia do BEP, com a correção do segredo (o job lê o sal e o token do cofre).
- Os nomes de pessoas saíram da árvore; o histórico extraído ainda os tem nas mensagens e nos textos antigos.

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

## Pendências conhecidas (do inventário)

1. ~~**O sal só com cadastro.**~~ Resolvida na fase 3: lido sempre que há pessoa a pseudonimizar.
2. **O modelo:** `modelo.julgar_dossies` manda um arquivo por chamada, e o juiz espera ler e gravar arquivos. A fase 4 resolve.
3. ~~**As fontes.**~~ Resolvida na fase 3: os adaptadores listam as sessões de uma pessoa, e o job monta a fonte pela configuração.
4. **O estado `candidato`:** o `catalogo.ESTADOS` recusa `candidato`. A descoberta precisa devolver o rascunho nesse estado (fase 5).
5. **O painel:** o protótipo mostra contagens exatas, nota e 12 meses; as tabelas têm faixas com supressão, `taxa_pessoas` e a janela de 90 dias. A fase 6 escolhe pelas tabelas.
6. ~~**Nomes de ferramenta no núcleo.**~~ Resolvida na fase 3 (os perfis e o `--destino`; depois da crítica, também a sonda, o `juiz_comum` e a descoberta); o que sobra no `rodar.py` e no painel está no A_CONFIRMAR acima e nas exceções da guarda.
7. **O `uso.py`** ficou no `monitoramento` (o BEP o usa preso a este repositório).
8. **A versão do catálogo** passou de `666c907b65c1` (a do BEP em 1a9a872) a `693704dcc6e4`: saiu a referência a uma pasta que não existe, no `pessoa-confere-antes-de-usar`. O gabarito foi regerado, e os rótulos continuam valendo. O BEP passa a usar esta versão quando consumir o repositório.

## O pedido da crítica adversarial (fase 7)

> Leia este repositório inteiro como adversária. Procure: dado real no git (nome, e-mail, valor, conversa) inclusive no histórico; o nome de uma ferramenta fora do adaptador dela; tabela sem camada semântica; caminho em que o sal ou um segredo apareça; caminho em que um texto sem máscara chegue ao juiz, à descoberta ou a uma tabela; supressão de grupo pequeno que se fure por soma ou por diferença entre versões; teste que passa sem provar o que diz. Para cada achado: arquivo e linha, o cenário que falha e a gravidade. Não corrija; devolva a lista.

(A ser completado ao fim da fase 6, com o que as fases 3 a 6 trouxerem.)

# Estado da construção

**Última atualização:** 2026-11-25, fim da fase 2.

## Onde está

- **Branch:** `construcao`, a partir da `main` (o histórico extraído do `techindicium/bep`, branch `fatia-15`, commit 1a9a872, por `git filter-repo`).
- **Remoto:** `techindicium/behaviors-framework` (privado; criado como behaviors-pessoas e renomeado em 2026-11-25). A `main` só recebe por PR, mesclado pelo dono do produto.
- **Suíte:** 750 testes, OK (Python 3.13, Windows), depois da saída do consentimento.

## As fases

| Fase | O quê | Estado |
|---|---|---|
| 1 | Inventário | feita (fora deste repositório, na pasta de construção do BEP) |
| 2 | Extração, local, suíte verde | **feita**; falta o OK para o GitHub |
| 3 | Adaptadores de telemetria agnósticos e o genérico por mapeamento | a fazer |
| 4 | O modelo pela conta da empresa, com o modo de sessão e o custo por rodada | **feita** na branch `f4-modelo`; a prova real fica na fase 8 |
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

## Pendências conhecidas (do inventário)

1. **O sal só com cadastro:** o job lê o sal só quando há cadastro (`job.py`). Sem cadastro, sem pseudônimo real; rever na fase 3.
2. **O modelo:** `modelo.julgar_dossies` manda um arquivo por chamada, e o juiz espera ler e gravar arquivos. **Resolvida na fase 4** (`modelo_juiz.py`: o dossiê inline e a resposta em JSON conferida).
3. **As fontes:** nenhum adaptador lista as sessões de uma pessoa, e o job roda com `fontes=()`. A fase 3 resolve.
4. **O estado `candidato`:** o `catalogo.ESTADOS` recusa `candidato`. A descoberta precisa devolver o rascunho nesse estado (fase 5).
5. **O painel:** o protótipo mostra contagens exatas, nota e 12 meses; as tabelas têm faixas com supressão, `taxa_pessoas` e a janela de 90 dias. A fase 6 escolhe pelas tabelas.
6. **Nomes de ferramenta no núcleo:** os nomes de ferramenta no `juiz_pessoas`, a superfície "code/cowork", as etapas `bep:<skill>` no `contrato.py` e um trecho de SQL no `job.py`. Vão para os adaptadores na fase 3.
7. **O `uso.py`** ficou no `monitoramento` (o BEP o usa preso a este repositório).
8. **A versão do catálogo** passou de `666c907b65c1` (a do BEP em 1a9a872) a `693704dcc6e4`: saiu a referência a uma pasta que não existe, no `pessoa-confere-antes-de-usar`. O gabarito foi regerado, e os rótulos continuam valendo. O BEP passa a usar esta versão quando consumir o repositório.

## O pedido da crítica adversarial (fase 7)

> Leia este repositório inteiro como adversária. Procure: dado real no git (nome, e-mail, valor, conversa) inclusive no histórico; o nome de uma ferramenta fora do adaptador dela; tabela sem camada semântica; caminho em que o sal ou um segredo apareça; caminho em que um texto sem máscara chegue ao juiz, à descoberta ou a uma tabela; supressão de grupo pequeno que se fure por soma ou por diferença entre versões; teste que passa sem provar o que diz. Para cada achado: arquivo e linha, o cenário que falha e a gravidade. Não corrija; devolva a lista.

(A ser completado ao fim da fase 6, com o que as fases 3 a 6 trouxerem.)

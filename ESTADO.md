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
| 4 | O modelo pela conta da empresa, com o modo de sessão e o custo por rodada | a fazer |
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

## O que a fase 6 fez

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

1. **O sal só com cadastro:** o job lê o sal só quando há cadastro (`job.py`). Sem cadastro, sem pseudônimo real; rever na fase 3.
2. **O modelo:** `modelo.julgar_dossies` manda um arquivo por chamada, e o juiz espera ler e gravar arquivos. A fase 4 resolve.
3. **As fontes:** nenhum adaptador lista as sessões de uma pessoa, e o job roda com `fontes=()`. A fase 3 resolve.
4. **O estado `candidato`:** o `catalogo.ESTADOS` recusa `candidato`. A descoberta precisa devolver o rascunho nesse estado (fase 5).
5. **O painel:** o protótipo mostra contagens exatas, nota e 12 meses; as tabelas têm faixas com supressão, `taxa_pessoas` e a janela de 90 dias. Resolvida na fase 6: o painel mostra só o que as tabelas têm, e cada diferença está em `painel/README.md`.
6. **Nomes de ferramenta no núcleo:** os nomes de ferramenta no `juiz_pessoas`, a superfície "code/cowork", as etapas `bep:<skill>` no `contrato.py` e um trecho de SQL no `job.py`. Vão para os adaptadores na fase 3.
7. **O `uso.py`** ficou no `monitoramento` (o BEP o usa preso a este repositório).
8. **A versão do catálogo** passou de `666c907b65c1` (a do BEP em 1a9a872) a `693704dcc6e4`: saiu a referência a uma pasta que não existe, no `pessoa-confere-antes-de-usar`. O gabarito foi regerado, e os rótulos continuam valendo. O BEP passa a usar esta versão quando consumir o repositório.

## O pedido da crítica adversarial (fase 7)

> Leia este repositório inteiro como adversária. Procure: dado real no git (nome, e-mail, valor, conversa) inclusive no histórico; o nome de uma ferramenta fora do adaptador dela; tabela sem camada semântica; caminho em que o sal ou um segredo apareça; caminho em que um texto sem máscara chegue ao juiz, à descoberta ou a uma tabela; supressão de grupo pequeno que se fure por soma ou por diferença entre versões; teste que passa sem provar o que diz. Para cada achado: arquivo e linha, o cenário que falha e a gravidade. Não corrija; devolva a lista.

(A ser completado ao fim da fase 6, com o que as fases 3 a 6 trouxerem.)

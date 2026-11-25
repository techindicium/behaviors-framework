# Estado da construção

**Última atualização:** 2026-11-25, fim da fase 5 (branch `f5-skills`).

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
| 5 | Skills `configurar` (8 passos, terminando na verificação) e `construir-behavior` | **feita** na branch `f5-skills`; espera a junção |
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

## O que a fase 5 fez (branch `f5-skills`)

- **A chave dos textos individuais** (`textos_individuais`, decisão 4): ligada por padrão; desligada, a `evidencia` e a `justificativa` saem nulas na `pessoa_ocorrencia` e na `descoberta_ocorrencia`, e o que já estava gravado vira nulo na rodada (`tabelas_pessoas.sem_textos`, `TODOS_OS_TEXTOS`; `job.py`; `descoberta.consolidar`). No bundle, `--textos-individuais` e a variável `textos_individuais`.
- **O idioma das saídas:** a chave `idioma` (`pt`, o padrão, ou `en`, que cai no `pt`). Os textos que o código monta moram em `plataforma/pessoas/textos/pt.json` (`textos.py`). No bundle, `--idioma`.
- **O estado `candidato`** (pendência 4, resolvida): o validador ganhou o modo `--candidato` (aceita `A_CONFIRMAR`, cobra o esqueleto do catálogo); o `catalogo.ESTADOS` aceita `candidato`, que nunca entra no `carregar` nem nas duas versões (`ESTADOS_JULGADOS`); `catalogo.erros_do_candidato`.
- **A descoberta fala Agent Behavior** (decisão 7): o observador recebe só o modelo vazio (`agentes/modelo-behavior.md`) e devolve rascunhos `estado: candidato`; o cético os confere campo a campo; o classificador recebe o rascunho do candidato e o de cada grupo e pode devolver o consolidado (`consolidar_rascunho`). O rascunho fora do formato não entra (`recusado_por_formato`). A máscara, os termos e a cópia valem no texto inteiro do rascunho. O formato de antes (o do fecho do BEP) continua aceito e sai escrito no modelo. O rascunho do grupo (`rascunho_behavior`) nasce `candidato`, com as formas encontradas no fim.
- **A skill `configurar`** (`skills/configurar/`): os oito passos e a verificação; o `scripts/verificar.py` (`conferir`, `para-job`, `verificar`, `fechar`) confere a configuração (`configuracao-pessoas/1`; o exemplo em `assets/`, a de verdade em `instalacao/local/`, fora do git), recusa o valor que parece segredo e roda a verificação sintética de ponta a ponta (as sessões, a sonda do texto, a máscara e o juiz de demonstração, ou o da sessão).
- **A skill `construir-behavior`** (`skills/construir-behavior/`): da proposta ou do candidato promovido ao catálogo, pelos sete filtros, até `em_calibracao`.
- **Fora do escopo, a menor mudança:** `adaptadores/databricks_job.py` e `instalacao/exemplo-databricks/databricks.yml` (os dois parâmetros novos); a guarda do Python 3.9 passou a ler `skills/`.
- **Testes novos:** `test_f5_textos_individuais` (12), `test_f5_candidato` (11), `test_f5_descoberta_rascunho` (16), `test_f5_configurar` (17), `test_f5_construir_behavior` (5).

### A_CONFIRMAR para a fase 8

- **A fonte real na verificação** (`verificar --real`): espera o adaptador genérico por mapeamento e a sonda do texto da fase 3 (o nome do módulo e a assinatura em `plataforma/monitoramento/`).
- **O juiz pela conta da empresa** (`verificar --juiz api`): espera a fase 4.
- **O painel** (passo 8): espera a fase 6.
- **O cadastro por arquivo:** o job lê o cadastro sintético ou o de uma pessoa (`AdaptadorUmaPessoa`); o adaptador de um arquivo fora do git, com a lista inteira, falta.
- **O grupo mínimo:** fixo em 5 (`agregados.K`); a configuração aceita mais, mas o job ainda não lê.
- **O `en.json`:** a chave `idioma: en` é aceita e cai no `pt`; falta a tradução.
- **O classificador e o catálogo:** recebe do catálogo só a intenção e os limites de outro behavior (a regra da 3e-r3); dar o `BEHAVIOR.md` inteiro é a medir com o modelo, na rodada da descoberta.
- **O rascunho consolidado** mantém o `name`, o `parece` e o `risco_tipo` do grupo; o título publicado do grupo não muda com ele.
- **Os títulos em inglês dos candidatos:** o `titulos_en.json` aceita o título de um candidato, mas a `versao_catalogo` lê o arquivo inteiro: pôr o título antes da promoção muda a versão.
- **A medição da descoberta com o modelo de verdade:** o formato novo do observador só foi provado com respostas escritas à mão.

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
2. **O modelo:** `modelo.julgar_dossies` manda um arquivo por chamada, e o juiz espera ler e gravar arquivos. A fase 4 resolve.
3. **As fontes:** nenhum adaptador lista as sessões de uma pessoa, e o job roda com `fontes=()`. A fase 3 resolve.
4. **O estado `candidato`:** resolvida na fase 5 (o modo candidato do validador, o `catalogo.ESTADOS` e a descoberta que devolve o rascunho nesse estado).
5. **O painel:** o protótipo mostra contagens exatas, nota e 12 meses; as tabelas têm faixas com supressão, `taxa_pessoas` e a janela de 90 dias. A fase 6 escolhe pelas tabelas.
6. **Nomes de ferramenta no núcleo:** os nomes de ferramenta no `juiz_pessoas`, a superfície "code/cowork", as etapas `bep:<skill>` no `contrato.py` e um trecho de SQL no `job.py`. Vão para os adaptadores na fase 3.
7. **O `uso.py`** ficou no `monitoramento` (o BEP o usa preso a este repositório).
8. **A versão do catálogo** passou de `666c907b65c1` (a do BEP em 1a9a872) a `693704dcc6e4`: saiu a referência a uma pasta que não existe, no `pessoa-confere-antes-de-usar`. O gabarito foi regerado, e os rótulos continuam valendo. O BEP passa a usar esta versão quando consumir o repositório.

## O pedido da crítica adversarial (fase 7)

> Leia este repositório inteiro como adversária. Procure: dado real no git (nome, e-mail, valor, conversa) inclusive no histórico; o nome de uma ferramenta fora do adaptador dela; tabela sem camada semântica; caminho em que o sal ou um segredo apareça; caminho em que um texto sem máscara chegue ao juiz, à descoberta ou a uma tabela; supressão de grupo pequeno que se fure por soma ou por diferença entre versões; teste que passa sem provar o que diz. Para cada achado: arquivo e linha, o cenário que falha e a gravidade. Não corrija; devolva a lista.

(A ser completado ao fim da fase 6, com o que as fases 3 a 6 trouxerem.)

# O painel dos behaviors no Claude Data

O painel c1 mostra ao time de enablement como as pessoas praticam os behaviors do catálogo e quais behaviors novos a descoberta achou. Ele vai para o **Claude Data**, o assistente de dados do Claude conectado à plataforma de dados da empresa, e lê só as tabelas que o job do módulo grava.

Esta pasta traz o painel pré-montado:

| Arquivo | O quê |
|---|---|
| `c1-behaviors.html` | o painel, no desenho do protótipo c1, com dados fictícios embutidos para a demonstração. Abre direto no navegador, sem rede |
| `consultas/agregado/*.sql` | as consultas que o time de enablement lê, uma por visual, só sobre as tabelas sem pessoa |
| `consultas/individual/*.sql` | as consultas dos trechos, que exigem o grupo de leitura individual |
| `consultas.json` | a lista das consultas, o acesso de cada uma e o padrão de cada filtro |
| `montar.py` | gera os blocos do HTML (textos e dados fictícios) e as consultas com os nomes da Instalação |

Os rótulos do painel e o título e a descrição de cada consulta ficam no arquivo de textos, `plataforma/pessoas/textos/pt.json`, nas seções `painel` e `painel_consultas`.

## As consultas

O SQL é padrão. O catálogo e o schema aparecem como `{catalogo}.{schema}`, e os filtros como `{{nome}}`, que o Claude Data preenche. O que muda de uma plataforma para outra fica num arquivo de dialeto do exemplo de implantação, em `instalacao/`. Hoje, esse arquivo só troca o `FETCH FIRST n ROWS ONLY` pelo `LIMIT n`.

| Id | Visual | Tabelas | Acesso |
|---|---|---|---|
| `00_meses` | o seletor do mês e a cobertura da empresa | `company_coverage` | agregado |
| `00_catalogo` | os nomes e as dimensões dos behaviors | `behavior_catalog` | agregado |
| `01_custo` | os números do alto: custo, tokens, dólares por milhão | `load_cost` | agregado |
| `02_areas` | as áreas lado a lado | `company_behavior_practice`, `company_coverage` | agregado |
| `03_ranking` | o ranking dos behaviors | `company_behavior_practice` | agregado |
| `04_mapa` | o mapa de calor e a evolução mês a mês | `company_behavior_practice` | agregado |
| `05_insights` | os insights e a visão detalhada de uma área | `company_behavior_practice` | agregado |
| `06_shadow` | os behaviors novos e o alerta de risco | `new_behavior` | agregado |
| `07_shadow_formas` | as variações de um behavior novo | `new_behavior_variation` (slice `window`, fora o original) | agregado |
| `07b_shadow_formas_contagem` | a contagem e a % de cada variação (a seta do ranking e as variações no detalhe) | `new_behavior_variation` (slice `window`) | agregado |
| `08_detalhe_behavior` | a visão detalhada de um behavior | `company_behavior_practice` | agregado |
| `10_trechos_behavior` | os exemplos de um behavior (o trecho e o porquê do juiz) | `person_behavior_observation` | **individual** |
| `11_trechos_shadow` | o exemplo de um behavior novo | `new_behavior_observation` | **individual** |

**As regras que os testes conferem** (`testes/test_painel_claude_data.py`):
- Cada consulta só cita tabelas e colunas que existem na camada semântica (`plataforma/pessoas/semantica/`).
- **Nenhuma consulta agregada lê tabela individual,** e nenhuma tem função de agregação nem conta. Ela lê as células como a tabela as publica, e as poucas contas do painel (a soma do custo de um mês, a média das dimensões com número, a diferença entre dois meses comparáveis) só usam células com número.
- **Nada reabre um grupo escondido:**
  - nenhuma consulta soma faixa nem usa a célula suprimida para chegar a uma contagem;
  - nenhuma lê uma versão antiga da tabela (o histórico de versões da plataforma);
  - o painel só compara dois meses quando os dois têm número e a mesma versão do catálogo.
- **As consultas individuais** leem só as tabelas individuais com trecho e dizem, no cabeçalho, que exigem o grupo de leitura individual. Elas nunca devolvem a pessoa, a conversa, o time, o dia nem o id do evento, e só trazem trechos de um behavior ou de um behavior novo com 5 pessoas distintas ou mais **com trecho**: a linha sem trecho (vencida, anulada, do fecho ou de risco crítico) sai antes da conta. As linhas que saem também são de 5 pessoas ou mais: cada pessoa dá no máximo 2 trechos, e o corte (40 ou 20 linhas) cheio traz 20 ou 10 pessoas.
- Cada filtro tem um padrão que prende o valor, sem aspa, barra nem espaço. O `month` aceita só o último dia de um mês, e o começo da janela dos trechos (90 dias antes) sai dele na consulta, sem filtro próprio: duas rodadas nunca diferem de um dia só.
- O HTML não usa rede nem `innerHTML`.
- Os blocos do HTML são os que o `montar.py` gera.

## O que o painel mostra, comparado ao protótipo

O protótipo (`artefatos/paineis/c1-behaviors.html`, no projeto BEP) foi desenhado com dados inventados na forma da `person_behavior_observation`: contagens exatas, uma nota por ocorrência e 12 meses livres. O painel mostra só o que as tabelas têm.

| Visual | No protótipo | No painel, pelas tabelas |
|---|---|---|
| O período | de um mês a outro, somando as ocorrências | o mês de referência. Cada número é a janela de 90 dias que termina nele (`month`), e meses vizinhos se sobrepõem. O mapa mostra 6 ou 12 dessas janelas |
| A nota | praticou sobre praticou mais oportunidade, por ocorrência | a `practice_rate`: das pessoas elegíveis (3 gatilhos ou mais), quantas praticam (2/3 ou mais). A base por conversa (`capped_practiced` de `capped_triggers`) só aparece no detalhe, quando há 20 conversas ou mais |
| A nota geral | todas as ocorrências somadas | a média simples das taxas das dimensões com número, rotulada "média das dimensões" (não é nota de time) |
| O custo | uma estimativa por conversa | `load_cost`, dos meses fechados da janela, somado por mês no painel. O mês com menos de 5 pessoas sai oculto e é contado à parte |
| As pessoas por área | a contagem exata | a faixa (`pessoas_observadas`: até 4, 5 a 9, 10 a 19, o número de 20 em diante) |
| A área oculta | um cartão inteiro hachurado | o time com menos de 5 pessoas não existe como grupo: vai para "outros times". A célula escondida (`protecao`) fica hachurada, sem dizer se é a do grupo pequeno ou a que saiu junto |
| As áreas lado a lado | a pílula "indo bem" ou "pode melhorar" e o traço da média das áreas | sem pílula, porque o painel não avalia time. O traço é a empresa, e a ordem é fixa, sem ranking de times |
| A tendência | a diferença entre dois meses quaisquer | só entre meses com número e a mesma versão do catálogo, nunca "mista". Senão, "não compara". A troca de versão fica marcada no cabeçalho do mapa |
| O insight "puxada por" uma área | a área com a pior queda | saiu: seria um ranking de times |
| O detalhe "por área" | as áreas ordenadas pela nota | as áreas em ordem fixa |
| O mapa dos behaviors novos | conversas por mês e por área | a presença entre o `first_month` e o `last_month`, e o total do sorteio (`sampled_occurrences`; vezes 5 é a estimativa). Sem área: a descoberta não guarda time |
| O tipo do behavior novo | "novo" ou "variante de" um behavior | o mesmo: "novo" (`visible`) ou "variação de <behavior>" quando ele bate com um behavior do catálogo (`catalog_variation`, `catalog_behavior`). O texto mantém a relação visível, por escolha do dono do produto (2026-11-25); na tabela, ele continua `catalog_variation`, à parte dos behaviors novos (D108). O alerta de risco crítico aparece à parte |
| As variações de um behavior novo | a seta no ranking e a seção no detalhe, com a contagem e a % de cada variação, o exemplo e o filtro das ocorrências pela variação | a seta e a seção, com o original e as variações da `new_behavior_variation` (a relação e "desde") e, desde a D122, a contagem do sorteio e a % de cada variação no behavior novo, da mesma tabela, no total da janela (no detalhe, também as pessoas em faixa). A variação com menos de *k* pessoas (e a que sai junto, para a soma não a revelar) aparece oculta, como as outras células protegidas. Uma conversa com duas variações conta nas duas, e as % podem passar de 100. Na variação de um behavior do catálogo, a linha do behavior novo não tem número próprio (não há original). Clicar numa variação abre o detalhe com ela em destaque; os trechos não se filtram por variação (ver A_CONFIRMAR) |
| A ordem das "Áreas lado a lado" | pela nota, a melhor primeiro (só no protótipo) | fixa (D92) |
| A lista de ocorrências | cada uma com o dia, a área e o código da pessoa, abrindo a conversa | não há lista por pessoa. Os trechos vêm sem pessoa, conversa, time nem dia, só com 5 pessoas ou mais, e só para quem tem a leitura individual |
| "Ver na conversa" | a conversa com o trecho realçado | saiu: a conversa inteira não está em tabela nenhuma. Ficam o trecho e o porquê |
| "Concordo" e "Discordo" | botões que não gravavam | saíram: não há tabela para isso (A_CONFIRMAR) |
| O botão PT e EN | os dois idiomas na página | o idioma vem da configuração (`--idioma`, o arquivo de textos daquele idioma). Sem a tradução, cai no português |
| A fonte | carregada de fora | a fonte do sistema: a página não usa rede |
| O behavior em calibração | não existia | a célula "cal.", sem número |
| O nível observado | não está no c1 | fica no painel da empresa do módulo (`plataforma/pessoas/assets/painel-capacitacao.html`) |

**Hoje, os 10 behaviors do catálogo estão em calibração.** Com os dados reais, o painel mostra "cal." em toda célula de prática até um behavior passar a medido. Na demonstração, nove fazem de conta que são medidos, para o desenho aparecer.

## Como levar ao Claude Data

**Antes:**
- o job do módulo já gravou as tabelas pelo menos uma vez;
- o acesso restrito está feito, como no `instalacao/GUIA.md` (§3):
  - o time de enablement lê só as tabelas da empresa, as da descoberta sem pessoa e o catálogo;
  - só o grupo de leitura individual lê as quatro individuais e a `new_behavior_observation`.

### 1. Gerar as consultas da Instalação

```
python -I painel/montar.py consultas --catalogo <catalogo> --schema <schema> --saida <pasta fora do git> --dialeto <arquivo de dialeto do exemplo, em instalacao/>
```

A pasta recebe:
- um `.sql` por consulta, já com os nomes da Instalação;
- o `consultas-para-certificar.json`, com o título, a descrição, o SQL, o acesso e o padrão de cada filtro.

### 2. Conectar

Quem administra o Claude da organização liga o conector da plataforma de dados no Claude Data. A conta que vai compartilhar o painel deve ler **só** o que o time de enablement pode ler: as tabelas da empresa, as da descoberta sem pessoa e o catálogo. Confira rodando a `00_meses` numa conversa com o conector.

### 3. Carregar as consultas

- **Certifique as agregadas** (`00_meses` a `08_detalhe_behavior`, com a `07b_shadow_formas_contagem`), cada uma com o título e a descrição do `consultas-para-certificar.json`.
  - Cada `{{nome}}` vira um filtro com a regra do padrão. A regra prende o valor; sem ela, o filtro aceitaria qualquer texto.
  - A certificação vale para a organização inteira: certifique só o que alguém pediu, e só estas.
- **Não certifique as individuais** (`10_trechos_behavior` e `11_trechos_shadow`). Quem tem a leitura individual as roda na própria sessão, com o próprio acesso.
  - Esta leitura não entra no registro de acessos (`individual_access_log`): o registro é de cada leitura do individual de uma pessoa, e estas consultas não citam pessoa nem trazem menos de 5. O detalhe até o trecho fica neste framework pela decisão do produto de 2026-11-25 (opção c); a semântica da `person_behavior_observation` e da `new_behavior_observation` descreve as duas leituras.

### 4. Montar o painel

Numa conversa com o conector, anexe o `c1-behaviors.html` e peça um painel com o mesmo desenho, ligando cada visual à consulta certificada de mesmo id. No HTML:
- só a função `consulta()` muda: ela passa a devolver o resultado da consulta certificada, rodada com os mesmos parâmetros;
- o bloco `dados` sai, e com ele a etiqueta "dados fictícios";
- uma consulta que a conta não lê devolve `null`, e o visual dela mostra o aviso em vez dos trechos;
- os nomes dos times vêm do bloco `nomes_dos_times`, com o código do time e um nome, nunca uma pessoa.

**Confira antes de compartilhar:**
- as células ocultas aparecem hachuradas, sem número;
- a tendência diz "não compara" onde o catálogo mudou;
- a seção dos exemplos mostra o aviso da leitura individual.

### 5. Compartilhar com o time de enablement

- Compartilhe o painel e os resultados ao vivo **só das consultas agregadas**, com as regras dos filtros.
- Quem abre o painel vê os resultados com o acesso de quem compartilhou. Por isso, quem compartilha tem de ser a conta do passo 2, que só lê as tabelas da empresa.

### 6. O que nunca compartilhar

- **As consultas individuais** (`10_trechos_behavior`, `11_trechos_shadow`) em resultado ao vivo. Elas rodariam com o acesso de quem compartilhou, e o time leria os trechos sem a leitura individual.
- **Qualquer consulta sobre as tabelas individuais** (`person`, `judged_conversation`, `person_behavior_observation`, `person_level`, `new_behavior_observation`) ou sobre o controle com pessoa (`individual_access_log`).
- **A leitura do individual de uma pessoa.** Ela é a consulta individual do módulo, que registra o acesso antes de ler, só a pedido da pessoa que contesta (`instalacao/GUIA.md`); nunca um visual do painel.
- **Uma conta que reabra o que está escondido:**
  - a soma de faixas;
  - a empresa menos os times;
  - a diferença entre versões da mesma tabela (o histórico da plataforma);
  - a comparação entre janelas de versões diferentes do catálogo.
- **Uma cópia dos trechos** (exportação, captura de tela, colar num canal).
- **Um ranking de times** ou qualquer uso do painel para avaliar pessoas.

### 7. O idioma

Os rótulos saem do arquivo de textos do idioma da configuração (`"idioma": "pt"` por padrão). Para gerar o painel noutro idioma, rode `python -I painel/montar.py html --idioma en`. O que faltar no arquivo do idioma sai em português.

## A_CONFIRMAR

- **A ligação ao vivo:** o nome do conector, a forma de cada chamada (a ferramenta e os argumentos) e a regra de cada filtro, na Instalação de teste (fase 8). O HTML isola isso na função `consulta()`.
- **O dialeto:** o arquivo do exemplo cobre o `LIMIT`. Ainda não foi provado na plataforma: o `DATE '...'` e o nome em três partes.
- **Os limiares do painel:** o 50% do tracejado, os 60% de "ponto forte" e a queda de 8 pontos do "atenção". Eles vêm do protótipo, não de uma decisão.
- **O mínimo de 5 pessoas** para mostrar trechos nas consultas individuais: foi escolhido aqui, mais apertado que o grupo publicado da descoberta (3).
- **Quem lê os trechos e se a leitura fica registrada.** A decisão do produto de 2026-11-25 (opção c, sobre a D93 contra a D117 e a D118) põe o detalhe até o trecho neste framework, e o BEP desliga os textos individuais. Ficam para confirmar:
  - se basta o grupo de leitura individual, ou se cada rodada da 10 e da 11 também entra no registro de acessos. Uma consulta SQL não grava; registrar pede uma peça do módulo que grave antes e rode a consulta, e uma coluna nova no registro (sem pessoa), com a camada semântica;
  - a chave dos textos individuais (ligada aqui, desligada no BEP) ainda não existe no núcleo. Com os textos desligados, a `evidence` vem nula e as duas consultas devolvem nada.
- **O *k* da contagem por variação** (`descoberta.k_formas`, padrão 3, o mesmo do behavior novo; D122): recomendado pela orquestradora, a confirmar pelo dono do produto. Com 5, quase toda variação de um behavior novo de 3 a 4 pessoas sai oculta.
- **O filtro dos trechos por variação** (proposta da D122, não construída): fica barato, porque a `new_behavior_observation` já guarda a variação em `variation_id` (o `new_behavior_id` no original, o id da variação nas outras) e não precisa de coluna nova. Seria só no caminho restrito (a `11_trechos_shadow`, com um filtro `variation_id = '{{variation_id}}'` e as mesmas 5 pessoas com trecho, contadas na variação) e só para variação publicada, com número na `new_behavior_variation`. Espera o dono do produto.
- **"Concordo" e "Discordo"** sobre a análise de um trecho: não há tabela de destino.
- **Os nomes dos times:** de onde vêm na Instalação (a configuração do painel da empresa usa `times`).
- **A chave `idioma` da configuração:** o `montar.py` recebe o idioma por `--idioma`; ler a chave da configuração do módulo fica para quando ela existir no núcleo. O `en.json` ainda não existe, então tudo sai em português.
- **Os dados reais:** hoje os 10 behaviors estão em calibração, e o painel com as tabelas reais mostra "cal." em toda célula de prática.

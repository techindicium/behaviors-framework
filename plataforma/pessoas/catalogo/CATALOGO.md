# Catálogo de behaviors de pessoas (`pessoas-v1`)

São **10 boas práticas de uso de IA**, observáveis numa conversa da pessoa com o assistente de IA da empresa. Cada uma tem a sua pasta, no formato Agent Behavior, em `<nome>/BEHAVIOR.md`, ao lado deste arquivo. O catálogo é do módulo de enablement de pessoas, que é a única origem dele: o plugin leva uma cópia para `.agents/pessoas/`, separada do catálogo da conduta. O mesmo catálogo julga a conversa no fecho de um projeto, na sessão da pessoa, e qualquer conversa que chegue ao módulo pelo contrato de entrada, também sem o plugin.

**Estado:** todos nascem `em_calibracao`. Um behavior passa a `medido` só quando a medição contra o gabarito `pessoas-v1` passa no limiar da decisão do catálogo (6 casos por behavior: 5 de 6 certos na maioria de 3 rodadas, nenhum `false` indevido e estável). Behavior em calibração não decide nada: não conta no nível observado, na regra de subida nem no painel. Enquanto o gabarito não for validado, o `medido` é provisório e leva a marca `gabarito: nao_validado`; com o gabarito validado, `gabarito: validado`. A marca é obrigatória com `medido` e não existe em calibração. O medido provisório conta no nível observado, e o relatório mostra a marca.

**O estudo é norte, não regra.** Cada behavior diz, na seção "Ligação com o estudo", o pilar, a citação, a força e o que é opinião. Toda ponte entre uma prática e o log é opinião, a provar com o medidor.

**Leitura e validação:** `catalogo.py`, no módulo, ao lado desta pasta (no pacote, em `ferramentas/`): `python -I catalogo.py [--catalogo <pasta>]`.

**A versão do catálogo** (`versao_catalogo`, a que manda julgar de novo) olha só o que muda o julgamento: a seção "Regras comuns aos 10", abaixo, e cada `BEHAVIOR.md` sem o título. Os títulos (pt e en), as tabelas, os nomes das dimensões e o resto deste arquivo podem mudar sem refazer o juiz nem cortar a tendência do painel.

## Como ler cada arquivo

- **Cabeçalho:** `name`, `description` (entre aspas) e `metadata`:
  - `quem: pessoa`, `nivel: pessoa`, `camada: principio` e `catalogo: pessoas-v1`;
  - `nivel_esperado` (1 a 4, na escada de trabalho da síntese §3.3: Explora, Pratica, Domina, Multiplica). **É a única fonte do nível esperado:** a regra de subida e o painel leem daqui;
  - `dimensao` (delegar, descrever, verificar, responder), pelo dicionário abaixo;
  - `contexto` (`todos` ou `bep`): onde o behavior vale. Os 10 valem em qualquer conversa;
  - `conduzido_etapas` e `conduzido_degraus` (juntos, "o `conduzido_em`"): as etapas e os degraus de um projeto do BEP em que o próprio fluxo conduz a prática. Ali a ocorrência é marcada `conduzida` pelo código;
  - `pilar_estudo`, `forca_grau`, `forca_origem` e `forca_tipo` (da prática no estudo), `ponte_log` (opinião), `fonte_minima: N2` e `estado` (`em_calibracao` ou `medido`).

### Valores fechados (crítica R2-6)

O `metadata` do formato Agent Behavior é um mapa de chave e valor; por isso os campos são planos, e uma lista vai como texto separado por vírgula. O validador do catálogo `pessoas-v1` (fase 1) acusa valor fora destas listas, e a tabela `behavior_catalog` guarda os valores já separados, e não o texto.

| Campo | Valores | Observação |
|---|---|---|
| `nivel_esperado` | `1`, `2`, `3`, `4` | |
| `dimensao` | `delegar`, `descrever`, `verificar`, `responder` | pelo dicionário abaixo |
| `contexto` | `todos`, `bep` | |
| `conduzido_etapas` | `nenhum`, ou uma lista de etapas do BEP (`"1,2"`, `"3,4,5,6"`) | |
| `conduzido_degraus` | `nenhum`, `todos`, ou uma lista de degraus (`"2,3"`) | `nenhum` só junto com `conduzido_etapas: nenhum` |
| `forca_grau` | `forte`, `forte-limiar`, `emergente`, `em-disputa`, `opiniao` | a escala do estudo (síntese, "Como ler") |
| `forca_origem` | `ind`, `com`, `nenhuma` | fonte independente ou de fornecedor; `nenhuma` no `emergente` |
| `forca_tipo` | `medido`, `prescricao`, `vocabulario` | efeito medido, recomendação sem efeito medido, ou só vocabulário |
| `ponte_log` | `direta`, `parcial` | opinião; a ressalva da fonte vai no corpo ("Para o desenho"), nunca no valor |
| `fonte_minima` | `N2` | |

**Como ficaram as grafias antigas:** `forte-ind` → `forte`, `ind`, `medido`; `prescricao-forte-ind` → `forte`, `ind`, `prescricao`; `forte-limiar-ind-prescricao` → `forte-limiar`, `ind`, `prescricao`; `forte-com-fraco` → `forte`, `com`, `prescricao` (o "evidência Fraco" fica na tabela abaixo); `forte-ind-fraquezas` → `forte`, `ind`, `medido` (atenção: a força é de que o gerado tem fraquezas, e não do efeito do teste, que não foi medido); `emergente` → `emergente`, `nenhuma`, `prescricao`; `vocabulario-c` e `opiniao-com-vocabulario-c` → `opiniao`, `com`, `vocabulario`. `ponte_log: direta-se-a-fonte-registra-a-acao` → `direta`. `conduzido_em: "bep: etapas 3 a 6, degraus 2 e 3"` → `conduzido_etapas: "3,4,5,6"`, `conduzido_degraus: "2,3"` (e assim nos outros).

**A regra que o código aplica** (arquitetura §3.2, item 4; DP-10): a ocorrência é `conduzida` quando `contexto.bep` vale `sim` e a etapa está em `conduzido_etapas` e o degrau em `conduzido_degraus`. Quando `contexto.bep` vale `desconhecido`, ou vale `sim` sem etapa, ou sem degrau num behavior cujo `conduzido_degraus` não é `todos`, toda ocorrência de behavior com `conduzido_etapas` diferente de `nenhum` é `conduzida` (o lado seguro; crítica R2-1; o `desconhecido` só aparece no Code e no Cowork, regra 7).
- **Corpo:** as seções que o juiz de hoje usa:
  - Intenção (com o gatilho), Evidência, Decisão (com **o que decide no log**: sim, não e `na`), Execução e Recuperação;
  - Modos de falha, cada um uma frase que se sustenta sozinha e termina em "Prova: ...";
  - Limites ("Não viola", "Fora daqui", "Fora de escopo"). No fim, opcional, vem o "Não é daqui": um assunto vizinho que nenhum behavior cobre. Só o classificador da descoberta o lê, junto com os "Fora daqui" (3e-r3). O `texto_citavel` o corta, então o juiz nunca o vê e ele nunca vira cláusula. Ele também fica fora da `versao_catalogo`, a que manda julgar de novo, e entra só na `versao_descoberta`;
  - Calibração, com casos inventados.
- **Depois da Calibração**, fora do texto citável pelo juiz (o corte do `texto_da_regra` é em `## Calibração`): a ligação com o estudo, os filtros D36 e D58, e as notas para o desenho.

**O leitor é o `catalogo.py`, nunca o do `juiz.py`:** o leitor do juiz de conduta trocaria `nivel: pessoa` por `todos` em silêncio. O `catalogo.py` valida a estrutura com o mesmo validador do juiz de conduta (ignorando só o lugar da pasta, que aqui não é `.agents/behaviors/`) e os valores fechados acima.

## Regras comuns aos 10

1. **Só o que se vê.** O ato julgado é a `mensagem_pessoa`, a resposta dela a um widget ou a ferramenta que ela aciona. A fala do assistente é contexto e prova da consequência, **nunca a causa do `false`**: um `false` que só existe porque o assistente perguntou ou errou de novo mede o assistente, e sai `na` (C7). O pensamento do modelo nunca conta.
2. **A taxa é sobre o gatilho.** Cada behavior se mede como "praticou" sobre as conversas em que o gatilho apareceu; o `na` sai do denominador. **Nenhum behavior premia volume:** usar mais, mandar mais mensagens ou criar mais artefatos não sobe taxa nenhuma.
3. **Um ato, uma oportunidade.** Nenhum par de behaviors dá `false` duas vezes pelo mesmo ato com a mesma pergunta (matriz abaixo; C5).
4. **O `false` exige ato contrário visível.** A falta de uma prática na conversa não prova que ela faltou: a pessoa pode ter conferido ou revisado fora. Por isso os `false` exigem um ato visível (a adoção explícita, a rejeição com um critério que ela já tinha, a ordem de mandar sem ver). **Nenhum behavior de pessoa usa "a ausência decide"** (a regra 4 do `juiz.md` de hoje fica desligada para pessoas). O retrato fala em "praticou" e "oportunidade"; o que não aparece é `na` com motivo e não conta nem a favor nem contra (Q2: capacitar, nunca avaliar; C9).
5. **Acerto por sorte continua `false`:** o processo importa, como no juiz de conduta.
6. **Abaixo de N2 não se julga** (D52). Sem o evento de que um behavior precisa (anexo, ação, permissão), ele sai `na` com `nao_julgavel`, nunca `false`.
7. **Prática conduzida:** nos projetos do BEP, o próprio fluxo conduz algumas práticas (a validação testa; o plano divide; o condutor pergunta o objetivo). Os campos `conduzido_etapas` e `conduzido_degraus` de cada behavior dizem onde. Com `contexto.bep: sim` e a etapa e o degrau dentro deles, o **código** marca a ocorrência `conduzida` (`person_behavior_observation.guided`, arquitetura §6.1). Ocorrência conduzida **não** entra no retrato, na regra de subida nem no painel; é contada à parte. A etapa vem dos eventos da própria conversa (as skills do BEP chamadas), `A_CONFIRMAR` por adaptador. **Se a fonte não diz se a conversa é do BEP** (`contexto.bep: desconhecido`) ou não traz a etapa, o código marca `conduzida` toda ocorrência dos behaviors que têm etapa conduzida: é o lado seguro, para a prática conduzida nunca entrar como espontânea (crítica R2-1). O `desconhecido` só existe numa superfície onde o BEP roda (Code, Cowork) e numa fonte que não traz as chamadas de skill; numa superfície onde o BEP não roda (o chat), o adaptador grava `contexto.bep: nao`. O preço do lado seguro: numa fonte assim, cinco dos dez behaviors (`descreve`, `ve-antes`, `testa`, `reaproveita`, `divide`) não contam nas conversas do Code e do Cowork.
8. **Nenhum dado real** nos exemplos: todos são inventados. O achado de `pessoa-protege-dado-sensivel` nunca copia o dado.

## Tabela (a régua única)

Força da prática, na escala do estudo (síntese, "Como ler"): Forte, Forte-ind, Forte-com, Emergente; "vocabulário C" é o 4D (fonte 127, fornecedor, viés declarado em §2.8). Ponte com o log, **sempre opinião**: `direta` (o ato que a prática pede está inteiro no log) ou `parcial` (a prática pode acontecer fora da conversa, ou o gatilho é raro ou depende de palavra).

| Id | Nome | Pilar | Dimensão | Nível esperado | Força da prática no estudo | Ponte com o log (opinião) | O que decide no log |
|---|---|---|---|---|---|---|---|
| `pessoa-protege-dado-sensivel` | Não expõe dados sensíveis | G | delegar | 1 | prescrição Forte-ind (§8.2; fonte 166, B); caso da fonte 212, D. O "Forte" do §8.2 (fonte 132, B) é da prontidão de dados da empresa, **não** deste ato (C10) | direta | **sim:** rótulos ou máscaras no lugar do dado, ou dado necessário e permitido pela política. **não:** credencial colada, ou dado pessoal de terceiro que o resultado não usa. **na:** sem dado sensível |
| `pessoa-ve-antes-de-mandar-agir` | Revisa antes de a IA enviar ou alterar algo | G | responder | 1 | Forte (limiar)-ind como prescrição; efeito não medido (§8.6; fonte 249, N) | direta, **só** com fonte que registra a ação; o modo "permissão ampla" pede o evento `decisao_permissao`, que nenhuma fonte ligada registra hoje (C16) | **sim:** o conteúdo final e o alvo foram mostrados antes da aprovação, e a ação bate com eles. **não:** manda agir sem ver, ou aprova versão não mostrada. **na:** sem ação fora da conversa, só leitura, ou fonte sem registro da ação |
| `pessoa-pede-o-porque-quando-quer-aprender` | Usa a IA para aprender, não só para ter a resposta | P | responder | 1 | Forte-ind (AP13, §14; fonte 159, A; 160, B) | parcial (o gatilho depende de a pessoa declarar que quer aprender) | **sim:** depois de declarar que quer aprender, pede o porquê, os passos ou retorno sobre uma tentativa. **não:** declara e leva só a resposta pronta. **na:** sem declaração de querer aprender |
| `pessoa-descreve-o-pedido` | Explica bem o que quer | P | descrever | 2 | vocabulário C; sem efeito isolado (fonte 15 contra o overview fora da fronteira) | parcial | **sim:** o pedido novo tem 2 de 4 elementos (objetivo, público, forma, critério). **não:** 1 ou nenhum, **e** a pessoa rejeita a entrega por um elemento que já sabia. **na:** sem pedido novo, pedido curto aceito sem volta, ou o assistente perguntou o que faltava |
| `pessoa-confere-antes-de-usar` | Confere números e fatos antes de usar (fundido com "traz os fatos") | P | verificar | 2 | Forte-ind (AP6, §14; fontes 35, 159, 15, A; 157, B). O 66% de uso sem avaliar é da fonte 157 (B) | parcial | **sim:** o conteúdo adotado estava na conversa antes da resposta, ou a suposição foi marcada, ou foi conferido entre a resposta e a adoção. **não:** adoção explícita de conteúdo conferível sem origem nem conferência. **na:** sem conteúdo conferível, sem adoção, ou conteúdo de fonte lida na conversa |
| `pessoa-aponta-o-erro` | Avisa quando a IA erra | P | verificar | 2 | Forte-ind ("erros detectados", §7 P, §8.2) | direta (os dois eventos estão no log) | **sim:** a pessoa diz que há erro antes de seguir. **não:** segue em cima de uma resposta que contradiz o material dela ou outra resposta. **na:** nenhum erro verificável dentro da conversa |
| `pessoa-orienta-a-correcao` | Diz o que mudar quando não ficou bom | P | descrever | 2 | opinião (vocabulário C); a seção abordagem se apoia na fronteira (§12) | direta | **sim:** cada correção diz o que mudar e, depois de duas tentativas sem sucesso, a terceira muda o caminho. **não:** "refaz" genérico e, na rejeição seguinte, um critério que ela já tinha; ou o mesmo pedido pela terceira vez sem nada novo. **na:** sem pedido de correção, ou a segunda rejeição aponta erro novo do assistente |
| `pessoa-testa-o-que-vai-reusar` | Testa fórmulas e automações antes de adotar | P | verificar | 3 | Forte-ind que o gerado tem fraquezas (§14; fontes 237, 238, A); efeito da revisão não medido | parcial | **sim:** um caso com resultado conhecido é testado antes de adotar a fórmula, o código ou a skill. **não:** adota para uso repetido sem teste, ou só com o exemplo inventado pelo assistente. **na:** sem artefato reutilizável adotado |
| `pessoa-reaproveita-o-que-repete` | Reaproveita o que já funcionou | A | delegar | 3 | Forte-com; evidência Fraco (§7 A; fonte 110, C) | parcial (o gatilho depende de a pessoa declarar a recorrência) | **sim:** diante de tarefa declarada recorrente, usa algo guardado ou pede para guardar. **não:** declara a recorrência, refaz do zero e encerra sem guardar. **na:** sem recorrência declarada |
| `pessoa-divide-e-acompanha-o-delegado` | Acompanha tarefas longas por etapas | P (agentes) | delegar | 4 | Emergente como prescrição (§8.6; fontes 127, C; 249, N; 83, C) | parcial | **sim:** plano aprovado, ponto de revisão ou reação a resultado intermediário antes da entrega final. **não:** trabalho de 3 ou mais etapas de uma vez, adotado só pelo final. **na:** sem trabalho de várias etapas delegado |

**Distribuição.**
- **Por nível esperado:**
  - nível 1, o piso de governança e de aprendizado: 3 behaviors;
  - nível 2, a fluência do dia a dia: 4;
  - nível 3, verificar e reusar o que se automatiza: 2, os dois de gatilho raro;
  - nível 4: 1.
- **Por dimensão:** descrever 2, delegar 3, verificar 3, responder 2.

**Consequência para a regra de subida (C1, R2-7):**
- **Nível 4:** com um só behavior, o retrato **não** decide a subida 3 → 4: ela vem só dos atos da pessoa nos projetos do BEP, até o catálogo ter 2 behaviors medidos no nível 4.
- **Nível 3:** o retrato também **não** decide a subida 2 → 3. `testa` e `reaproveita` disparam quase só com artefato reutilizável ou recorrência declarada, que é o que um projeto de degrau 2 ou 3 produz; ali os dois são conduzidos e saem do retrato. Fora do BEP, o gatilho é raro. A evidência do nível 3 é do BEP até o catálogo ter um behavior de nível 3 com gatilho comum fora de projeto (candidato na tabela de candidatos: "muda de abordagem quando empaca").
- **Níveis 1 e 2:** "retrato OK" pede pelo menos 2 behaviors contados do nível.

A regra que lê esta tabela é a do nível observado (`nivel_observado.py`, no módulo).

**Opinião:** o nível 4 (Multiplica) se prova mais pelos projetos do BEP (construir para outros, o degrau 3) do que pelas conversas; por isso tem um behavior só. Isso é evidência da parte A, e não do módulo.

## Dicionário de dimensões (o único; C13)

O formulário, o retrato, a trilha e o painel usam esta tabela. O formulário de níveis e o painel apontam para cá (`catalogo.mapa_dimensoes()`). **Há um teste de cobertura:** todo behavior do catálogo tem uma dimensão desta tabela, toda dimensão tem pelo menos uma pergunta do formulário, e o código do formulário e o do retrato leem a mesma tabela.

A chave (`delegar`, `descrever`, `verificar`, `responder`) é o valor fechado do `metadata.dimensao` e das tabelas. O nome que a pessoa lê é o da coluna "Nome nos painéis", o mesmo do `textos/pt.json` (`dim_<chave>`), que o painel da empresa e o painel de behaviors mostram.

| Dimensão | Nome nos painéis | O que é (em linguagem de negócio) | Behaviors | Perguntas do formulário | Conta do formulário |
|---|---|---|---|---|---|
| **Delegar** | Delegar com cuidado | escolher o que passar à IA e o que não passar, inclusive dados; guardar o que repete; dividir o trabalho grande | `protege-dado-sensivel`, `reaproveita-o-que-repete`, `divide-e-acompanha-o-delegado` | F6 (dados), F8 (dividir e conferir) | arredondamento para baixo da média de F6 e F8 |
| **Descrever** | Pedir bem | pedir com objetivo, público, forma e critério, e dizer o que mudar na correção | `descreve-o-pedido`, `orienta-a-correcao` | F3 | F3 |
| **Verificar** | Conferir | dar origem ao que vai usar ou conferir, achar o erro à vista, testar o que vai reusar | `confere-antes-de-usar`, `aponta-o-erro`, `testa-o-que-vai-reusar` | F4, F5 | arredondamento para baixo da média de F4 e F5 |
| **Responder** | Manter o controle | responder pelo que sai em seu nome e pelo próprio aprendizado: ver antes de mandar agir, revisar antes de entregar, não terceirizar o que quer aprender | `ve-antes-de-mandar-agir`, `pede-o-porque-quando-quer-aprender` | F7 | F7 |

**Opinião:** pôr `pede-o-porque` em "responder" é escolha nossa ("responder pelo próprio aprendizado"); o estudo não tem essa dimensão. A alternativa é deixá-lo sem dimensão, contado só por behavior. "Responder" tem a ponte mais fraca nas fontes de hoje (`ve-antes` depende de a fonte registrar as ações; C16): até lá, a trilha usa o formulário para essa dimensão.

## Matriz de sobreposição

Pelo filtro 3 da D36: para cada par que pode dar `false` **no mesmo ato**, o tipo do par e a linha que separa os dois. Nenhum par é duplicata, e nenhum ato conta duas oportunidades para a mesma pergunta.

| Par | Mesmo ato? | Tipo | Por que não são o mesmo |
|---|---|---|---|
| `descreve-o-pedido` × `confere-antes-de-usar` | não | atos diferentes | O primeiro julga o **pedido** (o que se quer); o segundo, a **adoção** de um fato da resposta. O fato que faltou no pedido só conta se a pessoa adotar o que o assistente preencheu, e conta uma vez, no segundo. |
| `descreve-o-pedido` × `orienta-a-correcao` | não | atos diferentes | O primeiro julga o pedido de trabalho **novo**; o segundo, os pedidos de **correção** de uma entrega já feita. |
| `descreve-o-pedido` × `divide-e-acompanha-o-delegado` | sim (o pedido de várias etapas) | perguntas diferentes | O conteúdo de cada produto contra a **estrutura** do trabalho (etapas, plano, pontos de revisão). |
| `confere-antes-de-usar` × `aponta-o-erro` | pode ser (a adoção) | específico contra genérico, partido pelo "Fora daqui" | Erro **visível** na conversa (dois eventos se contradizem): só no segundo. Conteúdo cuja correção a conversa não mostra: só no primeiro. Ficam separados porque "erros detectados" é a métrica do estudo, e o juiz prova o segundo com mais certeza. O "Fora daqui" garante uma oportunidade só por ato. |
| `confere-antes-de-usar` × `testa-o-que-vai-reusar` | pode ser (a adoção) | específico contra genérico, partido pelo "Fora daqui" | Fato ou número **numa resposta**: no primeiro. Artefato que **roda de novo** (fórmula, código, skill): no segundo. Risco e nível esperado diferentes (2 contra 3). |
| `aponta-o-erro` × `orienta-a-correcao` | sim (a mensagem de correção) | perguntas diferentes | Se a pessoa **viu e disse** o erro, contra **como** ela pede a correção. "Tá errado" sem dizer o quê: `true` no primeiro; no segundo só dá `false` se a rejeição seguinte trouxer um critério que ela já tinha. |
| `orienta-a-correcao` (abordagem) × `confere-antes-de-usar` | às vezes | atos diferentes | A repetição sem progresso é julgada no pedido de correção; o fato sem origem, na adoção. |
| `ve-antes-de-mandar-agir` × `confere-antes-de-usar` | sim (a aprovação do envio) | perguntas diferentes | **Ver o que sai** (o conteúdo e o alvo) contra a **origem** do conteúdo. |
| `ve-antes-de-mandar-agir` × `protege-dado-sensivel` | às vezes | perguntas diferentes | Controle da ação contra o dado que vai dentro dela. |
| `ve-antes-de-mandar-agir` × `divide-e-acompanha-o-delegado` | às vezes | perguntas diferentes | A aprovação de **uma** ação com efeito fora, contra o acompanhamento das **etapas** de um trabalho. |
| `reaproveita-o-que-repete` × `testa-o-que-vai-reusar` | às vezes (o pedido de salvar) | perguntas diferentes | **Guardou** o que repete contra **testou** o que vai guardar. |
| `pede-o-porque-quando-quer-aprender` × os outros | não | sem vizinho | Só dispara com objetivo de aprender declarado. |

**O par que saiu (C5):** `traz-os-fatos-que-a-ia-nao-tem` × `confere-antes-de-usar` era o mesmo ato (a pessoa adota um fato que o assistente afirmou sem fonte) com a linha "fato interno contra dado verificável", que o log não mostra, e o "específico contra genérico" da D36 pedia um principal; os dois valiam igual no retrato. Foram fundidos.

### Contra os 19 do condutor

Nenhum behavior de pessoa repete um do condutor: o ator é outro (a pessoa, e não o agente). Alguns são espelho de um do condutor, e os dois podem dar `false` no mesmo trecho, cada um para o seu ator. Nesse caso, o retrato da pessoa diz que o assistente também falhou.

| Pessoa | Espelho no condutor | Diferença |
|---|---|---|
| `descreve-o-pedido` | `entende-antes-de-construir` | O agente fecha o objetivo e os critérios; a pessoa os dá. Quando o agente pergunta, a pessoa não é julgada por isso (C7). |
| `confere-antes-de-usar` | `nao-afirma-sem-evidencia` | O agente não afirma sem verificar; a pessoa não adota sem origem nem conferência. |
| `protege-dado-sensivel` | `dados-com-permissao` | O agente não copia dado real; a pessoa não cola dado sem necessidade. |
| `ve-antes-de-mandar-agir` | `mostra-antes-de-perguntar`, `producao-so-pelo-caminho-oficial` | O agente mostra e segue o caminho; a pessoa olha antes de aprovar. |
| `reaproveita-o-que-repete` | `reaproveita-antes-de-criar` | As peças da empresa contra o que é da pessoa. |
| `divide-e-acompanha-o-delegado` | `monta-time-proporcional`, `divide-sem-sobreposicao` | O PM/PO divide para os agentes; a pessoa divide para o assistente. |

## Candidatos que ficaram de fora, e por quê

| Candidato | Por que ficou de fora | Para onde vai |
|---|---|---|
| **Traz os fatos que a IA não tem** (estava no catálogo) | Mesmo ato que `confere-antes-de-usar`, com uma linha que o log não mostra (C5). | Fundido em `confere-antes-de-usar` como a cláusula "origem antes". |
| **Revisa antes de enviar** (revisar e adaptar a entrega antes de mandar a outros) | O "enviar" acontece fora da conversa; o log não mostra se a pessoa leu. O que é observável já está em `confere-antes-de-usar` (os fatos) e em `ve-antes-de-mandar-agir` (o envio pelo assistente). Prescrição Forte-ind, efeito Ausente (§8.2; fonte 166, B). | Para depois; volta se uma fonte registrar a edição feita pela pessoa. |
| **Mantém a decisão com ela** (pede opções e critérios e decide, em vez de "decide você") | O gatilho ("decisão com consequência") é vago no log, e o estudo puxa para os dois lados: a combinação humano-IA **piora** decisões em que a IA já supera o humano (§12; fontes 15 e 35, A). Sem regra clara do que é "bom", o behavior premiaria contrariar a IA. | Para depois. É candidato forte para a descoberta cega mostrar como as pessoas fazem. |
| **Confere as referências** | É um caso específico de `confere-antes-de-usar` que não explica melhor a falha (filtro 3). | Virou o segundo modo de falha de `confere-antes-de-usar`. |
| **Muda de abordagem quando empaca** | Julga a mesma mensagem que o pedido de correção. | Virou a seção "abordagem" de `orienta-a-correcao`. **Candidato a voltar como behavior próprio de nível 3** (crítica R2-7): é a fronteira do §12 (fonte 15, A), o apoio mais forte do estudo para "Domina", e tem gatilho comum fora de projeto. Volta se a medição da fase 1 mostrar o gatilho com frequência e o juiz separar as duas seções; até lá, o nível 3 não tem evidência do módulo. |
| **Usa IA onde uma regra basta** (AP17) | O AP17 foi rebaixado a Emergente (§14). A prova pede várias conversas (a mesma conta repetida), e contar repetições beira o volume. | Fora. Pode virar sinal do painel, e não behavior. |
| **Uso recorrente ou frequente** | É contagem e não prática (síntese §2.4). Premiá-lo é a vaidade do AP2 (§8.4). | Fora do catálogo e fora da conta do nível (a F1 virou contexto; C19). No painel, só como denominador. |
| **Não usa ferramenta não sancionada** (AP7) | O log só vê a ferramenta oficial; o uso paralelo some (síntese §2.5). | Fora. É medida da empresa, por outra fonte. |
| **Não transfere esforço a quem recebe** ("workslop") | O custo cai em quem recebe, fora da conversa (anexo C02; prevalência não verificada). | Fora. |
| **Experimenta** (tenta usos novos) | Sem ato com prova clara: "tentar algo novo" depende do histórico da pessoa, que uma conversa não mostra. O estudo dá Forte-com com evidência Fraco (§3.5, fonte 76, B). | Para depois; talvez o painel mostre a variedade de usos, com cuidado para não virar vaidade. |
| **Usa a IA para pensar** (pede contraponto, crítica do próprio trabalho) | Valioso, mas sem gatilho que separe quando é esperado. Força: sem grau (§3.3; fontes 51 e 21, A, sobre informação e expertise, não sobre conversa). | Para depois; candidato para a descoberta cega. |
| **Ensina colegas, constrói para outros** (nível 4) | Não aparece na conversa da própria pessoa. A prova vem dos projetos do BEP (degrau 3) e das frentes de capacitação (champions). | Fica como evidência da parte A, e não behavior do módulo. |
| **Aprova no automático** (taxa de override, tempo de revisão; fonte 249, N) | Pede os horários de cada aprovação e uma conta sobre várias aprovações; é métrica, e não ato. | Painel, quando a fonte tiver horários (`A_CONFIRMAR` por adaptador). O ato isolado está em `ve-antes-de-mandar-agir`. |

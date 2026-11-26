# behaviors-framework

*[English](README.md) · Português*

**Como uma empresa sabe se as pessoas usam bem a IA, sem expor ninguém.**

O framework lê as conversas das pessoas com a IA, avalia cada uma contra 10 boas práticas (os *behaviors*) e mostra, por área, quanto da empresa já pratica cada uma. Ele também descobre o que as pessoas fazem e que a lista ainda não cobre: os *behaviors novos*, bons ou arriscados. O resultado é um painel para o time de capacitação, com o que fazer a seguir.

Ninguém é exposto: o texto é mascarado antes de qualquer leitura, as pessoas entram com pseudônimo, e os números só aparecem para grupos de 5 pessoas ou mais.

## Como funciona

```mermaid
flowchart TB
  A["<b>Conversas das pessoas com a IA</b><br/>só de quem a empresa incluiu no programa"]
  A --> B["<b>Proteção dos dados</b><br/>nomes, e-mails e valores são apagados<br/>antes de qualquer leitura"]
  B --> C
  B --> G

  subgraph P1["PERGUNTA 1 · As pessoas seguem as boas práticas?"]
    direction TB
    C["<b>1. O que dá para avaliar</b><br/>cada conversa só mostra algumas práticas:<br/>quem não pediu números não tinha<br/>números para conferir"]
    C --> D["<b>2. Avaliação por IA</b><br/>para cada prática: seguiu ou não,<br/>sempre com o trecho que prova"]
    D --> E["<b>3. Conferência</b><br/>o trecho existe mesmo na conversa?<br/>todo 'não seguiu' é lido duas vezes"]
    E --> F["<b>Painel da empresa</b><br/>% de pessoas que seguem cada prática,<br/>por área e por mês"]
  end

  subgraph P2["PERGUNTA 2 · O que elas fazem que ainda não conhecemos?"]
    direction TB
    G["<b>1. Amostra</b><br/>1 em cada 5 conversas, mais todas<br/>em que alguém colou dado sensível"]
    G --> H["<b>2. Duas IAs leem sem ver a lista</b><br/>uma anota o que a pessoa fez,<br/>a outra contesta cada anotação"]
    H --> I["<b>3. Comparação com a lista</b><br/>já conhecido ou novo?<br/>bom ou arriscado?"]
    I --> J["<b>Painel de descobertas</b><br/>comportamentos novos vistos em 3 pessoas<br/>ou mais, e os riscos em destaque"]
  end

  K[("<b>A lista</b><br/>10 boas práticas em 4 temas")]
  K -.-> D
  K -.-> I
  J -.-> R["<b>Time de capacitação</b><br/>aprova um behavior novo<br/>e ele entra na lista"]
  R -.-> K
```

Dois caminhos saem das mesmas conversas:
1. **As pessoas seguem as boas práticas?** Toda conversa é avaliada contra as 10 práticas. O painel mostra o percentual por área, a tendência em 3 meses e o que fazer agora.
2. **O que elas fazem que ainda não conhecemos?** Uma amostra é lida por agentes que não veem a lista, para não procurar só o que já se conhece. O que se repete em várias pessoas vira um *behavior novo*, e o time de capacitação decide se ele entra na lista.

Uma versão para apresentar, com o botão PT | EN, está em [`docs/como-funciona.html`](docs/como-funciona.html) (baixe e abra no navegador).

## As 10 boas práticas

| Tema | Behavior |
|---|---|
| **Pedir bem** | Explica bem o que quer · Diz o que mudar quando não ficou bom |
| **Conferir** | Avisa quando a IA erra · Confere números e fatos antes de usar · Testa fórmulas e automações antes de adotar |
| **Delegar com cuidado** | Acompanha tarefas longas por etapas · Não expõe dados sensíveis · Reaproveita o que já funcionou |
| **Manter o controle** | Usa a IA para aprender, não só para ter a resposta · Revisa antes de a IA enviar ou alterar algo |

A definição de cada uma, com as regras de avaliação, está em [`plataforma/pessoas/catalogo/CATALOGO.md`](plataforma/pessoas/catalogo/CATALOGO.md).

## Privacidade

- **Máscara antes de tudo:** nomes, e-mails, documentos, valores e segredos saem do texto antes de qualquer leitura, humana ou de IA.
- **Pseudônimo:** nas tabelas, a pessoa é um código; o nome e o e-mail nunca são gravados.
- **Grupos pequenos ficam escondidos:** nenhum número aparece com menos de 5 pessoas, nem pela soma de outros números.
- **Acesso restrito ao individual:** o que cada pessoa fez fica numa tabela que só um grupo autorizado lê, e cada leitura é registrada.
- **Apagar a pedido:** a pessoa pede, e os dados dela saem, inclusive do histórico das tabelas.
- **Quem entra é a empresa que define,** num cadastro; sem cadastro, nada é coletado.

## Onde está

| Fase | Estado |
|---|---|
| 1 a 6. Extração, telemetria, modelo, configuração e painel | feitas |
| 7. Crítica adversarial por outra sessão | feita, com as correções |
| 8. Teste numa empresa, com a telemetria real | espera os acessos (abaixo) |

**Ainda não foi configurado com uma telemetria real.** Tudo passa nos testes com dados fictícios, mas a primeira configuração de verdade vai achar arestas. A ideia é essa: quem configura conta o que travou e abre um PR, e o framework fica mais redondo a cada empresa (veja [Contribuir](#contribuir)).

O detalhe, com o que falta decidir, está no [`ESTADO.md`](ESTADO.md).

---

## Para quem vai configurar

### O que você precisa

| Acesso | Para quê | Quem costuma dar |
|---|---|---|
| Uma plataforma de dados, com um schema | as tabelas e o job diário | o time de dados |
| A telemetria das conversas com a IA, com o texto | a matéria-prima | quem administra a IA na empresa |
| Uma conta do modelo da empresa (opcional no começo) | o avaliador rodar sozinho no job | quem administra a IA na empresa |
| Uma identidade de serviço e um cofre de segredos | o job rodar sem a conta de alguém | o time de dados ou de segurança |
| O cadastro de quem está no escopo | quem entra na observação | RH ou a liderança do programa |

Sem a conta do modelo, o avaliador roda no **modo de sessão**: o seu assistente de IA lê os dossiês e escreve as avaliações.

### 1. Ver funcionando, sem acesso nenhum

Requer Python 3.9 ou mais novo; só a biblioteca padrão.

```
git clone https://github.com/techindicium/behaviors-framework.git
cd behaviors-framework
python -I skills/configurar/scripts/verificar.py verificar
```

A demonstração usa uma pessoa, uma conversa e um avaliador fictícios, e nada sai da máquina. Ela mostra o caminho inteiro: a coleta, a máscara, a avaliação e a consolidação.

Para rodar todos os testes (cerca de 6 minutos):

```
python -I -m unittest discover -s testes -t testes
```

### 2. Configurar na sua empresa

Abra o seu assistente de IA de código na pasta do repositório e peça:

> Leia `skills/configurar/SKILL.md` e me conduza na configuração.

A skill conduz oito passos, um de cada vez: o idioma e a plataforma de dados; a identidade e o cofre; a telemetria; o modelo; o cadastro; a máscara; o job; e o painel. No fim, ela roda uma verificação de ponta a ponta. A configuração fica em `instalacao/local/`, fora do git. Segredos nunca passam pela conversa: você os grava no cofre, num terminal à parte.

O guia do admin, com a implantação, o apagar e a retenção, está em [`instalacao/GUIA.md`](instalacao/GUIA.md). O painel tem o passo a passo dele em [`painel/README.md`](painel/README.md).

### 3. Criar um behavior novo

Quando o time de capacitação aprova um behavior novo, ou quer propor um, a skill [`skills/construir-behavior/SKILL.md`](skills/construir-behavior/SKILL.md) leva da proposta ao catálogo, com a calibração.

### 4. Quando algo travar

Anote onde parou, o que esperava e o que aconteceu, sem colar dado real (nome, e-mail, valor, trecho de conversa, segredo). Depois, abra um PR com a correção, ou uma issue se não souber corrigir. O caminho está em [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Contribuir

Cada configuração numa empresa nova é um teste do framework. O que vale um PR:
- um passo da configuração que não estava claro, ou que faltava;
- uma telemetria que o adaptador não leu (um adaptador novo, ou um ajuste no genérico);
- um erro do conferidor ou da verificação;
- uma regra de um behavior que avaliou errado (com um exemplo construído, nunca real).

O passo a passo, com o que rodar antes do PR, está em [`CONTRIBUTING.md`](CONTRIBUTING.md).

## O que tem no repositório

| Pasta | O quê |
|---|---|
| `plataforma/pessoas/` | o núcleo: o catálogo (10 behaviors), a máscara, o avaliador, a descoberta dos behaviors novos, as tabelas com a camada semântica, a supressão e o job. O formato das tabelas está em `FORMATO.md` |
| `plataforma/monitoramento/` | a leitura da telemetria, com um adaptador por fonte (a exportação em arquivo, o genérico guiado por um mapeamento, o de rastreamento de modelos) |
| `painel/` | o painel da empresa e as consultas prontas |
| `skills/` | `configurar` e `construir-behavior` |
| `instalacao/` | o guia do admin e um exemplo de implantação numa plataforma de dados |
| `medidor/` | a medição do avaliador contra um gabarito construído |
| `esquemas/` | os formatos do que chega de fora (de um plugin que consome o framework) |
| `referencias/agent-behavior/` | a especificação do formato dos behaviors e o validador |
| `docs/` | o diagrama para apresentar |
| `testes/` | a suíte, só com dados fictícios |

## As regras que não se negociam

- **Nenhum dado real no git:** nem nomes, nem e-mails, nem valores, nem conversas. Os testes e o gabarito são construídos.
- **Nada de ferramenta no núcleo:** o nome de uma ferramenta só aparece no adaptador dela.
- **Toda tabela nasce com camada semântica:** grão, chave, relações e a descrição de cada coluna (`plataforma/pessoas/semantica/`).
- **O sal e os segredos nunca aparecem:** nem em log, nem em saída, nem em teste.

## Quem usa

É a fonte única do módulo. Um plugin que o use (como o BEP) o consome **preso a um commit**, sem cópia editada. Este repositório não pede o aceite de cada colaborador: quem está no escopo é quem a empresa põe no cadastro. Um plugin consumidor pode manter o consentimento dele, do lado dele.

## Licença do que veio de fora

A especificação Agent Behavior, em `referencias/agent-behavior/especificacao/`, é do projeto `braintrustdata/agentbehavior`, sob Apache 2.0. A origem, o commit e a licença estão lá.

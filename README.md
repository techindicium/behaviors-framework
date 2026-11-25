# behaviors-framework

O framework dos **behaviors das pessoas**: como uma empresa vê, pela telemetria das conversas com a IA, quais práticas as pessoas já têm e quais faltam, sem expor ninguém.

Ele lê as conversas pela telemetria da empresa, mascara o texto, julga cada conversa contra um catálogo de behaviors no formato [Agent Behavior](referencias/agent-behavior/especificacao/ORIGEM.md), descobre padrões novos às cegas e grava tabelas com camada semântica, que um painel lê.

É a fonte única do módulo. Um plugin que o use (como o BEP) o consome **preso a um commit**, sem cópia editada.

## O que tem

| Pasta | O quê |
|---|---|
| `plataforma/pessoas/` | o núcleo: o catálogo `pessoas-v1` (10 behaviors), a máscara, o juiz, a descoberta cega (observador, cético, classificador), as tabelas, a supressão e o job. Os nomes do assistente e do plugin consumidor ficam em `perfis/`; os textos que alguém lê, em `textos/<idioma>.json` |
| `plataforma/monitoramento/` | a interface da telemetria, com um adaptador por destino (a exportação OpenTelemetry em arquivo, o genérico guiado por um mapeamento JSON, o de rastreamento de modelos); o nome da ferramenta só aparece no arquivo do adaptador |
| `medidor/` | o medidor do juiz contra o gabarito construído (`gabaritos/pessoas-v1/`) e o contrato `conversa/1` (`FORMATO.md`) |
| `esquemas/` | os esquemas do que chega de fora: a prática e a descoberta que sobem pelo registro de um plugin |
| `instalacao/` | o guia do admin (`GUIA.md`) e um exemplo de implantação numa plataforma de dados |
| `referencias/agent-behavior/` | a cópia da especificação, o validador do formato (com o modo `--candidato`, o do rascunho da descoberta), os filtros de entrada de um behavior novo |
| `skills/` | `configurar` (os oito passos da Instalação, do idioma ao painel, e a verificação) e `construir-behavior` (da proposta ou do candidato promovido ao catálogo) |
| `testes/` | a suíte, só com dados fictícios |

## Como rodar

Python 3.9 ou mais novo, só a biblioteca padrão.

```
python -I -m unittest discover -s testes -t testes -v
python -I referencias/agent-behavior/validador/validar_behaviors.py plataforma/pessoas/catalogo
```

O validador acusa só `behavior-directory-location-invalid` no catálogo: a especificação pede `.agents/behaviors/<nome>/`, e o catálogo mora no módulo, que é o que sobe ao job. O `test_validador` aceita só essa regra.

## As regras que não se negociam

- **Nenhum dado real no git:** nem nomes, nem e-mails, nem valores, nem conversas. Os testes e o gabarito são construídos.
- **Nada de ferramenta no núcleo:** o nome de uma ferramenta só aparece no adaptador dela.
- **Toda tabela nasce com camada semântica:** grão, chave, relações e a descrição de cada coluna (`plataforma/pessoas/semantica/`).
- **O sal e os segredos nunca aparecem:** nem em log, nem em saída, nem em teste.

## Sem consentimento (diferença em relação ao módulo de pessoas do BEP)

No BEP, o módulo de pessoas nasceu com o aceite de cada colaborador como porta de entrada (as decisões D76 a D105 do projeto BEP). **Este repositório não tem aceite** (decisão do dono do produto, 2026-11-25). Quem está no escopo é quem a empresa põe no cadastro:
- o cadastro dá, por pessoa, a identidade, as outras identidades dela, o time, o início da observação (`desde`, opcional) e o pedido de apagar (`apagar`, com o dia do pedido);
- com o `desde`, só a conversa que começa nele ou depois entra; sem ele, entra o que a fonte guarda, dentro da janela da coleta;
- o `aceite_ref` que um consumidor ainda mande no consolidado é ignorado (só o formato é conferido, para não levar texto);
- o BEP, que consome este módulo, mantém o consentimento dele, do lado do plugin.

**Continuam obrigatórios:**
- a máscara antes de qualquer análise;
- o pseudônimo com sal, sem nome nem e-mail nas tabelas;
- o grupo mínimo nas tabelas da empresa;
- a retenção do texto (`textos_dias`, padrão 180);
- o acesso restrito às tabelas com trecho;
- o apagar a pedido, com prova (`instalacao/GUIA.md`, §4); o direito de apagar não depende de aceite;
- fechado por padrão: sem cadastro, nada é coletado nem lido do registro.

## O modelo

O juiz e os agentes cegos chamam o modelo de dois jeitos:
- **pela conta da empresa,** sem sessão aberta, com o provedor escolhido na configuração (uma interface, um adaptador por provedor);
- **pela sessão,** quando ainda não há conta da empresa: a sessão de quem opera faz as leituras, e o job grava o resultado.

## Licença do que veio de fora

A especificação Agent Behavior, em `referencias/agent-behavior/especificacao/`, é do projeto `braintrustdata/agentbehavior`, sob Apache 2.0. A origem, o commit e a licença estão lá.

## Onde está o estado

O `ESTADO.md` diz em que fase a construção está, o que falta e o que está pendente de decisão.

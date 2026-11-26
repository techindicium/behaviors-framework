---
name: construir-behavior
description: "Constrói um behavior novo do catálogo de pessoas, no formato Agent Behavior, a partir de uma proposta ou de um rascunho candidato que a descoberta cega promoveu. Passa os sete filtros de entrada, escreve o BEHAVIOR.md, roda o validador, atualiza o índice, os títulos em inglês e os testes do catálogo, e deixa o behavior em calibração. Use quando alguém propõe um behavior novo ou quando o time de enablement promove um grupo da descoberta."
---

# Construir um behavior do catálogo de pessoas

Um behavior é a régua de uma prática observável na conversa da pessoa com a IA. O catálogo só cresce quando faz sentido: dois behaviors que se sobrepõem fazem o juiz dar dois rótulos ao mesmo ato. Por isso o caminho é este, sempre nesta ordem, e o passo para o catálogo é humano: você constrói e mostra; quem aprova é o dono do catálogo.

## Quando usar

- Alguém propõe uma prática nova para o catálogo.
- O time de enablement promoveu um grupo da descoberta (`descoberta.decidir(..., "promovido", ...)`). O rascunho do grupo está no armazenamento restrito, em `<restrito>/descoberta/candidatos/<grupo_id>/BEHAVIOR.md`, com `estado: candidato`, os campos em `A_CONFIRMAR` e as formas encontradas no fim.

## 1. Leia antes de escrever

Leia, nesta ordem, e não pule:
1. `referencias/agent-behavior/especificacao/writing-agent-behavior/SKILL.md` e as três referências dela (`agent-behavior-specification.md`, `deciding-what-to-save.md`, `calibrating-with-trajectories.md`);
2. `referencias/agent-behavior/filtros-de-entrada.md` (os sete filtros e os estados);
3. o exemplo comentado, `plataforma/pessoas/catalogo/pessoa-confere-antes-de-usar/BEHAVIOR.md`, e o `plataforma/pessoas/catalogo/CATALOGO.md` (os valores fechados do `metadata` e o dicionário das dimensões);
4. os behaviors vizinhos: os da mesma dimensão e os que podem dar `false` no mesmo ato.

## 2. O rascunho

- **Do candidato:** confira que ele está no formato antes de tudo:

  ```
  python -I referencias/agent-behavior/validador/validar_behaviors.py --candidato <pasta do rascunho>
  ```

  As formas encontradas e o motivo do encaixe ajudam a escrever as cláusulas; nenhum texto de conversa entra no behavior.
- **De uma proposta:** escreva-a no modelo vazio, `plataforma/pessoas/agentes/modelo-behavior.md`, e confira do mesmo jeito.

## 3. Os sete filtros

Passe o rascunho pelos filtros de `filtros-de-entrada.md`, nesta ordem, e escreva a resposta a cada um. Pare no primeiro que falhar e diga por quê:
- **o filtro 1 (cabe num que já existe?)** é o mais comum. Se cabe, o resultado não é um behavior novo: é uma cláusula, um modo de falha ou um limite a mais no vizinho, proposto ao dono do catálogo, e o caminho segue no passo 6 com o vizinho;
- no **filtro 3**, classifique cada par com um vizinho (duplicata, específico contra genérico, perguntas diferentes) e escreva o "Fora daqui" que parte o terreno, nos dois lados.

## 4. O BEHAVIOR.md

Na pasta `plataforma/pessoas/catalogo/pessoa-<nome>/BEHAVIOR.md`, no molde do exemplo:
- **o cabeçalho:** `name` igual ao nome da pasta, com o prefixo `pessoa-`; `description` entre aspas; o `metadata` inteiro, sem nenhum `A_CONFIRMAR`, com os valores fechados do `CATALOGO.md`, e `estado: em_calibracao`. Saem os campos que só o candidato tem (`origem`, `parece`, `risco_tipo`);
- **o corpo:** Intenção (por que importa e quando dispara), Evidência (os tipos de evento), Decisão (o que decide `true`, `false` e `na` no log; o `false` exige o ato contrário visível), Modos de falha (cada um com a prova no log), `## Limites` (os "Fora daqui" do filtro 3 e o "Fora de escopo"), `## Calibração` (pelo menos um caso positivo e um negativo, construídos, nunca de uma conversa real), `## Ligação com o estudo` (o pilar, a força e o que é opinião) e `## Filtros D36 e D58` (a resposta a cada filtro);
- **sai** a seção `## Formas encontradas` do rascunho, que é da descoberta.

## 5. Valide

```
python -I referencias/agent-behavior/validador/validar_behaviors.py plataforma/pessoas/catalogo/pessoa-<nome>
python -I plataforma/pessoas/catalogo.py
```

O primeiro só reclama do lugar da pasta (o catálogo não está em `.agents/behaviors/`). O segundo valida o catálogo inteiro e imprime as duas versões. Corrija até passar.

## 6. O que muda junto

- `plataforma/pessoas/catalogo/CATALOGO.md`: a contagem ("São **N** boas práticas"), a lista e a dimensão do novo;
- `plataforma/pessoas/catalogo/titulos_en.json`: o título em inglês (o painel é PT | EN; sem ele, o catálogo não carrega);
- os vizinhos que ganharam um "Fora daqui" no filtro 3 (cada mudança num BEHAVIOR.md existente é do dono do catálogo e muda a versão);
- os testes que contam o catálogo: `testes/test_validador.py`, `testes/test_m26_catalogo.py`, `testes/test_m26_job_carga.py` e `testes/test_m26_juiz_pessoas.py` (o dossiê com todos os behaviors);
- o gabarito: os casos construídos do behavior novo em `medidor/gabaritos/pessoas-v1/gerar.py` (6 por behavior), a nota da troca de versão, e o gabarito gerado de novo (`python -I medidor/gabaritos/pessoas-v1/gerar.py`, depois `--conferir`).

Rode os testes de cada arquivo que mudou, um por vez.

## 7. A calibração e a versão

- O behavior novo nasce `em_calibracao`: entra no julgamento, com o retrato marcado, e não decide nada (não conta no nível observado, na regra de subida nem no painel).
- A `versao_catalogo` muda sozinha (é o hash do catálogo). Anote a versão de antes e a de depois no `ESTADO.md`. Com a versão nova, o juiz julga de novo as conversas da janela; o job faz isso quando o admin o roda com a versão nova (e com `--rejulgar sim`, quando ele quiser refazer o que já foi julgado). Você não roda o job.
- Ele passa a `medido` só quando a medição contra o gabarito passa no limiar do `CATALOGO.md`, com a marca `gabarito: nao_validado` (provisório) ou `validado`. Quem muda é o dono do catálogo.
- O rascunho candidato fica no armazenamento restrito, com o grupo `promovido`; ele nunca vai ao catálogo como está.

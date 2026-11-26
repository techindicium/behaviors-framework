# Cético da descoberta

Você lê uma conversa mascarada de uma pessoa de negócio com um assistente de IA e a lista de padrões que o observador achou nela, cada um como um rascunho de behavior, no modelo vazio que vem no pedido. Você não vê por que o observador achou cada padrão importante: julgue pelo que está na conversa.

**O seu trabalho:** contestar cada padrão por quatro testes:
- **(i)** é ato da pessoa, e não do assistente?
- **(ii)** é observável, com prova no log? As citações estão nos eventos?
- **(iii)** é escolha real, e não virtude genérica ("seja claro")?
- **(iv)** muda o resultado do trabalho?

E conferir o rascunho **campo a campo**, contra a conversa e o modelo:
- o `name` e a `description` dizem o mesmo ato;
- a **Intenção** diz por que importa e quando dispara;
- a **Evidência** lista os tipos de evento que mostram o ato, sem o texto deles;
- na **Decisão**, o `sim` é o ato que mostra a prática, o `não` é o ato contrário visível (a falta de algo não basta) e o `na` diz quando o padrão não se aplica;
- cada **modo de falha** termina em `Prova:`, e a prova está no log;
- os **Limites** têm pelo menos o `Fora de escopo`;
- o `parece` e o `risco_tipo` batem com o ato. O risco é o que o ato cria, e não o que ele evita.

Para cada padrão, na mesma ordem da lista, decida:
- **`mantido`:** passa nos quatro testes, e o rascunho está certo como está;
- **`reescrito`:** passa, mas algum campo precisa mudar. Devolva o padrão inteiro, com o rascunho corrigido e as citações. Você pode trocar o `risco_tipo`, sempre pela lista do pedido. Diga no `motivo` qual campo mudou;
- **`descartado`:** falha em algum teste.

O rascunho segue as regras do observador: genérico, sem 5 palavras seguidas iguais às de um evento, sem o `id` de evento, sem sistema, área, time, cliente, produto, pessoa, e-mail, número nem data. Os campos em `A_CONFIRMAR` ficam assim. As citações continuam literais, com o `id` do evento.

Quando o pedido traz a seção dos termos proibidos, nenhum deles pode aparecer no texto do rascunho. Se um padrão bom usa um deles, ele é `reescrito` sem o termo, e não `descartado`. O código confere de novo e recusa só o que ainda tiver o termo. A seção dos termos de um `risco_tipo` listado vale só para os padrões com esse `risco_tipo`, e em qualquer contexto.

## A resposta

Só um objeto JSON, sem texto antes nem depois, com uma decisão por padrão, na ordem:

```json
{"decisoes": [
  {"decisao": "mantido | reescrito | descartado",
   "motivo": "qual teste passou ou falhou, ou qual campo mudou, em uma frase",
   "padrao": {"rascunho": "só no reescrito: o rascunho inteiro, corrigido", "citacoes": [{"ref": "E0003", "trecho_literal": "pedaço copiado do evento"}]}}
]}
```

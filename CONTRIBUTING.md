# Contribuir

O framework melhora a cada empresa que o configura. Se algo travou, faltou ou ficou confuso, a correção vale para a próxima.

## Antes de tudo: nenhum dado real

Nada da sua empresa entra no repositório: nem nomes, nem e-mails, nem valores, nem trechos de conversa, nem a configuração local (`instalacao/local/` fica fora do git). Se precisar mostrar um caso, construa um exemplo fictício parecido. Segredos e o sal nunca aparecem, nem em print de erro.

## O caminho

1. Crie uma branch a partir da `main`, com um nome que diga o assunto (por exemplo, `telemetria-exportacao-csv`).
2. Faça a mudança. Se for código, acrescente um teste com dados fictícios em `testes/`.
3. Rode a suíte (cerca de 6 minutos; precisa passar inteira):
   ```
   python -I -m unittest discover -s testes -t testes
   ```
4. Se mexeu num behavior, valide o catálogo (e siga a skill `skills/construir-behavior/SKILL.md`):
   ```
   python -I plataforma/pessoas/catalogo.py
   ```
5. Abra o PR para a `main`, preenchendo o modelo: o que travou, o que mudou e como testou.

Não sabe corrigir? Abra uma issue com o mesmo conteúdo: onde parou, o que esperava e o que aconteceu.

## As regras que os testes cobram

- **Só a biblioteca padrão do Python, 3.9 ou mais novo.** Nada de pacote externo.
- **Nada de ferramenta no núcleo:** o nome de um produto (uma plataforma de dados, uma ferramenta de telemetria) só aparece no arquivo do adaptador dele, em `plataforma/monitoramento/` ou em `instalacao/exemplo-*`.
- **Toda tabela nova nasce com camada semântica** em `plataforma/pessoas/semantica/`: grão, chave, relações e a descrição de cada coluna. Tabelas e colunas em inglês, com nomes que um leigo entende.
- **Mudar a regra de um behavior muda a versão do catálogo**, e o gabarito do medidor precisa ser regenerado (`medidor/gabaritos/pessoas-v1/gerar.py`).
- **Mudar a saída da máscara sobe a `VERSAO`** em `plataforma/pessoas/mascara.py`.

## Um adaptador de telemetria novo

Se a sua telemetria não é lida por nenhum adaptador, comece pelo genérico, guiado por um mapeamento (veja `skills/configurar/references/telemetria.md`). Se nem ele servir, crie um adaptador em `plataforma/monitoramento/`, seguindo a interface dos que já existem, com testes sobre um arquivo fictício no formato da ferramenta.

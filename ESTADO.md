# Estado da construção

**Última atualização:** 2026-11-25, fim da fase 2.

## Onde está

- **Branch:** `construcao`, a partir da `main` (o histórico extraído do `techindicium/bep`, branch `fatia-15`, commit 1a9a872, por `git filter-repo`).
- **Remoto:** nenhum. Criar `techindicium/behaviors-pessoas` e enviar só com o OK do dono do produto.
- **Suíte:** 746 testes, OK (Python 3.13, Windows).

## As fases

| Fase | O quê | Estado |
|---|---|---|
| 1 | Inventário | feita (fora deste repositório, na pasta de construção do BEP) |
| 2 | Extração, local, suíte verde | **feita**; falta o OK para o GitHub |
| 3 | Adaptadores de telemetria agnósticos e o genérico por mapeamento | a fazer |
| 4 | O modelo pela conta da empresa, com o modo de sessão e o custo por rodada | a fazer |
| 5 | Skills `configurar` (8 passos, terminando na verificação) e `construir-behavior` | a fazer |
| 6 | O painel no assistente de dados, com as consultas prontas | a fazer |
| 7 | Crítica adversarial por outra sessão (pedido abaixo) | a fazer |
| 8 | O teste na Instalação de teste, com o dono do produto | a fazer |

## O que a fase 2 fez

- `plataforma/pessoas/juiz_comum.py`: as seis peças puras do juiz de conduta do BEP (`dobrar`, `texto_visivel`, `linhas_do_evento`, `faixas`, `_e_o_evento_inteiro`, `TRECHO_LITERAL_MINIMO`), copiadas sem mudança do commit 1a9a872. O BEP pode conferir a paridade pelo hash das funções.
- O módulo não importa nada do BEP; uma guarda nos testes (`test_m26_guardas_modulo`) recusa o import.
- Os testes que eram do lado do BEP (o aceite do pedido no registro, os textos do plugin, o pacote) saíram e ficam no BEP.
- `referencias/agent-behavior/`: a cópia da especificação (`especificacao/ORIGEM.md`), o validador com os testes, os filtros de entrada (`filtros-de-entrada.md`).
- `instalacao/GUIA.md`: o guia do admin, recortado do guia do BEP, com a correção do segredo (o job lê o sal e o token do cofre).
- Os nomes de pessoas saíram da árvore; o histórico extraído ainda os tem nas mensagens e nos textos antigos.

## Pendências conhecidas (do inventário)

1. **O consentimento como opção:** o contrato `consolidado-pessoa/1` ainda exige `aceite_ref`. A opção desligada por padrão entra com a skill `configurar` (fase 5).
2. **O sal só com cadastro:** o job lê o sal só quando há cadastro (`job.py`). Sem cadastro, sem pseudônimo real; rever na fase 3.
3. **O modelo:** `modelo.julgar_dossies` manda um arquivo por chamada, e o juiz espera ler e gravar arquivos. A fase 4 resolve.
4. **As fontes:** nenhum adaptador lista as sessões de uma pessoa, e o job roda com `fontes=()`. A fase 3 resolve.
5. **O estado `candidato`:** o `catalogo.ESTADOS` recusa `candidato`. A descoberta precisa devolver o rascunho nesse estado (fase 5).
6. **O painel:** o protótipo mostra contagens exatas, nota e 12 meses; as tabelas têm faixas com supressão, `taxa_pessoas` e a janela de 90 dias. A fase 6 escolhe pelas tabelas.
7. **Nomes de ferramenta no núcleo:** os nomes de ferramenta no `juiz_pessoas`, a superfície "code/cowork", as etapas `bep:<skill>` no `contrato.py` e um trecho de SQL no `job.py`. Vão para os adaptadores na fase 3.
8. **O `uso.py`** ficou no `monitoramento` (o BEP o usa preso a este repositório).
9. **A versão do catálogo** passou de `666c907b65c1` (a do BEP em 1a9a872) a `693704dcc6e4`: saiu a referência a uma pasta que não existe, no `pessoa-confere-antes-de-usar`. O gabarito foi regerado, e os rótulos continuam valendo. O BEP passa a usar esta versão quando consumir o repositório.

## O pedido da crítica adversarial (fase 7)

> Leia este repositório inteiro como adversária. Procure: dado real no git (nome, e-mail, valor, conversa) inclusive no histórico; o nome de uma ferramenta fora do adaptador dela; tabela sem camada semântica; caminho em que o sal ou um segredo apareça; caminho em que um texto sem máscara chegue ao juiz, à descoberta ou a uma tabela; supressão de grupo pequeno que se fure por soma ou por diferença entre versões; teste que passa sem provar o que diz. Para cada achado: arquivo e linha, o cenário que falha e a gravidade. Não corrija; devolva a lista.

(A ser completado ao fim da fase 6, com o que as fases 3 a 6 trouxerem.)

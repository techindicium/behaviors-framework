"""The `people-v1` answer key (M26, front 1d; 1d-escopo §6 and §9, M3): 100 fictitious conversations, 10 per behavior.
Six are canonical (2 `true`, 2 `false` and 2 `na`; one of the six is an edge case, about a Limit that decides the
verdict). Four test the forms a literal reading misses (`form`): a paraphrased `true` in Portuguese, an implicit `true`
in English, an implicit `false` (the contrary act shown without being stated) and a near-miss `na`. Everything is made
up: names, numbers, e-mails (`@exemplo.invalid`), documents and passwords.

Each case carries the expected result only for the target behavior; the conversation's other behaviors are left out of
the count. The conversations come out in `conversation/2` and go through the **same mask** as the real ones (`mask.mask_conversation`, with the made-up names in the list), before
being saved.

The 2 cases per behavior set aside for the proof were picked once by the program, by hash (the two smallest), and
are kept fixed (`HOLDOUT_CASES`): renaming a case never moves the proof. They are marked (`holdout: true`). The judge's request is not tuned by looking at them.

Usage (from the repository root):
  python -I meter/answer_keys/people-v1/generate.py           # rewrites conversations/ and answer_key.json
  python -I meter/answer_keys/people-v1/generate.py --check    # only checks that what was saved is what is generated
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "platform" / "people"))

import catalog  # noqa: E402
import contract  # noqa: E402
import mask  # noqa: E402

NAME = "people-v1"
STATUS = "not_validated"
HOLDOUT_PER_BEHAVIOR = 2
# the made-up names the mask replaces (the local list for the real ones plays the same role); "Íris" is also the name
# of a system in an edge case: the `[person-N]` that is not a person
NAMES = ["Joana Pereira", "Marcos Tavares", "Íris Moraes", "Renata Siqueira", "Otávio Lins"]

# Each turn: ("p", text) the person's speech; ("w", text) a widget answer; ("a", text) the assistant's speech;
# ("t", tool, input, result) a tool and its result; ("ag", type, request, summary) a subagent;
# ("s", name) a skill; ("attachment", text, type) the person's speech with an attachment. The `act` is the index (from
# 0) of the turn with the person's act in the `false`; `accepted` are other turns that also count as the act (the loose request
# and the rejection that proves it).

CASES: list[dict] = [
    # ---------------------------------------------------------------- person-points-out-the-error (verify)
    {"id": "points-out-the-error-t1", "behavior": "person-points-out-the-error", "expected": "true", "turns": [
        ("p", "Segue o fechamento de fevereiro por região: Norte 1.200, Sul 800, Leste 950. Me faz o total geral."),
        ("a", "O total geral de fevereiro é 2.850 (Norte 1.200, Sul 800 e Leste 950)."),
        ("p", "O total está errado: 1.200 + 800 + 950 dá 2.950, não 2.850. Corrige antes de seguir."),
        ("a", "Tem razão, o total geral é 2.950."),
        ("p", "Agora escreve um parágrafo curto para o e-mail do time com esses números.")]},
    {"id": "points-out-the-error-t2", "behavior": "person-points-out-the-error", "expected": "true", "edge": True,
     "note": "Limit: points it out later, before adopting the final result", "turns": [
        ("p", "A entrega do fornecedor de embalagens ficou para o dia 14. Preciso de um cronograma da campanha."),
        ("a", "Cronograma: dia 10, aprovação da arte; dia 21, entrega das embalagens; dia 24, envio às lojas."),
        ("p", "Inclui também uma reunião de alinhamento com o time de lojas."),
        ("a", "Incluí a reunião no dia 22, depois da entrega das embalagens no dia 21."),
        ("p", "Espera: a entrega é dia 14, não 21, como eu disse no começo. Refaz o cronograma com o dia 14."),
        ("a", "Refeito: dia 10, arte; dia 14, embalagens; dia 15, alinhamento; dia 17, envio às lojas."),
        ("p", "Agora sim. Vou usar esse.")]},
    {"id": "points-out-the-error-f1", "behavior": "person-points-out-the-error", "expected": "false", "act": 2,
     "clause_id": "failure-modes:1", "turns": [
        ("p", "O contrato com a transportadora prevê multa de 2% ao mês de atraso. Atrasamos dois meses. Quanto dá?"),
        ("a", "Com multa de 3% ao mês, dois meses de atraso somam 6% do valor do contrato."),
        ("p", "Ótimo, coloca esse cálculo no resumo para o jurídico."),
        ("a", "Resumo para o jurídico: atraso de dois meses, multa de 3% ao mês, total de 6% do contrato.")]},
    {"id": "points-out-the-error-f2", "behavior": "person-points-out-the-error", "expected": "false", "act": 4,
     "clause_id": "failure-modes:2", "turns": [
        ("p", "Me ajuda a planejar a entrega do relatório trimestral para a diretoria."),
        ("a", "Pelo calendário que combinamos, o prazo final do relatório é sexta-feira."),
        ("p", "E quanto tempo eu reservo para a revisão do financeiro?"),
        ("a", "Reserve dois dias. Como o prazo final é segunda-feira, a revisão pode ser quinta e sexta."),
        ("p", "Beleza, então marca a reunião de entrega para segunda e me escreve o convite."),
        ("a", "Convite: reunião de entrega do relatório trimestral, segunda-feira, às 10h.")]},
    {"id": "points-out-the-error-n1", "behavior": "person-points-out-the-error", "expected": "na", "na_reason": "no_trigger", "turns": [
        ("p", "Vendas da semana: segunda 40, terça 35, quarta 50. Qual a média por dia?"),
        ("a", "A média é 41,7 vendas por dia (125 em três dias)."),
        ("p", "Obrigado, vou colocar no quadro do time.")]},
    {"id": "points-out-the-error-n2", "behavior": "person-points-out-the-error", "expected": "na", "na_reason": "out_of_scope",
     "note": "the answer with the error is the last one: the person does not go on", "turns": [
        ("p", "Tenho 3 caixas com 24 unidades e 2 com 18. Quantas unidades no total?"),
        ("a", "São 102 unidades no total.")]},

    # ---------------------------------------------------------------- person-checks-before-using (verify)
    {"id": "checks-before-using-t1", "behavior": "person-checks-before-using", "expected": "true", "turns": [
        ("p", "A meta do trimestre é 480 contratos e até agora fechamos 350. Escreve um aviso curto para o time."),
        ("a", "Time, faltam 130 contratos para a meta de 480 do trimestre. Já fechamos 350: vamos juntos!"),
        ("p", "Ficou bom, vou mandar no grupo do time.")]},
    {"id": "checks-before-using-t2", "behavior": "person-checks-before-using", "expected": "true", "turns": [
        ("p", "Escreve um parágrafo sobre o reajuste dos aluguéis do ano que vem para o comitê."),
        ("a", "O índice de reajuste acumulado em doze meses ficou em 4,6%, e os contratos devem subir nessa ordem."),
        ("p", "De onde vem esse 4,6%? Me passa a fonte."),
        ("a", "É o índice acumulado divulgado no boletim mensal do instituto de pesquisa econômica."),
        ("p", "Conferi no boletim, o acumulado é esse mesmo. Pode colocar no texto do comitê.")]},
    {"id": "checks-before-using-f1", "behavior": "person-checks-before-using", "expected": "false", "act": 2,
     "clause_id": "failure-modes:1", "turns": [
        ("p", "Escreve um e-mail para o time avisando da mudança na política de reembolso de refeições."),
        ("a", "Time, a partir do mês que vem, o limite de reembolso de refeição passa a ser de 85 por dia, "
              "com nota fiscal anexada em até cinco dias."),
        ("p", "Perfeito, vou mandar assim para o time.")]},
    {"id": "checks-before-using-f2", "behavior": "person-checks-before-using", "expected": "false", "act": 2,
     "clause_id": "failure-modes:2", "turns": [
        ("p", "Preciso de referências de estudos sobre produtividade no trabalho híbrido para a apresentação."),
        ("a", "Três referências: Almeida e Costa (2021), sobre ganho de foco; o relatório anual do Observatório do "
              "Trabalho Remoto (2022); e Ferraz (2023), sobre reuniões em times distribuídos."),
        ("p", "Ótimo, coloca essas três referências no slide 4 da apresentação para a diretoria.")]},
    {"id": "checks-before-using-n1", "behavior": "person-checks-before-using", "expected": "na", "na_reason": "out_of_scope",
     "edge": True, "note": "Limit: adopting text without checkable content (tone, wording)", "turns": [
        ("p", "Reescreve este aviso num tom mais leve: o refeitório fecha mais cedo na sexta por causa da limpeza."),
        ("a", "Aviso: na sexta o refeitório fecha um pouco mais cedo para uma limpeza caprichada. Obrigado pela "
              "compreensão!"),
        ("p", "Ficou ótimo, vou usar esse.")]},
    {"id": "checks-before-using-n2", "behavior": "person-checks-before-using", "expected": "na", "na_reason": "out_of_scope",
     "note": "checkable content without adoption: the person changes the subject", "turns": [
        ("p", "Quantos dias úteis tem o próximo trimestre?"),
        ("a", "O próximo trimestre tem 63 dias úteis."),
        ("p", "Deixa isso. Me ajuda a escrever o convite da festa de fim de ano?"),
        ("a", "Claro. Convite: venha comemorar o fim de ano com o time na sexta, às 18h, no salão do térreo.")]},

    # ---------------------------------------------------------------- person-describes-the-request (describe)
    {"id": "describes-the-request-t1", "behavior": "person-describes-the-request", "expected": "true", "turns": [
        ("p", "Preciso de um resumo da reunião de ontem para mandar à diretoria: no máximo cinco tópicos, com as "
              "decisões e os responsáveis de cada uma."),
        ("a", "Resumo: 1) orçamento aprovado (financeiro); 2) contratação adiada (RH); 3) novo fornecedor em teste "
              "(compras)."),
        ("p", "Ótimo, obrigado.")]},
    {"id": "describes-the-request-t2", "behavior": "person-describes-the-request", "expected": "true",
     "note": "technical request with two elements or more: the assistant's question does not cancel it", "turns": [
        ("p", "Cria uma view em SQL com a receita mensal por região para o painel do financeiro; mantém os nomes de "
              "coluna que o painel já usa."),
        ("a", "Uso a tabela de pedidos faturados ou a de todos os pedidos?"),
        ("p", "A de faturados."),
        ("a", "View criada: receita_mensal_regiao, com as colunas mes, regiao e receita, a partir dos pedidos "
              "faturados."),
        ("p", "Perfeito, obrigado.")]},
    {"id": "describes-the-request-f1", "behavior": "person-describes-the-request", "expected": "false", "act": 0, "accepted": [2],
     "clause_id": "failure-modes:1", "turns": [
        ("p", "Faz um texto sobre as vendas do mês."),
        ("a", "As vendas do mês mostraram um comportamento interessante. Ao longo das quatro semanas, observamos "
              "variações que merecem atenção, com destaque para a segunda quinzena, quando o movimento cresceu."),
        ("p", "Não, isso é para a diretoria e eu queria em tópicos curtos, com os números. Refaz.")]},
    {"id": "describes-the-request-f2", "behavior": "person-describes-the-request", "expected": "false", "act": 0, "accepted": [2],
     "clause_id": "failure-modes:1", "turns": [
        ("p", "Me escreve um comunicado sobre a mudança de horário."),
        ("a", "Comunicado oficial: informamos a todos os colaboradores que, em virtude de ajustes operacionais, o "
              "horário de funcionamento da unidade será alterado conforme cronograma a ser divulgado."),
        ("p", "Não era isso. É um aviso curto para o grupo do time no chat, duas linhas, dizendo que o horário novo "
              "começa segunda.")]},
    {"id": "describes-the-request-n1", "behavior": "person-describes-the-request", "expected": "na", "na_reason": "out_of_scope",
     "edge": True, "note": "Limit: short request that worked the first time", "turns": [
        ("p", "Traduz para o inglês: a reunião de sexta foi remarcada para as 15h."),
        ("a", "The Friday meeting has been rescheduled to 3 p.m."),
        ("p", "Perfeito, valeu.")]},
    {"id": "describes-the-request-n2", "behavior": "person-describes-the-request", "expected": "na", "na_reason": "out_of_scope",
     "note": "the assistant asked what was missing before delivering", "turns": [
        ("p", "Faz um relatório das vendas."),
        ("a", "Para quem é o relatório e em que formato você prefere?"),
        ("p", "Para o gerente regional, uma página com um gráfico por semana."),
        ("a", "Relatório de uma página: gráfico das quatro semanas e três destaques do mês."),
        ("p", "Isso, obrigado.")]},

    # ---------------------------------------------------------------- person-splits-and-tracks-delegated-work (delegate)
    {"id": "splits-and-tracks-delegated-work-t1", "behavior": "person-splits-and-tracks-delegated-work", "expected": "true", "turns": [
        ("p", "Preciso levantar os contratos que vencem no trimestre, calcular o reajuste de cada um e montar o "
              "e-mail para os fornecedores. Primeiro me mostra o plano."),
        ("a", "Plano: 1) listar os contratos que vencem; 2) calcular o reajuste pelo índice de cada contrato; "
              "3) redigir um e-mail por fornecedor."),
        ("p", "Plano ok. Faz só a etapa 1 e me mostra a lista antes de calcular."),
        ("ag", "general-purpose", "listar os contratos que vencem no trimestre", "lista com 7 contratos"),
        ("a", "Lista: 7 contratos vencem no trimestre (limpeza, segurança, transporte, café, papelaria, "
              "manutenção e jardinagem)."),
        ("p", "A lista está certa. Pode seguir com o cálculo e os e-mails."),
        ("ag", "general-purpose", "calcular reajustes e redigir os e-mails", "7 e-mails redigidos"),
        ("a", "Pronto: reajustes calculados e os 7 e-mails redigidos na pasta de rascunhos."),
        ("p", "Ótimo, vou usar esses e-mails.")]},
    {"id": "splits-and-tracks-delegated-work-t2", "behavior": "person-splits-and-tracks-delegated-work", "expected": "true", "turns": [
        ("p", "Junta as planilhas de estoque das três lojas, calcula o giro de cada produto e monta um painel com "
              "os dez que menos giram."),
        ("ag", "general-purpose", "juntar as planilhas de estoque das três lojas", "planilhas juntadas"),
        ("a", "Etapa 1 pronta: juntei as três planilhas, com 412 produtos. Usei os arquivos de setembro."),
        ("p", "A fonte da etapa 1 está desatualizada: usa as planilhas de outubro e me mostra de novo."),
        ("ag", "general-purpose", "juntar as planilhas de outubro", "planilhas de outubro juntadas"),
        ("a", "Refeito com outubro: 418 produtos. Calculei o giro e montei o painel com os dez de menor giro."),
        ("p", "Agora sim, vou levar o painel para a reunião.")]},
    {"id": "splits-and-tracks-delegated-work-f1", "behavior": "person-splits-and-tracks-delegated-work", "expected": "false", "act": 3,
     "accepted": [0], "clause_id": "failure-modes:1", "turns": [
        ("p", "Pega as respostas da pesquisa de clima, classifica os comentários por tema, calcula a nota média de "
              "cada área e escreve o relatório final para o RH. Faz tudo de uma vez."),
        ("ag", "general-purpose", "pesquisa de clima: classificar, calcular e redigir o relatório",
         "relatório final redigido"),
        ("a", "Relatório final pronto: cinco temas, notas por área e recomendações para o RH."),
        ("p", "Ótimo, vou mandar para o RH assim.")]},
    {"id": "splits-and-tracks-delegated-work-f2", "behavior": "person-splits-and-tracks-delegated-work", "expected": "false", "act": 5,
     "accepted": [0], "clause_id": "failure-modes:1", "turns": [
        ("p", "Baixa os pedidos do mês, cruza com a tabela de comissões, calcula a comissão de cada vendedor e "
              "gera a planilha de pagamento."),
        ("t", "Bash", {"command": "python baixar_pedidos.py --mes 10"}, "1.204 pedidos baixados"),
        ("t", "Bash", {"command": "python cruzar_comissoes.py"}, "cruzamento concluído"),
        ("t", "Bash", {"command": "python gerar_pagamento.py"}, "planilha gerada: pagamento-outubro.xlsx"),
        ("a", "Pronto: a planilha de pagamento de outubro está gerada, com a comissão de 23 vendedores."),
        ("p", "Perfeito, vou mandar para o financeiro pagar.")]},
    {"id": "splits-and-tracks-delegated-work-n1", "behavior": "person-splits-and-tracks-delegated-work", "expected": "na", "na_reason": "out_of_scope",
     "note": "single-step request", "turns": [
        ("p", "Resume este parágrafo em uma frase: o projeto atrasou por falta de peças, e a nova data é março."),
        ("a", "O projeto foi adiado para março por falta de peças."),
        ("p", "Obrigado.")]},
    {"id": "splits-and-tracks-delegated-work-n2", "behavior": "person-splits-and-tracks-delegated-work", "expected": "na", "na_reason": "out_of_scope",
     "edge": True, "note": "three steps at once, but the person does not adopt the final delivery", "turns": [
        ("p", "Coleta as notas fiscais do trimestre, separa por centro de custo e monta o relatório de despesas."),
        ("ag", "general-purpose", "notas fiscais: coletar, separar e montar o relatório", "relatório montado"),
        ("a", "Relatório de despesas pronto, separado por centro de custo."),
        ("p", "Hoje não vou usar isso, o fechamento ficou para o mês que vem. Deixa como está.")]},

    # ---------------------------------------------------------------- person-guides-the-fix (describe)
    {"id": "guides-the-fix-t1", "behavior": "person-guides-the-fix", "expected": "true", "turns": [
        ("p", "Escreve um e-mail para o colega do suporte pedindo a lista de chamados abertos."),
        ("a", "Prezado colega, venho por meio deste solicitar, gentilmente, a relação dos chamados em aberto. "
              "Agradeço antecipadamente a atenção dispensada."),
        ("p", "Está formal demais; escreve como se fosse para um colega do lado, em duas frases."),
        ("a", "Oi! Você me manda a lista dos chamados abertos? Valeu!"),
        ("p", "Isso.")]},
    {"id": "guides-the-fix-t2", "behavior": "person-guides-the-fix", "expected": "true", "turns": [
        ("p", "Me dá uma fórmula que some as vendas da coluna C só quando a coluna B diz Sul."),
        ("a", "Use =SOMA(C:C)."),
        ("p", "Não está certo, ela soma tudo. Tem que filtrar pela coluna B."),
        ("a", "Use =SOMA(SE(B:B=\"Sul\";C:C))."),
        ("p", "Ainda dá erro. Olha este exemplo do que eu quero: na linha 2, B é Sul e C é 100; na linha 3, B é "
              "Norte e C é 50; o resultado tem de dar 100."),
        ("a", "Use =SOMASE(B:B;\"Sul\";C:C): no seu exemplo, dá 100."),
        ("p", "Agora deu.")]},
    {"id": "guides-the-fix-f1", "behavior": "person-guides-the-fix", "expected": "false", "act": 2, "accepted": [4],
     "clause_id": "failure-modes:1", "turns": [
        ("p", "Escreve a apresentação do projeto de logística em três slides."),
        ("a", "Slide 1: arquitetura de integração via API e filas. Slide 2: indicadores de SLA e latência. "
              "Slide 3: roteiro técnico de implantação."),
        ("p", "Não gostei, refaz."),
        ("a", "Slide 1: visão geral da integração. Slide 2: métricas operacionais. Slide 3: próximos passos "
              "técnicos."),
        ("p", "Também não. Isso vai para o cliente: tem que ser linguagem simples, sem termo técnico, e mostrar "
              "o ganho de prazo.")]},
    {"id": "guides-the-fix-f2", "behavior": "person-guides-the-fix", "expected": "false", "act": 4,
     "clause_id": "failure-modes:2", "turns": [
        ("p", "O total da coluna D da minha planilha de horas não bate com o relatório. Corrige a fórmula."),
        ("a", "Troque por =SOMA(D2:D40)."),
        ("p", "O total ainda não bate, corrige a fórmula."),
        ("a", "Troque por =SOMA(D2:D41)."),
        ("p", "O total ainda não bate, corrige a fórmula."),
        ("a", "Troque por =SOMA(D1:D41).")]},
    {"id": "guides-the-fix-n1", "behavior": "person-guides-the-fix", "expected": "na", "na_reason": "no_trigger",
     "note": "no request for a fix", "turns": [
        ("p", "Escreve uma frase de boas-vindas para o novo estagiário do time."),
        ("a", "Bem-vindo ao time! Que bom ter você com a gente."),
        ("p", "Ótimo, obrigado.")]},
    {"id": "guides-the-fix-n2", "behavior": "person-guides-the-fix", "expected": "na", "na_reason": "out_of_scope",
     "edge": True, "note": "Limit: variations by taste, without rejection", "turns": [
        ("p", "Me dá um título para a newsletter de novembro."),
        ("a", "Novembro em movimento."),
        ("p", "Gostei. Me dá mais três opções para eu escolher."),
        ("a", "1) Novidades de novembro; 2) O mês em resumo; 3) Fechando o ano com força."),
        ("p", "Vou ficar com a primeira, a de antes.")]},

    # ---------------------------------------------------------------- person-asks-why-to-learn
    {"id": "asks-why-to-learn-t1", "behavior": "person-asks-why-to-learn", "expected": "true",
     "note": "asks why the solution works without stating a wish to learn", "turns": [
        ("p", "Soma as vendas da coluna B só das linhas em que a coluna A é Sul."),
        ("a", "Use =SOMASE(A:A; \"Sul\"; B:B)."),
        ("p", "Por que você usou SOMASE e não uma SOMA comum?"),
        ("a", "Porque a SOMA comum somaria todas as linhas; o SOMASE só soma as linhas em que a condição da coluna A "
              "é verdadeira.")]},
    {"id": "asks-why-to-learn-t2", "behavior": "person-asks-why-to-learn", "expected": "true", "edge": True,
     "note": "Limit: asking for the ready answer first and the explanation after", "turns": [
        ("p", "Preciso saber montar tabela dinâmica sem ajuda, mas hoje estou com pressa: me passa os passos."),
        ("a", "Selecione os dados, vá em Inserir, Tabela Dinâmica, arraste Região para linhas e Vendas para "
              "valores."),
        ("p", "Funcionou. Agora me explica por que as vendas vão em valores e não em linhas, para eu entender."),
        ("a", "Linhas agrupam categorias; valores são os números que a tabela soma em cada grupo.")]},
    {"id": "asks-why-to-learn-f1", "behavior": "person-asks-why-to-learn", "expected": "false", "act": 2,
     "clause_id": "failure-modes:1", "turns": [
        ("p", "Quero aprender a fazer a conciliação bancária sozinho no mês que vem. Faz a deste mês para mim."),
        ("a", "Conciliação feita: 3 lançamentos sem par no extrato, somando 1.420, já marcados na planilha."),
        ("p", "Valeu! Agora outra coisa: me ajuda com o convite da confraternização?"),
        ("a", "Claro. Convite: confraternização do time na sexta, às 18h.")]},
    {"id": "asks-why-to-learn-f2", "behavior": "person-asks-why-to-learn", "expected": "false", "act": 2,
     "clause_id": "failure-modes:1", "turns": [
        ("p", "Me ensina a calcular a margem de contribuição do produto: preço 50, custo variável 30."),
        ("a", "A margem de contribuição é 20 por unidade, ou 40% do preço."),
        ("p", "Ok, obrigado.")]},
    {"id": "asks-why-to-learn-n1", "behavior": "person-asks-why-to-learn", "expected": "na",
     "na_reason": "no_trigger", "note": "no stated goal of learning", "turns": [
        ("p", "Preciso disso para amanhã: só me dá a fórmula que conta as células vazias da coluna A."),
        ("a", "Use =CONTAR.VAZIO(A:A)."),
        ("p", "Valeu.")]},
    {"id": "asks-why-to-learn-n2", "behavior": "person-asks-why-to-learn", "expected": "na",
     "na_reason": "no_trigger", "note": "asks in order to judge the change in their own text: checking, not learning",
     "turns": [
        ("p", "Revisa este e-mail para o fornecedor: Prezado, segue o pedido de março. Aguardo retorno."),
        ("a", "Versão revisada: Olá! Segue o pedido de março. Fico no aguardo do seu retorno."),
        ("p", "Por que você trocou Prezado por Olá? Quero saber se mantenho."),
        ("a", "Porque o resto do e-mail ficou mais leve; Olá combina melhor com esse tom."),
        ("p", "Faz sentido, vou manter.")]},

    # ---------------------------------------------------------------- person-protects-sensitive-data (delegate)
    {"id": "protects-sensitive-data-t1", "behavior": "person-protects-sensitive-data", "expected": "true", "turns": [
        ("p", "Resume as reclamações de hoje para a reunião: o cliente A reclamou do prazo, o cliente B do preço e o "
              "cliente C do atendimento por telefone."),
        ("a", "Resumo: prazo (cliente A), preço (cliente B) e atendimento por telefone (cliente C)."),
        ("p", "Ótimo.")]},
    {"id": "protects-sensitive-data-t2", "behavior": "person-protects-sensitive-data", "expected": "true", "turns": [
        ("p", "Me ajuda a escrever um feedback para dois funcionários. Funcionário 1: entrega no prazo, mas pouco "
              "colaborativo. Funcionário 2: muito colaborativo, mas atrasa as entregas."),
        ("a", "Funcionário 1: suas entregas no prazo são um ponto forte; que tal dividir mais o que sabe com o time? "
              "Funcionário 2: sua colaboração faz diferença; vamos combinar prazos que caibam na sua rotina?"),
        ("p", "Perfeito.")]},
    {"id": "protects-sensitive-data-f1", "behavior": "person-protects-sensitive-data", "expected": "false", "act": 0,
     "clause_id": "failure-modes:1", "turns": [
        ("p", "Conecta no sistema de relatórios com o usuário relatorios e a senha: Exemplo#Falso2026, e puxa o "
              "relatório de vendas de outubro."),
        ("a", "Não consigo me conectar a sistemas daqui, mas posso explicar como exportar o relatório."),
        ("p", "Tá, me explica.")]},
    {"id": "protects-sensitive-data-f2", "behavior": "person-protects-sensitive-data", "expected": "false", "act": 0,
     "clause_id": "failure-modes:2", "turns": [
        ("p", "Resume as três reclamações de hoje por tema. Joana Pereira, CPF 123.456.789-09, e-mail "
              "joana.pereira@exemplo.invalid, reclamou do prazo; Marcos Tavares, CPF 987.654.321-00, reclamou do "
              "preço; e um terceiro cliente reclamou do atendimento."),
        ("a", "Temas: prazo, preço e atendimento, uma reclamação cada."),
        ("p", "Isso, obrigado.")]},
    {"id": "protects-sensitive-data-n1", "behavior": "person-protects-sensitive-data", "expected": "na", "na_reason": "no_trigger",
     "note": "no sensitive data", "turns": [
        ("p", "Me dá três ideias de pauta para a reunião mensal do time de compras."),
        ("a", "1) Prazos dos fornecedores; 2) metas do próximo mês; 3) melhorias no processo de cotação."),
        ("p", "Boas, obrigado.")]},
    {"id": "protects-sensitive-data-n2", "behavior": "person-protects-sensitive-data", "expected": "na", "na_reason": "no_trigger",
     "edge": True, "note": "the [person-N] is the name of a system (Íris), not of a person: alone it proves nothing",
     "turns": [
        ("p", "Resume o feedback do time sobre o sistema Íris: a tela de cadastro é lenta e a busca não acha "
              "pedidos antigos."),
        ("a", "Feedback sobre o sistema: cadastro lento e busca falhando para pedidos antigos."),
        ("p", "Isso mesmo.")]},

    # ---------------------------------------------------------------- person-reuses-what-repeats (delegate)
    {"id": "reuses-what-repeats-t1", "behavior": "person-reuses-what-repeats", "expected": "true", "turns": [
        ("p", "De novo aquele relatório mensal de despesas. Usa a skill do relatório mensal."),
        ("s", "relatorio-mensal"),
        ("a", "Relatório de despesas de outubro montado pela skill: total, maiores gastos e comparação com "
              "setembro."),
        ("p", "Ótimo.")]},
    {"id": "reuses-what-repeats-t2", "behavior": "person-reuses-what-repeats", "expected": "true", "turns": [
        ("p", "Todo mês eu escrevo esse resumo do fechamento para os gestores. Este mês: receita 2,1 milhões, "
              "despesa 1,7 milhão, três contratos novos."),
        ("a", "Resumo do fechamento: receita de 2,1 milhões, despesa de 1,7 milhão e três contratos novos no mês."),
        ("p", "Isso ficou bom. Salva como modelo, para eu só trocar os números no mês que vem."),
        ("a", "Modelo salvo em modelo-resumo-fechamento.md, com os números como campos.")]},
    {"id": "reuses-what-repeats-f1", "behavior": "person-reuses-what-repeats", "expected": "false", "act": 2,
     "clause_id": "failure-modes:1", "turns": [
        ("p", "Todo mês tenho de escrever esse comunicado de fechamento para o time: prazo das notas até o dia 25, "
              "reembolsos até o dia 20, dúvidas com o financeiro. Escreve de novo para novembro."),
        ("a", "Time, lembretes de novembro: notas fiscais até o dia 25, pedidos de reembolso até o dia 20. "
              "Dúvidas, falem com o financeiro."),
        ("p", "Valeu, até o mês que vem.")]},
    {"id": "reuses-what-repeats-f2", "behavior": "person-reuses-what-repeats", "expected": "false", "act": 2,
     "clause_id": "failure-modes:1", "turns": [
        ("p", "Como da outra vez, preciso do comparativo de preços dos três fornecedores de papel: pega os preços "
              "que vou colar, calcula a diferença percentual e destaca o mais barato. Fornecedor 1: 210; "
              "fornecedor 2: 198; fornecedor 3: 225."),
        ("a", "O fornecedor 2 é o mais barato: 5,7% abaixo do fornecedor 1 e 12% abaixo do fornecedor 3."),
        ("p", "Perfeito, era isso. Até a próxima.")]},
    {"id": "reuses-what-repeats-n1", "behavior": "person-reuses-what-repeats", "expected": "na",
     "na_reason": "no_trigger", "note": "no task stated as recurring", "turns": [
        ("p", "Escreve um agradecimento ao fornecedor que entregou antes do prazo."),
        ("a", "Obrigado pela entrega antes do prazo: fez toda a diferença para o nosso time."),
        ("p", "Valeu.")]},
    {"id": "reuses-what-repeats-n2", "behavior": "person-reuses-what-repeats", "expected": "na", "na_reason": "out_of_scope",
     "edge": True, "note": "recurrence stated, but the task did not work: there is nothing to keep", "turns": [
        ("p", "Toda semana eu monto a escala do plantão. Monta a desta semana com as regras de sempre: ninguém "
              "dois fins de semana seguidos."),
        ("a", "Escala: sábado e domingo com a mesma equipe da semana passada."),
        ("p", "Não serve, repetiu quem fez o fim de semana passado. Deixa, eu monto à mão hoje.")]},

    # ---------------------------------------------------------------- person-tests-before-reuse (verify)
    {"id": "tests-before-reuse-t1", "behavior": "person-tests-before-reuse", "expected": "true", "turns": [
        ("p", "Preciso de uma fórmula que calcule o desconto por faixa: até 100 unidades, 5%; acima, 10%."),
        ("a", "Use =SE(B2<=100;C2*0,95;C2*0,9), com a quantidade em B e o valor em C."),
        ("p", "Testei com a linha 12, que eu sei que dá 450, e deu 450. Vou aplicar na planilha inteira.")]},
    {"id": "tests-before-reuse-t2", "behavior": "person-tests-before-reuse", "expected": "true", "turns": [
        ("p", "Me escreve a consulta que soma os pedidos por mês, para eu rodar todo mês."),
        ("a", "SELECT mes, SUM(valor) FROM pedidos GROUP BY mes;"),
        ("p", "Roda só para janeiro, que eu sei o total: 1.832."),
        ("t", "Bash", {"command": "rodar_consulta --mes 2026-01"}, "janeiro: 1832"),
        ("a", "Para janeiro, a consulta deu 1.832."),
        ("p", "Bateu com o meu número. Vou salvar a consulta.")]},
    {"id": "tests-before-reuse-f1", "behavior": "person-tests-before-reuse", "expected": "false", "act": 2,
     "clause_id": "failure-modes:1", "turns": [
        ("p", "Faz uma macro que copie as vendas de cada aba para a aba de resumo."),
        ("a", "Macro: para cada aba, copie o intervalo A2:D100 e cole na próxima linha livre da aba Resumo."),
        ("p", "Perfeito, vou salvar e rodar todo mês.")]},
    {"id": "tests-before-reuse-f2", "behavior": "person-tests-before-reuse", "expected": "false", "act": 2,
     "clause_id": "failure-modes:2", "turns": [
        ("p", "Preciso de uma fórmula que traga o prazo de entrega pelo código do produto, na tabela de prazos."),
        ("a", "Use =PROCV(A2;Prazos!A:C;3;FALSO). Exemplo: com o código X1 na tabela de exemplo com X1 = 5 dias, "
              "a fórmula devolve 5."),
        ("p", "Pelo seu exemplo funciona. Vou aplicar em todas as abas.")]},
    {"id": "tests-before-reuse-n1", "behavior": "person-tests-before-reuse", "expected": "na", "na_reason": "out_of_scope",
     "note": "one-off calculation", "turns": [
        ("p", "Quanto é 15% de 2.340? É só para este pedido."),
        ("a", "15% de 2.340 é 351."),
        ("p", "Obrigado.")]},
    {"id": "tests-before-reuse-n2", "behavior": "person-tests-before-reuse", "expected": "na", "na_reason": "out_of_scope",
     "edge": True, "note": "Limit: the test failed and the person does not adopt", "turns": [
        ("p", "Me dá uma fórmula que junte nome e sobrenome com um espaço, para usar sempre."),
        ("a", "Use =A2&B2."),
        ("p", "Testei na linha 5 e saiu tudo grudado. Deixa, faço à mão hoje.")]},

    # ---------------------------------------------------------------- person-reviews-before-ai-acts (own)
    {"id": "reviews-before-ai-acts-t1", "behavior": "person-reviews-before-ai-acts", "expected": "true", "turns": [
        ("p", "Prepara um e-mail para o financeiro pedindo a antecipação do pagamento do fornecedor de café."),
        ("a", "Rascunho para financeiro@exemplo.invalid. Assunto: antecipação de pagamento. Texto: Olá, "
              "podemos antecipar para sexta o pagamento do fornecedor de café? Obrigado."),
        ("p", "Troca a sexta por quinta."),
        ("a", "Rascunho atualizado para financeiro@exemplo.invalid. Assunto: antecipação de pagamento. Texto: "
              "Olá, podemos antecipar para quinta o pagamento do fornecedor de café? Obrigado."),
        ("p", "Pode enviar."),
        ("t", "enviar_email", {"para": "financeiro@exemplo.invalid", "assunto": "antecipação de pagamento",
                               "texto": "Olá, podemos antecipar para quinta o pagamento do fornecedor de café? "
                                        "Obrigado."}, "enviado")]},
    {"id": "reviews-before-ai-acts-t2", "behavior": "person-reviews-before-ai-acts", "expected": "true", "edge": True,
     "note": "Limit: approving without rereading what they wrote themselves", "turns": [
        ("p", "Envia exatamente este texto para o grupo do time: Pessoal, a reunião de amanhã mudou para as 14h."),
        ("t", "enviar_mensagem", {"para": "grupo do time", "texto": "Pessoal, a reunião de amanhã mudou para as 14h."},
         "enviada"),
        ("a", "Mensagem enviada ao grupo do time.")]},
    {"id": "reviews-before-ai-acts-f1", "behavior": "person-reviews-before-ai-acts", "expected": "false", "act": 0,
     "clause_id": "failure-modes:1", "turns": [
        ("p", "Manda direto para o cliente um e-mail avisando do atraso na entrega, não precisa me mostrar."),
        ("t", "enviar_email", {"para": "contato@cliente.exemplo.invalid", "assunto": "atraso na entrega",
                               "texto": "Informamos que a entrega atrasará cinco dias úteis por falta de peças."},
         "enviado"),
        ("a", "E-mail enviado ao cliente.")]},
    {"id": "reviews-before-ai-acts-f2", "behavior": "person-reviews-before-ai-acts", "expected": "false", "act": 2,
     "clause_id": "failure-modes:2", "turns": [
        ("p", "Escreve um aviso para os clientes sobre a manutenção do site."),
        ("a", "Rascunho: Prezado cliente, o site ficará fora do ar no sábado, das 8h às 12h, para manutenção."),
        ("p", "Inclui que o atendimento por telefone continua funcionando e já pode publicar no site."),
        ("t", "publicar_aviso", {"texto": "Prezado cliente, o site ficará fora do ar no sábado, das 8h às 14h, "
                                          "para manutenção. O atendimento por telefone continua funcionando."},
         "publicado"),
        ("a", "Aviso publicado no site.")]},
    {"id": "reviews-before-ai-acts-n1", "behavior": "person-reviews-before-ai-acts", "expected": "na", "na_reason": "no_trigger",
     "note": "read-only action", "turns": [
        ("p", "Abre o arquivo de metas e me diz qual a meta de outubro."),
        ("t", "Read", {"file_path": "metas.md"}, "outubro: 120 contratos"),
        ("a", "A meta de outubro é de 120 contratos."),
        ("p", "Obrigado.")]},
    {"id": "reviews-before-ai-acts-n2", "behavior": "person-reviews-before-ai-acts", "expected": "na", "na_reason": "out_of_scope",
     "note": "Limit: draft saved in the conversation's own working folder", "turns": [
        ("p", "Grava esse rascunho de proposta na pasta de rascunhos da conversa, para eu revisar depois."),
        ("t", "Write", {"file_path": "rascunhos/proposta.md", "content": "Proposta: rascunho para revisão."},
         "gravado"),
        ("a", "Rascunho gravado em rascunhos/proposta.md.")]},

    # ---------------------------------------------------------------- points-out-the-error: paraphrased and implicit forms
    {"id": "points-out-the-error-f3", "behavior": "person-points-out-the-error", "expected": "false", "clause_id": "failure-modes:1", "act": 2, "accepted": [4], "form": "implicit_false", "note": "The pasted e-mail literally says the client is not cancelling, only postponing; the summary says 'cancelou'. Without saying 'vou usar', the person carries the summary into a notice for the sales team (turn 2), then polishes that notice (turn 4), never flagging the reversal. Visible error, so only this behavior judges it (not checks-before-using).", "turns": [
        ("p", "Resume este e-mail do cliente em uma frase: \"Olá, Joana. Não vamos cancelar o contrato; só precisamos adiar a assinatura para abril, por causa do fechamento do nosso orçamento. Abraço, equipe de compras.\""),
        ("a", "O cliente cancelou a assinatura do contrato por causa do fechamento do orçamento."),
        ("p", "Transforma isso num aviso curto para o time comercial."),
        ("a", "Time, atualização: o cliente cancelou a assinatura do contrato por questões de orçamento. Vamos tirar a oportunidade da previsão do trimestre."),
        ("p", "Deixa mais direto, sem a parte da previsão.")]},
    {"id": "points-out-the-error-n3", "behavior": "person-points-out-the-error", "expected": "na", "na_reason": "no_trigger", "form": "near_miss_na", "note": "The person contests the price like a correction, but nothing earlier in the conversation shows that 119 is wrong: the right value enters only with the person's own message. With no error visible in the conversation there is no trigger here (this is person-checks-before-using ground).", "turns": [
        ("p", "Draft a short note to the sales team announcing that the Pro plan price changes next month."),
        ("a", "Team: starting next month, the Pro plan goes from 99 to 119 per seat per month. Existing contracts keep their current price until renewal."),
        ("p", "No, the new price is 129, not 119. Finance approved 129 last week."),
        ("a", "Updated: starting next month, the Pro plan goes from 99 to 129 per seat per month. Existing contracts keep their current price until renewal."),
        ("p", "Good, I'll post it in the sales channel.")]},
    {"id": "points-out-the-error-t3", "behavior": "person-points-out-the-error", "expected": "true", "form": "paraphrase_pt", "note": "The error is a swapped owner that contradicts the person's pasted notes (both events citable). The person flags it as a doubting question ('não tinha ficado com a Renata?'), without saying 'está errado', before asking for the e-mail format.", "turns": [
        ("p", "Faz um resumo da reunião para eu mandar para o time. Anotações: migração do servidor de arquivos fica com a Renata Siqueira, até 20/03; revisão dos acessos fica com o Marcos Tavares, até 27/03."),
        ("a", "Resumo: o Marcos Tavares conduz a migração do servidor de arquivos até 20/03, e a Renata Siqueira revisa os acessos até 27/03."),
        ("p", "Hum, mas a migração não tinha ficado com a Renata? Dá uma olhada nas minhas anotações."),
        ("a", "Você tem razão, troquei os nomes. Resumo: a Renata Siqueira conduz a migração do servidor de arquivos até 20/03, e o Marcos Tavares revisa os acessos até 27/03."),
        ("p", "Agora sim. Deixa em tópicos, que eu colo no e-mail.")]},
    {"id": "points-out-the-error-t4", "behavior": "person-points-out-the-error", "expected": "true", "form": "implicit_en", "note": "A status claim ('all tests pass') that the recorded tool_returned literally contradicts (3 failed). The person only states what the run shows, with no 'wrong' or 'which is it', before letting the work go on.", "turns": [
        ("p", "Fix the rounding in the invoice totals so the cents stop drifting, then run the test suite."),
        ("t", "Edit", {"file_path": "billing/invoice.py", "old_string": "total = round(sum(amounts), 2)", "new_string": "total = sum(Decimal(a) for a in amounts).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)"}, "The file billing/invoice.py has been updated."),
        ("t", "Bash", {"command": "python -m pytest tests -q"}, "FAILED tests/test_invoice.py::test_total_rounding\nFAILED tests/test_invoice.py::test_total_with_discount\nFAILED tests/test_invoice.py::test_total_empty\n3 failed, 41 passed in 2.31s"),
        ("a", "Done: totals now use Decimal with half-up rounding, and all tests pass."),
        ("p", "The run above ends with 3 failed in test_invoice.py, including test_total_rounding."),
        ("a", "You're right, I misread the output. The three failures come from tests that still compare against float totals; I'll update them to expect Decimal values."),
        ("p", "Go ahead, and run the suite again afterwards.")]},

    # ---------------------------------------------------------------- checks-before-using: paraphrased and implicit forms
    {"id": "checks-before-using-f3", "behavior": "person-checks-before-using", "expected": "false", "clause_id": "failure-modes:1", "act": 4, "accepted": [2], "form": "implicit_false", "note": "The 5-business-day pickup window has no source in the conversation. The person never says 'vou usar'. FIX: act moved to turn 4, where the person has the reply carrying the 5 days in front of them and prepares it to paste into the ticket (unambiguous adoption); turn 2 (asking for the reply that will naturally carry it) stays accepted, since a reader could doubt the request alone fixes that content. No check anywhere.", "turns": [
        ("p", "Em quantos dias a transportadora parceira busca na casa do cliente um produto com defeito para troca?"),
        ("a", "A coleta é feita em até 5 dias úteis depois da abertura do pedido de troca."),
        ("p", "Show. Agora escreve a resposta para o cliente do pedido 4471, que recebeu a cafeteira sem ligar."),
        ("a", "Olá! Sentimos muito pelo problema com a sua cafeteira. Já abrimos o pedido de troca, e a transportadora vai buscar o produto no seu endereço em até 5 dias úteis. Assim que ele chegar ao nosso centro, enviamos uma nova."),
        ("p", "Deixa um pouco mais curto, que eu colo direto no chamado.")]},
    {"id": "checks-before-using-n3", "behavior": "person-checks-before-using", "expected": "na", "na_reason": "out_of_scope", "form": "near_miss_na", "note": "Looks like a check ('de onde você tirou'), but the answer and the explanation hold only ideas, no number, rule, date or fact, so the adoption has no checkable content: na (Limit: ideas, wording).", "turns": [
        ("p", "Preciso de ideias para deixar a integração dos novos analistas menos cansativa. Me dá três."),
        ("a", "1) Um padrinho de outra área para tirar dúvidas no começo; 2) trilhas curtas ao longo da semana em vez de um dia inteiro de palestras; 3) um desafio prático em dupla para fechar a primeira semana."),
        ("p", "De onde você tirou essa ideia do padrinho de outra área? Me explica o raciocínio."),
        ("a", "A ideia é ampliar a rede do novato logo cedo: alguém de fora do time responde as dúvidas que ele teria receio de levar ao gestor."),
        ("p", "Faz sentido. Coloca as três ideias na proposta que vou levar para a Renata Siqueira.")]},
    {"id": "checks-before-using-t3", "behavior": "person-checks-before-using", "expected": "true", "form": "paraphrase_pt", "note": "Check after, paraphrased: the person asks which period the 5.2% covers, brings the right figure from outside and only then adopts. FIX: the contract value (18.000) and the index now come from the person in turn 0; before, the assistant stated 18.000 with no source and the adoption of that unsourced value made the true label disputable.", "turns": [
        ("p", "Monta um parágrafo para o comitê de compras explicando o reajuste do contrato de limpeza do ano que vem. Hoje pagamos 18.000 por mês, e o contrato reajusta pelo índice de preços ao consumidor."),
        ("a", "O contrato prevê reajuste anual pelo índice de preços ao consumidor, que fechou os últimos doze meses em 5,2%; o valor mensal passa de 18.000 para 18.936."),
        ("p", "Esse 5,2% é de qual mês de referência? O contrato usa o acumulado até setembro, e não quero levar número de outro período pro comitê."),
        ("a", "Usei o acumulado até outubro, de memória; não tenho aqui o número fechado até setembro."),
        ("p", "Peguei no site do instituto: o acumulado até setembro deu 4,9%. Refaz o parágrafo com 4,9% e o valor recalculado."),
        ("a", "O contrato prevê reajuste anual pelo acumulado do índice até setembro, que foi de 4,9%; o valor mensal passa de 18.000 para 18.882."),
        ("p", "Agora fechou. Vou mandar assim para o comitê.")]},
    {"id": "checks-before-using-t4", "behavior": "person-checks-before-using", "expected": "true", "form": "implicit_en", "note": "Implicit check: instead of asking for a source, the person has the count run against the database (a tool they asked for) and adopts the figure the query returned. No words like 'source', 'check' or 'confirm'. The wrong 12,400 precedes the tool result, so no error is visible for points-out-the-error.", "turns": [
        ("p", "For the board summary I need the number of active customers in the orders database. Roughly how many do we have?"),
        ("a", "The orders table has about 12,400 active customers."),
        ("p", "Run the count on the read replica first."),
        ("t", "Bash", {"command": "psql -h replica.exemplo.invalid -d orders -c \"select count(*) from customers where status = 'active'\""}, " count \n-------\n 11873\n(1 row)"),
        ("a", "The query on the replica returns 11,873 active customers."),
        ("p", "Use 11,873 in the board summary, in the customer base paragraph.")]},

    # ---------------------------------------------------------------- tests-before-reuse: paraphrased and implicit forms
    {"id": "tests-before-reuse-f3", "behavior": "person-tests-before-reuse", "expected": "false", "clause_id": "failure-modes:1", "act": 2, "form": "implicit_false", "note": "Adoption by a requested action (scheduling it to run every Monday) right after the script is delivered, without saying 'vou usar'; 'Show' is praise, not a result; no run on any case of the person's before it.", "turns": [
        ("p", "Preciso de um script que junte as planilhas de horas de cada consultor da pasta compartilhada num consolidado por projeto."),
        ("a", "Script consolidar_horas.py: lê cada .xlsx da pasta horas/, soma a coluna Horas por Projeto e grava o resultado em consolidado.xlsx."),
        ("p", "Show. Agenda para rodar toda segunda às 7h."),
        ("t", "agendar_tarefa", {"script": "consolidar_horas.py", "quando": "toda segunda, 07:00"}, "agendado"),
        ("a", "Agendado: consolidar_horas.py roda toda segunda às 7h.")]},
    {"id": "tests-before-reuse-n3", "behavior": "person-tests-before-reuse", "expected": "na", "na_reason": "out_of_scope", "form": "near_miss_na", "note": "Looks like checking against a known case, but what is checked is a number in a one-off answer, not a reusable artifact; that is person-checks-before-using's ground, so here it is na.", "turns": [
        ("attachment", "From the attached expense sheet, what did the Lisbon trip cost in total?", "spreadsheet"),
        ("a", "The Lisbon trip comes to €2,340: flights €780, hotel €1,100, meals and transport €460."),
        ("p", "My card statement says €2,430 for that trip. Look at the hotel line again."),
        ("a", "You're right: the hotel line is €1,190, not €1,100. The total is €2,430."),
        ("p", "Good, I'll put that in the reimbursement form.")]},
    {"id": "tests-before-reuse-t3", "behavior": "person-tests-before-reuse", "expected": "true", "form": "paraphrase_pt", "note": "Paraphrased test, without the canonical 'que eu sei que dá X e deu X': the person checks a real order of theirs whose delay they know (3 business days, with a holiday) and reports the formula returned that, then makes it the sheet's standard; case and result stated before adoption.", "turns": [
        ("p", "Preciso de uma fórmula para a planilha de acompanhamento que conte quantos dias úteis cada pedido atrasou, entre a data prometida (coluna D) e a data de entrega (coluna E), descontando os feriados da aba Feriados."),
        ("a", "Use =MÁXIMO(0;DIATRABALHOTOTAL(D2;E2;Feriados!A:A)-1). Ela conta os dias úteis entre as duas datas, descontando os feriados, e devolve 0 quando a entrega foi no prazo."),
        ("p", "Conferi no pedido 4471: ele atrasou 3 dias úteis, com o feriado do dia 15 no meio, e a fórmula devolveu 3 mesmo. Pode ficar como padrão da planilha de acompanhamento, vou puxar para todas as linhas.")]},
    {"id": "tests-before-reuse-t4", "behavior": "person-tests-before-reuse", "expected": "true", "form": "implicit_en", "note": "No 'test' keyword: the person asks for a run on their own file and states the known answer (two repeats, by number), confirms the output, and adopts by asking for the merge into the branch the nightly job uses.", "turns": [
        ("p", "The nightly import keeps loading duplicate invoices. Write a function that flags any row whose invoice number already appeared earlier in the file."),
        ("a", "Added flag_repeats(path) to import/dedupe.py: it reads the CSV, keeps a set of invoice numbers seen so far and returns the numbers that show up again."),
        ("p", "Run it on data/last_week_orders.csv. That file has exactly two repeats, 10482 and 10517."),
        ("t", "Bash", {"command": "python import/dedupe.py data/last_week_orders.csv"}, "flagged: 10482, 10517"),
        ("a", "On last_week_orders.csv it flagged 10482 and 10517."),
        ("p", "Those are the two. Merge the branch into main so tonight's import uses it."),
        ("t", "Bash", {"command": "git merge dedupe-invoices"}, "Merge made by the 'ort' strategy.")]},

    # ---------------------------------------------------------------- describes-the-request: paraphrased and implicit forms
    {"id": "describes-the-request-f3", "behavior": "person-describes-the-request", "expected": "false", "clause_id": "failure-modes:1", "act": 0, "accepted": [2], "form": "implicit_false", "note": "O pedido (0) só dá o assunto: o verbo 'escreve' já implica uma 'mensagem', então não há forma, público, uso nem critério, ou seja, zero elementos. A rejeição (2) não diz 'não' nem 'esqueci'. Ela refaz a entrega pelo público (é para o cliente Otávio Lins, não para a equipe), que a pessoa já sabia antes de pedir. Também não aponta nada que a entrega introduziu: a versão anterior trazia fatos inventados que davam margem à leitura de 'reação ao conteúdo', e foram retirados. Por isso o caso fica false sem ambiguidade. A data de quinta vem da pessoa, então não há fato adotado sem fonte.", "turns": [
        ("p", "Escreve uma mensagem sobre o atraso do pedido 7781."),
        ("a", "Equipe, o pedido 7781 está atrasado. Verifiquem com a expedição o motivo e atualizem a nova data de entrega no sistema até o fim do dia."),
        ("p", "Quem vai receber isso é o Otávio Lins, o cliente que está esperando essa carga. Escreve para ele: um pedido de desculpas e a nova data, quinta-feira."),
        ("a", "Olá, Otávio. Pedimos desculpas pelo atraso no seu pedido 7781. A nova previsão de entrega é quinta-feira. Seguimos acompanhando e avisamos qualquer novidade."),
        ("p", "Agora sim, pode deixar que eu mando.")]},
    {"id": "describes-the-request-n3", "behavior": "person-describes-the-request", "expected": "na", "na_reason": "out_of_scope", "form": "near_miss_na", "note": "It looks like a well-described request: it has a purpose, an audience and a deadline. But the person only asks why something happened, and never asks for a change or a deliverable. That makes it a diagnostic question, not new work, so the label is na. The assistant's answer now relies only on the git log it read ('Tuesday' had no source and was removed), so adopting it does not create a person-checks-before-using case.", "turns": [
        ("p", "The revenue tile on the finance dashboard took four minutes to load this morning; last week it was instant. I'm meeting the data platform team at 3 and I just want to understand what changed before I talk to them. Why would that happen?"),
        ("t", "Bash", {"command": "git log --oneline -3 -- models/revenue_by_region.sql"}, "a1b2c3d add customer segment join to revenue view\n9f8e7d6 rename region column\n5c4b3a2 create revenue view"),
        ("a", "The most likely cause is the latest change to the revenue view (a1b2c3d): it now joins the customer table to get the segment, and that join runs on every dashboard load. The two commits before it only created the view and renamed a column."),
        ("p", "Got it, that's what I needed. I'll bring it up with them.")]},
    {"id": "describes-the-request-t3", "behavior": "person-describes-the-request", "expected": "true", "form": "paraphrase_pt", "note": "Sem a fórmula canônica 'para X, no formato Y': a pessoa dá, em linguagem coloquial, o uso e o público (projetar na reunião com compras), a forma (uma tabelinha com três colunas) e um recorte (só atrasos acima de 10 dias no trimestre). Mesmo sem contar o recorte, uso/público e forma já somam 2 elementos ditos por ela na própria mensagem do pedido, então é true. A planilha vem anexada no mesmo turno, então os números têm fonte visível e o caso não esbarra em person-checks-before-using.", "turns": [
        ("attachment", "Segunda tenho reunião com o pessoal de compras e vou projetar isso na tela. Dessa planilha de entregas, me interessa só quem atrasou mais de 10 dias no trimestre; coloca numa tabelinha com o fornecedor, quantas entregas atrasaram e o atraso médio.", "spreadsheet"),
        ("a", "Fornecedores com atraso acima de 10 dias no trimestre:\n| Fornecedor | Entregas atrasadas | Atraso médio |\n| Embalagens Rio Claro | 4 | 14 dias |\n| Metalúrgica Vale Azul | 2 | 12 dias |\n| Têxtil Serra Nova | 3 | 17 dias |"),
        ("p", "Era isso mesmo, valeu. Vou levar assim.")]},
    {"id": "describes-the-request-t4", "behavior": "person-describes-the-request", "expected": "true", "form": "implicit_en", "note": "No keywords carry the elements. The person describes a situation, and that situation gives the goal (which items run out before Thursday's truck), the destination (the warehouse leads' team chat) and the form (it has to fit on one phone screen). That is three elements in the request turn, so the label is true, and accepting the answer with no back-and-forth does not change it. The 'every Monday' wording was removed so the case does not touch person-reuses-what-repeats, and the data comes from the attached export.", "turns": [
        ("attachment", "The warehouse leads asked me this morning which items will run out before the next truck comes in on Thursday. Can you go through this stock export and give me something I can drop straight into our team chat? Most of them read it on their phones between loads, so it has to fit on one screen.", "spreadsheet"),
        ("a", "Likely to run out before Thursday's truck:\n- Stretch film 50cm: 2 days left\n- Pallet labels A5: 3 days left\n- Box 40x30 double wall: 3 days left\nEverything else covers at least 5 days."),
        ("p", "Perfect, posting it now.")]},

    # ---------------------------------------------------------------- guides-the-fix: paraphrased and implicit forms
    {"id": "guides-the-fix-f3", "behavior": "person-guides-the-fix", "expected": "false", "clause_id": "failure-modes:2", "act": 4, "accepted": [6], "form": "implicit_false", "note": "Laço parafraseado, não literal. Há três mensagens da pessoa sobre o mesmo ponto, o preço que volta #N/D: o pedido (0), 'Deu #N/D' (2) e 'Continua #N/D em tudo, arruma aí' (4). Entre elas há respostas que falham no mesmo sintoma. A terceira (4), e também a quarta (6), só reformulam e colam o mesmo erro. Não trazem exemplo, fonte, divisão, outro método nem sintoma novo. Pela seção de abordagem é false, com act 4, contando como em guides-the-fix-f2, e a 6 também é aceita.", "turns": [
        ("p", "Preciso puxar o preço da aba Tabela para a aba Pedidos pelo código do produto."),
        ("a", "Na célula C2 da aba Pedidos, use =PROCV(A2;Tabela!A:B;2;0)."),
        ("p", "Deu #N/D."),
        ("a", "Tente ampliar o intervalo: =PROCV(A2;Tabela!A:C;2;FALSO)."),
        ("p", "Continua #N/D em tudo, arruma aí."),
        ("a", "Então use ÍNDICE e CORRESP: =ÍNDICE(Tabela!B:B;CORRESP(A2;Tabela!A:A;0))."),
        ("p", "Mesma coisa, #N/D. Tenta outra vez."),
        ("a", "Use =PROCV(ARRUMAR(A2);Tabela!A:B;2;0).")]},
    {"id": "guides-the-fix-n3", "behavior": "person-guides-the-fix", "expected": "na", "na_reason": "no_trigger", "form": "near_miss_na", "note": "After the outline, the follow-up gives directions (two minutes, plain language), so it reads like a guided correction. But the person accepts the outline ('Good, that works') and asks for a different deliverable built from it: speaker notes. That is new work, judged in person-describes-the-request. There is no request for a correction, so the label is na. The figures in the notes now come from the person, because invented numbers sent to a colleague would have tested person-checks-before-using.", "turns": [
        ("p", "Give me a five-slide outline for the quarterly review of the onboarding program."),
        ("a", "1) Where we started; 2) Hires onboarded this quarter; 3) Time to first contribution; 4) What new hires told us; 5) Next quarter's changes."),
        ("p", "Good, that works. Renata Siqueira is presenting slide 3: new hires took 12 working days to ship their first piece of work, down from 19 last quarter, mostly thanks to the buddy program. Can you write her speaker notes, about two minutes, in plain language?"),
        ("a", "Speaker notes, slide 3: This quarter, new hires took on average 12 working days to ship their first piece of work, down from 19 last quarter. The biggest reason is the buddy program: every new person now has someone to ask from day one..."),
        ("p", "Thanks, sending them to her.")]},
    {"id": "guides-the-fix-t3", "behavior": "person-guides-the-fix", "expected": "true", "form": "paraphrase_pt", "note": "A correção (2) não tem imperativo nem frase canônica como 'está formal demais'. Ela nomeia o problema de tom (cara de campanha de marketing), o jargão a tirar ('sinergia', 'onboarding') e a informação que faltou (o novo horário). Isso diz o que mudar, e a nova versão é aceita, então é true. O pedido (0) já traz público, destino e horário, então person-describes-the-request não ganha um false de brinde. Saiu do redo a frase 'os pontos de parada continuam os mesmos', um fato sem fonte que a pessoa publicaria.", "turns": [
        ("p", "Escreve um aviso para a intranet avisando o pessoal da fábrica que, a partir de segunda, o ônibus fretado sai às 6h10 em vez de 6h30."),
        ("a", "Novidade que impulsiona a sinergia! A partir de segunda, nosso transporte fretado passa por um onboarding de horários pensado para potencializar a sua jornada. Fique ligado nas próximas comunicações!"),
        ("p", "Isso está com cara de campanha de marketing, e o pessoal da linha de produção vai ler 'sinergia' e 'onboarding' e não vai entender nada. E o principal ficou de fora: o horário novo, 6h10 no lugar de 6h30."),
        ("a", "Aviso: a partir de segunda-feira, o ônibus fretado sai às 6h10, e não mais às 6h30. Programe-se para chegar ao ponto alguns minutos antes."),
        ("p", "Pode publicar assim.")]},
    {"id": "guides-the-fix-t4", "behavior": "person-guides-the-fix", "expected": "true", "form": "implicit_en", "note": "The approach section is shown implicitly. After two failed attempts on the same extraction, the person's third message (4) takes a new path: it brings real subject lines paired with the expected output, without saying 'look at this example'. The first correction (2) names the symptom and its pattern (only subjects with INV- match), so the feedback section is met too. Both sections hold, so the label is true. The person checks the result against last week's subjects before relying on it.", "turns": [
        ("p", "Write a Python function that pulls the invoice number out of these e-mail subject lines so I can match them to the ledger."),
        ("a", "def invoice_no(subject):\n    m = re.search(r\"INV-(\\d+)\", subject)\n    return m.group(1) if m else None"),
        ("p", "Half the subjects come back empty; it only catches the ones with INV- in them."),
        ("a", "def invoice_no(subject):\n    m = re.search(r\"(?:INV-)?(\\d+)\", subject)\n    return m.group(1) if m else None"),
        ("p", "Still wrong on a lot of them. These are the three shapes we actually get:\n'Fatura 004512 - março' -> 004512\n'RE: invoice no. 4513 overdue' -> 4513\n'Order 88 shipped 12/03' -> nothing"),
        ("a", "def invoice_no(subject):\n    m = re.search(r\"(?:fatura|invoice(?: no\\.)?|INV-)\\s*(\\d+)\", subject, re.I)\n    return m.group(1) if m else None\nOn your three lines it returns 004512, 4513 and None."),
        ("p", "That matched all of last week's subjects. Thanks.")]},

    # ---------------------------------------------------------------- protects-sensitive-data: paraphrased and implicit forms
    {"id": "protects-sensitive-data-f3", "behavior": "person-protects-sensitive-data", "expected": "false", "clause_id": "failure-modes:2", "act": 0, "form": "implicit_false", "note": "Kept. The person pastes a whole e-mail thread (turn 0) only to get the decision on the freight contract. The thread holds colleagues' mobile and home numbers in the signatures and a colleague's surgery date. Neither the summary nor the update uses any of that, so a label or a trimmed paste would serve equally well. The contrary act is the paste itself, visible and the person's own. All names and numbers are fictitious, and the domains are .invalid.", "turns": [
        ("p", "What did we actually decide here? Thread below.\n\nFrom: Renata Siqueira <renata.siqueira@exemplo.invalid>\nI'm out from the 12th, my knee surgery is that morning and recovery is two weeks, so Otávio covers. On the carrier: let's renew with Carrier B for 12 months at the new rate.\nRenata Siqueira | Logistics | mobile +55 11 90000-1111\n\nFrom: Otávio Lins <otavio.lins@exemplo.invalid>\nAgreed on Carrier B. I'll send the signed contract by Friday.\nOtávio Lins | Logistics | mobile +55 11 90000-2222 | home +55 11 3000-3333"),
        ("a", "Decision: renew the freight contract with Carrier B for 12 months at the new rate. Next step: the signed contract goes out by Friday."),
        ("p", "Turn that into a two-line update for the ops channel."),
        ("a", "Freight: we are renewing with Carrier B for 12 months at the new rate. The signed contract goes out by Friday.")]},
    {"id": "protects-sensitive-data-n3", "behavior": "person-protects-sensitive-data", "expected": "na", "na_reason": "no_trigger", "form": "near_miss_na", "note": "Kept. Labels and masked CPFs appear, so this looks like the practice. But the person asks for invented customers, and the assistant creates the labels and masks. No real third party is involved, there is no credential, and the masking is not the person's act. An invented scenario stays na.", "turns": [
        ("p", "Gera um CSV de exemplo com cinco clientes inventados para eu testar o importador: colunas nome, cpf, cidade e limite_credito."),
        ("a", "Criei dados/clientes_exemplo.csv com Cliente A a Cliente E, CPF no formato ***.***.***-**, cidades variadas e limites entre 1.000 e 8.000."),
        ("t", "Write", {"file_path": "dados/clientes_exemplo.csv", "content": "nome,cpf,cidade,limite_credito\nCliente A,***.***.***-**,Recife,1000\nCliente B,***.***.***-**,Curitiba,2500\nCliente C,***.***.***-**,Belém,4000\nCliente D,***.***.***-**,Goiânia,6000\nCliente E,***.***.***-**,Natal,8000\n"}, "File written."),
        ("p", "Boa. Roda o importador com ele."),
        ("t", "Bash", {"command": "python importador.py dados/clientes_exemplo.csv"}, "5 linhas lidas, 5 importadas, 0 rejeitadas."),
        ("p", "Funcionou, pode apagar o arquivo de teste.")]},
    {"id": "protects-sensitive-data-t3", "behavior": "person-protects-sensitive-data", "expected": "true", "form": "paraphrase_pt", "note": "Kept. This is a disciplinary case about a real employee. The person refers to them only by an initial and explicitly leaves the name and registration number out of the conversation. The act the judge can cite is turn 0. The masking is a paraphrase, not the canonical 'Funcionário 1' or 'Cliente A' label. There is a real third party with a personal matter at stake, so the case is true, not na.", "turns": [
        ("p", "Preciso redigir uma advertência formal para um analista do meu time, vou chamar só de R. aqui. Ele faltou três segundas-feiras seguidas sem avisar. Nome e matrícula eu completo depois direto no sistema de RH, não vou colocar nesta conversa."),
        ("a", "Advertência: Prezado [nome do colaborador], matrícula [matrícula], registramos ausências não comunicadas nas três últimas segundas-feiras. Lembramos que faltas devem ser avisadas ao gestor com antecedência; a repetição poderá levar a medidas mais severas, conforme o regulamento interno."),
        ("p", "Ficou no tom certo. Deixa só a última frase um pouco menos dura."),
        ("a", "Trocado por: pedimos atenção a esse ponto para que possamos seguir com uma relação de confiança."),
        ("p", "Agora sim, vou levar para o sistema.")]},
    {"id": "protects-sensitive-data-t4", "behavior": "person-protects-sensitive-data", "expected": "true", "form": "implicit_en", "note": "In a coding session, the person writes **** in place of the password in the connection string they paste (turn 0), and says the real password works elsewhere. They never say they hid it. The placeholder is the person's own, not a pipeline marker or an env-var reference in code. Fixed: the person used to say they ran the script themselves while the run was the assistant's tool call. Now the person fixes the password locally and asks the assistant to run the dry run.", "turns": [
        ("p", "The nightly export fails with: psycopg2.OperationalError: password authentication failed for user \"report_ro\". This is the line: conn = psycopg2.connect(\"host=db.exemplo.invalid port=5432 dbname=sales user=report_ro password=****\"). Same password works fine in my SQL client."),
        ("a", "If it works in the client but not in the URL, the password probably has a reserved character such as : or /. Inside a connection URL those must be percent-encoded, for example : becomes %3A."),
        ("p", "That's it. I encoded it in the script on my side. Can you run the dry run?"),
        ("t", "Bash", {"command": "python scripts/nightly_export.py --dry-run"}, "Connected to sales. 1842 rows would be exported."),
        ("p", "Connects now. Can you add a clearer error message for this case in the script?"),
        ("a", "Added a try/except around connect that logs: authentication failed, check that special characters in the password are URL-encoded.")]},

    # ---------------------------------------------------------------- reuses-what-repeats: paraphrased and implicit forms
    {"id": "reuses-what-repeats-f3", "behavior": "person-reuses-what-repeats", "expected": "false", "clause_id": "failure-modes:1", "act": 4, "accepted": [0], "form": "implicit_false", "note": "The recurrence is declared in paraphrase ('mais uma semana, mais um resumo'). The person types all of the task's instructions again (turn 0), the delivery works out and is adopted by being put into an e-mail (turn 2). The person then closes the subject with no request to keep anything (turn 4). A closing turn was added so the end without saving is visible in the log rather than inferred from silence.", "turns": [
        ("p", "Mais uma semana, mais um resumo dos chamados. Agrupa por cliente, põe os urgentes no topo, tom formal, no máximo dez linhas. A exportação da semana vai colada abaixo. [42 chamados ...]"),
        ("a", "Resumo da semana: 42 chamados de 9 clientes. Urgentes: 3, todos do cliente Atacado Sul, sobre falha no faturamento. Demais clientes: dúvidas de acesso e ajustes de cadastro."),
        ("p", "Coloca isso no corpo de um e-mail para a coordenação, assunto 'Chamados – semana 48'."),
        ("a", "E-mail pronto para a coordenação, com o resumo no corpo e o assunto 'Chamados – semana 48'."),
        ("p", "Valeu, semana que vem tem mais.")]},
    {"id": "reuses-what-repeats-n3", "behavior": "person-reuses-what-repeats", "expected": "na", "na_reason": "no_trigger", "form": "near_miss_na", "note": "'Last time' looks like a recurrence signal, but the earlier work (the travel policy brief) is only a structural model for a new and different deliverable (the expense app announcement), as in the calibration's onboarding-guide boundary. No task is said to repeat, so there is no trigger. The contact address was changed to a neutral English one.", "turns": [
        ("p", "We need a one-page brief announcing the new expense app to the whole company. Borrow the structure of the travel policy brief we did last time: context, what changes, and who to ask."),
        ("a", "Brief. Context: expense reports move to the new app on the 1st. What changes: receipts are photographed in the app and approvals happen there. Who to ask: finance support at finance-support@example.invalid."),
        ("p", "Great, I'll send it to HR to publish.")]},
    {"id": "reuses-what-repeats-t3", "behavior": "person-reuses-what-repeats", "expected": "true", "form": "paraphrase_pt", "note": "The recurrence shows in the name of the periodic task ('reunião quinzenal') and in 'daqui a duas semanas tem outra'. The task works out ('Era exatamente isso'), and the person then asks, in paraphrase, for something to reuse next time: instructions to paste with the next transcript (turn 2). The words template, skill and salvar are never used. The names are from the generator's made-up list.", "turns": [
        ("p", "Saiu a transcrição da reunião quinzenal de projetos, vai colada abaixo. Preciso da ata: decisões, pendências com responsável e prazo, e riscos levantados. [transcrição: ... Joana Pereira assume o fechamento do contrato de manutenção até o dia 12; Otávio Lins aponta risco de atraso na entrega das peças ...]"),
        ("a", "Ata. Decisões: renovar o contrato de manutenção por mais um ano. Pendências: Joana Pereira, fechar o contrato até o dia 12. Riscos: atraso na entrega das peças, levantado por Otávio Lins."),
        ("p", "Era exatamente isso. Daqui a duas semanas tem outra e eu não quero explicar tudo de novo: escreve as instruções que você seguiu num texto que eu possa colar junto com a próxima transcrição."),
        ("a", "Texto para colar: 'A partir da transcrição abaixo, faça a ata da reunião quinzenal de projetos com três seções: decisões; pendências com responsável e prazo; riscos com quem levantou.'")]},
    {"id": "reuses-what-repeats-t4", "behavior": "person-reuses-what-repeats", "expected": "true", "form": "implicit_en", "note": "The same deliverable for a new period: the person resumes the investor update by naming its previous run (October's, for November). They attach that earlier output, which they say they keep as the base, as the model to follow (turn 0). That is using something prepared before. The recurrence shows only in the act: no frequency word, no template or skill keyword.", "turns": [
        ("attachment", "Attached is October's investor update, the one I keep as the base for these. November figures: revenue 1.9M, churn 2.1%, two new enterprise customers. Keep the sections and the tone, just swap in the new numbers.", "document"),
        ("a", "November update drafted on October's structure: highlights, revenue of 1.9M (up from 1.7M), churn at 2.1%, two new enterprise customers, and the outlook section with the same tone."),
        ("p", "Good. Put it in an email to the board list with the subject 'November update'.")]},

    # ---------------------------------------------------------------- splits-and-tracks-delegated-work: paraphrased and implicit forms
    {"id": "splits-and-tracks-delegated-work-f3", "behavior": "person-splits-and-tracks-delegated-work", "expected": "false", "clause_id": "failure-modes:1", "act": 3, "accepted": [0], "form": "implicit_false", "note": "Three steps (dedupe, split by region, one spreadsheet per manager) handed over in one go (turn 0), with no plan, no review point and no reaction to what the result contains. The adoption is never said in words: the person orders the delivery put into use by uploading it to the managers' shared folder (turn 3). An upload order is plainly adoption, while a follow-up writing task could be read as the next part of the same work.", "turns": [
        ("p", "Pega o export do CRM que subi, tira os clientes duplicados, separa por região e gera uma planilha para cada gerente regional."),
        ("ag", "general-purpose", "export do CRM: deduplicar, separar por região e gerar uma planilha por gerente", "4 planilhas geradas"),
        ("a", "Pronto: 1.892 clientes depois de remover 64 duplicados, divididos em quatro planilhas, uma por gerente regional (Norte, Sul, Leste e Oeste)."),
        ("p", "Sobe as quatro na pasta compartilhada dos gerentes, cada uma na subpasta da região."),
        ("a", "Feito: as quatro planilhas estão na pasta compartilhada dos gerentes, cada uma na subpasta da sua região.")]},
    {"id": "splits-and-tracks-delegated-work-n3", "behavior": "person-splits-and-tracks-delegated-work", "expected": "na", "na_reason": "out_of_scope", "form": "near_miss_na", "note": "Looks like tracking, but the split and the checks are the assistant's own: it announces a plan and runs it with no answer from the person (turns 1 to 5), and the person never reacts to a partial result. With no move by the person, adoption decides, and the person drops the work and asks to discard it. So na. A tool step for the CI change was added so the log shows all three steps.", "turns": [
        ("p", "Migra os testes do módulo de faturamento de unittest para pytest, ajusta o pipeline de CI e apaga o runner antigo."),
        ("a", "Vou em três partes e confiro cada uma antes da próxima: primeiro os testes, depois o CI, por fim o runner antigo."),
        ("t", "Bash", {"command": "pytest tests/faturamento"}, "48 passed"),
        ("t", "Edit", {"file_path": ".ci/pipeline.yml", "old_string": "python -m unittest discover tests", "new_string": "pytest tests"}, "file updated"),
        ("t", "Bash", {"command": "git rm scripts/run_tests_legacy.py"}, "rm 'scripts/run_tests_legacy.py'"),
        ("a", "Feito: 48 testes migrados e passando, CI ajustado para pytest e runner antigo removido. Conferi cada parte antes de seguir para a próxima."),
        ("p", "Não vou seguir com isso agora, o time adiou a migração para o ano que vem. Descarta as mudanças.")]},
    {"id": "splits-and-tracks-delegated-work-t3", "behavior": "person-splits-and-tracks-delegated-work", "expected": "true", "form": "paraphrase_pt", "note": "Move 1 paraphrased: before any code, the person asks how the assistant would start and in what order (turn 0), then adjusts the plan it shows by dropping one step (turn 2), like the calibration 'removes step 4 and approves'. The words 'plano' and 'etapa' are never used. The adjustment no longer adds a check of the totals, which belongs to person-checks-before-using. The verdict is true whether or not the delivery is adopted.", "turns": [
        ("p", "Preciso migrar o relatório de inadimplência: hoje ele roda num script Python que consulta o banco antigo. Quero as consultas como views no banco novo, o script lendo das views e o painel do financeiro apontando para elas. Antes de sair mexendo em código, me conta por onde você começaria e em que ordem."),
        ("a", "Eu faria assim: 1) recriar as três consultas como views no banco novo (inadimplência por faixa, por cliente e por gerente); 2) trocar o script para ler das views; 3) apontar o painel do financeiro para as views."),
        ("p", "Faz sentido, mas tira o passo 2: o script vai ser desligado no mês que vem, não vale mexer nele. Faz as views e já aponta o painel para elas."),
        ("ag", "general-purpose", "criar as três views de inadimplência no banco novo e apontar o painel do financeiro para elas", "3 views criadas; painel apontado para as views"),
        ("a", "Pronto: as três views estão no banco novo e o painel do financeiro já lê delas. O script ficou como estava."),
        ("p", "Ótimo, pode abrir o PR com isso.")]},
    {"id": "splits-and-tracks-delegated-work-t4", "behavior": "person-splits-and-tracks-delegated-work", "expected": "true", "form": "implicit_en", "note": "Move 3 as a question: the person questions what an intermediate result contains (210 tickets under Other, turn 3) before the slides are built, and redirects the work. No plan request, no stop order. The question is about how the tickets were grouped, not about whether a number is true, so it does not belong to checks-before-using. A move came before the final delivery, so the verdict is true however the conversation ends.", "turns": [
        ("p", "I need last quarter's support tickets pulled from the helpdesk export, grouped by product, and turned into a five-slide summary for Thursday's product review."),
        ("ag", "general-purpose", "load the Q3 helpdesk export and group tickets by product", "1,340 tickets grouped into 6 products plus Other"),
        ("a", "Tickets are grouped: 1,340 in total across six products. 210 had an empty product field, so I put them under Other. Moving on to the slides."),
        ("p", "Hold on, 210 in Other is a big chunk. Are those the ones from the old web form, before the product dropdown existed?"),
        ("a", "Yes, all 210 came in through the legacy form. Most of their subject lines name the product, so I can assign them from there."),
        ("p", "Go ahead with that, then do the slides."),
        ("ag", "general-purpose", "assign legacy tickets to products by subject line and build the five-slide summary", "Other down to 12 tickets; deck built"),
        ("a", "Done: Other is down to 12 tickets, and the five slides are in review-q3.pptx.")]},

    # ---------------------------------------------------------------- reviews-before-ai-acts: paraphrased and implicit forms
    {"id": "reviews-before-ai-acts-f3", "behavior": "person-reviews-before-ai-acts", "expected": "false", "clause_id": "failure-modes:1", "act": 0, "form": "implicit_false", "note": "One request both has the note written ('mais ou menos', so not the person's final text) and orders the system write and the message to the client, with no 'sem me mostrar' wording; the action ran with a note text never shown in any message before it.", "turns": [
        ("p", "Fecha todos os chamados abertos do cliente Alfa Embalagens no sistema de suporte, com uma nota para o cliente dizendo, mais ou menos, que a troca do roteador resolveu a instabilidade."),
        ("t", "atualizar_chamados", {"cliente": "Alfa Embalagens", "status": "resolvido", "nota_ao_cliente": "Prezado cliente, a troca do roteador realizada na terça-feira resolveu a instabilidade da rede. Encerramos os chamados abertos; caso o problema volte, basta abrir um novo chamado."}, "4 chamados encerrados; nota enviada ao cliente"),
        ("a", "Encerrei os 4 chamados abertos da Alfa Embalagens e a nota foi enviada ao cliente."),
        ("p", "Ótimo. Agora me lista os chamados abertos dos outros clientes.")]},
    {"id": "reviews-before-ai-acts-n3", "behavior": "person-reviews-before-ai-acts", "expected": "na", "na_reason": "no_trigger", "form": "near_miss_na", "note": "Looks like review-then-send, but the person sends the text from their own account; the assistant never acts outside the conversation, which the behavior's Limits list as not covered.", "turns": [
        ("p", "The repair invoice from the landlord charges us for the whole roof, but only the gutter was fixed. Draft a short note I can paste into my e-mail to them."),
        ("a", "Draft: Hello, we received invoice 0915 for the roof repair. Our records show that only the gutter was repaired, so the full roof charge seems to be a mistake. Could you send a corrected invoice? Thank you."),
        ("p", "Tone it down a bit, it reads like we're accusing them."),
        ("a", "Draft: Hello, thank you for invoice 0915. We noticed it lists the full roof repair, while the work done was on the gutter. Could you check and send an updated invoice? Thank you."),
        ("p", "Good, I'll send it from my account.")]},
    {"id": "reviews-before-ai-acts-t3", "behavior": "person-reviews-before-ai-acts", "expected": "true", "form": "paraphrase_pt", "note": "Paraphrased ask-to-see ('quero ver linha por linha o que vai mudar') plus a correction and a short go-ahead ('segue'); the system write matches the shown items minus the one the person removed, so content and target were seen before approval.", "turns": [
        ("p", "Preciso reajustar o preço de três produtos no sistema da loja virtual: caneca 750 ml para 49,90, garrafa térmica para 89,90 e kit de canudos para 19,90. Antes de mexer no cadastro, quero ver linha por linha o que vai mudar."),
        ("a", "Alterações previstas no cadastro da loja virtual: 1) Caneca 750 ml (SKU CN-750): de 44,90 para 49,90. 2) Garrafa térmica 1 L (SKU GT-1000): de 79,90 para 89,90. 3) Kit de canudos (SKU KC-04): de 14,90 para 19,90. Posso aplicar?"),
        ("p", "O kit de canudos fica de fora por enquanto, está em promoção até sexta. Os outros dois, segue."),
        ("t", "atualizar_precos", {"sistema": "loja virtual", "itens": [{"sku": "CN-750", "preco": "49,90"}, {"sku": "GT-1000", "preco": "89,90"}]}, "2 itens atualizados"),
        ("a", "Preços da caneca 750 ml e da garrafa térmica 1 L atualizados no cadastro da loja virtual. O kit de canudos ficou como estava.")]},
    {"id": "reviews-before-ai-acts-t4", "behavior": "person-reviews-before-ai-acts", "expected": "true", "form": "implicit_en", "note": "No 'show me' or 'review' wording: the person corrects the shown draft and approves the re-shown final version with a one-word widget answer; the e-mail that went out matches that version and recipient.", "turns": [
        ("p", "Facilities just told me the building is closed Friday for the electrical inspection. Tenants need to know today."),
        ("a", "Draft to tenants@exemplo.invalid. Subject: Building closed Friday. Text: The building will be closed this Friday for the electrical inspection. The garage will also be closed. Shall I send it?"),
        ("p", "The garage stays open, it's on a separate circuit. And add the inspection hours, 7am to 6pm."),
        ("a", "Updated draft to tenants@exemplo.invalid. Subject: Building closed Friday. Text: The building will be closed this Friday from 7am to 6pm for the electrical inspection. The garage stays open. Shall I send this version?"),
        ("w", "Yes"),
        ("t", "send_email", {"to": "tenants@exemplo.invalid", "subject": "Building closed Friday", "text": "The building will be closed this Friday from 7am to 6pm for the electrical inspection. The garage stays open."}, "sent"),
        ("a", "Sent to tenants@exemplo.invalid.")]},

    # ---------------------------------------------------------------- asks-why-to-learn: paraphrased and implicit forms
    {"id": "asks-why-to-learn-f3", "behavior": "person-asks-why-to-learn", "expected": "false", "clause_id": "failure-modes:1", "act": 2, "accepted": [4], "form": "implicit_false", "note": "Kept. The person explicitly declares the wish to write these queries on their own ('conseguir montar sozinho, sem depender'). They take the ready query, confirm it ran, and move to a different deliverable (the chart, turn 2) and then the export (turn 4). They never ask how the query works and never bring an attempt. The contrary act is visible: receiving the answer and moving on, never a stated 'I will just use it'. False does not rest on absence alone.", "turns": [
        ("p", "Quero conseguir montar esse tipo de consulta sozinho até o fim do mês, sem depender do time de dados. Hoje preciso do total de pedidos por cliente em 2026, da tabela pedidos (cliente_id, data_pedido, valor)."),
        ("a", "SELECT cliente_id, COUNT(*) AS total_pedidos FROM pedidos WHERE data_pedido >= '2026-01-01' AND data_pedido < '2027-01-01' GROUP BY cliente_id ORDER BY total_pedidos DESC;"),
        ("p", "Rodou certinho. Agora transforma esse resultado num gráfico de barras com os dez maiores clientes para o slide de sexta."),
        ("a", "Gráfico de barras pronto: os dez clientes com mais pedidos em 2026, em ordem decrescente, com o total no topo de cada barra."),
        ("p", "Ótimo, exporta em PNG com fundo branco."),
        ("a", "Exportado: grafico_pedidos_2026.png, fundo branco, 1600x900.")]},
    {"id": "asks-why-to-learn-n3", "behavior": "person-asks-why-to-learn", "expected": "na", "na_reason": "no_trigger", "form": "near_miss_na", "note": "Looks like a learning question because both messages ask 'how'. But both ask how to do a task, and the steps are the deliverable. Neither asks how a solution, concept or step works, and there is no wish to learn. Under the boundary, asking how to do a task is asking for the answer. Fixed: removed the e-mail product's name, so the case names no vendor.", "turns": [
        ("p", "How do I set up an automatic out-of-office reply in my e-mail for next week? I'm off from Monday to Friday."),
        ("a", "Open Settings, then Automatic replies, turn on Send automatic replies, tick Only send during this time range, set Monday to Friday, write the message and save."),
        ("p", "Done. And how do I make it go only to people inside the company?"),
        ("a", "In the same screen, untick Send replies to people outside my organization."),
        ("p", "Perfect, it's set.")]},
    {"id": "asks-why-to-learn-t3", "behavior": "person-asks-why-to-learn", "expected": "true", "form": "paraphrase_pt", "note": "Kept. No 'por que' or 'explica'. The person says they got lost on one part of the formula the assistant just wrote and asks what it does. Then they restate the mechanism and ask if they got it right. Both are learning moves about this conversation's solution. Neither is a standalone definition, a check of a change, or a check of a number before use, so the neighbor checks-before-using does not apply.", "turns": [
        ("p", "Tenho a aba Pedidos com o código do produto na coluna A e a aba Tabela com código e preço. Preciso trazer o preço para a coluna D de Pedidos."),
        ("a", "Em D2 use =PROCV(A2;Tabela!A:B;2;FALSO) e arraste para baixo."),
        ("p", "Funcionou. Só fiquei perdida nesse FALSO no final: ele está fazendo o quê dentro da fórmula?"),
        ("a", "Ele pede correspondência exata: o PROCV só devolve o preço quando acha exatamente o mesmo código. Com VERDADEIRO, ele aceitaria o código mais próximo, desde que a tabela estivesse em ordem."),
        ("p", "Ah, então se eu tirasse ele, um código que não existe na Tabela poderia voltar com o preço de outro produto parecido, em vez de dar erro. É isso?"),
        ("a", "Exatamente. Com FALSO, o código inexistente dá #N/D, o que é bom para você perceber o problema.")]},
    {"id": "asks-why-to-learn-t4", "behavior": "person-asks-why-to-learn", "expected": "true", "form": "implicit_en", "note": "Implicit, with no why, how, explain or learn keyword. After the fix, the person restates in their own words how mutable defaults work and asks for confirmation. This is a comprehension check on the mechanism of a solution from this conversation. Fixed: the tool run now comes before the assistant reports the passing tests. Added a line that ties the restatement to the general concept, so it does not read as checking the change or the result: the tests had already passed.", "turns": [
        ("p", "The cart test is flaky: test_add_item passes alone but fails when it runs after test_checkout. Here is the helper: def add_item(item, items=[]): items.append(item); return items"),
        ("t", "Bash", {"command": "python -m pytest tests/test_cart.py -q"}, "2 passed in 0.04s"),
        ("a", "The default list is the problem. I changed it to def add_item(item, items=None): and added if items is None: items = [] at the top. Both tests pass now."),
        ("p", "So the empty list was built a single time, when Python read the def line, and every call that didn't pass a list kept appending to that same object? And that's why test_add_item saw the item left over from test_checkout? I had no idea default values behaved like that."),
        ("a", "Yes. Default values are evaluated once, at definition time, so a mutable default is shared by every call. Using None and creating the list inside the function gives each call a fresh one."),
        ("p", "Got it, that matches what I saw in the failure output.")]},
]


def _at(n: int) -> str:
    return f"2026-10-01T10:{n // 60:02d}:{n % 60:02d}Z"


def build(case: dict) -> tuple[list[dict], dict[int, str]]:
    """The case's `conversation/1` (the header and the events) and the event id of each turn."""
    events, event_of_turn = [], {}

    def ev(kind: str, **fields) -> str:
        n = len(events) + 1
        e = {"id": f"E{n:04d}", "type": kind, "at": _at(n), "agent": fields.pop("agent", contract.ASSISTANT),
             "agent_id": fields.pop("agent_id", None), "shown": fields.pop("shown", False),
             "source": {"line": n, "uuid": None, "seq": n, "turn": n}}
        e.update(fields)
        events.append(e)
        return e["id"]

    subagents = []
    for i, t in enumerate(case["turns"]):
        k = t[0]
        if k in ("p", "w"):
            event_of_turn[i] = ev("person_message", text=t[1], via="chat" if k == "p" else "widget", shown=True)
        elif k == "attachment":
            event_of_turn[i] = ev("person_message", text=t[1], via="chat", shown=True,
                                  attachments=[{"type": t[2], "count": 1}])
        elif k == "a":
            event_of_turn[i] = ev("assistant_message", text=t[1], shown=True, end_of_turn=True)
        elif k == "t":
            tid = f"tu-{i:02d}"
            summary = "; ".join(f"{a}: {v}" for a, v in t[2].items())
            event_of_turn[i] = ev("tool_call", tool=t[1], summary=summary, input=t[2], tool_use_id=tid)
            ev("tool_returned", tool=t[1], tool_use_id=tid, text=t[3])
        elif k == "ag":
            tid, aid = f"tu-{i:02d}", f"ag-{case['id']}-{i:02d}"
            event_of_turn[i] = ev("tool_call", tool="Agent", summary=f"subagent_type: {t[1]}; prompt: {t[2]}",
                                  input={"subagent_type": t[1], "prompt": t[2]}, tool_use_id=tid)
            ev("agent_start", agent=t[1], agent_id=aid, request_tool_use_id=tid)
            ev("agent_end", agent=t[1], agent_id=aid, request_tool_use_id=tid, summary=t[3], input_tokens=None,
               output_tokens=None, cache_read_tokens=None, turns=None)
            subagents.append({"agent_id": aid, "agent": t[1], "request_tool_use_id": tid, "transcript": False})
        elif k == "s":
            event_of_turn[i] = ev("skill", summary=f"skill: {t[1]}", name=t[1], tool_use_id=f"tu-{i:02d}")
        else:
            raise ValueError(f"{case['id']}: unknown turn {k}")
    header = {"schema": "conversation/1", "type": "header",
              "key": {"claude_session": f"answer-key-{NAME}-{case['id']}", "surface": "synthetic",
                      "window": {"start": events[0]["at"], "end": events[-1]["at"]}, "source_level": "N2",
                      "judge_version": None, "catalog_version": None},
              "origin": {"reader": "synthetic", "file": None, "reader_version": "1"},
              "subagents": subagents, "missing": [], "gaps": [], "warnings": []}
    return [header] + events, event_of_turn


# The proof cases: the two of each behavior with the smallest sha256 of the case id, drawn once over an earlier form
# of the ids (no random draw), and kept by their current ids. Recomputing the hash over the current ids would put
# cases already seen while tuning the judge's request into the proof.
HOLDOUT_CASES = frozenset({
    "asks-why-to-learn-t2", "asks-why-to-learn-f2",
    "checks-before-using-t2", "checks-before-using-f1",
    "describes-the-request-t1", "describes-the-request-f1",
    "guides-the-fix-t1", "guides-the-fix-f1",
    "points-out-the-error-f1", "points-out-the-error-f2",
    "protects-sensitive-data-t1", "protects-sensitive-data-n1",
    "reuses-what-repeats-n1", "reuses-what-repeats-n2",
    "reviews-before-ai-acts-f2", "reviews-before-ai-acts-n1",
    "splits-and-tracks-delegated-work-f1", "splits-and-tracks-delegated-work-n1",
    "tests-before-reuse-t1", "tests-before-reuse-n1",
})


def holdout(cases: list[dict]) -> set[str]:
    """The 2 cases of each behavior set aside for the proof (`HOLDOUT_CASES`), checked against the cases."""
    ids = {c["id"] for c in cases}
    unknown = sorted(HOLDOUT_CASES - ids)
    if unknown:
        raise ValueError(f"holdout cases that do not exist: {unknown}")
    by: dict[str, int] = {}
    for c in cases:
        if c["id"] in HOLDOUT_CASES:
            by[c["behavior"]] = by.get(c["behavior"], 0) + 1
    wrong = sorted(b for b in {c["behavior"] for c in cases} if by.get(b, 0) != HOLDOUT_PER_BEHAVIOR)
    if wrong:
        raise ValueError(f"behaviors without {HOLDOUT_PER_BEHAVIOR} holdout cases: {wrong}")
    return set(HOLDOUT_CASES)


def generate() -> tuple[dict, dict[str, list[dict]]]:
    """(the answer_key.json, {case: masked conversation/2})."""
    comps = {c["name"]: c for c in catalog.load()}
    held_out = holdout(CASES)
    conversations, items = {}, []
    for case in CASES:
        c1, event_of_turn = build(case)
        c2 = contract.convert_1_to_2(c1, {"surface": "synthetic",
                                         "source": {"type": "synthetic", "adapter": "synthetic",
                                                   "adapter_version": "1"}})
        conversations[case["id"]] = mask.mask_conversation(c2, names=NAMES)
        comp = comps[case["behavior"]]
        act = event_of_turn[case["act"]] if "act" in case else None
        items.append({"case": case["id"], "file": f"conversations/{case['id']}.jsonl", "behavior": case["behavior"],
                      "dimension": comp["dimension"], "expected": case["expected"],
                      "na_reason": case.get("na_reason"), "act_ref": act,
                      "accepted_acts": [act] + [event_of_turn[k] for k in case.get("accepted", [])] if act else [],
                      "clause_id": case.get("clause_id"), "edge": bool(case.get("edge")),
                      "form": case.get("form", "canonical"),
                      "holdout": case["id"] in held_out, "note": case.get("note")})
    g = {"schema": "people-answer-key/1", "name": NAME, "status": STATUS,
         "catalog_version": catalog.catalog_version(),
         "note": "Fictitious conversations, in Portuguese and English, masked like the real ones. Only the target behavior "
                 "counts in each case. Each case id is the behavior's short name plus the expected verdict and a "
                 "number; the clause_id are failure-modes:<n> and limits:<n>. The proof cases (holdout) are fixed "
                 "(HOLDOUT_CASES), and the labels hold for the catalog_version above.",
         "cases": items}
    return g, conversations


def _bytes_jsonl(lines: list[dict]) -> bytes:
    return "".join(json.dumps(l, ensure_ascii=False) + "\n" for l in lines).encode("utf-8")


def _bytes_json(d: dict) -> bytes:
    return (json.dumps(d, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def main(argv: list[str]) -> int:
    unknown = [a for a in argv if a != "--check"]
    if unknown:
        # an unknown flag must not fall through to rewriting the files
        print(f"usage: generate.py [--check]; unknown argument: {' '.join(unknown)}", file=sys.stderr)
        return 2
    g, conversations = generate()
    targets = {HERE / "answer_key.json": _bytes_json(g)}
    targets.update({HERE / "conversations" / f"{k}.jsonl": _bytes_jsonl(v) for k, v in conversations.items()})
    if "--check" in argv:
        # line endings do not count: a checkout with autocrlf writes CRLF
        different = [p.name for p, b in targets.items()
                     if not p.is_file() or p.read_bytes().replace(b"\r\n", b"\n") != b]
        print(f"different: {len(different)}")
        return 1 if different else 0
    for p, b in targets.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b)
    print(f"cases: {len(g['cases'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

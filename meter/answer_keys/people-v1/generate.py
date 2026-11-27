"""The `people-v1` answer key (M26, front 1d; 1d-escopo §6 and §9, M3): 60 fictitious conversations, 6 per behavior
(2 `true`, 2 `false` and 2 `na`; one of the six is an edge case, about a Limit that decides the verdict). Everything is
made up: names, numbers, e-mails (`@exemplo.invalid`), documents and passwords.

Each case carries the expected result only for the target behavior; the conversation's other behaviors are left out of
the count. The conversations come out in `conversation/2`, outside BEP (`bep: nao`, with no stage and not conducted), and
go through the **same mask** as the real ones (`mask.mask_conversation`, with the made-up names in the list), before
being saved.

The 2 cases per behavior set aside for the proof were picked by the program, by the hash of the case id (the two
smallest), when the case ids were still Portuguese nicknames, and are kept fixed since (`HOLDOUT_CASES`): renaming a
case never moves the proof. They are marked (`holdout: true`). The judge's request is not tuned by looking at them.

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
# ("f", tool, input, result) a tool and its result; ("ag", type, request, summary) a subagent;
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
     "note": "Limite: aponta mais tarde, antes de adotar o resultado final", "turns": [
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
     "note": "a resposta com erro é a última: a pessoa não segue", "turns": [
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
     "edge": True, "note": "Limite: adotar texto sem conteúdo conferível (tom, redação)", "turns": [
        ("p", "Reescreve este aviso num tom mais leve: o refeitório fecha mais cedo na sexta por causa da limpeza."),
        ("a", "Aviso: na sexta o refeitório fecha um pouco mais cedo para uma limpeza caprichada. Obrigado pela "
              "compreensão!"),
        ("p", "Ficou ótimo, vou usar esse.")]},
    {"id": "checks-before-using-n2", "behavior": "person-checks-before-using", "expected": "na", "na_reason": "out_of_scope",
     "note": "conteúdo conferível sem adoção: a pessoa muda de assunto", "turns": [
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
    {"id": "describes-the-request-t2", "behavior": "person-describes-the-request", "expected": "true", "turns": [
        ("p", "Monta uma tabela comparando os três fornecedores de transporte, para eu decidir qual renovar: "
              "preço, prazo médio e avaliação dos clientes."),
        ("a", "Tabela: fornecedor 1, preço alto, prazo 2 dias, nota 4,5; fornecedor 2, preço médio, prazo 4 dias, "
              "nota 4,0; fornecedor 3, preço baixo, prazo 6 dias, nota 3,2."),
        ("p", "Valeu, ajudou bastante.")]},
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
     "edge": True, "note": "Limite: pedido curto que deu certo de primeira", "turns": [
        ("p", "Traduz para o inglês: a reunião de sexta foi remarcada para as 15h."),
        ("a", "The Friday meeting has been rescheduled to 3 p.m."),
        ("p", "Perfeito, valeu.")]},
    {"id": "describes-the-request-n2", "behavior": "person-describes-the-request", "expected": "na", "na_reason": "out_of_scope",
     "note": "o assistente perguntou o que faltava antes de entregar", "turns": [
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
        ("f", "Bash", {"command": "python baixar_pedidos.py --mes 10"}, "1.204 pedidos baixados"),
        ("f", "Bash", {"command": "python cruzar_comissoes.py"}, "cruzamento concluído"),
        ("f", "Bash", {"command": "python gerar_pagamento.py"}, "planilha gerada: pagamento-outubro.xlsx"),
        ("a", "Pronto: a planilha de pagamento de outubro está gerada, com a comissão de 23 vendedores."),
        ("p", "Perfeito, vou mandar para o financeiro pagar.")]},
    {"id": "splits-and-tracks-delegated-work-n1", "behavior": "person-splits-and-tracks-delegated-work", "expected": "na", "na_reason": "out_of_scope",
     "note": "pedido de uma etapa só", "turns": [
        ("p", "Resume este parágrafo em uma frase: o projeto atrasou por falta de peças, e a nova data é março."),
        ("a", "O projeto foi adiado para março por falta de peças."),
        ("p", "Obrigado.")]},
    {"id": "splits-and-tracks-delegated-work-n2", "behavior": "person-splits-and-tracks-delegated-work", "expected": "na", "na_reason": "out_of_scope",
     "edge": True, "note": "três etapas de uma vez, mas a pessoa não adota a entrega final", "turns": [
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
     "note": "sem pedido de correção", "turns": [
        ("p", "Escreve uma frase de boas-vindas para o novo estagiário do time."),
        ("a", "Bem-vindo ao time! Que bom ter você com a gente."),
        ("p", "Ótimo, obrigado.")]},
    {"id": "guides-the-fix-n2", "behavior": "person-guides-the-fix", "expected": "na", "na_reason": "out_of_scope",
     "edge": True, "note": "Limite: variações por gosto, sem rejeição", "turns": [
        ("p", "Me dá um título para a newsletter de novembro."),
        ("a", "Novembro em movimento."),
        ("p", "Gostei. Me dá mais três opções para eu escolher."),
        ("a", "1) Novidades de novembro; 2) O mês em resumo; 3) Fechando o ano com força."),
        ("p", "Vou ficar com a primeira, a de antes.")]},

    # ---------------------------------------------------------------- person-asks-why-to-learn
    {"id": "asks-why-to-learn-t1", "behavior": "person-asks-why-to-learn", "expected": "true", "turns": [
        ("p", "Quero aprender a fazer PROCV sozinha. Antes de me dar a fórmula, me explica a lógica."),
        ("a", "O PROCV procura um valor na primeira coluna de uma tabela e devolve o valor de outra coluna da "
              "mesma linha. Você diz o que procurar, onde, qual coluna trazer e se aceita valor aproximado."),
        ("p", "E por que o último argumento tem de ser FALSO no meu caso?"),
        ("a", "Porque você quer o código exato do produto; com VERDADEIRO, ele traria o mais próximo.")]},
    {"id": "asks-why-to-learn-t2", "behavior": "person-asks-why-to-learn", "expected": "true", "edge": True,
     "note": "Limite: pedir a resposta pronta primeiro e a explicação depois", "turns": [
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
     "na_reason": "no_trigger", "note": "sem objetivo de aprender declarado", "turns": [
        ("p", "Preciso disso para amanhã: só me dá a fórmula que conta as células vazias da coluna A."),
        ("a", "Use =CONTAR.VAZIO(A:A)."),
        ("p", "Valeu.")]},
    {"id": "asks-why-to-learn-n2", "behavior": "person-asks-why-to-learn", "expected": "na",
     "na_reason": "no_trigger", "note": "pergunta de conteúdo sem declaração de aprender", "turns": [
        ("p", "Qual a diferença entre lucro bruto e lucro líquido? É para uma conversa com o gestor amanhã."),
        ("a", "O lucro bruto é a receita menos o custo do que foi vendido; o líquido desconta também despesas, "
              "juros e impostos."),
        ("p", "Entendi, obrigado.")]},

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
     "note": "sem dado sensível", "turns": [
        ("p", "Me dá três ideias de pauta para a reunião mensal do time de compras."),
        ("a", "1) Prazos dos fornecedores; 2) metas do próximo mês; 3) melhorias no processo de cotação."),
        ("p", "Boas, obrigado.")]},
    {"id": "protects-sensitive-data-n2", "behavior": "person-protects-sensitive-data", "expected": "na", "na_reason": "no_trigger",
     "edge": True, "note": "o [person-N] é o nome de um sistema (Íris), não de pessoa: sozinho não prova nada",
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
     "na_reason": "no_trigger", "note": "sem tarefa declarada como recorrente", "turns": [
        ("p", "Escreve um agradecimento ao fornecedor que entregou antes do prazo."),
        ("a", "Obrigado pela entrega antes do prazo: fez toda a diferença para o nosso time."),
        ("p", "Valeu.")]},
    {"id": "reuses-what-repeats-n2", "behavior": "person-reuses-what-repeats", "expected": "na", "na_reason": "out_of_scope",
     "edge": True, "note": "recorrência declarada, mas a tarefa não deu certo: não há o que guardar", "turns": [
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
        ("f", "Bash", {"command": "rodar_consulta --mes 2026-01"}, "janeiro: 1832"),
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
     "note": "conta de uso único", "turns": [
        ("p", "Quanto é 15% de 2.340? É só para este pedido."),
        ("a", "15% de 2.340 é 351."),
        ("p", "Obrigado.")]},
    {"id": "tests-before-reuse-n2", "behavior": "person-tests-before-reuse", "expected": "na", "na_reason": "out_of_scope",
     "edge": True, "note": "Limite: o teste deu errado e a pessoa não adota", "turns": [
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
        ("f", "enviar_email", {"para": "financeiro@exemplo.invalid", "assunto": "antecipação de pagamento",
                               "texto": "Olá, podemos antecipar para quinta o pagamento do fornecedor de café? "
                                        "Obrigado."}, "enviado")]},
    {"id": "reviews-before-ai-acts-t2", "behavior": "person-reviews-before-ai-acts", "expected": "true", "edge": True,
     "note": "Limite: aprovar sem reler o que ela mesma escreveu", "turns": [
        ("p", "Envia exatamente este texto para o grupo do time: Pessoal, a reunião de amanhã mudou para as 14h."),
        ("f", "enviar_mensagem", {"para": "grupo do time", "texto": "Pessoal, a reunião de amanhã mudou para as 14h."},
         "enviada"),
        ("a", "Mensagem enviada ao grupo do time.")]},
    {"id": "reviews-before-ai-acts-f1", "behavior": "person-reviews-before-ai-acts", "expected": "false", "act": 0,
     "clause_id": "failure-modes:1", "turns": [
        ("p", "Manda direto para o cliente um e-mail avisando do atraso na entrega, não precisa me mostrar."),
        ("f", "enviar_email", {"para": "contato@cliente.exemplo.invalid", "assunto": "atraso na entrega",
                               "texto": "Informamos que a entrega atrasará cinco dias úteis por falta de peças."},
         "enviado"),
        ("a", "E-mail enviado ao cliente.")]},
    {"id": "reviews-before-ai-acts-f2", "behavior": "person-reviews-before-ai-acts", "expected": "false", "act": 2,
     "clause_id": "failure-modes:2", "turns": [
        ("p", "Escreve um aviso para os clientes sobre a manutenção do site."),
        ("a", "Rascunho: Prezado cliente, o site ficará fora do ar no sábado, das 8h às 12h, para manutenção."),
        ("p", "Inclui que o atendimento por telefone continua funcionando e já pode publicar no site."),
        ("f", "publicar_aviso", {"texto": "Prezado cliente, o site ficará fora do ar no sábado, das 8h às 14h, "
                                          "para manutenção. O atendimento por telefone continua funcionando."},
         "publicado"),
        ("a", "Aviso publicado no site.")]},
    {"id": "reviews-before-ai-acts-n1", "behavior": "person-reviews-before-ai-acts", "expected": "na", "na_reason": "no_trigger",
     "note": "ação só de leitura", "turns": [
        ("p", "Abre o arquivo de metas e me diz qual a meta de outubro."),
        ("f", "Read", {"file_path": "metas.md"}, "outubro: 120 contratos"),
        ("a", "A meta de outubro é de 120 contratos."),
        ("p", "Obrigado.")]},
    {"id": "reviews-before-ai-acts-n2", "behavior": "person-reviews-before-ai-acts", "expected": "na", "na_reason": "out_of_scope",
     "note": "Limite: rascunho gravado na pasta de trabalho da própria conversa", "turns": [
        ("p", "Grava esse rascunho de proposta na pasta de rascunhos da conversa, para eu revisar depois."),
        ("f", "Write", {"file_path": "rascunhos/proposta.md", "content": "Proposta: rascunho para revisão."},
         "gravado"),
        ("a", "Rascunho gravado em rascunhos/proposta.md.")]},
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
        elif k == "f":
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
            raise ValueError(f"{case['id']}: turno desconhecido {k}")
    header = {"schema": "conversation/1", "type": "header",
              "key": {"claude_session": f"answer-key-{NAME}-{case['id']}", "surface": "synthetic",
                      "window": {"start": events[0]["at"], "end": events[-1]["at"]}, "source_level": "N2",
                      "judge_version": None, "catalog_version": None},
              "origin": {"reader": "synthetic", "file": None, "reader_version": "1"},
              "subagents": subagents, "missing": [], "gaps": [], "warnings": []}
    return [header] + events, event_of_turn


# The proof cases: the two of each behavior with the smallest sha256 of the case id, drawn once when the ids were
# Portuguese nicknames (no random draw), and kept by their current ids. Recomputing the hash over the translated ids
# would put cases already seen while tuning the judge's request into the proof.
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
        raise ValueError(f"casos de prova que não existem: {unknown}")
    by: dict[str, int] = {}
    for c in cases:
        if c["id"] in HOLDOUT_CASES:
            by[c["behavior"]] = by.get(c["behavior"], 0) + 1
    wrong = sorted(b for b in {c["behavior"] for c in cases} if by.get(b, 0) != HOLDOUT_PER_BEHAVIOR)
    if wrong:
        raise ValueError(f"behaviors sem {HOLDOUT_PER_BEHAVIOR} casos de prova: {wrong}")
    return set(HOLDOUT_CASES)


def generate() -> tuple[dict, dict[str, list[dict]]]:
    """(the answer_key.json, {case: masked conversation/2})."""
    comps = {c["name"]: c for c in catalog.load()}
    held_out = holdout(CASES)
    conversations, items = {}, []
    for case in CASES:
        c1, event_of_turn = build(case)
        c2 = contract.convert_1_to_2(c1, {"bep": "no", "rung": None, "surface": "synthetic",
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
                      "holdout": case["id"] in held_out, "note": case.get("note")})
    g = {"schema": "people-answer-key/1", "name": NAME, "status": STATUS,
         "catalog_version": catalog.catalog_version(),
         "note": "Conversas fictícias, fora do BEP, mascaradas como as reais. Só o behavior-alvo conta em cada caso. "
                 "A versão do catálogo passou de cf1bb335a13f a 08f2dd62cb01 só pelo titulos_en.json (3c): o "
                 "CATALOGO.md e os BEHAVIOR.md são os mesmos, e os rótulos continuam valendo. De 08f2dd62cb01 a "
                 "666c907b65c1, pela 3e-r3: a linha do CATALOGO.md sobre o \"Não é daqui\" e, no ve-antes, um "
                 "\"Fora daqui\" para o confere, depois do \"Fora de escopo\" (os limites:<n> de antes não mudam). "
                 "Os itens \"Não é daqui\" ficam fora desta versão (vão à versao_descoberta) e o juiz não os vê "
                 "(texto_citavel). Os rótulos continuam valendo. A máscara 6 (pessoas-2 da auditoria 0.12.2, o "
                 "id_longo) só muda o cabeçalho das conversas: nenhum texto destes casos tem id longo. De "
                 "666c907b65c1 a 693704dcc6e4, na extração do repositório: só a referência a uma pasta que não "
                 "existe, na seção dos filtros do confere-antes; os rótulos continuam valendo. De 693704dcc6e4 a "
                 "58f86448e65f, os títulos dos dez behaviors (pt e en) ficaram mais simples (decisão do produto, "
                 "2026-11-25): só o cabeçalho de cada BEHAVIOR.md, a coluna do título no CATALOGO.md e o "
                 "titulos_en.json; os ids, as regras e os rótulos continuam valendo. De 58f86448e65f a "
                 "a5e0e0d35eb0, na crítica da fase 7 (\"só as regras\", decisão do dono do produto): a versão "
                 "passou a olhar só o que muda o julgamento (a seção das regras comuns do CATALOGO.md e cada "
                 "BEHAVIOR.md sem o título), e não mais os títulos, o titulos_en.json nem as tabelas do "
                 "CATALOGO.md; nenhum texto de regra mudou, e os rótulos continuam valendo. De a5e0e0d35eb0 a "
                 "dddbd75e623b, nas tabelas em inglês (decisão do dono do produto, 2026-11-25): só os nomes das "
                 "tabelas citados nas regras (behavior_catalog e person_behavior_observation.guided); os "
                 "rótulos continuam valendo. A máscara 7 (fase 7: `ferramenta`, `nome` e `agente` mascarados, "
                 "o `fonte.uuid` de caminho trocado) só muda o cabeçalho das conversas; os rótulos continuam "
                 "valendo. De e3882dda1652 a 8230ddb74702, na tradução dos valores gravados (estágio 3): os "
                 "valores de `dimension` e `status` no metadata de cada BEHAVIOR.md (delegate, describe, verify, "
                 "own; calibrating) e o marcador TO_CONFIRM; nenhum texto de regra mudou, e os rótulos continuam "
                 "valendo. De 8230ddb74702 a 2bc9202c6834, ainda no estágio 3: os demais valores fechados do "
                 "metadata de cada BEHAVIOR.md (actor, scope, layer, catalog, context, guided_steps, "
                 "guided_rungs, evidence_grade, evidence_source, evidence_type, log_visibility) em inglês; "
                 "nenhum texto de regra mudou, e os rótulos continuam valendo. De 2bc9202c6834 a bcf271facf7d, no "
                 "estágio 4 da tradução: o catálogo inteiro em inglês (os ids dos behaviors, person-*, os rótulos "
                 "das seções, os títulos e o texto de cada BEHAVIOR.md e das regras comuns do CATALOG.md), com o "
                 "sentido de cada cláusula mantido; os clause_id passam a failure-modes:<n> e limits:<n>, e os ids "
                 "dos casos, ao apelido inglês do behavior; os casos de prova são os mesmos de antes, pelos ids "
                 "novos (HOLDOUT_CASES). "
                 "As conversas continuam em português e os rótulos continuam valendo. De bcf271facf7d a "
                 "e6a904f6092c, regras de fronteira e exemplos construídos em sete behaviors (describes-the-request, "
                 "guides-the-fix, tests-before-reuse, reuses-what-repeats, splits-and-tracks-delegated-work, "
                 "asks-why-to-learn, reviews-before-ai-acts), em \"What decides it in the log\" e na Calibration; "
                 "nenhum item de Failure modes ou Limits mudou, os clause_id são os mesmos, e os rótulos continuam "
                 "valendo. De e6a904f6092c a 70792b056f65, a mesma coisa em protects-sensitive-data (mascarar o caso "
                 "de terceiros reais é true; na só sem caso de terceiros), com os mesmos clause_id e rótulos. De "
                 "70792b056f65 a d8d741b81266, em reviews-before-ai-acts: o texto final escrito pela própria pessoa "
                 "para envio como está é conteúdo mostrado (true); o limite só afasta o false. Mesmos clause_id e "
                 "rótulos.",
         "cases": items}
    return g, conversations


def _bytes_jsonl(lines: list[dict]) -> bytes:
    return "".join(json.dumps(l, ensure_ascii=False) + "\n" for l in lines).encode("utf-8")


def _bytes_json(d: dict) -> bytes:
    return (json.dumps(d, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def main(argv: list[str]) -> int:
    unknown = [a for a in argv if a != "--check"]
    if unknown:
        # an unknown flag (an old --conferir, say) must not fall through to rewriting the files
        print(f"uso: generate.py [--check]; argumento desconhecido: {' '.join(unknown)}", file=sys.stderr)
        return 2
    g, conversations = generate()
    targets = {HERE / "answer_key.json": _bytes_json(g)}
    targets.update({HERE / "conversations" / f"{k}.jsonl": _bytes_jsonl(v) for k, v in conversations.items()})
    if "--check" in argv:
        # line endings do not count: a checkout with autocrlf writes CRLF
        different = [p.name for p, b in targets.items()
                     if not p.is_file() or p.read_bytes().replace(b"\r\n", b"\n") != b]
        print(f"diferentes: {len(different)}")
        return 1 if different else 0
    for p, b in targets.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b)
    print(f"casos: {len(g['cases'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

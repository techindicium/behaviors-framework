"""Os primeiros nomes comuns que a máscara (`mascara.py`) aceita como sinal de nome de pessoa (M26, retorno da 7a na
máscara). Só dados: primeiros nomes frequentes em português, espanhol e inglês, sem sobrenome e sem nome de ninguém.

Ficam de fora os primeiros nomes que também são palavra comum escrita com maiúscula numa conversa de trabalho ("Rosa",
"Clara", "Linda", "Vitória", "Glória", "Marco", "Pilar", "Tais", "Luz", "Paz", "Mercedes", "Will", "Mark", "May",
"June", "Grace", "Hope"): com eles, a máscara voltaria a trocar palavra que não é nome. A chave é sem acento e em
minúscula (a `_chave` da máscara).
"""

PRIMEIROS_NOMES = frozenset("""
aaron adam adriana adriano afonso agatha agnaldo alan alana albert alberto alejandro alessandra alessandro alex
alexander alexandra alexandre alexis alfonso alfredo alice alicia aline alvaro amanda amelia amy ana andre andrea
andreia andres andressa andrew angela angelica anita anna anne anthony antonia antonio arthur artur ashley augusto
aurelio barbara beatriz benedito benjamin bernardo betty bianca brandon breno brian bruna bruno caio camila camilo
carina carla carlos carmen carol carolina caroline cassio catarina cecilia celia celso cesar charles charlotte chloe
christopher cicero clarice claudia claudio cleber cristiane cristiano cristina daiane daniel daniela danilo davi
david debora deborah denise dennis diana diego diogo donna dorothy douglas edson eduarda eduardo edward elaine
eliana eliane elias elisa elisabete eliza elizabeth emanuel emerson emilia emily emma enzo eric erica erick esteban
eva evandro evelyn fabiana fabiano fabio fabricio felipe fernanda fernando filipe flavia flavio francisca francisco
frederico gabriel gabriela gabriele gary george geraldo gilberto gilmar giovana giovanna giovanni gisele giulia
gonzalo greg guilherme gustavo hannah harry heitor helen helena heloisa henrique henry hugo igor ingrid irene isaac
isabel isabela isabella isadora ivan ivone jack jacob james jane janet jaqueline jason javier jefferson jeffrey
jennifer jeremy jessica jimena joana joao joaquim john jonas jonathan jorge jose josefa joseph joshua juan julia
juliana juliano julie julio justin karen karina kate katherine kelly kevin kimberly larissa larry laura leandro
leonardo leticia lia liliane lisa livia lorena lorenzo luana lucas lucia luciana luciano lucio luis luisa luiz
luiza manuel manuela marcela marcelo marcia marcio marcos margaret margarida maria mariana marina mario marisa marta
martin martina mary mateus matheus matias matthew mauricio mauro megan melissa michael michele michelle miguel
milena miriam monica murilo nancy natalia natalie nathalia nathan nelson nicholas nicolas nicole oliver olivia
osvaldo otavio pablo paola patricia patrick paul paula paulo pedro peter priscila rachel rafael rafaela ramon raquel
raul rebeca rebecca regina reinaldo renan renata renato ricardo richard robert roberta roberto rocio rodolfo rodrigo
rogerio romulo ronald ronaldo rubens ryan samantha samuel sandra santiago sara sarah scott sebastiao sergio sharon
silvia simone sofia solange sonia sophia stefany stephanie stephen steven susan suzana tadeu tatiana teodora teodoro
teresa thais thiago thomas tiago timothy tyler valentina valeria vanessa vera vicente victor vinicius vitor viviane
wagner walter wellington wesley william ximena yara yasmin
""".split())

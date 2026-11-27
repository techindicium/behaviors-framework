"""The common first names that the mask (`mask.py`) accepts as a signal of a person's name (M26, feedback from
7a on the mask). Data only: frequent first names in Portuguese (the most common in Brazil, completed in round 4 of
7a), Spanish and English (the common English ones completed in mask version 8, for conversations in English),
without surname and without anybody's name.

Left out are the first names that are also common words written capitalized in a work conversation ("Rosa",
"Clara", "Linda", "Vitória", "Glória", "Marco", "Pilar", "Tais", "Luz", "Paz", "Mercedes", "Will", "Mark", "May",
"June", "Grace", "Hope", "Tom", "Nora", "Ella", "Amber", "Oscar", "Austin", "Jasmine", "Chad", "Troy", "Max",
"Bill", "Frank", "Jordan", "Victoria"), and the English ones that are also a word, a product or a technical term at
the start of a sentence in a conversation with an AI ("Gemma", the model; "Travis", the CI; "Roger that"; "Shannon
entropy"; "Mike check"; "Logan", the city; "Mia", "Ted", "Randy", "Simon", "Stanley", "Russell", "Graham", "Gordon",
"Charlie", "Luke", "Heather", "Molly", "Wendy", "Tony"): with them, the mask would go back to replacing words that are
not names. Those still go as a name with another signal (in the middle of the sentence, after "with", after a
greeting). The key is without accents and in lowercase (the mask's `_key`).
"""

FIRST_NAMES = frozenset("""
aaron adam ademir adilson adriana adriano afonso agatha agnaldo ailton alan alana albert alberto alejandro
alessandra alessandro alex alexander alexandra alexandre alexis alfonso alfredo alice alicia aline alvaro amanda
amelia amy ana anderson andre andrea andreia andres andressa andrew angela angelica anita anna anne anthony antonia
antonio aparecida aparecido arthur artur ashley augusto aurelio barbara beatriz benedita benedito benjamin bento
bernardo betty bianca brandon breno brian bruna bruno caio camila camilo carina carla carlos carmen carol carolina
caroline cassio catarina cecilia celia celso cesar charles charlotte chloe christopher cicero clarice claudia
claudio cleber cleide cleiton cleusa clovis cristiane cristiano cristina daiane dalva damiao daniel daniela daniele
danilo dario davi david debora deborah denise dennis diana diego diogo dirce domingos donna dorothy douglas edilson
edivaldo edmilson edna edson eduarda eduardo edward elaine eliana eliane elias eliete elisa elisabete elisangela
eliza elizabeth elton elza emanuel emerson emilia emilio emily emma enzo eric erica erick ernesto esteban esther
eunice eva evaldo evandro evelyn everaldo everton fabiana fabiano fabio fabricio fatima felipe fernanda fernando
filipe flavia flavio francisca francisco frederico gabriel gabriela gabriele gael gary george geraldo gerson
gilberto gilmar gilson giovana giovanna giovanni gisele giulia gonzalo greg guilherme gustavo hannah harry heitor
helen helena helio heloisa henrique henry hugo humberto igor inacio ines ingrid iracema irene isaac isabel isabela
isabella isadora isaias isis ismael ivan ivete ivo ivone jack jacob jaime jair jairo james jane janet jaqueline
jason javier jean jeferson jefferson jeffrey jennifer jeremy jessica jimena joana joao joaquim joel john jonas
jonatas jonathan jorge jose josefa joseph joshua josias josue juan juarez julia juliana juliano julie julio jussara
justin kaique karen karina kate katherine katia kaua kelly kevin kimberly kleber laercio lara larissa larry laura
lauro lavinia leandro leila leonardo leticia lia lidia lilian liliane lisa livia lorena lorenzo lourdes luan luana
lucas lucia luciana luciano luciene lucimar lucio luis luisa luiz luiza luzia maicon manoel manuel manuela marcela
marcelo marcia marcio marcos margaret margarida maria mariana marilene marilia marina mario marisa marlene marli
marta martin martina mary mateus matheus matias matthew mauricio mauro megan melissa messias michael michele
michelle miguel milena milton miriam moacir moises monica murilo nair nancy natalia natalie nathalia nathan neide
nelson neusa neuza nicholas nicolas nicole nilson nilton odete olavo olga oliver olivia orlando osmar osvaldo otavio
pablo paola patricia patrick paul paula paulo pedro peter pietro priscila rachel rafael rafaela raimunda raimundo
ramon raquel raul ravi rebeca rebecca regina reginaldo reinaldo rejane renan renata renato ricardo richard rita
robert roberta roberto robson rocio rodolfo rodrigo rogerio romulo ronald ronaldo roque rosana rosangela roseli
rosemeire rosilene rosimeire rubens ryan samantha samuel sandra sandro santiago sara sarah saulo scott sebastiao
selma sergio severino sharon sheila sidney silas silvana silvia silvio simone sofia solange sonia sophia stefany
stephanie stephen steven suelen sueli susan susana suzana tadeu tania tatiana tatiane teodora teodoro teresa tereza
terezinha thais theo thiago thomas tiago timothy tobias tomas tyler ulisses vagner valdemar valdir valentina valeria
valter vanderlei vanessa vania vera veronica vicente victor vilma vinicius vitor viviane wagner wallace walter
wanderley wellington wesley william willian wilson ximena yago yara yasmin yuri zelia zilda
abigail adrian alison andy beth bob bradley brenda brett caleb carl carolyn catherine chris christina
christine cindy claire connor craig cynthia dan dana danielle darren dave derek diane donald dylan eleanor ellie
ethan evan gavin gregory hailey harold harriet ian jacqueline jake jamie jared jeff
jenna jenny jerry jill joan joanne jon josh joyce judith judy karl katie keith kenneth kyle lauren leah liam
louise lucy marie marilyn matt maureen melanie mitchell natasha neil noah pamela phillip philip
rachael ralph ruth sam sean shaun sophie stacy stuart tammy tim tina
todd tracy trevor valerie vincent wayne zachary zoe
""".split())

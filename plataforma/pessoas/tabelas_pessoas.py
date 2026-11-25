"""As tabelas de pessoas (M26, frente 1c; arquitetura §6, D-P23): colunas, chaves, as linhas da carga e a interface
do destino. Agnóstico: o nome da plataforma de dados só aparece em `adaptadores/`.

O módulo tem as tabelas, o leitor da semântica e os adaptadores dele, e não importa de `plataforma/tabelas/` (D-P23):
as regras que valem lá valem aqui, escritas de novo:
- **seis tipos neutros** (`TIPOS`); o adaptador grava cada um no tipo da plataforma. As listas vão como texto
  separado por vírgula;
- **nomes só pela `nome_valido`**: nada de texto livre no SQL;
- **idempotente:** o destino grava por `MERGE` na chave; rodar de novo não duplica;
- **tabela de outro dono:** a de mesmo nome com outras colunas não é da carga; o destino falha (`ErroDoDestino`) sem
  apagar nada. A de uma versão anterior da carga (`VERSOES_ANTERIORES`) também falha sem apagar ("versão anterior da
  carga"): recriar é com o OK do admin;
- **só o texto da D117:** `conversa_julgada` não tem tokens nem texto; `pessoa_ocorrencia` tem só a `evidencia` (a
  citação do juiz) e a `justificativa` (o porquê dele), mascaradas e conferidas de novo no job, com acesso restrito
  (decisão do produto, 2026-11-25), e nunca o nível da pessoa no momento (o nível observado mora na tabela dele). Os
  dois textos vencem pelo `dia` (`limpar_textos`), e a linha, com os códigos, fica.

**Recusadas** (E1 da 7a): a linha do consolidado que não passa no `contrato.validar_consolidado` não entra; vai para
`capacitacao_carga_recusada` com um **código fechado** (`MOTIVOS`), nunca a mensagem do validador, que pode trazer o
nome de uma chave com texto. A ocorrência de uma conversa recusada é recusada também (`conversa_recusada`).

Como se escreve um adaptador (`adaptadores/<nome>.py`, uma classe `Adaptador(Destino)` que recebe a configuração):
1. `preparar()` cria as tabelas que não existem e falha na de outro dono;
2. `ultima_marca(fonte)` devolve a marca guardada em `capacitacao_carga_estado`, ou None;
3. `gravar(fonte, marca, carregado_em, dados, recusadas)`, nesta ordem:
   - quando os `dados` trazem `conversa_julgada`, **a fonte substitui o que trouxe antes** (C1): o nível observado
     das pessoas que perdem alguma conversa da fonte sai (o job o recalcula no `em`), e as conversas antigas da fonte
     (`fonte_carga`) saem, com as ocorrências delas. Uma conversa que não vem mais na entrada sai de todas as tabelas;
   - as ocorrências antigas das conversas que chegam e as recusadas antigas da fonte saem;
   - cada tabela por `MERGE`;
   - a pessoa das fontes da fase 1 (`ORIGENS_FASE_1`) sem nenhuma conversa julgada sai, com o nível dela; a do
     cadastro fica, mesmo sem conversa (3b);
   - por último, o estado.
   Numa transação, quando a plataforma tem; sem ela, nessa ordem (se cair no meio, a marca não mudou e a próxima vez
   refaz a carga, sem duplicar);
4. `ocorrencias(pessoas)` e `conversas(pessoas)` devolvem as linhas de `pessoa_ocorrencia` e de `conversa_julgada`
   (pessoa, conversa e dia) das pessoas pedidas; `gravar_nivel(linhas)` grava
   `pessoa_nivel_observado` por `MERGE`;
5. `aplicar_semantica(semantica)` faz da semântica o que a plataforma tiver (comentários, chaves);
6. não aceita `texto_livre` diferente de `nao` na configuração (na fase 1, o módulo não grava texto);
7. a credencial vem do ambiente da plataforma, nunca de arquivo, nunca em mensagem de erro nem em log.
"""

from __future__ import annotations

import hashlib
import re
from datetime import timedelta

import contrato

TIPOS = ("texto", "inteiro", "logico", "data", "data_hora", "decimal")
# `origem_cadastro` (§6.1): o cadastro (`instalacao`, `bep`) ou as fontes da fase 1 (`sintetico`, `teste_r2`). Só a
# pessoa das fontes da fase 1 sai da tabela quando fica sem conversa julgada; a do cadastro fica (3b)
ORIGENS_CADASTRO = ("instalacao", "bep")
ORIGENS_FASE_1 = ("sintetico", "teste_r2")
ORIGENS_PESSOA = ORIGENS_CADASTRO + ORIGENS_FASE_1
# os times fictícios são desiguais de propósito (3c): os agregados precisam de time grande, de time pequeno (que vai a
# `outros_times`) e de time que mal existe. (time, fatia em 100)
TIMES_FICTICIOS = (("time-ficticio-1", 45), ("time-ficticio-2", 30), ("time-ficticio-3", 15),
                   ("time-ficticio-4", 7), ("time-ficticio-5", 3))
VEREDITO_DA_TABELA = {"true": "praticou", "false": "oportunidade", "na": "na"}

# lógico → (colunas [(nome, tipo)], chave). A ordem é a das colunas na tabela.
TABELAS = {
    "comportamento_catalogo": (
        (("comportamento", "texto"), ("versao_catalogo", "texto"), ("titulo_pt", "texto"), ("titulo_en", "texto"),
         ("dimensao", "texto"), ("nivel_esperado", "inteiro"), ("pilar_estudo", "texto"), ("origem", "texto"),
         ("contexto", "texto"), ("conduzido_etapas", "texto"), ("conduzido_degraus", "texto"),
         ("forca_grau", "texto"), ("forca_origem", "texto"), ("forca_tipo", "texto"), ("ponte_log", "texto"),
         ("estado_medicao", "texto"), ("gabarito", "texto"), ("medido_em", "data")),
        ("comportamento", "versao_catalogo")),
    # §6.1, sem aceite desde 2026-11-25: quem está no cadastro. O `observada_desde` é só o dia (o instante identifica
    # mais); o instante fica no cadastro, em memória, para a coleta. Quem pediu para apagar não tem linha
    "pessoa": (
        (("pessoa_id", "texto"), ("time_id", "texto"), ("observada_desde", "data"), ("origem_cadastro", "texto"),
         ("atualizado_em", "data_hora")),
        ("pessoa_id",)),
    "conversa_julgada": (
        (("conversa_id", "texto"), ("pessoa_id", "texto"), ("time_id_no_momento", "texto"), ("fonte_tipo", "texto"),
         ("adaptador", "texto"), ("superficie", "texto"), ("contexto_bep", "texto"), ("degrau", "inteiro"),
         ("nivel_fonte", "texto"), ("dia", "data"), ("idioma", "texto"), ("estado", "texto"),
         ("eventos", "inteiro"), ("dimensoes_com_gatilho", "texto"), ("juizes", "inteiro"),
         ("julgado_em", "data_hora"), ("versao_juiz", "texto"), ("versao_catalogo", "texto"),
         ("fonte_carga", "texto"), ("carregado_em", "data_hora")),
        ("conversa_id",)),
    "pessoa_ocorrencia": (
        (("conversa_id", "texto"), ("comportamento", "texto"), ("n", "inteiro"), ("pessoa_id", "texto"),
         ("time_id_no_momento", "texto"), ("dia", "data"), ("dimensao", "texto"), ("veredito", "texto"),
         ("motivo_na", "texto"), ("clausula_id", "texto"), ("ref", "texto"), ("etapa", "inteiro"),
         ("conduzida", "logico"), ("julgado_por", "texto"), ("evidencia", "texto"), ("justificativa", "texto"),
         ("carregado_em", "data_hora")),
        ("conversa_id", "comportamento", "n")),
    "pessoa_nivel_observado": (
        (("pessoa_id", "texto"), ("em", "data"), ("nivel_observado", "inteiro"), ("situacao", "texto"),
         ("conversas_na_janela", "inteiro"), ("regra_versao", "texto"), ("versao_catalogo", "texto"),
         ("time_id_no_momento", "texto"), ("carregado_em", "data_hora")),
        ("pessoa_id", "em")),
    # os agregados da empresa (3c, `agregados.py`): sem pessoa, já com os grupos juntos e as células suprimidas
    "capacitacao_pratica": (
        (("recorte", "texto"), ("grupo", "texto"), ("item_tipo", "texto"), ("item", "texto"), ("mes_ref", "data"),
         ("janela_inicio", "data"), ("versao_catalogo", "texto"), ("estado_medicao", "texto"),
         ("pessoas_elegiveis", "texto"), ("pessoas_praticam", "texto"), ("taxa_pessoas", "inteiro"),
         ("gatilhos_com_teto", "inteiro"), ("praticou_com_teto", "inteiro"), ("conduzidas", "inteiro"),
         ("suprimida", "logico"), ("motivo_supressao", "texto"), ("gravado_em", "data_hora")),
        ("recorte", "grupo", "item_tipo", "item", "mes_ref")),
    "capacitacao_nivel": (
        (("recorte", "texto"), ("grupo", "texto"), ("faixa", "texto"), ("mes_ref", "data"), ("pessoas", "texto"),
         ("reavaliadas_trimestre", "texto"), ("movimento_trimestre", "inteiro"), ("suprimida", "logico"),
         ("motivo_supressao", "texto"), ("regra_versao", "texto"), ("gravado_em", "data_hora")),
        ("recorte", "grupo", "faixa", "mes_ref")),
    "capacitacao_cobertura": (
        (("recorte", "texto"), ("grupo", "texto"), ("mes_ref", "data"), ("janela_inicio", "data"),
         ("pessoas_no_cadastro", "texto"), ("pessoas_observadas", "texto"), ("cobertura_julgada", "inteiro"),
         ("nao_confiaveis", "inteiro"), ("fontes", "texto"), ("conduzidas", "inteiro"), ("suprimida", "logico"),
         ("gravado_em", "data_hora")),
        ("recorte", "grupo", "mes_ref")),
    "capacitacao_frente": (
        (("frente_id", "texto"), ("time_id", "texto"), ("tipo", "texto"), ("alvo_tipo", "texto"), ("alvo", "texto"),
         ("inicio", "data"), ("fim", "data"), ("situacao", "texto"), ("origem", "texto"), ("gravado_em", "data_hora")),
        ("frente_id", "time_id")),
    "capacitacao_carga_estado": (
        (("fonte", "texto"), ("marca", "texto"), ("linhas", "inteiro"), ("recusadas", "inteiro"),
         ("carregado_em", "data_hora")),
        ("fonte",)),
    "capacitacao_carga_recusada": (
        (("fonte", "texto"), ("marca", "texto"), ("linha", "inteiro"), ("motivo", "texto"),
         ("carregado_em", "data_hora")),
        ("fonte", "marca", "linha")),
    # o controle da 3b (§6.4). Prova do apagar, sem de quem era; `expurgo_ate` é a estimativa de quando o histórico
    # da plataforma deixa de ter as linhas, e `expurgo_confirmado_em`, a prova (B2 e B2-b da 7a); `linhas_apagadas_em`
    # só sai depois de todos os DELETE do pedido, e sem ela não há confirmação (B5)
    "capacitacao_exclusao_registro": (
        (("pedido_id", "texto"), ("pedido_em", "data"), ("executado_em", "data_hora"), ("tabelas_afetadas", "texto"),
         ("linhas_apagadas_em", "data_hora"), ("expurgo_ate", "data_hora"), ("expurgo_confirmado_em", "data_hora")),
        ("pedido_id",)),
    # cada leitura do individual pelo time de enablement, gravada antes de ler
    "capacitacao_acesso_individual_registro": (
        (("acesso_id", "texto"), ("pessoa_id", "texto"), ("leitor_papel", "texto"), ("leitor_ref", "texto"),
         ("motivo", "texto"), ("pedido_ref", "texto"), ("tabelas_lidas", "texto"), ("em", "data_hora")),
        ("acesso_id",)),
    # o custo do mês, sem pessoa e sem rodada (D106, X5 e Y1 da 7a; `custo_rodada.py`). As colunas de custo são as do
    # `monitoramento/custo.py` (COLUNAS), na mesma ordem
    "capacitacao_carga_custo": (
        (("carregado_em", "data_hora"), ("mes", "data"), ("etapa", "texto"),
         ("origem_uso", "texto"), ("pessoas", "texto"), ("atrasado", "logico"),
         ("conversas", "inteiro"), ("fora_por_teto", "inteiro"), ("fora_por_orcamento", "inteiro"),
         ("modelo", "texto"), ("tokens_entrada", "inteiro"), ("tokens_saida", "inteiro"),
         ("tokens_cache_lido", "inteiro"), ("tokens_cache_gravado_5m", "inteiro"),
         ("tokens_cache_gravado_1h", "inteiro"), ("custo_usd", "decimal"), ("custo_entrada_brl", "decimal"),
         ("custo_saida_brl", "decimal"), ("custo_cache_lido_brl", "decimal"), ("custo_cache_gravado_brl", "decimal"),
         ("custo_brl", "decimal"), ("economia_cache_usd", "decimal"), ("economia_cache_brl", "decimal"),
         ("precos_versao", "inteiro"), ("cambio", "decimal"), ("custo_usd_fonte", "decimal"),
         ("diverge_da_fonte", "logico")),
        ("mes", "etapa", "modelo")),
    # a descoberta (3e, `descoberta.py`; D108). O que o time de enablement lê: o grupo publicado e as formas
    # alternativas, sem pessoa nem conversa (E1). As colunas do grupo são as de `descoberta.COLUNAS_CANDIDATO`
    "descoberta_candidato": (
        (("grupo_id", "texto"), ("publicado_como", "texto"), ("titulo", "texto"), ("descricao", "texto"),
         ("parece", "texto"), ("situacao", "texto"), ("relacionado_a", "texto"), ("risco_tipo", "texto"),
         ("risco_nivel", "texto"), ("ocorrencias_sorteio", "inteiro"), ("ocorrencias_sinal", "inteiro"),
         ("ocorrencias_boa_pratica", "inteiro"), ("ocorrencias_ma_pratica", "inteiro"),
         ("variantes_criticas", "inteiro"), ("ocorrencias_fecho", "inteiro"),
         ("ocorrencias_fecho_boa_pratica", "inteiro"), ("ocorrencias_fecho_ma_pratica", "inteiro"),
         ("pessoas_distintas", "texto"), ("times_distintos", "texto"), ("primeiro_mes", "data"),
         ("desde_mes", "data"), ("ultimo_mes", "data"), ("decisao_motivo", "texto"), ("decidido_em", "data"),
         ("em_revisao_desde", "data")),
        ("grupo_id",)),
    "descoberta_variante": (
        (("variante_id", "texto"), ("grupo_id", "texto"), ("relacao", "texto"), ("titulo", "texto"),
         ("descricao", "texto"), ("parece", "texto"), ("risco_tipo", "texto"), ("primeiro_mes", "data"),
         ("encaixe_motivo", "texto"), ("versao_descoberta", "texto")),
        ("variante_id",)),
    # D122: quantas vezes cada forma de um grupo visível apareceu, por mês e na janela, já com a supressão
    # (`descoberta.contar_formas`). Sem pessoa, área, time nem `ref`. As colunas são as de `descoberta.COLUNAS_FORMA`
    "descoberta_forma": (
        (("grupo_id", "texto"), ("forma_id", "texto"), ("forma_tipo", "texto"), ("recorte", "texto"),
         ("mes_ref", "data"), ("ocorrencias_sorteio", "inteiro"), ("pct_do_grupo", "inteiro"),
         ("pessoas_distintas", "texto"), ("suprimida", "logico"), ("motivo_supressao", "texto")),
        ("grupo_id", "forma_id", "recorte", "mes_ref")),
    # individual (E1): a pessoa e a conversa de cada candidato; só a consulta individual a lê. D118 (decisão do
    # produto, em continuidade à D117): o time no dia da conversa e o trecho que sustenta o padrão, com o porquê curto
    "descoberta_ocorrencia": (
        (("candidato_id", "texto"), ("conversa_id", "texto"), ("grupo_id", "texto"), ("pessoa_id", "texto"),
         ("time_id_no_momento", "texto"), ("motivo", "texto"), ("refs", "texto"), ("dia", "data"),
         ("evidencia", "texto"), ("justificativa", "texto"), ("carregado_em", "data_hora")),
        ("candidato_id", "conversa_id")),
}
# D117 e D118: as tabelas com os dois textos (`evidencia`, `justificativa`), que vencem pela `retencao.textos_dias`
TABELAS_COM_TEXTO = ("pessoa_ocorrencia", "descoberta_ocorrencia")
CAMPOS_DE_TEXTO = ("evidencia", "justificativa")
# a chave `textos_individuais` desligada (fase 5): o `limpar_textos` com este dia alcança todas as linhas
TODOS_OS_TEXTOS = "9999-12-31"


def sem_textos(linhas: list[dict]) -> int:
    """A chave `textos_individuais` desligada: a `evidencia` e a `justificativa` de cada linha saem nulas. Muda as
    linhas e devolve quantos textos tirou (só a contagem)."""
    n = 0
    for l in linhas:
        for campo in CAMPOS_DE_TEXTO:
            n += l.get(campo) is not None
            l[campo] = None
    return n
INDIVIDUAIS = ("pessoa", "conversa_julgada", "pessoa_ocorrencia", "pessoa_nivel_observado")
# E1 da 7a: a ocorrência da descoberta é individual, no regime da `conversa_julgada` (semântica em `individuais.json`)
INDIVIDUAIS_DESCOBERTA = ("descoberta_ocorrencia",)
# o que o time de enablement lê da descoberta (`descoberta.json`)
DESCOBERTA = ("descoberta_candidato", "descoberta_variante", "descoberta_forma")
AGREGADOS = ("comportamento_catalogo", "capacitacao_pratica", "capacitacao_nivel", "capacitacao_cobertura",
             "capacitacao_frente")
# as tabelas da empresa (3c): nenhuma tem `pessoa_id`
DA_EMPRESA = AGREGADOS[1:]
# fase 7 ("limpar e atrasar"): as tabelas sem `pessoa_id` cuja conta inclui a pessoa (a descoberta e os agregados com
# mês). O apagar limpa o histórico delas na hora e as põe no registro (o `limpar_pendentes` segue limpando até a
# confirmação); o job limpa o histórico delas em toda rodada, para a versão de antes de cada publicação sumir com a
# retenção. A conta de agora só muda na publicação seguinte (`job.meses_a_publicar`)
DERIVADAS_DA_PESSOA = DESCOBERTA + ("capacitacao_pratica", "capacitacao_nivel", "capacitacao_cobertura")
# os agregados que têm `mes_ref` (os que `meses_dos_agregados` lê)
COM_MES = ("capacitacao_pratica", "capacitacao_nivel", "capacitacao_cobertura")
CONTROLE = ("capacitacao_carga_estado", "capacitacao_carga_recusada", "capacitacao_exclusao_registro",
            "capacitacao_acesso_individual_registro", "capacitacao_carga_custo")
# o apagar (§6.4): as tabelas onde ele procura a pessoa. N8 da 7a: toda tabela com `pessoa_id` tem de estar aqui (há
# teste); no registro de acessos, o `pessoa_id` vira nulo em vez de a linha sair (B1)
DO_APAGAR = INDIVIDUAIS + INDIVIDUAIS_DESCOBERTA + ("capacitacao_acesso_individual_registro",)
# as colunas de uma versão anterior da carga: a tabela assim é nossa, e recriar é com o OK do admin
VERSOES_ANTERIORES = {
                      # a da 3b até a saída do aceite (2026-11-25); a da 1c está em `VERSOES_MAIS_ANTIGAS`
                      "pessoa": ("pessoa_id", "time_id", "aceite_estado", "aceite_versao_termo", "aceite_ref",
                                 "aceite_em", "revogado_em", "origem_cadastro", "atualizado_em"),
                      # a da 3c até a saída do aceite (2026-11-25), com a contagem de quem tinha aceite
                      "capacitacao_cobertura": ("recorte", "grupo", "mes_ref", "janela_inicio", "pessoas_com_aceite",
                                                "pessoas_observadas", "cobertura_julgada", "nao_confiaveis", "fontes",
                                                "conduzidas", "suprimida", "gravado_em"),
                      # a da 1c até a D116, antes da evidência e da justificativa (D117)
                      "pessoa_ocorrencia": ("conversa_id", "comportamento", "n", "pessoa_id", "time_id_no_momento",
                                            "dia", "dimensao", "veredito", "motivo_na", "clausula_id", "ref", "etapa",
                                            "conduzida", "julgado_por", "carregado_em"),
                      # a da 1c, com zeros fixos (3b-custo)
                      "capacitacao_carga_custo": ("carregado_em", "etapa", "conversas", "tokens_entrada",
                                                  "tokens_saida", "fora_por_teto", "fora_por_orcamento"),
                      # a da 3e-r2 até a D115, antes das contagens do fecho (D116); a da 3e-r1 está em
                      # `VERSOES_MAIS_ANTIGAS`
                      "descoberta_candidato": (
                          "grupo_id", "publicado_como", "titulo", "descricao", "parece", "situacao", "relacionado_a",
                          "risco_tipo", "risco_nivel", "ocorrencias_sorteio", "ocorrencias_sinal",
                          "ocorrencias_boa_pratica", "ocorrencias_ma_pratica", "variantes_criticas",
                          "pessoas_distintas", "times_distintos", "primeiro_mes", "desde_mes", "ultimo_mes",
                          "decisao_motivo", "decidido_em", "em_revisao_desde"),
                      # a da 3e-r1 até a 3e-r3, antes da `versao_descoberta` (N2 da 7a); a da 3e, mais antiga, só
                      # existiu nos bancos de teste
                      "descoberta_variante": ("variante_id", "grupo_id", "relacao", "titulo", "descricao", "parece",
                                              "risco_tipo", "primeiro_mes", "encaixe_motivo"),
                      # a da 3e até a D117, antes do time no momento e do trecho (D118)
                      "descoberta_ocorrencia": ("candidato_id", "conversa_id", "grupo_id", "pessoa_id", "motivo",
                                                "refs", "dia", "carregado_em")}
# D116: as versões de antes da anterior, também nossas (uma tabela pode ter passado por mais de uma)
VERSOES_MAIS_ANTIGAS = {
    # a da 1c, antes do cadastro (3b)
    "pessoa": (("pessoa_id", "aceite_ref", "time_id", "origem", "carregado_em"),),
    # a da 3e-r1, antes da contagem das formas críticas (3e-r2); a da 3e, mais antiga, só existiu nos bancos de teste
    "descoberta_candidato": ((
        "grupo_id", "publicado_como", "titulo", "descricao", "parece", "situacao", "relacionado_a", "risco_tipo",
        "risco_nivel", "ocorrencias_sorteio", "ocorrencias_sinal", "ocorrencias_boa_pratica", "ocorrencias_ma_pratica",
        "pessoas_distintas", "times_distintos", "primeiro_mes", "desde_mes", "ultimo_mes", "decisao_motivo",
        "decidido_em", "em_revisao_desde"),)}


def de_versao_anterior(nome: str, colunas) -> bool:
    """As colunas são as de uma versão anterior da carga (`VERSOES_ANTERIORES` ou `VERSOES_MAIS_ANTIGAS`)?"""
    tem = tuple(colunas)
    return tem == VERSOES_ANTERIORES.get(nome) or tem in VERSOES_MAIS_ANTIGAS.get(nome, ())
# a consulta individual (§6.4, §6.6 revista): o motivo único e as tabelas que se podem pedir
MOTIVO_CONSULTA = "contestacao_a_pedido"
TABELAS_CONSULTA = ("pessoa", "conversa_julgada", "pessoa_ocorrencia", "pessoa_nivel_observado",
                    "descoberta_ocorrencia")
ETAPAS_CUSTO = ("juiz", "segunda_leitura", "descoberta")
# B5: o pedido de apagar que começou, não terminou e saiu do cadastro (a contagem no resumo; o job sai falho)
EXCLUSAO_INCOMPLETA = "exclusao_incompleta"

# E1: os códigos fechados do motivo. Cada mensagem do `validar_consolidado` vira um deles pelo pedaço fixo do texto;
# a que nenhum pedaço reconhece vira `outro`. O valor e o nome da chave nunca vão à tabela.
MOTIVOS = ("nao_e_objeto", "tipo_desconhecido", "campo_proibido", "campo_fora_da_lista", "falta_campo",
           "fora_do_formato", "conversa_repetida", "sem_conversa", "pessoa_diferente", "ocorrencia_repetida",
           "false_sem_clausula", "na_sem_motivo", "motivo_fora_de_na", "conversa_recusada",
           "behavior_fora_do_catalogo", "sem_identidade", "identidade_diferente", "antes_do_inicio", "data_ilegivel",
           "fora_do_cadastro", "outro")
# `sem_identidade` (3a): a sessão listada pela fonte sem identidade; a `linha` é a posição dela na listagem da coleta.
# `identidade_diferente` (F2 da 7a na 3a): o cabeçalho da conversa buscada diz outro dono; a conversa fica fora.
# `antes_do_inicio` (F1-b): o início no cabeçalho buscado é anterior ao início da observação da pessoa (o `desde` do
# cadastro, quando há); a conversa fica fora.
# `data_ilegivel` (3b): o início da sessão ou do cabeçalho falta ou não se lê como instante, com o `desde` dado; a
# conversa fica fora.
# `fora_do_cadastro` (3b): com cadastro, a conversa de quem não está nele, ou pediu para apagar; as ocorrências dela,
# `conversa_recusada`
_MOTIVO_DA_MENSAGEM = (
    ("não é um objeto", "nao_e_objeto"), ("tipo deve ser", "tipo_desconhecido"), ("campo proibido", "campo_proibido"),
    ("campo fora da lista", "campo_fora_da_lista"), ("falta `", "falta_campo"), ("fora do formato", "fora_do_formato"),
    ("conversa repetida", "conversa_repetida"), ("sem a linha da conversa", "sem_conversa"),
    ("pessoa_id diferente", "pessoa_diferente"), ("ocorrência repetida", "ocorrencia_repetida"),
    ("`false` sem clausula_id", "false_sem_clausula"), ("`na` sem motivo_na", "na_sem_motivo"),
    ("motivo_na fora de `na`", "motivo_fora_de_na"))
_LINHA = re.compile(r"^linha (\d+): ")
_NOME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")


class ErroDoDestino(Exception):
    """A plataforma de dados não gravou. A mensagem nunca leva credencial nem valor de linha."""


def nome_valido(nome, onde: str = "nome") -> str:
    """Nome de catálogo, schema ou tabela vindo da configuração: só letras, dígitos e `_`."""
    if not isinstance(nome, str) or not _NOME.fullmatch(nome):
        raise ValueError(f"{onde}: nome inválido; só letras, dígitos e _")
    return nome


def tabelas_da_consulta(tabelas) -> list[str]:
    """R3 da 7a: o destino é a última porta da consulta individual; só lê as tabelas de `TABELAS_CONSULTA`."""
    if (not isinstance(tabelas, (list, tuple)) or not tabelas
            or any(not isinstance(t, str) or t not in TABELAS_CONSULTA for t in tabelas)):
        raise ErroDoDestino("ler_individual: só as tabelas individuais da lista; nada foi lido")
    return list(tabelas)


def codigo_do_motivo(mensagem: str) -> str:
    """O código fechado de uma mensagem do `validar_consolidado` (E1)."""
    for pedaco, codigo in _MOTIVO_DA_MENSAGEM:
        if pedaco in mensagem:
            return codigo
    return "outro"


def time_ficticio(pessoa_id: str) -> str:
    """O time de uma pessoa sintética, pelo pseudônimo, nas fatias desiguais de `TIMES_FICTICIOS`. A pessoa real não
    tem time na fase 1 (nulo)."""
    resto = int(pessoa_id[:8], 16) % 100
    for time_id, fatia in TIMES_FICTICIOS:
        if resto < fatia:
            return time_id
        resto -= fatia
    raise AssertionError("as fatias de TIMES_FICTICIOS somam 100")


def marca_de(conteudo: bytes) -> str:
    """A marca de uma entrada: o sha256 do conteúdo, em 16 hexadecimais. A mesma entrada, a mesma marca."""
    return hashlib.sha256(conteudo).hexdigest()[:16]


def _recusas(linhas: list[dict], dimensao_de: dict[str, str], no_cadastro: dict | None = None) -> dict[int, str]:
    """{nº da linha (de 1): código} das linhas recusadas:
    - as que o `validar_consolidado` recusa;
    - a conversa repetida inteira (C2): o validador recusa a segunda linha, e a primeira sai também;
    - a ocorrência da conversa recusada (`conversa_recusada`);
    - a ocorrência cujo par (behavior, dimensão) não está no catálogo da carga (C3, `behavior_fora_do_catalogo`): o
      `behavior` é a única coluna de texto sem lista fechada no contrato."""
    recusa: dict[int, str] = {}
    for erro in contrato.validar_consolidado(linhas):
        m = _LINHA.match(erro)
        if m:
            recusa.setdefault(int(m.group(1)), codigo_do_motivo(erro))

    def conversa(l):
        return isinstance(l, dict) and l.get("tipo") == "conversa"

    repetidas = {l.get("conversa_id") for i, l in enumerate(linhas, 1)
                 if conversa(l) and recusa.get(i) == "conversa_repetida"}
    for i, l in enumerate(linhas, 1):
        if i not in recusa and conversa(l) and l.get("conversa_id") in repetidas:
            recusa[i] = "conversa_repetida"
        # 3b: com cadastro, só entra a conversa de quem está nele (sem pedido de apagar)
        elif i not in recusa and conversa(l) and no_cadastro is not None and l.get("pessoa_id") not in no_cadastro:
            recusa[i] = "fora_do_cadastro"
    ruins ={l.get("conversa_id") for i, l in enumerate(linhas, 1) if i in recusa and conversa(l)}
    for i, l in enumerate(linhas, 1):
        if i in recusa or not isinstance(l, dict) or l.get("tipo") != "ocorrencia":
            continue
        if l.get("conversa_id") in ruins:
            recusa[i] = "conversa_recusada"
        elif dimensao_de.get(l.get("behavior")) != l.get("dimensao"):
            recusa[i] = "behavior_fora_do_catalogo"
    return recusa


def linhas_da_carga(consolidado: list, carregado_em: str, catalogo, fonte: str | None = None,
                    no_cadastro: dict | None = None) -> tuple[dict[str, list[dict]], list[dict]]:
    """({lógico: linhas} de `pessoa`, `conversa_julgada` e `pessoa_ocorrencia`, [{linha, motivo}]) de um
    `consolidado-pessoa/1`. Só a ocorrência confirmada vai a `pessoa_ocorrencia`; a não confirmada sai calada (não é
    erro). O catálogo entra à parte (`job.py`); aqui, `catalogo` (a lista do `catalogo.carregar`) só confere o behavior
    de cada ocorrência (C3). `fonte` vai para `conversa_julgada.fonte_carga`: a fonte substitui o que trouxe antes
    (C1).

    `no_cadastro` ({pessoa_id: time_id}, 3b) é o cadastro: a conversa de quem não está nele é recusada
    (`fora_do_cadastro`, sem valor), o time vem dele, e `pessoa` sai vazia (quem grava a pessoa é o cadastro). O
    `aceite_ref` do consolidado, quando vem, é ignorado: o módulo não tem aceite."""
    recusa = _recusas(consolidado, {c["name"]: c["dimensao"] for c in catalogo}, no_cadastro)
    conversas = {l["conversa_id"]: l for i, l in enumerate(consolidado, 1)
                 if i not in recusa and l["tipo"] == "conversa"}
    pessoas: dict[str, dict] = {}
    julgadas, ocorrencias = [], []
    for c in conversas.values():
        sint = c["fonte_tipo"] == "sintetico"
        if no_cadastro is not None:
            time_id = no_cadastro[c["pessoa_id"]]
        else:
            time_id = time_ficticio(c["pessoa_id"]) if sint else None
        # as fontes da fase 1, sem cadastro: a pessoa entra sem o início da observação
        pessoas[c["pessoa_id"]] = {"pessoa_id": c["pessoa_id"], "time_id": time_id, "observada_desde": None,
                                   "origem_cadastro": "sintetico" if sint else "teste_r2",
                                   "atualizado_em": carregado_em}
        julgadas.append({
            "conversa_id": c["conversa_id"], "pessoa_id": c["pessoa_id"], "time_id_no_momento": time_id,
            "fonte_tipo": c["fonte_tipo"], "adaptador": c.get("adaptador"), "superficie": c["superficie"],
            "contexto_bep": c["contexto_bep"], "degrau": c["degrau"], "nivel_fonte": c.get("nivel_fonte"),
            "dia": c["dia"], "idioma": c.get("idioma"), "estado": c["estado"], "eventos": c["eventos"],
            "dimensoes_com_gatilho": ",".join(c["dimensoes_com_gatilho"]), "juizes": c["juizes"],
            "julgado_em": c["julgado_em"], "versao_juiz": c["versao_juiz"], "versao_catalogo": c["versao_catalogo"],
            "fonte_carga": fonte, "carregado_em": carregado_em})
    for i, o in enumerate(consolidado, 1):
        if i in recusa or o["tipo"] != "ocorrencia" or not o["confirmada"]:
            continue
        c = pessoas[o["pessoa_id"]]
        ocorrencias.append({
            "conversa_id": o["conversa_id"], "comportamento": o["behavior"], "n": o["n"], "pessoa_id": o["pessoa_id"],
            "time_id_no_momento": c["time_id"], "dia": conversas[o["conversa_id"]]["dia"], "dimensao": o["dimensao"],
            "veredito": VEREDITO_DA_TABELA[o["veredito"]], "motivo_na": o.get("motivo_na"),
            "clausula_id": o.get("clausula_id"), "ref": o["ref"], "etapa": o["etapa"], "conduzida": o["conduzida"],
            "julgado_por": o.get("julgado_por"), "evidencia": o.get("evidencia"),
            "justificativa": o.get("justificativa"), "carregado_em": carregado_em})
    if no_cadastro is not None:
        pessoas = {}
    dados = {"pessoa": sorted(pessoas.values(), key=lambda p: p["pessoa_id"]), "conversa_julgada": julgadas,
             "pessoa_ocorrencia": ocorrencias}
    return dados, [{"linha": i, "motivo": m} for i, m in sorted(recusa.items())]


class Destino:
    """Base dos adaptadores de plataforma de dados das tabelas de pessoas. `nome` identifica o adaptador."""

    nome = ""
    # B2 da 7a: se a plataforma guarda as versões anteriores da tabela, a linha apagada se lê até a limpeza do
    # histórico. O adaptador declara isso e o prazo (a retenção da plataforma, nunca forçada a zero)
    guarda_historico = False
    retencao_historico_horas = 0

    def retencao_horas(self, tabelas) -> int:
        """A retenção do histórico que vale para as tabelas (B2-b.3: no adaptador com histórico, a maior entre a da
        Instalação e a das próprias tabelas)."""
        return self.retencao_historico_horas

    def expurgo_ate(self, executado_em: str, horas: int | None = None) -> str:
        """A estimativa de quando o histórico deixa de ter as linhas apagadas em `executado_em`: o próprio instante, sem
        histórico; com ele, o instante mais a retenção e mais um dia, se a carga rodar todo dia. A prova é o
        `expurgo_confirmado_em`."""
        agora = contrato.instante_utc(executado_em)
        if not self.guarda_historico:
            return contrato.texto_utc(agora)
        horas = self.retencao_historico_horas if horas is None else horas
        return contrato.texto_utc(agora + timedelta(hours=horas + 24))

    def limpar_historico(self, tabelas) -> None:
        """Limpa o histórico das tabelas, com a retenção da plataforma. Sem histórico, nada."""
        if self.guarda_historico:
            raise NotImplementedError

    def pendentes_de_expurgo(self) -> list[dict]:
        """As linhas de `capacitacao_exclusao_registro` sem `expurgo_confirmado_em`."""
        raise NotImplementedError

    def confirmar_expurgo(self, pedido_ids: list[str], em: str) -> None:
        """Grava `expurgo_confirmado_em` = `em` nesses pedidos."""
        raise NotImplementedError

    def limpar_pendentes(self, agora: str, pedidos_no_cadastro=()) -> dict:
        """B2-b.2: a limpeza segue o registro do apagar, e não o cadastro. Enquanto houver pedido sem
        `expurgo_confirmado_em`, toda rodada limpa o histórico das tabelas afetadas, e confirma o pedido cuja
        retenção já passou desde que as linhas saíram: a limpeza desta rodada é a que tira as linhas dele. A carga
        parada só atrasa a confirmação; ela não acontece antes.

        B5 da 7a: só se confirma o pedido com `linhas_apagadas_em` (todos os DELETE terminaram). O pedido sem ela e
        fora de `pedidos_no_cadastro` (os `pedido_id` do cadastro desta rodada, que refaz o apagar) não tem como
        terminar: sai como `exclusao_incompleta`, uma contagem, e o job sai falho. Com `pedidos_no_cadastro` None (o
        cadastro não se leu nesta rodada), não se sabe quem saiu, e nada é contado."""
        pendentes = self.pendentes_de_expurgo()
        if not pendentes:
            return {"pendentes": 0, "confirmados": 0}
        tabelas = sorted({t for p in pendentes for t in str(p["tabelas_afetadas"] or "").split(",") if t})
        self.limpar_historico(tabelas)
        horas = self.retencao_horas(tabelas)
        limite = contrato.instante_utc(agora) - timedelta(hours=horas)
        prontos = sorted(p["pedido_id"] for p in pendentes if p.get("linhas_apagadas_em")
                         and contrato.instante_utc(p["linhas_apagadas_em"]) <= limite)
        if prontos:
            self.confirmar_expurgo(prontos, agora)
        resumo = {"pendentes": len(pendentes) - len(prontos), "confirmados": len(prontos), "retencao_horas": horas}
        no_cadastro = None if pedidos_no_cadastro is None else set(pedidos_no_cadastro)
        incompletos = [] if no_cadastro is None else [p for p in pendentes if not p.get("linhas_apagadas_em")
                                                      and p["pedido_id"] not in no_cadastro]
        if incompletos:
            resumo[EXCLUSAO_INCOMPLETA] = len(incompletos)
        return resumo

    def preparar(self) -> None:
        raise NotImplementedError

    def ultima_marca(self, fonte: str) -> str | None:
        raise NotImplementedError

    def gravar(self, fonte: str, marca: str, carregado_em: str, dados: dict[str, list[dict]],
               recusadas: list[dict], substituir: bool = True) -> None:
        """Com `substituir` (o padrão, C1), a fonte troca o que trouxe antes. Sem ele (o modo manual, incremental),
        as linhas só entram por `MERGE`, e nada sai."""
        raise NotImplementedError

    # ---- 3b: o cadastro, o apagar, os agregados, a idempotência, a consulta individual e o custo

    def gravar_pessoas(self, linhas: list[dict]) -> None:
        """As linhas de `pessoa` do cadastro, por `MERGE`."""
        raise NotImplementedError

    def apagar_pessoas(self, pedidos: list[dict], executado_em: str) -> int:
        """O apagar (§5.2): `pedidos` = [{pessoa_id, pedido_id, pedido_em}]. Tira as linhas dessas pessoas das quatro
        individuais, também as de rodadas anteriores, e troca o `pessoa_id` por nulo em
        `capacitacao_acesso_individual_registro`, que fica como prova de auditoria (B1 da 7a).
        O registro em `capacitacao_exclusao_registro` (`pedido_id`, `pedido_em`, `executado_em`, as tabelas afetadas,
        `expurgo_ate`, `expurgo_confirmado_em`), sem o `pessoa_id`, sai **antes** de apagar, para o pedido que achou
        alguma coisa e ainda não tem linha (N1: o `pedido_id` é determinístico, e a retomada acha a exclusão pela
        metade). Depois de todos os DELETE e do UPDATE do pedido, o registro ganha `linhas_apagadas_em` (B5); o
        pedido que não acha mais nada e tem o registro sem ela (caiu entre o último DELETE e essa marca) também a
        ganha. Com histórico, termina pela limpeza dele (`limpar_historico`) e deixa a confirmação para o
        `limpar_pendentes`; sem histórico, confirma no ato. Devolve quantos pedidos registrou agora. Rodar de novo não
        acha nada e não registra."""
        raise NotImplementedError

    def individuais(self) -> dict[str, list[dict]]:
        """{`pessoa`, `conversa_julgada`, `pessoa_ocorrencia`}: todas as linhas, para os agregados (3c)."""
        raise NotImplementedError

    def gravar_agregados(self, meses: list[str], dados: dict[str, list[dict]]) -> None:
        """Troca, nas tabelas da empresa, as linhas dos `meses` (`mes_ref`) pelas de `dados`; a `capacitacao_frente`,
        que não tem mês, é trocada inteira quando vem."""
        raise NotImplementedError

    def meses_dos_agregados(self) -> list[str]:
        """Os `mes_ref` (AAAA-MM-DD) que as tabelas da empresa com mês (`COM_MES`) já têm, sem repetir, em ordem."""
        raise NotImplementedError

    def julgadas(self, conversa_ids: list[str]) -> dict[str, tuple]:
        """{conversa_id: (versao_juiz, versao_catalogo)} das que já estão em `conversa_julgada`."""
        raise NotImplementedError

    def registrar_acesso(self, linha: dict) -> None:
        """Grava a linha em `capacitacao_acesso_individual_registro`. Falha com `ErroDoDestino`."""
        raise NotImplementedError

    def acessos(self, pessoa_id: str) -> list[dict]:
        """As linhas de `capacitacao_acesso_individual_registro` da pessoa, na ordem de `em`."""
        raise NotImplementedError

    def ler_individual(self, pessoa_id: str, tabelas: list[str]) -> dict[str, list[dict]]:
        """As linhas da pessoa em cada tabela pedida, só de `TABELAS_CONSULTA` (`tabelas_da_consulta`)."""
        raise NotImplementedError

    def gravar_custo(self, linhas: list[dict]) -> None:
        """As linhas de `capacitacao_carga_custo`, por `MERGE`."""
        raise NotImplementedError

    def ocorrencias(self, pessoas: list[str]) -> list[dict]:
        raise NotImplementedError

    def conversas(self, pessoas: list[str]) -> list[dict]:
        """[{pessoa_id, conversa_id, dia}] de `conversa_julgada` das pessoas pedidas: a janela do nível observado
        conta por aqui, também a conversa sem ocorrência confirmada."""
        raise NotImplementedError

    def gravar_nivel(self, linhas: list[dict]) -> None:
        raise NotImplementedError

    def limpar_textos(self, antes_de: str) -> int:
        """D117 e D118: a retenção dos dois textos das `TABELAS_COM_TEXTO`. Põe nulos a `evidencia` e a
        `justificativa` das linhas com `dia` anterior a `antes_de` (AAAA-MM-DD) que ainda têm texto, e devolve quantas
        mudou, somando as tabelas. A linha fica. Com histórico na plataforma, o texto antigo some dele no
        `limpar_historico`."""
        raise NotImplementedError

    # ---- 3e: a descoberta

    def gravar_ocorrencias_descoberta(self, linhas: list[dict]) -> None:
        """As linhas de `descoberta_ocorrencia`, por `MERGE`."""
        raise NotImplementedError

    def ocorrencias_descoberta(self) -> list[dict]:
        """Todas as linhas de `descoberta_ocorrencia`. Só o job as lê, para recontar; o time de enablement, nunca (E1)."""
        raise NotImplementedError

    def publicar_descoberta(self, dados: dict[str, list[dict]]) -> None:
        """Troca inteiras as tabelas de `DESCOBERTA` pelas linhas de `dados`."""
        raise NotImplementedError

    def descoberta_do_enablement(self) -> dict[str, list[dict]]:
        """O que o papel do time de enablement lê: só as tabelas de `DESCOBERTA` (E1)."""
        raise NotImplementedError

    def aplicar_semantica(self, semantica: dict[str, dict]) -> list[str]:
        """Devolve os nomes lógicos das tabelas em que aplicou alguma coisa."""
        raise NotImplementedError


def conferir_config(config: dict) -> None:
    """O que todo adaptador confere na configuração: o texto livre desligado (o módulo só grava o texto da D117, a
    evidência e a justificativa, mascaradas pelo job)."""
    if str(config.get("texto_livre", "nao")) != "nao":
        raise ValueError("texto_livre: na fase 1 as tabelas de pessoas não gravam texto; só `nao`")

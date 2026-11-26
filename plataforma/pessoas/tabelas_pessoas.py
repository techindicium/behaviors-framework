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
- **só o texto da D117:** `judged_conversation` não tem tokens nem texto; `person_behavior_observation` tem só a
  `evidence` (a citação do juiz) e a `rationale` (o porquê dele), mascaradas e conferidas de novo no job, com acesso
  restrito (decisão do produto, 2026-11-25), e nunca o nível da pessoa no momento (o nível observado mora na tabela
  dele). Os dois textos vencem pelo `day` (`limpar_textos`), e a linha, com os códigos, fica;
- **nomes em inglês** (decisão do produto, 2026-11-25): as tabelas, as colunas e os rótulos de leitura das colunas
  (o veredito, o lado e as situações da descoberta). O consolidado e o estado restrito continuam com os nomes do
  contrato; a troca é aqui (`linhas_da_carga`) e na publicação da descoberta.

**Recusadas** (E1 da 7a): a linha do consolidado que não passa no `contrato.validar_consolidado` não entra; vai para
`load_rejected` com um **código fechado** (`MOTIVOS`), nunca a mensagem do validador, que pode trazer o
nome de uma chave com texto. A ocorrência de uma conversa recusada é recusada também (`conversa_recusada`).

Como se escreve um adaptador (`adaptadores/<nome>.py`, uma classe `Adaptador(Destino)` que recebe a configuração):
1. `preparar()` cria as tabelas que não existem e falha na de outro dono;
2. `ultima_marca(fonte)` devolve a marca guardada em `load_state`, ou None;
3. `gravar(fonte, marca, carregado_em, dados, recusadas)`, nesta ordem:
   - quando os `dados` trazem `judged_conversation`, **a fonte substitui o que trouxe antes** (C1): o nível
     observado das pessoas que perdem alguma conversa da fonte sai (o job o recalcula no `em`), e as conversas antigas
     da fonte (`load_source`) saem, com as ocorrências delas. Uma conversa que não vem mais na entrada sai de todas as
     tabelas;
   - as ocorrências antigas das conversas que chegam e as recusadas antigas da fonte saem;
   - cada tabela por `MERGE`;
   - a pessoa das fontes da fase 1 (`ORIGENS_FASE_1`) sem nenhuma conversa julgada sai, com o nível dela; a do
     cadastro fica, mesmo sem conversa (3b);
   - por último, o estado.
   Numa transação, quando a plataforma tem; sem ela, nessa ordem (se cair no meio, a marca não mudou e a próxima vez
   refaz a carga, sem duplicar);
4. `ocorrencias(pessoas)` e `conversas(pessoas)` devolvem as linhas de `person_behavior_observation` e de
   `judged_conversation` (pessoa, conversa e dia) das pessoas pedidas; `gravar_nivel(linhas)` grava
   `person_level` por `MERGE`;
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
# o veredito na tabela, em inglês (decisão do produto, 2026-11-25: as tabelas e os rótulos de leitura em inglês)
VEREDITO_DA_TABELA = {"true": "practiced", "false": "missed", "na": "na"}

# lógico → (colunas [(nome, tipo)], chave). A ordem é a das colunas na tabela. Nomes em inglês desde 2026-11-25
# (decisão do produto; o de-para com os nomes de antes está no `FORMATO.md`)
TABELAS = {
    "behavior_catalog": (
        (("behavior", "texto"), ("catalog_version", "texto"), ("title_pt", "texto"), ("title_en", "texto"),
         ("dimension", "texto"), ("expected_level", "inteiro"), ("study_pillar", "texto"), ("origin", "texto"),
         ("context", "texto"), ("guided_steps", "texto"), ("guided_rungs", "texto"),
         ("evidence_grade", "texto"), ("evidence_source", "texto"), ("evidence_type", "texto"),
         ("log_visibility", "texto"), ("measurement_status", "texto"), ("gold_set", "texto"),
         ("measured_on", "data")),
        ("behavior", "catalog_version")),
    # §6.1, sem aceite desde 2026-11-25: quem está no cadastro. O `observed_since` é só o dia (o instante identifica
    # mais); o instante fica no cadastro, em memória, para a coleta. Quem pediu para apagar não tem linha
    "person": (
        (("person_id", "texto"), ("team_id", "texto"), ("observed_since", "data"), ("roster_origin", "texto"),
         ("updated_at", "data_hora")),
        ("person_id",)),
    "judged_conversation": (
        (("conversation_id", "texto"), ("person_id", "texto"), ("team_id_at_time", "texto"), ("source_type", "texto"),
         ("adapter", "texto"), ("surface", "texto"), ("bep_context", "texto"), ("rung", "inteiro"),
         ("source_level", "texto"), ("day", "data"), ("language", "texto"), ("status", "texto"),
         ("events", "inteiro"), ("triggered_dimensions", "texto"), ("judges", "inteiro"),
         ("judged_at", "data_hora"), ("judge_version", "texto"), ("catalog_version", "texto"),
         ("load_source", "texto"), ("loaded_at", "data_hora")),
        ("conversation_id",)),
    "person_behavior_observation": (
        (("conversation_id", "texto"), ("behavior", "texto"), ("n", "inteiro"), ("person_id", "texto"),
         ("team_id_at_time", "texto"), ("day", "data"), ("dimension", "texto"), ("verdict", "texto"),
         ("na_reason", "texto"), ("clause_id", "texto"), ("event_ref", "texto"), ("step", "inteiro"),
         ("guided", "logico"), ("judged_by", "texto"), ("evidence", "texto"), ("rationale", "texto"),
         ("loaded_at", "data_hora")),
        ("conversation_id", "behavior", "n")),
    "person_level": (
        (("person_id", "texto"), ("computed_on", "data"), ("observed_level", "inteiro"), ("sample_status", "texto"),
         ("conversations_in_window", "inteiro"), ("rule_version", "texto"), ("catalog_version", "texto"),
         ("team_id_at_time", "texto"), ("loaded_at", "data_hora")),
        ("person_id", "computed_on")),
    # os agregados da empresa (3c, `agregados.py`): sem pessoa, já com os grupos juntos e as células suprimidas
    "company_behavior_practice": (
        (("group_type", "texto"), ("group_code", "texto"), ("item_type", "texto"), ("item", "texto"), ("month", "data"),
         ("window_start", "data"), ("catalog_version", "texto"), ("measurement_status", "texto"),
         ("eligible_people", "texto"), ("practicing_people", "texto"), ("practice_rate", "inteiro"),
         ("capped_triggers", "inteiro"), ("capped_practiced", "inteiro"), ("guided", "inteiro"),
         ("suppressed", "logico"), ("suppression_reason", "texto"), ("written_at", "data_hora")),
        ("group_type", "group_code", "item_type", "item", "month")),
    "company_level": (
        (("group_type", "texto"), ("group_code", "texto"), ("level_band", "texto"), ("month", "data"),
         ("people", "texto"), ("reassessed_quarter", "texto"), ("moved_up_quarter", "inteiro"),
         ("suppressed", "logico"), ("suppression_reason", "texto"), ("rule_version", "texto"),
         ("written_at", "data_hora")),
        ("group_type", "group_code", "level_band", "month")),
    "company_coverage": (
        (("group_type", "texto"), ("group_code", "texto"), ("month", "data"), ("window_start", "data"),
         ("people_in_roster", "texto"), ("people_observed", "texto"), ("judged_coverage", "inteiro"),
         ("unreliable", "inteiro"), ("sources", "texto"), ("guided", "inteiro"), ("suppressed", "logico"),
         ("written_at", "data_hora")),
        ("group_type", "group_code", "month")),
    "company_training_focus": (
        (("focus_id", "texto"), ("team_id", "texto"), ("focus_type", "texto"), ("target_type", "texto"),
         ("target", "texto"), ("starts_on", "data"), ("ends_on", "data"), ("status", "texto"), ("origin", "texto"),
         ("written_at", "data_hora")),
        ("focus_id", "team_id")),
    "load_state": (
        (("source", "texto"), ("mark", "texto"), ("rows_loaded", "inteiro"), ("rows_rejected", "inteiro"),
         ("loaded_at", "data_hora")),
        ("source",)),
    "load_rejected": (
        (("source", "texto"), ("mark", "texto"), ("line", "inteiro"), ("reason", "texto"),
         ("loaded_at", "data_hora")),
        ("source", "mark", "line")),
    # o controle da 3b (§6.4). Prova do apagar, sem de quem era; `purge_by` é a estimativa de quando o histórico
    # da plataforma deixa de ter as linhas, e `purge_confirmed_at`, a prova (B2 e B2-b da 7a); `rows_deleted_at`
    # só sai depois de todos os DELETE do pedido, e sem ela não há confirmação (B5)
    "deletion_log": (
        (("request_id", "texto"), ("requested_on", "data"), ("executed_at", "data_hora"), ("affected_tables", "texto"),
         ("rows_deleted_at", "data_hora"), ("purge_by", "data_hora"), ("purge_confirmed_at", "data_hora")),
        ("request_id",)),
    # cada leitura do individual pelo time de enablement, gravada antes de ler
    "individual_access_log": (
        (("access_id", "texto"), ("person_id", "texto"), ("reader_role", "texto"), ("reader_ref", "texto"),
         ("reason", "texto"), ("request_ref", "texto"), ("tables_read", "texto"), ("accessed_at", "data_hora")),
        ("access_id",)),
    # o custo do mês, sem pessoa e sem rodada (D106, X5 e Y1 da 7a; `custo_rodada.py`). As colunas de custo são as do
    # `monitoramento/custo.py` (COLUNAS), na mesma ordem, com os nomes da `custo_rodada.COLUNA_DA_TABELA`
    "load_cost": (
        (("loaded_at", "data_hora"), ("month", "data"), ("stage", "texto"),
         ("usage_origin", "texto"), ("people", "texto"), ("late", "logico"),
         ("conversations", "inteiro"), ("excluded_by_cap", "inteiro"), ("excluded_by_budget", "inteiro"),
         ("model", "texto"), ("input_tokens", "inteiro"), ("output_tokens", "inteiro"),
         ("cache_read_tokens", "inteiro"), ("cache_write_5m_tokens", "inteiro"),
         ("cache_write_1h_tokens", "inteiro"), ("cost_usd", "decimal"), ("input_cost_brl", "decimal"),
         ("output_cost_brl", "decimal"), ("cache_read_cost_brl", "decimal"), ("cache_write_cost_brl", "decimal"),
         ("cost_brl", "decimal"), ("cache_savings_usd", "decimal"), ("cache_savings_brl", "decimal"),
         ("price_version", "inteiro"), ("exchange_rate", "decimal"), ("source_cost_usd", "decimal"),
         ("differs_from_source", "logico")),
        ("month", "stage", "model")),
    # a descoberta (3e, `descoberta.py`; D108). O que o time de enablement lê: o behavior novo publicado e as variações
    # dele, sem pessoa nem conversa (E1). As colunas são as de `descoberta.COLUNAS_BEHAVIOR_NOVO`
    "new_behavior": (
        (("new_behavior_id", "texto"), ("published_as", "texto"), ("title", "texto"), ("description", "texto"),
         ("side", "texto"), ("status", "texto"), ("catalog_behavior", "texto"), ("risk_type", "texto"),
         ("risk_level", "texto"), ("sampled_occurrences", "inteiro"), ("signal_occurrences", "inteiro"),
         ("good_occurrences", "inteiro"), ("risky_occurrences", "inteiro"),
         ("critical_variations", "inteiro"), ("closing_occurrences", "inteiro"),
         ("closing_good_occurrences", "inteiro"), ("closing_risky_occurrences", "inteiro"),
         ("distinct_people", "texto"), ("distinct_teams", "texto"), ("first_month", "data"),
         ("since_month", "data"), ("last_month", "data"), ("decision_reason", "texto"), ("decided_on", "data"),
         ("in_review_since", "data")),
        ("new_behavior_id",)),
    # D122 e a junção de 2026-11-25 (a variante e a forma numa tabela só): uma linha por variação e por recorte (cada
    # mês e a janela), com a descrição, o lado, o risco e a contagem já com a supressão (`descoberta.contar_variacoes`).
    # Sem pessoa, área, time nem `event_ref`. As colunas são as de `descoberta.COLUNAS_VARIACAO`
    "new_behavior_variation": (
        (("new_behavior_id", "texto"), ("variation_id", "texto"), ("slice", "texto"), ("month", "data"),
         ("relation", "texto"), ("title", "texto"), ("description", "texto"), ("side", "texto"),
         ("risk_type", "texto"), ("first_month", "data"), ("fit_reason", "texto"), ("discovery_version", "texto"),
         ("sampled_occurrences", "inteiro"), ("pct_of_new_behavior", "inteiro"), ("distinct_people", "texto"),
         ("suppressed", "logico"), ("suppression_reason", "texto")),
        ("new_behavior_id", "variation_id", "slice", "month")),
    # individual (E1): a pessoa e a conversa de cada candidato; só a consulta individual a lê. D118 (decisão do
    # produto, em continuidade à D117): o time no dia da conversa e o trecho que sustenta o padrão, com o porquê curto
    "new_behavior_observation": (
        (("variation_id", "texto"), ("conversation_id", "texto"), ("new_behavior_id", "texto"), ("person_id", "texto"),
         ("team_id_at_time", "texto"), ("reason", "texto"), ("event_refs", "texto"), ("day", "data"),
         ("evidence", "texto"), ("rationale", "texto"), ("loaded_at", "data_hora")),
        ("variation_id", "conversation_id")),
}
# D117 e D118: as tabelas com os dois textos (`evidence`, `rationale`), que vencem pela `retencao.textos_dias`
TABELAS_COM_TEXTO = ("person_behavior_observation", "new_behavior_observation")
CAMPOS_DE_TEXTO = ("evidence", "rationale")
# a chave `textos_individuais` desligada (fase 5): o `limpar_textos` com este dia alcança todas as linhas
TODOS_OS_TEXTOS = "9999-12-31"


def sem_textos(linhas: list[dict]) -> int:
    """A chave `textos_individuais` desligada: a `evidence` e a `rationale` de cada linha saem nulas. Muda as
    linhas e devolve quantos textos tirou (só a contagem)."""
    n = 0
    for l in linhas:
        for campo in CAMPOS_DE_TEXTO:
            n += l.get(campo) is not None
            l[campo] = None
    return n
INDIVIDUAIS = ("person", "judged_conversation", "person_behavior_observation", "person_level")
# E1 da 7a: a observação da descoberta é individual, no regime da `judged_conversation` (semântica em
# `individuais.json`)
INDIVIDUAIS_DESCOBERTA = ("new_behavior_observation",)
# o que o time de enablement lê da descoberta (`descoberta.json`)
DESCOBERTA = ("new_behavior", "new_behavior_variation")
AGREGADOS = ("behavior_catalog", "company_behavior_practice", "company_level", "company_coverage",
             "company_training_focus")
# as tabelas da empresa (3c): nenhuma tem `person_id`
DA_EMPRESA = AGREGADOS[1:]
# fase 7 ("limpar e atrasar"): as tabelas sem `person_id` cuja conta inclui a pessoa (a descoberta e os agregados com
# mês). O apagar limpa o histórico delas na hora e as põe no registro (o `limpar_pendentes` segue limpando até a
# confirmação); o job limpa o histórico delas em toda rodada, para a versão de antes de cada publicação sumir com a
# retenção. A conta de agora só muda na publicação seguinte (`job.meses_a_publicar`)
DERIVADAS_DA_PESSOA = DESCOBERTA + ("company_behavior_practice", "company_level", "company_coverage")
# os agregados que têm `month` (os que `meses_dos_agregados` lê)
COM_MES = ("company_behavior_practice", "company_level", "company_coverage")
CONTROLE = ("load_state", "load_rejected", "deletion_log", "individual_access_log", "load_cost")
# o registro das leituras do individual
ACESSOS = "individual_access_log"
# o apagar (§6.4): as tabelas onde ele procura a pessoa. N8 da 7a: toda tabela com `person_id` tem de estar aqui (há
# teste); no registro de acessos, o `person_id` vira nulo em vez de a linha sair (B1)
DO_APAGAR = INDIVIDUAIS + INDIVIDUAIS_DESCOBERTA + (ACESSOS,)
# as colunas de uma versão anterior da carga: a tabela assim é nossa, e recriar é com o OK do admin. Os nomes em
# inglês (2026-11-25) começam sem versão anterior: as tabelas de antes têm outros nomes e não se misturam com estas
# (recriá-las, e apagar as de antes, é na fase 8, com o OK do dono do produto)
VERSOES_ANTERIORES: dict = {}
# D116: as versões de antes da anterior, também nossas (uma tabela pode ter passado por mais de uma)
VERSOES_MAIS_ANTIGAS: dict = {}


def de_versao_anterior(nome: str, colunas) -> bool:
    """As colunas são as de uma versão anterior da carga (`VERSOES_ANTERIORES` ou `VERSOES_MAIS_ANTIGAS`)?"""
    tem = tuple(colunas)
    return tem == VERSOES_ANTERIORES.get(nome) or tem in VERSOES_MAIS_ANTIGAS.get(nome, ())
# a consulta individual (§6.4, §6.6 revista): o motivo único e as tabelas que se podem pedir
MOTIVO_CONSULTA = "contestacao_a_pedido"
TABELAS_CONSULTA = ("person", "judged_conversation", "person_behavior_observation", "person_level",
                    "new_behavior_observation")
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
    """({lógico: linhas} de `person`, `judged_conversation` e `person_behavior_observation`, [{line, reason}]) de um
    `consolidado-pessoa/1`. Só a ocorrência confirmada vai a `person_behavior_observation`; a não confirmada sai calada
    (não é erro). O catálogo entra à parte (`job.py`); aqui, `catalogo` (a lista do `catalogo.carregar`) só confere o
    behavior de cada ocorrência (C3). `fonte` vai para `judged_conversation.load_source`: a fonte substitui o que
    trouxe antes (C1). Aqui o consolidado (com os nomes do contrato, em português) vira as linhas das tabelas (com os
    nomes em inglês).

    `no_cadastro` ({pessoa_id: time_id}, 3b) é o cadastro: a conversa de quem não está nele é recusada
    (`fora_do_cadastro`, sem valor), o time vem dele, e `person` sai vazia (quem grava a pessoa é o cadastro). O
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
        pessoas[c["pessoa_id"]] = {"person_id": c["pessoa_id"], "team_id": time_id, "observed_since": None,
                                   "roster_origin": "sintetico" if sint else "teste_r2",
                                   "updated_at": carregado_em}
        julgadas.append({
            "conversation_id": c["conversa_id"], "person_id": c["pessoa_id"], "team_id_at_time": time_id,
            "source_type": c["fonte_tipo"], "adapter": c.get("adaptador"), "surface": c["superficie"],
            "bep_context": c["contexto_bep"], "rung": c["degrau"], "source_level": c.get("nivel_fonte"),
            "day": c["dia"], "language": c.get("idioma"), "status": c["estado"], "events": c["eventos"],
            "triggered_dimensions": ",".join(c["dimensoes_com_gatilho"]), "judges": c["juizes"],
            "judged_at": c["julgado_em"], "judge_version": c["versao_juiz"], "catalog_version": c["versao_catalogo"],
            "load_source": fonte, "loaded_at": carregado_em})
    for i, o in enumerate(consolidado, 1):
        if i in recusa or o["tipo"] != "ocorrencia" or not o["confirmada"]:
            continue
        c = pessoas[o["pessoa_id"]]
        ocorrencias.append({
            "conversation_id": o["conversa_id"], "behavior": o["behavior"], "n": o["n"], "person_id": o["pessoa_id"],
            "team_id_at_time": c["team_id"], "day": conversas[o["conversa_id"]]["dia"], "dimension": o["dimensao"],
            "verdict": VEREDITO_DA_TABELA[o["veredito"]], "na_reason": o.get("motivo_na"),
            "clause_id": o.get("clausula_id"), "event_ref": o["ref"], "step": o["etapa"], "guided": o["conduzida"],
            "judged_by": o.get("julgado_por"), "evidence": o.get("evidencia"),
            "rationale": o.get("justificativa"), "loaded_at": carregado_em})
    if no_cadastro is not None:
        pessoas = {}
    dados = {"person": sorted(pessoas.values(), key=lambda p: p["person_id"]), "judged_conversation": julgadas,
             "person_behavior_observation": ocorrencias}
    return dados, [{"line": i, "reason": m} for i, m in sorted(recusa.items())]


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
        `purge_confirmed_at`."""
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
        """As linhas de `deletion_log` sem `purge_confirmed_at`."""
        raise NotImplementedError

    def confirmar_expurgo(self, pedido_ids: list[str], em: str) -> None:
        """Grava `purge_confirmed_at` = `em` nesses pedidos."""
        raise NotImplementedError

    def limpar_pendentes(self, agora: str, pedidos_no_cadastro=()) -> dict:
        """B2-b.2: a limpeza segue o registro do apagar, e não o cadastro. Enquanto houver pedido sem
        `purge_confirmed_at`, toda rodada limpa o histórico das tabelas afetadas, e confirma o pedido cuja
        retenção já passou desde que as linhas saíram: a limpeza desta rodada é a que tira as linhas dele. A carga
        parada só atrasa a confirmação; ela não acontece antes.

        B5 da 7a: só se confirma o pedido com `rows_deleted_at` (todos os DELETE terminaram). O pedido sem ela e
        fora de `pedidos_no_cadastro` (os `request_id` do cadastro desta rodada, que refaz o apagar) não tem como
        terminar: sai como `exclusao_incompleta`, uma contagem, e o job sai falho. Com `pedidos_no_cadastro` None (o
        cadastro não se leu nesta rodada), não se sabe quem saiu, e nada é contado."""
        pendentes = self.pendentes_de_expurgo()
        if not pendentes:
            return {"pendentes": 0, "confirmados": 0}
        tabelas = sorted({t for p in pendentes for t in str(p["affected_tables"] or "").split(",") if t})
        self.limpar_historico(tabelas)
        horas = self.retencao_horas(tabelas)
        limite = contrato.instante_utc(agora) - timedelta(hours=horas)
        prontos = sorted(p["request_id"] for p in pendentes if p.get("rows_deleted_at")
                         and contrato.instante_utc(p["rows_deleted_at"]) <= limite)
        if prontos:
            self.confirmar_expurgo(prontos, agora)
        resumo = {"pendentes": len(pendentes) - len(prontos), "confirmados": len(prontos), "retencao_horas": horas}
        no_cadastro = None if pedidos_no_cadastro is None else set(pedidos_no_cadastro)
        incompletos = [] if no_cadastro is None else [p for p in pendentes if not p.get("rows_deleted_at")
                                                      and p["request_id"] not in no_cadastro]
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
        """As linhas de `person` do cadastro, por `MERGE`."""
        raise NotImplementedError

    def apagar_pessoas(self, pedidos: list[dict], executado_em: str) -> int:
        """O apagar (§5.2): `pedidos` = [{pessoa_id, pedido_id, pedido_em}]. Tira as linhas dessas pessoas das quatro
        individuais, também as de rodadas anteriores, e troca o `person_id` por nulo em
        `individual_access_log`, que fica como prova de auditoria (B1 da 7a).
        O registro em `deletion_log` (`request_id`, `requested_on`, `executed_at`, as tabelas afetadas,
        `purge_by`, `purge_confirmed_at`), sem o `person_id`, sai **antes** de apagar, para o pedido que achou
        alguma coisa e ainda não tem linha (N1: o `request_id` é determinístico, e a retomada acha a exclusão pela
        metade). Depois de todos os DELETE e do UPDATE do pedido, o registro ganha `rows_deleted_at` (B5); o
        pedido que não acha mais nada e tem o registro sem ela (caiu entre o último DELETE e essa marca) também a
        ganha. Com histórico, termina pela limpeza dele (`limpar_historico`) e deixa a confirmação para o
        `limpar_pendentes`; sem histórico, confirma no ato. Devolve quantos pedidos registrou agora. Rodar de novo não
        acha nada e não registra."""
        raise NotImplementedError

    def individuais(self) -> dict[str, list[dict]]:
        """{`person`, `judged_conversation`, `person_behavior_observation`}: todas as linhas, para os agregados
        (3c)."""
        raise NotImplementedError

    def gravar_agregados(self, meses: list[str], dados: dict[str, list[dict]]) -> None:
        """Troca, nas tabelas da empresa, as linhas dos `meses` (`month`) pelas de `dados`; a
        `company_training_focus`, que não tem mês, é trocada inteira quando vem."""
        raise NotImplementedError

    def meses_dos_agregados(self) -> list[str]:
        """Os `month` (AAAA-MM-DD) que as tabelas da empresa com mês (`COM_MES`) já têm, sem repetir, em ordem."""
        raise NotImplementedError

    def julgadas(self, conversa_ids: list[str]) -> dict[str, tuple]:
        """{conversation_id: (judge_version, catalog_version)} das que já estão em `judged_conversation`."""
        raise NotImplementedError

    def registrar_acesso(self, linha: dict) -> None:
        """Grava a linha em `individual_access_log`. Falha com `ErroDoDestino`."""
        raise NotImplementedError

    def acessos(self, pessoa_id: str) -> list[dict]:
        """As linhas de `individual_access_log` da pessoa, na ordem de `accessed_at`."""
        raise NotImplementedError

    def ler_individual(self, pessoa_id: str, tabelas: list[str]) -> dict[str, list[dict]]:
        """As linhas da pessoa em cada tabela pedida, só de `TABELAS_CONSULTA` (`tabelas_da_consulta`)."""
        raise NotImplementedError

    def gravar_custo(self, linhas: list[dict]) -> None:
        """As linhas de `load_cost`, por `MERGE`."""
        raise NotImplementedError

    def ocorrencias(self, pessoas: list[str]) -> list[dict]:
        raise NotImplementedError

    def conversas(self, pessoas: list[str]) -> list[dict]:
        """[{person_id, conversation_id, day}] de `judged_conversation` das pessoas pedidas: a janela do nível
        observado conta por aqui, também a conversa sem ocorrência confirmada."""
        raise NotImplementedError

    def gravar_nivel(self, linhas: list[dict]) -> None:
        raise NotImplementedError

    def limpar_textos(self, antes_de: str) -> int:
        """D117 e D118: a retenção dos dois textos das `TABELAS_COM_TEXTO`. Põe nulos a `evidence` e a
        `rationale` das linhas com `day` anterior a `antes_de` (AAAA-MM-DD) que ainda têm texto, e devolve quantas
        mudou, somando as tabelas. A linha fica. Com histórico na plataforma, o texto antigo some dele no
        `limpar_historico`."""
        raise NotImplementedError

    # ---- 3e: a descoberta

    def gravar_ocorrencias_descoberta(self, linhas: list[dict]) -> None:
        """As linhas de `new_behavior_observation`, por `MERGE`."""
        raise NotImplementedError

    def ocorrencias_descoberta(self) -> list[dict]:
        """Todas as linhas de `new_behavior_observation`. Só o job as lê, para recontar; o time de enablement, nunca
        (E1)."""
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

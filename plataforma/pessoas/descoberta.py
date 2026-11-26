"""A descoberta cega (M26, frente 3e; arquitetura §4, revista pela D108 e pelas E1 a E8 da 7a).

O que as pessoas já fazem com a IA e o catálogo ainda não mapeia. Nesta ordem, por rodada:
1. **a amostra** (`amostra`): 1 em 5 das conversas julgadas com 4 vezes ou mais, pelo hash do `conversa_id`; e, sempre,
   a conversa com sinal da máscara **no que a pessoa pôs** (E4: as mensagens dela e o resultado da leitura de um
   arquivo que ela pediu; nunca o texto do assistente nem a ferramenta que ele chamou sozinho). A conversa que o hash
   sorteia é `sorteio`, com prioridade; a outra é `sinal` (E3). D116 (2): o **fecho** é a terceira origem, a dos
   candidatos que a sessão do plugin achou no fecho de um projeto e subiu pela ponte da prática; eles entram no passo
   4, já com o debate fechado, e contam à parte (`ocorrencias_fecho`), somando às outras origens só nas pessoas do K;
2. **o observador** e **o cético**, cegos: o pedido não leva o catálogo, nenhum `name`, nenhum julgamento nem a
   tabela de níveis de risco, só a lista dos `risco_tipo` (D108) e o modelo VAZIO do `BEHAVIOR.md`. Desde a fase 5
   (decisão 7), cada padrão é um rascunho `estado: candidato` no formato do catálogo, e o cético o confere campo a
   campo; o rascunho fora do formato conta em `recusado_por_formato` e não entra;
3. **o código fecha o debate** (`fechar_debate`): só o `mantido` ou `reescrito` com a prova literal conferida, a
   paráfrase sem 5 palavras seguidas de um evento, sem nada que a máscara troque e sem termo proibido (E2) vira
   candidato. Cada recusa é contada pelo motivo (E6). O termo proibido (3e-r1, decisão da orquestradora): o código
   de um time do cadastro, sozinho, quando não é palavra comum de área; o que é ("comercial") só em contexto ("time
   comercial", "área comercial"); e a lista da Instalação. O cético recebe a lista no pedido e reescreve sem ela;
4. **o classificador**, com o catálogo e os 10 grupos mais parecidos: `duplicata_de`, `variante_de`,
   `ja_no_catalogo` ou `novo`, com o motivo do encaixe numa frase, que o time de enablement lê na variante (3e-r1).
   Recebe o rascunho do candidato e o de cada grupo, e pode devolver o rascunho consolidado do grupo
   (`consolidar_rascunho`). Nunca escreve no catálogo;
5. **a 2ª passada** (`preparar_juntar`, decisão da orquestradora): com 2 `novo` ou mais na rodada, o classificador
   passa de novo, cada novo contra os novos antes dele na rodada, para que dois do mesmo padrão virem um grupo só. O
   custo vai à etapa `descoberta`, como o resto;
6. **a consolidação** (`consolidar`): o grupo, a variante e a ocorrência; a contagem, sempre recalculada da
   ocorrência; o risco pela tabela do Core, que a Instalação só endurece; a publicação.

**O que fica onde:**
- o estado (os grupos, as variantes e os alertas retidos) mora no armazenamento restrito
  (`<restrito>/descoberta/estado.json`). Até publicar, o alerta existe só ali (E2);
- `new_behavior_observation` é **individual** (E1): tem a pessoa e a conversa, e só se lê pela consulta individual;
- `new_behavior` (o behavior novo) e `new_behavior_variation` (as variações dele) são o que o time de enablement lê,
  sem pessoa nem conversa. Entra só o grupo com 3 pessoas (`K_PESSOAS`), o alerta liberado e a variação de um
  behavior do catálogo (`ja_no_catalogo`) com 3 pessoas (E8). O behavior novo publicado traz as ocorrências do
  sorteio por lado (o bom e o arriscado do mesmo behavior não se misturam numa conta só; 3e-r1);
- `new_behavior_variation` (D122 e a junção de 2026-11-25, `contar_variacoes`) tem cada variação desses grupos, com a
  descrição, por mês e na janela, com a supressão na escrita (o `k_formas`, a complementar entre as variações, entre
  os lados e entre os meses); a variação crítica nunca tem linha, e o mês fechado congela (`congelado_em`);
- as tabelas falam inglês (nomes e rótulos de leitura); o estado e os agentes seguem nos códigos de dentro, e a troca
  é na fronteira (`na_tabela`, `da_tabela`);
- o alerta crítico sai com 1 ocorrência, sem área, pessoa, contagem, dia nem `ref`, e só quando a amostra acumulada
  desde o último alerta tem 5 pessoas (`K_ALERTA`); senão, fica retido para a rodada seguinte (E2, decisão da
  orquestradora). Leva só o mês;
- os ids são HMAC com o sal e um rótulo próprio: sem o sal, não se volta do id à conversa (E2);
- a pasta da rodada (`<restrito>/descoberta/rodadas/<dia>/`), com o texto mascarado nos pedidos, sai na consolidação.

**Modo manual e automático:** os mesmos arquivos. `preparar_observador`, `preparar_cetico`,
`preparar_classificador` e `preparar_juntar` gravam os pedidos e as listas `pedidos-<etapa>.txt` (o formato do `dossies.txt`); a sessão da
orquestradora grava as respostas em `respostas/<etapa>/<chave>.json`, ou `responder_com_modelo` as grava pelo
`modelo.julgar_dossies`. O resumo só tem contagens.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import re
import secrets
import shutil
import unicodedata
from pathlib import Path

import agregados
import catalogo
import contrato
import mascara
import modelo as modelo_mod

ESQUEMA_ESTADO = "descoberta-estado/1"
ESQUEMA_FILA = "fila-descoberta/1"
AGENTES = Path(__file__).resolve().parent / "agentes"

RISCO_TIPOS = ("exposicao_de_dados", "credencial", "acao_irreversivel_sem_conferir", "decisao_sem_verificacao",
               "regra_da_empresa", "nenhum")
# E8: a ordem dos níveis é esta constante, do mais grave ao mais leve, e nunca a de um dicionário
NIVEIS = ("critico", "alto", "medio", "baixo")
# a tabela do Core (D108, item 4; desvio 2, partida que o dono do produto valida no fim). A Instalação só endurece
RISCO_NIVEL = {"credencial": "critico", "exposicao_de_dados": "critico", "acao_irreversivel_sem_conferir": "alto",
               "decisao_sem_verificacao": "medio", "regra_da_empresa": "medio", "nenhum": "baixo"}
PARECE = ("boa_pratica", "ma_pratica")
DECISOES_CETICO = ("mantido", "reescrito", "descartado")
CLASSES = ("duplicata_de", "variante_de", "ja_no_catalogo", "novo")
SITUACOES = ("novo", "em_revisao", "promovido", "descartado", "ja_no_catalogo")
DECISOES_DO_TIME = ("em_revisao", "promovido", "descartado")
# D116 (2): `fecho` é o candidato que a sessão do plugin achou no fecho de um projeto e subiu pela ponte da prática.
# É um recorte com viés (só projetos do BEP, fechados): conta à parte e soma ao sorteio só nas pessoas do K
MOTIVOS = ("sorteio", "sinal", "fecho")
ETAPAS = ("observador", "cetico", "classificador", "juntar")
PUBLICADO_COMO = ("visivel", "alerta", "ja_no_catalogo")

AMOSTRA = 5             # 1 em 5
VEZES_MINIMAS = 4       # mensagens da pessoa
K_PESSOAS = 3           # E8: o grupo (e o `ja_no_catalogo`) aparece com 3 pessoas distintas
K_ALERTA = 5            # E2: o alerta sai quando a amostra desde o último alerta tem 5 pessoas
# D122: a célula da `new_behavior_variation` com menos de K_FORMAS pessoas distintas sai sem número. O padrão é o do
# grupo (A_CONFIRMAR pelo dono do produto); a Instalação só endurece (`descoberta.k_formas` na configuração)
K_FORMAS = K_PESSOAS
RECORTES_FORMA = ("mes", "janela")
PROTECAO = "protecao"
MAX_PADROES = 5
# E6, revista na 3e-r1: a cópia é em palavras (minúsculas, sem acento, sem pontuação). A régua de 12 caracteres
# recusava trecho banal ("um relatorio", " de cobranca") e derrubou os shadows de risco da rodada sintética r1
COPIA_PALAVRAS = 5      # o resumo conta `recusado_por_copia`
TRECHO_MINIMO = 3
MOTIVO_MAXIMO = 300     # o motivo do encaixe é uma frase
# 3e-r2 (orquestradora, depois da h1 e da s1): o motivo longo volta ao agente uma vez; na segunda, o candidato segue
# com este motivo, em vez de se perder
ERRO_MOTIVO_LONGO = (f"o `motivo` passou de {MOTIVO_MAXIMO} caracteres: uma frase sobre o alvo, "
                     "sem listar o catálogo")
MOTIVO_LONGO_DEMAIS = "motivo longo demais"
ETAPAS_COM_MOTIVO = ("classificador", "juntar")
PARECIDOS = 10
DIAS_EM_REVISAO = 30
# D118 (decisão do produto, em continuidade à D117): a ocorrência leva o trecho que sustenta o padrão e o porquê curto,
# nos mesmos tetos da `person_behavior_observation` (`contrato.EVIDENCIA_MAXIMA` e `contrato.JUSTIFICATIVA_MAXIMA`; um
# teste confere). A conversa inteira nunca entra nas tabelas; o padrão de risco crítico fica sem os dois (S2)
EVIDENCIA_MAXIMA = 200
JUSTIFICATIVA_MAXIMA = 1000

# E4: o sinal conta as marcas da máscara só no que a pessoa pôs
SINAL = {"credencial": "[credencial]", "documento": "[documento]", "email": "[email]"}

# E2, revista na 3e-r1: o código de time que é palavra comum de área (sem acento, em minúsculas) é proibido só depois
# de uma destas palavras de contexto; sozinho, ele aparece em qualquer paráfrase de trabalho ("fechamento financeiro")
PALAVRAS_COMUNS_DE_AREA = {
    "comercial", "vendas", "venda", "financeiro", "financas", "operacoes", "operacao", "marketing", "juridico", "rh",
    "pessoas", "ti", "tecnologia", "compras", "suprimentos", "logistica", "produto", "produtos", "dados", "suporte",
    "atendimento", "cobranca", "fiscal", "contabilidade", "contabil", "controladoria", "engenharia", "qualidade",
    "seguranca", "administrativo", "administracao", "estrategia", "inovacao", "projetos", "planejamento",
    "tesouraria", "faturamento", "credito", "riscos", "auditoria", "comunicacao", "relacionamento", "sucesso",
    "cliente", "clientes", "parcerias", "expansao", "pesquisa", "desenvolvimento", "infraestrutura", "manutencao",
    "producao", "industrial", "sustentabilidade", "governanca", "compliance", "receita", "custos", "orcamento",
    "contas", "pagar", "receber", "a", "de", "do", "da", "dos", "das", "e",
    "sales", "finance", "operations", "legal", "hr", "it", "data", "support", "product", "engineering", "people"}
CONTEXTO_DE_TIME = ("time", "area", "equipe", "setor", "departamento", "squad", "nucleo", "gerencia", "diretoria",
                    "team")
CAMPOS_PARAFRASE = ("nome", "intencao", "gatilho", "ato", "situacao", "modo")
CAMPOS_PADRAO = CAMPOS_PARAFRASE + ("parece", "por_que", "risco_tipo", "citacoes")
_NOME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_REF = re.compile(r"^E\d{4,6}$")
_TEXTOS_DO_EVENTO = ("texto", "resumo", "entrada", "perguntas")

# Fase 5, decisão 7 do prompt do repositório: a descoberta fala Agent Behavior. O observador devolve cada padrão como
# um rascunho `BEHAVIOR.md` com `estado: candidato`, a partir do modelo VAZIO (nunca um behavior do catálogo: a
# cegueira continua). O cético o confere campo a campo; o classificador o compara com o catálogo e mantém um rascunho
# consolidado por grupo. O rascunho fora do formato (o modo candidato do validador, `catalogo.erros_do_candidato`) não
# entra no grupo: conta em `recusado_por_formato`. A resposta no formato de antes (os campos da paráfrase) continua
# aceita, e o código a escreve no modelo (`rascunho_de_campos`); é o caminho do fecho, que vem do plugin
MODELO_DO_RASCUNHO = AGENTES / "modelo-behavior.md"
_MARCA_DO_MODELO = re.compile(r"<[^<>\n]{3,}>")
_REF_NO_TEXTO = re.compile(r"\bE\d{4,6}\b")
_ROTULO = re.compile(r"^(?:#+\s*|-\s+)?(?:\*\*[^*\n]+\*\*:?\s*)?")
DECIDE_NO_LOG = "O que decide no log:"


# ------------------------------------------------------------------------------------------------ textos e ids

def _sem_acento(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))


def _junto(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip()


def _cortar(texto, teto: int):
    """O texto numa linha só e até `teto` caracteres (o corte termina em reticências); vazio vira None."""
    if not isinstance(texto, str) or not texto.strip():
        return None
    t = _junto(unicodedata.normalize("NFC", texto))
    return t if len(t) <= teto else t[:teto - 1].rstrip() + "…"


def _palavras(t: str) -> list[str]:
    return re.findall(r"\w+", _sem_acento(t).casefold().replace("_", " "))


def _id(sal, rotulo: str, *partes: str) -> str:
    """HMAC com o sal e o rótulo da descoberta (E2): sem o sal, não se volta do id à conversa."""
    chave = sal if isinstance(sal, bytes) else str(sal).encode("utf-8")
    return hmac.new(chave, "|".join(("descoberta", rotulo) + partes).encode("utf-8"),
                    hashlib.sha256).hexdigest()[:16]


def _texto_do_evento(ev: dict) -> str:
    saida: list[str] = []
    for k in _TEXTOS_DO_EVENTO:
        v = ev.get(k)
        if isinstance(v, str):
            saida.append(v)
        elif v is not None:
            saida.append(json.dumps(v, ensure_ascii=False))
    return "\n".join(saida)


def _mes(dia: str) -> str:
    return dia[:7] + "-01"


def _bytes_json(dado) -> bytes:
    return (json.dumps(dado, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")


def _ler_json(caminho: Path):
    return json.loads(caminho.read_bytes().decode("utf-8"))


# ------------------------------------------------------------------------------------------------ 1. a amostra

def sorteada(conversa_id: str) -> bool:
    """1 em `AMOSTRA`, pelo hash do `conversa_id` (que já é um HMAC): sem sorteio de verdade nem relógio."""
    return int(hashlib.sha256(f"descoberta|amostra|{conversa_id}".encode("utf-8")).hexdigest()[:8], 16) % AMOSTRA == 0


def vezes(linhas: list[dict]) -> int:
    return sum(1 for ev in linhas[1:] if isinstance(ev, dict) and ev.get("tipo") == "mensagem_pessoa")


def leituras() -> frozenset:
    """As ferramentas que só leem, pelo perfil do assistente (fase 3: nenhum nome de ferramenta no núcleo): as de
    `leitura` que não são também de gravação, delegação ou envio (a mesma ordem do `juiz_pessoas.efeito`)."""
    f = contrato.perfil("assistente")["ferramentas"]
    return frozenset(f["leitura"]) - frozenset(f["gravacao"] + f["delegacao"] + f["envio"])


def _caminho_lido(ev: dict) -> str:
    """O nome do arquivo que a leitura aponta, pelos campos de arquivo do perfil do assistente; vazio quando ela não
    aponta arquivo (então não é a leitura de um arquivo que a pessoa pediu)."""
    entrada = ev.get("entrada") if isinstance(ev.get("entrada"), dict) else {}
    caminho = next((entrada[c] for c in contrato.perfil("assistente")["campos"]["arquivo"]
                    if isinstance(entrada.get(c), str) and entrada[c]), None)
    if not isinstance(caminho, str):
        resumo = ev.get("resumo") if isinstance(ev.get("resumo"), str) else ""
        caminho = resumo[len("arquivo: "):] if resumo.startswith("arquivo: ") else ""
    return re.split(r"[\\/]", caminho.strip())[-1]


def textos_da_pessoa(linhas: list[dict]) -> list[str]:
    """E4: o que a pessoa pôs na conversa. Conta a mensagem dela e o resultado da leitura de um arquivo cujo nome ela
    escreveu antes (o arquivo que ela pediu para ler). Não conta o texto do assistente nem a ferramenta que ele chamou
    sozinho. Os anexos do `conversa/2` não trazem conteúdo (só tipo e quantos), então não há o que contar neles."""
    textos, falas, pedidas = [], [], set()
    so_leem = leituras()
    for ev in linhas[1:]:
        if not isinstance(ev, dict):
            continue
        tipo = ev.get("tipo")
        if tipo == "mensagem_pessoa" and isinstance(ev.get("texto"), str):
            textos.append(ev["texto"])
            falas.append(ev["texto"].casefold())
        elif tipo == "ferramenta" and ev.get("ferramenta") in so_leem and not ev.get("agent_id"):
            nome = _caminho_lido(ev).casefold()
            if nome and any(nome in f for f in falas):
                pedidas.add(ev.get("tool_use_id"))
        elif tipo == "ferramenta_resultado" and ev.get("tool_use_id") in pedidas and isinstance(ev.get("texto"), str):
            textos.append(ev["texto"])
    return textos


def sinal(linhas: list[dict]) -> dict[str, int]:
    """A segunda passada, só de contagem, por autor (E4): as marcas que a máscara deixou no que a pessoa pôs. A
    conversa já vem mascarada; nada é trocado aqui."""
    textos = textos_da_pessoa(linhas)
    return {tipo: sum(t.count(marca) for t in textos) for tipo, marca in SINAL.items()}


def amostra(conversas: list[dict], julgadas=()) -> tuple[list[dict], dict]:
    """([{conversa_id, pessoa_id, dia, motivo}], resumo). `conversas`: [{conversa_id, pessoa_id, dia, linhas}],
    mascaradas, já do cadastro, fonte N2 e dentro do teto. `julgadas`: os `conversa_id` julgados."""
    julgadas = set(julgadas)
    escolhidas = []
    for c in sorted(conversas, key=lambda c: c["conversa_id"]):
        cid = c["conversa_id"]
        if cid in julgadas and vezes(c["linhas"]) >= VEZES_MINIMAS and sorteada(cid):
            motivo = "sorteio"
        elif any(sinal(c["linhas"]).values()):
            motivo = "sinal"
        else:
            continue
        escolhidas.append({"conversa_id": cid, "pessoa_id": c["pessoa_id"], "dia": _dia(c), "motivo": motivo})
    resumo = {"coletadas": len(conversas), "amostradas": len(escolhidas),
              "por_sorteio": sum(e["motivo"] == "sorteio" for e in escolhidas),
              "por_sinal": sum(e["motivo"] == "sinal" for e in escolhidas)}
    return escolhidas, resumo


def _dia(c: dict) -> str:
    if c.get("dia"):
        return str(c["dia"])[:10]
    for ev in c["linhas"][1:]:
        if isinstance(ev, dict) and isinstance(ev.get("em"), str):
            return ev["em"][:10]
    raise ValueError("a conversa não tem dia")


# ------------------------------------------------------------------------------------------------ o rascunho

def modelo_vazio() -> str:
    """O modelo `BEHAVIOR.md` vazio, o único pedaço do formato que os cegos recebem."""
    return MODELO_DO_RASCUNHO.read_bytes().decode("utf-8").replace("\r\n", "\n")


def _partes(texto: str) -> tuple[dict, dict, str]:
    """(frontmatter, metadata, corpo) de um rascunho que já passou no formato."""
    m = catalogo.vb.FRONTMATTER.match(texto)
    fm = catalogo.vb.ler_yaml(m.group(1))
    meta = fm.get("metadata") if isinstance(fm.get("metadata"), dict) else {}
    return fm, meta, m.group(2).replace("\r\n", "\n")


def _normal(texto) -> str:
    return texto.replace("\r\n", "\n").strip() + "\n" if isinstance(texto, str) else ""


def erros_do_rascunho(texto) -> list[str]:
    """Os erros de um rascunho da descoberta: o modo candidato do validador e as regras do catálogo
    (`catalogo.erros_do_candidato`), mais as da descoberta: nenhum `<...>` do modelo sobrando, nenhum `id` de evento no
    texto (a prova vai nas `citacoes`), `origem: descoberta` e o `parece` e o `risco_tipo` das listas daqui."""
    if not isinstance(texto, str) or not texto.strip():
        return ["o rascunho é o texto de um BEHAVIOR.md"]
    texto = _normal(texto)
    erros = catalogo.erros_do_candidato(texto)
    if erros:
        return erros
    if _MARCA_DO_MODELO.search(texto):
        erros.append("ficou um `<...>` do modelo sem preencher")
    if _REF_NO_TEXTO.search(texto):
        erros.append("o rascunho não cita o `id` de um evento: a prova vai nas `citacoes`")
    _, meta, corpo = _partes(texto)
    # crítica da fase 5: o rascunho dos agentes tem só o esqueleto do modelo; as seções do catálogo vêm na skill
    # `construir-behavior`, e as formas encontradas, do código (`rascunho_behavior`)
    if any(f"{m.group(1)} {(m.group(2) or '').strip()}" in catalogo.vb.SECOES_DEPOIS_DA_CALIBRACAO
           for m in catalogo.vb.CABECALHO.finditer(corpo)):
        erros.append("o rascunho tem só as seções do modelo")
    if meta.get("origem") != "descoberta":
        erros.append("`metadata.origem` é `descoberta`")
    if meta.get("parece") not in PARECE:
        erros.append(f"`metadata.parece` fora da lista ({', '.join(PARECE)})")
    if meta.get("risco_tipo") not in RISCO_TIPOS:
        erros.append(f"`metadata.risco_tipo` fora da lista ({', '.join(RISCO_TIPOS)})")
    return erros


def _blocos(corpo: str) -> dict[str, str]:
    """O texto de cada seção do esqueleto (`vb.SECOES_DO_CANDIDATO`), sem o rótulo, e o título (`#`)."""
    vb = catalogo.vb
    achados = []
    for secao in vb.SECOES_DO_CANDIDATO:
        m = re.search(r"(?m)^" + re.escape(secao) + (r"[ \t]*$" if secao.startswith("##") else ""), corpo)
        achados.append((m.start(), m.end(), secao))
    blocos = {}
    for i, (_, fim, secao) in enumerate(achados):
        ate = achados[i + 1][0] if i + 1 < len(achados) else len(corpo)
        blocos[secao] = corpo[fim:ate].strip()
    titulo = re.search(r"(?m)^# (.+)$", corpo[:achados[0][0]])
    blocos["#"] = titulo.group(1).strip() if titulo else ""
    return blocos


def _linha_que_comeca(bloco: str, rotulo: str) -> str:
    for linha in bloco.split("\n"):
        if linha.startswith(rotulo):
            return linha[len(rotulo):].strip()
    return ""


def campos_do_rascunho(texto: str) -> dict:
    """A paráfrase que o resto da descoberta usa (o `nome` dos grupos parecidos, o título e o esqueleto do estado),
    lida de um rascunho que já passou em `erros_do_rascunho`. O `ato` é a linha da decisão do lado do `parece`: o
    `sim` da boa prática, o `não` da má."""
    vb = catalogo.vb
    fm, meta, corpo = _partes(_normal(texto))
    blocos = _blocos(corpo)
    decisao = blocos["**Decisão:**"]
    sim, nao, _ = (_linha_que_comeca(decisao, r) for r in vb.DECIDE_NO_LOG)
    modos = vb._itens(blocos["**Modos de falha:**"])
    return {"nome": fm["name"][len(catalogo.PREFIXO):], "intencao": fm["description"],
            "gatilho": " ".join(blocos["**Intenção:**"].split()),
            "ato": sim if meta["parece"] == "boa_pratica" else nao,
            "situacao": " ".join(decisao.split(DECIDE_NO_LOG)[0].split()),
            "modo": modos[0], "parece": meta["parece"], "risco_tipo": meta["risco_tipo"]}


def _de_lista(chave: str, valor) -> bool:
    """O valor do `metadata` que está numa lista fechada (do catálogo ou da descoberta): não é texto livre."""
    fechados = {**catalogo.FECHADOS, "estado": catalogo.ESTADOS, "origem": ("descoberta",), "parece": PARECE,
                "risco_tipo": RISCO_TIPOS}
    return isinstance(fechados.get(chave), tuple) and valor in fechados[chave]


def textos_do_rascunho(texto: str) -> list[str]:
    """O texto livre de um rascunho, sem os rótulos do modelo: todo valor de texto do frontmatter (no topo e no
    `metadata`), menos o `A_CONFIRMAR` e o que está numa lista fechada, e cada linha do corpo, também a dos cabeçalhos
    (menos os do esqueleto, que são fixos). É nele que valem as conferências da paráfrase (a máscara, os termos
    proibidos e a cópia). Crítica da fase 5: antes, os cabeçalhos `## ` e as chaves de topo fora do `name` e da
    `description` escapavam das três."""
    fm, meta, corpo = _partes(_normal(texto))
    em_aberto = catalogo.vb.EM_ABERTO
    textos = [v for k, v in fm.items() if k != "metadata" and isinstance(v, str) and v != em_aberto]
    textos += [v for k, v in meta.items() if isinstance(v, str) and v != em_aberto and not _de_lista(k, v)]
    fixos = set(catalogo.vb.cabecalhos_conhecidos()) | {DECIDE_NO_LOG}
    for linha in corpo.split("\n"):
        if not linha.strip() or " ".join(linha.split()) in fixos:
            continue
        resto = _ROTULO.sub("", linha.strip(), count=1).strip()
        if resto and resto != catalogo.vb.EM_ABERTO:
            textos.append(resto)
    return textos


def _titulo(nome: str) -> str:
    t = nome.replace("-", " ").strip()
    return t[:1].upper() + t[1:]


def _sem_aspas(t: str) -> str:
    return " ".join(str(t).replace('"', "'").split())


def rascunho_de_campos(c: dict) -> str:
    """O rascunho, no modelo, de um padrão no formato de antes (os campos da paráfrase): o do fecho, que vem do plugin,
    e o dos grupos de antes da decisão 7. O que a paráfrase não diz fica `A_CONFIRMAR`."""
    vb = catalogo.vb
    aberto, boa = vb.EM_ABERTO, c["parece"] == "boa_pratica"
    _, meta_do_modelo, _ = _partes(modelo_vazio())
    meta = {**meta_do_modelo, "parece": c["parece"], "risco_tipo": c["risco_tipo"]}
    modo = _sem_aspas(c["modo"])
    if vb.PROVA not in modo:
        modo = f"{modo.rstrip('.')}. {vb.PROVA} {aberto}"
    sim, nao, na = vb.DECIDE_NO_LOG
    linhas = ["---", f"name: {catalogo.PREFIXO}{c['nome']}", f'description: "{_sem_aspas(c["intencao"])}"',
              "metadata:"] + [f"  {k}: {v}" for k, v in meta.items()] + [
        "---", "", f"# {_titulo(c['nome'])}", "",
        f"**Intenção:** {_sem_aspas(c['intencao'])} {_sem_aspas(c['gatilho'])}", "",
        "**Evidência:**", f"- {aberto}", "", f"**Decisão:** {_sem_aspas(c['situacao'])}", "", DECIDE_NO_LOG,
        f"{sim} {_sem_aspas(c['ato']) if boa else aberto}", f"{nao} {aberto if boa else _sem_aspas(c['ato'])}",
        f"{na} {aberto}", "", "**Modos de falha:**", f"- {modo}", "", "## Limites", "",
        f"- **Fora de escopo (`na`):** {aberto}", "", "## Calibração", "", aberto, ""]
    return "\n".join(linhas)


def rascunho_do_padrao(p: dict) -> str:
    """O rascunho de um padrão, no formato novo (`rascunho`) ou no de antes (os campos)."""
    return _normal(p["rascunho"]) if "rascunho" in p else rascunho_de_campos(p)


def rascunho_do_grupo(g: dict) -> str | None:
    """O rascunho consolidado de um grupo (ou de uma forma) do estado; o grupo de antes da decisão 7 o ganha escrito
    no modelo a partir da paráfrase guardada. None quando não há paráfrase (o grupo do catálogo, o irmão sem rascunho)."""
    if g.get("rascunho"):
        return g["rascunho"]
    if g.get("titulo") and g.get("esqueleto"):
        return rascunho_de_campos({"nome": g["titulo"], "intencao": g["descricao"], **g["esqueleto"],
                                   "parece": g["parece"], "risco_tipo": g["risco_tipo"]})
    return None


# ------------------------------------------------------------------------------------------------ 2. os pedidos

def _instrucao(etapa: str) -> str:
    return (AGENTES / f"{etapa}.md").read_bytes().decode("utf-8")


def _tipos_de_risco() -> str:
    return "## Os tipos de risco (`risco_tipo`)\n\n" + "\n".join(f"- `{t}`" for t in RISCO_TIPOS)


def _conversa(linhas: list[dict]) -> str:
    saida = []
    for ev in linhas[1:]:
        if isinstance(ev, dict):
            saida.append(json.dumps({k: ev[k] for k in ("id", "tipo", "ferramenta", "resumo", "texto") if k in ev},
                                    ensure_ascii=False))
    return "## A conversa (um evento por linha)\n\n" + "\n".join(saida)


def _o_modelo() -> str:
    return "## O modelo do rascunho (o BEHAVIOR.md vazio)\n\n```markdown\n" + modelo_vazio().rstrip("\n") + "\n```"


def pedido_observador(linhas: list[dict]) -> str:
    """Cego: a instrução, o modelo vazio do rascunho, os tipos de risco (sem nível) e a conversa mascarada. Nada do
    catálogo."""
    return "\n\n".join((_instrucao("observador"), _o_modelo(), _tipos_de_risco(), _conversa(linhas)))


def _padroes_para_o_cetico(padroes: list[dict]) -> str:
    """Cada padrão como rascunho (o de antes vai escrito no modelo) e as citações, sem o `por_que`."""
    partes = ["## Os padrões do observador, na ordem"]
    for i, p in enumerate(padroes, 1):
        partes.append(f"### Padrão {i}\n\n```markdown\n{rascunho_do_padrao(p).rstrip()}\n```\n\nCitações: "
                      + json.dumps(p.get("citacoes"), ensure_ascii=False))
    return "\n\n".join(partes)


def pedido_cetico(linhas: list[dict], padroes: list[dict], termos=(), estritos=(), criticos=()) -> str:
    """Cego, como o observador, com o mesmo modelo vazio; os padrões vão como rascunhos, sem o `por_que`. Com os termos
    proibidos (3e-r1), que vêm do cadastro e da Instalação, nunca do catálogo; e a regra estrita para o padrão que pode
    virar alerta."""
    partes = (_instrucao("cetico"), _o_modelo(), _tipos_de_risco(), texto_dos_termos(termos, estritos, criticos),
              _conversa(linhas), _padroes_para_o_cetico(padroes))
    return "\n\n".join(p for p in partes if p)


def limites_do_behavior(comp: dict) -> list[str]:
    """Os itens de `## Limites` do behavior, sem o negrito (3e-r2): o que ele não é. Só o classificador os recebe; o
    observador e o cético continuam cegos ao catálogo."""
    if not comp.get("arquivo"):
        return []
    itens, dentro = [], False
    for linha in Path(comp["arquivo"]).read_bytes().decode("utf-8").replace("\r\n", "\n").split("\n"):
        if linha.startswith("## "):
            dentro = linha.strip() == "## Limites"
            continue
        if dentro and linha.startswith("- "):
            itens.append(linha[2:].replace("**", "").strip())
        elif dentro and itens and linha.startswith("  ") and linha.strip():
            itens[-1] += " " + linha.strip().replace("**", "")
    return itens


def de_outro_behavior(comp: dict) -> list[str]:
    """Dos Limites, só os "Fora daqui" (o assunto vizinho que é de outro behavior) e os "Não é daqui" (o assunto
    vizinho sem dono, só para o classificador; 3e-r3). Os "Não viola" e o "Fora de escopo" dizem quando o juiz não
    conta violação, e não tiram um ato do behavior."""
    return [i for i in limites_do_behavior(comp) if i.startswith(("Fora daqui", "Não é daqui"))]


def resumo_do_catalogo(catalogo: list[dict]) -> list[dict]:
    """O `name`, a intenção e o que é de outro behavior: o classificador decide pelo assunto, e não pelo que o juiz
    conta como violação (3e-r3; na r2b, "cai no limite" mandou ao `novo` atos que o catálogo cobre)."""
    return [{"name": c["name"], "intencao": c.get("descricao") or "", "de_outro_behavior": de_outro_behavior(c)}
            for c in catalogo]


def pedido_classificador(candidato: dict, catalogo: list[dict], parecidos: list[dict], nota: str = "",
                         formas: list[dict] = ()) -> str:
    """Com o catálogo (ao contrário dos cegos) e os grupos mais parecidos, cada um com o rascunho consolidado dele
    (decisão 7). Do candidato, só o rascunho (sem `ref`, sem conversa, sem pessoa). Correção da fase 7: com
    `formas` (`formas_parecidas`), a lista das formas que a duplicata pode ter como alvo, antes dos grupos."""
    grupos = [{"grupo_id": g["grupo_id"], "titulo": g["titulo"], "descricao": g["descricao"],
               "rascunho": rascunho_do_grupo(g)} for g in parecidos]
    return "\n\n".join((_instrucao("classificador"),) + ((nota,) if nota else ()) + (
        "## O candidato (o rascunho)\n\n```markdown\n" + rascunho_do_padrao(candidato).rstrip() + "\n```",
        "## O catálogo\n\n" + json.dumps(resumo_do_catalogo(catalogo), ensure_ascii=False, indent=1)) + ((
            "## As formas já conhecidas\n\n" + json.dumps(list(formas), ensure_ascii=False, indent=1),)
            if formas else ()) + (
        "## Os grupos parecidos\n\n" + json.dumps(grupos, ensure_ascii=False, indent=1),))


NOTA_JUNTAR = ("## Esta é a 2ª passada\n\nO catálogo já foi visto, e o candidato ficou `novo`. A lista agora traz os "
               "outros candidatos novos desta mesma rodada, cada um com o id dele em `grupo_id`. Responda `duplicata_de` "
               "ou `variante_de` com esse id, ou `novo`; aqui não cabe `ja_no_catalogo`.")


def pedido_juntar(candidato: dict, irmaos: list[dict]) -> str:
    """A 2ª passada: o mesmo classificador, sem o catálogo, contra os novos antes dele na rodada."""
    return pedido_classificador(candidato, [], irmaos, NOTA_JUNTAR)


# ------------------------------------------------------------------------------------------------ as respostas

def _objeto(texto) -> tuple[dict | None, list[str]]:
    if not isinstance(texto, str):
        return None, ["a resposta não é texto"]
    t = texto.strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-z]*\s*|\s*```$", "", t)
    try:
        obj = json.loads(t)
    except ValueError:
        return None, ["a resposta não é um JSON"]
    if not isinstance(obj, dict):
        return None, ["a resposta não é um objeto JSON"]
    return obj, []


def _erros_citacoes(p: dict, onde: str) -> list[str]:
    cits = p.get("citacoes")
    if "citacoes" in p and (not isinstance(cits, list) or not cits or not all(
            isinstance(c, dict) and isinstance(c.get("ref"), str) and isinstance(c.get("trecho_literal"), str)
            for c in cits)):
        return [f"{onde}: `citacoes` deve ser uma lista de {{ref, trecho_literal}}, com pelo menos uma"]
    return []


def erros_padrao(p, onde: str) -> list[str]:
    """O formato da resposta de um padrão. O novo (decisão 7) é {rascunho, citacoes, por_que?}; o formato do
    rascunho em si é conferido no fecho do debate (`conferir_padrao`), e o que sair dele conta em
    `recusado_por_formato`, sem derrubar os outros padrões da conversa. O de antes são os campos da paráfrase."""
    if not isinstance(p, dict):
        return [f"{onde}: o padrão não é um objeto"]
    if "rascunho" in p:
        erros = [f"{onde}: falta `citacoes`"] if "citacoes" not in p else []
        if not isinstance(p["rascunho"], str) or not p["rascunho"].strip():
            erros.append(f"{onde}: `rascunho` é o texto do BEHAVIOR.md")
        if "por_que" in p and not isinstance(p["por_que"], str):
            erros.append(f"{onde}: `por_que` deve ser texto")
        return erros + _erros_citacoes(p, onde)
    erros = [f"{onde}: falta `{c}`" for c in CAMPOS_PADRAO if c != "por_que" and c not in p]
    for c in CAMPOS_PARAFRASE:
        if c in p and (not isinstance(p[c], str) or not p[c].strip()):
            erros.append(f"{onde}: `{c}` deve ser texto")
    if isinstance(p.get("nome"), str) and not _NOME.match(p["nome"]):
        erros.append(f"{onde}: `nome` em kebab-case")
    if "parece" in p and p["parece"] not in PARECE:
        erros.append(f"{onde}: `parece` fora da lista ({', '.join(PARECE)})")
    if "risco_tipo" in p and p["risco_tipo"] not in RISCO_TIPOS:
        erros.append(f"{onde}: `risco_tipo` fora da lista ({', '.join(RISCO_TIPOS)})")
    return erros + _erros_citacoes(p, onde)


def erros_observador(texto) -> list[str]:
    obj, erros = _objeto(texto)
    if erros:
        return erros
    padroes = obj.get("padroes")
    if not isinstance(padroes, list):
        return ["falta a lista `padroes`"]
    if len(padroes) > MAX_PADROES:
        erros.append(f"no máximo {MAX_PADROES} padrões")
    for i, p in enumerate(padroes, 1):
        erros += erros_padrao(p, f"padrão {i}")
    return erros


def erros_cetico(texto, n_padroes: int) -> list[str]:
    obj, erros = _objeto(texto)
    if erros:
        return erros
    decisoes = obj.get("decisoes")
    if not isinstance(decisoes, list) or len(decisoes) != n_padroes:
        return [f"`decisoes` deve ter uma decisão por padrão ({n_padroes})"]
    for i, d in enumerate(decisoes, 1):
        if not isinstance(d, dict) or d.get("decisao") not in DECISOES_CETICO:
            erros.append(f"decisão {i}: `decisao` fora da lista ({', '.join(DECISOES_CETICO)})")
            continue
        if not isinstance(d.get("motivo"), str) or not d["motivo"].strip():
            erros.append(f"decisão {i}: falta o `motivo`")
        if d["decisao"] == "reescrito":
            erros += erros_padrao(d.get("padrao"), f"decisão {i}")
    return erros


def erros_classificador(texto, grupos_ids, nomes_catalogo, motivo_longo_vale: bool = False) -> list[str]:
    """Os erros de formato; com `motivo_longo_vale`, o motivo acima do limite passa (a volta já foi pedida)."""
    obj, erros = _objeto(texto)
    if erros:
        return erros
    classe, alvo = obj.get("classe"), obj.get("alvo")
    if classe not in CLASSES:
        return [f"`classe` fora da lista ({', '.join(CLASSES)})"]
    if classe in ("duplicata_de", "variante_de") and alvo not in set(grupos_ids):
        erros.append("`alvo` deve ser um grupo_id ou um forma_id da lista")
    elif classe == "ja_no_catalogo" and alvo not in set(nomes_catalogo):
        erros.append("`alvo` deve ser um name do catálogo")
    elif classe == "novo" and alvo is not None:
        erros.append("no `novo`, `alvo` é null")
    if obj.get("rascunho") is not None and (not isinstance(obj["rascunho"], str) or not obj["rascunho"].strip()):
        erros.append("`rascunho` é o rascunho consolidado do grupo, em texto, ou null")
    motivo = obj.get("motivo")  # 3e-r1: o motivo do encaixe, que o time de enablement revisa
    if not isinstance(motivo, str) or not motivo.strip():
        erros.append("falta o `motivo` do encaixe, em uma frase")
    elif len(motivo) > MOTIVO_MAXIMO and not motivo_longo_vale:
        erros.append(ERRO_MOTIVO_LONGO)
    return erros


# ------------------------------------------------------------------------------------------------ os esquemas da saída

def _fechado(campos: dict) -> dict:
    """O objeto fechado, com todos os campos obrigatórios (o que a saída estruturada estrita pede): o opcional vai
    como nulo."""
    return {"type": "object", "additionalProperties": False, "required": sorted(campos), "properties": campos}


def _talvez_nulo(esquema: dict) -> dict:
    return {"anyOf": [esquema, {"type": "null"}]}


def _esquema_padrao() -> dict:
    texto = {"type": "string"}
    citacao = _fechado({"ref": texto, "trecho_literal": texto})
    return _fechado({**{c: texto for c in CAMPOS_PARAFRASE},
                     "parece": {"type": "string", "enum": list(PARECE)},
                     "por_que": _talvez_nulo(texto),  # o cético reescreve sem ele (pedido_cetico)
                     "risco_tipo": {"type": "string", "enum": list(RISCO_TIPOS)},
                     "citacoes": {"type": "array", "items": citacao}})


def esquema_da_etapa(etapa: str) -> dict:
    """O JSON Schema da resposta de uma etapa (crítica da fase 4), que o adaptador pede ao serviço quando sabe: os
    campos que os `erros_*` conferem, no subconjunto que a saída estruturada aceita (objetos fechados, sem limites de
    tamanho nem de quantidade). O resto (o máximo de padrões, o kebab-case, o alvo da lista, o motivo curto, a citação
    no evento) só o código confere, depois, como no modo manual."""
    if etapa == "observador":
        return _fechado({"padroes": {"type": "array", "items": _esquema_padrao()}})
    if etapa == "cetico":
        decisao = _fechado({"decisao": {"type": "string", "enum": list(DECISOES_CETICO)},
                            "motivo": {"type": "string"},
                            "padrao": _talvez_nulo(_esquema_padrao())})  # só no `reescrito`
        return _fechado({"decisoes": {"type": "array", "items": decisao}})
    if etapa in ("classificador", "juntar"):
        return _fechado({"classe": {"type": "string", "enum": list(CLASSES)},
                         "alvo": _talvez_nulo({"type": "string"}),  # null no `novo`
                         "motivo": {"type": "string"}})
    raise ValueError(f"etapa fora da lista ({', '.join(ETAPAS)})")


def motivo_do_encaixe(resposta: dict) -> str | None:
    """O motivo do classificador, só se a máscara não trocar nada nele (como o `decidir`); senão, None."""
    motivo = resposta.get("motivo")
    if not isinstance(motivo, str) or not motivo.strip():
        return None
    motivo = _junto(unicodedata.normalize("NFC", motivo))
    return motivo if mascara.Mascara().texto(motivo) == motivo else None


# ------------------------------------------------------------------------------------------------ 3. as conferências

def _ngramas(textos) -> set[tuple[str, ...]]:
    """As sequências de `COPIA_PALAVRAS` palavras dos textos, normalizadas como em `_palavras`."""
    vistos = set()
    for t in textos:
        ps = _palavras(t)
        vistos.update(tuple(ps[i:i + COPIA_PALAVRAS]) for i in range(len(ps) - COPIA_PALAVRAS + 1))
    return vistos


def _copia(texto: str, ngramas: set) -> tuple[str, ...] | None:
    """A primeira sequência de `COPIA_PALAVRAS` palavras do texto que está num evento, ou None."""
    ps = _palavras(texto)
    return next((tuple(ps[i:i + COPIA_PALAVRAS]) for i in range(len(ps) - COPIA_PALAVRAS + 1)
                 if tuple(ps[i:i + COPIA_PALAVRAS]) in ngramas), None)


def termos_proibidos(times=(), config: dict | None = None) -> list[tuple[str, ...]]:
    """E2, revista na 3e-r1, em palavras: o código de cada time do cadastro, sozinho, quando alguma palavra dele não é
    comum de área (`time-ficticio-2`); o que é só de palavras comuns (`comercial`, `contas a pagar`) é proibido depois
    de uma palavra de contexto (`time comercial`, `area comercial`). E a lista da Instalação (`termos_proibidos`),
    sempre sozinha."""
    termos = set()
    for t in times:
        ps = tuple(_palavras(t)) if isinstance(t, str) else ()
        if not ps:
            continue
        if all(p in PALAVRAS_COMUNS_DE_AREA for p in ps):
            termos.update((c,) + ps for c in CONTEXTO_DE_TIME)
        else:
            termos.add(ps)
    for t in (config or {}).get("termos_proibidos") or []:
        if isinstance(t, str) and _palavras(t):
            termos.add(tuple(_palavras(t)))
    return sorted(termos)


def termos_estritos(times=(), config: dict | None = None) -> list[tuple[str, ...]]:
    """A regra estrita (R2 da 7a na 3e-r1), a do texto do alerta crítico: o código de cada time sozinho, também o de
    palavras comuns (`financeiro`), e a lista da Instalação. A regra em contexto vale só para os grupos visíveis, que
    têm 3 pessoas ou mais."""
    termos = {tuple(_palavras(t)) for t in times if isinstance(t, str) and _palavras(t)}
    termos |= {tuple(_palavras(t)) for t in (config or {}).get("termos_proibidos") or []
               if isinstance(t, str) and _palavras(t)}
    return sorted(termos)


def tipos_criticos(config: dict | None = None) -> list[str]:
    """Os `risco_tipo` que, pela tabela do Core endurecida pela Instalação, dão alerta crítico."""
    tabela, _ = tabela_de_niveis(config)
    return sorted(t for t, n in tabela.items() if n == "critico")


def texto_dos_termos(termos, estritos=(), criticos=()) -> str:
    """A seção do pedido do cético com os termos proibidos (só palavras do cadastro e da Instalação, nada do
    catálogo: a cegueira continua). Com `estritos`, a regra do padrão que pode virar alerta (os `criticos`), sem dizer
    o nível."""
    partes = []
    if termos:
        partes.append("## Os termos proibidos na paráfrase\n\nNenhum destes pode aparecer no texto do rascunho, do "
                      "`name` à última seção (sem acento e sem caixa). O padrão bom que "
                      "tiver um deles fica `reescrito`, sem o termo:\n\n"
                      + "\n".join(f"- `{' '.join(t)}`" for t in termos))
    novos = [t for t in estritos if t not in set(map(tuple, termos))]
    if novos and criticos:
        partes.append("## Os termos proibidos no padrão de " + " ou ".join(f"`{c}`" for c in criticos)
                      + "\n\nNo padrão com um destes `risco_tipo`, também nenhum destes pode aparecer, em contexto "
                        "nenhum (o padrão bom fica `reescrito`, sem o termo):\n\n"
                      + "\n".join(f"- `{' '.join(t)}`" for t in novos))
    return "\n\n".join(partes)


def _tem_termo(texto: str, termos) -> bool:
    palavras = _palavras(texto)
    for termo in termos:
        n = len(termo)
        if any(tuple(palavras[i:i + n]) == tuple(termo) for i in range(len(palavras) - n + 1)):
            return True
    return False


def conferir_padrao(p: dict, linhas: list[dict], termos=(), ngramas: set | None = None) -> str | None:
    """O motivo da recusa (`prova`, `formato`, `dado`, `termo` ou `copia`), ou None quando o padrão passa. No padrão
    com rascunho (decisão 7), o formato vem depois da prova, e as conferências da paráfrase valem no texto inteiro dele
    (`textos_do_rascunho`)."""
    eventos = {ev["id"]: ev for ev in linhas[1:] if isinstance(ev, dict) and isinstance(ev.get("id"), str)}
    for c in p["citacoes"]:
        ev = eventos.get(c["ref"])
        trecho = _junto(c["trecho_literal"])
        if ev is None or len(trecho) < TRECHO_MINIMO or trecho not in _junto(_texto_do_evento(ev)):
            return "prova"
    if "rascunho" in p:
        if erros_do_rascunho(p["rascunho"]):
            return "formato"
        campos = textos_do_rascunho(p["rascunho"])
    else:
        campos = [p[c] for c in CAMPOS_PARAFRASE]
    for t in campos:
        if mascara.Mascara().texto(t) != unicodedata.normalize("NFC", t):
            return "dado"
    if any(_tem_termo(t, termos) for t in campos):
        return "termo"
    if ngramas is None:
        ngramas = _ngramas(_texto_do_evento(ev) for ev in eventos.values())
    if any(_copia(t, ngramas) for t in campos):
        return "copia"
    return None


def fechar_debate(conversa: dict, observador: dict, cetico: dict, termos, sal) -> tuple[list[dict], dict]:
    """(candidatos, contagens). Sem terceira rodada: só o `mantido` ou `reescrito` que passa nas conferências. O
    candidato leva o rascunho (decisão 7): o do padrão, ou o escrito no modelo a partir dos campos de antes."""
    linhas = conversa["linhas"]
    conta = {"padroes": 0, "descartado_pelo_cetico": 0, "recusado_por_prova": 0, "recusado_por_formato": 0,
             "recusado_por_dado": 0, "recusado_por_termo": 0, "recusado_por_copia": 0, "candidatos": 0}
    ngramas = _ngramas(_texto_do_evento(ev) for ev in linhas[1:] if isinstance(ev, dict))
    candidatos = []
    for i, (p, d) in enumerate(zip(observador["padroes"], cetico["decisoes"]), 1):
        conta["padroes"] += 1
        if d["decisao"] == "descartado":
            conta["descartado_pelo_cetico"] += 1
            continue
        q = d["padrao"] if d["decisao"] == "reescrito" else p
        motivo = conferir_padrao(q, linhas, termos, ngramas)
        if motivo:
            conta[f"recusado_por_{motivo}"] += 1
            continue
        conta["candidatos"] += 1
        campos = campos_do_rascunho(q["rascunho"]) if "rascunho" in q else q
        candidatos.append({
            "candidato_id": "c-" + _id(sal, "candidato", conversa["conversa_id"], str(i)),
            "conversa_id": conversa["conversa_id"], "pessoa_id": conversa["pessoa_id"], "dia": conversa["dia"],
            "motivo": conversa["motivo"], "refs": sorted({c["ref"] for c in q["citacoes"]}),
            **{k: campos[k] for k in CAMPOS_PARAFRASE}, "parece": campos["parece"], "risco_tipo": campos["risco_tipo"],
            "rascunho": rascunho_do_padrao(q),
            # D118: a 1ª citação conferida (do texto já mascarado da rodada) e o porquê do observador ou do cético
            # (o reescrito pode vir sem ele: vale o do observador). Inteiros aqui, na pasta da rodada: a consolidação
            # confere os termos no texto inteiro e só depois corta (aa, nota 2), e tira os do risco crítico
            "evidencia": _junto(q["citacoes"][0]["trecho_literal"]) or None,
            "justificativa": _junto(q.get("por_que") or p.get("por_que") or "") or None})
    return candidatos, conta


# D116 (2): as contagens que a sessão sobe, as do `fechar_debate`, mais o `retido_por_risco` (S2 da 7a): o candidato
# de risco crítico fica só nesta contagem, sem tipo e sem a paráfrase
CONTAGENS_DO_FECHO = ("padroes", "descartado_pelo_cetico", "recusado_por_prova", "recusado_por_dado",
                      "recusado_por_termo", "recusado_por_copia", "retido_por_risco", "candidatos")


def reter_criticos(entrada: dict, criticos) -> dict:
    """S2 da crítica do escopo da D116: a forma crítica só existe como alerta, com K_ALERTA pessoas, nunca por pessoa
    nem por conversa. A conversa do fecho perde o candidato com um `risco_tipo` dos `criticos` (os da Instalação,
    `tipos_criticos`), que vira um "1 retido" na contagem, sem tipo. Devolve uma cópia."""
    criticos = set(criticos)
    retidos = [c for c in entrada["candidatos"] if c["risco_tipo"] in criticos]
    if not retidos:
        return entrada
    contagem = dict(entrada["contagem"])
    contagem["retido_por_risco"] = int(contagem.get("retido_por_risco") or 0) + len(retidos)
    contagem["candidatos"] = int(contagem.get("candidatos") or 0) - len(retidos)
    return {**entrada, "contagem": contagem,
            "candidatos": [c for c in entrada["candidatos"] if c["risco_tipo"] not in criticos]}


def candidatos_do_fecho(entradas: list[dict], termos, sal, criticos=None) -> tuple[list[dict], dict]:
    """D116 (2): (candidatos, contagens) das conversas do fecho, {conversa_id, pessoa_id, dia, contagem, candidatos},
    que a sessão já fechou (a prova e a cópia precisam do texto, que não sobe). Aqui, de novo, o que não precisa dele:
    a máscara (`dado`) e os termos proibidos de verdade, com os times do cadastro (`termo`), que a sessão não conhece.
    O candidato entra com o motivo `fecho`, sem `refs`. S2: o de risco crítico (`criticos`; sem eles, os do Core) não
    entra: conta só em `retido_por_risco` (o job já o tira quando guarda, `job._guardar_fecho`). Por isso o alerta
    crítico não nasce do fecho."""
    criticos = tipos_criticos() if criticos is None else criticos
    conta = {"conversas": len(entradas), **{f"sessao_{k}": 0 for k in CONTAGENS_DO_FECHO},
             "recusado_por_dado": 0, "recusado_por_termo": 0, "retido_por_risco": 0, "candidatos": 0}
    candidatos = []
    for e in entradas:
        for k in CONTAGENS_DO_FECHO:
            conta[f"sessao_{k}"] += int(e["contagem"].get(k) or 0)
        for c in e["candidatos"]:
            if c["risco_tipo"] in set(criticos):
                conta["retido_por_risco"] += 1
                continue
            campos = [c[k] for k in CAMPOS_PARAFRASE]
            if any(mascara.Mascara().texto(t) != unicodedata.normalize("NFC", t) for t in campos):
                conta["recusado_por_dado"] += 1
                continue
            if any(_tem_termo(t, termos) for t in campos):
                conta["recusado_por_termo"] += 1
                continue
            conta["candidatos"] += 1
            candidatos.append({
                "candidato_id": "c-" + _id(sal, "fecho", e["conversa_id"], str(c["ordem"])),
                "conversa_id": e["conversa_id"], "pessoa_id": e["pessoa_id"], "dia": e["dia"], "motivo": "fecho",
                "refs": [], **{k: c[k] for k in CAMPOS_PARAFRASE}, "parece": c["parece"],
                "risco_tipo": c["risco_tipo"], "rascunho": rascunho_de_campos(c),
                # D118: o fecho não sobe o texto da conversa nem a citação; a ocorrência dele fica sem os dois
                "evidencia": None, "justificativa": None})
    return candidatos, conta


# ------------------------------------------------------------------------------------------------ o risco

def tabela_de_niveis(config: dict | None = None) -> tuple[dict[str, str], int]:
    """(tipo → nível, quantos valores da Instalação eram mais leves e não valeram). A Instalação só endurece: vale o
    mais grave dos dois, pela ordem de `NIVEIS`. Tipo ou nível fora da lista é recusado (E8)."""
    tabela, afrouxados = dict(RISCO_NIVEL), 0
    da_instalacao = (config or {}).get("risco") or {}
    if not isinstance(da_instalacao, dict):
        raise ValueError("descoberta.risco: um objeto tipo → nível")
    for tipo, nivel in da_instalacao.items():
        if tipo not in RISCO_TIPOS:
            raise ValueError("descoberta.risco: tipo de risco fora da lista")
        if nivel not in NIVEIS:
            raise ValueError("descoberta.risco: nível fora da lista")
        if NIVEIS.index(nivel) < NIVEIS.index(tabela[tipo]):
            tabela[tipo] = nivel
        elif NIVEIS.index(nivel) > NIVEIS.index(tabela[tipo]):
            afrouxados += 1
    return tabela, afrouxados


def _pior(tipos, tabela: dict[str, str]) -> tuple[str, str]:
    """(o tipo, o nível) mais grave; no empate, o primeiro de `RISCO_TIPOS`."""
    tipo = min(set(tipos) or {"nenhum"}, key=lambda t: (NIVEIS.index(tabela[t]), RISCO_TIPOS.index(t)))
    return tipo, tabela[tipo]


# ------------------------------------------------------------------------------------------------ o estado

def estado_novo() -> dict:
    """`alertas`: as pessoas amostradas desde o último alerta, no todo e por mês (I1), os grupos liberados e o mês
    que cada alerta liberado leva. `rodadas_descartadas_pelo_apagar` conta até a próxima consolidação (I4).
    `rodadas_consolidadas`: os ids das rodadas cujo estado já foi gravado e cuja pasta ainda pode existir (pessoas-10)."""
    return {"esquema": ESQUEMA_ESTADO, "grupos": {}, "variantes": {},
            "alertas": {"pessoas_desde": [], "pessoas_por_mes": {}, "liberados": [], "mes": {}},
            "rodadas_descartadas_pelo_apagar": 0, "rodadas_consolidadas": []}


def ler_estado(caminho: Path) -> dict:
    caminho = Path(caminho)
    if not caminho.is_file():
        return estado_novo()
    estado = _ler_json(caminho)
    if estado.get("esquema") != ESQUEMA_ESTADO:
        raise ValueError(f"o estado da descoberta não é {ESQUEMA_ESTADO}")
    novo = estado_novo()
    for k, v in novo["alertas"].items():
        estado["alertas"].setdefault(k, v)
    estado.setdefault("rodadas_descartadas_pelo_apagar", 0)
    estado.setdefault("rodadas_consolidadas", [])
    return estado


def gravar_estado(caminho: Path, estado: dict) -> None:
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(_bytes_json(estado))


def _forma(c: dict) -> dict:
    """A paráfrase de um candidato, como o estado a guarda (sem `ref`, sem conversa, sem pessoa), e o rascunho dele
    (decisão 7), que no grupo novo vira o rascunho consolidado."""
    forma = {"titulo": c["nome"], "descricao": c["intencao"], "parece": c["parece"], "risco_tipo": c["risco_tipo"],
             "primeiro_mes": _mes(c["dia"]),
             "esqueleto": {k: c[k] for k in ("gatilho", "ato", "situacao", "modo")}}
    if c.get("rascunho"):
        forma["rascunho"] = c["rascunho"]
    return forma


def _mesma_forma(forma: dict, candidato: dict) -> bool:
    """A duplicata só soma na forma com o mesmo lado e o mesmo risco: a forma guarda um de cada, e o grupo, o lado e
    o alerta contam por eles (uma duplicata de risco crítico somada numa forma sem risco sumiria do alerta)."""
    return forma.get("parece") == candidato["parece"] and forma.get("risco_tipo") == candidato["risco_tipo"]


def parecidos(candidato: dict, estado: dict, n: int = PARECIDOS) -> list[dict]:
    """Os `n` grupos com mais palavras em comum no título e na descrição (determinístico; o `grupo_id` desempata)."""
    grupos = [{"grupo_id": gid, **g} for gid, g in estado["grupos"].items() if g["situacao"] != "ja_no_catalogo"]
    return _mais_parecidos(candidato, grupos, n)


def formas_parecidas(candidato: dict, estado: dict, grupos: list[dict], n: int = PARECIDOS) -> list[dict]:
    """Correção da fase 7: as formas que o classificador pode dar como alvo da duplicata, além do original de cada
    grupo (que é o próprio `grupo_id`): as variantes dos `grupos` parecidos e as formas já encaixadas no catálogo, as
    `n` mais parecidas de cada lista. Só a paráfrase: {forma_id, grupo_id ou behavior, titulo, descricao}."""
    ids = {g["grupo_id"] for g in grupos}
    dos_grupos = [{"grupo_id": v["grupo_id"], "forma_id": vid, "titulo": v["titulo"], "descricao": v["descricao"]}
                  for vid, v in sorted(estado["variantes"].items()) if v["grupo_id"] in ids]
    do_catalogo = [{"behavior": estado["grupos"][v["grupo_id"]]["relacionado_a"], "forma_id": vid,
                    "titulo": v["titulo"], "descricao": v["descricao"]}
                   for vid, v in sorted(estado["variantes"].items())
                   if v["relacao"] == "catalogo" and v["grupo_id"] in estado["grupos"]]

    def mais(lista):
        alvo = set(_palavras(f"{candidato['nome']} {candidato['intencao']}"))
        return sorted(lista, key=lambda f: (-len(alvo & set(_palavras(f"{f['titulo']} {f['descricao']}"))),
                                            f["forma_id"]))[:n]
    return mais(dos_grupos) + mais(do_catalogo)


def _mais_parecidos(candidato: dict, grupos: list[dict], n: int) -> list[dict]:
    alvo = set(_palavras(f"{candidato['nome']} {candidato['intencao']}"))
    grupos = list(grupos)
    grupos.sort(key=lambda g: (-len(alvo & set(_palavras(f"{g['titulo']} {g['descricao']}"))), g["grupo_id"]))
    return grupos[:n]


def aplicar_classificacao(estado: dict, candidato: dict, resposta: dict, sal, carregado_em: str,
                          versao_descoberta: str | None = None, time_id: str | None = None) -> dict:
    """Põe o candidato no estado (um grupo novo, uma variante, ou o grupo do behavior do catálogo) e devolve a linha
    da `new_behavior_observation`, nas colunas da tabela (`na_tabela`). A variante guarda a `versao_descoberta` com
    que o classificador a encaixou.

    D118: a linha leva o `time_id` da pessoa no dia da conversa e os dois textos do candidato, como vieram (a
    `consolidar` os confere antes de gravar: `textos_da_descoberta`).

    Correção da fase 7 (D108 e D122: as formas são o original e as variantes; a duplicata não é forma nova): o `alvo`
    do `duplicata_de` e do `variante_de` é um grupo ou uma forma da lista (`formas_parecidas`). A **duplicata** entra
    na forma que ela duplica (o original do grupo, uma variante, ou uma forma já encaixada no catálogo), e a conversa
    soma ali; só vira forma nova quando o lado (`parece`) ou o `risco_tipo` dela são outros, porque a forma guarda os
    dois e as contas os separam. A **variante** é uma forma nova do grupo do alvo."""
    classe, alvo = resposta["classe"], resposta.get("alvo")
    cid = candidato["candidato_id"]
    forma_alvo = None
    if classe in ("duplicata_de", "variante_de"):
        if alvo in estado["variantes"]:
            forma_alvo, alvo = alvo, estado["variantes"][alvo]["grupo_id"]
        elif alvo in estado["grupos"] and estado["grupos"][alvo]["titulo"] is not None:
            forma_alvo = alvo
        if alvo not in estado["grupos"]:
            classe = "novo"  # o grupo saiu entre o pedido e a resposta (o apagar)
    if classe == "novo":
        grupo_id = "g-" + _id(sal, "grupo", cid)
        estado["grupos"][grupo_id] = {**_forma(candidato), "situacao": "novo", "relacionado_a": None,
                                      "decisao_motivo": None, "decidido_em": None, "em_revisao_desde": None}
        ocorrencia_de = grupo_id
    elif classe == "duplicata_de" and forma_alvo is not None and _mesma_forma(
            estado["grupos"].get(forma_alvo) or estado["variantes"][forma_alvo], candidato):
        grupo_id, ocorrencia_de = alvo, forma_alvo
    else:
        if classe == "ja_no_catalogo":
            grupo_id = "g-" + _id(sal, "catalogo", alvo)
            estado["grupos"].setdefault(grupo_id, {
                "titulo": None, "descricao": None, "parece": None, "risco_tipo": None,
                "primeiro_mes": _mes(candidato["dia"]), "esqueleto": None, "situacao": "ja_no_catalogo",
                "relacionado_a": alvo, "decisao_motivo": None, "decidido_em": None, "em_revisao_desde": None})
            relacao = "catalogo"
        elif estado["grupos"][alvo]["situacao"] == "ja_no_catalogo":
            grupo_id, relacao = alvo, "catalogo"  # a forma nova de um behavior do catálogo
        else:
            grupo_id, relacao = alvo, ("duplicata" if classe == "duplicata_de" else "variante")
        ocorrencia_de = "v-" + _id(sal, "variante", cid)
        estado["variantes"][ocorrencia_de] = {**_forma(candidato), "grupo_id": grupo_id, "relacao": relacao,
                                              "encaixe_motivo": motivo_do_encaixe(resposta),
                                              "versao_descoberta": versao_descoberta}
    return na_tabela({"candidato_id": ocorrencia_de, "conversa_id": candidato["conversa_id"], "grupo_id": grupo_id,
                      "pessoa_id": candidato["pessoa_id"], "time_id_no_momento": time_id,
                      "motivo": candidato["motivo"], "refs": ",".join(candidato["refs"]), "dia": candidato["dia"],
                      "evidencia": candidato.get("evidencia"), "justificativa": candidato.get("justificativa"),
                      "carregado_em": carregado_em}, DE_PARA_OCORRENCIA)


def _classe_final(estado: dict, resposta: dict) -> str:
    """A classe que o resumo conta (E5 mede o `ja_no_catalogo` contra o `novo`): a duplicata de uma forma já
    encaixada no catálogo é um encaixe no catálogo. Chamada antes de `aplicar_classificacao`."""
    alvo = resposta.get("alvo")
    grupo = estado["variantes"][alvo]["grupo_id"] if alvo in estado["variantes"] else alvo
    if resposta["classe"] in ("duplicata_de", "variante_de") and \
            (estado["grupos"].get(grupo) or {}).get("situacao") == "ja_no_catalogo":
        return "ja_no_catalogo"
    return resposta["classe"]


def riscos_da_linha(estado: dict, linha: dict, risco_do_candidato: str | None) -> tuple[str, ...]:
    """Os `risco_tipo` que valem para a S2 de uma linha (aa, nota 1): o do candidato, o da forma em que ele caiu e o do
    grupo de destino. O pior deles decide: o candidato `nenhum` juntado a um grupo `credencial` fica sem texto. A
    `linha` é a da `new_behavior_observation`."""
    forma = estado["grupos"].get(linha["variation_id"]) or estado["variantes"].get(linha["variation_id"]) or {}
    grupo = estado["grupos"].get(linha["new_behavior_id"]) or {}
    return tuple(t for t in (risco_do_candidato, forma.get("risco_tipo"), grupo.get("risco_tipo")) if t)


def textos_da_descoberta(linhas: list[dict], riscos: dict[str, tuple], termos, criticos) -> dict[str, int]:
    """D118, pelas regras da D117: a `evidence` e a `rationale` de cada linha da `new_behavior_observation` passam
    de novo pela máscara (o que ela troca sai trocado) e pelos termos proibidos (o texto com um termo sai nulo), no
    texto inteiro, e só depois são cortadas nos tetos (aa, nota 2: o termo na borda do corte não escapa). S2: a linha
    com algum tipo `criticos` em `riscos` (variation_id → os tipos, `riscos_da_linha`) fica sem os dois. Muda as
    linhas e devolve só as contagens."""
    conta = {"mascarados": 0, "nulos_por_termo": 0, "nulos_por_risco": 0}
    m, criticos = mascara.Mascara(), set(criticos)
    for o in linhas:
        tipos = riscos.get(o["variation_id"]) or ()
        critico = bool(set((tipos,) if isinstance(tipos, str) else tipos) & criticos)
        for campo, teto in (("evidence", EVIDENCIA_MAXIMA), ("rationale", JUSTIFICATIVA_MAXIMA)):
            t = o.get(campo)
            t = _junto(unicodedata.normalize("NFC", t)) if isinstance(t, str) else ""
            if not t:
                o[campo] = None
                continue
            if critico:
                conta["nulos_por_risco"] += 1
                o[campo] = None
                continue
            limpo = _junto(m.texto(t))
            if limpo != t:
                conta["mascarados"] += 1
            if _tem_termo(limpo, termos):
                conta["nulos_por_termo"] += 1
                o[campo] = None
                continue
            o[campo] = _cortar(limpo, teto)
    return conta


# ------------------------------------------------------------------------------------------------ 5. a contagem

def faixa_pessoas(n: int) -> str | None:
    if n < K_PESSOAS:
        return None
    return "3-4" if n < 5 else "5-9" if n < 10 else "10-19" if n < 20 else "20+"


def faixa_times(n: int) -> str | None:
    return None if n < 2 else "2-4" if n < 5 else "5+"


def _parece(boas: int, mas: int) -> str | None:
    """E3: só o sorteio. Dois terços ou mais de um lado dão o lado; o resto é misto."""
    total = boas + mas
    if not total:
        return None
    if 3 * boas >= 2 * total:
        return "boa_pratica"
    if 3 * mas >= 2 * total:
        return "ma_pratica"
    return "misto"


def criticas_do_catalogo(estado: dict, tabela: dict[str, str]) -> dict[str, dict]:
    """As formas de risco crítico encaixadas num behavior do catálogo (3e-r2): só saem como alerta."""
    return {vid: v for vid, v in estado["variantes"].items()
            if v["relacao"] == "catalogo" and tabela.get(v["risco_tipo"]) == "critico"}


def recontar(estado: dict, ocorrencias: list[dict], times: dict[str, str | None],
             tabela: dict[str, str]) -> dict[str, dict]:
    """Limpa o estado pelo que a ocorrência tem (o apagar já tirou a pessoa) e devolve a contagem de cada grupo.
    - a variante sem ocorrência sai, também a de um grupo promovido (E7);
    - o grupo sem nenhuma ocorrência sai, exceto o promovido (desvio 4);
    - a contagem soma o original e as variantes; o `parece` e a ordem contam só o sorteio (E3);
    - correção da fase 7: a forma crítica encaixada no catálogo (`criticas_do_catalogo`), que só sai como alerta, fica
      fora de toda conta do grupo `ja_no_catalogo` (as ocorrências, os lados, as pessoas, os times e os meses): retida
      ou já liberada, ela não aparece pela soma (S1 da 7a na 3e-r2)."""
    por_candidato: dict[str, list[dict]] = {}
    for o in ocorrencias:
        por_candidato.setdefault(o["candidato_id"], []).append(o)
    for vid in [v for v in estado["variantes"] if v not in por_candidato]:
        del estado["variantes"][vid]
    fora = set(criticas_do_catalogo(estado, tabela))
    contagem = {}
    for gid in list(estado["grupos"]):
        g = estado["grupos"][gid]
        formas = {gid: g} if g["titulo"] is not None else {}
        formas.update({vid: v for vid, v in estado["variantes"].items() if v["grupo_id"] == gid})
        if not any(por_candidato.get(fid) for fid in formas) and g["situacao"] != "promovido":
            del estado["grupos"][gid]
            continue
        formas = {fid: f for fid, f in formas.items() if fid not in fora}
        occ = [o for fid in formas for o in por_candidato.get(fid, [])]
        sorteio = {o["conversa_id"] for o in occ if o["motivo"] == "sorteio"}
        so_sinal = {o["conversa_id"] for o in occ if o["motivo"] == "sinal"} - sorteio
        # D116 (2): o fecho à parte; a conversa que também veio do sorteio ou do sinal conta só lá
        so_fecho = {o["conversa_id"] for o in occ if o["motivo"] == "fecho"} - sorteio - so_sinal
        pessoas = {o["pessoa_id"] for o in occ}  # o K protege a pessoa: soma as origens
        boas = sum(1 for o in occ if o["motivo"] == "sorteio" and formas[o["candidato_id"]]["parece"] == "boa_pratica")
        mas = sum(1 for o in occ if o["motivo"] == "sorteio" and formas[o["candidato_id"]]["parece"] == "ma_pratica")
        do_fecho = [o for o in occ if o["motivo"] == "fecho" and o["conversa_id"] in so_fecho]
        tipo, nivel = _pior([f["risco_tipo"] for f in formas.values() if f["risco_tipo"]], tabela)
        meses = sorted(_mes(o["dia"]) for o in occ)
        contagem[gid] = {
            "ocorrencias_sorteio": len(sorteio), "ocorrencias_sinal": len(so_sinal), "pessoas": len(pessoas),
            "times": len({times.get(p) for p in pessoas if times.get(p)}), "parece": _parece(boas, mas),
            "boas": boas, "mas": mas, "ocorrencias_fecho": len(so_fecho),
            "pessoas_fecho": len({o["pessoa_id"] for o in do_fecho}),
            "fecho_boas": sum(formas[o["candidato_id"]]["parece"] == "boa_pratica" for o in do_fecho),
            "fecho_mas": sum(formas[o["candidato_id"]]["parece"] == "ma_pratica" for o in do_fecho),
            "risco_tipo": tipo, "risco_nivel": nivel,
            # fase 7: as pessoas distintas do sorteio de cada lado, para a supressão das ocorrências boas e más
            "pessoas_do_lado": {lado: len({o["pessoa_id"] for o in occ if o["motivo"] == "sorteio"
                                           and formas[o["candidato_id"]]["parece"] == lado}) for lado in PARECE},
            "primeiro_mes": meses[0] if meses else g["primeiro_mes"], "ultimo_mes": meses[-1] if meses else None}
    # o alerta é de um grupo ou, desde a 3e-r2, de uma forma crítica encaixada no catálogo (a chave é a da variante)
    vivo = lambda k: k in estado["grupos"] or k in estado["variantes"]  # noqa: E731
    estado["alertas"]["liberados"] = [g for g in estado["alertas"]["liberados"] if vivo(g)]
    estado["alertas"]["mes"] = {g: m for g, m in estado["alertas"].get("mes", {}).items() if vivo(g)}
    return contagem


def congelado_em(hoje: str | None, congela_dias: int | None):
    """A junção de 2026-11-25 (decisão do dono do produto): `congelado(mes)` diz se o mês (`AAAA-MM-01`) fechou há mais
    de `congela_dias` dias até `hoje`, a mesma regra e a mesma chave (`congela_mes_dias`) do `job.meses_a_publicar`.
    Sem `hoje` ou sem `congela_dias`, nenhum mês congela."""
    if hoje is None or congela_dias is None:
        return lambda mes: False
    h = dt.date.fromisoformat(str(hoje)[:10])
    return lambda mes: (h - agregados.fim_do_mes(str(mes)[:7])).days > congela_dias


def publicar(destino, estado: dict, pessoas_time: dict[str, str | None], config: dict | None = None,
             sal=None, hoje: str | None = None, congela_dias: int | None = None) -> dict:
    """Reconta, libera os alertas retidos quando a amostra desde o último alerta tem `K_ALERTA` pessoas (E2) e troca
    as duas tabelas que o enablement lê: `new_behavior` e `new_behavior_variation` (a contagem por variação da D122,
    pela `contar_variacoes`, com o `k_formas` da configuração). Devolve o resumo, só com contagens.

    O mês do alerta (I1): o `primeiro_mes` do grupo só quando aquele mês teve `K_ALERTA` pessoas amostradas; senão,
    o alerta leva `desde_mes`, o primeiro mês da janela do lote, que no todo tem `K_ALERTA` pessoas.

    Os meses fechados: com `hoje` e `congela_dias`, a linha de mês de um mês fechado há mais de `congela_dias` dias não
    se recalcula; sai como a tabela já a tem (`congelado_em`).

    O sal só é pedido quando há alerta de forma crítica do catálogo a publicar: o id da linha é o HMAC dele (S2)."""
    tabela, afrouxados = tabela_de_niveis(config)
    k = k_formas(config)
    ocorrencias = [da_tabela(o, DE_PARA_OCORRENCIA) for o in destino.ocorrencias_descoberta()]
    contagem = recontar(estado, ocorrencias, pessoas_time, tabela)
    alertas = estado["alertas"]
    alertas["pessoas_desde"] = sorted({p for p in alertas["pessoas_desde"] if p in pessoas_time})
    por_mes = {m: sorted({p for p in ps if p in pessoas_time}) for m, ps in alertas["pessoas_por_mes"].items()}
    alertas["pessoas_por_mes"] = {m: ps for m, ps in sorted(por_mes.items()) if ps}
    # 3e-r2 (decisão da orquestradora, pela D108: o crítico é alertado antes): a forma de risco crítico encaixada num
    # behavior do catálogo também vira alerta, com as mesmas regras; o grupo `ja_no_catalogo` só a conta
    criticas = criticas_do_catalogo(estado, tabela)
    primeiro = {**{gid: c["primeiro_mes"] for gid, c in contagem.items()},
                **{vid: v["primeiro_mes"] for vid, v in criticas.items()}}
    pendentes = sorted([gid for gid, c in contagem.items()
                        if c["risco_nivel"] == "critico" and c["pessoas"] < K_PESSOAS
                        and estado["grupos"][gid]["situacao"] in ("novo", "em_revisao")
                        and gid not in alertas["liberados"]]
                       + [vid for vid in criticas if vid not in alertas["liberados"]])
    liberados_agora = 0
    if pendentes and len(alertas["pessoas_desde"]) >= K_ALERTA:
        inicio = min(alertas["pessoas_por_mes"]) if alertas["pessoas_por_mes"] else None
        for gid in pendentes:
            pm = primeiro[gid]
            exato = len(alertas["pessoas_por_mes"].get(pm, ())) >= K_ALERTA
            alertas["mes"][gid] = {"primeiro_mes": pm if exato else None, "desde_mes": None if exato else inicio}
        alertas["liberados"] = sorted(set(alertas["liberados"]) | set(pendentes))
        alertas["pessoas_desde"], alertas["pessoas_por_mes"] = [], {}
        liberados_agora = len(pendentes)
    candidatos = []
    estritos, sem_parafrase = termos_estritos({t for t in pessoas_time.values() if t}, config), 0
    quem_na_forma: dict[str, set] = {}
    for o in ocorrencias:
        quem_na_forma.setdefault(o["candidato_id"], set()).add(o["pessoa_id"])
    pessoas_da_forma = {f: len(ps) for f, ps in quem_na_forma.items()}
    vazio = {p: None for p, _, _ in DE_PARA_BEHAVIOR_NOVO}
    for gid in sorted(contagem):
        g, c = estado["grupos"][gid], contagem[gid]
        # 3e-r1: a boa e a má do mesmo grupo contadas à parte (só o sorteio, E3)
        por_parece = {"parece": c["parece"], "ocorrencias_boa_pratica": c["boas"], "ocorrencias_ma_pratica": c["mas"],
                      # D116 (2): o fecho publicado à parte do sorteio
                      "ocorrencias_fecho": c["ocorrencias_fecho"], "ocorrencias_fecho_boa_pratica": c["fecho_boas"],
                      "ocorrencias_fecho_ma_pratica": c["fecho_mas"]}
        if c["pessoas_fecho"] < K_PESSOAS:
            # N1 da crítica da D116: abaixo de K pessoas no fecho, as contagens dele saem nulas (a soma das origens
            # passa do K, mas a parte do fecho, sozinha, apontaria poucas pessoas)
            por_parece.update(dict.fromkeys(("ocorrencias_fecho", "ocorrencias_fecho_boa_pratica",
                                             "ocorrencias_fecho_ma_pratica")))
        if any(c[n] and c["pessoas_do_lado"][lado] < k for lado, n in (("boa_pratica", "boas"), ("ma_pratica", "mas"))):
            # fase 7 (o vazamento anterior à D122): o lado com menos de `k_formas` pessoas distintas do sorteio sai
            # sem número; o outro sai junto, porque o total do sorteio está à vista e a diferença o daria
            por_parece.update(ocorrencias_boa_pratica=None, ocorrencias_ma_pratica=None)
        if g["situacao"] == "ja_no_catalogo":
            if c["pessoas"] < K_PESSOAS:
                continue
            # S1 da 7a na 3e-r2: conta só as formas críticas cujo alerta já saiu; a retida não aparece em lugar nenhum
            candidatos.append({**vazio, **por_parece, "grupo_id": gid, "publicado_como": "ja_no_catalogo",
                               "situacao": "ja_no_catalogo",
                               "variantes_criticas": sum(v["grupo_id"] == gid and vid in alertas["liberados"]
                                                         for vid, v in criticas.items()),
                               "relacionado_a": g["relacionado_a"], "ocorrencias_sorteio": c["ocorrencias_sorteio"],
                               "ocorrencias_sinal": c["ocorrencias_sinal"],
                               "pessoas_distintas": faixa_pessoas(c["pessoas"]),
                               "primeiro_mes": c["primeiro_mes"], "ultimo_mes": c["ultimo_mes"]})
        elif c["pessoas"] >= K_PESSOAS or g["situacao"] == "promovido":
            candidatos.append({**vazio, **por_parece, "grupo_id": gid, "publicado_como": "visivel",
                               "titulo": g["titulo"], "descricao": g["descricao"], "situacao": g["situacao"],
                               "risco_tipo": c["risco_tipo"], "risco_nivel": c["risco_nivel"],
                               "ocorrencias_sorteio": c["ocorrencias_sorteio"],
                               "ocorrencias_sinal": c["ocorrencias_sinal"],
                               "pessoas_distintas": faixa_pessoas(c["pessoas"]),
                               "times_distintos": faixa_times(c["times"]),
                               "primeiro_mes": c["primeiro_mes"], "ultimo_mes": c["ultimo_mes"],
                               "decisao_motivo": g["decisao_motivo"], "decidido_em": g["decidido_em"],
                               "em_revisao_desde": g["em_revisao_desde"]})
        elif gid in alertas["liberados"]:
            # E2 e D108, item 6: só a paráfrase, o tipo, o nível e o mês (I1: o exato ou o "desde"; sem o registro do
            # lote, nenhum)
            mes = alertas["mes"].get(gid) or {"primeiro_mes": None, "desde_mes": None}
            # R2 da 7a na 3e-r1: o texto do alerta segue a regra estrita; com termo de área, sai sem a paráfrase
            com_area = any(_tem_termo(g[k] or "", estritos) for k in ("titulo", "descricao"))
            sem_parafrase += com_area
            candidatos.append({**vazio, "grupo_id": gid, "publicado_como": "alerta",
                               "titulo": None if com_area else g["titulo"],
                               "descricao": None if com_area else g["descricao"], "risco_tipo": c["risco_tipo"],
                               "risco_nivel": c["risco_nivel"], "primeiro_mes": mes["primeiro_mes"],
                               "desde_mes": mes["desde_mes"]})
    for vid in sorted(v for v in criticas if v in alertas["liberados"]):
        # 3e-r2: o alerta da forma crítica do catálogo, igual ao do grupo (sem pessoa, área nem behavior; a regra
        # estrita do texto); o id da linha é próprio, no formato do grupo, e sem o sal não se volta dele à forma (S2)
        if sal is None:
            raise ValueError("publicar: o alerta de uma forma crítica do catálogo pede o sal")
        v, mes = criticas[vid], alertas["mes"].get(vid) or {"primeiro_mes": None, "desde_mes": None}
        com_area = any(_tem_termo(v[k] or "", estritos) for k in ("titulo", "descricao"))
        sem_parafrase += com_area
        candidatos.append({**vazio, "grupo_id": "g-" + _id(sal, "alerta-do-catalogo", vid),
                           "publicado_como": "alerta", "titulo": None if com_area else v["titulo"],
                           "descricao": None if com_area else v["descricao"], "risco_tipo": v["risco_tipo"],
                           "risco_nivel": "critico", "primeiro_mes": mes["primeiro_mes"],
                           "desde_mes": mes["desde_mes"]})
    # D122 e a junção: a contagem por variação, só dos grupos visíveis, já com a supressão (a forma crítica nunca tem
    # linha); os meses congelados saem como a tabela já os tem
    congelado = congelado_em(hoje, congela_dias)
    antigas = {}
    if congela_dias is not None and hoje is not None:
        for r in destino.descoberta_do_enablement().get("new_behavior_variation", []):
            v = da_tabela(r, DE_PARA_VARIACAO)
            if v["recorte"] == "mes":
                v["mes_ref"] = str(v["mes_ref"])[:10]
                antigas[(v["grupo_id"], v["forma_id"], v["mes_ref"])] = v
    variacoes = contar_variacoes(estado, ocorrencias, candidatos, contagem, criticas, k,
                                 pessoas_da_forma=pessoas_da_forma, congelado=congelado, antigas=antigas)
    destino.publicar_descoberta({"new_behavior": [na_tabela(c, DE_PARA_BEHAVIOR_NOVO) for c in candidatos],
                                 "new_behavior_variation": [na_tabela(v, DE_PARA_VARIACAO) for v in variacoes]})
    return {"grupos": len(estado["grupos"]), "publicados": sum(c["publicado_como"] == "visivel" for c in candidatos),
            "formas_linhas": len(variacoes), "formas_suprimidas": sum(f["suprimida"] for f in variacoes),
            "formas_congeladas": sum(f["recorte"] == "mes" and congelado(f["mes_ref"])
                                     and (f["grupo_id"], f["forma_id"], f["mes_ref"]) in antigas for f in variacoes),
            "alertas_publicados": sum(c["publicado_como"] == "alerta" for c in candidatos),
            "alertas_liberados_agora": liberados_agora, "alertas_sem_parafrase": sem_parafrase,
            "alertas_retidos": 0 if liberados_agora else len(pendentes),
            "ja_no_catalogo_publicados": sum(c["publicado_como"] == "ja_no_catalogo" for c in candidatos),
            "variantes_publicadas": len({(f["grupo_id"], f["forma_id"]) for f in variacoes
                                         if f["relacao"] != "original"}),
            "risco_afrouxado_ignorado": afrouxados}


def _variantes(estado: dict, gid: str, fora=(), pessoas: dict[str, int] | None = None, k: int = K_FORMAS) -> list[dict]:
    """As variantes de um grupo; o motivo do encaixe só na do catálogo (3e-r1). As de `fora` (as formas críticas do
    catálogo, que só saem como alerta; S1 da 7a na 3e-r2) nunca vão à tabela nem à fila.

    Fase 7: com `pessoas` ({forma: pessoas distintas}), a forma com menos de `k` pessoas sai sem o `primeiro_mes` (o
    mês da conversa de poucas pessoas); a paráfrase, o lado e o risco ficam, como a D108 quer."""
    return [{"variante_id": vid, "grupo_id": gid, "relacao": v["relacao"], "titulo": v["titulo"],
             "descricao": v["descricao"], "parece": v["parece"], "risco_tipo": v["risco_tipo"],
             "primeiro_mes": v["primeiro_mes"] if pessoas is None or pessoas.get(vid, 0) >= k else None,
             "encaixe_motivo": v.get("encaixe_motivo") if v["relacao"] == "catalogo" else None,
             "versao_descoberta": v.get("versao_descoberta")}
            for vid, v in sorted(estado["variantes"].items()) if v["grupo_id"] == gid and vid not in fora]


# ------------------------------------------------------------------------------------------------ as tabelas

# A junção de 2026-11-25 (decisão do dono do produto): as tabelas falam inglês, nos nomes das colunas e nos rótulos de
# leitura. O estado restrito, os agentes e o contrato com o BEP seguem nos nomes e códigos de antes; a troca é só aqui,
# na fronteira (`na_tabela` e `da_tabela`). Cada de-para é (o nome de dentro, a coluna, o tipo neutro), na ordem da
# tabela (`tabelas_pessoas` repete as colunas; há teste). O `motivo_supressao` e o `risco_tipo` ficam como estavam
# (o motivo é o mesmo das tabelas da empresa; o tipo de risco vem da configuração da Instalação)
DE_PARA_BEHAVIOR_NOVO = (
    ("grupo_id", "new_behavior_id", "texto"), ("publicado_como", "published_as", "texto"),
    ("titulo", "title", "texto"), ("descricao", "description", "texto"), ("parece", "side", "texto"),
    ("situacao", "status", "texto"), ("relacionado_a", "catalog_behavior", "texto"),
    ("risco_tipo", "risk_type", "texto"), ("risco_nivel", "risk_level", "texto"),
    ("ocorrencias_sorteio", "sampled_occurrences", "inteiro"), ("ocorrencias_sinal", "signal_occurrences", "inteiro"),
    ("ocorrencias_boa_pratica", "good_occurrences", "inteiro"),
    ("ocorrencias_ma_pratica", "risky_occurrences", "inteiro"),
    ("variantes_criticas", "critical_variations", "inteiro"), ("ocorrencias_fecho", "closing_occurrences", "inteiro"),
    ("ocorrencias_fecho_boa_pratica", "closing_good_occurrences", "inteiro"),
    ("ocorrencias_fecho_ma_pratica", "closing_risky_occurrences", "inteiro"),
    ("pessoas_distintas", "distinct_people", "texto"), ("times_distintos", "distinct_teams", "texto"),
    ("primeiro_mes", "first_month", "data"), ("desde_mes", "since_month", "data"), ("ultimo_mes", "last_month", "data"),
    ("decisao_motivo", "decision_reason", "texto"), ("decidido_em", "decided_on", "data"),
    ("em_revisao_desde", "in_review_since", "data"))
DE_PARA_VARIACAO = (
    ("grupo_id", "new_behavior_id", "texto"), ("forma_id", "variation_id", "texto"), ("recorte", "slice", "texto"),
    ("mes_ref", "month", "data"), ("relacao", "relation", "texto"), ("titulo", "title", "texto"),
    ("descricao", "description", "texto"), ("parece", "side", "texto"), ("risco_tipo", "risk_type", "texto"),
    ("primeiro_mes", "first_month", "data"), ("encaixe_motivo", "fit_reason", "texto"),
    ("versao_descoberta", "discovery_version", "texto"), ("ocorrencias_sorteio", "sampled_occurrences", "inteiro"),
    ("pct_do_grupo", "pct_of_new_behavior", "inteiro"), ("pessoas_distintas", "distinct_people", "texto"),
    ("suprimida", "suppressed", "logico"), ("motivo_supressao", "suppression_reason", "texto"))
DE_PARA_OCORRENCIA = (
    ("candidato_id", "variation_id", "texto"), ("conversa_id", "conversation_id", "texto"),
    ("grupo_id", "new_behavior_id", "texto"), ("pessoa_id", "person_id", "texto"),
    ("time_id_no_momento", "team_id_at_time", "texto"), ("motivo", "reason", "texto"),
    ("refs", "event_refs", "texto"), ("dia", "day", "data"), ("evidencia", "evidence", "texto"),
    ("justificativa", "rationale", "texto"), ("carregado_em", "loaded_at", "data_hora"))
COLUNAS_BEHAVIOR_NOVO = tuple((c, t) for _, c, t in DE_PARA_BEHAVIOR_NOVO)
COLUNAS_VARIACAO = tuple((c, t) for _, c, t in DE_PARA_VARIACAO)
COLUNAS_OCORRENCIA = tuple((c, t) for _, c, t in DE_PARA_OCORRENCIA)
# os rótulos de leitura, pelo nome de dentro: o código de dentro → o valor na tabela
VALORES_DA_TABELA = {
    "parece": {"boa_pratica": "good", "ma_pratica": "risky", "misto": "mixed"},
    "publicado_como": {"visivel": "visible", "alerta": "alert", "ja_no_catalogo": "catalog_variation"},
    "situacao": {"novo": "new", "em_revisao": "in_review", "promovido": "promoted", "descartado": "discarded",
                 "ja_no_catalogo": "catalog_variation"},
    "relacao": {"original": "original", "duplicata": "duplicate", "variante": "variation", "catalogo": "catalog"},
    "recorte": {"mes": "month", "janela": "window"},
    "risco_nivel": {"critico": "critical", "alto": "high", "medio": "medium", "baixo": "low"},
    "motivo": {"sorteio": "sample", "sinal": "signal", "fecho": "closing"},
}
_DE_VOLTA = {p: {v: k for k, v in m.items()} for p, m in VALORES_DA_TABELA.items()}


def na_tabela(linha: dict, de_para) -> dict:
    """A linha de dentro nas colunas e nos rótulos da tabela."""
    return {c: VALORES_DA_TABELA.get(p, {}).get(linha.get(p), linha.get(p)) for p, c, _ in de_para}


def da_tabela(linha: dict, de_para) -> dict:
    """A linha da tabela de volta nos nomes e códigos de dentro."""
    return {p: _DE_VOLTA.get(p, {}).get(linha.get(c), linha.get(c)) for p, c, _ in de_para}


# ------------------------------------------------------------------------------------------------ D122: as variações


def k_formas(config: dict | None = None) -> int:
    """O k da `new_behavior_variation` (`descoberta.k_formas`): um inteiro de `K_FORMAS` em diante. Mais baixo, ou fora
    do tipo, é recusado: a Instalação só endurece."""
    v = (config or {}).get("k_formas", K_FORMAS)
    if isinstance(v, bool) or not isinstance(v, int) or v < K_FORMAS:
        raise ValueError(f"descoberta.k_formas: um inteiro de {K_FORMAS} em diante (a Instalação só endurece)")
    return v


def _pontos(num: int, den: int) -> int | None:
    """A parte em pontos percentuais inteiros, arredondada para cima no meio (como `agregados.pontos`)."""
    return (200 * num + den) // (2 * den) if den else None


def _celula(gid: str, fid: str, recorte: str, mes: str, occ: list[dict], parece, k: int) -> dict:
    """Fase 7 (o N1 da D116, no sentido contrário): o número publicado é o do sorteio, e por isso o k conta as pessoas
    distintas do sorteio (`_quem`). A faixa de pessoas publicada é a de todas as origens, que é maior ou igual."""
    quem = frozenset(o["pessoa_id"] for o in occ if o["motivo"] == "sorteio")
    return {"grupo_id": gid, "forma_id": fid, "recorte": recorte, "mes_ref": mes,
            "_ocorr": len({o["conversa_id"] for o in occ if o["motivo"] == "sorteio"}), "_quem": quem,
            "_pessoas": len({o["pessoa_id"] for o in occ}), "_parece": parece, "suprimida": len(quem) < k,
            "_motivo": "menos_de_k_pessoas" if len(quem) < k else None}


# o que a linha guarda de uma linha congelada (a contagem); a descrição vem da variação de agora
_CONTAGEM = ("ocorrencias_sorteio", "pct_do_grupo", "pessoas_distintas", "suprimida", "motivo_supressao")


def contar_variacoes(estado: dict, ocorrencias: list[dict], candidatos: list[dict], contagem: dict[str, dict],
                     criticas: dict[str, dict], k: int = K_FORMAS, motivos_internos: bool = False,
                     pessoas_da_forma: dict[str, int] | None = None, congelado=lambda mes: False,
                     antigas: dict | None = None) -> list[dict]:
    """D122 e a junção de 2026-11-25: as linhas de `new_behavior_variation` (nos nomes de dentro; `publicar` as passa
    pela `na_tabela`), já com a supressão (é na escrita, nunca na tela). Uma linha por variação e recorte, com a
    descrição dela (o título, a descrição, o lado, o risco, o primeiro mês, o motivo do encaixe e a versão), que antes
    ia numa tabela à parte (a variante, antes da junção).

    - **o universo:** só o grupo publicado como `visivel` ou `ja_no_catalogo`, e com `K_PESSOAS` pessoas ou mais (o
      promovido abaixo disso, que a `new_behavior` mostra, fica de fora, e as variações dele também). O alerta e o
      grupo retido não têm linha;
    - **as variações:** o original (`relacao` `original`; a ocorrência dele tem o `grupo_id` em `candidato_id`; o
      `ja_no_catalogo` não tem) e cada variante publicada (a `variante_id` em `candidato_id`). A variação sem ocorrência
      não tem linha. A forma crítica do catálogo (`criticas`), que só sai como alerta, nunca tem linha;
    - **a descrição:** a de sempre (D108: a paráfrase, o lado e o risco ficam à vista, também na linha suprimida). O
      `primeiro_mes` da variante sai nulo abaixo de `k` pessoas distintas de todas as origens (`pessoas_da_forma`); o
      do original sai sempre nulo (o do grupo está na `new_behavior`);
    - **o grão:** uma linha por variação e mês (`recorte` `mes`, o `mes_ref` é o primeiro dia do mês) e uma pelo total
      da janela (`recorte` `janela`, o `mes_ref` é o `ultimo_mes` do grupo). A janela é a da `new_behavior_observation`
      (todas as ocorrências guardadas);
    - **a conta:** as conversas do sorteio (E3); a faixa de pessoas é a de todas as origens. A `pct_do_grupo`, só na
      janela, é a parte do `ocorrencias_sorteio` do grupo;
    - **a célula** com menos de `k` pessoas distintas **do sorteio** sai sem número (`menos_de_k_pessoas`; fase 7, o
      N1 da D116 no sentido contrário: o número publicado é do sorteio, e as outras origens não o protegem);
    - **a supressão complementar** (`agregados._complementar`, as escondidas com `k` pessoas **distintas** do sorteio
      na união, fase 7, e sendo ao menos duas), repetida até nada mudar: (1) entre as janelas das variações de cada
      `parece`, porque a `new_behavior` publica as ocorrências boas e arriscadas do grupo, que são as somas das
      variações de cada lado; (2) entre as janelas de todas as variações do grupo, cuja soma é o grupo publicado;
      (3) entre os meses de uma variação, com a janela como total. A variação com a janela escondida não tem linha
      de mês aberto: a janela dela pode já ser pública (a única variação de um lado é a soma boa ou arriscada do
      grupo), e os meses a repartiriam;
    - **os meses congelados** (`congelado(mes)`, a regra do `job.meses_a_publicar`): a linha do mês fechado sai com a
      contagem que a tabela já tem (`antigas`, {(grupo, forma, mês): a linha de dentro}), e só a descrição se renova.
      Na complementar (3), a congelada visível não se esconde (`parceiro`) e a congelada escondida conta como
      escondida com as pessoas de agora. A célula de um mês fechado que a tabela ainda não tem (a primeira publicação,
      ou a variação que só agora passou do k) sai calculada, como o mês nunca publicado do `job.meses_a_publicar`:
      não há versão de antes a guardar. Só a variação ainda publicada leva as congeladas;
    - **o motivo publicado** é `protecao`, para não dar um teto à célula; `motivos_internos` só serve aos testes."""
    antigas = antigas or {}
    por_candidato: dict[str, list[dict]] = {}
    for o in ocorrencias:
        por_candidato.setdefault(o["candidato_id"], []).append(o)
    por_grupo: dict[str, list[dict]] = {}   # as janelas de cada grupo
    por_forma: list[tuple[dict, list[dict]]] = []   # (a janela, os meses) de cada variação publicada
    descricao: dict[tuple[str, str], dict] = {}
    for cand in candidatos:
        gid = cand["grupo_id"]
        if cand["publicado_como"] not in ("visivel", "ja_no_catalogo") or contagem[gid]["pessoas"] < K_PESSOAS:
            continue
        g, c = estado["grupos"][gid], contagem[gid]
        formas = [(gid, {"relacao": "original", "titulo": g["titulo"], "descricao": g["descricao"],
                         "parece": g["parece"], "risco_tipo": g["risco_tipo"], "primeiro_mes": None,
                         "encaixe_motivo": None, "versao_descoberta": None})] if g["titulo"] is not None else []
        # fase 7: a forma crítica do catálogo saiu de toda conta do grupo (`recontar`): não entra nem escondida
        formas += [(v["variante_id"], {x: v[x] for x in ("relacao", "titulo", "descricao", "parece", "risco_tipo",
                                                         "primeiro_mes", "encaixe_motivo", "versao_descoberta")})
                   for v in _variantes(estado, gid, fora=criticas, pessoas=pessoas_da_forma, k=k)]
        for fid, desc in formas:
            occ = por_candidato.get(fid, [])
            if not occ:
                continue
            descricao[(gid, fid)] = desc
            janela = _celula(gid, fid, "janela", c["ultimo_mes"], occ, desc["parece"], k)
            por_grupo.setdefault(gid, []).append(janela)
            meses: dict[str, list[dict]] = {}
            for o in occ:
                meses.setdefault(_mes(o["dia"]), []).append(o)
            for (ag, af, am) in antigas:  # o mês congelado que a tabela tem, mesmo sem ocorrência agora (o apagar)
                if (ag, af) == (gid, fid) and congelado(am):
                    meses.setdefault(am, [])
            celulas = []
            for m, os_ in sorted(meses.items()):
                cel = _celula(gid, fid, "mes", m, os_, desc["parece"], k)
                if congelado(m) and (gid, fid, m) in antigas:
                    velha = antigas[(gid, fid, m)]
                    cel["_congelada"] = velha
                    cel["suprimida"] = bool(velha["suprimida"])
                    cel["_motivo"] = "congelada" if cel["suprimida"] else None
                celulas.append(cel)
            por_forma.append((janela, celulas))

    def peso(l):
        return len(l["_quem"])

    def quem(l):
        return l["_quem"]

    def oculta(l):
        return l["suprimida"]

    def ocultar(l):
        l["suprimida"], l["_motivo"] = True, l["_motivo"] or "complementar"

    def forma_antes(l):
        return l["_ocorr"], l["forma_id"]

    def mes_antes(l):
        return l["_ocorr"], l["mes_ref"]

    def aberta(l):
        return "_congelada" not in l   # a congelada não muda: a visível não se esconde junto

    def passo() -> int:
        antes = sum(oculta(l) for ls in por_grupo.values() for l in ls) + sum(
            oculta(m) for _, ms in por_forma for m in ms)
        for janelas in por_grupo.values():
            # cada lado primeiro (a soma dele está na new_behavior); depois o grupo, que é a soma dos dois
            for lado in sorted({str(l["_parece"]) for l in janelas}):
                agregados._complementar([l for l in janelas if str(l["_parece"]) == lado], None, peso, oculta, ocultar,
                                        minimo=k, ordem=forma_antes, pessoas=quem)
            agregados._complementar(janelas, None, peso, oculta, ocultar, minimo=k, ordem=forma_antes, pessoas=quem)
        for janela, meses in por_forma:
            agregados._complementar(meses, janela, peso, oculta, ocultar, minimo=k, ordem=mes_antes, pessoas=quem,
                                    parceiro=aberta)
        depois = sum(oculta(l) for ls in por_grupo.values() for l in ls) + sum(
            oculta(m) for _, ms in por_forma for m in ms)
        return depois - antes

    while passo():
        pass
    linhas = []
    for janela, meses in por_forma:
        gid, fid = janela["grupo_id"], janela["forma_id"]
        desc = descricao[(gid, fid)]
        total = contagem[gid]["ocorrencias_sorteio"]
        for l in [janela] + meses:
            chave = {"grupo_id": gid, "forma_id": fid, "recorte": l["recorte"], "mes_ref": l["mes_ref"], **desc}
            if not aberta(l):
                if l["_congelada"] is not None:
                    linhas.append({**chave, **{x: l["_congelada"][x] for x in _CONTAGEM}})
                continue
            if l is not janela and janela["suprimida"]:
                # a variação com a janela escondida não tem linha de mês aberto: os meses repartiriam a janela
                continue
            visivel = not l["suprimida"]
            motivo = None if visivel else (l["_motivo"] if motivos_internos else PROTECAO)
            linhas.append({
                **chave, "ocorrencias_sorteio": l["_ocorr"] if visivel else None,
                "pct_do_grupo": _pontos(l["_ocorr"], total) if visivel and l["recorte"] == "janela" else None,
                "pessoas_distintas": faixa_pessoas(l["_pessoas"]) if visivel else None,
                "suprimida": not visivel, "motivo_supressao": motivo})
    linhas.sort(key=lambda l: (l["grupo_id"], l["forma_id"], RECORTES_FORMA.index(l["recorte"]), l["mes_ref"]))
    return [{p: l[p] for p, _, _ in DE_PARA_VARIACAO} for l in linhas]


# ------------------------------------------------------------------------------------------------ a fila (V7)

def fila(dados: dict, em: str) -> dict:
    """`fila-descoberta/1`, só do que o enablement lê (`descoberta_do_enablement`): os alertas, os padrões em aberto
    (pelo nível, depois pelas ocorrências do sorteio), os `ja_no_catalogo` e as contagens da V7. Os campos são uma
    lista fechada: nada mais passa. As tabelas vêm em inglês e voltam aos nomes de dentro (`da_tabela`); as variantes
    são as linhas da janela da `new_behavior_variation` que não são o original."""
    linhas = [da_tabela(r, DE_PARA_BEHAVIOR_NOVO) for r in dados["new_behavior"]]
    variantes = [v for v in (da_tabela(r, DE_PARA_VARIACAO) for r in dados["new_behavior_variation"])
                 if v["recorte"] == "janela" and v["relacao"] != "original"]
    ordem = lambda r: (NIVEIS.index(r["risco_nivel"]) if r["risco_nivel"] in NIVEIS else len(NIVEIS),  # noqa: E731
                       -(r["ocorrencias_sorteio"] or 0), r["grupo_id"])
    alertas = [{k: r[k] for k in ("grupo_id", "titulo", "descricao", "risco_tipo", "risco_nivel", "desde_mes")}
               | {"mes": r["primeiro_mes"]}
               for r in sorted((r for r in linhas if r["publicado_como"] == "alerta"), key=ordem)]
    abertos = [r for r in linhas if r["publicado_como"] == "visivel" and r["situacao"] in ("novo", "em_revisao")]
    padroes = [{k: r[k] for k in ("grupo_id", "titulo", "descricao", "parece", "situacao", "risco_tipo",
                                  "risco_nivel", "ocorrencias_sorteio", "ocorrencias_sinal", "ocorrencias_boa_pratica",
                                  "ocorrencias_ma_pratica", "ocorrencias_fecho", "ocorrencias_fecho_boa_pratica",
                                  "ocorrencias_fecho_ma_pratica", "pessoas_distintas", "times_distintos",
                                  "primeiro_mes", "ultimo_mes")}
               | {"variantes": [{"titulo": v["titulo"], "descricao": v["descricao"], "relacao": v["relacao"]}
                                for v in variantes if v["grupo_id"] == r["grupo_id"]]}
               for r in sorted(abertos, key=ordem)]
    catalogo = [{"behavior": r["relacionado_a"], "pessoas_distintas": r["pessoas_distintas"],
                 "ocorrencias_sorteio": r["ocorrencias_sorteio"], "ocorrencias_sinal": r["ocorrencias_sinal"],
                 "parece": r["parece"], "ocorrencias_boa_pratica": r["ocorrencias_boa_pratica"],
                 "ocorrencias_ma_pratica": r["ocorrencias_ma_pratica"], "variantes_criticas": r["variantes_criticas"],
                 "ocorrencias_fecho": r["ocorrencias_fecho"],
                 "ocorrencias_fecho_boa_pratica": r["ocorrencias_fecho_boa_pratica"],
                 "ocorrencias_fecho_ma_pratica": r["ocorrencias_fecho_ma_pratica"],
                 "encaixes": [{"titulo": v["titulo"], "parece": v["parece"], "motivo": v["encaixe_motivo"]}
                              for v in variantes if v["grupo_id"] == r["grupo_id"]]}
                for r in sorted((r for r in linhas if r["publicado_como"] == "ja_no_catalogo"),
                                key=lambda r: r["relacionado_a"])]
    limite = _dias_antes(em[:10], DIAS_EM_REVISAO)
    return {"esquema": ESQUEMA_FILA, "mes": _mes(em[:10]), "alertas": alertas, "padroes": padroes,
            "ja_no_catalogo": catalogo,
            "novos_no_mes": sum(1 for r in abertos if r["situacao"] == "novo" and r["primeiro_mes"] == _mes(em[:10])),
            "em_revisao_ha_mais_de_30_dias": sum(1 for r in abertos if r["situacao"] == "em_revisao"
                                                  and r["em_revisao_desde"] and r["em_revisao_desde"] < limite)}


def _dias_antes(dia: str, n: int) -> str:
    """Só a aritmética de datas: o dia vem do `em`, nunca do relógio."""
    return (dt.date.fromisoformat(dia) - dt.timedelta(days=n)).isoformat()


RODAPE = {"pt": "Esta fila nunca cita pessoas e não serve para avaliação de desempenho.",
          "en": "This queue never names people and is not for performance evaluation."}


def _ou(n, t: dict) -> str:
    """A contagem, ou a palavra da proteção quando ela saiu sem número (fase 7: os lados abaixo do k)."""
    return t["protegido"] if n is None else str(n)


def fila_markdown(f: dict) -> str:
    """O relatório da fila, em PT e EN, com o rodapé fixo."""
    partes = []
    def quando(a: dict, t: dict) -> str:
        if a["mes"]:
            return a["mes"][:7]
        return f"{t['desde']} {a['desde_mes'][:7]}" if a["desde_mes"] else t["sem_mes"]

    for lingua, t in (("pt", {"titulo": "Padrões novos", "alertas": "Alertas de risco crítico", "padroes": "Padrões",
                              "catalogo": "Já no catálogo", "nenhum": "Nenhum.", "desde": "desde",
                              "sem_mes": "sem mês", "boa": "boa prática", "ma": "má prática",
                              "sem_motivo": "sem motivo", "criticas": "formas críticas",
                              "sem_parafrase": "sem paráfrase (o texto daria a área)", "protegido": "protegido"}),
                      ("en", {"titulo": "New patterns", "alertas": "Critical-risk alerts", "padroes": "Patterns",
                              "catalogo": "Already in the catalog", "nenhum": "None.", "desde": "since",
                              "sem_mes": "no month", "boa": "good practice", "ma": "bad practice",
                              "sem_motivo": "no reason", "criticas": "critical forms",
                              "sem_parafrase": "no paraphrase (the text would reveal the area)",
                              "protegido": "protected"})):
        partes += [f"# {t['titulo']} ({f['mes'][:7]})", "", f"## {t['alertas']}", ""]
        partes += [(f"- **{a['titulo']}** ({a['risco_tipo']}, {a['risco_nivel']}, {quando(a, t)}): {a['descricao']}"
                    if a["titulo"] is not None else
                    f"- **`{a['risco_tipo']}`** ({a['risco_nivel']}, {quando(a, t)}): {t['sem_parafrase']}")
                   for a in f["alertas"]] or [t["nenhum"]]
        partes += ["", f"## {t['padroes']}", ""]
        partes += [f"- **{p['titulo']}** ({p['risco_nivel']}; {p['parece']}; {p['pessoas_distintas']}): "
                   f"{p['descricao']}" for p in f["padroes"]] or [t["nenhum"]]
        partes += ["", f"## {t['catalogo']}", ""]
        for c in f["ja_no_catalogo"]:
            partes.append(f"- `{c['behavior']}` ({c['parece']}; {c['pessoas_distintas']}; "
                          f"{t['boa']} {_ou(c['ocorrencias_boa_pratica'], t)}, "
                          f"{t['ma']} {_ou(c['ocorrencias_ma_pratica'], t)}"
                          + (f", {t['criticas']} {c['variantes_criticas']}" if c["variantes_criticas"] else "") + ")")
            partes += [f"  - {e['titulo']} ({e['parece']}): {e['motivo'] or t['sem_motivo']}" for e in c["encaixes"]]
        if not f["ja_no_catalogo"]:
            partes.append(t["nenhum"])
        partes += ["", f"_{RODAPE[lingua]}_", ""]
    return "\n".join(partes)


# ------------------------------------------------------------------------------------------------ a decisão do time

def decidir(estado: dict, grupo_id: str, situacao: str, motivo: str, em: str) -> None:
    """A decisão do time de enablement. O motivo passa pela máscara e é recusado se ela trocar algo."""
    g = estado["grupos"].get(grupo_id)
    if g is None or g["situacao"] == "ja_no_catalogo":
        raise ValueError("decidir: grupo que não existe, ou do catálogo")
    if situacao not in DECISOES_DO_TIME:
        raise ValueError("decidir: situação fora da lista")
    if not isinstance(motivo, str) or not motivo.strip() or mascara.Mascara().texto(motivo) != \
            unicodedata.normalize("NFC", motivo):
        raise ValueError("decidir: o motivo é texto sem dado de pessoa")
    g.update(situacao=situacao, decisao_motivo=motivo, decidido_em=em[:10])
    if situacao == "em_revisao":
        g["em_revisao_desde"] = em[:10]


def consolidar_rascunho(estado: dict, grupo_id: str, texto, termos=()) -> bool:
    """Decisão 7: troca o rascunho consolidado do grupo pelo que o classificador devolveu, se ele passa no formato
    (`erros_do_rascunho`), na máscara e nos termos proibidos, e mantém o `name`, o `parece` e o `risco_tipo` do grupo
    (o risco do estado não muda por aqui). Senão, o grupo segue com o rascunho que tinha. Devolve se trocou."""
    g = estado["grupos"].get(grupo_id)
    if not g or g.get("titulo") is None or erros_do_rascunho(texto):
        return False
    texto = _normal(texto)
    fm, meta, _ = _partes(texto)
    if (fm["name"], meta["parece"], meta["risco_tipo"]) != (catalogo.PREFIXO + g["titulo"], g["parece"],
                                                             g["risco_tipo"]):
        return False
    for t in textos_do_rascunho(texto):
        if mascara.Mascara().texto(t) != unicodedata.normalize("NFC", t) or _tem_termo(t, termos):
            return False
    g["rascunho"] = texto
    return True


def rascunho_behavior(estado: dict, grupo_id: str) -> str:
    """O `BEHAVIOR.md` provisório do grupo, `estado: candidato` (decisão 7), sem `ref` nem trecho: o rascunho
    consolidado (o do grupo de antes da decisão sai escrito no modelo), com as formas encontradas no fim. A skill
    `construir-behavior` o leva ao catálogo, em calibração; o passo é humano (filtros da D36 e da D58, casos
    construídos e o pedido de revisão)."""
    g = estado["grupos"][grupo_id]
    if g["titulo"] is None:
        raise ValueError("rascunho: o grupo do catálogo não tem rascunho")
    formas = [v for _, v in sorted(estado["variantes"].items()) if v["grupo_id"] == grupo_id]
    linhas = [rascunho_do_grupo(g).rstrip("\n"), "", "## Formas encontradas", ""]
    linhas += [f"- **{v['titulo']}** ({v['relacao']}): {v['descricao']}" for v in formas] or ["Nenhuma."]
    return "\n".join(linhas) + "\n"


def gravar_rascunho(restrito: Path, estado: dict, grupo_id: str) -> Path:
    destino = Path(restrito) / "descoberta" / "candidatos" / grupo_id / "BEHAVIOR.md"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(rascunho_behavior(estado, grupo_id).encode("utf-8"))
    return destino


def arrumar_rascunhos(restrito: Path, estado: dict) -> dict:
    """I2: depois de recontar, apaga a pasta do rascunho do grupo que saiu do estado e regrava o rascunho que mudou
    (o do promovido que perdeu uma variante pelo apagar, por exemplo). Só mexe em rascunho que já existe."""
    base = Path(restrito) / "descoberta" / "candidatos"
    conta = {"rascunhos_apagados": 0, "rascunhos_regravados": 0}
    for pasta in (sorted(p for p in base.iterdir() if p.is_dir()) if base.is_dir() else ()):
        g = estado["grupos"].get(pasta.name)
        if g is None or g["titulo"] is None:
            shutil.rmtree(pasta)
            conta["rascunhos_apagados"] += 1
            continue
        arquivo, texto = pasta / "BEHAVIOR.md", rascunho_behavior(estado, pasta.name).encode("utf-8")
        if not arquivo.is_file() or arquivo.read_bytes() != texto:
            arquivo.write_bytes(texto)
            conta["rascunhos_regravados"] += 1
    return conta


# ------------------------------------------------------------------------------------------------ a rodada

def pasta_da_rodada(restrito: Path, em: str) -> Path:
    return Path(restrito) / "descoberta" / "rodadas" / em[:10]


def arquivo_do_estado(restrito: Path) -> Path:
    return Path(restrito) / "descoberta" / "estado.json"


def _gravar_pedido(rodada: Path, etapa: str, chave: str, texto: str) -> str:
    caminho = rodada / "pedidos" / etapa / f"{chave}.md"
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(texto.encode("utf-8"))
    return str(caminho)


def _gravar_lista(rodada: Path, etapa: str, caminhos: list[str]) -> None:
    (rodada / f"pedidos-{etapa}.txt").write_bytes("".join(f"{etapa}\t{c}\n" for c in caminhos).encode("utf-8"))


def _resposta(rodada: Path, etapa: str, chave: str) -> str | None:
    caminho = rodada / "respostas" / etapa / f"{chave}.json"
    return caminho.read_bytes().decode("utf-8") if caminho.is_file() else None


def gravar_resposta(rodada: Path, etapa: str, chave: str, texto: str) -> None:
    caminho = Path(rodada) / "respostas" / etapa / f"{chave}.json"
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(texto.encode("utf-8"))


def _da_amostra(rodada: Path, conversas: list[dict]) -> list[dict]:
    por_id = {c["conversa_id"]: c for c in conversas}
    return [{**por_id[a["conversa_id"]], **a} for a in _ler_json(rodada / "amostra.json") if a["conversa_id"] in por_id]


def preparar_observador(rodada: Path, conversas: list[dict], julgadas=()) -> dict:
    """Passo 1: a amostra e os pedidos do observador."""
    rodada = Path(rodada)
    escolhidas, resumo = amostra(conversas, julgadas)
    rodada.mkdir(parents=True, exist_ok=True)
    (rodada / ARQ_ID_DA_RODADA).write_bytes(secrets.token_hex(8).encode("utf-8"))  # A1 da 7a: o dia não é único
    (rodada / "amostra.json").write_bytes(_bytes_json(escolhidas))
    por_id = {c["conversa_id"]: c for c in conversas}
    _gravar_lista(rodada, "observador", [_gravar_pedido(rodada, "observador", e["conversa_id"],
                                                        pedido_observador(por_id[e["conversa_id"]]["linhas"]))
                                         for e in escolhidas])
    return resumo


def preparar_cetico(rodada: Path, conversas: list[dict], termos=(), estritos=(), criticos=()) -> dict:
    """Passo 3: confere a resposta do observador e grava o pedido do cético (só para quem achou algum padrão), com os
    termos proibidos (3e-r1) e a regra estrita do padrão que pode virar alerta."""
    rodada = Path(rodada)
    conta, caminhos = {"sem_resposta": 0, "fora_do_formato": 0, "sem_padrao": 0, "pedidos": 0}, []
    for c in _da_amostra(rodada, conversas):
        texto = _resposta(rodada, "observador", c["conversa_id"])
        if texto is None:
            conta["sem_resposta"] += 1
        elif erros_observador(texto):
            conta["fora_do_formato"] += 1
        elif not _objeto(texto)[0]["padroes"]:
            conta["sem_padrao"] += 1
        else:
            conta["pedidos"] += 1
            caminhos.append(_gravar_pedido(rodada, "cetico", c["conversa_id"],
                                           pedido_cetico(c["linhas"], _objeto(texto)[0]["padroes"], termos, estritos,
                                                         criticos)))
    _gravar_lista(rodada, "cetico", caminhos)
    return conta


ARQ_VERSAO = "versao_descoberta.txt"
ARQ_ID_DA_RODADA = "id.txt"
# D116 (2): as conversas do fecho que a rodada leva ao classificador, [{conversa_id, pessoa_id, dia, contagem,
# candidatos}], só com a paráfrase (o job as põe na rodada quando ela abre, `job._parte_descoberta`)
ARQ_FECHO = "fecho.json"


def ler_fecho(rodada: Path) -> list[dict]:
    arq = Path(rodada) / ARQ_FECHO
    return _ler_json(arq) if arq.is_file() else []


def gravar_fecho(rodada: Path, entradas: list[dict]) -> None:
    rodada = Path(rodada)
    rodada.mkdir(parents=True, exist_ok=True)
    (rodada / ARQ_FECHO).write_bytes(_bytes_json(entradas))


def _id_da_rodada(rodada: Path) -> str | None:
    arq = Path(rodada) / ARQ_ID_DA_RODADA
    return arq.read_bytes().decode("utf-8").strip() or None if arq.is_file() else None


def preparar_classificador(rodada: Path, conversas: list[dict], catalogo: list[dict], estado: dict, termos,
                           sal, criticos=None) -> dict:
    """Passo 5: fecha o debate e grava o pedido do classificador de cada candidato. Os `criticos` (os da Instalação;
    sem eles, os do Core) ficam fora do fecho também aqui (S2 da 7a): o fecho guardado antes de a Instalação
    endurecer um tipo não faz nascer alerta."""
    rodada = Path(rodada)
    conta = {"sem_resposta_do_cetico": 0, "cetico_fora_do_formato": 0}
    candidatos, caminhos = [], []
    for c in _da_amostra(rodada, conversas):
        obs = _resposta(rodada, "observador", c["conversa_id"])
        if obs is None or erros_observador(obs) or not _objeto(obs)[0]["padroes"]:
            continue
        observador = _objeto(obs)[0]
        cet = _resposta(rodada, "cetico", c["conversa_id"])
        if cet is None:
            conta["sem_resposta_do_cetico"] += 1
            continue
        if erros_cetico(cet, len(observador["padroes"])):
            conta["cetico_fora_do_formato"] += 1
            continue
        novos, c_conta = fechar_debate(c, observador, _objeto(cet)[0], termos, sal)
        for k, v in c_conta.items():
            conta[k] = conta.get(k, 0) + v
        candidatos += novos
    # D116 (2): os candidatos do fecho entram aqui, sem observador nem cético na rodada (a sessão já os fez)
    do_fecho, conta["fecho"] = candidatos_do_fecho(ler_fecho(rodada), termos, sal, criticos)
    candidatos += do_fecho
    for cand in candidatos:
        lista = parecidos(cand, estado)
        formas = formas_parecidas(cand, estado, lista)
        # os alvos que a resposta pode dar: os grupos (o original de cada um) e as formas da lista (fase 7)
        cand["parecidos"] = [g["grupo_id"] for g in lista] + [f["forma_id"] for f in formas]
        caminhos.append(_gravar_pedido(rodada, "classificador", cand["candidato_id"],
                                       pedido_classificador(cand, catalogo, lista, formas=formas)))
    (rodada / "candidatos.json").write_bytes(_bytes_json(candidatos))
    (rodada / "contagens.json").write_bytes(_bytes_json(conta))
    # N2 da 7a na 3e-r3: a versão do que o classificador leu nestes pedidos, para cada forma levá-la à tabela
    (rodada / ARQ_VERSAO).write_bytes((catalogo[0]["versao_descoberta"] if catalogo else "").encode("utf-8"))
    _gravar_lista(rodada, "classificador", caminhos)
    return conta


def _de_novo(rodada: Path) -> dict[str, list[str]]:
    """Os pedidos que já voltaram ao agente pelo motivo longo, por etapa."""
    arq = Path(rodada) / "de-novo.json"
    return _ler_json(arq) if arq.is_file() else {}


def _marcar_de_novo(rodada: Path, etapa: str, chave: str) -> None:
    marcados = _de_novo(rodada)
    marcados[etapa] = sorted(set(marcados.get(etapa, [])) | {chave})
    (Path(rodada) / "de-novo.json").write_bytes(_bytes_json(marcados))


def _so_motivo_longo(texto, alvos, nomes_catalogo) -> bool:
    return (erros_classificador(texto, alvos, nomes_catalogo) == [ERRO_MOTIVO_LONGO]
            and not erros_classificador(texto, alvos, nomes_catalogo, motivo_longo_vale=True))


def _classificacao(rodada: Path, etapa: str, chave: str, alvos, nomes_catalogo=()) -> dict | None:
    """A resposta válida, ou None. A que só tem o motivo longo, depois da volta, segue com `MOTIVO_LONGO_DEMAIS`."""
    texto = _resposta(rodada, etapa, chave)
    if texto is None:
        return None
    if not erros_classificador(texto, alvos, nomes_catalogo):
        return _objeto(texto)[0]
    if chave in _de_novo(rodada).get(etapa, []) and _so_motivo_longo(texto, alvos, nomes_catalogo):
        return {**_objeto(texto)[0], "motivo": MOTIVO_LONGO_DEMAIS}
    return None


def _alvos(rodada: Path, etapa: str, chave: str, nomes_catalogo=()) -> tuple[list, list]:
    """(grupos, nomes do catálogo) contra os quais a resposta do pedido é conferida."""
    if etapa == "juntar":
        return _ler_json(Path(rodada) / "juntar.json")[chave], []
    cand = next(c for c in _ler_json(Path(rodada) / "candidatos.json") if c["candidato_id"] == chave)
    return cand["parecidos"], list(nomes_catalogo)


def pedir_de_novo(rodada: Path, etapa: str, nomes_catalogo=()) -> int:
    """O modo manual do motivo longo (3e-r2): a resposta que só falha nele volta uma vez ao agente. O pedido ganha a
    nota da segunda volta com o erro, a resposta sai e o pedido fica pendente. Devolve quantos voltaram."""
    rodada = Path(rodada)
    if etapa not in ETAPAS_COM_MOTIVO or not (rodada / f"pedidos-{etapa}.txt").is_file():
        return 0
    ja = set(_de_novo(rodada).get(etapa, []))
    n = 0
    for linha in (rodada / f"pedidos-{etapa}.txt").read_bytes().decode("utf-8").splitlines():
        if not linha.strip():
            continue
        caminho = Path(linha.split("\t", 1)[1])
        chave = caminho.stem
        texto = _resposta(rodada, etapa, chave)
        if chave in ja or texto is None or not _so_motivo_longo(texto, *_alvos(rodada, etapa, chave, nomes_catalogo)):
            continue
        caminho.write_bytes((caminho.read_bytes().decode("utf-8") + "\n\n" + modelo_mod.NOTA_DA_SEGUNDA_VOLTA
                             + "\n- " + ERRO_MOTIVO_LONGO).encode("utf-8"))
        (rodada / "respostas" / etapa / f"{chave}.json").unlink()
        _marcar_de_novo(rodada, etapa, chave)
        n += 1
    return n


def preparar_juntar(rodada: Path) -> dict:
    """Passo 6, a 2ª passada: com 2 candidatos `novo` ou mais na rodada, grava o pedido de cada novo, do segundo em
    diante, contra os novos antes dele (os mais parecidos, até `PARECIDOS`). Sem isso, dois do mesmo padrão na mesma
    rodada viravam dois grupos, porque a 1ª passada só vê os grupos de antes da rodada."""
    rodada = Path(rodada)
    candidatos = _ler_json(rodada / "candidatos.json") if (rodada / "candidatos.json").is_file() else []
    novos = [c for c in candidatos
             if (_classificacao(rodada, "classificador", c["candidato_id"], c["parecidos"]) or {}).get("classe") == "novo"]
    irmaos, caminhos = {}, []
    if len(novos) >= 2:
        for i, cand in enumerate(novos[1:], 1):
            antes = [{"grupo_id": n["candidato_id"], "titulo": n["nome"], "descricao": n["intencao"],
                      "rascunho": n.get("rascunho")} for n in novos[:i]]
            lista = _mais_parecidos(cand, antes, PARECIDOS)
            irmaos[cand["candidato_id"]] = [g["grupo_id"] for g in lista]
            caminhos.append(_gravar_pedido(rodada, "juntar", cand["candidato_id"], pedido_juntar(cand, lista)))
    (rodada / "juntar.json").write_bytes(_bytes_json(irmaos))
    _gravar_lista(rodada, "juntar", caminhos)
    return {"novos": len(novos), "pedidos": len(caminhos)}


def validador(rodada: Path, etapa: str, chave: str, nomes_catalogo=()):
    """O validador de formato de um pedido (o do `julgar_dossies`, que tem a segunda volta)."""
    rodada = Path(rodada)
    if etapa == "observador":
        return erros_observador
    if etapa == "cetico":
        n = len(_objeto(_resposta(rodada, "observador", chave))[0]["padroes"])
        return lambda t: erros_cetico(t, n)
    alvos, nomes = _alvos(rodada, etapa, chave, nomes_catalogo)
    voltas: list[list[str]] = []

    def validar(t) -> list[str]:
        """Na volta pedida só pelo motivo longo (3e-r2), o motivo longo passa; o `consolidar` o troca."""
        erros = erros_classificador(t, alvos, nomes, motivo_longo_vale=voltas[-1:] == [[ERRO_MOTIVO_LONGO]])
        voltas.append(erros)
        return erros
    return validar


def responder_com_modelo(rodada: Path, etapa: str, modelo, orcamento: int | None, nomes_catalogo=(),
                         sistema: str = "", usos: list | None = None) -> dict:
    """O modo automático de um passo: um `modelo.julgar_dossies` por pedido, com o validador dele, e o orçamento em
    tokens descontado a cada um. Cada chamada leva o esquema da etapa (`esquema_da_etapa`), e a resposta passa pelo
    validador mesmo assim. Grava as respostas válidas. {resumo, uso}; o uso vai ao custo na etapa `descoberta`.
    Crítica da fase 7: o pedido que já tem resposta (a rodada que parou no orçamento e segue noutra carga) não é pago
    de novo; e `usos`, quando vem, recebe o uso de cada pedido assim que ele volta (não se perde numa exceção)."""
    rodada = Path(rodada)
    esquema = esquema_da_etapa(etapa)
    lista = (rodada / f"pedidos-{etapa}.txt").read_bytes().decode("utf-8")
    pedidos, _ = modelo_mod.ler_dossies(lista)
    resumo = {"pedidos": len(pedidos), "respondidos": 0, "sem_resposta": 0, "fora_por_orcamento": 0, "tokens": 0}
    uso: dict[str, dict] = {}
    for i, (_, caminho) in enumerate(pedidos):
        chave = Path(caminho).stem
        if (rodada / "respostas" / etapa / f"{chave}.json").is_file():
            resumo["respondidos"] += 1
            continue
        restante = None if orcamento is None else orcamento - resumo["tokens"]
        if restante is not None and restante <= 0:
            resumo["fora_por_orcamento"] = sum(not (rodada / "respostas" / etapa / f"{Path(c).stem}.json").is_file()
                                               for _, c in pedidos[i:])
            break
        r = modelo_mod.julgar_dossies([(etapa, caminho)], modelo, validador(rodada, etapa, chave, nomes_catalogo),
                                      restante, sistema, esquema=esquema)
        if usos is not None:
            usos.extend(r["uso"])
        resumo["tokens"] += r["resumo"]["tokens"]
        for j in r["julgados"]:
            gravar_resposta(rodada, etapa, chave, j["texto"])
            resumo["respondidos"] += 1
            if etapa in ETAPAS_COM_MOTIVO and j["voltas"] > 1 and _so_motivo_longo(
                    j["texto"], *_alvos(rodada, etapa, chave, nomes_catalogo)):
                _marcar_de_novo(rodada, etapa, chave)
        resumo["sem_resposta"] += not r["julgados"]
        for u in r["uso"]:
            soma = uso.setdefault(u["modelo"], {**{k: 0 for k in u if k not in ("dimensao", "modelo")},
                                                "etapa": "descoberta", "modelo": u["modelo"]})
            for k, v in u.items():
                if k not in ("dimensao", "modelo"):
                    soma[k] += v
    return {"resumo": resumo, "uso": [uso[m] for m in sorted(uso)]}


def consolidar(rodada: Path, destino, estado_arquivo: Path, sal, nomes_catalogo, config: dict | None,
               carregado_em: str, textos_individuais: bool = True, congela_dias: int | None = None) -> dict:
    """Passo 7: aplica as respostas do classificador (a 2ª passada junta um novo ao grupo de um novo anterior da
    rodada), grava as ocorrências, publica e apaga a pasta da rodada (que tem o texto mascarado). O resumo traz as
    classes finais, para medir o `ja_no_catalogo` contra o `novo` (E5), e quantos a 2ª passada juntou.
    Com `textos_individuais` desligado (a chave da Instalação), a ocorrência sai sem o trecho e sem o porquê. Com
    `congela_dias`, os meses fechados das variações não se recalculam (`publicar`, com o dia do `carregado_em`)."""
    rodada = Path(rodada)
    estado = ler_estado(estado_arquivo)
    # pessoas-10 da auditoria 0.12.2: o id da rodada (gravado quando ela abre; o dia não basta, A1 da 7a) vai ao
    # estado na mesma gravação que a soma dela. Se a pasta sobrou (a falha veio depois do estado e antes do rmtree),
    # ela só sai: a amostra não entra de novo nos alertas. A lista guarda só os ids das pastas que ainda existem
    rid = _id_da_rodada(rodada)
    abertas = {_id_da_rodada(r) for r in rodada.parent.iterdir()} if rodada.parent.is_dir() else set()
    estado["rodadas_consolidadas"] = [i for i in estado["rodadas_consolidadas"] if i in abertas]
    if rid and rid in estado["rodadas_consolidadas"]:
        shutil.rmtree(rodada)
        estado["rodadas_consolidadas"].remove(rid)
        gravar_estado(estado_arquivo, estado)
        return {"ja_consolidada": True}
    candidatos = _ler_json(rodada / "candidatos.json") if (rodada / "candidatos.json").is_file() else []
    conta = _ler_json(rodada / "contagens.json") if (rodada / "contagens.json").is_file() else {}
    irmaos = _ler_json(rodada / "juntar.json") if (rodada / "juntar.json").is_file() else {}
    versao = (rodada / ARQ_VERSAO).read_bytes().decode("utf-8").strip() if (rodada / ARQ_VERSAO).is_file() else ""
    classes = {k: 0 for k in CLASSES}
    linhas, sem_classe, juntados, longos, forma_do_novo, riscos = [], 0, 0, 0, {}, {}
    consolidados = {True: 0, False: 0}  # decisão 7: o rascunho consolidado que o classificador devolveu
    # D118: o time no dia da conversa, pela mesma regra da `person_behavior_observation` (o da `judged_conversation`;
    # sem ela, o da pessoa); e os termos com os times do cadastro, como no cético
    individuais = destino.individuais()
    pessoas_time = {p["person_id"]: p.get("team_id") for p in individuais["person"]}
    time_da_conversa = {c["conversation_id"]: c.get("team_id_at_time")
                        for c in individuais.get("judged_conversation", [])}
    termos = termos_proibidos(sorted({t for t in pessoas_time.values() if t}), config)
    for cand in candidatos:
        cid = cand["candidato_id"]
        resposta = _classificacao(rodada, "classificador", cid, cand["parecidos"], nomes_catalogo)
        if resposta is None:
            sem_classe += 1
            continue
        novo = resposta["classe"] == "novo"
        if novo and cid in irmaos:
            junta = _classificacao(rodada, "juntar", cid, irmaos[cid])
            if junta and junta["classe"] != "novo" and junta["alvo"] in forma_do_novo:
                # fase 7: o alvo é a forma em que o novo anterior caiu (a duplicata soma nela; a variante vai ao
                # grupo dela)
                resposta, juntados = {**junta, "alvo": forma_do_novo[junta["alvo"]]}, juntados + 1
        classes[_classe_final(estado, resposta)] += 1
        longos += resposta.get("motivo") == MOTIVO_LONGO_DEMAIS
        time_id = time_da_conversa.get(cand["conversa_id"]) or pessoas_time.get(cand["pessoa_id"])
        linha = aplicar_classificacao(estado, cand, resposta, sal, carregado_em, versao or None, time_id)
        if resposta["classe"] in ("duplicata_de", "variante_de") and resposta.get("rascunho") is not None:
            ok = consolidar_rascunho(estado, linha["new_behavior_id"], resposta["rascunho"], termos)
            consolidados[ok] += 1
        if novo:  # o seguinte que se juntar a este vai à forma dele, mesmo que ele tenha se juntado a outro
            forma_do_novo[cid] = linha["variation_id"]
        linhas.append(linha)
        riscos[linha["variation_id"]] = riscos_da_linha(estado, linha, cand["risco_tipo"])
    textos = textos_da_descoberta(linhas, riscos, termos, tipos_criticos(config))
    if not textos_individuais:
        textos["desligados"] = sum(o.get(c) is not None for o in linhas for c in ("evidence", "rationale"))
        for o in linhas:
            o["evidence"] = o["rationale"] = None
    if linhas:
        destino.gravar_ocorrencias_descoberta(linhas)
    amostrados = _ler_json(rodada / "amostra.json") if (rodada / "amostra.json").is_file() else []
    amostrados += ler_fecho(rodada)  # D116 (2): quem veio pelo fecho conta nas pessoas do alerta, como no K
    alertas = estado["alertas"]
    alertas["pessoas_desde"] = sorted(set(alertas["pessoas_desde"]) | {a["pessoa_id"] for a in amostrados})
    for a in amostrados:  # I1: por mês, para o alerta só levar o mês que teve `K_ALERTA` pessoas
        mes = _mes(a["dia"])
        alertas["pessoas_por_mes"][mes] = sorted(set(alertas["pessoas_por_mes"].get(mes, [])) | {a["pessoa_id"]})
    publicado = publicar(destino, estado, pessoas_time, config, sal=sal, hoje=carregado_em[:10],
                         congela_dias=congela_dias)
    rascunhos = arrumar_rascunhos(Path(estado_arquivo).parent.parent, estado)
    descartadas, estado["rodadas_descartadas_pelo_apagar"] = estado["rodadas_descartadas_pelo_apagar"], 0
    if rid:
        estado["rodadas_consolidadas"].append(rid)
    gravar_estado(estado_arquivo, estado)
    shutil.rmtree(rodada)
    if rid:  # a pasta saiu: o id sai também (se esta gravação falhar, a próxima consolidação o tira)
        estado["rodadas_consolidadas"].remove(rid)
        gravar_estado(estado_arquivo, estado)
    return {**conta, "classes": classes, "sem_classificacao": sem_classe, "juntados_na_rodada": juntados,
            "motivos_longos_demais": longos, "ocorrencias": len(linhas), "rodadas_descartadas_pelo_apagar": descartadas,
            "rascunhos_consolidados": consolidados[True], "rascunhos_consolidados_recusados": consolidados[False],
            "textos": textos, **rascunhos, **publicado}


def republicar(restrito: Path, destino, config: dict | None = None, sal=None, hoje: str | None = None,
               congela_dias: int | None = None) -> dict:
    """Reconta do estado e publica, fora da consolidação. Sem estado, nada. Só contagens.

    Fase 7 ("limpar e atrasar", decisão do dono do produto): o job não a chama mais depois do apagar (era o pessoas-4
    da auditoria 0.12.2), porque a publicação só do apagar, comparada com a anterior, isolaria a pessoa. A conta sem
    ela sai na consolidação seguinte, junto com o que ela traz. Fica para os testes e para um uso manual do admin."""
    caminho = arquivo_do_estado(restrito)
    if not caminho.is_file():
        return {}
    estado = ler_estado(caminho)
    pessoas_time = {p["person_id"]: p.get("team_id") for p in destino.individuais()["person"]}
    publicado = publicar(destino, estado, pessoas_time, config, sal=sal, hoje=hoje, congela_dias=congela_dias)
    rascunhos = arrumar_rascunhos(Path(restrito), estado)
    gravar_estado(caminho, estado)
    return {**rascunhos, **publicado}


def tirar_pessoas(restrito: Path, pessoa_ids) -> int:
    """O apagar no restrito (a junção chama junto do `custo_rodada.tirar_pessoas`): tira as pessoas da amostra
    acumulada dos alertas (no todo e por mês, I1) e apaga a rodada ainda não consolidada que tem conversa delas, com
    as conversas dos outros (o lado seguro). Devolve quantas rodadas saíram e as conta no estado, para o resumo da
    próxima consolidação (I4). As ocorrências saem pelo `DO_APAGAR`; a próxima publicação reconta e arruma os
    rascunhos (I2)."""
    fora, n = set(pessoa_ids), 0
    base = Path(restrito) / "descoberta" / "rodadas"
    for rodada in (sorted(base.iterdir()) if base.is_dir() else ()):
        a = rodada / "amostra.json"
        if any(x["pessoa_id"] in fora for x in (_ler_json(a) if a.is_file() else []) + ler_fecho(rodada)):
            shutil.rmtree(rodada)
            n += 1
    caminho = arquivo_do_estado(restrito)
    if caminho.is_file() or n:
        estado = ler_estado(caminho)
        alertas = estado["alertas"]
        alertas["pessoas_desde"] = [p for p in alertas["pessoas_desde"] if p not in fora]
        alertas["pessoas_por_mes"] = {m: [p for p in ps if p not in fora] for m, ps in alertas["pessoas_por_mes"].items()
                                      if any(p not in fora for p in ps)}
        estado["rodadas_descartadas_pelo_apagar"] += n
        gravar_estado(caminho, estado)
    return n

"""A interface das fontes de conversas e o núcleo da coleta (M26, frente 3a; D86, arquitetura §2.2).

Um adaptador por fonte, cada um num arquivo desta pasta, com uma classe `Adaptador(Fonte)`. O nome da ferramenta só
aparece no arquivo do adaptador (D4). Cada adaptador declara três constantes, conferidas por `conferir_adaptador`:
- `NOME`: o nome do adaptador (minúsculas, dígitos e `_`);
- `TIPO`: um de `TIPOS`;
- `FILTRA_POR_USUARIO`: `"sim"` (a fonte lista só as sessões das identidades dadas) ou `"nao"` (entrega o texto de
  todos). Com `"nao"`, a fonte só liga se a configuração tiver, para ela, o passo do admin com a frase `PASSO_DO_ADMIN`.

**A ordem que protege quem está fora do escopo (`coletar`):**
1. o adaptador recebe só as identidades de quem está no cadastro sem pedido de apagar (`cadastro.Ligacao`) e lista
   as sessões delas;
2. cada sessão entra uma vez só, mesmo listada por mais de uma identidade da pessoa; listada com donos diferentes,
   fica sem identidade. A sessão sem identidade fica fora e é contada, sem valor; a de identidade fora da lista é descartada sem contar
   nada (com `"nao"`) ou derruba a coleta (com `"sim"`: é quebra de contrato do adaptador);
3. com o início da observação da pessoa (`Ligacao.desde`, quando o cadastro o dá), a sessão que começa antes dele (os
   dois em UTC) é descartada sem busca e sem contar (§5.2), e a que vem sem início legível fica fora sem busca, com o
   motivo `data_ilegivel`. Sem o `desde`, não há corte;
4. a conversa aberta (termina depois de `fechadas_ate`, ou não tem fim) fica fora e é contada;
5. só então o núcleo calcula o `pessoa_id` e o `conversa_id` (o adaptador nunca calcula pseudônimo) e busca o texto.
   Antes da máscara, com o `desde`, o `chave.janela.inicio` do cabeçalho buscado é conferido de novo contra ele: antes
   dele, a conversa fica fora com o motivo `antes_do_inicio`; sem ele legível, com `data_ilegivel`. Se o cabeçalho diz
   o dono e ele não é a pessoa da listagem, fica fora com `identidade_diferente`. Depois, mascara e, com a lista de
   valores proibidos, confere; com sobra, fica fora.

Nenhuma mensagem de erro e nenhum resumo levam identidade, sessão ou texto. O erro do adaptador sobe como veio.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

_PESSOAS = Path(__file__).resolve().parents[1]
if str(_PESSOAS) not in sys.path:
    sys.path.insert(0, str(_PESSOAS))

TIPOS = ("conversa_pronta", "telemetria", "vereditos_prontos", "sintetico")
FILTRA = ("sim", "nao")
PASSO_DO_ADMIN = "esta fonte entrega o texto de todos; o módulo descarta o de quem não está no cadastro antes de gravar"
_NOME = re.compile(r"[a-z][a-z0-9_]{0,39}")
IDENTIDADE_NO_CABECALHO = ("identidade", "usuario", "email")  # o dono, se o cabeçalho buscado o traz


class FonteRecusada(Exception):
    """A fonte não pode ser usada como está (configuração faltando, identidade fora do cadastro). A mensagem nunca
    traz identificador nem texto."""


class Fonte:
    """A interface de uma fonte. `listar_sessoes` devolve `[{sessao, identidade, superficie, inicio, fim}]`, sem
    conteúdo e só das identidades dadas; `buscar_conversa` devolve as linhas de um `conversa/1` ou `conversa/2`."""

    NOME = ""
    TIPO = ""
    FILTRA_POR_USUARIO = ""
    VERSAO = "1"

    def listar_sessoes(self, janela: dict | None, identidades) -> list[dict]:
        raise NotImplementedError

    def buscar_conversa(self, sessao: str) -> list[dict]:
        raise NotImplementedError


def conferir_adaptador(fonte) -> None:
    """As três constantes do adaptador. Fora do formato, `FonteRecusada`."""
    if not isinstance(fonte.NOME, str) or not _NOME.fullmatch(fonte.NOME):
        raise FonteRecusada("o adaptador não declara um NOME válido")
    if fonte.TIPO not in TIPOS:
        raise FonteRecusada(f"o adaptador declara um TIPO fora de {TIPOS}")
    if fonte.FILTRA_POR_USUARIO not in FILTRA:
        raise FonteRecusada(f"o adaptador declara FILTRA_POR_USUARIO fora de {FILTRA}")


def ligar(fonte, config: dict | None) -> None:
    """Confere o adaptador e, com `"nao"`, o passo do admin: `config["fontes"][NOME]["passo_do_admin"]` com a frase
    exata. Sem ele, a fonte não liga."""
    conferir_adaptador(fonte)
    if fonte.FILTRA_POR_USUARIO == "sim":
        return
    da_fonte = (((config or {}).get("fontes") or {}).get(fonte.NOME) or {})
    if not isinstance(da_fonte, dict) or da_fonte.get("passo_do_admin") != PASSO_DO_ADMIN:
        raise FonteRecusada("esta fonte entrega o texto de todos e só liga com o passo do admin na configuração: "
                            f"\"{PASSO_DO_ADMIN}\"")


def _aberta(fim, fechadas_ate: str) -> bool:
    return not isinstance(fim, str) or not fim or fim > fechadas_ate


def _antes_do_inicio(inicio, desde) -> str | None:
    """None sem o `desde` (sem corte), ou se o início é o `desde` ou depois, os dois em UTC (P6: por instante, não por
    dia). Senão, o motivo: `data_ilegivel` (sem início, ou fora do formato: o fim não diz quando a conversa começou;
    F1-b) ou `antes_do_inicio`."""
    import contrato
    if desde is None:
        return None
    comeco, marco = contrato.instante_utc(inicio), contrato.instante_utc(desde)
    if comeco is None or marco is None:
        return "data_ilegivel"
    return "antes_do_inicio" if comeco < marco else None


def _inicio_do_cabecalho(linhas):
    """O `chave.janela.inicio` do cabeçalho da conversa buscada (`conversa/1`), ou None."""
    cabecalho = linhas[0] if isinstance(linhas, list) and linhas and isinstance(linhas[0], dict) else {}
    chave = cabecalho.get("chave") if isinstance(cabecalho.get("chave"), dict) else {}
    janela = chave.get("janela") if isinstance(chave.get("janela"), dict) else {}
    return janela.get("inicio")


def _dono_confere(linhas, ligacao, canonica: str) -> bool:
    """Reforço: se o cabeçalho da conversa buscada diz o dono (numa das chaves de `IDENTIDADE_NO_CABECALHO`), ele tem
    de ser a pessoa da listagem. O `conversa/1` de hoje não traz o dono, e aí vale só a conferência da listagem."""
    cabecalho = linhas[0] if isinstance(linhas, list) and linhas and isinstance(linhas[0], dict) else {}
    for chave in IDENTIDADE_NO_CABECALHO:
        if chave in cabecalho and ligacao.canonica(cabecalho[chave]) != canonica:
            return False
    return True


def _uma_por_sessao(sessoes: list[dict], ligacao) -> list[tuple[int, dict]]:
    """(posição na listagem, sessão), uma por id de sessão, antes do teto, das contagens e das recusas (crítica da fase
    7: a pessoa com outras identidades tinha a mesma sessão listada uma vez por identidade). Fica a primeira, na posição
    dela. Se as listagens da mesma sessão dizem donos diferentes (duas pessoas do cadastro, ou uma com e outra sem
    dono), a sessão sai sem identidade: fica fora e é contada uma vez."""
    import copy
    ordem, por_id = [], {}
    for posicao, s in enumerate(sessoes, 1):
        sid = s["sessao"]
        if sid not in por_id:
            por_id[sid] = (posicao, s, set())
            ordem.append(sid)
        identidade = s.get("identidade")
        tem = isinstance(identidade, str) and identidade.strip()
        por_id[sid][2].add(ligacao.canonica(identidade) if tem else None)
    saida = []
    for sid in ordem:
        posicao, s, donos = por_id[sid]
        if len(donos) > 1:
            s = dict(copy.deepcopy(s), identidade=None)
        saida.append((posicao, s))
    return saida


def coletar(fonte, janela: dict | None, ligacao, sal, config: dict | None, fechadas_ate: str, nomes=None,
            proibidos: dict | None = None) -> tuple[list[dict], dict]:
    """(conversas, resumo) de uma fonte, na ordem que protege quem está fora do escopo.

    `ligacao` é a `cadastro.Ligacao` do momento; `fechadas_ate` (ISO, UTC) separa a conversa fechada da aberta.
    Cada conversa é `{pessoa_id, conversa_id, sessao_fim, linhas}`, com as linhas já mascaradas. O resumo só tem
    contagens: `listadas`, `sem_identidade`, `abertas`, `sobras_da_mascara`, `coletadas`, e `recusadas`
    (`[{linha, motivo}]`, a linha é a posição da sessão na listagem, para `load_rejected`, nas colunas `line` e `reason`)."""
    import contrato
    import mascara

    ligar(fonte, config)
    identidades = ligacao.identidades()
    sessoes = fonte.listar_sessoes(janela, sorted(identidades)) if identidades else []
    if not isinstance(sessoes, list):
        raise FonteRecusada("o adaptador não devolveu uma lista de sessões")
    # a listagem inteira é conferida antes de qualquer busca: a quebra de contrato para a coleta sem ler nada
    for s in sessoes:
        if not isinstance(s, dict) or not isinstance(s.get("sessao"), str) or not s["sessao"].strip():
            raise FonteRecusada("o adaptador listou uma sessão fora do formato")
        identidade = s.get("identidade")
        if fonte.FILTRA_POR_USUARIO == "sim" and isinstance(identidade, str) and identidade.strip() \
                and ligacao.canonica(identidade) is None:
            raise FonteRecusada("o adaptador diz que filtra por usuário e listou uma sessão de quem não está na "
                                "lista: a coleta para")
    resumo = {"listadas": 0, "sem_identidade": 0, "abertas": 0, "sobras_da_mascara": 0, "coletadas": 0,
              "recusadas": []}
    conversas = []
    for posicao, s in _uma_por_sessao(sessoes, ligacao):
        identidade = s.get("identidade")
        if not isinstance(identidade, str) or not identidade.strip():
            resumo["sem_identidade"] += 1
            resumo["recusadas"].append({"linha": posicao, "motivo": "sem_identidade"})
            continue
        canonica = ligacao.canonica(identidade)
        if canonica is None:
            continue  # quem está fora do cadastro (só na fonte `nao`): nem contado, nem pseudônimo, nem busca
        desde = ligacao.desde(canonica)
        motivo = _antes_do_inicio(s.get("inicio"), desde)
        if motivo == "antes_do_inicio":
            continue  # F1: a conversa de antes do início da observação está fora do escopo; nem contada
        if motivo:  # sem início legível: fora, sem busca, contada sem valor
            resumo["recusadas"].append({"linha": posicao, "motivo": motivo})
            continue
        resumo["listadas"] += 1
        if _aberta(s.get("fim"), fechadas_ate):
            resumo["abertas"] += 1
            continue
        pid = contrato.pessoa_id(canonica, sal)
        cid = contrato.conversa_id(s["sessao"], sal)
        brutas = fonte.buscar_conversa(s["sessao"])
        # F1-b: a lista e o cabeçalho podem divergir; o início que vale é também o da conversa buscada
        motivo = _antes_do_inicio(_inicio_do_cabecalho(brutas), desde)
        if motivo:
            resumo["recusadas"].append({"linha": posicao, "motivo": motivo})
            continue
        if not _dono_confere(brutas, ligacao, canonica):
            resumo["recusadas"].append({"linha": posicao, "motivo": "identidade_diferente"})
            continue
        linhas = mascara.mascarar_conversa(brutas, nomes)
        if proibidos and mascara.conferir(linhas, proibidos):
            resumo["sobras_da_mascara"] += 1
            continue
        conversas.append({"pessoa_id": pid, "conversa_id": cid, "sessao_fim": s["fim"], "linhas": linhas})
        resumo["coletadas"] += 1
    return conversas, resumo

"""Módulo de conexão com monitoramento (D55, frente F3 do juiz novo): a interface agnóstica.

Peça da **Plataforma**, fora do plugin: roda sem sessão aberta, com a credencial da empresa (exceção aceita à D42).
Não entra em `bep/` nem no pacote. Só lê; não grava nada em disco nem na ferramenta.

O que faz: recebe o id da sessão do Claude, a janela de tempo e, se se souber, a superfície; pede à ferramenta de
monitoramento, por um adaptador, os registros de telemetria daquela conversa; e devolve os eventos da conversa no
formato `conversa/1` da F1 (`ferramentas/juiz_medidor/FORMATO.md`, branch `juiz-medidor`), o nível da fonte (N1 a
N3, como lá) e o que faltou. Nunca inventa evento: cada evento leva em `fonte.uuid` o `ref` do registro de onde saiu.

Como se escreve um adaptador novo (D4: o nome da ferramenta só aparece no adaptador e nos exemplos):
1. um arquivo em `adaptadores/<nome>.py`, com uma classe `Adaptador(Fonte)`;
2. `buscar_registros(sessao_claude, inicio, fim, superficie)` devolve uma lista de registros, cada um um dict
   `{"evento", "em", "atributos", "ref", "sequencia", "sessao"}` (ver `conferir_registro`):
   - `evento`: o nome do evento da telemetria do Claude (`user_prompt`, `claude_code.tool_result` etc.);
   - `em`: a hora do evento, ISO 8601 com fuso;
   - `atributos`: os atributos do evento como a ferramenta os guardou (dict);
   - `ref`: o id do registro na ferramenta, para a citação voltar ao lugar;
   - `sequencia`: o `event.sequence`, ou None;
   - `sessao` (opcional): a sessão que a ferramenta dá ao registro (o id da sessão do trace, por exemplo), nunca a
     sessão pedida copiada. O núcleo só aceita o registro com uma confirmação positiva: o `session.id` dos atributos
     ou esta; sem nenhuma, ou com outra, o registro fica de fora, e se só sobrar isso a busca falha alto;
   - `recebido_em` (opcional): quando a ferramenta recebeu o registro, ISO 8601 com fuso, se ela o guarda. O uso
     (`uso.py`) o leva, para o mês já publicado reconhecer o uso que chegou depois (X2 da 7a);
3. a credencial vem do ambiente, por nome de variável, lida a cada chamada; nunca de arquivo, nunca guardada no
   objeto, nunca em mensagem de erro nem em log;
4. rede só pela biblioteca padrão (`urllib`), com o transporte injetável para o teste com dublê; sem seguir
   redirecionamento (a credencial iria a outro endereço) e com `http://` só para endereço local;
5. paginação até o fim: sem os metadados de página, falha alto; nunca devolve só a primeira página;
6. erro de credencial vira `ErroDeAutenticacao`; resposta que não tem o formato esperado vira
   `RespostaForaDoFormato` (falha alto, nunca devolve lista parcial); o resto, `ErroDeFonte`;
7. opcional (D107): `listar_registros_por_evento(evento, inicio, fim)` devolve os registros de um evento de **todas**
   as sessões na janela, no mesmo contrato, para o `uso.chamadas_de_skill`. Sem ele, a operação sai `sem_dado`;
8. a segunda operação de todo adaptador (fase 3 do framework): `listar_sessoes_do_usuario(identidade, inicio, fim)`
   devolve as sessões de **uma** pessoa que têm registro na janela, `[{sessao, identidade, superficie, inicio, fim}]`,
   sem conteúdo. O `identidade` de cada sessão é o dono que a ferramenta diz (nunca a identidade pedida copiada); a
   sessão com dois donos sai com `identidade` nula, e o núcleo a deixa de fora. É o filtro do cadastro: a fonte das
   pessoas (`plataforma/pessoas/fontes/telemetria.py`) só pede as sessões de quem está no cadastro.

Os adaptadores de hoje: o de uma ferramenta de tracing de LLM (pela API), `otlp_arquivo` (o export OpenTelemetry em JSON, em
arquivos) e `generico` (arquivos JSON ou JSONL guiados por um mapeamento; destino novo se resolve com configuração).
Os de arquivo leem só a pasta que a configuração lhes dá, e nada de credencial; o núcleo continua sem ler arquivo.

As operações de uso (`uso.py`): `uso` (os pedidos ao modelo de uma sessão, D106) e `chamadas_de_skill` (D107).
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

ESQUEMA = "monitoramento-conversa/1"
SUPERFICIES = ("code", "cowork")
SESSAO_VALIDA = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?(Z|[+-]\d{2}:?\d{2})?")


class ErroDeFonte(Exception):
    """A ferramenta não respondeu como devia. A mensagem nunca leva credencial."""


class ErroDeAutenticacao(ErroDeFonte):
    """Credencial ausente no ambiente, ou recusada pela ferramenta."""


class RespostaForaDoFormato(ErroDeFonte):
    """A resposta não tem o formato que o adaptador ou o núcleo esperam. Falha alto: nada é devolvido."""


class Fonte:
    """Base dos adaptadores. `nome` identifica o adaptador na saída; o núcleo não o interpreta."""

    nome = ""

    def buscar_registros(self, sessao_claude: str, inicio: datetime, fim: datetime,
                         superficie: str | None) -> list:
        raise NotImplementedError

    def listar_sessoes_do_usuario(self, identidade: str, inicio: datetime, fim: datetime) -> list:
        """As sessões de uma pessoa na janela, sem conteúdo (regra 8 acima)."""
        raise NotImplementedError


def lista_por_usuario(fonte) -> bool:
    """Se o adaptador tem, de fato, a listagem por pessoa: o método existe e não é o da base, que só recusa."""
    metodo = getattr(fonte if isinstance(fonte, type) else type(fonte), "listar_sessoes_do_usuario", None)
    return callable(metodo) and metodo is not Fonte.listar_sessoes_do_usuario


def chave_de_identidade(valor) -> str | None:
    """A identidade comparável: sem espaço nas pontas e em minúsculas (a mesma regra do cadastro); vazia vira None."""
    if not isinstance(valor, str) or not valor.strip():
        return None
    return valor.strip().lower()


def ler_hora(valor, onde: str = "hora") -> datetime:
    """ISO 8601 (com `Z`, com fuso ou com fração de até 9 dígitos) para datetime em UTC. Sem fuso, recusa: hora
    sem fuso não dá para pôr na janela. Funciona no Python 3.9, cujo `fromisoformat` não lê `Z`."""
    if isinstance(valor, datetime):
        if valor.tzinfo is None:
            raise ValueError(f"{onde}: hora sem fuso")
        return valor.astimezone(timezone.utc)
    m = _ISO.fullmatch(str(valor).strip()) if isinstance(valor, str) else None
    if not m or not m.group(8):
        raise ValueError(f"{onde}: hora fora do formato ISO 8601 com fuso ({valor!r})")
    ano, mes, dia, h, mi, s = (int(m.group(i)) for i in range(1, 7))
    micro = int((m.group(7) or "0")[:6].ljust(6, "0"))
    fuso = m.group(8)
    if fuso == "Z":
        tz = timezone.utc
    else:
        sinal = -1 if fuso[0] == "-" else 1
        hh, mm = int(fuso[1:3]), int(fuso[-2:])
        tz = timezone(sinal * timedelta(hours=hh, minutes=mm))
    return datetime(ano, mes, dia, h, mi, s, micro, tzinfo=tz).astimezone(timezone.utc)


def hora_iso(d: datetime) -> str:
    """A forma única de hora na saída: UTC, segundos, `Z` (a mesma do `date-time` dos esquemas do registro)."""
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def conferir_registro(r, i: int) -> None:
    """O contrato entre o adaptador e o núcleo. Fora dele, falha alto."""
    onde = f"registro {i}"
    if not isinstance(r, dict):
        raise RespostaForaDoFormato(f"{onde}: não é um objeto")
    falta = [c for c in ("evento", "em", "atributos", "ref") if c not in r]
    if falta:
        raise RespostaForaDoFormato(f"{onde}: falta {', '.join(falta)}")
    if not isinstance(r["evento"], str) or not r["evento"].strip():
        raise RespostaForaDoFormato(f"{onde}: evento sem nome")
    if not isinstance(r["atributos"], dict):
        raise RespostaForaDoFormato(f"{onde}: atributos não são um objeto")
    if not isinstance(r["ref"], str) or not r["ref"]:
        raise RespostaForaDoFormato(f"{onde}: sem ref")
    if r.get("sessao") is not None and not isinstance(r["sessao"], str):
        raise RespostaForaDoFormato(f"{onde}: sessão não é texto")
    if r.get("recebido_em") is not None:
        try:
            ler_hora(r["recebido_em"], f"{onde}: recebido_em")
        except ValueError as e:
            raise RespostaForaDoFormato(str(e)) from None
    seq = r.get("sequencia")
    if seq is not None and (isinstance(seq, bool) or not isinstance(seq, int)):
        raise RespostaForaDoFormato(f"{onde}: sequência não é inteira")
    try:
        ler_hora(r["em"], onde)
    except ValueError as e:
        raise RespostaForaDoFormato(str(e)) from None


def buscar_conversa(fonte: Fonte, sessao_claude: str, inicio, fim, superficie: str | None = None) -> dict:
    """A interface: os eventos de uma conversa do Claude, pela ferramenta de monitoramento.

    Entrada: o adaptador (`Fonte`), o id da sessão do Claude (o `session.id` da telemetria), o início e o fim da
    janela (ISO 8601 com fuso, ou datetime com fuso) e, opcionalmente, a superfície (`code` ou `cowork`).

    Saída (dict, esquema `monitoramento-conversa/1`):
      - `cabecalho`: a linha 1 do `conversa/1` da F1 (`ferramentas/juiz_medidor/FORMATO.md`), com a chave da D53;
      - `eventos`: os eventos do `conversa/1`, na ordem da conversa;
      - `nivel`: None (nada achado), "N1", "N2" ou "N3" (o mesmo de `cabecalho.chave.nivel_fonte`);
      - `faltou`: o mesmo `cabecalho.faltou`, `[{codigo, quantos, de, detalhe}]`, com os códigos da lista fechada do
        FORMATO (`sem_conteudo`, `sem_subagentes`, `resposta_do_widget_ausente`, `fala_cortada`...); o nível sai
        só deles (`telemetria.nivel_pelas_faltas`). Fora do FORMATO, só aqui: `nada_na_janela`, com nível None;
      - `janela_pedida` {inicio, fim}, `adaptador` e `registros` {lidos, usados, fora_da_janela, ignorados}.
    `para_jsonl` grava isso como o arquivo `conversa/1`.
    """
    if not isinstance(sessao_claude, str) or not SESSAO_VALIDA.fullmatch(sessao_claude):
        raise ValueError("id da sessão do Claude vazio ou fora do formato")
    if superficie is not None and superficie not in SUPERFICIES:
        raise ValueError(f"superfície {superficie!r} fora de {SUPERFICIES}")
    ini, fi = ler_hora(inicio, "início da janela"), ler_hora(fim, "fim da janela")
    if fi <= ini:
        raise ValueError("a janela termina antes de começar")
    registros = fonte.buscar_registros(sessao_claude, ini, fi, superficie)
    if not isinstance(registros, list):
        raise RespostaForaDoFormato("o adaptador não devolveu uma lista de registros")
    for i, r in enumerate(registros, 1):
        conferir_registro(r, i)
    from . import telemetria
    nome = str(fonte.nome or "")
    corpo = telemetria.montar(registros, sessao_claude, ini, fi, superficie, nome)
    return {"esquema": ESQUEMA, "cabecalho": corpo["cabecalho"], "eventos": corpo["eventos"],
            "nivel": corpo["cabecalho"]["chave"]["nivel_fonte"], "faltou": corpo["faltou"],
            "janela_pedida": {"inicio": hora_iso(ini), "fim": hora_iso(fi)}, "adaptador": nome,
            "registros": corpo["registros"]}


def para_jsonl(resultado: dict) -> bytes:
    """O arquivo `conversa/1`: o cabeçalho na linha 1 e um evento por linha, UTF-8, fim de linha LF (bytes, para o
    fim de linha não depender do sistema). Sem nível (nada achado) ou sem superfície, recusa: o `conversa/1` exige
    os dois na chave, e um arquivo vazio passaria por conversa sem nada a julgar."""
    chave = resultado["cabecalho"]["chave"]
    if chave.get("nivel_fonte") is None or not resultado["eventos"]:
        raise ValueError("nada achado na janela, ou nenhum evento: conversa sem eventos não é conversa/1")
    if chave.get("superficie") not in SUPERFICIES:
        raise ValueError("superfície desconhecida: diga a superfície na busca")
    import json
    linhas = [resultado["cabecalho"], *resultado["eventos"]]
    return b"".join(json.dumps(x, ensure_ascii=False).encode("utf-8") + b"\n" for x in linhas)

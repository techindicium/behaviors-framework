"""O cadastro de pessoas do módulo (M26, frente 3a; arquitetura §5.2, §6.1 e §9; sem aceite desde 2026-11-25).

O módulo não tem consentimento: a empresa diz quem está no escopo, e o cadastro é essa lista. O adaptador do cadastro
só lê; o núcleo decide. `Cadastro.ler()` devolve uma linha por pessoa: `{identidade, outras, time_id, desde, apagar}`,
em que:
- `identidade` é a identidade principal da pessoa, e `outras`, as dela noutras fontes (a mesma pessoa, o mesmo
  pseudônimo);
- `desde` é o início da observação que a empresa pode dar, uma data e hora (`AAAA-MM-DDTHH:MM:SSZ`: só a conversa que
  começa nele ou depois entra), ou nulo (tudo o que a fonte guarda, dentro da janela da coleta);
- `apagar` é o pedido de apagar, com o dia dele (`AAAA-MM-DD`), ou nulo. O direito de apagar não depende de aceite.

Sem cadastro, nada é coletado (fechado por padrão). Daqui saem, só em memória:
- a `Ligacao`: as identidades de quem está no cadastro sem pedido de apagar, para o adaptador da fonte listar só as
  sessões delas;
- as linhas de `pessoa`, pelo pseudônimo (`contrato.pessoa_id`, HMAC com o sal da Instalação);
- os pedidos de apagar: parar de coletar e apagar das tabelas individuais.

O identificador cru não sai daqui: nenhuma linha, nenhuma mensagem de erro e nenhum resumo o levam. O sal vem do
ambiente, lido a cada chamada, nunca de arquivo.
"""

from __future__ import annotations

import os
import re

import contrato
import tabelas_pessoas as tp

CAMPOS = ("identidade", "outras", "time_id", "desde", "apagar")
ORIGEM = "instalacao"  # o cadastro da Instalação; `bep` é o cadastro que um plugin consumidor (o BEP) entrega
SAL_VARIAVEL = "BEP_PESSOAS_SAL"
_DIA = re.compile(r"\d{4}-\d{2}-\d{2}")
_TIME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")


class CadastroRecusado(Exception):
    """O cadastro não pode ser usado como está. A mensagem diz só a posição da pessoa, nunca a identidade."""


class Cadastro:
    """A interface de um cadastro de pessoas. `nome` identifica o adaptador."""

    nome = ""

    def ler(self) -> list[dict]:
        raise NotImplementedError


def _chave(identidade: str) -> str:
    return identidade.strip().lower()


def conferir(do_cadastro) -> list[dict]:
    """As pessoas do cadastro, conferidas. Fora do formato, ou com a mesma identidade em duas pessoas,
    `CadastroRecusado`."""
    if not isinstance(do_cadastro, list):
        raise CadastroRecusado("o cadastro não devolveu uma lista de pessoas")
    vistas: set[str] = set()
    for i, a in enumerate(do_cadastro, 1):
        onde = f"pessoa {i}"
        if not isinstance(a, dict) or set(a) != set(CAMPOS):
            raise CadastroRecusado(f"{onde}: os campos devem ser {', '.join(CAMPOS)}")
        ids = [a["identidade"], *(a["outras"] if isinstance(a["outras"], list) else [None])]
        if not all(isinstance(x, str) and x.strip() for x in ids):
            raise CadastroRecusado(f"{onde}: identidade vazia, ou outras fora de uma lista de textos")
        if a["time_id"] is not None and not (isinstance(a["time_id"], str) and _TIME.fullmatch(a["time_id"])):
            raise CadastroRecusado(f"{onde}: time_id fora do formato")
        if a["desde"] is not None and (not isinstance(a["desde"], str) or _DIA.fullmatch(a["desde"])
                                       or contrato.instante_utc(a["desde"]) is None):
            raise CadastroRecusado(f"{onde}: desde é nulo ou uma data e hora (AAAA-MM-DDTHH:MM:SSZ)")
        if a["apagar"] is not None and not (isinstance(a["apagar"], str) and _DIA.fullmatch(a["apagar"])):
            raise CadastroRecusado(f"{onde}: apagar é nulo ou o dia do pedido (AAAA-MM-DD)")
        chaves = {_chave(x) for x in ids}
        if chaves & vistas:
            raise CadastroRecusado(f"{onde}: uma identidade dela já está noutra pessoa")
        vistas |= chaves
    return do_cadastro


class Ligacao:
    """As identidades de quem está no cadastro sem pedido de apagar, só em memória, com o início da observação de
    cada pessoa (quando a empresa o deu)."""

    def __init__(self, do_cadastro):
        self._de: dict[str, str] = {}
        self._desde: dict[str, str] = {}
        for a in conferir(do_cadastro):
            if a["apagar"] is not None:
                continue
            principal = _chave(a["identidade"])
            if a["desde"] is not None:
                self._desde[principal] = contrato.texto_utc(contrato.instante_utc(a["desde"]))
            for x in [a["identidade"], *a["outras"]]:
                self._de[_chave(x)] = principal

    def identidades(self) -> set[str]:
        """Todas as identidades das pessoas no escopo, com as outras de cada uma."""
        return set(self._de)

    def canonica(self, bruta) -> str | None:
        """A identidade principal da pessoa, ou None se a identidade não é de ninguém no escopo."""
        return self._de.get(_chave(bruta)) if isinstance(bruta, str) and bruta.strip() else None

    def desde(self, canonica: str) -> str | None:
        """O início da observação da pessoa, em UTC (`AAAA-MM-DDTHH:MM:SSZ`), ou None (sem corte): só a sessão que
        começa nele ou depois entra."""
        return self._desde.get(canonica)

    def __repr__(self) -> str:
        return f"Ligacao({len(set(self._de.values()))} pessoas)"


def pessoas(do_cadastro, sal, carregado_em: str, origem: str = ORIGEM) -> list[dict]:
    """As linhas de `pessoa`, nas colunas da §6.1: quem está no cadastro sem pedido de apagar, pelo pseudônimo.
    Nenhuma coluna com a identidade. O `observada_desde` vai só com o dia, em UTC; o instante fica aqui, para a
    coleta."""
    if origem not in tp.ORIGENS_CADASTRO:
        raise ValueError(f"origem do cadastro fora de {tp.ORIGENS_CADASTRO}")
    linhas = []
    for a in conferir(do_cadastro):
        if a["apagar"] is not None:
            continue
        desde = contrato.instante_utc(a["desde"]).date().isoformat() if a["desde"] is not None else None
        linhas.append({"pessoa_id": contrato.pessoa_id(a["identidade"], sal), "time_id": a["time_id"],
                       "observada_desde": desde, "origem_cadastro": origem, "atualizado_em": carregado_em})
    return sorted(linhas, key=lambda l: l["pessoa_id"])


def pedidos_de_apagar(do_cadastro, sal) -> list[dict]:
    """[{pessoa_id, pedido_em}] de quem pediu para apagar (a coleta para e as linhas saem), pela ordem do pseudônimo.
    O `pedido_em` é o dia do pedido."""
    return sorted(({"pessoa_id": contrato.pessoa_id(a["identidade"], sal), "pedido_em": a["apagar"]}
                   for a in conferir(do_cadastro) if a["apagar"] is not None), key=lambda p: p["pessoa_id"])


def sem_as_pessoas(individuais: dict[str, list[dict]], pessoa_ids) -> dict[str, list[dict]]:
    """As tabelas individuais sem as linhas dessas pessoas (o apagar). As outras tabelas passam como vieram."""
    fora = set(pessoa_ids)
    return {t: ([l for l in linhas if l.get("pessoa_id") not in fora] if t in tp.INDIVIDUAIS else linhas)
            for t, linhas in individuais.items()}


def ler_sal(variavel: str = SAL_VARIAVEL) -> bytes:
    """O sal do pseudônimo, do ambiente, a cada chamada. Sem ele, nada é pseudonimizado."""
    valor = os.environ.get(variavel)
    if not valor:
        raise CadastroRecusado("o sal do pseudônimo não está no ambiente: sem ele, a carga não roda")
    return valor.encode("utf-8")


# ------------------------------------------------------------------------------------------------ os adaptadores

class AdaptadorSintetico(Cadastro):
    """Pessoas fictícias, com as mesmas identidades do `fontes.sintetico` e os times fictícios desiguais."""

    nome = "sintetico"

    def __init__(self, semente: int, quantas: int, desde: str | None = "2026-09-01T00:00:00Z"):
        self.semente, self.quantas, self.desde = semente, quantas, desde

    def ler(self) -> list[dict]:
        times = [t for t, _ in tp.TIMES_FICTICIOS]
        return [{"identidade": f"ficticia-{self.semente}-{n}", "outras": [], "time_id": times[n % len(times)],
                 "desde": self.desde, "apagar": None}
                for n in range(1, self.quantas + 1)]


class AdaptadorArquivo(Cadastro):
    """O cadastro da Instalação num arquivo JSON (uma lista de pessoas, nos `CAMPOS`), num lugar restrito da
    plataforma (um volume), nunca no git. Fase 3: é o que o job da plataforma lê para listar as sessões de quem está
    no escopo. O caminho não aparece no `repr` nem em erro."""

    nome = "arquivo"

    def __init__(self, caminho):
        self._caminho = caminho

    def ler(self) -> list[dict]:
        import json
        from pathlib import Path
        try:
            return json.loads(Path(self._caminho).read_bytes().decode("utf-8"))
        except (OSError, ValueError, UnicodeDecodeError):
            raise CadastroRecusado("o arquivo do cadastro não se lê como uma lista JSON") from None

    def __repr__(self) -> str:
        return "AdaptadorArquivo()"


class AdaptadorUmaPessoa(Cadastro):
    """O cadastro de uma pessoa só (o piloto): os dados vêm da configuração do job, nunca de arquivo no git."""

    nome = "uma_pessoa"

    def __init__(self, identidade: str, desde: str | None = None, outras=(), time_id: str | None = None):
        self._pessoa = {"identidade": identidade, "outras": list(outras), "time_id": time_id, "desde": desde,
                        "apagar": None}

    def ler(self) -> list[dict]:
        return [dict(self._pessoa, outras=list(self._pessoa["outras"]))]

    def __repr__(self) -> str:
        return "AdaptadorUmaPessoa()"

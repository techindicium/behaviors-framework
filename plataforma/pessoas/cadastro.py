"""O cadastro de aceites do módulo de pessoas (M26, frente 3a; arquitetura §5.2, §6.1 e §9).

O adaptador do cadastro só lê; o núcleo decide. `Cadastro.ler()` devolve um aceite por pessoa:
`{identidade, outras, time_id, versao_termo, estado, em, revogado_em, apagar}`, em que:
- `identidade` é a identidade principal da pessoa, e `outras`, as dela noutras fontes (a mesma pessoa, o mesmo
  pseudônimo);
- `estado` é `ativo` ou `revogado`; `em` e `revogado_em` são datas (AAAA-MM-DD);
- `apagar` é o pedido de apagar o passado, só com a revogação.

Sem cadastro, nada é coletado (fechado por padrão). Daqui saem, só em memória:
- a `Ligacao`: as identidades de quem tem aceite vigente, para o adaptador da fonte listar só as sessões delas;
- as linhas de `pessoa`, só de quem aceitou, pelo pseudônimo (`contrato.pessoa_id`, HMAC com o sal da Instalação);
- as revogações: parar de coletar, e apagar das tabelas individuais quando a pessoa pediu.

O identificador cru não sai daqui: nenhuma linha, nenhuma mensagem de erro e nenhum resumo o levam. O sal vem do
ambiente, lido a cada chamada, nunca de arquivo.
"""

from __future__ import annotations

import os
import re

import contrato
import tabelas_pessoas as tp

ESTADOS = ("ativo", "revogado")
CAMPOS = ("identidade", "outras", "time_id", "versao_termo", "estado", "em", "revogado_em", "apagar")
ORIGEM = "cadastro"
SAL_VARIAVEL = "BEP_PESSOAS_SAL"
_DIA = re.compile(r"\d{4}-\d{2}-\d{2}")
_VERSAO = re.compile(r"\d{1,3}")
_TIME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")


class CadastroRecusado(Exception):
    """O cadastro não pode ser usado como está. A mensagem diz só a posição do aceite, nunca a identidade."""


class Cadastro:
    """A interface de um cadastro de aceites. `nome` identifica o adaptador."""

    nome = ""

    def ler(self) -> list[dict]:
        raise NotImplementedError


def _chave(identidade: str) -> str:
    return identidade.strip().lower()


def conferir(aceites) -> list[dict]:
    """Os aceites, conferidos. Fora do formato, ou com a mesma identidade em duas pessoas, `CadastroRecusado`."""
    if not isinstance(aceites, list):
        raise CadastroRecusado("o cadastro não devolveu uma lista de aceites")
    vistas: set[str] = set()
    for i, a in enumerate(aceites, 1):
        onde = f"aceite {i}"
        if not isinstance(a, dict) or set(a) != set(CAMPOS):
            raise CadastroRecusado(f"{onde}: os campos devem ser {', '.join(CAMPOS)}")
        ids = [a["identidade"], *(a["outras"] if isinstance(a["outras"], list) else [None])]
        if not all(isinstance(x, str) and x.strip() for x in ids):
            raise CadastroRecusado(f"{onde}: identidade vazia, ou outras fora de uma lista de textos")
        if a["time_id"] is not None and not (isinstance(a["time_id"], str) and _TIME.fullmatch(a["time_id"])):
            raise CadastroRecusado(f"{onde}: time_id fora do formato")
        if not isinstance(a["versao_termo"], str) or not _VERSAO.fullmatch(a["versao_termo"]):
            raise CadastroRecusado(f"{onde}: versao_termo deve ser um número de até 3 dígitos")
        if a["estado"] not in ESTADOS or not isinstance(a["em"], str) or not _DIA.fullmatch(a["em"]):
            raise CadastroRecusado(f"{onde}: estado fora de {ESTADOS}, ou em fora de AAAA-MM-DD")
        revogado = a["estado"] == "revogado"
        if revogado != (isinstance(a["revogado_em"], str) and bool(_DIA.fullmatch(a["revogado_em"]))) \
                or (not revogado and a["revogado_em"] is not None):
            raise CadastroRecusado(f"{onde}: revogado_em só e sempre com o estado revogado")
        if not isinstance(a["apagar"], bool) or (a["apagar"] and not revogado):
            raise CadastroRecusado(f"{onde}: apagar é lógico, e só com o estado revogado")
        chaves = {_chave(x) for x in ids}
        if chaves & vistas:
            raise CadastroRecusado(f"{onde}: uma identidade dele já está noutro aceite")
        vistas |= chaves
    return aceites


def _vigente(a: dict, em: str) -> bool:
    return a["estado"] == "ativo" and a["em"] <= em


class Ligacao:
    """As identidades de quem tem aceite vigente em `em` (AAAA-MM-DD), só em memória. O aceite conta a partir da
    data dele; o revogado não conta mais."""

    def __init__(self, aceites, em: str):
        if not isinstance(em, str) or not _DIA.fullmatch(em[:10]):
            raise ValueError("em deve começar por AAAA-MM-DD")
        self._de: dict[str, str] = {}
        self._desde: dict[str, str] = {}
        for a in conferir(aceites):
            if _vigente(a, em[:10]):
                principal = _chave(a["identidade"])
                self._desde[principal] = a["em"]
                for x in [a["identidade"], *a["outras"]]:
                    self._de[_chave(x)] = principal

    def identidades(self) -> set[str]:
        """Todas as identidades das pessoas com aceite vigente, com as outras de cada uma."""
        return set(self._de)

    def canonica(self, bruta) -> str | None:
        """A identidade principal da pessoa, ou None se a identidade não é de ninguém com aceite vigente."""
        return self._de.get(_chave(bruta)) if isinstance(bruta, str) and bruta.strip() else None

    def desde(self, canonica: str) -> str | None:
        """O dia (AAAA-MM-DD) do aceite da pessoa: só a sessão que começa nele ou depois entra (§5.2)."""
        return self._desde.get(canonica)

    def __repr__(self) -> str:
        return f"Ligacao({len(set(self._de.values()))} pessoas)"


def aceite_ref(a: dict) -> str:
    """A referência do aceite na tabela: a versão do termo e a data (`T<versão>-AAAA-MM-DD`)."""
    return f"T{a['versao_termo']}-{a['em']}"


def pessoas(aceites, sal, carregado_em: str, origem: str = ORIGEM) -> list[dict]:
    """As linhas de `pessoa`: só de quem aceitou até `carregado_em` (vigente ou revogado sem pedido de apagar),
    pelo pseudônimo. Nenhuma coluna com a identidade."""
    hoje = carregado_em[:10]
    linhas = []
    for a in conferir(aceites):
        if a["em"] > hoje or a["apagar"]:
            continue
        linhas.append({"pessoa_id": contrato.pessoa_id(a["identidade"], sal), "aceite_ref": aceite_ref(a),
                       "time_id": a["time_id"], "origem": origem, "carregado_em": carregado_em})
    return sorted(linhas, key=lambda l: l["pessoa_id"])


def revogacoes(aceites, sal) -> dict[str, list[str]]:
    """{"parar": [pessoa_id], "apagar": [pessoa_id]}: quem revogou (a coleta para) e, desses, quem pediu para apagar
    o passado."""
    revogados = [a for a in conferir(aceites) if a["estado"] == "revogado"]
    return {"parar": sorted(contrato.pessoa_id(a["identidade"], sal) for a in revogados),
            "apagar": sorted(contrato.pessoa_id(a["identidade"], sal) for a in revogados if a["apagar"])}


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

    def __init__(self, semente: int, quantas: int, em: str = "2026-09-01"):
        self.semente, self.quantas, self.em = semente, quantas, em

    def ler(self) -> list[dict]:
        times = [t for t, _ in tp.TIMES_FICTICIOS]
        return [{"identidade": f"ficticia-{self.semente}-{n}", "outras": [], "time_id": times[n % len(times)],
                 "versao_termo": "1", "estado": "ativo", "em": self.em, "revogado_em": None, "apagar": False}
                for n in range(1, self.quantas + 1)]


class AdaptadorUmaPessoa(Cadastro):
    """O cadastro de uma pessoa só (o piloto): os dados vêm da configuração do job, nunca de arquivo no git."""

    nome = "uma_pessoa"

    def __init__(self, identidade: str, versao_termo: str, em: str, outras=(), time_id: str | None = None):
        self._aceite = {"identidade": identidade, "outras": list(outras), "time_id": time_id,
                        "versao_termo": versao_termo, "estado": "ativo", "em": em, "revogado_em": None,
                        "apagar": False}

    def ler(self) -> list[dict]:
        return [dict(self._aceite, outras=list(self._aceite["outras"]))]

    def __repr__(self) -> str:
        return "AdaptadorUmaPessoa()"

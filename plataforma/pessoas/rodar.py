"""A linha de comando da fase 1 do módulo de pessoas (M26, frente 1d; `construcao-pmo/marcos/M26/1d-escopo.md`).

`selecionar` escolhe por código as sessões do Code em que a pessoa usou o BEP, e só as interativas (as do `claude -p`
são de uma pessoa simulada e ficam fora, contadas). Para cada uma, nesta ordem: extrai (o extrator do medidor, no modo
estrito), converte ao `conversa/2`, mascara (com os nomes da lista local) e confere (a lista local inteira). Só então
grava, em `<saida>/conversas/<conversa_id>.jsonl`, e só o mascarado.

Privacidade (D85; crítica da 7a, P1 e P2):
  - nada sai na tela além de contagens por motivo: nem o id da sessão, nem o nome do arquivo, nem a mensagem de uma
    exceção (a do extrator traz o nome do arquivo, que é o id cru);
  - a sessão com sobra na conferência é pulada e contada, e a rodada segue. Ninguém abre a sessão crua para achar o
    valor: o caminho é acrescentar valores à lista e rodar de novo;
  - a lista local, o sal e a pasta de exclusão ficam fora do git.

Uso:
  python -I rodar.py selecionar --raiz <projects> --saida <fase1-local> --proibidos <json> --sal <arquivo>
                                [--excluir-pasta <pasta>]... [--de-pasta <pasta>]... [--aceite R2-2026-11-18]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

AQUI = Path(__file__).resolve().parent
if str(AQUI) not in sys.path:
    sys.path.insert(0, str(AQUI))
_MEDIDOR = AQUI.parents[1] / "ferramentas" / "juiz_medidor"
if str(_MEDIDOR) not in sys.path:
    sys.path.insert(0, str(_MEDIDOR))

import contrato  # noqa: E402
import extrator  # noqa: E402
import mascara  # noqa: E402

ACEITE_DA_FASE_1 = "R2-2026-11-18"
INTERATIVA = "cli"
COMANDO_BEP = re.compile(r"<command-name>\s*/bep:[a-z]")


# ------------------------------------------------------------------------------------------------ selecionar

def perfil_da_sessao(arquivo: Path) -> tuple[bool, bool]:
    """(usou o BEP, é interativa), só pela estrutura: a chamada `Skill` com `bep:` ou o `/bep:` digitado; o
    `entrypoint` das linhas. Nenhum texto é guardado."""
    bep = interativa = False
    for linha in arquivo.read_bytes().decode("utf-8", "replace").splitlines():
        try:
            d = json.loads(linha)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        interativa = interativa or d.get("entrypoint") == INTERATIVA
        msg = d.get("message")
        if bep or not isinstance(msg, dict):
            continue
        c = msg.get("content")
        blocos = c if isinstance(c, list) else [{"type": "text", "text": c}] if isinstance(c, str) else []
        for b in blocos:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use" and b.get("name") == "Skill" and \
                    str((b.get("input") or {}).get("skill") or "").startswith(contrato.PREFIXO_BEP):
                bep = True
            elif d.get("type") == "user" and b.get("type") == "text":
                t = str(b.get("text") or "")
                bep = bep or bool(COMANDO_BEP.search(t)) or bool(contrato.COMANDO_BEP.match(t))
    return bep, interativa


def ler_proibidos(arquivo) -> dict:
    """A lista local (`nomes`, `usuarios`, `emails`, `organizacoes`), cada chave uma lista de textos."""
    d = json.loads(Path(arquivo).read_bytes().decode("utf-8"))
    if not isinstance(d, dict) or set(d) - set(mascara.CHAVES_PROIBIDOS) or \
            not all(isinstance(d.get(k, []), list) for k in mascara.CHAVES_PROIBIDOS):
        raise SystemExit("a lista de valores proibidos deve ter só as chaves nomes, usuarios, emails e organizacoes")
    return {k: [str(v) for v in d.get(k, [])] for k in mascara.CHAVES_PROIBIDOS}


def ler_sal(arquivo) -> bytes:
    sal = Path(arquivo).read_bytes().strip()
    if not sal:
        raise SystemExit("o arquivo do sal está vazio")
    return sal


def candidatas(raiz: Path | None, de_pastas: list[Path], excluir: set[str]) -> list[Path]:
    """Os `.jsonl` de `<raiz>/*/` e das pastas dadas, sem os da exclusão (pelo nome do arquivo, sem abri-lo)."""
    achados = sorted(raiz.glob("*/*.jsonl")) if raiz else []
    for p in de_pastas:
        achados += sorted(p.glob("*.jsonl"))
    return [a for a in achados if a.stem not in excluir]


def preparar_uma(arquivo: Path, proibidos: dict, aceite: str) -> tuple[list[dict] | None, str, str | None]:
    """(o `conversa/2` mascarado, "gravada", o id cru da sessão) ou (None, o motivo, None). O id cru só serve ao
    HMAC do nome do arquivo e é lido antes da máscara. Nunca devolve texto de erro."""
    try:
        bruta = extrator.ler_code(arquivo, estrito=True)
    except extrator.FormatoMudou:
        return None, "formato_mudou", None
    except Exception as e:  # o tipo só (a mensagem pode trazer o id cru)
        return None, f"erro_na_extracao:{type(e).__name__}", None
    sessao = bruta["cabecalho"]["chave"]["sessao_claude"]
    linhas = [bruta["cabecalho"]] + bruta["eventos"]
    fonte = {"tipo": "conversa_pronta", "adaptador": "arquivo", "versao_adaptador": extrator.VERSAO}
    conversa = contrato.converter_1_2(linhas, {"bep": "sim", "degrau": None, "aceite_ref": aceite, "fonte": fonte,
                                               "superficie": "code"})
    conversa = mascara.mascarar_conversa(conversa, nomes=proibidos["nomes"])
    if mascara.conferir(conversa, proibidos):
        return None, "parada_pela_conferencia", None
    if contrato.validar_conversa(conversa):
        return None, "fora_do_conversa_2", None
    return conversa, "gravada", sessao


def selecionar(raiz: Path | None, saida: Path, proibidos: dict, sal: bytes, excluir_pastas: list[Path],
               de_pastas: list[Path], aceite: str = ACEITE_DA_FASE_1) -> Counter:
    """A contagem por motivo. Grava só o mascarado e conferido, pelo `conversa_id` (HMAC)."""
    excluir = {p.stem for pasta in excluir_pastas for p in pasta.glob("*.jsonl")}
    conta: Counter = Counter()
    conta["excluidas_pela_pasta"] = sum(1 for a in (sorted(raiz.glob("*/*.jsonl")) if raiz else [])
                                        if a.stem in excluir)
    for arq in candidatas(raiz, de_pastas, excluir):
        bep, interativa = perfil_da_sessao(arq)
        if not bep:
            continue
        conta["com_o_bep"] += 1
        if not interativa:
            conta["simuladas_fora"] += 1
            continue
        conversa, motivo, sessao = preparar_uma(arq, proibidos, aceite)
        conta[motivo] += 1
        if conversa is not None:
            contrato.gravar_jsonl(conversa, saida / "conversas" / f"{contrato.conversa_id(sessao, sal)}.jsonl")
    return conta


# ------------------------------------------------------------------------------------------------ a linha de comando

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="A fase 1 do módulo de pessoas (só contagens na tela)")
    sub = ap.add_subparsers(dest="comando", required=True)
    s = sub.add_parser("selecionar")
    s.add_argument("--raiz", type=Path, help="a pasta das transcrições do Code (uma subpasta por projeto)")
    s.add_argument("--de-pasta", type=Path, action="append", default=[], help="uma pasta de `.jsonl` a mais")
    s.add_argument("--excluir-pasta", type=Path, action="append", default=[],
                   help="as sessões cujos `.jsonl` estão nesta pasta ficam fora da --raiz (pelo nome)")
    s.add_argument("--saida", type=Path, required=True)
    s.add_argument("--proibidos", type=Path, required=True)
    s.add_argument("--sal", type=Path, required=True)
    s.add_argument("--aceite", default=ACEITE_DA_FASE_1)
    a = ap.parse_args(argv)
    if a.comando == "selecionar":
        if not a.raiz and not a.de_pasta:
            raise SystemExit("dê a --raiz ou uma --de-pasta")
        conta = selecionar(a.raiz, a.saida, ler_proibidos(a.proibidos), ler_sal(a.sal), a.excluir_pasta,
                           a.de_pasta, a.aceite)
        for motivo in sorted(conta):
            print(f"{motivo}: {conta[motivo]}")
        return 1 if conta["parada_pela_conferencia"] else 0
    return 2


if __name__ == "__main__":
    sys.exit(main())

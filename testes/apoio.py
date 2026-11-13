"""Apoio comum aos testes da V1 (só biblioteca padrão)."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PLUGIN = RAIZ / "bep"
SIM = RAIZ / "simulacao" / "empresa-sim"
HOOKS = PLUGIN / "hooks"


def rodar_ps(script: Path, entrada: str = "", *args: str, env: dict | None = None,
             cwd: str | None = None, timeout: int = 60) -> subprocess.CompletedProcess:
    """Roda um .ps1 do jeito que o hooks.json roda (Windows PowerShell 5.1)."""
    cmd = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script), *args]
    return subprocess.run(cmd, input=entrada.encode("utf-8"), capture_output=True, env=env, cwd=cwd, timeout=timeout)


def marcar_revisao(pasta: Path, sessao: str, env: dict | None = None, plugin: Path = PLUGIN) -> bool:
    """M22 (H2): marca a sessão como de revisão, como o admin.ps1 depois da conferência de admin ok."""
    r = rodar_ps(Path(__file__).resolve().parent / "ps" / "marcar_revisao.ps1", "",
                 "-RaizPlugin", str(plugin), "-Pasta", str(pasta), "-Sessao", sessao, env=env)
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    return r.stdout.decode("utf-8").strip() == "True"


def rodar_hook(script: Path, payload: dict, env: dict | None = None) -> tuple[int, dict | None, str]:
    r = rodar_ps(script, json.dumps(payload, ensure_ascii=False), env=env)
    saida = r.stdout.decode("utf-8").strip()
    return r.returncode, (json.loads(saida) if saida else None), r.stderr.decode("utf-8", "replace")


# Nomes antigos das seções do pecas.md, aceitos como sinônimos dos novos.
SINONIMOS_PECAS = {"spec_dados": "ferramenta.dados", "sdlc": "ferramenta.sdlc"}


def ler_pecas_py(texto: str) -> dict:
    """Leitor de referência do bloco ```pecas (mesma regra do bep-comum.ps1)."""
    pecas, dentro, atual = {}, False, None
    for linha in texto.splitlines():
        if not dentro:
            dentro = bool(re.match(r"^\s*```pecas\s*$", linha))
            continue
        if re.match(r"^\s*```\s*$", linha):
            break
        l = linha.strip()
        if not l or l.startswith("#"):
            continue
        m = re.match(r"^\[([A-Za-z0-9_.]+)\]$", l)
        if m:
            atual = SINONIMOS_PECAS.get(m.group(1), m.group(1))
            pecas.setdefault(atual, {})
            continue
        if "=" in l and atual:
            k, v = l.split("=", 1)
            pecas[atual][k.strip()] = v.strip()
    return pecas


def frontmatter(arq: Path) -> dict:
    texto = arq.read_text(encoding="utf-8")
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", texto, re.S)
    if not m:
        return {}
    campos = {}
    for linha in m.group(1).splitlines():
        if ":" in linha and not linha.startswith(" "):
            k, v = linha.split(":", 1)
            campos[k.strip()] = v.strip()
    return campos


# ---------------------------------------------------------------------------------------------------------------------
# M25, triagem da suíte (ciclo 5 da fatia 1, ajustada no ciclo 6): o que é da V1 fica na tag e sai da conta, sem
# apagar teste nenhum. Três motivos, sempre com a peça no texto (test_m25_triagem.py confere):
#   retirada(peca)         a peça saiu de vez no M24; o teste vale na tag v1-code-windows;
#   volta(n, peca)         a peça volta na fatia n; quando a fatia n for entregue, o teste tem de voltar a rodar;
#   trocado(data, regra)   o texto mudou por decisão daquela data, e o teste ainda confere o texto antigo.
# ---------------------------------------------------------------------------------------------------------------------

import unittest as _unittest  # noqa: E402

TAG_V1 = "v1-code-windows"
MOTIVOS = (re.compile(r"^retirada no M24: \S.*; vale na tag v1-code-windows$"),
           re.compile(r"^volta na fatia ([1-6]): \S.*$"),
           re.compile(r"^texto trocado por decisão de \d{4}-\d{2}-\d{2}: \S.*$"))
# (módulo, classe, método, motivo) de cada pulo feito por estas funções.
PULOS: list[tuple[str, str, str, str]] = []


def retirada(peca: str) -> str:
    return f"retirada no M24: {peca}; vale na tag {TAG_V1}"


def volta(fatia: int, peca: str) -> str:
    return f"volta na fatia {fatia}: {peca}"


def trocado(data: str, regra: str) -> str:
    return f"texto trocado por decisão de {data}: {regra}"


def _pular_metodos(cls, nomes, motivo: str) -> None:
    if not any(m.match(motivo) for m in MOTIVOS):
        raise ValueError(f"motivo de pulo fora das três formas: {motivo!r}")
    for nome in nomes:
        f = cls.__dict__.get(nome)
        if callable(f) and not getattr(f, "__unittest_skip__", False):
            setattr(cls, nome, _unittest.skip(motivo)(f))
            PULOS.append((cls.__module__, cls.__name__, nome, motivo))


def pular_modulo(ns: dict, motivo: str) -> None:
    """Pula cada teste das classes definidas no módulo, método a método (não vaza para as subclasses de outros
    módulos, que só herdam o que importam). Só para módulo cuja peça saiu inteira; o que volta vai antes, por classe."""
    for c in list(ns.values()):
        if isinstance(c, type) and issubclass(c, _unittest.TestCase) and c.__module__ == ns["__name__"]:
            _pular_metodos(c, [n for n in vars(c) if n.startswith("test")], motivo)


def pular(ns: dict, motivo: str, *alvos: str) -> None:
    """Pula 'Classe' (todos os testes dela) ou 'Classe.metodo'."""
    for alvo in alvos:
        classe, _, metodo = alvo.partition(".")
        c = ns[classe]
        _pular_metodos(c, [metodo] if metodo else [n for n in vars(c) if n.startswith("test")], motivo)

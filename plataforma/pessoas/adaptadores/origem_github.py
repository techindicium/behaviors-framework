"""The practice origin through the GitHub REST API (example from the Indicium Installation; D115): the practice branch
of the registry repository, read-only, with no git on disk.

The same reading as the conduct origin (`plataforma/tabelas/adaptadores/github.py`), repeated here because the people
module does not import from there (D-P1, D-P23), and reduced to what `pratica.py` uses:
- `GET /repos/<r>`, once, before anything else (T6c): a 404 or 403 means the token cannot see the repository;
- `GET /repos/<r>/git/ref/heads/<branch>`, `git/commits/<sha>`, `git/trees/<sha>?recursive=1` and `git/blobs/<sha>`;
- `GET /repos/<r>/commits?sha=<branch>&per_page=100&page=<n>`: the authors of the project branch (the owner).

A truncated tree fails loudly, with no partial load. The token comes from the environment variable whose name is
passed, read on each call, with content read access only; it never goes into a message, log or file. Only `https://`,
without following redirects; the transport is injectable for the test. The branch has no default: it comes from the
Installation.
"""

from __future__ import annotations

import base64
import json
import os
import re
import urllib.error
import urllib.request
from urllib.parse import quote, urlsplit

API_PADRAO = "https://api.github.com"
REPO_VALIDO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
MODOS_DE_ARQUIVO = ("100644", "100755")
POR_PAGINA = 100
MAXIMO_DE_PAGINAS = 200
SHA = re.compile(r"[0-9a-f]{40,64}")


class ErroDaOrigem(Exception):
    """The practice branch could not be read. The message is ours and carries no token, account or full path."""


class _SemRedirecionar(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _transporte_padrao(url: str, cabecalhos: dict) -> tuple[int, bytes]:
    abrir = urllib.request.build_opener(_SemRedirecionar).open
    try:
        with abrir(urllib.request.Request(url, headers=cabecalhos), timeout=60) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except urllib.error.URLError as e:
        raise ErroDaOrigem(f"o serviço do repositório não respondeu ({type(e.reason).__name__})") from None


class Origem:
    def __init__(self, repo: str, ref: str, var_token: str, api: str = API_PADRAO, transporte=None):
        if not REPO_VALIDO.fullmatch(repo or ""):
            raise ValueError("repositório fora do formato dono/nome")
        if not ref or ref.startswith("-") or not re.fullmatch(r"[A-Za-z0-9._/-]{1,100}", ref):
            raise ValueError("branch fora do formato")
        if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", var_token or ""):
            raise ValueError("nome da variável do token fora do formato")
        partes = urlsplit(api)
        if partes.scheme != "https" or not partes.hostname:
            raise ValueError("o endereço da API tem de ser https")
        self.repo, self.ref, self.var_token, self.api = repo, ref, var_token, api.rstrip("/")
        self._transporte = transporte or _transporte_padrao
        self._arvores: dict[str, dict] = {}
        self._acesso_conferido = False

    def _pedir(self, caminho: str) -> tuple[int, bytes]:
        token = os.environ.get(self.var_token, "").strip()
        if not token:
            raise ErroDaOrigem(f"falta {self.var_token} no ambiente")
        return self._transporte(f"{self.api}/repos/{self.repo}" + (f"/{caminho}" if caminho else ""),
                                {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                                 "X-GitHub-Api-Version": "2022-11-28"})

    def conferir_acesso(self) -> None:
        if self._acesso_conferido:
            return
        status, corpo = self._pedir("")
        if status in (403, 404):
            raise ErroDaOrigem(f"o token não enxerga o repositório (HTTP {status}): confira o acesso e a aprovação")
        if status != 200:
            raise ErroDaOrigem(f"o serviço respondeu HTTP {status} no repositório")
        try:
            ok = isinstance(json.loads(corpo), dict)
        except ValueError:
            ok = False
        if not ok:
            raise ErroDaOrigem("resposta do serviço fora do formato")
        self._acesso_conferido = True

    def _get(self, caminho: str, aceita_404: bool = False):
        status, corpo = self._pedir(caminho)
        if status == 404 and aceita_404:
            return None
        if status in (401, 403):
            raise ErroDaOrigem(f"o serviço recusou a credencial (HTTP {status})")
        if status != 200:
            partes = caminho.split("?", 1)[0].split("/")
            raise ErroDaOrigem(f"o serviço respondeu HTTP {status} em "
                               f"{partes[1] if partes[0] == 'git' and len(partes) > 1 else partes[0]}")
        try:
            return json.loads(corpo)
        except ValueError:
            raise ErroDaOrigem("resposta do serviço fora do formato") from None

    def ponta(self) -> str | None:
        self.conferir_acesso()
        d = self._get(f"git/ref/heads/{quote(self.ref)}", aceita_404=True)
        if d is None:
            return None
        sha_ = (d.get("object") or {}).get("sha") if isinstance(d, dict) else None
        if not isinstance(sha_, str) or not SHA.fullmatch(sha_):
            raise ErroDaOrigem("resposta do serviço fora do formato")
        return sha_

    def autores(self, branch: str) -> list[dict]:
        """[{login, nome}] of the branch commits, from first to last, without repeats. A branch that does not exist: []."""
        self.conferir_acesso()
        todos, anterior = [], None
        for pagina in range(1, MAXIMO_DE_PAGINAS + 1):
            d = self._get(f"commits?sha={quote(branch, safe='')}&per_page={POR_PAGINA}&page={pagina}",
                          aceita_404=True)
            if d is None:
                return []
            if not isinstance(d, list) or any(not isinstance(c, dict) for c in d):
                raise ErroDaOrigem("resposta do serviço fora do formato")
            if d and d == anterior:
                raise ErroDaOrigem("o serviço repetiu a página dos commits: a lista de autores viria cortada")
            todos += [{"login": (c.get("author") or {}).get("login"),
                       "nome": ((c.get("commit") or {}).get("author") or {}).get("name")} for c in d]
            if len(d) < POR_PAGINA:
                break
            anterior = d
        else:
            raise ErroDaOrigem(f"os commits da branch passaram de {MAXIMO_DE_PAGINAS} páginas: nada foi carregado")
        saida = []
        for a in reversed(todos):  # the API returns newest to oldest
            if a not in saida:
                saida.append(a)
        return saida

    def _arvore(self, commit: str) -> dict:
        if commit not in self._arvores:
            if not SHA.fullmatch(commit or ""):
                raise ErroDaOrigem("commit fora do formato")
            c = self._get(f"git/commits/{commit}", aceita_404=True)
            if c is None:
                raise ErroDaOrigem("o commit não existe no repositório")
            t = self._get(f"git/trees/{c['tree']['sha']}?recursive=1")
            if t.get("truncated"):
                raise ErroDaOrigem("o serviço cortou a árvore da branch: nada foi carregado")
            self._arvores[commit] = {i["path"]: i for i in t.get("tree", []) if i.get("type") != "tree"}
        return self._arvores[commit]

    def arquivos(self, commit: str) -> dict[str, str | None]:
        return {c: (i["sha"] if i.get("type") == "blob" and i.get("mode") in MODOS_DE_ARQUIVO else None)
                for c, i in self._arvore(commit).items()}

    def ler(self, commit: str, caminhos: list[str]) -> dict[str, str]:
        ids = self.arquivos(commit)
        textos = {}
        for c in caminhos:
            if not ids.get(c):
                continue
            b = self._get(f"git/blobs/{ids[c]}")
            try:
                textos[c] = base64.b64decode(b["content"]).decode("utf-8")
            except (KeyError, TypeError, ValueError, UnicodeDecodeError):
                raise ErroDaOrigem("um arquivo da prática não veio como texto UTF-8") from None
        return textos

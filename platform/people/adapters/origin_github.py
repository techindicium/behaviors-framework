"""The practice origin through the GitHub REST API (example from the Indicium Installation; D115): the practice branch
of the registry repository, read-only, with no git on disk.

The same reading as the conduct origin (`plataforma/tabelas/adaptadores/github.py`), repeated here because the people
module does not import from there (D-P1, D-P23), and reduced to what `practice.py` uses:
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

DEFAULT_API = "https://api.github.com"
VALID_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
FILE_MODES = ("100644", "100755")
PER_PAGE = 100
MAX_PAGES = 200
SHA = re.compile(r"[0-9a-f]{40,64}")


class OriginError(Exception):
    """The practice branch could not be read. The message is ours and carries no token, account or full path."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _default_transport(url: str, headers_: dict) -> tuple[int, bytes]:
    open_url = urllib.request.build_opener(_NoRedirect).open
    try:
        with open_url(urllib.request.Request(url, headers=headers_), timeout=60) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except urllib.error.URLError as e:
        raise OriginError(f"o serviço do repositório não respondeu ({type(e.reason).__name__})") from None


class Origin:
    def __init__(self, repo: str, ref: str, token_variable: str, api: str = DEFAULT_API, transport=None):
        if not VALID_REPO.fullmatch(repo or ""):
            raise ValueError("repositório fora do formato dono/nome")
        if not ref or ref.startswith("-") or not re.fullmatch(r"[A-Za-z0-9._/-]{1,100}", ref):
            raise ValueError("branch fora do formato")
        if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", token_variable or ""):
            raise ValueError("nome da variável do token fora do formato")
        parts = urlsplit(api)
        if parts.scheme != "https" or not parts.hostname:
            raise ValueError("o endereço da API tem de ser https")
        self.repo, self.ref, self.token_variable, self.api = repo, ref, token_variable, api.rstrip("/")
        self._transport = transport or _default_transport
        self._trees: dict[str, dict] = {}
        self._access_checked = False

    def _request(self, path: str) -> tuple[int, bytes]:
        token = os.environ.get(self.token_variable, "").strip()
        if not token:
            raise OriginError(f"falta {self.token_variable} no ambiente")
        return self._transport(f"{self.api}/repos/{self.repo}" + (f"/{path}" if path else ""),
                                {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                                 "X-GitHub-Api-Version": "2022-11-28"})

    def check_access(self) -> None:
        if self._access_checked:
            return
        status, body = self._request("")
        if status in (403, 404):
            raise OriginError(f"o token não enxerga o repositório (HTTP {status}): confira o acesso e a aprovação")
        if status != 200:
            raise OriginError(f"o serviço respondeu HTTP {status} no repositório")
        try:
            ok = isinstance(json.loads(body), dict)
        except ValueError:
            ok = False
        if not ok:
            raise OriginError("resposta do serviço fora do formato")
        self._access_checked = True

    def _get(self, path: str, accept_404: bool = False):
        status, body = self._request(path)
        if status == 404 and accept_404:
            return None
        if status in (401, 403):
            raise OriginError(f"o serviço recusou a credencial (HTTP {status})")
        if status != 200:
            parts = path.split("?", 1)[0].split("/")
            raise OriginError(f"o serviço respondeu HTTP {status} em "
                               f"{parts[1] if parts[0] == 'git' and len(parts) > 1 else parts[0]}")
        try:
            return json.loads(body)
        except ValueError:
            raise OriginError("resposta do serviço fora do formato") from None

    def tip(self) -> str | None:
        self.check_access()
        d = self._get(f"git/ref/heads/{quote(self.ref)}", accept_404=True)
        if d is None:
            return None
        sha_ = (d.get("object") or {}).get("sha") if isinstance(d, dict) else None
        if not isinstance(sha_, str) or not SHA.fullmatch(sha_):
            raise OriginError("resposta do serviço fora do formato")
        return sha_

    def authors(self, branch: str) -> list[dict]:
        """[{login, nome}] of the branch commits, from first to last, without repeats. A branch that does not exist: []."""
        self.check_access()
        everyone, previous = [], None
        for page in range(1, MAX_PAGES + 1):
            d = self._get(f"commits?sha={quote(branch, safe='')}&per_page={PER_PAGE}&page={page}",
                          accept_404=True)
            if d is None:
                return []
            if not isinstance(d, list) or any(not isinstance(c, dict) for c in d):
                raise OriginError("resposta do serviço fora do formato")
            if d and d == previous:
                raise OriginError("o serviço repetiu a página dos commits: a lista de autores viria cortada")
            everyone += [{"login": (c.get("author") or {}).get("login"),
                       "name": ((c.get("commit") or {}).get("author") or {}).get("name")} for c in d]
            if len(d) < PER_PAGE:
                break
            previous = d
        else:
            raise OriginError(f"os commits da branch passaram de {MAX_PAGES} páginas: nada foi carregado")
        out = []
        for a in reversed(everyone):  # the API returns newest to oldest
            if a not in out:
                out.append(a)
        return out

    def _tree(self, commit: str) -> dict:
        if commit not in self._trees:
            if not SHA.fullmatch(commit or ""):
                raise OriginError("commit fora do formato")
            c = self._get(f"git/commits/{commit}", accept_404=True)
            if c is None:
                raise OriginError("o commit não existe no repositório")
            t = self._get(f"git/trees/{c['tree']['sha']}?recursive=1")
            if t.get("truncated"):
                raise OriginError("o serviço cortou a árvore da branch: nada foi carregado")
            self._trees[commit] = {i["path"]: i for i in t.get("tree", []) if i.get("type") != "tree"}
        return self._trees[commit]

    def files(self, commit: str) -> dict[str, str | None]:
        return {c: (i["sha"] if i.get("type") == "blob" and i.get("mode") in FILE_MODES else None)
                for c, i in self._tree(commit).items()}

    def read(self, commit: str, paths: list[str]) -> dict[str, str]:
        ids = self.files(commit)
        texts = {}
        for c in paths:
            if not ids.get(c):
                continue
            b = self._get(f"git/blobs/{ids[c]}")
            try:
                texts[c] = base64.b64decode(b["content"]).decode("utf-8")
            except (KeyError, TypeError, ValueError, UnicodeDecodeError):
                raise OriginError("um arquivo da prática não veio como texto UTF-8") from None
        return texts

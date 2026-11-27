"""The "folder of files" source (M26, front 1b): only for tests and phase 1 (architecture §2.2).

The folder has ready conversations (`*.jsonl`, in `conversation/1` or `conversation/2`) and a `mapa.json` next to them:
`{"<file>.jsonl": "<identity>", ...}`. The map only lists who is in the registry, and so the source filters by user: a
conversation outside the map, or with an identity outside the given list, is neither listed nor read.

It is never the path for BEP conversations in phase 3: filling it would mean copying by hand the logs from people's computers.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import Source, SourceRejected

MAP = "mapa.json"


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_bytes().decode("utf-8").splitlines() if l.strip()]


class Adapter(Source):
    NAME = "file"
    TYPE = "ready_conversation"
    FILTERS_BY_USER = "yes"

    def __init__(self, folder):
        self.folder = Path(folder)
        map_file = self.folder / MAP
        if not map_file.is_file():
            raise SourceRejected(f"a pasta não tem o {MAP}: sem ele, nenhuma conversa tem dono")
        data = json.loads(map_file.read_bytes().decode("utf-8"))
        if not isinstance(data, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in data.items()):
            raise SourceRejected(f"o {MAP} deve ser um objeto arquivo → identidade")
        self._map = data
        self._sessions: dict[str, Path] = {}

    def list_sessions(self, window, identities) -> list[dict]:
        """The sessions of the given identities (those in the registry), without content. The `{start, end}` window
        (ISO, UTC), when given, filters by the start of the conversation."""
        accepted = {str(i).strip().lower() for i in (identities or [])}
        out = []
        for name, identity in sorted(self._map.items()):
            if identity.strip().lower() not in accepted:
                continue  # whoever is outside the registry is not listed, counted nor read beyond the header
            path = self.folder / name
            if not path.is_file() or path.suffix != ".jsonl" or path.parent != self.folder:
                continue
            header = _read_jsonl(path)[0]
            key = header.get("key") or {}
            start = (key.get("window") or {}).get("start")
            end = (key.get("window") or {}).get("end")
            if window and start and ((window.get("start") and start < window["start"])
                                     or (window.get("end") and start > window["end"])):
                continue
            session = str(key.get("claude_session") or path.stem)
            self._sessions[session] = path
            out.append({"session": session, "identity": identity, "surface": key.get("surface"),
                        "start": start, "end": end})
        return out

    def fetch_conversation(self, session: str) -> list[dict]:
        """The conversation lines of an already listed session (only listed ones: the registry filter comes first)."""
        if session not in self._sessions:
            raise SourceRejected("sessão não listada: liste as sessões das identidades do cadastro antes de buscar")
        return _read_jsonl(self._sessions[session])

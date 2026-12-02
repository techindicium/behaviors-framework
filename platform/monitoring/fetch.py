"""Command line of the monitoring module (Platform, D55). Only reads; writes nothing.

  python -I platform/monitoring/fetch.py --adapter <name> --profile <assistant profile .json> --session <session id>
         --start <ISO 8601 with offset> --end <ISO 8601 with offset> [--surface <a profile surface>] [--jsonl]
         [--params '<JSON with the adapter arguments>']

The profile (`platform/people/profiles/assistant.json`, or another assistant's) gives the tool's names; there is no
default.

Without `--jsonl`, prints the whole result in JSON (header, events, level, what was missing). With `--jsonl`, prints the
`conversation/1` file (header on line 1, one event per line). The credential comes from the environment, through the
variables the adapter names. The file adapters receive the folder (and the generic one, the mapping) in `--params`,
a JSON object with the adapter arguments (`{"folder": "...", "mapping": {...}}`); a credential never goes there.
Error: the message on standard error and exit status 2; credential refused, exit status 3.
"""

from __future__ import annotations

import argparse
import importlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from monitoring.interface import AuthenticationError, SourceError, fetch_conversation, to_jsonl  # noqa: E402


def load_adapter(name: str, params: dict | None = None):
    if not re.fullmatch(r"[a-z][a-z0-9_]*", name or ""):
        raise ValueError("invalid adapter name")
    from monitoring.adapters import renamed_message
    if renamed_message(name):
        raise ValueError(renamed_message(name))
    try:
        module = importlib.import_module(f"monitoring.adapters.{name}")
    except ImportError:
        raise ValueError(f"there is no adapter {name}") from None
    if not hasattr(module, "Adapter"):
        raise ValueError(f"there is no adapter {name}")
    if params is not None and not isinstance(params, dict):
        raise ValueError("the adapter parameters are a JSON object")
    try:
        return module.Adapter(**(params or {}))
    except TypeError:
        raise ValueError(f"parameters the adapter {name} does not accept") from None


def load_profile(path: str):
    """The assistant profile from a JSON file, as its vocabulary (`vocabulary.Vocabulary`)."""
    from monitoring.vocabulary import vocabulary
    try:
        data = json.loads(Path(path).read_bytes().decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        raise ValueError("the assistant profile does not read as JSON") from None
    return vocabulary(data)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Fetches an assistant conversation from the monitoring tool.")
    p.add_argument("--adapter", required=True)
    p.add_argument("--profile", required=True, help="the assistant profile (JSON with the telemetry section)")
    p.add_argument("--session", required=True)
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--surface")
    p.add_argument("--jsonl", action="store_true")
    p.add_argument("--params")
    a = p.parse_args(argv)
    try:
        params = json.loads(a.params) if a.params else None
        profile = load_profile(a.profile)
        result = fetch_conversation(load_adapter(a.adapter, params), a.session, a.start, a.end, a.surface,
                                    profile=profile)
        output = to_jsonl(result) if a.jsonl else \
            json.dumps(result, ensure_ascii=False, indent=1).encode("utf-8") + b"\n"
    except AuthenticationError as e:
        sys.stderr.buffer.write(f"Refused: {e}\n".encode("utf-8"))
        return 3
    except (SourceError, ValueError) as e:
        sys.stderr.buffer.write(f"Failed: {e}\n".encode("utf-8"))
        return 2
    sys.stdout.buffer.write(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())

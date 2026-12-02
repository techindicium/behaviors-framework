"""The adapters, one per monitoring tool. Only here does the name of a tool appear (D4).

Each `<name>.py` file has an `Adapter(interface.MonitoringSource)` class; the command line (`fetch.py`) finds it by the
file name, with no fixed list.

`RENAMED`: adapter names that changed. A configuration with an old name stops with a message naming the new one; the
old name is never accepted silently.
"""

from __future__ import annotations

RENAMED = {"otlp_arquivo": "otlp_file", "generico": "generic"}


def renamed_message(name) -> str | None:
    """The message for an old adapter name, or None."""
    new = RENAMED.get(name) if isinstance(name, str) else None
    return None if new is None else f"the adapter {name} is now called {new}: change the name in the configuration"

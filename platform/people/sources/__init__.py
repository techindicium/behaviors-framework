"""The conversation sources of the people enablement module (M26; D86, architecture §2.2).

The interface, the constants and the core of the collection live in `interface.py` (front 3a); here they are only
re-exported, so the adapters keep using `from . import Fonte`.
"""

from __future__ import annotations

from .interface import FILTERS, ADMIN_STEP, TYPES, SessionUnavailable, Source, SourceRejected  # noqa: F401

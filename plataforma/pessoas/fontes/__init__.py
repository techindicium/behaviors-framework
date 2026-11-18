"""As fontes de conversas do módulo de enablement de pessoas (M26; D86, arquitetura §2.2).

A interface, as constantes e o núcleo da coleta moram em `interface.py` (frente 3a); aqui só se reexportam, para os
adaptadores continuarem com `from . import Fonte`.
"""

from __future__ import annotations

from .interface import FILTRA, PASSO_DO_ADMIN, TIPOS, Fonte, FonteRecusada  # noqa: F401

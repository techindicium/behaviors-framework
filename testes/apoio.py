"""Apoio comum aos testes do repositório (só biblioteca padrão).

Veio do BEP (D119) sem o que era do plugin: o leitor do `pecas.md`, a simulação da empresa e a triagem da V1.
"""

from __future__ import annotations

from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PESSOAS = RAIZ / "plataforma" / "pessoas"
MONITORAMENTO = RAIZ / "plataforma" / "monitoramento"
MEDIDOR = RAIZ / "medidor"
FIXTURES = RAIZ / "testes" / "fixtures" / "pessoas"

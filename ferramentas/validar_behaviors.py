"""Atalho: o validador vive no plugin, em bep/skills/revisar-conduta/scripts/validar_behaviors.py (M08).

O juiz de conduta valida os comportamentos da Instalação antes de usá-los; por isso o validador foi para
dentro do plugin. Este arquivo mantém o caminho antigo para os testes e para a linha de comando.
"""

import importlib.util
import sys
from pathlib import Path

_ALVO = Path(__file__).resolve().parents[1] / "bep" / "skills" / "revisar-conduta" / "scripts" / "validar_behaviors.py"
_spec = importlib.util.spec_from_file_location("validar_behaviors", _ALVO)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

if __name__ == "__main__":
    sys.exit(_mod.main(sys.argv[1:]))
sys.modules[__name__] = _mod

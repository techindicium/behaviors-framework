"""Módulo de conexão com monitoramento (Plataforma, D55). A interface está em `interface.py`."""

from .interface import (ErroDeAutenticacao, ErroDeFonte, Fonte, RespostaForaDoFormato, buscar_conversa,
                        para_jsonl)

__all__ = ["ErroDeAutenticacao", "ErroDeFonte", "Fonte", "RespostaForaDoFormato", "buscar_conversa", "para_jsonl"]

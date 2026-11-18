"""A fonte "telemetria" (M26, frente 3a; arquitetura §2.2): as conversas pela ferramenta de monitoramento.

Usa um adaptador de `plataforma/monitoramento/` (a interface agnóstica da D55), que, além de `buscar_registros`, saiba
listar as sessões de um usuário: `listar_sessoes_do_usuario(identidade, inicio, fim)` devolve
`[{sessao, superficie, inicio, fim}]`. A listagem é uma chamada por identidade, só das que têm aceite: o filtro é na
própria fonte (`FILTRA_POR_USUARIO = "sim"`). Sem essa operação, a fonte recusa.

A conversa vem do `monitoramento.interface.buscar_conversa`, em `conversa/1` (o cabeçalho e os eventos). A credencial
é do adaptador de monitoramento, lida do ambiente por ele; aqui não há rede nem credencial.
"""

from __future__ import annotations

import sys
from pathlib import Path

from . import Fonte, FonteRecusada

_PLATAFORMA = Path(__file__).resolve().parents[2]


def _monitoramento():
    """A interface de monitoramento, importada só quando a fonte liga (o bundle do job não a leva sem precisar)."""
    if str(_PLATAFORMA) not in sys.path:
        sys.path.insert(0, str(_PLATAFORMA))
    from monitoramento import interface
    return interface


class Adaptador(Fonte):
    NOME = "telemetria"
    TIPO = "telemetria"
    FILTRA_POR_USUARIO = "sim"

    def __init__(self, monitor):
        if not callable(getattr(monitor, "listar_sessoes_do_usuario", None)) \
                or not callable(getattr(monitor, "buscar_registros", None)):
            raise FonteRecusada("o adaptador de monitoramento não lista as sessões por usuário: sem isso, a fonte "
                                "entregaria a conversa de todos")
        self._monitor = monitor
        self._sessoes: dict[str, tuple] = {}

    def listar_sessoes(self, janela, identidades) -> list[dict]:
        """As sessões das identidades dadas, uma chamada por identidade. A janela `{inicio, fim}` é obrigatória."""
        if not isinstance(janela, dict) or not janela.get("inicio") or not janela.get("fim"):
            raise FonteRecusada("a fonte telemetria precisa da janela com início e fim")
        mon = _monitoramento()
        ini, fim = mon.ler_hora(janela["inicio"], "início da janela"), mon.ler_hora(janela["fim"], "fim da janela")
        saida = []
        for identidade in identidades or []:
            sessoes = self._monitor.listar_sessoes_do_usuario(identidade, ini, fim)
            if not isinstance(sessoes, list):
                raise mon.RespostaForaDoFormato("a listagem de sessões não é uma lista")
            for s in sessoes:
                if not isinstance(s, dict) or not isinstance(s.get("sessao"), str):
                    raise mon.RespostaForaDoFormato("sessão listada fora do formato")
                # a busca cobre a sessão inteira, também a parte fora da janela pedida
                s_ini = mon.ler_hora(s["inicio"], "início da sessão") if s.get("inicio") else ini
                s_fim = mon.ler_hora(s["fim"], "fim da sessão") if s.get("fim") else fim
                self._sessoes[s["sessao"]] = (min(ini, s_ini), max(fim, s_fim), s.get("superficie"))
                saida.append({"sessao": s["sessao"], "identidade": s.get("identidade", identidade),
                              "superficie": s.get("superficie"), "inicio": s.get("inicio"), "fim": s.get("fim")})
        return saida

    def buscar_conversa(self, sessao: str) -> list[dict]:
        """O `conversa/1` de uma sessão já listada: o cabeçalho na linha 1 e os eventos."""
        if sessao not in self._sessoes:
            raise FonteRecusada("sessão não listada: liste as sessões das identidades com aceite antes de buscar")
        ini, fim, superficie = self._sessoes[sessao]
        r = _monitoramento().buscar_conversa(self._monitor, sessao, ini, fim, superficie)
        return [r["cabecalho"], *r["eventos"]]

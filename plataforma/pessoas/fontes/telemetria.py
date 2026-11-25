"""A fonte "telemetria" (M26, frente 3a; arquitetura §2.2): as conversas pela ferramenta de monitoramento.

O job a monta pela configuração (`fontes/configuracao.py`: o adaptador e, no genérico, o mapeamento). Usa um adaptador
de `plataforma/monitoramento/` (a interface agnóstica da D55), que, além de `buscar_registros`, saiba
listar as sessões de um usuário: `listar_sessoes_do_usuario(identidade, inicio, fim)` devolve
`[{sessao, identidade, superficie, inicio, fim}]`. A listagem é uma chamada por identidade, só das do cadastro: o
filtro é na própria fonte (`FILTRA_POR_USUARIO = "sim"`). A sessão que volta em mais de uma identidade (a mesma pessoa
pelo e-mail e pela conta) sai uma vez só. Sem essa operação, a fonte recusa. O dono de cada sessão vem
do monitor e tem de ser a identidade pedida: sem dono, a sessão fica fora; com outro, a coleta para.

A conversa vem do `monitoramento.interface.buscar_conversa`, em `conversa/1` (o cabeçalho e os eventos). A credencial
é do adaptador de monitoramento, lida do ambiente por ele; aqui não há rede nem credencial.
"""

from __future__ import annotations

import sys
from pathlib import Path

from . import Fonte, FonteRecusada

_PLATAFORMA = Path(__file__).resolve().parents[2]


def _chave(identidade: str) -> str:
    """A mesma normalização do cadastro: sem espaços nas pontas e em minúsculas."""
    return identidade.strip().lower()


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
        # fase 3: a listagem da base da interface só recusa; vale a do adaptador
        if not callable(getattr(monitor, "listar_sessoes_do_usuario", None)) \
                or not _monitoramento().lista_por_usuario(monitor) \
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
        saida, vistas = [], set()
        for identidade in identidades or []:
            sessoes = self._monitor.listar_sessoes_do_usuario(identidade, ini, fim)
            if not isinstance(sessoes, list):
                raise mon.RespostaForaDoFormato("a listagem de sessões não é uma lista")
            for s in sessoes:
                if not isinstance(s, dict) or not isinstance(s.get("sessao"), str):
                    raise mon.RespostaForaDoFormato("sessão listada fora do formato")
                # F2 da 7a: o dono vem do monitor, nunca da identidade pedida. Sem dono, a sessão sai sem identidade
                # (o núcleo a deixa fora e conta) e não pode ser buscada; com outro dono, o filtro falhou
                dono = s.get("identidade")
                if not isinstance(dono, str) or not dono.strip():
                    if s["sessao"] in vistas:
                        continue
                    vistas.add(s["sessao"])
                    saida.append({"sessao": s["sessao"], "identidade": None, "superficie": s.get("superficie"),
                                  "inicio": s.get("inicio"), "fim": s.get("fim")})
                    continue
                if _chave(dono) != _chave(identidade):
                    raise FonteRecusada("o monitor devolveu, na listagem de uma pessoa, uma sessão de outra: a "
                                        "coleta para")
                # crítica da fase 7: a pessoa com outras identidades (o e-mail e a conta) tem a mesma sessão nas
                # duas listagens; ela sai uma vez só (o núcleo também tira a duplicata, para toda fonte)
                if s["sessao"] in vistas:
                    continue
                vistas.add(s["sessao"])
                # a busca cobre a sessão inteira, também a parte fora da janela pedida
                s_ini = mon.ler_hora(s["inicio"], "início da sessão") if s.get("inicio") else ini
                s_fim = mon.ler_hora(s["fim"], "fim da sessão") if s.get("fim") else fim
                self._sessoes[s["sessao"]] = (min(ini, s_ini), max(fim, s_fim), s.get("superficie"))
                saida.append({"sessao": s["sessao"], "identidade": dono, "superficie": s.get("superficie"),
                              "inicio": s.get("inicio"), "fim": s.get("fim")})
        return saida

    def buscar_conversa(self, sessao: str) -> list[dict]:
        """O `conversa/1` de uma sessão já listada: o cabeçalho na linha 1 e os eventos."""
        if sessao not in self._sessoes:
            raise FonteRecusada("sessão não listada: liste as sessões das identidades do cadastro antes de buscar")
        ini, fim, superficie = self._sessoes[sessao]
        r = _monitoramento().buscar_conversa(self._monitor, sessao, ini, fim, superficie)
        return [r["cabecalho"], *r["eventos"]]

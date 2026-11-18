"""As fontes de conversas do módulo de enablement de pessoas (M26, frente 1b; D86, arquitetura §2.2).

Um adaptador por fonte, cada um num arquivo desta pasta. O nome da ferramenta só aparece no arquivo do adaptador (D4).

**A ordem que protege quem não aceitou (D86):**
1. o job lê os aceites vigentes e monta, só em memória, a lista das identidades que aceitaram;
2. o adaptador recebe essa lista e lista **só as sessões delas**;
3. o núcleo calcula o `pessoa_id` (`contrato.pessoa_id`): o adaptador nunca calcula pseudônimo;
4. só então o texto é buscado.

Cada adaptador declara `FILTRA_POR_USUARIO` como constante (`"sim"` ou `"nao"`), conferida por teste. Com `"nao"`, a
fonte entrega o texto de todos, e só liga com um passo explícito do admin na configuração.
"""

from __future__ import annotations

TIPOS = ("conversa_pronta", "telemetria", "vereditos_prontos", "sintetico")
FILTRA = ("sim", "nao")


class FonteRecusada(Exception):
    """A fonte não pode ser usada como está (configuração faltando, identidade sem aceite). A mensagem nunca traz
    identificador nem texto."""


class Fonte:
    """A interface de uma fonte. `listar_sessoes` devolve `[{sessao, identidade, superficie, inicio, fim}]`, sem
    conteúdo e só das identidades dadas; `buscar_conversa` devolve as linhas de um `conversa/1` ou `conversa/2`."""

    NOME = ""
    TIPO = ""
    FILTRA_POR_USUARIO = ""
    VERSAO = "1"

    def listar_sessoes(self, janela: dict | None, identidades) -> list[dict]:
        raise NotImplementedError

    def buscar_conversa(self, sessao: str) -> list[dict]:
        raise NotImplementedError

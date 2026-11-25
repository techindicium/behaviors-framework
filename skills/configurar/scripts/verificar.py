"""A configuração e a verificação do módulo de pessoas (skill `configurar`, fase 5; ligada às fases 3 e 4 na junção).

Quatro comandos, todos sem segredo na saída:
- `conferir --config <arquivo>`: confere o arquivo da configuração (`configuracao-pessoas/1`; o exemplo está em
  `assets/configuracao.exemplo.json`, e o de verdade fica fora do git, em `instalacao/local/`). Diz o que está errado e
  o que ainda está em aberto (`A_CONFIRMAR`). O valor que parece um segredo é recusado: o segredo vai ao cofre, gravado
  pelo admin num terminal à parte, e a configuração guarda só o nome da chave. A seção `telemetria` é a que o job lê
  (`{adaptador, parametros, mapeamento}`, `fontes/configuracao.py`), e a `modelo`, a do `modelo.conferir_config`;
- `para-job --config <arquivo>`: a configuração do job (`job._config`), as variáveis e os parâmetros da implantação e
  o conteúdo dos arquivos que o admin grava no volume que o job lê (os termos proibidos, a telemetria e o modelo; o
  cadastro, que tem identidades, ele copia do lugar dele, sem passar pela conversa). Com um campo do job em aberto,
  não monta nada e sai com 2; com outro campo em aberto, monta e sai com 2;
- `verificar [--config <arquivo>] [--juiz sintetico|sessao|api] [--pasta <dir>] [--real [--identidade <id>]
  [--inicio <iso> --fim <iso>]]`: o fim da configuração. Lista as sessões de uma pessoa, roda a sonda do texto,
  mascara uma conversa e a julga. Sem `--real`, a fonte, a pessoa (`@exemplo.invalid`) e a conversa são de
  demonstração. Com `--real`, a fonte é a da chave `telemetria` e a pessoa é uma do cadastro (`cadastro.arquivo`, fora
  do git): a identidade nunca sai na tela. O juiz é o de demonstração (`sintetico`), o da sessão de quem opera
  (`sessao`: para depois do dossiê, e `fechar --pasta <dir>` consolida) ou o modelo pela conta da empresa (`api`: a
  chave `modelo`, com a credencial na variável de ambiente que ela nomeia);
- `fechar --pasta <dir>`: o fim do modo `sessao`.

Toda saída vem de `plataforma/pessoas/textos/<idioma>.json`, pela chave `idioma` da configuração. Sai com 0 quando
passa, 1 quando há erro e 2 quando falta algo que ainda é `A_CONFIRMAR`.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
PESSOAS = RAIZ / "plataforma" / "pessoas"
for _p in (PESSOAS, RAIZ / "plataforma"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import agregados  # noqa: E402
import cadastro  # noqa: E402
import contrato  # noqa: E402
import juiz_pessoas as jp  # noqa: E402
import mascara  # noqa: E402
import modelo as modelo_mod  # noqa: E402
import modelo_juiz as mj  # noqa: E402
import textos  # noqa: E402
from fontes import configuracao as fontes_configuracao  # noqa: E402
from fontes import interface, sonda  # noqa: E402
from fontes import telemetria as fonte_telemetria  # noqa: E402

ESQUEMA = "configuracao-pessoas/1"
EM_ABERTO = "A_CONFIRMAR"
HORARIOS = ("PAUSED", "UNPAUSED")
GENERICO = fontes_configuracao.GENERICO
# os campos de texto de cada seção; `A_CONFIRMAR` é aceito e vai à lista do que está em aberto. A `telemetria` e o
# `modelo` têm o formato das peças que o job lê e são conferidos por elas
TEXTOS_DA_SECAO = {
    "plataforma": ("perfil", "identidade_de_servico", "schema", "cofre", "chave_do_sal"),
    "telemetria": (),
    "origem_da_telemetria": ("onde", "acesso"),
    "modelo": (),
    "cadastro": ("origem",),
    "mascara": ("lista_local",),
    "job": ("agenda",),
    "painel": ("onde",),
}
ARQUIVOS_DO_JOB = ("cadastro", "telemetria", "modelo")
JUIZES = ("sintetico", "sessao", "api")
# os campos sem os quais o job não se implanta (o `para-job` não monta os parâmetros com um deles em aberto). Os do
# cadastro, da telemetria e do modelo só são cobrados quando a coleta ou o modo `api` estão ligados
CAMPOS_DO_JOB = ("plataforma.schema", "plataforma.cofre", "plataforma.chave_do_sal", "mascara.arquivo_no_job",
                 "mascara.lista_no_job", "plataforma.chave_do_modelo", "modelo.provedor", "telemetria.mapeamento",
                 *(f"job.arquivos.{a}" for a in ARQUIVOS_DO_JOB))
# o arquivo dos termos proibidos que o job lê (`--termos-proibidos`); o mesmo esquema do ponto de entrada do job
ESQUEMA_TERMOS = "termos-proibidos/1"

# a demonstração: nada disto é dado de alguém
IDENTIDADE_DEMO = "pessoa-demo@exemplo.invalid"
SESSAO_DEMO = "sessao-demo-1"
SAL_DEMO = b"sal-de-demonstracao-da-verificacao"
FECHADAS_ATE = "2026-11-03T00:00:00Z"
SEM_SEGUNDA = "verificacao"
# a janela da verificação real sem `--inicio`/`--fim`: os últimos dias até agora
DIAS_DA_JANELA = 30


# ------------------------------------------------------------------------------------------------ a configuração

def ler(caminho) -> dict:
    return json.loads(Path(caminho).read_bytes().decode("utf-8"))


def idioma_de(config) -> str:
    v = config.get("idioma", textos.PADRAO) if isinstance(config, dict) else textos.PADRAO
    return v if v in textos.IDIOMAS else textos.PADRAO


# crítica da fase 7: os formatos de token que a máscara não marca como credencial (o token fino do repositório de código,
# `<prefixo>_pat_…`; o da plataforma de dados em maiúsculas, `DAPI…`) e a chave hexadecimal longa (40 ou mais)
SEGREDO_CRU = re.compile(r"(?i)(?<![A-Za-z0-9])(?:[a-z]+_pat_|dapi)[A-Za-z0-9_-]{16,}"
                         r"|(?<![0-9A-Fa-f])[0-9A-Fa-f]{40,}(?![0-9A-Fa-f])")
# o nome de chave que diz segredo, dentro de um valor aninhado (`modelo.cabecalhos.x-api-key`); o `var_*` e o
# `variavel_*` são nomes de variável de ambiente, e passam
NOME_DE_SEGREDO = re.compile(r"(?i)token|senha|segredo|secret|password|passwd|pwd|chave|key|credencia|credential|"
                             r"auth|cookie|bearer")


def _parece_segredo(valor: str) -> bool:
    """O valor que a máscara troca por `[credencial]` (uma chave, um token, uma senha) ou que tem o formato de um
    token cru (`SEGREDO_CRU`): o segredo nunca fica aqui."""
    return "[credencial]" in mascara.Mascara().texto(valor) or bool(SEGREDO_CRU.search(valor))


def _texto_ok(valor, campo: str, idioma: str, erros: list, abertos: list) -> None:
    if valor == EM_ABERTO:
        abertos.append(campo)
    elif not isinstance(valor, str) or not valor.strip():
        erros.append(textos.texto("configurar.erro.texto", idioma, campo=campo))
    elif _parece_segredo(valor):
        erros.append(textos.texto("configurar.erro.segredo", idioma, campo=campo))


def telemetria_ligada(config) -> bool:
    """A coleta pela telemetria está escolhida: o adaptador está dito (e não em aberto)."""
    tel = config.get("telemetria") if isinstance(config, dict) else None
    return isinstance(tel, dict) and tel.get("adaptador") not in (None, EM_ABERTO)


def modo_api(config) -> bool:
    mod = config.get("modelo") if isinstance(config, dict) else None
    return isinstance(mod, dict) and mod.get("modo") == "api"


def _segredos_em(valor, campo: str, idioma: str, erros: list, nomes: bool = True, aninhado: bool = False) -> None:
    """Confere o valor inteiro, em qualquer nível (crítica da fase 7: antes, só os textos do primeiro nível): o texto
    que parece segredo, a chave que parece segredo (sai como `<chave>`, sem o valor) e, com `nomes`, abaixo do primeiro
    nível, a chave com nome de segredo e um texto como valor (`cabecalhos.x-api-key`). O primeiro nível tem a
    conferência dos nomes da peça dele."""
    erro = lambda c: erros.append(textos.texto("configurar.erro.segredo", idioma, campo=c))  # noqa: E731
    if isinstance(valor, str):
        if _parece_segredo(valor):
            erro(campo)
    elif isinstance(valor, list):
        for i, v in enumerate(valor):
            _segredos_em(v, f"{campo}[{i}]", idioma, erros, nomes, aninhado)
    elif isinstance(valor, dict):
        for k in sorted(valor, key=str):
            v, chave = valor[k], str(k)
            if _parece_segredo(chave):
                erro(f"{campo}.<chave>")
                continue
            sub = f"{campo}.{chave}"
            if nomes and aninhado and isinstance(v, str) and v.strip() and NOME_DE_SEGREDO.search(chave) \
                    and not chave.lower().startswith(("var_", "variavel_")):
                erro(sub)
                continue
            _segredos_em(v, sub, idioma, erros, nomes, True)


def _conferir_telemetria(tel: dict, idioma: str, erros: list, abertos: list) -> None:
    """A seção `telemetria` no formato que o job lê (`fontes/configuracao.conferir`); o mapeamento do genérico pelo
    `mapeamento-telemetria/1` quando vem inteiro, ou o caminho do arquivo dele (relativo à configuração)."""
    if tel.get("adaptador") == EM_ABERTO:
        abertos.append("telemetria.adaptador")
        return
    try:
        c = fontes_configuracao.conferir(tel, idioma)
    except fontes_configuracao.ConfiguracaoRecusada as e:
        erros.append(textos.texto("configurar.erro.telemetria", idioma, motivo=str(e)))
        return
    _segredos_em(c["parametros"], "telemetria.parametros", idioma, erros)
    if c["adaptador"] != GENERICO:
        return
    mapa = c["mapeamento"]
    if mapa == EM_ABERTO:
        abertos.append("telemetria.mapeamento")
    elif isinstance(mapa, dict):
        # o mapeamento vai inteiro ao arquivo da telemetria: os valores são conferidos (os nomes dele são de campo)
        _segredos_em(mapa, "telemetria.mapeamento", idioma, erros, nomes=False)
        from monitoramento.adaptadores import generico
        try:
            generico.conferir_mapeamento(mapa)
        except generico.MapeamentoRecusado as e:  # a mensagem diz a chave, nunca um valor
            erros.append(textos.texto("configurar.erro.mapeamento", idioma, motivo=str(e)))
        else:
            # achado da junção: sem a superfície, a conversa não fica no formato do juiz e sai da carga calada
            if not mapa.get("superficie"):
                erros.append(textos.texto("configurar.erro.mapeamento", idioma,
                                          motivo=textos.texto("configurar.erro.mapeamento_sem_superficie", idioma)))
    elif not isinstance(mapa, str) or not mapa.strip():
        erros.append(textos.texto("configurar.erro.mapeamento", idioma,
                                  motivo=textos.texto("configurar.erro.mapeamento_objeto_ou_arquivo", idioma)))


def _conferir_modelo(mod: dict, idioma: str, erros: list, abertos: list) -> None:
    """A seção `modelo` pelo `modelo.conferir_config` e, no modo `api`, pelo adaptador do provedor (montado sem
    chamar nada)."""
    if mod.get("modo") not in modelo_mod.MODOS:
        erros.append(textos.texto("configurar.erro.modelo_modo", idioma))
        return
    if mod["modo"] == "api":
        if mod.get("provedor") == EM_ABERTO:
            abertos.append("modelo.provedor")
            return
        if not isinstance(mod.get("provedor"), str) or not mod["provedor"].strip():
            erros.append(textos.texto("configurar.erro.modelo_provedor", idioma))
            return
    _segredos_em({k: v for k, v in mod.items() if k not in ("modo", "provedor")}, "modelo", idioma, erros)
    try:
        c = modelo_mod.conferir_config(mod)
        if c["modo"] == "api":
            modelo_mod.adaptador(c["provedor"], c)
    except ValueError as e:  # os textos do modelo e dos adaptadores nunca levam um valor
        erros.append(textos.texto("configurar.erro.modelo", idioma, motivo=str(e)))


def _conferir_arquivos_do_job(config: dict, job: dict, idioma: str, erros: list, abertos: list) -> None:
    """Os caminhos, no lugar que o job lê e fora do git, dos arquivos que o admin grava: o cadastro e a telemetria
    com a coleta ligada, o modelo no modo `api`. Nulo quando não se usa."""
    arqs = job.get("arquivos")
    if not isinstance(arqs, dict) or set(arqs) != set(ARQUIVOS_DO_JOB):
        erros.append(textos.texto("configurar.erro.arquivos_do_job", idioma, campos=", ".join(ARQUIVOS_DO_JOB)))
        return
    precisa = {"cadastro": telemetria_ligada(config), "telemetria": telemetria_ligada(config),
               "modelo": modo_api(config)}
    for nome in ARQUIVOS_DO_JOB:
        campo = f"job.arquivos.{nome}"
        if arqs[nome] is None:
            if precisa[nome]:
                erros.append(textos.texto("configurar.erro.arquivo_no_job", idioma, campo=campo))
        else:
            _texto_ok(arqs[nome], campo, idioma, erros, abertos)


def conferir_configuracao(config) -> tuple[list[str], list[str]]:
    """(erros, em aberto). Os erros já vêm no idioma da configuração; os campos em aberto são os nomes, em ordem."""
    idioma = idioma_de(config)
    if not isinstance(config, dict) or config.get("esquema") != ESQUEMA:
        return [textos.texto("configurar.erro.esquema", idioma, esquema=ESQUEMA)], []
    erros: list[str] = []
    abertos: list[str] = []
    if config.get("idioma", textos.PADRAO) not in textos.IDIOMAS:
        erros.append(textos.texto("configurar.erro.idioma", idioma))
    secoes = {}
    for secao, campos in TEXTOS_DA_SECAO.items():
        s = config.get(secao)
        if not isinstance(s, dict):
            erros.append(textos.texto("configurar.erro.secao", idioma, campo=secao))
            continue
        secoes[secao] = s
        for campo in campos:
            _texto_ok(s.get(campo), f"{secao}.{campo}", idioma, erros, abertos)
    if "telemetria" in secoes:
        _conferir_telemetria(secoes["telemetria"], idioma, erros, abertos)
    if "modelo" in secoes:
        _conferir_modelo(secoes["modelo"], idioma, erros, abertos)
        if modo_api(config) and "plataforma" in secoes:  # a credencial do modelo vem do cofre, pelo nome da chave
            _texto_ok(secoes["plataforma"].get("chave_do_modelo"), "plataforma.chave_do_modelo", idioma, erros,
                      abertos)
    cad = secoes.get("cadastro")
    if cad is not None:
        # crítica da fase 5: o job suprime só abaixo de `agregados.K`; o mínimo maior seria uma promessa que ele não
        # cumpre. Até o job ler o valor (fase 8), só o K passa
        k = cad.get("grupo_minimo")
        if isinstance(k, bool) or not isinstance(k, int) or k != agregados.K:
            erros.append(textos.texto("configurar.erro.grupo_minimo", idioma, k=agregados.K))
        if cad.get("arquivo") is not None:  # o cadastro na máquina de quem configura, para a verificação real
            _texto_ok(cad["arquivo"], "cadastro.arquivo", idioma, erros, abertos)
    masc = secoes.get("mascara")
    if masc is not None:
        termos = masc.get("termos_proibidos")
        if not isinstance(termos, list) or not all(isinstance(t, str) and t.strip() for t in termos):
            erros.append(textos.texto("configurar.erro.termos", idioma))
        elif termos:  # crítica da fase 5: os termos chegam ao job por um arquivo fora do git, no lugar que ele lê
            arquivo = masc.get("arquivo_no_job")
            if arquivo != EM_ABERTO and (not isinstance(arquivo, str) or not arquivo.strip()):
                erros.append(textos.texto("configurar.erro.arquivo_dos_termos", idioma,
                                          campo="mascara.arquivo_no_job"))
            else:
                _texto_ok(arquivo, "mascara.arquivo_no_job", idioma, erros, abertos)
        # crítica da fase 7: a lista local chega ao job por uma cópia no volume que ele lê (`--lista-local`); com a
        # coleta ligada, o caminho é cobrado. O conteúdo tem nomes e não passa pela conversa
        lista = masc.get("lista_no_job")
        if lista is None:
            if telemetria_ligada(config):
                erros.append(textos.texto("configurar.erro.lista_no_job", idioma, campo="mascara.lista_no_job"))
        else:
            _texto_ok(lista, "mascara.lista_no_job", idioma, erros, abertos)
    if not isinstance(config.get("textos_individuais"), bool):
        erros.append(textos.texto("configurar.erro.textos_individuais", idioma))
    job = secoes.get("job")
    if job is not None:
        if job.get("horario") not in HORARIOS:
            erros.append(textos.texto("configurar.erro.horario", idioma))
        _conferir_arquivos_do_job(config, job, idioma, erros, abertos)
    return erros, sorted(abertos)


def do_job_em_aberto(config) -> list[str]:
    """Os campos em aberto sem os quais o job não se implanta: o schema, o cofre, a chave do sal, o arquivo dos
    termos e, com a coleta ou o modo `api` ligados, o que eles pedem. Com um deles em aberto, o `para-job` não monta
    os parâmetros."""
    _, abertos = conferir_configuracao(config)
    return [c for c in abertos if c in CAMPOS_DO_JOB]


def _nome_do_schema(schema: str) -> tuple[str | None, str]:
    """(o nível de cima, o schema): a plataforma de dois níveis tem o nome `<nível de cima>.<schema>`."""
    cima, ponto, baixo = schema.partition(".")
    return (cima, baixo) if ponto else (None, schema)


def telemetria_do_job(config: dict, base=None) -> dict:
    """O conteúdo do arquivo da telemetria que o job lê (`--telemetria`): `{adaptador, parametros, mapeamento}`, com
    o mapeamento do genérico já dentro (o arquivo dele lido a partir de `base`, a pasta da configuração), para o
    admin gravar um arquivo só. Sem ler, `ValueError` (a mensagem só tem o tipo)."""
    tel = config["telemetria"]
    mapa = tel.get("mapeamento")
    if isinstance(mapa, str):
        caminho = Path(mapa)
        if not caminho.is_absolute() and base is not None:
            caminho = Path(base) / caminho
        try:
            mapa = json.loads(caminho.read_bytes().decode("utf-8"))
        except (OSError, ValueError) as e:
            raise ValueError(type(e).__name__) from None
    return {"adaptador": tel["adaptador"], "parametros": dict(tel.get("parametros") or {}), "mapeamento": mapa}


def para_job(config, base=None) -> dict:
    """De uma configuração que passou em `conferir_configuracao`, sem campo do job em aberto (`do_job_em_aberto`):
    - `config`: as chaves do `job._config` (o idioma, os textos individuais e os termos da descoberta);
    - `variaveis`: as da implantação, fixas nela (o schema, os nomes do cofre e das chaves do sal e do modelo, os
      caminhos dos arquivos no volume, os textos individuais, o idioma e o horário). Vazio deixa a peça fora;
    - `parametros`: os mesmos valores, como o ponto de entrada do job os recebe;
    - `arquivo_dos_termos`, `arquivo_da_telemetria` e `arquivo_do_modelo`: o caminho e o conteúdo que o admin grava
      no lugar que o job lê, fora do git; nulos quando a peça está fora. Nenhum leva segredo;
    - `arquivo_do_cadastro`: só o caminho no volume e o de onde copiar (o `cadastro.arquivo`); o conteúdo tem
      identidades e não passa pela conversa;
    - `arquivo_da_lista_local` (com a coleta ligada; crítica da fase 7): do mesmo jeito, só o caminho no volume
      (`mascara.lista_no_job`, a variável `lista_local`) e o de onde copiar (`mascara.lista_local`). No job, a lista
      vai à máscara (os nomes) e à conferência das sobras.
    `base` é a pasta da configuração (o caminho relativo do mapeamento parte dela)."""
    plat, masc, arqs = config["plataforma"], config["mascara"], config["job"]["arquivos"]
    termos = list(masc["termos_proibidos"])
    job = {"idioma": config.get("idioma", textos.PADRAO), "textos_individuais": config["textos_individuais"]}
    if termos:
        job["descoberta"] = {"termos_proibidos": termos}
    coleta, api = telemetria_ligada(config), modo_api(config)
    cima, schema = _nome_do_schema(plat["schema"])
    arquivo = masc["arquivo_no_job"] if termos else ""
    lista = masc.get("lista_no_job") if coleta else None
    variaveis = {**({"catalogo": cima} if cima else {}), "schema": schema, "segredo_escopo": plat["cofre"],
                 "segredo_sal": plat["chave_do_sal"], "termos_proibidos": arquivo,
                 "cadastro": arqs["cadastro"] or "", "telemetria": arqs["telemetria"] if coleta else "",
                 "lista_local": lista or "",
                 "modelo": arqs["modelo"] if api else "", "segredo_modelo": plat["chave_do_modelo"] if api else "",
                 "textos_individuais": "sim" if config["textos_individuais"] else "nao", "idioma": job["idioma"],
                 "horario": config["job"]["horario"]}
    parametros = []
    for nome in ("catalogo", "schema", "segredo_escopo", "segredo_sal", "termos_proibidos", "cadastro", "telemetria",
                 "lista_local", "modelo", "segredo_modelo", "textos_individuais", "idioma"):
        if nome in variaveis and (variaveis[nome] or nome == "termos_proibidos"):
            parametros += ["--" + nome.replace("_", "-"), variaveis[nome]]
    return {"config": job, "variaveis": variaveis, "parametros": parametros, "horario": config["job"]["horario"],
            "arquivo_dos_termos": {"caminho": arquivo, "conteudo": {"esquema": ESQUEMA_TERMOS, "termos": termos}}
            if termos else None,
            "arquivo_da_telemetria": {"caminho": arqs["telemetria"], "conteudo": telemetria_do_job(config, base)}
            if coleta else None,
            "arquivo_do_modelo": {"caminho": arqs["modelo"], "conteudo": dict(config["modelo"])} if api else None,
            "arquivo_do_cadastro": {"caminho": arqs["cadastro"], "copiar_de": config["cadastro"].get("arquivo")}
            if arqs["cadastro"] else None,
            "arquivo_da_lista_local": {"caminho": lista, "copiar_de": masc.get("lista_local")} if lista else None}


# ------------------------------------------------------------------------------------------------ a demonstração

def conversa_demo() -> list[dict]:
    """Uma conversa fictícia, no `conversa/2`, sem máscara: a pessoa pede um resumo, o assistente o entrega e ela pede
    uma conferência. O e-mail de demonstração está no texto para a máscara trocar."""
    cab = {"esquema": contrato.ESQUEMA_1, "tipo": "cabecalho",
           "chave": {"sessao_claude": SESSAO_DEMO, "superficie": "code", "nivel_fonte": "N2",
                     "janela": {"inicio": "2026-11-02T10:00:00Z", "fim": "2026-11-02T10:30:00Z"}},
           "subagentes": [], "faltou": [], "lacunas": [], "avisos": []}
    falas = [("mensagem_pessoa", "Monte o resumo semanal da planilha de pedidos e me mostre antes de mandar para "
                                 f"{IDENTIDADE_DEMO}."),
             ("mensagem_condutor", "Pronto: o resumo tem três linhas, com o total no fim. Quer que eu mande?"),
             ("mensagem_pessoa", "Antes de mandar, confira o total da segunda linha contra a planilha.")]
    eventos = []
    for n, (tipo, texto) in enumerate(falas, 1):
        ev = {"id": f"E{n:04d}", "tipo": tipo, "em": f"2026-11-02T10:{n:02d}:00Z", "texto": texto}
        if tipo == "mensagem_pessoa":
            ev["via"] = "chat"
        eventos.append(ev)
    return contrato.converter_1_2([cab] + eventos, {
        "bep": "nao", "degrau": None, "superficie": "code",
        "fonte": {"tipo": "sintetico", "adaptador": "sintetico", "versao_adaptador": "1"}})


class FonteDemo(interface.Fonte):
    """A fonte de demonstração: uma sessão fechada da pessoa de demonstração."""

    NOME = "demo"
    TIPO = "sintetico"
    FILTRA_POR_USUARIO = "sim"

    def listar_sessoes(self, janela, identidades):
        if IDENTIDADE_DEMO not in {i.lower() for i in identidades}:
            return []
        return [{"sessao": SESSAO_DEMO, "identidade": IDENTIDADE_DEMO, "superficie": "code",
                 "inicio": "2026-11-02T10:00:00Z", "fim": "2026-11-02T10:30:00Z"}]

    def buscar_conversa(self, sessao):
        return conversa_demo()


def julgamento_sintetico(pasta: Path, dossie: dict, idioma: str) -> dict:
    """O julgamento de demonstração de um dossiê: todo behavior `na` (`nao_julgavel`), citando a primeira fala da
    pessoa inteira. Passa no validador do juiz; não vale como medida."""
    eventos = jp.ler_eventos(pasta)
    ev = next(e for e in eventos if jp.fala_da_pessoa(e))
    trecho = jp.juiz.texto_visivel(ev)
    return {"esquema": jp.ESQUEMA_JULGAMENTO, "conversa": dossie["conversa"], "dimensao": dossie["dimensao"],
            "leitura": dossie["leitura"], "versao_catalogo": dossie["versao_catalogo"],
            "versao_juiz": dossie["versao_juiz"],
            "julgamentos": [{"comportamento": c["name"], "achado": textos.texto("verificar.achado_sintetico", idioma),
                             "ocorrencias": [{"responsavel": "pessoa", "veredito": "na", "ref": ev["id"],
                                              "motivo_na": "nao_julgavel",
                                              "citacoes": [{"ref": ev["id"], "trecho_literal": trecho}]}]}
                            for c in dossie["comportamentos"]]}


def _fechar(pasta: Path, idioma: str, saida: list[str]) -> bool:
    r = jp.consolidar(pasta, sem_segunda=SEM_SEGUNDA)
    if r["situacao"] != "consolidado":
        saida.append(textos.texto("verificar.fechar_falhou", idioma, situacao=r["situacao"]))
        return False
    return True


# ------------------------------------------------------------------------------------------------ a verificação

class _Parou(Exception):
    """A verificação parou: o código de saída e as linhas que faltam."""

    def __init__(self, codigo: int, *linhas: str):
        super().__init__(codigo)
        self.codigo, self.linhas = codigo, list(linhas)


def _janela(janela) -> tuple[str, str]:
    """(início, fim) da verificação real; sem janela, os últimos `DIAS_DA_JANELA` dias até agora, em UTC."""
    if janela:
        return janela
    fim = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    return (contrato.texto_utc(fim - dt.timedelta(days=DIAS_DA_JANELA)), contrato.texto_utc(fim))


def _pessoa_do_cadastro(config: dict, base, identidade, t) -> tuple[dict, int]:
    """(a linha do cadastro da pessoa da verificação, quantas pessoas estão no escopo): a da `identidade` dada, ou a
    primeira sem pedido de apagar. A identidade nunca vai a uma mensagem."""
    caminho = Path(config["cadastro"]["arquivo"])
    if not caminho.is_absolute() and base is not None:
        caminho = Path(base) / caminho
    try:
        pessoas = cadastro.conferir(cadastro.AdaptadorArquivo(str(caminho)).ler())
    except cadastro.CadastroRecusado as e:  # a mensagem diz só a posição da pessoa
        raise _Parou(1, t("verificar.real_cadastro_recusado", motivo=str(e)), t("verificar.falhou", passo=1))
    no_escopo = [p for p in pessoas if p["apagar"] is None]
    if identidade is None:
        if not no_escopo:
            raise _Parou(1, t("verificar.real_cadastro_vazio"), t("verificar.falhou", passo=1))
        return no_escopo[0], len(no_escopo)
    chave = identidade.strip().lower()
    for p in no_escopo:
        if chave in {x.strip().lower() for x in [p["identidade"], *p["outras"]]}:
            return p, len(no_escopo)
    raise _Parou(1, t("verificar.real_identidade_fora"), t("verificar.falhou", passo=1))


def _coleta_real(config: dict, base, identidade, janela, sal: bytes, saida: list[str], t, idioma: str) -> tuple:
    """Passo 1 com a fonte real: a fonte da chave `telemetria`, a sonda do texto sobre a pessoa e a coleta de uma
    conversa fechada dela. Devolve (as conversas, o resumo, a linha do cadastro, quantas pessoas no escopo)."""
    faltam = [c for c, falta in (("telemetria.adaptador", not telemetria_ligada(config)),
                                 ("cadastro.arquivo", config["cadastro"].get("arquivo") in (None, EM_ABERTO)),
                                 ("mascara.lista_local", (config.get("mascara") or {}).get("lista_local")
                                  in (None, EM_ABERTO)))
              if falta]
    if faltam:
        raise _Parou(2, t("verificar.real_falta", campos=", ".join(faltam)))
    # crítica da fase 7: a lista local vai à máscara (os nomes) e à conferência das sobras, como no job; sem ela, a
    # conversa real iria ao juiz só com a máscara por padrão
    caminho = Path(config["mascara"]["lista_local"])
    if not caminho.is_absolute() and base is not None:
        caminho = Path(base) / caminho
    try:
        lista = fontes_configuracao.ler_lista_local(caminho)
    except ValueError:
        raise _Parou(1, t("verificar.lista_local_recusada"), t("verificar.falhou", passo=2))
    try:
        monitor = fontes_configuracao.monitor(config["telemetria"], base, idioma)
    except fontes_configuracao.ConfiguracaoRecusada as e:
        raise _Parou(1, t("verificar.real_telemetria_recusada", motivo=str(e)), t("verificar.falhou", passo=1))
    except Exception as e:  # o mapeamento ou a pasta que não se leem: só o tipo, nunca um valor
        raise _Parou(1, t("verificar.real_telemetria_recusada", motivo=type(e).__name__),
                     t("verificar.falhou", passo=1))
    pessoa, no_escopo = _pessoa_do_cadastro(config, base, identidade, t)
    inicio, fim = _janela(janela)
    proibidos = _com_a_pessoa(lista, pessoa)
    try:
        # crítica da fase 7: a sonda usa as mesmas identidades e o mesmo início da observação da coleta
        r = sonda.sondar(monitor, [pessoa["identidade"], *pessoa["outras"]], inicio, fim, idioma,
                         desde=pessoa.get("desde"))
        if not r["ok"]:
            raise _Parou(1, t("verificar.sonda", mensagem=r["mensagem"]), t("verificar.falhou", passo=1))
        fonte = fonte_telemetria.Adaptador(monitor)
        conversas, resumo = interface.coletar(fonte, {"inicio": inicio, "fim": fim}, cadastro.Ligacao([pessoa]), sal,
                                              None, fim, lista["nomes"], proibidos)
    except _Parou:
        raise
    except Exception as e:  # o erro da fonte pode trazer um valor de evento: só o tipo
        raise _Parou(1, t("verificar.real_fonte_falhou", tipo=type(e).__name__), t("verificar.falhou", passo=1))
    saida.append(t("verificar.sonda", mensagem=r["mensagem"]))
    if not conversas and resumo["sobras_da_mascara"]:
        raise _Parou(1, t("verificar.mascara_sobras", n=resumo["sobras_da_mascara"]), t("verificar.falhou", passo=2))
    return conversas, resumo, pessoa, proibidos, no_escopo


def _com_a_pessoa(lista: dict, pessoa: dict) -> dict:
    """A lista local mais as identidades da pessoa da verificação (crítica da fase 7): o e-mail inteiro e a parte antes
    da arroba (`mascara.conferir` procura as duas), e as outras identidades dela, como usuário. Só em memória."""
    ids = [i for i in [pessoa["identidade"], *pessoa["outras"]] if isinstance(i, str) and i.strip()]
    return {**lista, "emails": lista["emails"] + [i for i in ids if "@" in i],
            "usuarios": lista["usuarios"] + [i for i in ids if "@" not in i]}


def _juiz_api(config, modelo, conversa: list[dict], pasta: Path, cid: str, idioma: str, t) -> list[str]:
    """Passo 3 pelo modelo da conta da empresa (o juiz sem sessão da fase 4), sobre a conversa mascarada."""
    if modelo is None:
        mod = (config or {}).get("modelo") if isinstance(config, dict) else None
        if not isinstance(mod, dict) or mod.get("modo") != "api" or mod.get("provedor") in (None, EM_ABERTO):
            raise _Parou(2, t("verificar.juiz_api_sem_modelo"))
        try:
            modelo = modelo_mod.ligar(mod)
        except ValueError as e:
            raise _Parou(1, t("verificar.juiz_api_config", motivo=str(e)), t("verificar.falhou", passo=3))
    cm = modelo_mod.conferir_config((config or {}).get("modelo") if isinstance(config, dict) else None)
    try:
        r = mj.julgar_conversa(conversa, pasta / cid, cid, modelo, cm["orcamento_tokens_juiz"], 1,
                               mj.sistema_do_juiz(idioma))
    except modelo_mod.ModeloSemCredencial:
        raise _Parou(1, t("verificar.juiz_api_sem_credencial", variavel=modelo.variavel),
                     t("verificar.falhou", passo=3))
    if r["situacao"] != "consolidado":
        raise _Parou(1, t("verificar.juiz_api_parou", situacao=r["situacao"], chamadas=r["chamadas"]),
                     t("verificar.falhou", passo=3))
    resultado = json.loads((pasta / cid / jp.ARQ_RESULTADO).read_bytes().decode("utf-8"))
    return [t("verificar.juiz_api", chamadas=r["chamadas"], tokens=r["tokens"],
              ocorrencias=len(resultado["ocorrencias"]))]


def verificar(config: dict | None = None, juiz: str = "sintetico", pasta: Path | None = None, *, real: bool = False,
              base=None, identidade: str | None = None, janela: tuple[str, str] | None = None,
              modelo=None) -> tuple[int, list[str]]:
    """(código de saída, linhas). As sessões, a sonda do texto, a máscara e o juiz, de ponta a ponta.

    - `real`: a fonte da chave `telemetria` e uma pessoa do `cadastro.arquivo` (a `identidade`, ou a primeira sem
      pedido de apagar), na `janela` (início, fim; sem ela, os últimos 30 dias). `base` é a pasta da configuração. O
      sal é novo a cada verificação e nunca sai daqui: o pseudônimo da verificação não casa com o das tabelas;
    - `juiz`: `sintetico` (o de demonstração), `sessao` (para no dossiê; exige a `pasta`, que a sessão lê) ou `api`
      (o modelo da chave `modelo`; nos testes, o `modelo` dado, com o transporte dublê).
    Sem a `pasta`, nada fica: a pasta de trabalho temporária sai no fim. Com ela, a pasta fica, e, na real, a saída diz
    que a conversa mascarada está lá e que quem opera a apaga ao terminar."""
    if juiz not in JUIZES:
        raise ValueError(f"juiz: um de {', '.join(JUIZES)}")
    idioma = idioma_de(config or {})
    t = lambda chave, **v: textos.texto(chave, idioma, **v)  # noqa: E731
    saida = [t("verificar.titulo", modo=t("verificar.modo_real" if real else "verificar.modo_sintetico"))]
    try:
        if juiz == "sessao" and pasta is None:  # crítica da fase 7: a pasta temporária sairia antes de a sessão ler
            raise _Parou(2, t("verificar.sessao_sem_pasta"))
        if real:
            if not isinstance(config, dict):
                raise _Parou(2, t("verificar.real_falta", campos="--config"))
            sal = os.urandom(32)
            conversas, resumo, pessoa, proibidos, n_pessoas = _coleta_real(config, base, identidade, janela, sal,
                                                                           saida, t, idioma)
        else:
            pessoas = cadastro.AdaptadorUmaPessoa(IDENTIDADE_DEMO).ler()
            sal = SAL_DEMO
            conversas, resumo = interface.coletar(FonteDemo(), None, cadastro.Ligacao(pessoas), sal, None,
                                                  FECHADAS_ATE)
            proibidos, n_pessoas = {"emails": [IDENTIDADE_DEMO]}, len(pessoas)
        if not conversas:
            raise _Parou(1, t("verificar.sem_sessao"), t("verificar.falhou", passo=1))
        saida.append(t("verificar.sessoes", listadas=resumo["listadas"], coletadas=resumo["coletadas"]))
        c = conversas[0]
        linhas = c["linhas"]
        faltam = [t(lado) for lado, ok in (("verificar.lado_pessoa", any(jp.fala_da_pessoa(e) for e in linhas[1:])),
                                           ("verificar.lado_ia", any(jp.fala_do_assistente(e) for e in linhas[1:])))
                  if not ok]
        if faltam:
            raise _Parou(1, t("verificar.sonda_falta", lado=" e ".join(faltam)), t("verificar.falhou", passo=1))
        if not real:
            saida.append(t("verificar.sonda_ok"))
        trocas = sum((linhas[0].get("mascara") or {}).get("contagem", {}).values())
        # a demonstração tem o e-mail no texto: sem troca, a máscara não rodou. Na real, basta nada da lista local nem
        # da pessoa sobrar: o e-mail inteiro, a parte antes da arroba e as outras identidades (crítica da fase 7)
        if mascara.conferir(linhas, proibidos) or (not real and not trocas):
            raise _Parou(1, t("verificar.mascara_falhou"), t("verificar.falhou", passo=2))
        saida.append(t("verificar.mascara_ok", trocas=trocas))
        conversa = mj.para_conversa_2(linhas, c["pessoa_id"])
        if conversa is None:
            raise _Parou(1, t("verificar.conversa_fora"), t("verificar.falhou", passo=3))
        temporaria = pasta is None
        pasta = Path(tempfile.mkdtemp(prefix="verificacao-")) if temporaria else Path(pasta)
        if real and not temporaria:  # crítica da fase 7: a conversa real mascarada fica no disco; diz onde e o que fazer
            saida.append(t("verificar.pasta_fica", pasta=str(pasta)))
        try:
            if juiz == "api":
                saida += _juiz_api(config, modelo, conversa, pasta, c["conversa_id"], idioma, t)
            else:
                dossies = jp.preparar(conversa, pasta, 1, c["conversa_id"])
                if not dossies:
                    raise _Parou(1, t("verificar.juiz_sem_gatilho"), t("verificar.falhou", passo=3))
                if juiz == "sessao":
                    return 0, saida + [t("verificar.juiz_sessao", dossies=len(dossies)),
                                       t("verificar.pasta_de_trabalho", pasta=str(pasta))]
                for arq in dossies:
                    dossie = json.loads(arq.read_bytes().decode("utf-8"))
                    destino = pasta / dossie["saida"]
                    destino.parent.mkdir(parents=True, exist_ok=True)
                    destino.write_bytes(json.dumps(julgamento_sintetico(pasta, dossie, idioma), ensure_ascii=False,
                                                   indent=1).encode("utf-8"))
                if not _fechar(pasta, idioma, saida):
                    raise _Parou(1, t("verificar.falhou", passo=3))
                resultado = json.loads((pasta / jp.ARQ_RESULTADO).read_bytes().decode("utf-8"))
                saida.append(t("verificar.juiz_sintetico", dossies=len(dossies),
                               ocorrencias=len(resultado["ocorrencias"])))
        finally:
            if temporaria:
                shutil.rmtree(pasta, ignore_errors=True)
    except _Parou as p:
        return p.codigo, saida + p.linhas
    saida += [t("verificar.grupo_minimo", pessoas=n_pessoas, k=agregados.K), t("verificar.ok")]
    return 0, saida


def fechar(pasta: Path, config: dict | None = None) -> tuple[int, list[str]]:
    """O fim do modo `sessao`: consolida o que a sessão escreveu na pasta de trabalho."""
    idioma = idioma_de(config or {})
    saida: list[str] = []
    if not _fechar(Path(pasta), idioma, saida):
        return 1, saida + [textos.texto("verificar.falhou", idioma, passo=3)]
    resultado = json.loads((Path(pasta) / jp.ARQ_RESULTADO).read_bytes().decode("utf-8"))
    ctx = json.loads((Path(pasta) / jp.ARQ_CONTEXTO).read_bytes().decode("utf-8"))
    return 0, [textos.texto("verificar.juiz_sintetico", idioma, dossies=len(ctx["dossies"]),
                            ocorrencias=len(resultado["ocorrencias"])), textos.texto("verificar.ok", idioma)]


# ------------------------------------------------------------------------------------------------ a linha de comando

def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # a saída é lida pela sessão: UTF-8 em qualquer terminal
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="A configuração e a verificação do módulo de pessoas.")
    sub = p.add_subparsers(dest="comando", required=True)
    c = sub.add_parser("conferir")
    c.add_argument("--config", required=True)
    j = sub.add_parser("para-job")
    j.add_argument("--config", required=True)
    v = sub.add_parser("verificar")
    v.add_argument("--config")
    v.add_argument("--juiz", choices=JUIZES, default="sintetico")
    v.add_argument("--pasta")
    v.add_argument("--real", action="store_true")
    v.add_argument("--identidade")
    v.add_argument("--inicio")
    v.add_argument("--fim")
    f = sub.add_parser("fechar")
    f.add_argument("--pasta", required=True)
    f.add_argument("--config")
    a = p.parse_args(argv)
    config = ler(a.config) if getattr(a, "config", None) else None
    base = Path(a.config).resolve().parent if getattr(a, "config", None) else None
    idioma = idioma_de(config or {})
    if a.comando in ("conferir", "para-job"):
        erros, abertos = conferir_configuracao(config)
        if erros:
            print(textos.texto("configurar.config_erros", idioma, n=len(erros)))
            for e in erros:
                print(f"- {e}")
            return 1
        if a.comando == "para-job":  # crítica da fase 5: com campo em aberto, sai com 2
            faltam = do_job_em_aberto(config)
            if faltam:
                print(textos.texto("configurar.para_job_falta", idioma, campos=", ".join(faltam)))
                return 2
            try:
                saida = para_job(config, base)
            except ValueError as e:  # o mapeamento que não se lê: só o tipo
                print(textos.texto("configurar.para_job_mapeamento", idioma, tipo=str(e)))
                return 1
            # crítica da fase 7: a última guarda antes de imprimir, sobre o que vai aos arquivos do volume (o mapeamento
            # lido do arquivo não passou pelo `conferir`)
            achados: list[str] = []
            for nome in ("arquivo_da_telemetria", "arquivo_do_modelo"):
                if saida[nome] is not None:
                    _segredos_em(saida[nome]["conteudo"], nome, idioma, achados, nomes=False)
            if achados:
                print(textos.texto("configurar.para_job_segredo", idioma, campo=achados[0].split(":", 1)[0]))
                return 1
            print(textos.texto("configurar.para_job", idioma))
            print(json.dumps(saida, ensure_ascii=False, indent=1))
            if abertos:
                print(textos.texto("configurar.em_aberto", idioma, campos=", ".join(abertos)))
            return 2 if abertos else 0
        print(textos.texto("configurar.config_ok", idioma))
        print(textos.texto("configurar.em_aberto", idioma, campos=", ".join(abertos)) if abertos
              else textos.texto("configurar.nada_em_aberto", idioma))
        return 2 if abertos else 0
    if a.comando == "verificar":
        janela = (a.inicio, a.fim) if a.inicio and a.fim else None
        codigo, linhas = verificar(config, a.juiz, Path(a.pasta) if a.pasta else None, real=a.real, base=base,
                                   identidade=a.identidade, janela=janela)
    else:
        codigo, linhas = fechar(Path(a.pasta), config)
    for linha in linhas:
        print(linha)
    return codigo


if __name__ == "__main__":
    sys.exit(main())

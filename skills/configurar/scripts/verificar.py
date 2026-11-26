"""Configuration and verification of the people module (skill `configurar`, phase 5; tied to phases 3 and 4 at the merge).

Four commands, none with secrets in the output:
- `conferir --config <arquivo>`: checks the configuration file (`configuracao-pessoas/1`; the example is in
  `assets/configuracao.exemplo.json`, and the real one stays outside git, in `instalacao/local/`). Says what is wrong and
  what is still open (`A_CONFIRMAR`). A value that looks like a secret is refused: the secret goes to the vault, saved
  by the admin in a separate terminal, and the configuration keeps only the key's name. The `telemetria` section is the
  one the job reads (`{adaptador, parametros, mapeamento}`, `fontes/configuracao.py`), and `modelo` is the one for
  `modelo.conferir_config`;
- `para-job --config <arquivo>`: the job's configuration (`job._config`), the deployment's variables and parameters and
  the content of the files the admin saves to the volume the job reads (the forbidden terms, the telemetry and the
  model; the registry of people, which has identities, the admin copies from its own place, without going through the
  conversation). With a job field open, it builds nothing and exits with 2; with another field open, it builds and
  exits with 2;
- `verificar [--config <arquivo>] [--juiz sintetico|sessao|api] [--pasta <dir>] [--real [--identidade <id>]
  [--inicio <iso> --fim <iso>]]`: the end of the configuration. Lists a person's sessions, runs the text probe,
  masks a conversation and judges it. Without `--real`, the source, the person (`@exemplo.invalid`) and the
  conversation are demo ones. With `--real`, the source is the one from the `telemetria` key and the person is one from
  the registry (`cadastro.arquivo`, outside git): the identity never shows on screen. The judge is the demo one
  (`sintetico`), the operator's session (`sessao`: stops after the dossier, and `fechar --pasta <dir>` consolidates) or
  the model through the company account (`api`: the `modelo` key, with the credential in the environment variable it
  names);
- `fechar --pasta <dir>`: the end of the `sessao` mode.

All output comes from `plataforma/pessoas/textos/<idioma>.json`, by the configuration's `idioma` key. Exits with 0 when
it passes, 1 when there is an error and 2 when something that is still `A_CONFIRMAR` is missing.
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
# the text fields of each section; `A_CONFIRMAR` is accepted and goes to the list of what is open. `telemetria` and
# `modelo` have the format of the pieces the job reads and are checked by them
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
# the fields without which the job cannot be deployed (`para-job` does not build the parameters with one of them open).
# Those of the registry, the telemetry and the model are only required when collection or the `api` mode is on
CAMPOS_DO_JOB = ("plataforma.schema", "plataforma.cofre", "plataforma.chave_do_sal", "mascara.arquivo_no_job",
                 "mascara.lista_no_job", "plataforma.chave_do_modelo", "modelo.provedor", "telemetria.mapeamento",
                 *(f"job.arquivos.{a}" for a in ARQUIVOS_DO_JOB))
# the forbidden-terms file the job reads (`--termos-proibidos`); the same schema as the job's entry point
ESQUEMA_TERMOS = "termos-proibidos/1"

# the demo: none of this is anyone's data
IDENTIDADE_DEMO = "pessoa-demo@exemplo.invalid"
SESSAO_DEMO = "sessao-demo-1"
SAL_DEMO = b"sal-de-demonstracao-da-verificacao"
FECHADAS_ATE = "2026-11-03T00:00:00Z"
SEM_SEGUNDA = "verificacao"
# the real verification's window without `--inicio`/`--fim`: the last days up to now
DIAS_DA_JANELA = 30


# ------------------------------------------------------------------------------------------------ the configuration

def ler(caminho) -> dict:
    return json.loads(Path(caminho).read_bytes().decode("utf-8"))


def idioma_de(config) -> str:
    v = config.get("idioma", textos.PADRAO) if isinstance(config, dict) else textos.PADRAO
    return v if v in textos.IDIOMAS else textos.PADRAO


# phase 7 critique: the token formats the mask does not mark as a credential (the fine-grained token of the source
# repository, `<prefixo>_pat_…`; the data platform's one in uppercase, `DAPI…`) and the long hexadecimal key (40 or more)
SEGREDO_CRU = re.compile(r"(?i)(?<![A-Za-z0-9])(?:[a-z]+_pat_|dapi)[A-Za-z0-9_-]{16,}"
                         r"|(?<![0-9A-Fa-f])[0-9A-Fa-f]{40,}(?![0-9A-Fa-f])")
# a key name that signals a secret, inside a nested value (`modelo.cabecalhos.x-api-key`); `var_*` and
# `variavel_*` are environment variable names, and pass
NOME_DE_SEGREDO = re.compile(r"(?i)token|senha|segredo|secret|password|passwd|pwd|chave|key|credencia|credential|"
                             r"auth|cookie|bearer")


def _parece_segredo(valor: str) -> bool:
    """A value the mask replaces with `[credencial]` (a key, a token, a password) or that has the format of a raw
    token (`SEGREDO_CRU`): the secret never stays here."""
    return "[credencial]" in mascara.Mascara().texto(valor) or bool(SEGREDO_CRU.search(valor))


def _texto_ok(valor, campo: str, idioma: str, erros: list, abertos: list) -> None:
    if valor == EM_ABERTO:
        abertos.append(campo)
    elif not isinstance(valor, str) or not valor.strip():
        erros.append(textos.texto("configurar.erro.texto", idioma, campo=campo))
    elif _parece_segredo(valor):
        erros.append(textos.texto("configurar.erro.segredo", idioma, campo=campo))


def telemetria_ligada(config) -> bool:
    """Collection through telemetry is chosen: the adapter is stated (and not open)."""
    tel = config.get("telemetria") if isinstance(config, dict) else None
    return isinstance(tel, dict) and tel.get("adaptador") not in (None, EM_ABERTO)


def modo_api(config) -> bool:
    mod = config.get("modelo") if isinstance(config, dict) else None
    return isinstance(mod, dict) and mod.get("modo") == "api"


def _segredos_em(valor, campo: str, idioma: str, erros: list, nomes: bool = True, aninhado: bool = False) -> None:
    """Checks the whole value, at any level (phase 7 critique: before, only the first-level texts): text that looks
    like a secret, a key that looks like a secret (reported as `<chave>`, without the value) and, with `nomes`, below
    the first level, a key with a secret's name and a text as its value (`cabecalhos.x-api-key`). The first level has
    the name check of its own piece."""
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
    """The `telemetria` section in the format the job reads (`fontes/configuracao.conferir`); the generic adapter's
    mapping by `mapeamento-telemetria/1` when it comes whole, or the path of its file (relative to the configuration)."""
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
        # the mapping goes whole into the telemetry file: the values are checked (its names are field names)
        _segredos_em(mapa, "telemetria.mapeamento", idioma, erros, nomes=False)
        from monitoramento.adaptadores import generico
        try:
            generico.conferir_mapeamento(mapa)
        except generico.MapeamentoRecusado as e:  # the message names the key, never a value
            erros.append(textos.texto("configurar.erro.mapeamento", idioma, motivo=str(e)))
        else:
            # merge finding: without the surface, the conversation is not in the judge's format and silently drops out of the load
            if not mapa.get("superficie"):
                erros.append(textos.texto("configurar.erro.mapeamento", idioma,
                                          motivo=textos.texto("configurar.erro.mapeamento_sem_superficie", idioma)))
    elif not isinstance(mapa, str) or not mapa.strip():
        erros.append(textos.texto("configurar.erro.mapeamento", idioma,
                                  motivo=textos.texto("configurar.erro.mapeamento_objeto_ou_arquivo", idioma)))


def _conferir_modelo(mod: dict, idioma: str, erros: list, abertos: list) -> None:
    """The `modelo` section via `modelo.conferir_config` and, in `api` mode, via the provider's adapter (built without
    calling anything)."""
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
    except ValueError as e:  # the texts of the model and of the adapters never carry a value
        erros.append(textos.texto("configurar.erro.modelo", idioma, motivo=str(e)))


def _conferir_arquivos_do_job(config: dict, job: dict, idioma: str, erros: list, abertos: list) -> None:
    """The paths, in the place the job reads and outside git, of the files the admin saves: the registry and the
    telemetry with collection on, the model in `api` mode. Null when not used."""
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
    """(errors, open). The errors already come in the configuration's language; the open fields are the names, in order."""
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
        if modo_api(config) and "plataforma" in secoes:  # the model's credential comes from the vault, by the key's name
            _texto_ok(secoes["plataforma"].get("chave_do_modelo"), "plataforma.chave_do_modelo", idioma, erros,
                      abertos)
    cad = secoes.get("cadastro")
    if cad is not None:
        # phase 5 critique: the job suppresses only below `agregados.K`; a larger minimum would be a promise it does not
        # keep. Until the job reads the value (phase 8), only K passes
        k = cad.get("grupo_minimo")
        if isinstance(k, bool) or not isinstance(k, int) or k != agregados.K:
            erros.append(textos.texto("configurar.erro.grupo_minimo", idioma, k=agregados.K))
        if cad.get("arquivo") is not None:  # the registry on the configurer's machine, for the real verification
            _texto_ok(cad["arquivo"], "cadastro.arquivo", idioma, erros, abertos)
    masc = secoes.get("mascara")
    if masc is not None:
        termos = masc.get("termos_proibidos")
        if not isinstance(termos, list) or not all(isinstance(t, str) and t.strip() for t in termos):
            erros.append(textos.texto("configurar.erro.termos", idioma))
        elif termos:  # phase 5 critique: the terms reach the job through a file outside git, in the place it reads
            arquivo = masc.get("arquivo_no_job")
            if arquivo != EM_ABERTO and (not isinstance(arquivo, str) or not arquivo.strip()):
                erros.append(textos.texto("configurar.erro.arquivo_dos_termos", idioma,
                                          campo="mascara.arquivo_no_job"))
            else:
                _texto_ok(arquivo, "mascara.arquivo_no_job", idioma, erros, abertos)
        # phase 7 critique: the local list reaches the job through a copy in the volume it reads (`--lista-local`); with
        # collection on, the path is required. The content has names and does not go through the conversation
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
    """The open fields without which the job cannot be deployed: the schema, the vault, the salt key, the terms file
    and, with collection or `api` mode on, what they require. With one of them open, `para-job` does not build the
    parameters."""
    _, abertos = conferir_configuracao(config)
    return [c for c in abertos if c in CAMPOS_DO_JOB]


def _nome_do_schema(schema: str) -> tuple[str | None, str]:
    """(the top level, the schema): the two-level platform has the name `<nível de cima>.<schema>`."""
    cima, ponto, baixo = schema.partition(".")
    return (cima, baixo) if ponto else (None, schema)


def telemetria_do_job(config: dict, base=None) -> dict:
    """The content of the telemetry file the job reads (`--telemetria`): `{adaptador, parametros, mapeamento}`, with
    the generic adapter's mapping already inside (its file read from `base`, the configuration folder), so the admin
    saves a single file. If it cannot be read, `ValueError` (the message only has the type)."""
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
    """From a configuration that passed `conferir_configuracao`, with no job field open (`do_job_em_aberto`):
    - `config`: the keys of `job._config` (the language, the individual texts and the discovery terms);
    - `variaveis`: the deployment's ones, fixed in it (the schema, the names of the vault and of the salt and model
      keys, the paths of the files in the volume, the individual texts, the language and the schedule). Empty leaves
      the piece out;
    - `parametros`: the same values, as the job's entry point receives them;
    - `arquivo_dos_termos`, `arquivo_da_telemetria` and `arquivo_do_modelo`: the path and the content the admin saves
      in the place the job reads, outside git; null when the piece is out. None carries a secret;
    - `arquivo_do_cadastro`: only the path in the volume and where to copy from (`cadastro.arquivo`); the content has
      identities and does not go through the conversation;
    - `arquivo_da_lista_local` (with collection on; phase 7 critique): likewise, only the path in the volume
      (`mascara.lista_no_job`, the `lista_local` variable) and where to copy from (`mascara.lista_local`). In the job,
      the list goes to the mask (the names) and to the leftover check.
    `base` is the configuration folder (the mapping's relative path starts from it)."""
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


# ------------------------------------------------------------------------------------------------ the demo

def conversa_demo() -> list[dict]:
    """A fictitious conversation, in `conversa/2`, unmasked: the person asks for a summary, the assistant delivers it
    and she asks for a check. The demo e-mail is in the text for the mask to replace."""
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
    """The demo source: a closed session of the demo person."""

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
    """The demo judgment of a dossier: every behavior `na` (`nao_julgavel`), quoting the person's first speech in
    full. Passes the judge's validator; does not count as a measurement."""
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


# ------------------------------------------------------------------------------------------------ the verification

class _Parou(Exception):
    """The verification stopped: the exit status and the remaining lines."""

    def __init__(self, codigo: int, *linhas: str):
        super().__init__(codigo)
        self.codigo, self.linhas = codigo, list(linhas)


def _janela(janela) -> tuple[str, str]:
    """(start, end) of the real verification; without a window, the last `DIAS_DA_JANELA` days up to now, in UTC."""
    if janela:
        return janela
    fim = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    return (contrato.texto_utc(fim - dt.timedelta(days=DIAS_DA_JANELA)), contrato.texto_utc(fim))


def _pessoa_do_cadastro(config: dict, base, identidade, t) -> tuple[dict, int]:
    """(the registry row of the verification's person, how many people are in scope): the one for the given
    `identidade`, or the first without a deletion request. The identity never goes into a message."""
    caminho = Path(config["cadastro"]["arquivo"])
    if not caminho.is_absolute() and base is not None:
        caminho = Path(base) / caminho
    try:
        pessoas = cadastro.conferir(cadastro.AdaptadorArquivo(str(caminho)).ler())
    except cadastro.CadastroRecusado as e:  # the message says only the person's position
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
    """Step 1 with the real source: the source from the `telemetria` key, the text probe on the person and the
    collection of one of her closed conversations. Returns (the conversations, the summary, the registry row, how many
    people in scope)."""
    faltam = [c for c, falta in (("telemetria.adaptador", not telemetria_ligada(config)),
                                 ("cadastro.arquivo", config["cadastro"].get("arquivo") in (None, EM_ABERTO)),
                                 ("mascara.lista_local", (config.get("mascara") or {}).get("lista_local")
                                  in (None, EM_ABERTO)))
              if falta]
    if faltam:
        raise _Parou(2, t("verificar.real_falta", campos=", ".join(faltam)))
    # phase 7 critique: the local list goes to the mask (the names) and to the leftover check, as in the job; without
    # it, the real conversation would go to the judge with only the default mask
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
    except Exception as e:  # a mapping or folder that cannot be read: only the type, never a value
        raise _Parou(1, t("verificar.real_telemetria_recusada", motivo=type(e).__name__),
                     t("verificar.falhou", passo=1))
    pessoa, no_escopo = _pessoa_do_cadastro(config, base, identidade, t)
    inicio, fim = _janela(janela)
    proibidos = _com_a_pessoa(lista, pessoa)
    try:
        # phase 7 critique: the probe uses the same identities and the same observation start as the collection
        r = sonda.sondar(monitor, [pessoa["identidade"], *pessoa["outras"]], inicio, fim, idioma,
                         desde=pessoa.get("desde"))
        if not r["ok"]:
            raise _Parou(1, t("verificar.sonda", mensagem=r["mensagem"]), t("verificar.falhou", passo=1))
        fonte = fonte_telemetria.Adaptador(monitor)
        conversas, resumo = interface.coletar(fonte, {"inicio": inicio, "fim": fim}, cadastro.Ligacao([pessoa]), sal,
                                              None, fim, lista["nomes"], proibidos)
    except _Parou:
        raise
    except Exception as e:  # the source's error may carry an event value: only the type
        raise _Parou(1, t("verificar.real_fonte_falhou", tipo=type(e).__name__), t("verificar.falhou", passo=1))
    saida.append(t("verificar.sonda", mensagem=r["mensagem"]))
    if not conversas and resumo["sobras_da_mascara"]:
        raise _Parou(1, t("verificar.mascara_sobras", n=resumo["sobras_da_mascara"]), t("verificar.falhou", passo=2))
    return conversas, resumo, pessoa, proibidos, no_escopo


def _com_a_pessoa(lista: dict, pessoa: dict) -> dict:
    """The local list plus the identities of the verification's person (phase 7 critique): the whole e-mail and the
    part before the at sign (`mascara.conferir` looks for both), and her other identities, as a user. In memory only."""
    ids = [i for i in [pessoa["identidade"], *pessoa["outras"]] if isinstance(i, str) and i.strip()]
    return {**lista, "emails": lista["emails"] + [i for i in ids if "@" in i],
            "usuarios": lista["usuarios"] + [i for i in ids if "@" not in i]}


def _juiz_api(config, modelo, conversa: list[dict], pasta: Path, cid: str, idioma: str, t) -> list[str]:
    """Step 3 through the company account's model (the sessionless judge of phase 4), on the masked conversation."""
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
    """(exit status, lines). The sessions, the text probe, the mask and the judge, end to end.

    - `real`: the source from the `telemetria` key and a person from `cadastro.arquivo` (the `identidade`, or the first
      without a deletion request), in the `janela` (start, end; without it, the last 30 days). `base` is the
      configuration folder. The salt is new on each verification and never leaves here: the verification's pseudonym
      does not match the tables' one;
    - `juiz`: `sintetico` (the demo one), `sessao` (stops at the dossier; requires `pasta`, which the session reads) or
      `api` (the model from the `modelo` key; in the tests, the given `modelo`, with the stub transport).
    Without `pasta`, nothing remains: the temporary working folder is removed at the end. With it, the folder remains,
    and, in the real run, the output says the masked conversation is there and that the operator deletes it when done."""
    if juiz not in JUIZES:
        raise ValueError(f"juiz: um de {', '.join(JUIZES)}")
    idioma = idioma_de(config or {})
    t = lambda chave, **v: textos.texto(chave, idioma, **v)  # noqa: E731
    saida = [t("verificar.titulo", modo=t("verificar.modo_real" if real else "verificar.modo_sintetico"))]
    try:
        if juiz == "sessao" and pasta is None:  # phase 7 critique: the temporary folder would be removed before the session reads it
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
        # the demo has the e-mail in the text: with no replacement, the mask did not run. In the real run, it suffices that
        # nothing from the local list or the person remains: the whole e-mail, the part before the at sign and the other
        # identities (phase 7 critique)
        if mascara.conferir(linhas, proibidos) or (not real and not trocas):
            raise _Parou(1, t("verificar.mascara_falhou"), t("verificar.falhou", passo=2))
        saida.append(t("verificar.mascara_ok", trocas=trocas))
        conversa = mj.para_conversa_2(linhas, c["pessoa_id"])
        if conversa is None:
            raise _Parou(1, t("verificar.conversa_fora"), t("verificar.falhou", passo=3))
        temporaria = pasta is None
        pasta = Path(tempfile.mkdtemp(prefix="verificacao-")) if temporaria else Path(pasta)
        if real and not temporaria:  # phase 7 critique: the masked real conversation stays on disk; says where and what to do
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
    """The end of `sessao` mode: consolidates what the session wrote in the working folder."""
    idioma = idioma_de(config or {})
    saida: list[str] = []
    if not _fechar(Path(pasta), idioma, saida):
        return 1, saida + [textos.texto("verificar.falhou", idioma, passo=3)]
    resultado = json.loads((Path(pasta) / jp.ARQ_RESULTADO).read_bytes().decode("utf-8"))
    ctx = json.loads((Path(pasta) / jp.ARQ_CONTEXTO).read_bytes().decode("utf-8"))
    return 0, [textos.texto("verificar.juiz_sintetico", idioma, dossies=len(ctx["dossies"]),
                            ocorrencias=len(resultado["ocorrencias"])), textos.texto("verificar.ok", idioma)]


# ------------------------------------------------------------------------------------------------ the command line

def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # the output is read by the session: UTF-8 in any terminal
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
        if a.comando == "para-job":  # phase 5 critique: with an open field, exits with 2
            faltam = do_job_em_aberto(config)
            if faltam:
                print(textos.texto("configurar.para_job_falta", idioma, campos=", ".join(faltam)))
                return 2
            try:
                saida = para_job(config, base)
            except ValueError as e:  # a mapping that cannot be read: only the type
                print(textos.texto("configurar.para_job_mapeamento", idioma, tipo=str(e)))
                return 1
            # phase 7 critique: the last guard before printing, over what goes into the volume files (the mapping
            # read from the file did not go through `conferir`)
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

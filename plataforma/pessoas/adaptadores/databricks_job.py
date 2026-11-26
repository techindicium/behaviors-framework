"""The entry point of the people tables job on Databricks (example from the Indicium Installation; definition in
`instalacao/capacitacao-carga/databricks.yml`). Runs `job.rodar` with the Databricks destination and the job's Spark
session.

- **No secret, outside the practice:** the credential is the job's own.
- **D115, the practice:** with `--pratica-repo`, the job reads the practice branch (`--pratica-branch`) of the registry
  repository through `origem_github.py`. From the vault (`--segredo-escopo`), two keys only the admin writes: the read
  token (`--segredo-token`), which stays in the environment only during the load and is removed in a `finally`, and
  the pseudonym salt (`--segredo-sal`), passed directly to `job.rodar`. With no registry here, the project owner comes
  in only through the closed list (`--pratica-contas`, a JSON account → identity in a volume, with the product owner's
  OK). The module has no acceptance (2026-11-25): consent on the plugin side belongs to the plugin. If any is missing,
  the practice does not turn on and the job fails before reading.
- **Free text off:** `--texto-livre` only accepts `nao` (the bundle fixes it); the adapter refuses any other value.
- **`--em`:** the date for computing the observed level; without it, today in UTC.
- **Phase 5:** `--textos-individuais`, `--idioma` and `--termos-proibidos` (a `termos-proibidos/1` in a volume, outside
  git, that goes to the discovery; the `para-job` of the `configurar` skill assembles it). In the phase 7 review,
  `--lista-local` (the copy of the Installation local list in a volume, which the admin copies without going through
  the conversation): the names go to the collection mask and the whole list to the leftover check; outside the
  format, the job fails before reading.
- **3b:** `--restrito` (the restricted storage volume; empty leaves retention and conversations out),
  `--retencao-historico-horas` (the Installation history retention; the larger of it and the table's applies),
  `--teto-por-pessoa`, `--orcamento-conversas` and `--rejulgar`.
- **Phase 3, the collection:** `--cadastro` (the JSON of the people list in a volume, `cadastro.AdaptadorArquivo`) and
  `--telemetria` (the JSON of the telemetry configuration in a volume: the adapter, the parameters and, for the generic
  one, the mapping; `fontes/configuracao.py`). With both, the job lists the sessions of those in the registry and
  fetches only those; telemetry without the registry does not turn on. The salt comes from the vault
  (`--segredo-escopo` and `--segredo-sal`) whenever there is someone to pseudonymize (the registry or the practice).
  `--manual` remains outside here.
- **3b-custo:** `--precos` (the copy of `base/precos.json` in a volume; empty leaves the cost empty), `--folga-dias` and
  `--limiar-divergencia`.
- **Phase 4, the model (turned on at the junction of phases 3 to 6):** `--modelo` (the JSON of the configuration's
  `modelo` key in a volume: `modo`, `provedor`, `variavel_credencial`...; `modelo.conferir_config`) and
  `--segredo-modelo` (the key, in the `--segredo-escopo` vault, of the model credential). In `api` mode, the
  credential comes from the vault and stays in the environment variable the configuration names only during the load
  (removed in a `finally`, like the practice token); the judge and the discovery run in the load, and the usage goes
  to the cost. Empty, or in `sessao` mode, nothing changes: the run writes `sem_uso`.
- **Output:** the `job.rodar` summary, in JSON, with counts only. On failure, `CARGA: falhou (<fase>: <tipo>)` and
  exit status 2: the job shows as failed. From `ErroDoDestino` comes the message, which is ours (the operation label,
  the type and the platform error codes); from any other exception, only the type, never the text.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path


def _este_arquivo() -> Path:
    """The path of this file. The job's Python task runs the file through `exec`, without `__file__`; there the path
    comes in `sys.argv[0]`."""
    try:
        return Path(__file__).resolve()
    except NameError:
        pass
    candidato = Path(sys.argv[0]).resolve() if sys.argv and sys.argv[0] else None
    if candidato is None or candidato.name != "databricks_job.py" or not candidato.is_file():
        raise SystemExit("CARGA: falhou (achar o caminho: sem __file__ e sem o databricks_job.py em sys.argv[0])")
    return candidato


AQUI = _este_arquivo()
sys.path.insert(0, str(AQUI.parents[1]))  # plataforma/pessoas/

import cadastro as cadastro_mod  # noqa: E402
import custo_rodada  # noqa: E402
import job  # noqa: E402
import modelo as modelo_mod  # noqa: E402
import tabelas_pessoas  # noqa: E402
from adaptadores import databricks  # noqa: E402
from adaptadores import origem_github  # noqa: E402
from fontes import configuracao  # noqa: E402

VAR_TOKEN = "BEP_PRATICA_TOKEN"
# phase 7 review: the job environment variables on this platform, which the model credential must not take over
PREFIXOS_DA_PLATAFORMA = ("DATABRICKS_", "SPARK_", "PYSPARK_", "JAVA_", "HADOOP_", "MLFLOW_", "DB_")


def argumentos(argv=None):
    p = argparse.ArgumentParser(description="Carga das tabelas de pessoas do BEP (M26, fase 1).")
    p.add_argument("--catalogo", required=True)
    p.add_argument("--schema", required=True)
    p.add_argument("--sintetico")
    p.add_argument("--entrada")
    p.add_argument("--em")
    p.add_argument("--reler", choices=("sim", "nao"), default="nao")
    p.add_argument("--rejulgar", choices=("sim", "nao"), default="nao")
    p.add_argument("--texto-livre", choices=("nao",), default="nao")
    # phase 5: the individual texts key (the excerpt and the why; `nao` when the Installation promises numbers only) and
    # the output language; both are deployment variables, not run variables
    p.add_argument("--textos-individuais", choices=("sim", "nao"), default="sim")
    p.add_argument("--idioma", choices=("pt", "en"), default="pt")
    # phase 5 review: the Installation forbidden terms (`termos-proibidos/1`, in a volume, outside git), which go to the
    # discovery (`config['descoberta']`); empty leaves only the team codes. Deployment variable
    p.add_argument("--termos-proibidos", default="")
    # phase 7 review: the copy of the local list (`mascara.lista_local`) in a volume, outside git; it goes to the mask
    # (the names) and to the collection leftover check (`config['nomes']` and `config['proibidos']`). Deployment variable
    p.add_argument("--lista-local", default="")
    # 3b: the restricted storage (a volume), the history retention the Installation reports, the cap and the budget
    p.add_argument("--restrito")
    p.add_argument("--retencao-historico-horas", type=_inteiro)
    p.add_argument("--teto-por-pessoa", type=_inteiro)
    p.add_argument("--orcamento-conversas", type=_inteiro)
    # 3b-custo (D106): the copy of `base/precos.json` in a volume (empty leaves the cost empty), the month slack and the threshold
    p.add_argument("--precos")
    p.add_argument("--folga-dias", type=_inteiro)
    p.add_argument("--limiar-divergencia", type=_fracao)
    # D115: the practice the plugin publishes in the registry (empty leaves the source out)
    for nome in ("--pratica-repo", "--pratica-branch", "--pratica-contas", "--segredo-escopo", "--segredo-token",
                 "--segredo-sal"):
        p.add_argument(nome, default="")
    # phase 3: the registry (a JSON in a volume, a list of people) and the telemetry configuration (a JSON in a volume:
    # the adapter, the parameters and, for the generic one, the mapping). Empty leaves the collection out
    p.add_argument("--cadastro", default="")
    p.add_argument("--telemetria", default="")
    # phase 4, at the junction: the model configuration (a JSON in a volume) and the credential key in the vault.
    # Deployment variables; empty leaves the model out (session mode)
    p.add_argument("--modelo", default="")
    p.add_argument("--segredo-modelo", default="")
    # phase 7 review: the discovery token cap in api mode, for the whole load (the four steps summed).
    # Deployment variable; empty leaves the `orcamento_tokens_descoberta` from the model file, or no cap
    p.add_argument("--orcamento-descoberta", type=_inteiro)
    a = p.parse_args(argv)
    if a.retencao_historico_horas is None:
        a.retencao_historico_horas = databricks.RETENCAO_PADRAO_HORAS
    return a


def _inteiro(texto: str) -> int | None:
    """A non-negative integer; empty (the job parameter with no value) counts as absent."""
    if texto == "":
        return None
    valor = int(texto)
    if valor < 0:
        raise ValueError(texto)
    return valor


def _fracao(texto: str) -> float | None:
    """A non-negative fraction (0.10 is 10%); empty counts as absent."""
    if texto == "":
        return None
    valor = float(texto)
    if valor < 0:
        raise ValueError(texto)
    return valor


def _config(a) -> dict:
    """The `job.rodar` configuration with what came in the parameters; what did not come stays at the job default."""
    c = {}
    if getattr(a, "textos_individuais", "sim") == "nao":
        c["textos_individuais"] = False
    if getattr(a, "idioma", "pt") != "pt":
        c["idioma"] = a.idioma
    if a.teto_por_pessoa is not None:
        c["teto_por_pessoa"] = a.teto_por_pessoa
    if a.orcamento_conversas is not None:
        c["orcamento_conversas"] = a.orcamento_conversas
    if getattr(a, "folga_dias", None) is not None:
        c["folga_dias"] = a.folga_dias
    if getattr(a, "limiar_divergencia", None) is not None:
        c["limiar_divergencia"] = a.limiar_divergencia
    if getattr(a, "orcamento_descoberta", None) is not None:
        c["orcamento_tokens_descoberta"] = a.orcamento_descoberta
    return c


def ler_precos(caminho):
    """The checked `precos/1`, or None without a file. Outside the format, fails (the message states the field, never
    the value)."""
    if not caminho:
        return None
    return custo_rodada.preco.conferir_precos(json.loads(Path(caminho).read_bytes().decode("utf-8")))


ESQUEMA_TERMOS = "termos-proibidos/1"


def ler_termos(caminho) -> list[str]:
    """The forbidden terms from the file (`{"esquema": "termos-proibidos/1", "termos": [texto, ...]}`), or [] without a
    file. Outside the format, ValueError (the message never carries a term)."""
    if not caminho:
        return []
    dado = json.loads(Path(caminho).read_bytes().decode("utf-8"))
    termos = dado.get("termos") if isinstance(dado, dict) and dado.get("esquema") == ESQUEMA_TERMOS else None
    if not isinstance(termos, list) or not all(isinstance(t, str) and t.strip() for t in termos):
        raise ValueError(f"o arquivo dos termos não é {ESQUEMA_TERMOS}, com uma lista de textos")
    return termos


def segredo_limpo(valor) -> str:
    """The secret as it comes from the vault, without spaces or line breaks at the ends; empty or with a control
    character in the middle, refuses (the message never carries the value)."""
    if not isinstance(valor, str):
        raise ValueError("o segredo não veio como texto")
    limpo = valor.strip(" \t\r\n\x00")
    if not limpo or any(ord(ch) < 32 or ord(ch) == 127 for ch in limpo):
        raise ValueError("o segredo está vazio ou tem caractere de controle")
    return limpo


def ligar_pratica(a, ler_segredo) -> tuple[dict | None, str | None, bytes | None]:
    """D115: (the practice request to `job.rodar`, the token, the salt), or (None, None, None) without `--pratica-repo`.
    With a parameter missing, `ValueError` with its name, before reading the repository."""
    if not getattr(a, "pratica_repo", ""):
        return None, None, None
    faltam = [n for n in ("pratica_branch", "pratica_contas", "segredo_escopo", "segredo_token", "segredo_sal")
              if not getattr(a, n, "")]
    if faltam or ler_segredo is None:
        raise ValueError("a prática precisa de " + ", ".join(faltam or ["o cofre de segredos"]))
    contas = json.loads(Path(a.pratica_contas).read_bytes().decode("utf-8"))
    token = segredo_limpo(ler_segredo(a.segredo_escopo, a.segredo_token))
    sal = segredo_limpo(ler_segredo(a.segredo_escopo, a.segredo_sal)).encode("utf-8")
    origem = origem_github.Origem(a.pratica_repo, a.pratica_branch, VAR_TOKEN)
    return {"origem": origem, "contas": contas}, token, sal


def ligar_coleta(a) -> tuple:
    """Phase 3: (the registry, the telemetry configuration), each None when the parameter comes empty. Telemetry
    without the registry does not turn on: without it, no one is in scope (`ValueError`, before reading)."""
    cadastro = cadastro_mod.AdaptadorArquivo(a.cadastro) if getattr(a, "cadastro", "") else None
    telemetria = configuracao.ler(a.telemetria) if getattr(a, "telemetria", "") else None
    if telemetria is not None and cadastro is None:
        raise ValueError("a telemetria precisa do cadastro: sem ele, ninguém está no escopo")
    return cadastro, telemetria


def ligar_modelo(a, ler_segredo) -> tuple[dict | None, str | None, str | None]:
    """Phase 4, at the junction: (the model configuration, the credential, its variable name), or (None, None, None)
    without `--modelo`. In `sessao` mode, no credential. In `api` mode, the credential comes from the vault
    (`--segredo-escopo` and `--segredo-modelo`); with one missing, `ValueError` with the parameter name, never the value."""
    if not getattr(a, "modelo", ""):
        return None, None, None
    conf = modelo_mod.conferir_config(json.loads(Path(a.modelo).read_bytes().decode("utf-8")))
    if conf["modo"] != "api":
        return conf, None, None
    # phase 7 review: the credential is put in the environment during the load and deleted afterwards; a name that
    # already exists (the practice token, a job or system variable) would be overwritten and then deleted. Refuses before the vault
    if not modelo_mod.nome_livre(conf["variavel_credencial"], (VAR_TOKEN,), PREFIXOS_DA_PLATAFORMA):
        raise ValueError(modelo_mod.texto("modelo.config.variavel_reservada"))
    faltam = [n for n in ("segredo_escopo", "segredo_modelo") if not getattr(a, n, "")]
    if faltam or ler_segredo is None:
        raise ValueError("o modelo precisa de " + ", ".join(faltam or ["o cofre de segredos"]))
    credencial = segredo_limpo(ler_segredo(a.segredo_escopo, a.segredo_modelo))
    return conf, credencial, conf["variavel_credencial"]


def ler_sal(a, ler_segredo) -> bytes:
    """The pseudonym salt, from the vault (salt pending item, phase 3): read whenever there is someone to pseudonymize,
    with or without the practice. With the vault missing, `ValueError` with the parameter name, never the value."""
    faltam = [n for n in ("segredo_escopo", "segredo_sal") if not getattr(a, n, "")]
    if faltam or ler_segredo is None:
        raise ValueError("o sal precisa de " + ", ".join(faltam or ["o cofre de segredos"]))
    return segredo_limpo(ler_segredo(a.segredo_escopo, a.segredo_sal)).encode("utf-8")


def rodar(a, executor, ler_segredo=None) -> dict:
    """The summary; on failure, {"falha": "<fase>: <tipo>"}."""
    try:
        destino = databricks.Adaptador({"catalogo": a.catalogo, "schema": a.schema, "texto_livre": a.texto_livre,
                                        "retencao_historico_horas": a.retencao_historico_horas}, executor)
    except Exception as e:
        return {"falha": f"preparar o destino: {type(e).__name__}"}
    em = a.em or dt.datetime.now(dt.timezone.utc).date().isoformat()
    try:
        precos = ler_precos(getattr(a, "precos", None))
    except Exception as e:
        return {"falha": f"ler os preços: {type(e).__name__}"}
    try:
        termos = ler_termos(getattr(a, "termos_proibidos", ""))
    except Exception as e:  # the text may carry the path or a term: only the type
        return {"falha": f"ler os termos: {type(e).__name__}"}
    try:
        lista = configuracao.ler_lista_local(a.lista_local) if getattr(a, "lista_local", "") else None
    except Exception as e:  # the text may carry the path or a list value: only the type
        return {"falha": f"ler a lista local: {type(e).__name__}"}
    config = _config(a)
    if termos:
        config["descoberta"] = {"termos_proibidos": termos}
    if lista is not None:
        config["nomes"], config["proibidos"] = lista["nomes"], lista
    try:
        pratica, token, sal = ligar_pratica(a, ler_segredo)
    except Exception as e:  # the text may carry the path or a vault value: only the type
        return {"falha": f"ligar a prática: {type(e).__name__}"}
    try:
        cadastro, telemetria = ligar_coleta(a)
        if sal is None and job.precisa_de_sal(cadastro, pratica):
            sal = ler_sal(a, ler_segredo)
    except Exception as e:  # the text may carry the path or a vault value: only the type
        return {"falha": f"ligar a coleta: {type(e).__name__}"}
    if telemetria is not None:
        config["telemetria"] = telemetria
    try:
        conf_modelo, credencial, var_modelo = ligar_modelo(a, ler_segredo)
    except Exception as e:  # the text may carry the path or a vault value: only the type
        return {"falha": f"ligar o modelo: {type(e).__name__}"}
    if conf_modelo is not None:
        config["modelo"] = conf_modelo
    try:
        if token is not None:
            os.environ[VAR_TOKEN] = token
        if credencial is not None:  # only during the load, like the practice token
            os.environ[var_modelo] = credencial
        return job.rodar(destino, sintetico_sp=a.sintetico, entrada=a.entrada, em=em, reler=a.reler == "sim",
                         rejulgar=a.rejulgar == "sim", restrito=a.restrito or None, config=config,
                         precos=precos, pratica=pratica, sal=sal, cadastro=cadastro)
    except tabelas_pessoas.ErroDoDestino as e:  # the message is ours: the operation label and the error codes
        return {"falha": f"carga: ErroDoDestino: {e}"}
    except Exception as e:  # the text may carry a row value: only the type
        return {"falha": f"carga: {type(e).__name__}"}
    finally:
        os.environ.pop(VAR_TOKEN, None)
        if var_modelo is not None:
            os.environ.pop(var_modelo, None)
        credencial = None


def main(argv=None) -> int:
    a = argumentos(argv)
    from pyspark.sql import SparkSession  # only exists on Databricks
    spark = SparkSession.builder.getOrCreate()
    ler_segredo = None
    # the vault only when there is someone to pseudonymize (the practice or the registry) or the model credential
    if a.pratica_repo or a.cadastro or a.segredo_modelo:
        from pyspark.dbutils import DBUtils
        ler_segredo = DBUtils(spark).secrets.get
    resumo = rodar(a, databricks.ExecutorSpark(spark), ler_segredo)
    print(json.dumps(resumo, ensure_ascii=False, indent=1))
    if "falha" in resumo:
        print(f"CARGA: falhou ({resumo['falha']})", file=sys.stderr)
        return 2
    return 0


def executar(argv=None) -> None:
    """The task entry point. On success, it just returns (in the job's Python task, even `sys.exit(0)` becomes a failure)."""
    codigo = main(argv)
    if codigo:
        raise SystemExit(codigo)


if __name__ == "__main__":
    executar()

"""The entry point of the people tables job on Databricks (example from the Indicium Installation; definition in
`instalacao/exemplo-databricks/databricks.yml`). Runs `job.run` with the Databricks destination and the job's Spark
session.

- **No secret, outside the practice:** the credential is the job's own.
- **D115, the practice:** with `--practice-repo`, the job reads the practice branch (`--practice-branch`) of the registry
  repository through `origem_github.py`. From the vault (`--secret-store`), two keys only the admin writes: the read
  token (`--token-key`), which stays in the environment only during the load and is removed in a `finally`, and
  the pseudonym salt (`--salt-key`), passed directly to `job.run`. With no registry here, the project owner comes
  in only through the closed list (`--practice-accounts`, a JSON account → identity in a volume, with the product owner's
  OK). The module has no acceptance (2026-11-25): consent on the plugin side belongs to the plugin. If any is missing,
  the practice does not turn on and the job fails before reading.
- **Free text off:** `--free-text` only accepts `no` (the bundle fixes it); the adapter refuses any other value.
- **`--as-of`:** the date for computing the observed level; without it, today in UTC.
- **Phase 5:** `--individual-texts`, `--language` and `--forbidden-terms` (a `forbidden-terms/1` in a volume, outside
  git, that goes to the discovery; the `para-job` of the `configurar` skill assembles it). In the phase 7 review,
  `--local-list` (the copy of the Installation local list in a volume, which the admin copies without going through
  the conversation): the names go to the collection mask and the whole list to the leftover check; outside the
  format, the job fails before reading.
- **3b:** `--restricted` (the restricted storage volume; empty leaves retention and conversations out),
  `--history-retention-hours` (the Installation history retention; the larger of it and the table's applies),
  `--cap-per-person`, `--conversation-budget` and `--rejudge`.
- **Phase 3, the collection:** `--roster` (the JSON of the people list in a volume, `cadastro.FileRoster`) and
  `--telemetry` (the JSON of the telemetry configuration in a volume: the adapter, the parameters and, for the generic
  one, the mapping; `fontes/configuracao.py`). With both, the job lists the sessions of those in the registry and
  fetches only those; telemetry without the registry does not turn on. The salt comes from the vault
  (`--secret-store` and `--salt-key`) whenever there is someone to pseudonymize (the registry or the practice).
  `--manual` remains outside here.
- **3b-custo:** `--prices` (the copy of `base/precos.json` in a volume; empty leaves the cost empty), `--grace-days` and
  `--divergence-threshold`.
- **Phase 4, the model (turned on at the junction of phases 3 to 6):** `--model` (the JSON of the configuration's
  `model` key in a volume: `mode`, `provider`, `credential_variable`...; `modelo.check_config`) and
  `--model-key` (the key, in the `--secret-store` vault, of the model credential). In `api` mode, the
  credential comes from the vault and stays in the environment variable the configuration names only during the load
  (removed in a `finally`, like the practice token); the judge and the discovery run in the load, and the usage goes
  to the cost. Empty, or in `sessao` mode, nothing changes: the run writes `sem_uso`.
- **Output:** the `job.run` summary, in JSON, with counts only. On failure, `CARGA: falhou (<fase>: <tipo>)` and
  exit status 2: the job shows as failed. From `DestinationError` comes the message, which is ours (the operation label,
  the type and the platform error codes); from any other exception, only the type, never the text.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path


def _this_file() -> Path:
    """The path of this file. The job's Python task runs the file through `exec`, without `__file__`; there the path
    comes in `sys.argv[0]`."""
    try:
        return Path(__file__).resolve()
    except NameError:
        pass
    candidate = Path(sys.argv[0]).resolve() if sys.argv and sys.argv[0] else None
    if candidate is None or candidate.name != "databricks_job.py" or not candidate.is_file():
        raise SystemExit("CARGA: falhou (achar o caminho: sem __file__ e sem o databricks_job.py em sys.argv[0])")
    return candidate


HERE = _this_file()
sys.path.insert(0, str(HERE.parents[1]))  # plataforma/pessoas/

import cadastro as cadastro_mod  # noqa: E402
import custo_rodada  # noqa: E402
import job  # noqa: E402
import modelo as modelo_mod  # noqa: E402
import tabelas_pessoas  # noqa: E402
from adaptadores import databricks  # noqa: E402
from adaptadores import origem_github  # noqa: E402
from fontes import configuracao  # noqa: E402

TOKEN_VARIABLE = "BEHAVIORS_PRACTICE_TOKEN"
# phase 7 review: the job environment variables on this platform, which the model credential must not take over
PLATFORM_PREFIXES = ("DATABRICKS_", "SPARK_", "PYSPARK_", "JAVA_", "HADOOP_", "MLFLOW_", "DB_")


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Carga das tabelas de pessoas do BEP (M26, fase 1).")
    p.add_argument("--catalog", required=True)
    p.add_argument("--schema", required=True)
    p.add_argument("--synthetic")
    p.add_argument("--input")
    p.add_argument("--as-of")
    p.add_argument("--reread", choices=("sim", "nao"), default="nao")
    p.add_argument("--rejudge", choices=("sim", "nao"), default="nao")
    p.add_argument("--free-text", choices=("no",), default="no")
    # phase 5: the individual texts key (the excerpt and the why; `nao` when the Installation promises numbers only) and
    # the output language; both are deployment variables, not run variables
    p.add_argument("--individual-texts", choices=("sim", "nao"), default="sim")
    p.add_argument("--language", choices=("pt", "en"), default="pt")
    # phase 5 review: the Installation forbidden terms (`forbidden-terms/1`, in a volume, outside git), which go to the
    # discovery (`config['discovery']`); empty leaves only the team codes. Deployment variable
    p.add_argument("--forbidden-terms", default="")
    # phase 7 review: the copy of the local list (`mask.local_list`) in a volume, outside git; it goes to the mask
    # (the names) and to the collection leftover check (`config['names']` and `config['forbidden']`). Deployment variable
    p.add_argument("--local-list", default="")
    # 3b: the restricted storage (a volume), the history retention the Installation reports, the cap and the budget
    p.add_argument("--restricted")
    p.add_argument("--history-retention-hours", type=_integer)
    p.add_argument("--cap-per-person", type=_integer)
    p.add_argument("--conversation-budget", type=_integer)
    # 3b-custo (D106): the copy of `base/precos.json` in a volume (empty leaves the cost empty), the month slack and the threshold
    p.add_argument("--prices")
    p.add_argument("--grace-days", type=_integer)
    p.add_argument("--divergence-threshold", type=_fraction)
    # D115: the practice the plugin publishes in the registry (empty leaves the source out)
    for name in ("--practice-repo", "--practice-branch", "--practice-accounts", "--secret-store", "--token-key",
                 "--salt-key"):
        p.add_argument(name, default="")
    # phase 3: the registry (a JSON in a volume, a list of people) and the telemetry configuration (a JSON in a volume:
    # the adapter, the parameters and, for the generic one, the mapping). Empty leaves the collection out
    p.add_argument("--roster", default="")
    p.add_argument("--telemetry", default="")
    # phase 4, at the junction: the model configuration (a JSON in a volume) and the credential key in the vault.
    # Deployment variables; empty leaves the model out (session mode)
    p.add_argument("--model", default="")
    p.add_argument("--model-key", default="")
    # phase 7 review: the discovery token cap in api mode, for the whole load (the four steps summed).
    # Deployment variable; empty leaves the `discovery_token_budget` from the model file, or no cap
    p.add_argument("--discovery-budget", type=_integer)
    a = p.parse_args(argv)
    if a.history_retention_hours is None:
        a.history_retention_hours = databricks.DEFAULT_RETENTION_HOURS
    return a


def _integer(text: str) -> int | None:
    """A non-negative integer; empty (the job parameter with no value) counts as absent."""
    if text == "":
        return None
    value = int(text)
    if value < 0:
        raise ValueError(text)
    return value


def _fraction(text: str) -> float | None:
    """A non-negative fraction (0.10 is 10%); empty counts as absent."""
    if text == "":
        return None
    value = float(text)
    if value < 0:
        raise ValueError(text)
    return value


def _config(a) -> dict:
    """The `job.run` configuration with what came in the parameters; what did not come stays at the job default."""
    c = {}
    if getattr(a, "individual_texts", "sim") == "nao":
        c["individual_texts"] = False
    if getattr(a, "language", "pt") != "pt":
        c["language"] = a.language
    if a.cap_per_person is not None:
        c["cap_per_person"] = a.cap_per_person
    if a.conversation_budget is not None:
        c["conversation_budget"] = a.conversation_budget
    if getattr(a, "grace_days", None) is not None:
        c["grace_days"] = a.grace_days
    if getattr(a, "divergence_threshold", None) is not None:
        c["divergence_threshold"] = a.divergence_threshold
    if getattr(a, "discovery_budget", None) is not None:
        c["discovery_token_budget"] = a.discovery_budget
    return c


def read_prices(path):
    """The checked `prices/1`, or None without a file. Outside the format, fails (the message states the field, never
    the value)."""
    if not path:
        return None
    return custo_rodada.pricing.check_prices(json.loads(Path(path).read_bytes().decode("utf-8")))


TERMS_SCHEMA = "forbidden-terms/1"


def read_terms(path) -> list[str]:
    """The forbidden terms from the file (`{"schema": "forbidden-terms/1", "terms": [text, ...]}`), or [] without a
    file. Outside the format, ValueError (the message never carries a term)."""
    if not path:
        return []
    data = json.loads(Path(path).read_bytes().decode("utf-8"))
    terms = data.get("terms") if isinstance(data, dict) and data.get("schema") == TERMS_SCHEMA else None
    if not isinstance(terms, list) or not all(isinstance(t, str) and t.strip() for t in terms):
        raise ValueError(f"o arquivo dos termos não é {TERMS_SCHEMA}, com uma lista de textos")
    return terms


def clean_secret(value) -> str:
    """The secret as it comes from the vault, without spaces or line breaks at the ends; empty or with a control
    character in the middle, refuses (the message never carries the value)."""
    if not isinstance(value, str):
        raise ValueError("o segredo não veio como texto")
    clean = value.strip(" \t\r\n\x00")
    if not clean or any(ord(ch) < 32 or ord(ch) == 127 for ch in clean):
        raise ValueError("o segredo está vazio ou tem caractere de controle")
    return clean


def connect_practice(a, read_secret) -> tuple[dict | None, str | None, bytes | None]:
    """D115: (the practice request to `job.run`, the token, the salt), or (None, None, None) without `--practice-repo`.
    With a parameter missing, `ValueError` with its name, before reading the repository."""
    if not getattr(a, "practice_repo", ""):
        return None, None, None
    missing = [n for n in ("practice_branch", "practice_accounts", "secret_store", "token_key", "salt_key")
              if not getattr(a, n, "")]
    if missing or read_secret is None:
        raise ValueError("a prática precisa de " + ", ".join(missing or ["o cofre de segredos"]))
    accounts = json.loads(Path(a.practice_accounts).read_bytes().decode("utf-8"))
    token = clean_secret(read_secret(a.secret_store, a.token_key))
    salt = clean_secret(read_secret(a.secret_store, a.salt_key)).encode("utf-8")
    origin = origem_github.Origin(a.practice_repo, a.practice_branch, TOKEN_VARIABLE)
    return {"origin": origin, "accounts": accounts}, token, salt


def connect_collection(a) -> tuple:
    """Phase 3: (the registry, the telemetry configuration), each None when the parameter comes empty. Telemetry
    without the registry does not turn on: without it, no one is in scope (`ValueError`, before reading)."""
    roster = cadastro_mod.FileRoster(a.roster) if getattr(a, "roster", "") else None
    telemetry = configuracao.read(a.telemetry) if getattr(a, "telemetry", "") else None
    if telemetry is not None and roster is None:
        raise ValueError("a telemetria precisa do cadastro: sem ele, ninguém está no escopo")
    return roster, telemetry


def connect_model(a, read_secret) -> tuple[dict | None, str | None, str | None]:
    """Phase 4, at the junction: (the model configuration, the credential, its variable name), or (None, None, None)
    without `--model`. In `sessao` mode, no credential. In `api` mode, the credential comes from the vault
    (`--secret-store` and `--model-key`); with one missing, `ValueError` with the parameter name, never the value."""
    if not getattr(a, "model", ""):
        return None, None, None
    conf = modelo_mod.check_config(json.loads(Path(a.model).read_bytes().decode("utf-8")))
    if conf["mode"] != "api":
        return conf, None, None
    # phase 7 review: the credential is put in the environment during the load and deleted afterwards; a name that
    # already exists (the practice token, a job or system variable) would be overwritten and then deleted. Refuses before the vault
    if not modelo_mod.is_free_name(conf["credential_variable"], (TOKEN_VARIABLE,), PLATFORM_PREFIXES):
        raise ValueError(modelo_mod.text("modelo.config.variavel_reservada"))
    missing = [n for n in ("secret_store", "model_key") if not getattr(a, n, "")]
    if missing or read_secret is None:
        raise ValueError("o modelo precisa de " + ", ".join(missing or ["o cofre de segredos"]))
    credential = clean_secret(read_secret(a.secret_store, a.model_key))
    return conf, credential, conf["credential_variable"]


def read_salt(a, read_secret) -> bytes:
    """The pseudonym salt, from the vault (salt pending item, phase 3): read whenever there is someone to pseudonymize,
    with or without the practice. With the vault missing, `ValueError` with the parameter name, never the value."""
    missing = [n for n in ("secret_store", "salt_key") if not getattr(a, n, "")]
    if missing or read_secret is None:
        raise ValueError("o sal precisa de " + ", ".join(missing or ["o cofre de segredos"]))
    return clean_secret(read_secret(a.secret_store, a.salt_key)).encode("utf-8")


def run(a, executor, read_secret=None) -> dict:
    """The summary; on failure, {"failure": "<fase>: <tipo>"}."""
    try:
        destination = databricks.Adapter({"catalog": a.catalog, "schema": a.schema, "free_text": a.free_text,
                                        "history_retention_hours": a.history_retention_hours}, executor)
    except Exception as e:
        return {"failure": f"preparar o destino: {type(e).__name__}"}
    as_of = a.as_of or dt.datetime.now(dt.timezone.utc).date().isoformat()
    try:
        prices = read_prices(getattr(a, "prices", None))
    except Exception as e:
        return {"failure": f"ler os preços: {type(e).__name__}"}
    try:
        terms = read_terms(getattr(a, "forbidden_terms", ""))
    except Exception as e:  # the text may carry the path or a term: only the type
        return {"failure": f"ler os termos: {type(e).__name__}"}
    try:
        listing = configuracao.read_local_list(a.local_list) if getattr(a, "local_list", "") else None
    except Exception as e:  # the text may carry the path or a list value: only the type
        return {"failure": f"ler a lista local: {type(e).__name__}"}
    config = _config(a)
    if terms:
        config["discovery"] = {"forbidden_terms": terms}
    if listing is not None:
        config["names"], config["forbidden"] = listing["names"], listing
    try:
        practice, token, salt = connect_practice(a, read_secret)
    except Exception as e:  # the text may carry the path or a vault value: only the type
        return {"failure": f"ligar a prática: {type(e).__name__}"}
    try:
        roster, telemetry = connect_collection(a)
        if salt is None and job.needs_salt(roster, practice):
            salt = read_salt(a, read_secret)
    except Exception as e:  # the text may carry the path or a vault value: only the type
        return {"failure": f"ligar a coleta: {type(e).__name__}"}
    if telemetry is not None:
        config["telemetry"] = telemetry
    try:
        model_conf, credential, model_variable = connect_model(a, read_secret)
    except Exception as e:  # the text may carry the path or a vault value: only the type
        return {"failure": f"ligar o modelo: {type(e).__name__}"}
    if model_conf is not None:
        config["model"] = model_conf
    try:
        if token is not None:
            os.environ[TOKEN_VARIABLE] = token
        if credential is not None:  # only during the load, like the practice token
            os.environ[model_variable] = credential
        return job.run(destination, synthetic_spec=a.synthetic, input_path=a.input, as_of=as_of, reread=a.reread == "sim",
                         rejudge=a.rejudge == "sim", restricted=a.restricted or None, config=config,
                         prices=prices, practice=practice, salt=salt, roster=roster)
    except tabelas_pessoas.DestinationError as e:  # the message is ours: the operation label and the error codes
        return {"failure": f"carga: DestinationError: {e}"}
    except Exception as e:  # the text may carry a row value: only the type
        return {"failure": f"carga: {type(e).__name__}"}
    finally:
        os.environ.pop(TOKEN_VARIABLE, None)
        if model_variable is not None:
            os.environ.pop(model_variable, None)
        credential = None


def main(argv=None) -> int:
    a = parse_args(argv)
    from pyspark.sql import SparkSession  # only exists on Databricks
    spark = SparkSession.builder.getOrCreate()
    read_secret = None
    # the vault only when there is someone to pseudonymize (the practice or the registry) or the model credential
    if a.practice_repo or a.roster or a.model_key:
        from pyspark.dbutils import DBUtils
        read_secret = DBUtils(spark).secrets.get
    summary = run(a, databricks.SparkExecutor(spark), read_secret)
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    if "failure" in summary:
        print(f"CARGA: falhou ({summary['failure']})", file=sys.stderr)
        return 2
    return 0


def execute(argv=None) -> None:
    """The task entry point. On success, it just returns (in the job's Python task, even `sys.exit(0)` becomes a failure)."""
    code = main(argv)
    if code:
        raise SystemExit(code)


if __name__ == "__main__":
    execute()

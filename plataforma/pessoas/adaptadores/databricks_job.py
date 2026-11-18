"""O ponto de entrada do job das tabelas de pessoas no Databricks (exemplo da Instalação da Indicium; definição em
`instalacao/capacitacao-carga/databricks.yml`). Roda o `job.rodar` com o destino Databricks e a sessão Spark do job.

- **Sem segredo:** a carga da fase 1 não lê repositório nenhum; a credencial é a do próprio job.
- **Texto livre desligado:** `--texto-livre` só aceita `nao` (o bundle o fixa); o adaptador recusa outro valor.
- **`--em`:** a data do cálculo do nível observado; sem ela, o dia de hoje em UTC.
- **Saída:** o resumo do `job.rodar`, em JSON, só com contagens. Na falha, `CARGA: falhou (<fase>: <tipo>)` e o
  código 2: o job aparece como falho. Do `ErroDoDestino` sai a mensagem, que é nossa (o rótulo da operação, o tipo e
  os códigos do erro da plataforma); de qualquer outra exceção, só o tipo, nunca o texto.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path


def _este_arquivo() -> Path:
    """O caminho deste arquivo. A tarefa Python do job roda o arquivo por `exec`, sem `__file__`; ali o caminho vem em
    `sys.argv[0]`."""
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

import job  # noqa: E402
import tabelas_pessoas  # noqa: E402
from adaptadores import databricks  # noqa: E402


def argumentos(argv=None):
    p = argparse.ArgumentParser(description="Carga das tabelas de pessoas do BEP (M26, fase 1).")
    p.add_argument("--catalogo", required=True)
    p.add_argument("--schema", required=True)
    p.add_argument("--sintetico")
    p.add_argument("--entrada")
    p.add_argument("--em")
    p.add_argument("--reler", choices=("sim", "nao"), default="nao")
    p.add_argument("--texto-livre", choices=("nao",), default="nao")
    return p.parse_args(argv)


def rodar(a, executor) -> dict:
    """O resumo; numa falha, {"falha": "<fase>: <tipo>"}."""
    try:
        destino = databricks.Adaptador({"catalogo": a.catalogo, "schema": a.schema, "texto_livre": a.texto_livre},
                                       executor)
    except Exception as e:
        return {"falha": f"preparar o destino: {type(e).__name__}"}
    em = a.em or dt.datetime.now(dt.timezone.utc).date().isoformat()
    try:
        return job.rodar(destino, sintetico_sp=a.sintetico, entrada=a.entrada, em=em, reler=a.reler == "sim")
    except tabelas_pessoas.ErroDoDestino as e:  # a mensagem é nossa: o rótulo da operação e os códigos do erro
        return {"falha": f"carga: ErroDoDestino: {e}"}
    except Exception as e:  # o texto pode trazer um valor de linha: só o tipo
        return {"falha": f"carga: {type(e).__name__}"}


def main(argv=None) -> int:
    a = argumentos(argv)
    from pyspark.sql import SparkSession  # só existe no Databricks
    resumo = rodar(a, databricks.ExecutorSpark(SparkSession.builder.getOrCreate()))
    print(json.dumps(resumo, ensure_ascii=False, indent=1))
    if "falha" in resumo:
        print(f"CARGA: falhou ({resumo['falha']})", file=sys.stderr)
        return 2
    return 0


def executar(argv=None) -> None:
    """A entrada da tarefa. No sucesso, só retorna (na tarefa Python do job, até `sys.exit(0)` vira falha)."""
    codigo = main(argv)
    if codigo:
        raise SystemExit(codigo)


if __name__ == "__main__":
    executar()

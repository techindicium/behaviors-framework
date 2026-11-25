"""O ponto de entrada do job das tabelas de pessoas no Databricks (exemplo da Instalação da Indicium; definição em
`instalacao/capacitacao-carga/databricks.yml`). Roda o `job.rodar` com o destino Databricks e a sessão Spark do job.

- **Sem segredo, fora da prática:** a credencial é a do próprio job.
- **D115, a prática:** com `--pratica-repo`, o job lê a branch da prática (`--pratica-branch`) do repositório do
  registro pela `origem_github.py`. Do cofre (`--segredo-escopo`), duas chaves que só o admin grava: o token de
  leitura (`--segredo-token`), que fica no ambiente só durante a carga e sai num `finally`, e o sal do pseudônimo
  (`--segredo-sal`), passado direto ao `job.rodar`. Sem cadastro aqui, a dona do projeto entra só pela lista fechada
  (`--pratica-contas`, um JSON conta → identidade num volume, com o OK do dono do produto). O módulo não tem aceite
  (2026-11-25): o consentimento do lado do plugin é do plugin. Faltando algum, a prática não liga e o job falha antes
  de ler.
- **Texto livre desligado:** `--texto-livre` só aceita `nao` (o bundle o fixa); o adaptador recusa outro valor.
- **`--em`:** a data do cálculo do nível observado; sem ela, o dia de hoje em UTC.
- **Fase 5:** `--textos-individuais`, `--idioma` e `--termos-proibidos` (um `termos-proibidos/1` num volume, fora do
  git, que vai à descoberta; o `para-job` da skill `configurar` o monta). Na crítica da fase 7, `--lista-local` (a
  cópia da lista local da Instalação num volume, que o admin copia sem passar pela conversa): os nomes vão à máscara
  da coleta e a lista inteira à conferência das sobras; fora do formato, o job falha antes de ler.
- **3b:** `--restrito` (o volume do armazenamento restrito; vazio deixa a retenção e as conversas de fora),
  `--retencao-historico-horas` (a retenção do histórico da Instalação; vale a maior entre ela e a da tabela),
  `--teto-por-pessoa`, `--orcamento-conversas` e `--rejulgar`.
- **Fase 3, a coleta:** `--cadastro` (o JSON da lista de pessoas num volume, `cadastro.AdaptadorArquivo`) e
  `--telemetria` (o JSON da configuração da telemetria num volume: o adaptador, os parâmetros e, no genérico, o
  mapeamento; `fontes/configuracao.py`). Com os dois, o job lista as sessões de quem está no cadastro e busca só essas;
  a telemetria sem o cadastro não liga. O sal sai do cofre (`--segredo-escopo` e `--segredo-sal`) sempre que há
  pessoa a pseudonimizar (o cadastro ou a prática). O `--manual` continua fora daqui.
- **3b-custo:** `--precos` (a cópia do `base/precos.json` num volume; vazio deixa o custo vazio), `--folga-dias` e
  `--limiar-divergencia`.
- **Fase 4, o modelo (ligado na junção das fases 3 a 6):** `--modelo` (o JSON da chave `modelo` da configuração num
  volume: `modo`, `provedor`, `variavel_credencial`...; `modelo.conferir_config`) e `--segredo-modelo` (a chave, no
  cofre de `--segredo-escopo`, da credencial do modelo). No modo `api`, a credencial sai do cofre e fica na variável
  de ambiente que a configuração nomeia só durante a carga (sai num `finally`, como o token da prática); o juiz e a
  descoberta rodam na carga, e o uso vai ao custo. Vazio, ou no modo `sessao`, nada muda: a rodada grava `sem_uso`.
- **Saída:** o resumo do `job.rodar`, em JSON, só com contagens. Na falha, `CARGA: falhou (<fase>: <tipo>)` e o
  código 2: o job aparece como falho. Do `ErroDoDestino` sai a mensagem, que é nossa (o rótulo da operação, o tipo e
  os códigos do erro da plataforma); de qualquer outra exceção, só o tipo, nunca o texto.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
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

import cadastro as cadastro_mod  # noqa: E402
import custo_rodada  # noqa: E402
import job  # noqa: E402
import modelo as modelo_mod  # noqa: E402
import tabelas_pessoas  # noqa: E402
from adaptadores import databricks  # noqa: E402
from adaptadores import origem_github  # noqa: E402
from fontes import configuracao  # noqa: E402

VAR_TOKEN = "BEP_PRATICA_TOKEN"
# crítica da fase 7: as variáveis do ambiente do job nesta plataforma, que a credencial do modelo não pode tomar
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
    # fase 5: a chave dos textos individuais (o trecho e o porquê; `nao` quando a Instalação promete só números) e o
    # idioma das saídas; as duas são variáveis da implantação, e não da rodada
    p.add_argument("--textos-individuais", choices=("sim", "nao"), default="sim")
    p.add_argument("--idioma", choices=("pt", "en"), default="pt")
    # crítica da fase 5: os termos proibidos da Instalação (`termos-proibidos/1`, num volume, fora do git), que vão à
    # descoberta (`config['descoberta']`); vazio deixa só os códigos dos times. Variável da implantação
    p.add_argument("--termos-proibidos", default="")
    # crítica da fase 7: a cópia da lista local (`mascara.lista_local`) num volume, fora do git; vai à máscara (os
    # nomes) e à conferência das sobras da coleta (`config['nomes']` e `config['proibidos']`). Variável da implantação
    p.add_argument("--lista-local", default="")
    # 3b: o armazenamento restrito (um volume), a retenção do histórico que a Instalação informa, o teto e o orçamento
    p.add_argument("--restrito")
    p.add_argument("--retencao-historico-horas", type=_inteiro)
    p.add_argument("--teto-por-pessoa", type=_inteiro)
    p.add_argument("--orcamento-conversas", type=_inteiro)
    # 3b-custo (D106): a cópia do `base/precos.json` num volume (vazio deixa o custo vazio), a folga do mês e o limiar
    p.add_argument("--precos")
    p.add_argument("--folga-dias", type=_inteiro)
    p.add_argument("--limiar-divergencia", type=_fracao)
    # D115: a prática que o plugin publica no registro (vazio deixa a fonte fora)
    for nome in ("--pratica-repo", "--pratica-branch", "--pratica-contas", "--segredo-escopo", "--segredo-token",
                 "--segredo-sal"):
        p.add_argument(nome, default="")
    # fase 3: o cadastro (um JSON num volume, lista de pessoas) e a configuração da telemetria (um JSON num volume:
    # o adaptador, os parâmetros e, no genérico, o mapeamento). Vazios deixam a coleta fora
    p.add_argument("--cadastro", default="")
    p.add_argument("--telemetria", default="")
    # fase 4, na junção: a configuração do modelo (um JSON num volume) e a chave da credencial no cofre. Variáveis da
    # implantação; vazios deixam o modelo fora (o modo de sessão)
    p.add_argument("--modelo", default="")
    p.add_argument("--segredo-modelo", default="")
    # crítica da fase 7: o teto em tokens da descoberta no modo api, pela carga inteira (os quatro passos somados).
    # Variável da implantação; vazio deixa o `orcamento_tokens_descoberta` do arquivo do modelo, ou sem teto
    p.add_argument("--orcamento-descoberta", type=_inteiro)
    a = p.parse_args(argv)
    if a.retencao_historico_horas is None:
        a.retencao_historico_horas = databricks.RETENCAO_PADRAO_HORAS
    return a


def _inteiro(texto: str) -> int | None:
    """Um inteiro não negativo; vazio (o parâmetro do job sem valor) vale como ausente."""
    if texto == "":
        return None
    valor = int(texto)
    if valor < 0:
        raise ValueError(texto)
    return valor


def _fracao(texto: str) -> float | None:
    """Uma fração não negativa (0.10 é 10%); vazio vale como ausente."""
    if texto == "":
        return None
    valor = float(texto)
    if valor < 0:
        raise ValueError(texto)
    return valor


def _config(a) -> dict:
    """A configuração do `job.rodar` com o que veio nos parâmetros; o que não veio fica no padrão do job."""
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
    """O `precos/1` conferido, ou None sem arquivo. Fora do formato, falha (a mensagem diz o campo, nunca o valor)."""
    if not caminho:
        return None
    return custo_rodada.preco.conferir_precos(json.loads(Path(caminho).read_bytes().decode("utf-8")))


ESQUEMA_TERMOS = "termos-proibidos/1"


def ler_termos(caminho) -> list[str]:
    """Os termos proibidos do arquivo (`{"esquema": "termos-proibidos/1", "termos": [texto, ...]}`), ou [] sem arquivo.
    Fora do formato, ValueError (a mensagem nunca traz um termo)."""
    if not caminho:
        return []
    dado = json.loads(Path(caminho).read_bytes().decode("utf-8"))
    termos = dado.get("termos") if isinstance(dado, dict) and dado.get("esquema") == ESQUEMA_TERMOS else None
    if not isinstance(termos, list) or not all(isinstance(t, str) and t.strip() for t in termos):
        raise ValueError(f"o arquivo dos termos não é {ESQUEMA_TERMOS}, com uma lista de textos")
    return termos


def segredo_limpo(valor) -> str:
    """O segredo como vem do cofre, sem espaço nem quebra de linha nas pontas; vazio ou com caractere de controle no
    meio, recusa (a mensagem nunca traz o valor)."""
    if not isinstance(valor, str):
        raise ValueError("o segredo não veio como texto")
    limpo = valor.strip(" \t\r\n\x00")
    if not limpo or any(ord(ch) < 32 or ord(ch) == 127 for ch in limpo):
        raise ValueError("o segredo está vazio ou tem caractere de controle")
    return limpo


def ligar_pratica(a, ler_segredo) -> tuple[dict | None, str | None, bytes | None]:
    """D115: (o pedido da prática ao `job.rodar`, o token, o sal), ou (None, None, None) sem `--pratica-repo`. Faltando
    um parâmetro, `ValueError` com o nome dele, antes de ler o repositório."""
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
    """Fase 3: (o cadastro, a configuração da telemetria), cada um None quando o parâmetro vem vazio. A telemetria sem
    o cadastro não liga: sem ele, ninguém está no escopo (`ValueError`, antes de ler)."""
    cadastro = cadastro_mod.AdaptadorArquivo(a.cadastro) if getattr(a, "cadastro", "") else None
    telemetria = configuracao.ler(a.telemetria) if getattr(a, "telemetria", "") else None
    if telemetria is not None and cadastro is None:
        raise ValueError("a telemetria precisa do cadastro: sem ele, ninguém está no escopo")
    return cadastro, telemetria


def ligar_modelo(a, ler_segredo) -> tuple[dict | None, str | None, str | None]:
    """Fase 4, na junção: (a configuração do modelo, a credencial, o nome da variável dela), ou (None, None, None) sem
    `--modelo`. No modo `sessao`, sem credencial. No modo `api`, a credencial vem do cofre (`--segredo-escopo` e
    `--segredo-modelo`); faltando um, `ValueError` com o nome do parâmetro, nunca com o valor."""
    if not getattr(a, "modelo", ""):
        return None, None, None
    conf = modelo_mod.conferir_config(json.loads(Path(a.modelo).read_bytes().decode("utf-8")))
    if conf["modo"] != "api":
        return conf, None, None
    # crítica da fase 7: a credencial é posta no ambiente durante a carga e apagada depois; o nome que já existe (o
    # token da prática, uma variável do job ou do sistema) seria sobrescrito e depois apagado. Recusa antes do cofre
    if not modelo_mod.nome_livre(conf["variavel_credencial"], (VAR_TOKEN,), PREFIXOS_DA_PLATAFORMA):
        raise ValueError(modelo_mod.texto("modelo.config.variavel_reservada"))
    faltam = [n for n in ("segredo_escopo", "segredo_modelo") if not getattr(a, n, "")]
    if faltam or ler_segredo is None:
        raise ValueError("o modelo precisa de " + ", ".join(faltam or ["o cofre de segredos"]))
    credencial = segredo_limpo(ler_segredo(a.segredo_escopo, a.segredo_modelo))
    return conf, credencial, conf["variavel_credencial"]


def ler_sal(a, ler_segredo) -> bytes:
    """O sal do pseudônimo, do cofre (pendência do sal, fase 3): lido sempre que há pessoa a pseudonimizar, com ou
    sem a prática. Faltando o cofre, `ValueError` com o nome do parâmetro, nunca com o valor."""
    faltam = [n for n in ("segredo_escopo", "segredo_sal") if not getattr(a, n, "")]
    if faltam or ler_segredo is None:
        raise ValueError("o sal precisa de " + ", ".join(faltam or ["o cofre de segredos"]))
    return segredo_limpo(ler_segredo(a.segredo_escopo, a.segredo_sal)).encode("utf-8")


def rodar(a, executor, ler_segredo=None) -> dict:
    """O resumo; numa falha, {"falha": "<fase>: <tipo>"}."""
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
    except Exception as e:  # o texto pode trazer o caminho ou um termo: só o tipo
        return {"falha": f"ler os termos: {type(e).__name__}"}
    try:
        lista = configuracao.ler_lista_local(a.lista_local) if getattr(a, "lista_local", "") else None
    except Exception as e:  # o texto pode trazer o caminho ou um valor da lista: só o tipo
        return {"falha": f"ler a lista local: {type(e).__name__}"}
    config = _config(a)
    if termos:
        config["descoberta"] = {"termos_proibidos": termos}
    if lista is not None:
        config["nomes"], config["proibidos"] = lista["nomes"], lista
    try:
        pratica, token, sal = ligar_pratica(a, ler_segredo)
    except Exception as e:  # o texto pode trazer o caminho ou um valor do cofre: só o tipo
        return {"falha": f"ligar a prática: {type(e).__name__}"}
    try:
        cadastro, telemetria = ligar_coleta(a)
        if sal is None and job.precisa_de_sal(cadastro, pratica):
            sal = ler_sal(a, ler_segredo)
    except Exception as e:  # o texto pode trazer o caminho ou um valor do cofre: só o tipo
        return {"falha": f"ligar a coleta: {type(e).__name__}"}
    if telemetria is not None:
        config["telemetria"] = telemetria
    try:
        conf_modelo, credencial, var_modelo = ligar_modelo(a, ler_segredo)
    except Exception as e:  # o texto pode trazer o caminho ou um valor do cofre: só o tipo
        return {"falha": f"ligar o modelo: {type(e).__name__}"}
    if conf_modelo is not None:
        config["modelo"] = conf_modelo
    try:
        if token is not None:
            os.environ[VAR_TOKEN] = token
        if credencial is not None:  # só durante a carga, como o token da prática
            os.environ[var_modelo] = credencial
        return job.rodar(destino, sintetico_sp=a.sintetico, entrada=a.entrada, em=em, reler=a.reler == "sim",
                         rejulgar=a.rejulgar == "sim", restrito=a.restrito or None, config=config,
                         precos=precos, pratica=pratica, sal=sal, cadastro=cadastro)
    except tabelas_pessoas.ErroDoDestino as e:  # a mensagem é nossa: o rótulo da operação e os códigos do erro
        return {"falha": f"carga: ErroDoDestino: {e}"}
    except Exception as e:  # o texto pode trazer um valor de linha: só o tipo
        return {"falha": f"carga: {type(e).__name__}"}
    finally:
        os.environ.pop(VAR_TOKEN, None)
        if var_modelo is not None:
            os.environ.pop(var_modelo, None)
        credencial = None


def main(argv=None) -> int:
    a = argumentos(argv)
    from pyspark.sql import SparkSession  # só existe no Databricks
    spark = SparkSession.builder.getOrCreate()
    ler_segredo = None
    # o cofre só quando há pessoa a pseudonimizar (a prática ou o cadastro) ou a credencial do modelo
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
    """A entrada da tarefa. No sucesso, só retorna (na tarefa Python do job, até `sys.exit(0)` vira falha)."""
    codigo = main(argv)
    if codigo:
        raise SystemExit(codigo)


if __name__ == "__main__":
    executar()

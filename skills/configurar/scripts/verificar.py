"""A configuração e a verificação do módulo de pessoas (skill `configurar`, fase 5).

Três comandos, todos sem rede e sem segredo:
- `conferir --config <arquivo>`: confere o arquivo da configuração (`configuracao-pessoas/1`; o exemplo está em
  `assets/configuracao.exemplo.json`, e o de verdade fica fora do git, em `instalacao/local/`). Diz o que está errado e
  o que ainda está em aberto (`A_CONFIRMAR`). O valor que parece um segredo é recusado: o segredo vai ao cofre, gravado
  pelo admin num terminal à parte, e a configuração guarda só o nome da chave;
- `para-job --config <arquivo>`: a configuração do job (`job._config`), as variáveis e os parâmetros da implantação e
  o arquivo dos termos proibidos (passo 7). Com o schema, o cofre, a chave do sal ou o arquivo dos termos em aberto,
  não monta nada e sai com 2; com outro campo em aberto, monta e sai com 2;
- `verificar [--config <arquivo>] [--juiz sintetico|sessao|api] [--pasta <dir>]`: o fim da configuração. Lista as
  sessões de uma pessoa, mascara uma conversa e a julga. Sem fonte real ligada (a fase 3 traz o adaptador), roda no
  modo sintético: a fonte, a pessoa (`@exemplo.invalid`) e o juiz são de demonstração. No modo `sessao`, para depois
  do dossiê, e `fechar --pasta <dir>` consolida o que a sessão de quem opera escreveu.

Toda saída vem de `plataforma/pessoas/textos/<idioma>.json`, pela chave `idioma` da configuração. Sai com 0 quando
passa, 1 quando há erro e 2 quando falta algo que ainda é `A_CONFIRMAR`.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
PESSOAS = RAIZ / "plataforma" / "pessoas"
if str(PESSOAS) not in sys.path:
    sys.path.insert(0, str(PESSOAS))

import agregados  # noqa: E402
import cadastro  # noqa: E402
import contrato  # noqa: E402
import juiz_pessoas as jp  # noqa: E402
import mascara  # noqa: E402
import textos  # noqa: E402
from fontes import interface  # noqa: E402

ESQUEMA = "configuracao-pessoas/1"
EM_ABERTO = "A_CONFIRMAR"
MODOS_DO_MODELO = ("api", "sessao")
HORARIOS = ("PAUSED", "UNPAUSED")
GENERICO = "generico"
CAMPOS_DO_MAPEAMENTO = ("eventos", "sessao", "pessoa", "texto", "hora")
# os campos de texto de cada seção; `A_CONFIRMAR` é aceito e vai à lista do que está em aberto
TEXTOS_DA_SECAO = {
    "plataforma": ("perfil", "identidade_de_servico", "schema", "cofre", "chave_do_sal"),
    "telemetria": ("onde", "acesso", "adaptador"),
    "modelo": (),
    "cadastro": ("origem",),
    "mascara": ("lista_local",),
    "job": ("agenda",),
    "painel": ("onde",),
}
JUIZES = ("sintetico", "sessao", "api")
# os campos sem os quais o job não se implanta (o `para-job` não monta os parâmetros com um deles em aberto)
CAMPOS_DO_JOB = ("plataforma.schema", "plataforma.cofre", "plataforma.chave_do_sal", "mascara.arquivo_no_job")
# o arquivo dos termos proibidos que o job lê (`--termos-proibidos`); o mesmo esquema do ponto de entrada do job
ESQUEMA_TERMOS = "termos-proibidos/1"

# a demonstração: nada disto é dado de alguém
IDENTIDADE_DEMO = "pessoa-demo@exemplo.invalid"
SESSAO_DEMO = "sessao-demo-1"
SAL_DEMO = b"sal-de-demonstracao-da-verificacao"
FECHADAS_ATE = "2026-11-03T00:00:00Z"
SEM_SEGUNDA = "verificacao"


# ------------------------------------------------------------------------------------------------ a configuração

def ler(caminho) -> dict:
    return json.loads(Path(caminho).read_bytes().decode("utf-8"))


def idioma_de(config) -> str:
    v = config.get("idioma", textos.PADRAO) if isinstance(config, dict) else textos.PADRAO
    return v if v in textos.IDIOMAS else textos.PADRAO


def _parece_segredo(valor: str) -> bool:
    """O valor que a máscara troca por `[credencial]` (uma chave, um token, uma senha): o segredo nunca fica aqui."""
    return "[credencial]" in mascara.Mascara().texto(valor)


def _texto_ok(valor, campo: str, idioma: str, erros: list, abertos: list) -> None:
    if valor == EM_ABERTO:
        abertos.append(campo)
    elif not isinstance(valor, str) or not valor.strip():
        erros.append(textos.texto("configurar.erro.texto", idioma, campo=campo))
    elif _parece_segredo(valor):
        erros.append(textos.texto("configurar.erro.segredo", idioma, campo=campo))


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
    tel = secoes.get("telemetria")
    if tel is not None and tel.get("adaptador") == GENERICO:
        mapa = tel.get("mapeamento")
        if not isinstance(mapa, dict) or not all(isinstance(mapa.get(c), str) and mapa[c].strip()
                                                 for c in CAMPOS_DO_MAPEAMENTO):
            erros.append(textos.texto("configurar.erro.mapeamento", idioma, campos=", ".join(CAMPOS_DO_MAPEAMENTO)))
        else:
            for c in CAMPOS_DO_MAPEAMENTO:
                if _parece_segredo(mapa[c]):
                    erros.append(textos.texto("configurar.erro.segredo", idioma, campo=f"telemetria.mapeamento.{c}"))
    mod = secoes.get("modelo")
    if mod is not None:
        if mod.get("modo") not in MODOS_DO_MODELO:
            erros.append(textos.texto("configurar.erro.modelo_modo", idioma))
        elif mod["modo"] == "api":
            if not isinstance(mod.get("provedor"), str) or not mod["provedor"].strip():
                erros.append(textos.texto("configurar.erro.modelo_provedor", idioma))
            elif mod["provedor"] == EM_ABERTO:
                abertos.append("modelo.provedor")
            _texto_ok(mod.get("chave_da_credencial"), "modelo.chave_da_credencial", idioma, erros, abertos)
    cad = secoes.get("cadastro")
    if cad is not None:
        # crítica da fase 5: o job suprime só abaixo de `agregados.K`; o mínimo maior seria uma promessa que ele não
        # cumpre. Até o job ler o valor (fase 8), só o K passa
        k = cad.get("grupo_minimo")
        if isinstance(k, bool) or not isinstance(k, int) or k != agregados.K:
            erros.append(textos.texto("configurar.erro.grupo_minimo", idioma, k=agregados.K))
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
    if not isinstance(config.get("textos_individuais"), bool):
        erros.append(textos.texto("configurar.erro.textos_individuais", idioma))
    job = secoes.get("job")
    if job is not None and job.get("horario") not in HORARIOS:
        erros.append(textos.texto("configurar.erro.horario", idioma))
    return erros, sorted(abertos)


def do_job_em_aberto(config) -> list[str]:
    """Os campos em aberto sem os quais o job não se implanta: o schema, o cofre, a chave do sal e, com termos, o
    arquivo deles. Com um deles em aberto, o `para-job` não monta os parâmetros."""
    _, abertos = conferir_configuracao(config)
    return [c for c in abertos if c in CAMPOS_DO_JOB]


def _nome_do_schema(schema: str) -> tuple[str | None, str]:
    """(o nível de cima, o schema): a plataforma de dois níveis tem o nome `<nível de cima>.<schema>`."""
    cima, ponto, baixo = schema.partition(".")
    return (cima, baixo) if ponto else (None, schema)


def para_job(config) -> dict:
    """De uma configuração que passou em `conferir_configuracao`, sem campo do job em aberto (`do_job_em_aberto`):
    - `config`: as chaves do `job._config` (o idioma, os textos individuais e os termos da descoberta);
    - `variaveis`: as da implantação, fixas nela (o schema, os nomes do cofre e da chave do sal, o caminho do arquivo
      dos termos, os textos individuais, o idioma e o horário);
    - `parametros`: os mesmos valores, como o ponto de entrada do job os recebe;
    - `arquivo_dos_termos`: o caminho e o conteúdo (`termos-proibidos/1`) que o admin grava no lugar que o job lê,
      fora do git; nulo sem termos.
    Crítica da fase 5: antes, só o idioma e os textos individuais chegavam ao job."""
    plat, masc = config["plataforma"], config["mascara"]
    termos = list(masc["termos_proibidos"])
    job = {"idioma": config.get("idioma", textos.PADRAO), "textos_individuais": config["textos_individuais"]}
    if termos:
        job["descoberta"] = {"termos_proibidos": termos}
    cima, schema = _nome_do_schema(plat["schema"])
    arquivo = masc["arquivo_no_job"] if termos else ""
    variaveis = {**({"catalogo": cima} if cima else {}), "schema": schema, "segredo_escopo": plat["cofre"],
                 "segredo_sal": plat["chave_do_sal"], "termos_proibidos": arquivo,
                 "textos_individuais": "sim" if config["textos_individuais"] else "nao", "idioma": job["idioma"],
                 "horario": config["job"]["horario"]}
    parametros = []
    for nome in ("catalogo", "schema", "segredo_escopo", "segredo_sal", "termos_proibidos", "textos_individuais",
                 "idioma"):
        if nome in variaveis:
            parametros += ["--" + nome.replace("_", "-"), variaveis[nome]]
    return {"config": job, "variaveis": variaveis, "parametros": parametros, "horario": config["job"]["horario"],
            "arquivo_dos_termos": {"caminho": arquivo, "conteudo": {"esquema": ESQUEMA_TERMOS, "termos": termos}}
            if termos else None}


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


def verificar(config: dict | None = None, juiz: str = "sintetico", pasta: Path | None = None) -> tuple[int, list[str]]:
    """(código de saída, linhas). O modo sintético, de ponta a ponta: as sessões, a sonda do texto, a máscara e o
    juiz. Nada sai da máquina; a pasta de trabalho temporária sai no fim (no modo `sessao`, fica na `pasta`)."""
    if juiz not in JUIZES:
        raise ValueError(f"juiz: um de {', '.join(JUIZES)}")
    idioma = idioma_de(config or {})
    t = lambda chave, **v: textos.texto(chave, idioma, **v)  # noqa: E731
    saida = [t("verificar.titulo", modo=t("verificar.modo_sintetico"))]
    pessoas = cadastro.AdaptadorUmaPessoa(IDENTIDADE_DEMO).ler()
    ligacao = cadastro.Ligacao(pessoas)
    conversas, resumo = interface.coletar(FonteDemo(), None, ligacao, SAL_DEMO, None, FECHADAS_ATE)
    if not conversas:
        return 1, saida + [t("verificar.sem_sessao"), t("verificar.falhou", passo=1)]
    saida.append(t("verificar.sessoes", listadas=resumo["listadas"], coletadas=resumo["coletadas"]))
    c = conversas[0]
    linhas = c["linhas"]
    faltam = [t(lado) for lado, ok in (("verificar.lado_pessoa", any(jp.fala_da_pessoa(e) for e in linhas[1:])),
                                       ("verificar.lado_ia", any(jp.fala_do_assistente(e) for e in linhas[1:])))
              if not ok]
    if faltam:
        return 1, saida + [t("verificar.sonda_falta", lado=" e ".join(faltam)), t("verificar.falhou", passo=1)]
    saida.append(t("verificar.sonda_ok"))
    bruto = json.dumps(linhas, ensure_ascii=False).lower()
    trocas = sum((linhas[0].get("mascara") or {}).get("contagem", {}).values())
    if IDENTIDADE_DEMO in bruto or not trocas:
        return 1, saida + [t("verificar.mascara_falhou"), t("verificar.falhou", passo=2)]
    saida.append(t("verificar.mascara_ok", trocas=trocas))
    if juiz == "api":
        return 2, saida + [t("verificar.juiz_api")]
    temporaria = pasta is None
    pasta = Path(tempfile.mkdtemp(prefix="verificacao-")) if temporaria else Path(pasta)
    try:
        dossies = jp.preparar(linhas, pasta, 1, c["conversa_id"])
        if not dossies:
            return 1, saida + [t("verificar.juiz_sem_gatilho"), t("verificar.falhou", passo=3)]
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
            return 1, saida + [t("verificar.falhou", passo=3)]
        resultado = json.loads((pasta / jp.ARQ_RESULTADO).read_bytes().decode("utf-8"))
        saida.append(t("verificar.juiz_sintetico", dossies=len(dossies), ocorrencias=len(resultado["ocorrencias"])))
    finally:
        if temporaria:
            shutil.rmtree(pasta, ignore_errors=True)
    saida += [t("verificar.grupo_minimo", pessoas=len(pessoas), k=agregados.K), t("verificar.ok")]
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
    f = sub.add_parser("fechar")
    f.add_argument("--pasta", required=True)
    f.add_argument("--config")
    a = p.parse_args(argv)
    config = ler(a.config) if getattr(a, "config", None) else None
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
            print(textos.texto("configurar.para_job", idioma))
            print(json.dumps(para_job(config), ensure_ascii=False, indent=1))
            if abertos:
                print(textos.texto("configurar.em_aberto", idioma, campos=", ".join(abertos)))
            return 2 if abertos else 0
        print(textos.texto("configurar.config_ok", idioma))
        print(textos.texto("configurar.em_aberto", idioma, campos=", ".join(abertos)) if abertos
              else textos.texto("configurar.nada_em_aberto", idioma))
        return 2 if abertos else 0
    if a.comando == "verificar":
        if a.real:
            print(textos.texto("verificar.real_a_confirmar", idioma))
            return 2
        codigo, linhas = verificar(config, a.juiz, Path(a.pasta) if a.pasta else None)
    else:
        codigo, linhas = fechar(Path(a.pasta), config)
    for linha in linhas:
        print(linha)
    return codigo


if __name__ == "__main__":
    sys.exit(main())

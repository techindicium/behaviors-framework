"""A camada semântica das tabelas de pessoas (M26, frente 1c; D64, D-P23): lê os três arquivos de `semantica/`, no
formato `semantica/1`, e confere que cada tabela de `tabelas_pessoas.TABELAS` está descrita por inteiro.

- `individuais.json`: as tabelas com uma linha por pessoa ou por ato dela (`person`, `judged_conversation`,
  `person_behavior_observation`, `person_level`);
- `agregados.json`: as tabelas sem pessoa: `behavior_catalog` e os quatro agregados da empresa;
- `controle.json`: as cinco tabelas de controle (a carga, as recusadas, o registro da exclusão, o do acesso individual
  e o custo);
- `descoberta.json`: o que o time de enablement lê da descoberta (`new_behavior` e `new_behavior_variation`, que
  desde a junção de 2026-11-25 tem a descrição e a contagem de cada variação, a única daqui com medida e com o `en`
  preenchido). A `new_behavior_observation`, individual, fica em `individuais.json` (E1 da 7a na 3e).

O formato é o de `plataforma/tabelas/semantica.json` (descrição, grão, chave, relações, dimensões e cada coluna com
descrição, formato, valores fechados e de onde vem; textos em `pt` e `en`; a coluna que é medida leva `"medida": true`
e o `nao_mede`, D-P17), escrito de novo aqui: o módulo não importa
de `plataforma/tabelas/` (D-P23). Os adaptadores montam os comentários por `comentario_da_peca` e
`comentario_da_coluna`; nada da semântica fica escrito só no SQL de um adaptador.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

PASTA = Path(__file__).resolve().parent / "semantica"
ARQUIVOS = ("individuais.json", "agregados.json", "controle.json", "descoberta.json")
FORMATO = "semantica/1"
IDIOMA = "pt"
CARDINALIDADES = ("1:1", "N:1", "1:N")
# D-P17: toda medida diz que não é nenhuma destas três coisas (no `nao_mede` da coluna, que vai ao comentário)
NAO_MEDE = ("proficiência testada", "desempenho", "valor de negócio")


def carregar(pasta: Path = PASTA) -> dict:
    """{"pecas": {nome: peça}, "arquivo_da_peca": {nome: arquivo}, "versao"}: os três arquivos juntos. A versão (16
    hexadecimais) muda quando um deles muda."""
    pecas, de_onde, h = {}, {}, hashlib.sha256()
    for nome in ARQUIVOS:
        texto = (Path(pasta) / nome).read_text(encoding="utf-8").replace("\r\n", "\n")
        dado = json.loads(texto)
        if dado.get("formato") != FORMATO:
            raise ValueError(f"{nome} fora do formato {FORMATO}")
        for p, v in dado.get("pecas", {}).items():
            if p in pecas:
                raise ValueError(f"a peça {p} está em dois arquivos")
            pecas[p], de_onde[p] = v, nome
        h.update(texto.encode("utf-8") + b"\0")
    return {"pecas": pecas, "arquivo_da_peca": de_onde, "versao": h.hexdigest()[:16]}


def texto(t: dict | None, idioma: str = IDIOMA) -> str:
    return (t or {}).get(idioma) or ""


def _limpo(t: str) -> str:
    """Texto seguro dentro de um literal SQL: sem aspa simples, barra invertida nem quebra de linha."""
    return re.sub(r"\s+", " ", t.replace("'", "’").replace("\\", "/")).strip()


def comentario_da_peca(sem: dict, nome: str) -> str:
    p = sem["pecas"][nome]
    partes = [texto(p["descricao"]), "Grão: " + texto(p["grao"]), "Chave: " + ", ".join(p["chave"]) + "."]
    for r in p.get("relacoes", []):
        descritiva = ", sem restrição" if r.get("so_descritiva") else ""
        partes.append(f"Liga a {r['peca']} por {', '.join(r['colunas'])} ({r['cardinalidade']}{descritiva}).")
    if p.get("dimensoes"):
        partes.append("Dimensões: " + ", ".join(p["dimensoes"]) + ".")
    return _limpo(" ".join(partes))


def comentario_da_coluna(sem: dict, nome: str, coluna: str) -> str:
    c = sem["pecas"][nome]["colunas"][coluna]
    partes = [texto(c["descricao"]), f"Formato: {c['formato']}."]
    if c.get("valores"):
        partes.append("Valores: " + ", ".join(c["valores"]) + ".")
    partes.append(f"De onde vem: {c['de_onde']}.")
    if c.get("medida"):
        partes.append("Não mede: " + texto(c.get("nao_mede")))
    return _limpo(" ".join(partes))


def conferir(tabelas: dict, sem: dict | None = None, grupos: dict | None = None) -> list[str]:
    """Os erros da semântica contra as tabelas (`{lógico: (colunas, chave)}`); vazia quando passa. Cobra a
    descrição, o grão, a chave igual à da tabela, as relações (toda relação aponta para uma peça que existe na fase e
    para colunas dela), as dimensões entre as colunas e cada coluna, sem sobra nem falta. Com `grupos`
    ({arquivo: [lógicos]}), cobra também que cada tabela esteja no arquivo certo."""
    sem = sem or carregar()
    pecas, erros = sem["pecas"], []
    for nome in sorted(set(pecas) - set(tabelas)):
        erros.append(f"{nome}: peça sem tabela")
    for nome, (colunas, chave) in tabelas.items():
        p = pecas.get(nome)
        if p is None:
            erros.append(f"{nome}: tabela sem semântica")
            continue
        if p.get("tipo") != "tabela":
            erros.append(f"{nome}: tipo deve ser tabela")
        for campo in ("descricao", "grao"):
            if not texto(p.get(campo)):
                erros.append(f"{nome}: falta {campo}")
        if tuple(p.get("chave") or ()) != tuple(chave):
            erros.append(f"{nome}: a chave não é a da tabela")
        nomes = [c for c, _ in colunas]
        cols = p.get("colunas") or {}
        if list(cols) != nomes:
            erros.append(f"{nome}: as colunas não são as da tabela, na mesma ordem")
        for c, d in cols.items():
            if not texto(d.get("descricao")) or not d.get("formato") or not d.get("de_onde"):
                erros.append(f"{nome}.{c}: falta descrição, formato ou de onde vem")
            if d.get("medida") not in (None, True):
                erros.append(f"{nome}.{c}: medida só aceita true")
            elif d.get("medida") and not all(t in texto(d.get("nao_mede")).lower() for t in NAO_MEDE):
                erros.append(f"{nome}.{c}: a medida não diz o que não mede (D-P17)")
        for dim in p.get("dimensoes", []):
            if dim not in nomes:
                erros.append(f"{nome}: a dimensão {dim} não é coluna")
        for r in p.get("relacoes", []):
            alvo = r.get("peca")
            if alvo not in pecas or alvo not in tabelas:
                erros.append(f"{nome}: relação com {alvo}, que não existe na fase")
                continue
            if r.get("cardinalidade") not in CARDINALIDADES:
                erros.append(f"{nome}: cardinalidade fora da lista na relação com {alvo}")
            if any(c not in nomes for c in r.get("colunas", [])) or not r.get("colunas"):
                erros.append(f"{nome}: a relação com {alvo} usa coluna que não existe")
            if [c for c in r.get("colunas_da_peca", [])] and any(
                    c not in [x for x, _ in tabelas[alvo][0]] for c in r["colunas_da_peca"]):
                erros.append(f"{nome}: a relação com {alvo} aponta coluna que não existe lá")
            # a relação que vira FK cita a chave inteira do destino, na ordem, com os mesmos tipos (a plataforma recusa
            # a FK que não bate com a PK: retorno da segunda rodada na plataforma); a que não cita é só descritiva
            if r.get("so_descritiva") not in (None, True):
                erros.append(f"{nome}: so_descritiva da relação com {alvo} só aceita true")
            elif not r.get("so_descritiva"):
                tipos, tipos_alvo = dict(colunas), dict(tabelas[alvo][0])
                if (tuple(r.get("colunas_da_peca", [])) != tuple(tabelas[alvo][1])
                        or len(r.get("colunas", [])) != len(r.get("colunas_da_peca", []))
                        or any(tipos.get(c) != tipos_alvo.get(d) for c, d in zip(r["colunas"], r["colunas_da_peca"]))):
                    erros.append(f"{nome}: a relação com {alvo} não cita a chave de {alvo} (marque so_descritiva)")
    for arquivo, logicos in (grupos or {}).items():
        for nome in logicos:
            if sem["arquivo_da_peca"].get(nome) not in (None, arquivo):
                erros.append(f"{nome}: deveria estar em {arquivo}")
    return erros

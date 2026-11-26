"""Generic adapter guided by a mapping: the telemetry in JSON or JSONL files in a folder (framework phase 3).

A new destination is solved with configuration, with no new program. The mapping (`mapeamento-telemetria/1`, a JSON
that the Installation configuration gives; the format is in `plataforma/pessoas/FORMATO.md`, "O mapeamento da
telemetria") states:
- **where the events are:** the folder (`origem.pasta`, or the `pasta` parameter) and the file pattern
  (`origem.arquivos`, default `*.jsonl`); `.jsonl` and `.ndjson` are one object per line, `.json` is a single value (or
  one object per line, as a collector's file exporter writes). With `lista`, the list of events is at that path inside
  each object;
- **which field is what** (`campos`), each a path with `/` between the keys (`attributes/session.id`):
  - `sessao`, `hora` and `pessoa` (a path or a list; the first one present is the record's) are required;
  - either `papel` (with `papeis`: `{pessoa: [...], ia: [...], ferramenta: [...]}`, the field values for each role)
    or `evento` (the event name already as the Claude telemetry states it: `user_prompt`, `assistant_response`...);
  - optional: `texto`, `ferramenta`, `entrada`, `saida`, `sucesso`, `sequencia`, `superficie`, `atributos` (an object
    passed whole to the record attributes) and `extras` (`{atributo: caminho}`, for example `tool_use_id`);
- **the time** (`hora`): `iso` (ISO 8601 with time zone; the default), `unix_s`, `unix_ms` or `unix_ns`;
- **the surface** (`superficie`): `{fixa: code}` or `{valores: {<valor do campo>: code|cowork}}`.

The role becomes the event the core (`telemetria.montar`) understands: the person is `user_prompt` (the text in
`prompt`), the AI is `assistant_response` (in `response`), the tool is `tool_result` (the name in `tool_name`, the
input in `tool_input`, the output in `output`, the success in `success`). A role outside the list becomes `outro`,
which the core counts and leaves out.

Rules:
- it only reads the given folder, and only its files with the extensions above (anything pointing outside the folder
  brings the reading down); it reads no credential, writes nothing, prints nothing;
- the files are read once per object (one load) and stay in its memory: the listing returns only the sessions of the
  requested identity (the registry filter), and the fetch only the requested session;
- a record without a session belongs to another signal and stays out; a record with a session and no readable time
  fails loudly;
- no error message carries a field value: only the file and the line.
"""

from __future__ import annotations

import fnmatch
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from ..interface import (SUPERFICIES, ErroDeFonte, Fonte, RespostaForaDoFormato, chave_de_identidade, hora_iso,
                         ler_hora)

ESQUEMA = "mapeamento-telemetria/1"
EXTENSOES = (".jsonl", ".ndjson", ".json")
FORMATOS_DE_HORA = ("iso", "unix_s", "unix_ms", "unix_ns")
PAPEIS = ("pessoa", "ia", "ferramenta")
CHAVES = ("esquema", "descricao", "origem", "lista", "campos", "papeis", "hora", "superficie")
CAMPOS = ("sessao", "pessoa", "hora", "papel", "evento", "texto", "ferramenta", "entrada", "saida", "sucesso",
          "sequencia", "superficie", "atributos", "extras")
OBRIGATORIOS = ("sessao", "pessoa", "hora")
# the role → (the core event, the text attribute)
EVENTO_DO_PAPEL = {"pessoa": ("user_prompt", "prompt"), "ia": ("assistant_response", "response"),
                   "ferramenta": ("tool_result", "output")}
OUTRO = "outro"
_ATRIBUTO = re.compile(r"[A-Za-z_][A-Za-z0-9_.]{0,63}")
_DIVISOR = {"unix_s": 1, "unix_ms": 1_000, "unix_ns": 1_000_000_000}


class MapeamentoRecusado(ValueError):
    """The mapping cannot be used as it is. The message states the key, never an event value."""


def _caminho(valor, onde: str) -> tuple:
    if isinstance(valor, str) and valor.strip():
        partes = tuple(valor.split("/"))
    elif isinstance(valor, list) and valor and all(isinstance(p, str) for p in valor):
        partes = tuple(valor)
    else:
        raise MapeamentoRecusado(f"{onde}: o caminho é um texto com / entre as chaves, ou uma lista de chaves")
    if any(not p for p in partes):
        raise MapeamentoRecusado(f"{onde}: caminho com chave vazia")
    return partes


def conferir_mapeamento(m) -> dict:
    """The checked and normalized mapping (the paths as tuples). Outside the format, `MapeamentoRecusado`."""
    if not isinstance(m, dict) or m.get("esquema") != ESQUEMA:
        raise MapeamentoRecusado(f"o mapeamento precisa de esquema {ESQUEMA}")
    fora = sorted(set(m) - set(CHAVES))
    if fora:
        raise MapeamentoRecusado(f"chave fora do formato: {', '.join(fora)}")
    origem = m.get("origem") or {}
    if not isinstance(origem, dict) or set(origem) - {"pasta", "arquivos"}:
        raise MapeamentoRecusado("origem: só pasta e arquivos")
    padrao = origem.get("arquivos", "*.jsonl")
    if not isinstance(padrao, str) or not padrao or ".." in padrao or padrao.startswith(("/", "\\")) \
            or ":" in padrao:
        raise MapeamentoRecusado("origem.arquivos: um padrão relativo à pasta, sem ..")
    if origem.get("pasta") is not None and not (isinstance(origem["pasta"], str) and origem["pasta"].strip()):
        raise MapeamentoRecusado("origem.pasta: um caminho")
    campos = m.get("campos")
    if not isinstance(campos, dict):
        raise MapeamentoRecusado("falta campos")
    fora = sorted(set(campos) - set(CAMPOS))
    if fora:
        raise MapeamentoRecusado(f"campos fora do formato: {', '.join(fora)}")
    falta = [c for c in OBRIGATORIOS if not campos.get(c)]
    if falta:
        raise MapeamentoRecusado(f"campos: falta {', '.join(falta)}")
    if bool(campos.get("papel")) == bool(campos.get("evento")):
        raise MapeamentoRecusado("campos: diga o papel (com papeis) ou o evento, um dos dois")
    norm = {}
    for c in CAMPOS:
        v = campos.get(c)
        if v is None or c == "extras":
            continue
        if c == "pessoa":  # one path, or a list of paths (each with / between the keys)
            lista = v if isinstance(v, list) else [v]
            if not lista or not all(isinstance(x, str) for x in lista):
                raise MapeamentoRecusado("campos.pessoa: um caminho, ou uma lista de caminhos")
            norm[c] = tuple(_caminho(x, f"campos.pessoa[{i}]") for i, x in enumerate(lista))
        else:
            norm[c] = _caminho(v, f"campos.{c}")
    extras = campos.get("extras") or {}
    if not isinstance(extras, dict) or not all(isinstance(k, str) and _ATRIBUTO.fullmatch(k) for k in extras):
        raise MapeamentoRecusado("campos.extras: {atributo: caminho}")
    norm["extras"] = {k: _caminho(v, f"campos.extras.{k}") for k, v in extras.items()}
    papeis = {}
    if campos.get("papel"):
        bruto = m.get("papeis")
        if not isinstance(bruto, dict) or not bruto or set(bruto) - set(PAPEIS):
            raise MapeamentoRecusado(f"papeis: {{{', '.join(PAPEIS)}}}, cada um uma lista de valores do campo")
        for papel, valores in bruto.items():
            if not isinstance(valores, list) or not valores or not all(isinstance(x, str) for x in valores):
                raise MapeamentoRecusado(f"papeis.{papel}: uma lista de textos")
            for x in valores:
                if x in papeis:
                    raise MapeamentoRecusado("papeis: o mesmo valor em dois papéis")
                papeis[x] = papel
    hora = m.get("hora", "iso")
    if hora not in FORMATOS_DE_HORA:
        raise MapeamentoRecusado(f"hora: uma de {', '.join(FORMATOS_DE_HORA)}")
    sup = m.get("superficie") or {}
    if not isinstance(sup, dict) or set(sup) - {"fixa", "valores"} or (sup.get("fixa") is not None
                                                                     and sup["fixa"] not in SUPERFICIES):
        raise MapeamentoRecusado(f"superficie: {{fixa}} ou {{valores}}, com valores de {SUPERFICIES}")
    valores = sup.get("valores") or {}
    if not isinstance(valores, dict) or any(v not in SUPERFICIES for v in valores.values()):
        raise MapeamentoRecusado(f"superficie.valores: cada valor um de {SUPERFICIES}")
    if valores and "superficie" not in norm:
        raise MapeamentoRecusado("superficie.valores pede campos.superficie")
    lista = _caminho(m["lista"], "lista") if m.get("lista") is not None else None
    return {"pasta": origem.get("pasta"), "arquivos": padrao, "lista": lista, "campos": norm, "papeis": papeis,
            "hora": hora, "superficie_fixa": sup.get("fixa"), "superficie_valores": dict(valores)}


def pegar(obj, caminho: tuple):
    """The value at the path, or None. A numeric key at a level that is a list is the index."""
    atual = obj
    for parte in caminho:
        if isinstance(atual, dict):
            atual = atual.get(parte)
        elif isinstance(atual, list) and parte.isdigit() and int(parte) < len(atual):
            atual = atual[int(parte)]
        else:
            return None
        if atual is None:
            return None
    return atual


def hora_de(valor, formato: str, onde: str) -> datetime:
    """The record time, in UTC. Outside the format, `RespostaForaDoFormato` (without the value)."""
    try:
        if formato == "iso":
            return ler_hora(valor, onde)
        if isinstance(valor, bool):
            raise ValueError
        numero = int(valor) if isinstance(valor, str) and valor.strip().isdigit() else valor
        if not isinstance(numero, (int, float)):
            raise ValueError
        return datetime.fromtimestamp(numero / _DIVISOR[formato], tz=timezone.utc)
    except (ValueError, OverflowError, OSError):
        raise RespostaForaDoFormato(f"{onde}: hora fora do formato {formato}") from None


def _texto_de(v):
    if v is None or isinstance(v, str):
        return v
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


class Adaptador(Fonte):
    nome = "generico"

    def __init__(self, mapeamento, pasta=None):
        self.mapa = conferir_mapeamento(mapeamento)
        pasta = pasta or self.mapa["pasta"]
        if not isinstance(pasta, str) and not isinstance(pasta, Path):
            raise MapeamentoRecusado("falta a pasta dos eventos (origem.pasta, ou o parâmetro pasta)")
        self.pasta = Path(pasta)
        self._lidos = None

    def __repr__(self) -> str:
        return f"Adaptador({self.nome})"

    # ------------------------------------------------------------------------------------------ reading

    def _arquivos(self) -> list:
        if not self.pasta.is_dir():
            raise ErroDeFonte("a pasta dos eventos não existe ou não é uma pasta")
        raiz = self.pasta.resolve()
        achados = []
        for p in sorted(self.pasta.rglob("*") if "/" in self.mapa["arquivos"] else self.pasta.iterdir()):
            rel = p.relative_to(self.pasta).as_posix()
            if not fnmatch.fnmatch(rel, self.mapa["arquivos"]) or not p.is_file() \
                    or p.suffix.lower() not in EXTENSOES:
                continue
            if raiz not in p.resolve().parents:
                raise ErroDeFonte("um arquivo da pasta dos eventos aponta para fora dela")
            achados.append((p, rel))
        return achados

    @staticmethod
    def _valores_do_arquivo(p: Path, rel: str):
        """(object, ref) of each JSON value in the file."""
        try:
            texto = p.read_bytes().decode("utf-8-sig")
        except UnicodeDecodeError:
            raise RespostaForaDoFormato(f"{rel}: não é UTF-8") from None
        if p.suffix.lower() == ".json":
            try:
                yield json.loads(texto), f"{rel}:1"
                return
            except ValueError:
                pass  # one object per line, as the file exporter writes
        for n, linha in enumerate(texto.splitlines(), 1):
            if not linha.strip():
                continue
            try:
                yield json.loads(linha), f"{rel}:{n}"
            except ValueError:
                raise RespostaForaDoFormato(f"{rel}:{n}: a linha não é JSON") from None

    def itens(self, obj, ref: str):
        """(event, ref) of each event in a JSON value of the file. The adapter for a format of its own replaces this."""
        if self.mapa["lista"] is not None:
            obj = pegar(obj, self.mapa["lista"])
            if obj is None:
                return
            if not isinstance(obj, list):
                raise RespostaForaDoFormato(f"{ref}: o caminho da lista não é uma lista")
        if isinstance(obj, list):
            for i, item in enumerate(obj, 1):
                yield item, f"{ref}:{i}"
        else:
            yield obj, ref

    def _todos(self) -> list:
        if self._lidos is None:
            lidos = []
            for p, rel in self._arquivos():
                for obj, ref in self._valores_do_arquivo(p, rel):
                    for item, r in self.itens(obj, ref):
                        if isinstance(item, dict):
                            normal = self._normalizar(item, r)
                            if normal is not None:
                                lidos.append(normal)
            self._lidos = lidos
        return self._lidos

    def _normalizar(self, item: dict, ref: str):
        c = self.mapa["campos"]
        sessao = pegar(item, c["sessao"])
        if sessao is None or (isinstance(sessao, str) and not sessao.strip()):
            return None  # another signal (metric, log without a session): stays out
        if not isinstance(sessao, (str, int)) or isinstance(sessao, bool):
            raise RespostaForaDoFormato(f"{ref}: a sessão não é um texto")
        sessao = str(sessao).strip()
        em = hora_de(pegar(item, c["hora"]), self.mapa["hora"], ref)
        identidades = tuple(v if isinstance(v, str) and v.strip() else None
                            for v in (pegar(item, cp) for cp in c["pessoa"]))
        atributos = {}
        if "atributos" in c:
            base = pegar(item, c["atributos"])
            if base is not None and not isinstance(base, dict):
                raise RespostaForaDoFormato(f"{ref}: os atributos não são um objeto")
            atributos.update(base or {})
        texto = pegar(item, c["texto"]) if "texto" in c else None
        if "papel" in c:
            papel = self.mapa["papeis"].get(_texto_de(pegar(item, c["papel"])) or "")
            evento, campo_texto = EVENTO_DO_PAPEL[papel] if papel else (OUTRO, None)
        else:
            evento = pegar(item, c["evento"])
            if not isinstance(evento, str) or not evento.strip():
                evento = OUTRO
            nome = evento.rsplit(".", 1)[-1]
            campo_texto = dict((e, a) for e, a in EVENTO_DO_PAPEL.values()).get(nome)
        if texto is not None and campo_texto:
            atributos[campo_texto] = _texto_de(texto)
        if evento.rsplit(".", 1)[-1] == "tool_result":
            for campo, atributo in (("ferramenta", "tool_name"), ("entrada", "tool_input"), ("saida", "output"),
                                    ("sucesso", "success")):
                if campo in c:
                    v = pegar(item, c[campo])
                    if v is not None:
                        atributos[atributo] = (str(v).lower() if isinstance(v, bool) else
                                               v if campo == "sucesso" else _texto_de(v))
        for atributo, cp in c["extras"].items():
            v = pegar(item, cp)
            if v is not None:
                atributos[atributo] = v
        seq = pegar(item, c["sequencia"]) if "sequencia" in c else None
        if isinstance(seq, str) and seq.strip().isdigit():
            seq = int(seq.strip())
        if isinstance(seq, bool) or not isinstance(seq, int):
            seq = None
        sup = self.mapa["superficie_fixa"]
        if sup is None and "superficie" in c:
            sup = self.mapa["superficie_valores"].get(_texto_de(pegar(item, c["superficie"])) or "")
        registro = {"evento": evento, "em": hora_iso_fina(em), "atributos": atributos, "ref": ref, "sessao": sessao,
                    "sequencia": seq}
        return {"sessao": sessao, "em": em, "identidades": identidades, "superficie": sup, "registro": registro}

    # ------------------------------------------------------------------------------------------ the operations

    @staticmethod
    def _um_dono_so(rs: list) -> bool:
        """Whether the session records belong to a single person, looking at all person fields together (phase 7
        review; before, field by field):
        - each field has at most one value;
        - the records with a person are linked by a value in common in the same field (the e-mail in one, the e-mail
          and the account in another): two groups with no link (person A in `user.email` and B only in `enduser.id`)
          are two people;
        - the person's words with no person field at all cannot be attributed: the session does not have a single owner.
        A record with no person that is not the person's words (the AI answer, the tool, the cost) stays in the
        session: that is how most exports write the answer, and it does not carry another person's text."""
        por_campo: dict = {}
        grupos: list[set] = []  # each group: the (field, key) pairs that are linked
        for r in rs:
            nos = {(i, chave_de_identidade(v)) for i, v in enumerate(r["identidades"]) if v is not None}
            if not nos:
                if r["registro"]["evento"].rsplit(".", 1)[-1] == EVENTO_DO_PAPEL["pessoa"][0]:
                    return False
                continue
            for i, k in nos:
                por_campo.setdefault(i, set()).add(k)
            juntos = [g for g in grupos if g & nos]
            for g in juntos:
                grupos.remove(g)
                nos |= g
            grupos.append(nos)
        return all(len(v) <= 1 for v in por_campo.values()) and len(grupos) <= 1

    def listar_sessoes_do_usuario(self, identidade, inicio, fim) -> list:
        """The sessions of the identity with records in the window. The owner is the record value; a session that does
        not belong to a single person (`_um_dono_so`: two values in a field, two people in different fields with no
        link, or the person's words with no person field) comes out with a null `identidade` (the core leaves it out)."""
        alvo = chave_de_identidade(identidade)
        if alvo is None:
            return []
        ini, fi = ler_hora(inicio, "início da janela"), ler_hora(fim, "fim da janela")
        por_sessao: dict = {}
        for r in self._todos():
            por_sessao.setdefault(r["sessao"], []).append(r)
        saida = []
        for sessao, rs in sorted(por_sessao.items()):
            donos = [dict() for _ in self.mapa["campos"]["pessoa"]]  # field → {key: value as it came}
            for r in rs:
                for i, v in enumerate(r["identidades"]):
                    if v is not None:
                        donos[i].setdefault(chave_de_identidade(v), v.strip())
            casou = [i for i, d in enumerate(donos) if alvo in d]
            if not casou or not any(ini <= r["em"] <= fi for r in rs):
                continue
            dono = donos[casou[0]][alvo] if self._um_dono_so(rs) else None
            sups = {r["superficie"] for r in rs if r["superficie"]}
            horas = [r["em"] for r in rs]
            saida.append({"sessao": sessao, "identidade": dono, "superficie": next(iter(sups)) if len(sups) == 1
                          else None, "inicio": hora_iso(min(horas)), "fim": hora_iso(max(horas))})
        return saida

    def buscar_registros(self, sessao_claude, inicio, fim, superficie) -> list:
        """The records of the requested session (the core checks the window and the session of each one)."""
        return [dict(r["registro"]) for r in self._todos() if r["sessao"] == sessao_claude]

    def listar_registros_por_evento(self, evento, inicio, fim) -> list:
        """The records of one event, from all sessions, in the window (for `uso.chamadas_de_skill`)."""
        ini, fi = ler_hora(inicio, "início da janela"), ler_hora(fim, "fim da janela")
        nome = str(evento).rsplit(".", 1)[-1]
        return [dict(r["registro"]) for r in self._todos()
                if r["registro"]["evento"].rsplit(".", 1)[-1] == nome and ini <= r["em"] <= fi]


def hora_iso_fina(d: datetime) -> str:
    """ISO 8601 in UTC with milliseconds: the order of events within the same second is not lost."""
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{d.microsecond // 1000:03d}Z"

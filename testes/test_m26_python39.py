"""Guarda do piso do Python (3.9): o f-string que o 3.12 aceita e as versões antigas recusam.

A carga da prática caiu no serverless da plataforma de dados (Python abaixo do 3.12) com "f-string expression part
cannot include a backslash", e a suíte local, no 3.12 ou mais novo, não pegou. Este teste lê cada `.py` de
plataforma/, medidor/ e referencias/ (D119: as pastas deste repositório) com `ast` e recusa, na expressão de um
f-string:
- a barra invertida;
- a aspa do próprio f-string (o f-string aninhado com a mesma aspa);
- o comentário (`#`) e a quebra de linha num f-string de aspa simples.
"""

from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PASTAS = ("plataforma", "medidor", "referencias", "skills")


def _aspa(segmento: str) -> tuple[str, bool]:
    """(a aspa, se é tripla) de um f-string, pelo texto dele (o prefixo vem antes da aspa)."""
    resto = segmento.lstrip("rRfFbBuU")
    tripla = resto[:3] in ('"""', "'''")
    return (resto[:3] if tripla else resto[:1]), tripla


def problemas(arquivo: Path) -> list[str]:
    fonte = arquivo.read_bytes().decode("utf-8")
    try:
        arvore = ast.parse(fonte)
    except SyntaxError as e:
        return [f"{arquivo.relative_to(RAIZ).as_posix()}:{e.lineno}: não compila ({e.msg})"]
    achados = []
    for no in ast.walk(arvore):
        if not isinstance(no, ast.JoinedStr):
            continue
        inteiro = ast.get_source_segment(fonte, no)
        if not inteiro or inteiro[0] not in "rRfFbBuU\"'":
            continue  # parte de uma concatenação implícita: o segmento não começa no f-string
        aspa, tripla = _aspa(inteiro)
        for valor in (v for v in ast.walk(no) if isinstance(v, ast.FormattedValue)):
            expr = ast.get_source_segment(fonte, valor.value) or ""
            onde = f"{arquivo.relative_to(RAIZ).as_posix()}:{valor.value.lineno}"
            if "\\" in expr:
                achados.append(f"{onde}: barra invertida na expressão do f-string")
            if aspa in expr:
                achados.append(f"{onde}: a aspa do f-string dentro da expressão")
            if "#" in expr and not any(q in expr for q in "\"'"):
                achados.append(f"{onde}: comentário na expressão do f-string")
            if not tripla and "\n" in expr:
                achados.append(f"{onde}: quebra de linha na expressão de um f-string de aspa simples")
    return achados


class PisoDoPython(unittest.TestCase):
    @unittest.skipIf(sys.version_info < (3, 12), "as posições dentro do f-string só são exatas a partir do 3.12")
    def test_nenhum_f_string_que_so_o_312_aceita(self):
        achados = []
        for pasta in PASTAS:
            for arquivo in sorted((RAIZ / pasta).rglob("*.py")):
                if "__pycache__" not in arquivo.parts:
                    achados += problemas(arquivo)
        self.assertEqual(achados, [])

    @unittest.skipIf(sys.version_info < (3, 12), "as posições dentro do f-string só são exatas a partir do 3.12")
    def test_a_guarda_pega_os_casos(self):
        """O outro lado: cada forma recusada é achada, e a forma certa passa."""
        import tempfile
        casos = {
            "barra": 'x = 1\ny = f"{chr(92) + str(x)}"\nz = rf"{x.replace(chr(92), r\'\\s\')}"\n',
            "aspa": 'x = {"a": 1}\ny = f"{x["a"]}"\n',
            "certo": 'x = 1\nespaco = r"\\s+"\ny = rf"(?<![\\w]){x}{espaco}"\n',
        }
        with tempfile.TemporaryDirectory(dir=RAIZ / "testes") as d:
            achados = {}
            for nome, texto in casos.items():
                p = Path(d) / f"{nome}.py"
                p.write_bytes(texto.encode("utf-8"))
                achados[nome] = problemas(p)
        self.assertTrue(any("barra invertida" in a for a in achados["barra"]), achados["barra"])
        self.assertTrue(any("aspa do f-string" in a for a in achados["aspa"]), achados["aspa"])
        self.assertEqual(achados["certo"], [])


if __name__ == "__main__":
    unittest.main()

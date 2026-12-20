"""Reduz à entidade um arquivo que precisa de biblioteca de fabricante.

As bibliotecas de simulação do fabricante da FPGA (`altera_mf`) vêm com
o Quartus e não estão na imagem do toolchain. Um arquivo que cita uma
delas é analisado só com a declaração da entidade, que é tudo de que o
componente precisa. As linhas que citam a biblioteca são comentadas e
tudo o que vem depois do fim da entidade é apagado, de modo que os
números de linha continuam os do arquivo original.
"""

import re
from pathlib import Path

STANDARD_LIBRARIES = frozenset({"ieee", "std", "work"})
_LIBRARY = re.compile(r"^\s*library\s+(\w+)\s*;", re.IGNORECASE | re.MULTILINE)
_ENTITY_END = re.compile(
    r"^\s*end(\s+entity)?(\s+\w+)?\s*;", re.IGNORECASE | re.MULTILINE
)
_ENTITY_START = re.compile(r"^\s*entity\s+\w+\s+is\b", re.IGNORECASE | re.M)


def needs_vendor_library(text: str) -> bool:
    """Diz se o texto cita uma biblioteca de fabricante."""
    names = {match.group(1).lower() for match in _LIBRARY.finditer(text)}
    return bool(names - STANDARD_LIBRARIES)


def _comment_vendor(line: str) -> str:
    """Comenta a linha que cita uma biblioteca de fabricante."""
    match = re.match(r"^\s*(library|use)\s+(\w+)", line, re.IGNORECASE)
    if match and match.group(2).lower() not in STANDARD_LIBRARIES:
        return "-- " + line
    return line


def entity_only(text: str) -> str:
    """Mantém as cláusulas de contexto e a declaração da entidade.

    Parameters
    ----------
    text : str
        O código-fonte VHDL.

    Returns
    -------
    str
        O código com as linhas de biblioteca de fabricante comentadas e
        o texto depois da entidade apagado, com o mesmo número de
        linhas.
    """
    start = _ENTITY_START.search(text)
    end = _ENTITY_END.search(text, start.end()) if start else None
    keep = text if end is None else text[: end.end()]
    rest = "" if end is None else text[end.end() :]
    lines = [_comment_vendor(line) for line in keep.split("\n")]
    return "\n".join(lines) + re.sub(r"[^\n]", "", rest)


def write_stub(source: Path, target: Path) -> None:
    """Grava a versão só com a entidade de um arquivo.

    Parameters
    ----------
    source : Path
        O arquivo original.
    target : Path
        Onde o arquivo reduzido é gravado.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(entity_only(source.read_text()))

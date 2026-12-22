"""Testes da ordem das extensões nomeadas no isa_string, como a seção de nomenclatura da especificação."""

import re

from support import check, check_equal

from riscv_tools.extensions import TABLE
from riscv_tools.extensions.vhdl import constant_of, isa_string_lines

_NAMED = re.compile(r'add_if\(\w+, "(_[a-z0-9]+)"\);')


def _names() -> list[str]:
    """Os nomes `_z...` e `_s...` na ordem em que o isa_string os escreve."""
    return _NAMED.findall(isa_string_lines(TABLE, constant_of))


def test_the_z_extensions_come_before_the_s_ones() -> None:
    """Nenhuma extensão `Z` aparece depois de uma `S`."""
    kinds = [name[1] for name in _names()]
    check(kinds, "there are named extensions")
    first_s = kinds.index("s")
    check_equal(kinds[first_s:].count("z"), 0, "no Z after the first S")


def test_the_z_extensions_follow_the_category_order() -> None:
    """A letra depois do `Z` segue `IMAFDQLCBKJTPVH`; dentro da categoria, ordem alfabética."""
    categories = "imafdqlcbkjtpvh"
    z_names = [name for name in _names() if name[1] == "z"]
    keys = [(categories.find(name[2]), name) for name in z_names]
    check_equal(keys, sorted(keys), "Z extensions sorted by category, then name")

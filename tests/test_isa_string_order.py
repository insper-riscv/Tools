"""Testes da ordem das extensões nomeadas do isa_string."""

import re

from support import check, check_equal

from riscv_tools.extensions import TABLE
from riscv_tools.extensions.vhdl import constant_of, isa_string_lines

_NAMED = re.compile(r'add_if\(\w+, "(_[a-z0-9]+)"\);')


def _names() -> list[str]:
    """Os nomes `_z...` e `_s...` na ordem do isa_string."""
    return _NAMED.findall(isa_string_lines(TABLE, constant_of))


def test_the_z_extensions_come_before_the_s_ones() -> None:
    """Nenhuma extensão `Z` aparece depois de uma `S`."""
    kinds = [name[1] for name in _names()]
    check(kinds, "there are named extensions")
    first_s = kinds.index("s")
    check_equal(kinds[first_s:].count("z"), 0, "no Z after the first S")


def test_the_z_extensions_follow_the_category_order() -> None:
    """A letra depois do `Z` segue `IMAFDQLCBKJTPVH`, e depois o nome."""
    categories = "imafdqlcbkjtpvh"
    z_names = [name for name in _names() if name[1] == "z"]
    keys = [(categories.find(name[2]), name) for name in z_names]
    check_equal(keys, sorted(keys), "Z sorted by category, then name")

"""Os trechos do `config_pkg` que saem da tabela de extensões."""

import re
from collections.abc import Callable

from riscv_tools.extensions.table import Extension, Table

_WIDTH = 17


def constant_of(extension: Extension) -> str:
    """Dá o nome da constante num pacote com os nomes novos.

    Parameters
    ----------
    extension : Extension
        A linha da tabela.

    Returns
    -------
    str
        A constante da tabela.
    """
    return extension.constant


def switch_of(extension: Extension) -> str:
    """Dá o nome da constante no pacote que o Tools escreve.

    Parameters
    ----------
    extension : Extension
        A linha da tabela.

    Returns
    -------
    str
        A chave do Tools em maiúsculas, como `HAS_ZICOND`.
    """
    return extension.switch.upper()


Spell = Callable[[Extension], str]


def declarations(
    table: Table,
    section: str,
    spell: Spell,
    value: Callable[[Extension], str],
    *,
    generated: bool = False,
) -> str:
    """Declara as constantes de um grupo.

    Parameters
    ----------
    table : Table
        A tabela.
    section : str
        O grupo (`SECTIONS`).
    spell : callable
        Dá o nome da constante de uma linha.
    value : callable
        Dá o valor de uma linha, como texto VHDL.
    generated : bool, optional
        O pacote é o que o Tools escreve para uma plataforma.

    Returns
    -------
    str
        Um comentário e uma constante por linha da tabela.
    """
    rows = [e for e in table.extensions if e.section == section]
    longest = max((len(spell(e)) for e in rows), default=0)
    width = longest if section == "memory" else max(longest, _WIDTH)
    lines: list[str] = []
    for row in rows:
        comment = re.sub(
            r"\{(\w+)\}",
            lambda found: spell(table.get(found.group(1))),
            (generated and row.generated_comment) or row.comment,
        )
        lines += [
            f"    -- {comment}",
            f"    constant {spell(row):<{width}} : boolean := {value(row)};",
        ]
    return "\n".join(lines)


def _isa_order(extension: Extension) -> tuple[bool, str]:
    """Põe as extensões `Z` em ordem alfabética antes das `S`."""
    return extension.name.startswith("S"), extension.name.lower()


def isa_string_lines(table: Table, spell: Spell) -> str:
    """Escreve os `add_if` das extensões no `isa_string`.

    Parameters
    ----------
    table : Table
        A tabela.
    spell : callable
        Dá o nome da constante de uma linha.

    Returns
    -------
    str
        As letras primeiro e depois os nomes, na ordem canônica.
    """
    named = [e for e in table.extensions if e.isa]
    lines = [
        f'        add_if({spell(e)}, "{e.letter}");' for e in named if e.letter
    ]
    for row in sorted((e for e in named if not e.letter), key=_isa_order):
        condition = spell(row)
        if row.hidden_by:
            condition += f" and not {spell(table.get(row.hidden_by))}"
        lines.append(f'        add_if({condition}, "_{row.name.lower()}");')
    return "\n".join(lines)


def _joined(
    names: tuple[str, ...], table: Table, spell: Spell, op: str
) -> str:
    """Junta constantes com `op`; várias ficam entre parênteses."""
    text = f" {op} ".join(spell(table.get(n)) for n in names)
    return f"({text})" if len(names) > 1 else text


def rule_asserts(
    table: Table, spell: Spell, *, generated: bool = False
) -> str:
    """Escreve os asserts de dependência do `check_isa`.

    Parameters
    ----------
    table : Table
        A tabela.
    spell : callable
        Dá o nome da constante de uma linha.
    generated : bool, optional
        O pacote é o que o Tools escreve para uma plataforma.

    Returns
    -------
    str
        Um assert por regra.
    """
    lines: list[str] = []
    for rule in table.rules:
        if generated and not rule.generated:
            continue
        when = _joined(rule.when, table, spell, "or")
        needs = _joined(rule.requires, table, spell, "and")
        lines += [
            f"        assert not {when} or {needs}",
            f'            report "{rule.message}"',
            "            severity failure;",
        ]
    return "\n".join(lines)


def misa_lines(table: Table) -> str:
    """Escreve os bits do `misa` das extensões que têm letra.

    Parameters
    ----------
    table : Table
        A tabela.

    Returns
    -------
    str
        Uma atribuição por letra, para o corpo de `misa_word`.
    """
    return "\n".join(
        f"        misa(MISA_BIT_{e.letter.upper()}) := to_sl({e.constant});"
        for e in table.extensions
        if e.letter
    )

"""Os trechos do `config_pkg` que saem da tabela de extensões."""

import re
from collections.abc import Callable

from riscv_tools.extensions.parameters import assert_block
from riscv_tools.extensions.table import Extension, RiscvProfile, Table

_WIDTH = 17
_RV32 = 32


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
        A chave do Tools em maiúsculas, como `ISA_ZICOND`.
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


_CATEGORIES = "IMAFDQLCBKJTPVH"
_LEVELS = ("ss", "sv", "sh", "sm", "sd")


def _isa_order(extension: Extension) -> tuple[int, int, int, str]:
    """Ordena as extensões nomeadas como a seção de nomenclatura da especificação.

    As `Z` vêm primeiro, por categoria (a letra depois do `Z`, na ordem
    `IMAFDQLCBKJTPVH`) e depois em ordem alfabética; as `S` vêm depois, por
    nível de privilégio (supervisor, hipervisor, máquina e depuração).
    """
    name = extension.name.lower()
    if name.startswith("z"):
        return 0, _CATEGORIES.find(name[1].upper()), 0, name
    level = _LEVELS.index(name[:2]) if name[:2] in _LEVELS else len(_LEVELS)
    return 1, level, 0, name


def _letter_order(extension: Extension) -> int:
    """Posição da letra da extensão na ordem canônica das letras."""
    return _CATEGORIES.find(extension.letter.upper())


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
        f'        add_if({e.derived or spell(e)}, "{e.letter}");'
        for e in sorted((e for e in named if e.letter), key=_letter_order)
    ]
    for row in sorted((e for e in named if not e.letter), key=_isa_order):
        condition = spell(row)
        if row.hidden_by:
            hider = table.get(row.hidden_by)
            condition += f" and not {hider.derived or spell(hider)}"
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
    """Escreve os asserts de dependência do `check_config`.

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
        lines += assert_block(f"not {when} or {needs}", rule.message)
    return "\n".join(lines)


def misa_lines(table: Table) -> str:
    """Escreve os bits do `misa` das extensões que têm um.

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
        f"        misa(MISA_BIT_{(e.misa or e.letter).upper()})"
        f" := to_sl({e.derived or e.constant});"
        for e in table.extensions
        if e.letter or e.misa
    )


def _needed(
    profile: RiscvProfile, table: Table, spell: Spell, bases: tuple[str, str]
) -> list[tuple[str, str]]:
    """Dá cada condição que um perfil obriga e o nome do que falta."""
    rv64, rve = bases
    wide = profile.xlen != _RV32
    items = [
        (rv64 if wide else f"not {rv64}", f"XLEN {profile.xlen}"),
        (
            rve if profile.base == "E" else f"not {rve}",
            f"a base {profile.base}",
        ),
    ]
    items += [(spell(table.get(n)), n) for n in profile.requires]
    for key, allowed in profile.parameters:
        either = " or ".join(f"{key} = {v}" for v in allowed)
        items.append((f"({either})", f"{key} {' ou '.join(allowed)}"))
    return items


def profile_asserts(table: Table, spell: Spell, rv64: str, rve: str) -> str:
    """Escreve os asserts dos perfis RISC-V sobre `ISA_PROFILE`.

    Parameters
    ----------
    table : Table
        A tabela.
    spell : callable
        Dá o nome da constante de uma linha.
    rv64 : str
        Constante da largura de 64 bits no pacote.
    rve : str
        Constante da base E no pacote.

    Returns
    -------
    str
        Um assert para o nome desconhecido e um por item obrigatório.
    """
    names = [p.name for p in table.riscv_profiles]
    known = " or ".join(f'ISA_PROFILE = "{n}"' for n in ["", *names])
    lines = assert_block(known, "ISA_PROFILE desconhecido")
    for profile in table.riscv_profiles:
        other = f'ISA_PROFILE /= "{profile.name}" or'
        for condition, needed in _needed(profile, table, spell, (rv64, rve)):
            lines += assert_block(
                f"{other} {condition}", f"{profile.name} exige {needed}"
            )
    return "\n".join(lines)

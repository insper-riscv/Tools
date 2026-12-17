"""Dá o nome canônico de um conjunto de extensões.

Uma extensão que outra da lista já liga sai do nome, e um conjunto que
completa um grupo (`B`, `Zce`) passa a ser o grupo.
"""

from collections.abc import Sequence

from riscv_tools.extensions.table import TABLE, Table

# Citar a `Zmmul` junto do M é um erro que a matriz de perfis aponta.
_KEPT = ("Zmmul",)


def closure(names: Sequence[str], table: Table = TABLE) -> set[str]:
    """Junta às extensões dadas as que elas ligam.

    Parameters
    ----------
    names : sequence of str
        Os nomes, como na tabela.
    table : Table, optional
        A tabela; por padrão a do pacote.

    Returns
    -------
    set of str
        Os nomes e os que eles ligam.
    """
    found = set(names)
    for name in names:
        found.update(table.get(name).implies)
    return found


def canonical(names: Sequence[str], table: Table = TABLE) -> list[str]:
    """Tira os nomes implícitos e põe o grupo no lugar dos membros.

    Parameters
    ----------
    names : sequence of str
        Os nomes, como na tabela.
    table : Table, optional
        A tabela; por padrão a do pacote.

    Returns
    -------
    list of str
        Os nomes que ficam, na ordem dada; um grupo completado entra no
        fim.
    """
    found = list(names)
    for group in (e for e in table.extensions if e.group):
        complete = set(group.implies) <= closure(found, table)
        if complete and group.name not in found:
            found.append(group.name)
    implied = {
        n for name in found for n in table.get(name).implies if n not in _KEPT
    }
    return [name for name in found if name not in implied]

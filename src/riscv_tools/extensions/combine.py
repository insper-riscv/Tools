"""Dá o nome canônico de um conjunto de extensões.

Uma extensão que outra da lista já liga sai do nome, e um conjunto que
completa um grupo (`B`, `Zce`) passa a ser o grupo.
"""

from collections.abc import Sequence

from riscv_tools.extensions.table import TABLE, Table

# Citar a `Zmmul` junto do M é um erro que a matriz de perfis aponta.
_KEPT = ("Zmmul",)


def closure(names: Sequence[str], table: Table = TABLE) -> set[str]:
    """Junta às extensões dadas as que elas ligam, em cadeia.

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
    pending = list(found)
    while pending:
        for name in table.get(pending.pop()).implies:
            if name not in found:
                found.add(name)
                pending.append(name)
    return found


def aliased(names: Sequence[str], table: Table = TABLE) -> list[str]:
    """Junta o que as extensões de fora da matriz ligam.

    Uma delas (`C`) não aparece no nome do perfil nem no `-march`, então
    o que ela liga (`Zca`) tem de estar escrito ao lado.

    Parameters
    ----------
    names : sequence of str
        Os nomes, como na tabela.
    table : Table, optional
        A tabela; por padrão a do pacote.

    Returns
    -------
    list of str
        Os nomes na ordem dada e os ligados no fim.
    """
    found = list(names)
    for name in names:
        row = table.get(name)
        if not row.matrix:
            found += [n for n in row.implies if n not in found]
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
    found = aliased(names, table)
    for group in (e for e in table.extensions if e.group):
        complete = set(group.implies) <= closure(found, table)
        if complete and group.name not in found:
            found.append(group.name)
    implied = {
        n
        for row in map(table.get, found)
        if row.matrix
        for n in row.implies
        if n not in _KEPT
    }
    return [name for name in found if name not in implied]

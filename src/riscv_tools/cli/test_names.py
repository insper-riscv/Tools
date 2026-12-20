"""Expande os filtros repetíveis de nome de teste da linha."""


def split_test_name_groups(groups: list[str] | None) -> list[str]:
    """Expande valores repetíveis com vírgulas, sem repetição.

    Parameters
    ----------
    groups : list of str, optional
        Os valores de uma opção repetível, cada um com nomes separados
        por vírgula.

    Returns
    -------
    list of str
        Os nomes na ordem dada, sem vazios nem repetidos.
    """
    names: list[str] = []
    seen: set[str] = set()
    for group in groups or []:
        for raw_name in group.split(","):
            name = raw_name.strip()
            if name and name not in seen:
                names.append(name)
                seen.add(name)
    return names

"""Confere que um caminho vindo de fora fica dentro de uma pasta."""

from pathlib import Path


def contained(root: Path, relative: str) -> Path:
    """Junta um caminho à pasta e recusa o que sai dela.

    Parameters
    ----------
    root : Path
        A pasta.
    relative : str
        O caminho lido de uma configuração ou de um repositório.

    Returns
    -------
    Path
        `root / relative`.

    Raises
    ------
    ValueError
        Se o caminho, resolvidos os `..` e os links, é a própria pasta
        ou fica fora dela.
    """
    joined = root / relative
    resolved = joined.resolve()
    base = root.resolve()
    if resolved == base or not resolved.is_relative_to(base):
        raise ValueError(f"{relative!r} is not a path inside {root}")
    return joined

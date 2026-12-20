"""Compila o `config_pkg` do perfil, e não o da plataforma."""

from pathlib import Path

FILE_NAME = "config_pkg.vhd"


def with_profile_config_pkg(
    sources: list[str], text: str, directory: Path
) -> list[str]:
    """Troca o `config_pkg.vhd` das fontes pelo do perfil.

    A base e as extensões do núcleo são constantes do `config_pkg`,
    então um perfil diferente daquele para o qual o arquivo da
    plataforma foi escrito só chega ao núcleo por outra cópia dele.

    Parameters
    ----------
    sources : list of str
        As fontes VHDL, em ordem de dependência.
    text : str
        O `config_pkg` do perfil (`sim.config_pkg`); vazio mantém as
        fontes como estão.
    directory : Path
        Onde a cópia do perfil é escrita.

    Returns
    -------
    list of str
        As fontes, com todo `config_pkg.vhd` tirado de `directory`.

    Raises
    ------
    ValueError
        `text` foi dado e nenhuma fonte é um `config_pkg.vhd`.
    """
    if not text:
        return sources
    if not any(Path(src).name == FILE_NAME for src in sources):
        raise ValueError(f"sim.config_pkg is set but no source is {FILE_NAME}")
    directory.mkdir(parents=True, exist_ok=True)
    copy = directory / FILE_NAME
    copy.write_text(text, encoding="utf-8")
    return [
        str(copy) if Path(src).name == FILE_NAME else src for src in sources
    ]

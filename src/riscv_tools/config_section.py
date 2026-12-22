"""Seção da configuração que nomeia a chave que falta.

O `config.yaml` mesclado chega aos comandos como um dict. Uma chave que
falta num `cfg["toolchain"]["gcc"]` dava um `KeyError` cru e, no fim, um
traceback; aqui ela vira um erro esperado que diz qual chave falta e em
qual seção.
"""

from typing import Any, cast, override

from riscv_tools.run_overrides import NO_OVERRIDES


class ConfigKeyError(KeyError, ValueError):
    """Uma chave que o comando exige não está na configuração.

    Também é um `ValueError`, o que a linha de comando relata sem
    traceback.
    """

    @override
    def __str__(self) -> str:
        """Devolve a mensagem sem as aspas que o `KeyError` põe nela."""
        return str(self.args[0])


class ConfigSection(dict[str, Any]):
    """Um dict da configuração que sabe o caminho em que está.

    Parameters
    ----------
    path : str
        O caminho da seção, com pontos (vazio na raiz).
    """

    def __init__(self, path: str = "") -> None:
        super().__init__()
        self.path = path
        self.overrides = NO_OVERRIDES

    def __missing__(self, key: str) -> Any:
        """Recusa uma chave ausente dizendo onde ela devia estar.

        Parameters
        ----------
        key : str
            A chave pedida.

        Raises
        ------
        ConfigKeyError
            Sempre.
        """
        where = f"`{self.path}`" if self.path else "the top level"
        raise ConfigKeyError(f"missing config key `{key}` in {where}")


def as_section(value: dict[str, Any], path: str = "") -> ConfigSection:
    """Copia a configuração como seções que nomeiam a chave ausente.

    Parameters
    ----------
    value : dict of {str: Any}
        A configuração mesclada.
    path : str, optional
        O caminho de `value` na configuração.

    Returns
    -------
    ConfigSection
        Uma cópia em que cada dict aninhado também é uma seção.
    """
    section = ConfigSection(path)
    for key, item in value.items():
        if isinstance(item, dict):
            where = f"{path}.{key}" if path else key
            section[key] = as_section(cast("dict[str, Any]", item), where)
        else:
            section[key] = item
    return section

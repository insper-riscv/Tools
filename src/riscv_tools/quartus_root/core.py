"""Localiza a instalação do Quartus e torna as ferramentas acessíveis.

O Quartus Prime Lite é instalado em `/opt/altera_lite` (ver o
`QUARTUS_INSTALL.md` da Infra), uma pasta por versão. Duas variáveis de
ambiente o movem sem mexer em arquivo nenhum.
"""

import os
from collections.abc import Mapping, MutableMapping
from pathlib import Path

ROOT_VAR = "QUARTUS_ROOT"
VERSION_VAR = "QUARTUS_VERSION"
DEFAULT_ROOT = "/opt/altera_lite"
DEFAULT_VERSION = "25.1std"
_BIN = Path("quartus") / "bin"


def bin_dir(env: Mapping[str, str]) -> Path:
    """Dá a pasta dos programas do Quartus.

    Parameters
    ----------
    env : mapping of {str: str}
        O ambiente; `QUARTUS_ROOT` é a pasta que guarda as versões e
        `QUARTUS_VERSION` escolhe uma delas.

    Returns
    -------
    Path
        `<root>/<version>/quartus/bin`, com `/opt/altera_lite` e
        `25.1std` no lugar do que o ambiente omite ou deixa vazio.
    """
    root = env.get(ROOT_VAR) or DEFAULT_ROOT
    version = env.get(VERSION_VAR) or DEFAULT_VERSION
    return Path(root) / version / _BIN


def prepend_to_path(env: MutableMapping[str, str] | None = None) -> bool:
    """Acrescenta os programas do Quartus ao `PATH` de um ambiente.

    Um `QUARTUS_ROOT` que a pessoa definiu vai para o começo, então
    vence um Quartus que o `PATH` já tenha. A pasta padrão vai para o
    fim, então só serve quando nada mais fornece os programas.

    Parameters
    ----------
    env : mutable mapping of {str: str}, optional
        O ambiente a alterar; o padrão é `os.environ`.

    Returns
    -------
    bool
        True quando a pasta existe e foi acrescentada; False quando ela
        não existe ou o `PATH` já a lista.
    """
    target = os.environ if env is None else env
    folder = str(bin_dir(target))
    if not Path(folder).is_dir():
        return False
    entries = [e for e in target.get("PATH", "").split(os.pathsep) if e]
    if folder in entries:
        return False
    chosen = bool(target.get(ROOT_VAR))
    ordered = [folder, *entries] if chosen else [*entries, folder]
    target["PATH"] = os.pathsep.join(ordered)
    return True

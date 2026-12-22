"""As opções globais de uma execução, num objeto único e imutável.

`--profile`, `--memory`, `--board`, `--board-id` e `--cable` valem para
o comando inteiro. Em vez de um contêiner mutável em cada módulo, a
linha de comando monta um `RunOverrides` e o ativa; os módulos que
decidem a partir dele o consultam por `current`. O valor vive numa
`ContextVar`, de modo que cada execução (e cada teste) enxerga só o que
ativou.
"""

import contextlib
import contextvars
from collections.abc import Generator
from dataclasses import dataclass, replace
from typing import Any


@dataclass(frozen=True)
class RunOverrides:
    """As opções globais da linha de comando.

    Parameters
    ----------
    profile : str or None
        O perfil de `--profile`.
    memory : dict of {str: dict of {str: Any}} or None
        O `--memory` já interpretado.
    board, board_id, cable : str or None
        `--board`, `--board-id` e `--cable`.
    """

    profile: str | None = None
    memory: dict[str, dict[str, Any]] | None = None
    board: str | None = None
    board_id: str | None = None
    cable: str | None = None


_CURRENT: contextvars.ContextVar[RunOverrides | None] = contextvars.ContextVar(
    "riscv_tools_run_overrides", default=None
)


def current() -> RunOverrides:
    """Devolve as opções ativas.

    Returns
    -------
    RunOverrides
        As opções ativadas por `activate` ou `update`; vazias por
        padrão.
    """
    return _CURRENT.get() or RunOverrides()


def activate(overrides: RunOverrides) -> None:
    """Passa a valer as opções dadas.

    Parameters
    ----------
    overrides : RunOverrides
        As opções da execução.
    """
    _CURRENT.set(overrides)


def update(**changes: Any) -> None:
    """Troca só os campos nomeados das opções ativas.

    Parameters
    ----------
    **changes : Any
        Campos de `RunOverrides` e os novos valores.
    """
    activate(replace(current(), **changes))


@contextlib.contextmanager
def scoped(overrides: RunOverrides) -> Generator[RunOverrides]:
    """Ativa as opções durante um bloco e restaura as anteriores.

    Parameters
    ----------
    overrides : RunOverrides
        As opções do bloco.

    Yields
    ------
    RunOverrides
        As mesmas opções.
    """
    token = _CURRENT.set(overrides)
    try:
        yield overrides
    finally:
        _CURRENT.reset(token)


class Platform(dict[str, Any]):
    """Uma plataforma lida, com as opções da execução que a afetam.

    É um mapa como qualquer outro. As funções que decidem o perfil e
    as memórias leem as opções daqui, e não de um estado global, de
    modo que a plataforma carrega o que a linha de comando pediu.

    Parameters
    ----------
    data : dict of {str: Any}
        O conteúdo do arquivo.
    overrides : RunOverrides
        As opções da execução.
    """

    def __init__(
        self, data: dict[str, Any], overrides: RunOverrides | None = None
    ) -> None:
        super().__init__(data)
        self.overrides = overrides if overrides is not None else current()


def overrides_of(platform: dict[str, Any]) -> RunOverrides:
    """Lê as opções da execução que uma plataforma carrega.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    RunOverrides
        As opções, ou vazias se o mapa não veio de `load_platform`.
    """
    if isinstance(platform, Platform):
        return platform.overrides
    return RunOverrides()

"""As opções globais de uma execução, num objeto único e imutável.

`--profile`, `--memory`, `--board`, `--board-id` e `--cable` valem para
o comando inteiro. A linha de comando monta um `RunOverrides` e o passa,
por parâmetro, a quem lê a plataforma e a configuração; estas carregam
as opções consigo, e o perfil, as memórias e a escolha da placa são
decididos a partir delas. Não há estado global.
"""

from dataclasses import dataclass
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


NO_OVERRIDES = RunOverrides()


class Platform(dict[str, Any]):
    """Uma plataforma lida, com as opções da execução que a afetam.

    É um mapa como qualquer outro. As funções que decidem o perfil e as
    memórias leem as opções daqui.

    Parameters
    ----------
    data : dict of {str: Any}
        O conteúdo do arquivo.
    overrides : RunOverrides
        As opções da execução.
    """

    def __init__(
        self,
        data: dict[str, Any],
        overrides: RunOverrides = NO_OVERRIDES,
    ) -> None:
        super().__init__(data)
        self.overrides = overrides


def overrides_of(carrier: object) -> RunOverrides:
    """Lê as opções da execução que uma plataforma ou configuração traz.

    Parameters
    ----------
    carrier : object
        Uma plataforma de `load_platform` ou uma configuração de
        `load_config`.

    Returns
    -------
    RunOverrides
        As opções, ou vazias se o objeto não as carrega.
    """
    found = getattr(carrier, "overrides", NO_OVERRIDES)
    return found if isinstance(found, RunOverrides) else NO_OVERRIDES

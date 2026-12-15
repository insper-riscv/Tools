"""A memória de dados que o arquivo de specs dá ao programa.

Com as memórias de dados em endereços seguidos, a memória de dados do
programa é a região `RAM` inteira. Com buracos ou memórias soltas ela é
a corrente de memórias coladas que termina na de maior endereço, onde
fica a pilha, e cada memória que sobra ganha dois símbolos (ver
`riscv_tools.memory_map.parts`).
"""

from typing import Any

from riscv_tools.memory_map.layout import DATA
from riscv_tools.memory_map.parts import loose_defsyms, program_run


def ram_span(
    platform: dict[str, Any], region: str, table: dict[str, int]
) -> tuple[int, int, str]:
    """Dá a memória de dados do programa e os símbolos das de fora.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.
    region : str
        A região `ram` do `generate.specs`.
    table : dict of {str: int}
        Os símbolos do mapa.

    Returns
    -------
    tuple of (int, int, str)
        A base e o fim da memória de dados do programa, e as flags
        `--defsym` das memórias de dados que ela deixa de fora (vazio
        sem elas).
    """
    run = program_run(platform) if region == DATA else None
    if run is None:
        return table[f"{region}.base"], table[f"{region}.end"], ""
    return run[0], run[1], loose_defsyms(platform)

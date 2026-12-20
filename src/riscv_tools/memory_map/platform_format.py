"""Lê os blocos de um YAML de plataforma no que os Tools usam dentro.

Um arquivo de plataforma descreve em blocos o core (`core`), as memórias
(`memory`) e os periféricos (`peripherals`). O `normalize` deriva deles
o perfil e os extras (ver `riscv_tools.memory_map.core_profile`) e as
regiões, as quatro escolhas de memória e a lista de periféricos (ver
`riscv_tools.memory_map.layout`), e recusa as chaves que eles
substituem.
"""

from pathlib import Path
from typing import Any

from riscv_tools import check_names
from riscv_tools.memory_map.core_profile import normalize as normalize_core
from riscv_tools.memory_map.groups import resolve as resolve_groups
from riscv_tools.memory_map.layout import normalize_layout


def normalize(
    data: dict[str, Any], platform_file: Path, *, replaced: bool = False
) -> None:
    """Deriva as chaves internas de uma plataforma recém-lida.

    Parameters
    ----------
    data : dict of {str: Any}
        A plataforma como lida, alterada no próprio dicionário.
    platform_file : Path
        O YAML da plataforma, a que `profiles` é relativo.
    replaced : bool, optional
        True quando `--profile` substitui o perfil.

    Raises
    ------
    ValueError
        Se um bloco não for válido ou o arquivo escrever um nome
        recusado.
    """
    check_names.refuse(platform_file)
    normalize_core(data, platform_file, replaced=replaced)
    normalize_layout(data)
    resolve_groups(data, platform_file)

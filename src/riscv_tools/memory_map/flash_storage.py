"""Dimensiona o armazenamento das instruções e onde ele começa.

O armazenamento em blocos (o da FPGA, o do ASIC e o da simulação) conta
os endereços a partir da sua origem, então o tamanho dele acompanha o da
memória de instruções, e não o endereço em que ela está. As imagens
(`.mif`, `.hex` e o carregador da JTAG) contam da mesma origem, que o
config chama de `memory.instr_origin`.
"""

from typing import Any

from riscv_tools.memory_choice.memory import region_span
from riscv_tools.memory_map.flash_origin import FlashStorage, flash_storage


def storage_of(platform: dict[str, Any]) -> FlashStorage:
    """Dimensiona o armazenamento das instruções de uma plataforma.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida, com a região da memória de instruções.

    Returns
    -------
    FlashStorage
        A origem e o tamanho; um byte na origem zero sem a região.
    """
    region = region_span(platform, "instr")
    if region is None:
        return FlashStorage(0, 1)
    return flash_storage(region[1], region[2])


def storage_comment(origin: int) -> str:
    """Escreve o comentário do armazenamento da memória de instruções.

    Parameters
    ----------
    origin : int
        O endereço que a primeira palavra do armazenamento tem.

    Returns
    -------
    str
        As duas linhas de comentário.
    """
    if not origin:
        return (
            "\t-- Armazenamento da memória de instruções, em bytes: a menor "
            "potência de dois "
            "que cobre\n\t-- [0, fim da memória de instruções)."
        )
    return (
        "\t-- Armazenamento da memória de instruções, em bytes: a menor "
        "potência de dois que "
        f"cobre\n\t-- [0x{origin:08X}, fim da memória de instruções)."
    )

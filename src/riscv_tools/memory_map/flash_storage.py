"""Dimensiona o armazenamento da FLASH e diz que endereço o começa.

O armazenamento em blocos (o da FPGA, o do ASIC e o da simulação) conta
os endereços a partir da sua origem, então o tamanho dele acompanha o
da FLASH, e não o endereço em que ela está. As imagens (`.mif`, `.hex` e
o carregador da JTAG) contam da mesma origem, que o config chama de
`memory.rom_origin`.
"""

from typing import Any

from riscv_tools.memory_map.flash_origin import FlashStorage, flash_storage
from riscv_tools.memory_map.memory import region_span


def storage_of(platform: dict[str, Any]) -> FlashStorage:
    """Dimensiona o armazenamento da região da ROM de uma plataforma.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida, com a região da ROM.

    Returns
    -------
    FlashStorage
        A origem e o tamanho; um byte na origem zero sem a região.
    """
    region = region_span(platform, "rom")
    if region is None:
        return FlashStorage(0, 1)
    return flash_storage(region[1], region[2])


def storage_comment(origin: int) -> str:
    """Escreve o comentário do armazenamento da FLASH.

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
            "\t-- Armazenamento da FLASH, em bytes: a menor potência de dois "
            "que cobre\n\t-- [0, fim da FLASH)."
        )
    return (
        "\t-- Armazenamento da FLASH, em bytes: a menor potência de dois que "
        f"cobre\n\t-- [0x{origin:08X}, fim da FLASH)."
    )

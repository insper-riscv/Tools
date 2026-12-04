"""Dimensiona o armazenamento da FLASH e diz que endereço o começa.

O armazenamento em blocos (o da FPGA, o do ASIC e o da simulação) conta
os endereços a partir da sua origem, então o tamanho dele acompanha o
da FLASH, e não o endereço em que ela está. As imagens (`.mif`, `.hex` e
o carregador da JTAG) contam da mesma origem, que o config chama de
`memory.rom_origin`.
"""

from dataclasses import dataclass
from typing import Any

from riscv_tools.memory_map.memory import region_span

# Os bits de endereço que o chip de FLASH confere e que o alias das
# caches conserva.
_CHIP_WINDOW = 1 << 26


@dataclass(frozen=True)
class FlashStorage:
    """O armazenamento de uma FLASH.

    Parameters
    ----------
    origin : int
        O endereço de byte que a primeira palavra dele tem.
    size : int
        Os bytes dele, uma potência de dois.
    """

    origin: int
    size: int

    @property
    def chip_offset(self) -> int:
        """Dá o que se tira de um endereço antes do chip de FLASH.

        Returns
        -------
        int
            A origem dentro da janela do chip; zero quando o endereço,
            ou o alias dele numa cache, já é o do armazenamento.
        """
        return self.origin % _CHIP_WINDOW

    @property
    def index_offset(self) -> int:
        """Dá o que se tira de um endereço lido direto nos blocos.

        Returns
        -------
        int
            A origem dentro do armazenamento; zero quando os bits baixos
            do endereço já são o índice.
        """
        return self.origin % self.size


def _power_of_two(value: int) -> int:
    """Arredonda para a potência de dois seguinte."""
    return 1 << (value - 1).bit_length()


def flash_storage(base: int, size: int) -> FlashStorage:
    """Dimensiona o armazenamento de uma FLASH.

    Uma FLASH que começa antes do primeiro múltiplo do seu tamanho conta
    do endereço zero, como a que vem logo depois da BOOT_MEMORY. Nas
    demais a origem é o múltiplo do tamanho logo abaixo da base, e o
    armazenamento não passa do dobro da FLASH.

    Parameters
    ----------
    base : int
        O endereço da FLASH.
    size : int
        Os bytes dela.

    Returns
    -------
    FlashStorage
        A origem e o tamanho.
    """
    aligned = _power_of_two(size)
    origin = 0 if base < aligned else base - base % aligned
    return FlashStorage(origin, _power_of_two(base + size - origin))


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

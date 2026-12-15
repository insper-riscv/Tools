"""Dimensiona os blocos da memória de instruções pela base dela.

É a conta de `riscv_tools.memory_map.flash_storage`, num módulo sem
imports do mapa para as várias memórias também a usarem.
"""

from dataclasses import dataclass

# Os bits de endereço que o chip de FLASH confere e que o alias das
# caches conserva.
_CHIP_WINDOW = 1 << 26


@dataclass(frozen=True)
class FlashStorage:
    """O armazenamento de uma memória de instruções.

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
    """Dimensiona o armazenamento de uma memória de instruções.

    Uma memória de instruções que começa antes do primeiro múltiplo do
    seu tamanho conta do endereço zero, como a que vem logo depois da
    BOOT_MEMORY. Nas demais a origem é o múltiplo do tamanho logo abaixo
    da base, e o armazenamento não passa do dobro da memória de
    instruções.

    Parameters
    ----------
    base : int
        O endereço da memória de instruções.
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

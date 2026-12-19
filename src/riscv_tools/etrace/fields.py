"""Leitura dos campos de uma carga comprimida por sinal."""

from dataclasses import dataclass


@dataclass(init=False)
class Fields:
    """Os bits de uma carga, do primeiro campo ao último.

    A compressão corta os bits altos repetidos, então ler além do fim
    devolve o sinal da carga.

    Parameters
    ----------
    value : int
        Os bits, o primeiro transmitido no bit 0.
    bits : int
        Quantos bits foram recebidos.
    """

    _value: int

    def __init__(self, value: int, bits: int) -> None:
        self._value = value
        if bits and value >> (bits - 1) & 1:
            self._value -= 1 << bits

    def take(self, width: int) -> int:
        """Lê o próximo campo.

        Parameters
        ----------
        width : int
            Largura em bits; 0 não consome nada.

        Returns
        -------
        int
            O campo, sem sinal.
        """
        found = self._value & ((1 << width) - 1)
        self._value >>= width
        return found

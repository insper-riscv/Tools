"""Os endereços que decorrem dos tamanhos das memórias."""

from dataclasses import dataclass

from riscv_tools.new_project.spec import BANK_COUNT

STDOUT_BELOW_TOP = 0x420
TOHOST_BELOW_TOP = 0x18
FROMHOST_BELOW_TOP = 0x10


@dataclass(frozen=True)
class Bank:
    """Uma banca da memória de instruções.

    Parameters
    ----------
    name : str
        `A` ou `B`.
    base : int
        Primeiro endereço da banca.
    size : int
        Tamanho da banca em bytes.
    """

    name: str
    base: int
    size: int


def reserved_bases(data_base: int, data_bytes: int) -> dict[str, int]:
    """Posiciona as palavras que o host divide com o programa.

    Elas ficam no topo da memória de dados, primeiro o buffer `stdout`
    e depois as palavras `tohost` e `fromhost`.

    Parameters
    ----------
    data_base : int
        Primeiro endereço da memória de dados.
    data_bytes : int
        Tamanho da memória de dados em bytes.

    Returns
    -------
    dict of {str: int}
        O endereço base de `stdout`, `tohost` e `fromhost`.
    """
    top = data_base + data_bytes
    return {
        "stdout": top - STDOUT_BELOW_TOP,
        "tohost": top - TOHOST_BELOW_TOP,
        "fromhost": top - FROMHOST_BELOW_TOP,
    }


def instr_banks(base: int, size: int, sector: int) -> tuple[Bank, ...]:
    """Divide a memória de instruções em duas bancas de setores.

    Cada banca tem um número inteiro de setores.

    Parameters
    ----------
    base : int
        Primeiro endereço da memória de instruções.
    size : int
        Tamanho da memória de instruções em bytes.
    sector : int
        Setor de apagamento da memória de instruções em bytes.

    Returns
    -------
    tuple of Bank
        Bancas A e B, lado a lado; a primeira fica com a metade maior
        quando a divisão dos setores não é exata.
    """
    sectors = size // sector
    first = (sectors + BANK_COUNT - 1) // BANK_COUNT * sector
    return (
        Bank("A", base, first),
        Bank("B", base + first, size - first),
    )


def size_text(size: int) -> str:
    """Escreve um tamanho como o `platform.yaml` escreve.

    Parameters
    ----------
    size : int
        Tamanho em bytes.

    Returns
    -------
    str
        `4M`, `64K` ou o número de bytes sem sufixo.
    """
    for suffix, unit in (("M", 1 << 20), ("K", 1 << 10)):
        if size % unit == 0:
            return f"{size // unit}{suffix}"
    return str(size)

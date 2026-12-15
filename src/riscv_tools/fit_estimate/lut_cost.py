"""O custo em lógica das memórias `storage: lut`.

Os coeficientes são do `quartus_fit` 25.1 sobre a `lut_ram` do Memory,
sozinha, na 5CEBA4 (ALM) e na EP4CE115 (LE). A memória de instruções foi
medida com conteúdo aleatório, o pior caso: um programa com partes
zeradas ocupa menos.

- Com MLAB, a memória com escrita usa um bloco MLAB para cada 8
  palavras: quatro faixas de byte (dados) ou duas cópias de 32 bits (a
  primeira de instruções, que tem duas leituras).
- Sem MLAB, a de dados usa um registrador por bit, e a primeira de
  instruções usa duas ROMs, uma por porta de leitura.
"""

import math
from collections.abc import Sequence

from riscv_tools.fit_estimate.policy import Capacity, Finding, lut_findings
from riscv_tools.memory_map.storage import INSTR, LOADED, LutMemory

_KIB_BITS = 1024
_WORD_BYTES = 4
_WORDS_PER_MLAB = 32
# Blocos MLAB por grupo de 32 palavras, nas duas formas com escrita.
_MLABS_PER_GROUP = 4
# ALM por bloco MLAB usado, com a seleção da leitura.
_ALM_PER_MLAB = {"ram": 14, "loaded": 16}
# Unidades de lógica por kbit de memória de instruções.
_ROM_PER_KBIT = {"alm": 21.1, "le": 106.0}
# LE por bit de memória de dados em registradores.
_LE_PER_BIT = 1.3
# MLAB disponíveis para cada mil ALM, uma fração conservadora (a 5CEBA4
# tem 484 em 18480 ALM).
_MLABS_PER_MIL_ALM = 23


def mlabs_needed(memories: Sequence[LutMemory], unit: str) -> int:
    """Conta os blocos MLAB das memórias com escrita.

    Parameters
    ----------
    memories : sequence of LutMemory
        As memórias em lógica.
    unit : str
        `alm` (tem MLAB) ou `le` (não tem).

    Returns
    -------
    int
        Os blocos; 0 sem MLAB.
    """
    if unit != "alm":
        return 0
    return sum(
        _MLABS_PER_GROUP
        * math.ceil(item.storage_bytes / _WORD_BYTES / _WORDS_PER_MLAB)
        for item in memories
        if item.use != INSTR
    )


def mlabs_available(logic_total: int, unit: str) -> int:
    """Estima os blocos MLAB de uma FPGA.

    Parameters
    ----------
    logic_total : int
        As unidades de lógica da FPGA.
    unit : str
        `alm` ou `le`.

    Returns
    -------
    int
        Os blocos; 0 sem MLAB.
    """
    return logic_total * _MLABS_PER_MIL_ALM // 1000 if unit == "alm" else 0


def _one(item: LutMemory, unit: str) -> float:
    """Dá a lógica de uma memória."""
    bits = 8 * item.storage_bytes
    if item.use == INSTR:
        return _ROM_PER_KBIT[unit] * bits / _KIB_BITS
    if unit != "alm" and item.use == LOADED:
        # Sem MLAB a primeira de instruções são duas ROMs, uma por
        # porta de leitura.
        return 2 * _ROM_PER_KBIT[unit] * bits / _KIB_BITS
    if unit != "alm":
        return _LE_PER_BIT * bits
    use = "loaded" if item.use == LOADED else "ram"
    return float(_ALM_PER_MLAB[use] * mlabs_needed([item], unit))


def lut_logic(memories: Sequence[LutMemory], unit: str) -> int:
    """Soma a lógica das memórias.

    Parameters
    ----------
    memories : sequence of LutMemory
        As memórias em lógica.
    unit : str
        `alm` ou `le`.

    Returns
    -------
    int
        As unidades de lógica.
    """
    return round(sum(_one(item, unit) for item in memories))


def lut_check(
    memories: Sequence[LutMemory],
    core: int,
    capacity: Capacity,
    board: str,
) -> tuple[int, list[Finding]]:
    """Dá a lógica das memórias e o que dela não cabe na placa.

    Parameters
    ----------
    memories : sequence of LutMemory
        As memórias em lógica.
    core : int
        A lógica estimada do resto; 0 numa família sem calibração.
    capacity : Capacity
        As capacidades da placa.
    board : str
        O nome da placa, para a mensagem.

    Returns
    -------
    tuple of (int, list of Finding)
        As unidades de lógica e os erros V11 e V12.
    """
    unit = capacity.logic_unit
    logic = lut_logic(memories, unit)
    found = lut_findings(
        mlabs_needed(memories, unit),
        mlabs_available(capacity.logic, unit),
        (logic, core),
        capacity,
        board,
    )
    return logic, found

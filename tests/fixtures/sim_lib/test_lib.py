"""Teste cocotb do caso de biblioteca e arquivo do test_sim_runner.py.

Passa quando o tohost do DUT é igual a EXPECTED, variável de ambiente
que o teste define por sim.env. O valor é o de data.txt mais um, o que
só acontece se a biblioteca auxiliar for encontrada, se data.txt estiver
na pasta de trabalho e se as flags extras chegarem ao GHDL.
"""

import os
from typing import Any

import cocotb
from cocotb.triggers import Timer


@cocotb.test()
async def test_program(dut: Any) -> None:
    """Confere o tohost do DUT contra a variável EXPECTED."""
    await Timer(1, unit="ns")
    expected = int(os.environ["EXPECTED"])
    actual = int(dut.o_tohost.value)
    if actual != expected:
        raise AssertionError(f"tohost {actual}, expected {expected}")

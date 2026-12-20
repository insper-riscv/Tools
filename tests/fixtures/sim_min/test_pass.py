"""Teste cocotb que deve PASSAR.

O tests/test_sim_runner.py o usa para conferir que sim_runner.run_test
devolve True numa execução que passa e que INSTR_HEX e TEST_NAME chegam
por extra_env, como está documentado.
"""

import os
from typing import Any

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge


@cocotb.test()
async def test_program(dut: Any) -> None:
    """Confere o ambiente e roda o programa com relógio."""
    for name in ("INSTR_HEX", "TEST_NAME"):
        if not os.environ.get(name):
            raise AssertionError(f"{name} not set")

    cocotb.start_soon(Clock(dut.i_clk, 10, unit="ns").start())
    dut.i_rst.value = 1
    await RisingEdge(dut.i_clk)
    dut.i_rst.value = 0

    for _ in range(20):
        await RisingEdge(dut.i_clk)
        if int(dut.o_tohost.value) == 1:
            return

    raise AssertionError("tohost never reached 1")

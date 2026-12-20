"""Teste cocotb que sempre FALHA.

O tests/test_sim_runner.py o usa para conferir que sim_runner.run_test
devolve False, e não uma exceção, numa execução que falha. Assim um FAIL
real aparece como uma entrada reprovada do manifesto, sem derrubar a
suíte inteira.
"""

from typing import Any

import cocotb


@cocotb.test()
async def test_program(_dut: Any) -> None:
    """Falha de propósito para o executor relatar um teste reprovado."""
    raise AssertionError("deliberately fails, see tests/test_sim_runner.py")

"""trace_compare: a contaminação passa pelas instruções de palavra."""

import pytest
from support import check_is

from riscv_tools.trace_compare import (
    Masks,
    MemAccess,
    Retired,
    compare_traces,
)


@pytest.mark.parametrize(
    "insn",
    [0x009403BB, 0x0014039B],  # addw x7, x8, x9 e addiw x7, x8, 1
)
def test_taint_goes_through_the_rv64_word_instructions(insn: int) -> None:
    """Valor mascarado lido por instrução W mascara o resultado."""
    masks = Masks(mmio=((0x1000, 4),))
    load = Retired(0, 0, 0x00002403, 8, 1, MemAccess(False, 0x1000, 4))
    spike = [load, Retired(1, 4, insn, 7, 2), Retired(2, 8, 0x13, 6, 3)]
    hw = [
        Retired(0, 0, 0x00002403, 8, 9, MemAccess(False, 0x1000, 4)),
        Retired(1, 4, insn, 7, 10),
        Retired(2, 8, 0x13, 6, 3),
    ]
    check_is(compare_traces(spike, hw, masks).divergence, None)

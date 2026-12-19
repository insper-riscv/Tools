"""RV32_EXT: as extensões `S*` no -march."""

import pytest
from support import check_equal

from riscv_tools.compiler.__config__ import DEFAULTS
from riscv_tools.compiler.headers import canonical_march

ISA = DEFAULTS["isa"]


def test_an_active_s_extension_reaches_the_march() -> None:
    """`RV32_EXT: Sscofpmf` compiles, after the Z ones."""
    check_equal(
        canonical_march(ISA, "Smrnmi,Sscofpmf,Zicsr,M"),
        "rv32im_zicsr_smrnmi_sscofpmf",
    )


@pytest.mark.parametrize("name", ["Sfoo", "Sdext"])
def test_an_s_extension_without_hardware_is_refused(name: str) -> None:
    """An unknown or planned `S*` is an error."""
    with pytest.raises(ValueError, match="Unknown extension"):
        canonical_march(ISA, name)

"""RV32_EXT: as extensões `S*` no -march."""

import pytest

from riscv_tools.compiler.__config__ import DEFAULTS
from riscv_tools.compiler.headers import canonical_march
from riscv_tools.config_schema import IsaSection

ISA = DEFAULTS["isa"]


def test_an_active_s_extension_reaches_the_march() -> None:
    """`RV32_EXT: Sscofpmf` compila, depois das extensões Z."""
    assert (
        canonical_march(IsaSection(**ISA), "Smrnmi,Sscofpmf,Zicsr,M")
        == "rv32im_zicsr_smrnmi_sscofpmf"
    )


@pytest.mark.parametrize("name", ["Sfoo"])
def test_an_s_extension_without_hardware_is_refused(name: str) -> None:
    """Uma `S*` desconhecida é um erro."""
    with pytest.raises(ValueError, match="Unknown extension"):
        canonical_march(IsaSection(**ISA), name)

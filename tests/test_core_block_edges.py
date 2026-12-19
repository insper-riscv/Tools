"""O bloco `core`: nomes de perfil e extras com exigências."""

import pytest
from support import check_equal, check_not_in

from riscv_tools.memory_map.core_profile import infer, legacy_to_core


def test_an_absent_token_is_not_an_extension() -> None:
    """`nozicclsm` says that Zicclsm is off, not a new extension."""
    core = legacy_to_core("rv32im_nozicclsm", [])
    check_equal(core["extensions"], ["M"])
    check_not_in("Nozicclsm", core["extensions"])


def test_an_unknown_letter_of_the_base_is_refused() -> None:
    """A letter is not dropped in silence."""
    with pytest.raises(ValueError, match="unknown letter"):
        legacy_to_core("rv32imq", [])


def test_sscofpmf_needs_zihpm_and_the_interrupts() -> None:
    """Without `profiles:` the rule of the table holds too."""
    core = {
        "xlen": 32,
        "base": "I",
        "extensions": ["Zicsr", "Sscofpmf"],
    }
    with pytest.raises(ValueError, match="Zihpm"):
        infer(core, None)
    core["extensions"] = ["Zicsr", "Zihpm", "Interrupts", "Sscofpmf"]
    check_equal(infer(core, None)[1], ["Interrupts", "Sscofpmf"])

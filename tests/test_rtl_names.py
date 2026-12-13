"""Tests for the names written for the RTL of a workspace."""

from pathlib import Path

import pytest
from support import check_equal, check_in, check_not_in

from riscv_tools import rtl_names
from riscv_tools.memory_map.boot_config import render_boot_config
from riscv_tools.sim_runner.generics import to_declared

_OLD_PACKAGE = """package config_pkg is
    constant HAS_M : boolean := false;
end package config_pkg;
"""
_NEW_PACKAGE = """package config_pkg is
    constant ISA_M : boolean := false;
    constant HAS_M : boolean := ISA_M;
end package config_pkg;
"""
_GENERATED = """package map_pkg is
    constant IS_E                : boolean  := false;
    constant HAS_ICACHE   : boolean := true;
    constant HAS_SSCOF          : boolean := false;
    constant RAM_END_KIB         : natural  := 64;
end package map_pkg;
"""


def _default(folder: Path, place: str, text: str) -> None:
    """Write a default `config_pkg` in a workspace."""
    path = folder / place / "config_pkg.vhd"
    path.parent.mkdir(parents=True)
    path.write_text(text)


@pytest.mark.parametrize(
    "place", ["Common-Components/src", "src/common/src", "src"]
)
def test_the_default_package_says_which_names_exist(
    tmp_path: Path, place: str
) -> None:
    """The names are read where each repository mounts the package."""
    platform = tmp_path / "boards" / "x" / "platform.yaml"
    platform.parent.mkdir(parents=True)
    check_equal(rtl_names.declares_new_names(platform.parent), False)
    _default(tmp_path, place, _NEW_PACKAGE)
    check_equal(rtl_names.declares_new_names(platform.parent), True)


def test_an_old_or_generated_package_brings_no_new_name(
    tmp_path: Path,
) -> None:
    """A package of a platform is not the default one."""
    _default(tmp_path, "Common-Components/src", _OLD_PACKAGE)
    _default(
        tmp_path,
        "boards/x/src",
        "-- Gerado por `riscv-tools` a partir de x.\n" + _NEW_PACKAGE,
    )
    check_equal(rtl_names.declares_new_names(tmp_path / "boards" / "x"), False)


def test_each_renamed_constant_gets_its_new_name() -> None:
    """A removed switch and a size get no alias."""
    lines = rtl_names.alias_lines(_GENERATED)
    check_in("constant RVE                : boolean := IS_E;", lines)
    check_in("constant MEM_L1I            : boolean := HAS_ICACHE;", lines)
    check_not_in("HAS_SSCOF", lines)
    check_not_in("RAM_END_KIB", lines)


def test_the_boot_macros_get_new_names_only_when_asked() -> None:
    """The current macros are always there."""
    platform = {"profile": "rv32em", "extras": ["Interrupts"]}
    old = render_boot_config(platform, "p.yaml")
    new = render_boot_config(platform, "p.yaml", aliases=True)
    check_not_in("RV_", old)
    for macro in (
        "#define RV_ISA_M RV32_HAS_M",
        "#define RV_PRIV_M_INTERRUPTS RV32_HAS_INTERRUPTS",
        "#define RV_PRIV_ACCESS_FAULTS RV32_HAS_ACCESS_FAULTS",
        "#define RV_RVE RV32_IS_E",
    ):
        check_in(macro, new)
    check_not_in("PRIV_INTERRUPTS", new)
    check_in("#define RV32_HAS_ZMMUL 0", old)
    check_in("#define RV32_HAS_ZMMUL 1", new)


def _workspace(root: Path, generics: str) -> rtl_names.RtlNames:
    """Write a workspace with one entity that declares the generics."""
    (root / "soc.vhd").write_text(
        f"entity soc is\n    generic (\n{generics}\n    );\nend entity soc;\n"
    )
    (root / "paths.yaml").write_text(
        "repository: Platform\n"
        "provides:\n"
        "  soc: {sources: [soc.vhd], requires: []}\n"
    )
    platform = root / "boards" / "x"
    platform.mkdir(parents=True)
    return rtl_names.RtlNames(platform)


@pytest.mark.parametrize(
    ("declared", "written"),
    [
        ("        has_uart_pins : boolean := false", "has_uart_pins => true"),
        ("        soc_uart_pins : boolean := false", "soc_uart_pins => true"),
    ],
)
def test_a_generic_takes_the_name_the_entity_declares(
    tmp_path: Path, declared: str, written: str
) -> None:
    """A generic has no alias, so only one name compiles."""
    found = _workspace(tmp_path, declared).associations(
        "soc", ["has_uart_pins => true"]
    )
    check_equal(found, [written])


def test_without_the_entity_the_names_stay(tmp_path: Path) -> None:
    """Nothing is renamed when there is no RTL to read."""
    written = ["has_keys => false"]
    check_equal(rtl_names.RtlNames().associations("soc", written), written)
    check_equal(
        _workspace(tmp_path, "").associations("other", written), written
    )


def test_a_parameter_takes_the_name_the_toplevel_declares() -> None:
    """Either name reaches a toplevel that declares the other."""
    check_equal(
        to_declared({"HAS_ICACHE": True, "width": 4}, {"mem_l1i", "width"}),
        {"mem_l1i": True, "width": 4},
    )
    check_equal(to_declared({"isa_m": "true"}, {"has_m"}), {"has_m": "true"})
    check_equal(to_declared({"HAS_M": "true"}, {"has_m"}), {"HAS_M": "true"})
    check_equal(to_declared({"isa_m": "true"}, None), {"isa_m": "true"})


def test_a_parameter_with_two_values_is_refused() -> None:
    """The two names of a switch with different values are an error."""
    with pytest.raises(ValueError, match="different values"):
        to_declared({"has_m": True, "isa_m": False}, {"isa_m"})
    check_equal(
        to_declared({"has_m": True, "isa_m": True}, {"isa_m"}),
        {"isa_m": True},
    )

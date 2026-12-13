"""Tests for the two spellings of the switches, on the input side."""

from pathlib import Path

import pytest
import yaml
from support import check_equal, profile_matrix

from riscv_tools import names
from riscv_tools.memory_map import load_platform
from riscv_tools.memory_map.config_pkg import parse_overrides
from riscv_tools.memory_map.profile import resolve, with_implied
from riscv_tools.profiles import expand, load_spec

_NEW_MATRIX = """
bases:
  - {name: rv32i, generics: {rve: false}}
  - {name: rv32e, generics: {rve: true}}
extensions:
  - {name: Zicsr,  generic: isa_zicsr}
  - {name: Zicntr, generic: isa_zicntr, implies: [has_zicsr]}
  - {name: M,      generic: isa_m, base_letter: m}
mutually_exclusive:
  - [Zicsr, Zicntr]
"""


def test_the_removed_switches_have_no_new_name() -> None:
    """`HAS_MULTIPLICATION` and `HAS_SSCOF` keep only their name."""
    check_equal("HAS_MULTIPLICATION" in names.CONSTANTS, False)
    check_equal("HAS_SSCOF" in names.CONSTANTS, False)


def test_set_takes_either_name_of_a_constant() -> None:
    """`--set` reads the new name and keeps the current one."""
    check_equal(
        parse_overrides(["RV64=true", "rve=false", "ISA_M=true"]),
        {"IS_64": True, "IS_E": False, "HAS_M": True},
    )
    check_equal(parse_overrides(["HAS_M=true", "ISA_M=true"]), {"HAS_M": True})


def test_set_refuses_two_values_for_one_switch() -> None:
    """The two names with different values are an error."""
    with pytest.raises(ValueError, match="HAS_M and ISA_M are the same"):
        parse_overrides(["HAS_M=true", "ISA_M=false"])


def test_a_matrix_with_the_new_names_resolves_to_the_same_switches(
    tmp_path: Path,
) -> None:
    """A matrix may write `isa_m` and `rve`."""
    (tmp_path / "matrix.yaml").write_text(_NEW_MATRIX)
    base, generics, _ = resolve(
        {"profile": "rv32im_zicntr", "profiles": "matrix.yaml"},
        tmp_path / "platform.yaml",
    )
    check_equal(base, "i")
    check_equal(generics["has_m"], True)
    check_equal(generics["has_zicsr"], True)
    check_equal(generics["has_e"], False)
    check_equal("isa_m" in generics, False)
    found = expand(load_spec(tmp_path / "matrix.yaml"))
    with_counters = next(p for p in found if p.name == "rv32i_zicntr")
    check_equal(with_counters.generics["isa_zicsr"], True)
    check_equal("has_zicsr" in with_counters.generics, False)


def test_a_matrix_with_two_values_for_one_switch_is_refused(
    tmp_path: Path,
) -> None:
    """A base that writes `rve` against the `has_e` of another entry."""
    spec = profile_matrix("rv32i")
    spec["bases"][0]["generics"] = {"has_m": False, "isa_m": True}
    spec["extensions"] = [{"name": "Zicsr", "generic": "has_zicsr"}]
    spec["mutually_exclusive"] = [["Zicsr"]]
    (tmp_path / "matrix.yaml").write_text(yaml.safe_dump(spec))
    with pytest.raises(ValueError, match="has_m and isa_m"):
        expand(load_spec(tmp_path / "matrix.yaml"))


def _platform(path: Path, uart: dict[str, object]) -> Path:
    """Write a platform with one serial peripheral."""
    entry = {"kind": "uart", "base": "0xA0000000", **uart}
    document = {"peripherals": {"SERIAL": entry}}
    path.write_text(yaml.safe_dump(document))
    return path


def test_a_peripheral_field_takes_either_name(tmp_path: Path) -> None:
    """`opt_flow_control` is read as `has_flow_control`."""
    platform = load_platform(
        _platform(tmp_path / "p.yaml", {"opt_flow_control": True})
    )
    entry = platform["peripherals"][0]
    check_equal(entry["has_flow_control"], True)
    check_equal("opt_flow_control" in entry, False)


def test_a_peripheral_with_two_values_is_refused(tmp_path: Path) -> None:
    """The two names of a field with different values are an error."""
    path = _platform(
        tmp_path / "p.yaml",
        {"opt_flow_control": True, "has_flow_control": False},
    )
    with pytest.raises(ValueError, match="peripheral SERIAL"):
        load_platform(path)


def test_the_spelling_of_a_block_is_followed() -> None:
    """An edit keeps the name the project uses for a field."""
    check_equal(
        names.spelled({"opt_rw": True}, "has_rw"),
        "opt_rw",
    )
    check_equal(names.spelled({}, "has_rw"), "has_rw")
    check_equal(names.spelled({}, "chip"), "chip")


@pytest.mark.parametrize(
    ("switches", "implied"),
    [
        ({"has_m": True, "has_zmmul": False}, "has_zmmul"),
        ({"has_zicntr": True, "has_zicsr": False}, "has_zicsr"),
        ({"has_zihpm": True}, "has_zicsr"),
    ],
)
def test_an_extension_turns_on_the_ones_it_carries(
    switches: dict[str, bool | int], implied: str
) -> None:
    """M carries Zmmul, and each counter carries Zicsr."""
    check_equal(with_implied(switches)[implied], True)


def test_nothing_is_turned_on_without_the_choice() -> None:
    """A switch that is off stays off."""
    check_equal(
        with_implied({"has_m": False, "has_zmmul": False}),
        {"has_m": False, "has_zmmul": False},
    )

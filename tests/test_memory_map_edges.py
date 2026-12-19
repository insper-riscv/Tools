"""memory_map: booleanos, valores negativos e outras bordas."""

from copy import deepcopy
from typing import Any

import pytest
from support import MAP_REGIONS, MAP_RESERVED, check, check_in

from riscv_tools.memory_map import evaluate, validate_platform

PLATFORM: dict[str, Any] = {
    "regions": MAP_REGIONS,
    "reserved": MAP_RESERVED,
    "boot": {"entry": "0x800", "wait_restart": "0x100"},
    "peripherals": [{"name": "UART", "base": "0xC0000000", "size": "16"}],
}


def _messages(platform: dict[str, Any]) -> str:
    """Join the problems of a platform."""
    return " ".join(str(p) for p in validate_platform(platform))


@pytest.mark.parametrize("value", [True, False, "True", "1 + False"])
def test_a_boolean_is_not_a_number(value: bool | str) -> None:
    """A YAML `yes` in a numeric field is an error, not 1."""
    with pytest.raises(ValueError, match="boolean"):
        evaluate(value)


@pytest.mark.parametrize(
    ("section", "index", "key", "value"),
    [
        ("regions", 2, "base", "-0x8000"),
        ("regions", 2, "size", "0"),
        ("regions", 2, "size", "-4K"),
        ("reserved", "stdout", "base", "-16"),
        ("reserved", "stdout", "size", "0"),
        ("boot", "entry", None, "-4"),
        ("peripherals", 0, "base", "-0x1000"),
    ],
)
def test_a_negative_address_or_size_is_a_problem(
    section: str, index: int | str, key: str | None, value: str
) -> None:
    """The map names the field with the wrong sign."""
    platform = deepcopy(PLATFORM)
    if key is None:
        platform[section][index] = value
    else:
        platform[section][index][key] = value
    check(validate_platform(platform))
    expected = "positive" if key == "size" else "negative"
    check_in(expected, _messages(platform))

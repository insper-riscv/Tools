"""memory_map: booleanos, valores negativos e outras bordas."""

from copy import deepcopy
from typing import Any

import pytest
from support import ZICSR_INTERRUPTS_PLATFORM, check, check_in

from riscv_tools.memory_map import evaluate, validate_platform

PLATFORM: dict[str, Any] = {
    key: ZICSR_INTERRUPTS_PLATFORM[key]
    for key in ("regions", "reserved", "boot")
} | {"peripherals": [{"name": "UART", "base": "0xC0000000", "size": "16"}]}


def _messages(platform: dict[str, Any]) -> str:
    """Junta os problemas de uma plataforma."""
    return " ".join(str(p) for p in validate_platform(platform))


@pytest.mark.parametrize("value", [True, False, "True", "1 + False"])
def test_a_boolean_is_not_a_number(value: bool | str) -> None:
    """Um `yes` do YAML em campo numérico é erro, não 1."""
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
    """O mapa diz o campo com o sinal errado."""
    platform = deepcopy(PLATFORM)
    if key is None:
        platform[section][index] = value
    else:
        platform[section][index][key] = value
    check(validate_platform(platform))
    expected = "positive" if key == "size" else "negative"
    check_in(expected, _messages(platform))

"""Testes das opções globais da execução."""

from riscv_tools.run_overrides import (
    NO_OVERRIDES,
    Platform,
    RunOverrides,
    overrides_of,
)


def test_the_default_has_no_option() -> None:
    """Sem opção, o objeto é vazio."""
    assert overrides_of({"a": 1}) == NO_OVERRIDES
    assert RunOverrides() == NO_OVERRIDES


def test_a_platform_carries_the_options_it_was_read_with() -> None:
    """As opções ficam na plataforma que as recebeu."""
    platform = Platform({"profile": "rv32i"}, RunOverrides(profile="rv32e"))
    assert overrides_of(platform).profile == "rv32e"
    assert platform["profile"] == "rv32i"


def test_a_platform_without_options_is_empty() -> None:
    """Sem as opções, a plataforma não traz nenhuma."""
    assert overrides_of(Platform({})) == NO_OVERRIDES

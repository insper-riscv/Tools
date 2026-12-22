"""Testes das opções globais da execução."""

from support import check_equal

from riscv_tools import run_overrides
from riscv_tools.run_overrides import (
    Platform,
    RunOverrides,
    overrides_of,
    scoped,
)


def test_the_default_has_no_option() -> None:
    """Sem ativar nada, nenhuma opção vale."""
    check_equal(run_overrides.current(), RunOverrides())


def test_update_changes_only_the_named_fields() -> None:
    """Trocar o perfil mantém a placa."""
    with scoped(RunOverrides(board="de0")):
        run_overrides.update(profile="rv32e")
        check_equal(run_overrides.current().board, "de0")
        check_equal(run_overrides.current().profile, "rv32e")


def test_scoped_restores_the_previous_options() -> None:
    """Ao sair do bloco, as opções de antes voltam."""
    with scoped(RunOverrides(profile="rv32i")):
        with scoped(RunOverrides(profile="rv32e")):
            check_equal(run_overrides.current().profile, "rv32e")
        check_equal(run_overrides.current().profile, "rv32i")


def test_a_platform_carries_the_options_it_was_read_with() -> None:
    """As opções ficam na plataforma; mudar depois não a afeta."""
    with scoped(RunOverrides(profile="rv32e")):
        platform = Platform({"profile": "rv32i"})
    check_equal(overrides_of(platform).profile, "rv32e")
    check_equal(overrides_of({"profile": "rv32i"}), RunOverrides())

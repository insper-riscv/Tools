"""display: as partes que não precisam de placa."""

from dataclasses import dataclass
from typing import cast

import pytest
from support import check_equal, check_is, fake_which

from riscv_tools import display
from riscv_tools.jtag import JtagLink


def test_act_number_is_ac_then_four_decimal_digits() -> None:
    """O número ACT é AC seguido de quatro dígitos decimais."""
    check_equal(display.encode_act(1), 0xAC0001)
    check_equal(display.encode_act(59), 0xAC0059)
    check_equal(display.encode_act(9999), 0xAC9999)


def test_own_test_number_uses_the_six_digits_in_decimal() -> None:
    """O número de teste próprio usa os seis dígitos em decimal."""
    check_equal(display.encode_test(1), 0x000001)
    check_equal(display.encode_test(10), 0x000010)
    check_equal(display.encode_test(999999), 0x999999)


@pytest.mark.parametrize("number", [0, -1, 10000])
def test_act_number_rejects_what_does_not_fit(number: int) -> None:
    """O número ACT rejeita o que não cabe."""
    with pytest.raises(ValueError, match="not between"):
        display.encode_act(number)


@pytest.mark.parametrize("number", [0, -1, 1000000])
def test_own_test_number_rejects_what_does_not_fit(number: int) -> None:
    """O número de teste próprio rejeita o que não cabe."""
    with pytest.raises(ValueError, match="not between"):
        display.encode_test(number)


def test_value_is_the_last_value_line() -> None:
    """O valor é o da última linha VALUE."""
    out = "Info: x\nVALUE=000001\nInfo: y\nVALUE=2a000f\n"
    check_equal(display.decode_value(out), 0x2A000F)


def test_output_without_a_value_is_an_error() -> None:
    """Uma saída sem valor é um erro."""
    with pytest.raises(RuntimeError, match="no value"):
        display.decode_value("Info: nothing\n")


def test_write_rejects_a_value_over_24_bits() -> None:
    """Com os seis dígitos padrão, o limite de escrita é 24 bits."""
    with pytest.raises(ValueError, match="24 bits"):
        display.write_display(cast(JtagLink, None), 1 << 24)


def test_fail_flag_is_read_from_the_flag_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A flag de falha é lida da linha FLAG."""

    @dataclass
    class Done:
        """Faz o papel do CompletedProcess do script do display."""

        returncode: int = 0
        stdout: str = "Info: x\nFLAG=1\n"
        stderr: str = ""

    def fake_run(*_a: object, **_k: object) -> Done:
        return Done()

    monkeypatch.setattr("riscv_tools.process.subprocess.run", fake_run)
    fake_which(monkeypatch)
    link = cast(
        JtagLink, type("L", (), {"hardware_name": "h", "device_name": "d"})()
    )
    check_is(
        display.write_fail(link, False), True
    )  # o stub sempre responde FLAG=1


def test_write_rejects_a_value_over_eight_digits() -> None:
    """Com os oito dígitos da DE2-115, o limite passa a 32 bits."""
    link = cast(
        JtagLink,
        type(
            "L",
            (),
            {"hardware_name": "h", "device_name": "d", "display_digits": 8},
        )(),
    )
    with pytest.raises(ValueError, match="32 bits"):
        display.write_display(link, 1 << 32)

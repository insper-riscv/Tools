"""O link JTAG: linha de comando e instância de debug da SDRAM."""

from dataclasses import dataclass, field
from typing import Any

import pytest
from support import check_equal, fake_which

from riscv_tools.cli.common import jtag_link
from riscv_tools.jtag import JtagLink, detect_jtag_hardware, link
from riscv_tools.jtag.hardware import idcode_of


@dataclass
class FakeRun:
    """Faz as vezes do run: registra o comando e o ambiente."""

    cmd: list[str] = field(default_factory=list[str])
    env: dict[str, str] = field(default_factory=dict[str, str])

    def __call__(self, cmd: list[str], **kw: Any) -> object:
        """Registra a chamada."""
        self.cmd = cmd
        self.env = kw["env"]
        return object()


@pytest.fixture(name="fake_run")
def _fake_run_fixture(monkeypatch: pytest.MonkeyPatch) -> FakeRun:
    """Troca o run do módulo link."""
    fake = FakeRun()
    monkeypatch.setattr(link, "run", fake)
    return fake


def test_the_debug_instance_defaults_to_zero(fake_run: FakeRun) -> None:
    """Um link sem instância roda o script na instância 0."""
    link.run_tcl(JtagLink("cable", "chip"), "sdram_dbg.tcl", "read", 0, 1)
    check_equal(fake_run.env["RV32_SDRAM_DEBUG_INSTANCE"], "0", "instance")
    check_equal(fake_run.cmd[-5:], ["cable", "chip", "read", "0", "1"], "args")


def test_the_debug_instance_reaches_the_script(fake_run: FakeRun) -> None:
    """O índice do link vai ao script pelo ambiente."""
    link.run_tcl(JtagLink("cable", "chip", 3), "sdram_dbg.tcl", "read", 0, 1)
    check_equal(fake_run.env["RV32_SDRAM_DEBUG_INSTANCE"], "3", "instance")


def test_the_config_gives_the_instance_to_the_link(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """quartus.sdram_debug_instance vira o campo sdram_instance."""

    def cable(_device: str, _forced: str | None) -> str:
        return "cable"

    monkeypatch.setattr("riscv_tools.cli.common.detect_jtag_hardware", cable)
    cfg = {"quartus": {"jtag_device": "chip", "sdram_debug_instance": 3}}
    made = jtag_link(cfg)
    check_equal(made.sdram_instance, 3, "sdram_instance")


JTAGCONFIG = """1) USB-Blaster [1-2]
  02B050DD   5CE(BA4|FA4)

2) USB-Blaster [1-3]
  020F70DD   10CL120(Y|Z)/EP3C120/..

3) USB-Blaster [1-6]
  031050DD   10M50DA(.|ES)/10M50DC
"""


def _fake_jtagconfig(monkeypatch: pytest.MonkeyPatch) -> None:
    """Faz o jtagconfig imprimir três cabos."""

    def run(*_a: object, **_k: object) -> object:
        return type("Done", (), {"stdout": JTAGCONFIG})()

    monkeypatch.setattr("riscv_tools.process.subprocess.run", run)
    fake_which(monkeypatch)


def test_the_cable_is_chosen_by_the_idcode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """O cabo que lista o IDCODE do chip do projeto é o escolhido."""
    _fake_jtagconfig(monkeypatch)
    check_equal(
        detect_jtag_hardware("@1: 10M50DA(.|ES)/10M50DC (0x031050DD)"),
        "USB-Blaster [1-6]",
        "cable",
    )


def test_without_a_device_the_first_cable_is_taken(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sem dispositivo não há como escolher, e vai o primeiro."""
    _fake_jtagconfig(monkeypatch)
    check_equal(detect_jtag_hardware(), "USB-Blaster [1-2]", "no device")


def test_among_several_cables_an_unlisted_idcode_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """O primeiro cabo seria o de outra placa."""
    _fake_jtagconfig(monkeypatch)
    with pytest.raises(RuntimeError, match="no cable lists the IDCODE"):
        detect_jtag_hardware("chip (0x12345678)")


@pytest.mark.parametrize(
    "chain", ["  020F30DD   EP2C\n", "  Unable to read device chain\n"]
)
def test_a_single_cable_is_taken_even_without_the_idcode(
    monkeypatch: pytest.MonkeyPatch, chain: str
) -> None:
    """Com um cabo só não há outra placa que possa ser tomada."""

    def run(*_a: object, **_k: object) -> object:
        text = "1) USB-Blaster [1-2]\n" + chain
        return type("Done", (), {"stdout": text})()

    monkeypatch.setattr("riscv_tools.process.subprocess.run", run)
    fake_which(monkeypatch)
    check_equal(
        detect_jtag_hardware("chip (0x12345678)"), "USB-Blaster [1-2]", "one"
    )


def test_the_idcode_of_a_device_name() -> None:
    """O IDCODE sai em maiúsculas, ou None."""
    check_equal(idcode_of("@1: x (0x02b050dd)"), "02B050DD", "idcode")
    check_equal(idcode_of("chip"), None, "none")


def test_a_forced_cable_must_list_the_idcode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """--cable mantém o cabo, e o IDCODE continua conferido."""
    _fake_jtagconfig(monkeypatch)
    check_equal(
        detect_jtag_hardware("x (0x020F70DD)", "USB-Blaster [1-3]"),
        "USB-Blaster [1-3]",
        "forced",
    )
    with pytest.raises(RuntimeError, match="does not list the IDCODE"):
        detect_jtag_hardware("x (0x02B050DD)", "USB-Blaster [1-3]")
    with pytest.raises(RuntimeError, match="not listed"):
        detect_jtag_hardware("x (0x02B050DD)", "USB-Blaster [9-9]")


@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        ({}, "capabilities"),
        ({"sdram_debug_protocol": "memory-v0.6"}, "memory-v0.6"),
    ],
)
def test_the_config_gives_the_debug_protocol_to_the_link(
    monkeypatch: pytest.MonkeyPatch,
    extra: dict[str, str],
    expected: str,
) -> None:
    """quartus.sdram_debug_protocol vira o campo sdram_protocol."""

    def cable(_device: str, _forced: str | None) -> str:
        return "cable"

    monkeypatch.setattr("riscv_tools.cli.common.detect_jtag_hardware", cable)
    quartus: dict[str, object] = {
        "jtag_device": "chip",
        "sdram_debug_instance": 3,
        **extra,
    }
    made = jtag_link({"quartus": quartus})
    check_equal(made.sdram_protocol, expected, "sdram_protocol")

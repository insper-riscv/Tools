"""Testes da ligação de interrupções gerada a partir da plataforma."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from support import (
    ZICSR_INTERRUPTS_PLATFORM,
    unaligned,
    write_zicsr_platform,
)

from riscv_tools.memory_map import render_all

PLATFORM: dict[str, Any] = {
    **ZICSR_INTERRUPTS_PLATFORM,
    "peripherals": [
        {"name": "CLINT", "base": "0xE0000000", "size": "64K"},
        {"name": "EXT_IRQ", "base": "0xF0000000", "size": "16"},
    ],
    "interrupts": {"clock_hz": 50000000, "mtime_hz": 1000000},
    "generate": {
        "runtime": {"path": "gen/rv32.h", "data": "DATA"},
        "vhdl": {
            "path": "gen/irq_pkg.vhd",
            "package": "irq_pkg",
            "instr": "INSTR",
            "data": "DATA",
        },
    },
}


def _write(base: Path, **changes: Any) -> Path:
    """Grava a matriz e uma plataforma com `changes` aplicado."""
    return write_zicsr_platform(base, PLATFORM, **changes)


def test_the_package_has_the_tick_and_the_switch(tmp_path: Path) -> None:
    """O pacote VHDL leva as taxas e `PRIV_M_INTERRUPTS`."""
    text = render_all(_write(tmp_path), tmp_path)[tmp_path / "gen/irq_pkg.vhd"]
    assert unaligned(
        "constant PRIV_M_INTERRUPTS   : boolean  := true;"
    ) in unaligned(text)
    assert unaligned(
        "constant CLOCK_HZ            : positive := 50000000;"
    ) in unaligned(text)
    assert unaligned(
        "constant MTIME_HZ            : positive := 1000000;"
    ) in unaligned(text)
    assert unaligned(
        "constant CLINT_TICK_CYCLES : positive := 50;"
    ) in unaligned(text)
    assert unaligned("constant CLINT_BASE : addr_st") in unaligned(text)
    assert unaligned("constant EXT_IRQ_INDEX : natural := 1;") in unaligned(
        text
    )


@pytest.mark.parametrize(
    ("macro", "value"),
    [
        ("RV32_CLINT_BASE", "0xE0000000"),
        ("RV32_MSIP", "0xE0000000"),
        ("RV32_MTIMECMP", "0xE0004000"),
        ("RV32_MTIME", "0xE000BFF8"),
        ("RV32_MTIME_HZ", "0x000F4240"),
    ],
)
def test_the_header_has_the_registers_of_the_clint(
    tmp_path: Path, macro: str, value: str
) -> None:
    """O header do runtime tem os registradores e a taxa do tick."""
    files = render_all(_write(tmp_path), tmp_path)
    assert unaligned(f"#define {macro} RV32_ADDRESS({value})") in unaligned(
        files[tmp_path / "gen/rv32.h"]
    )


def test_the_tick_follows_the_core_clock(tmp_path: Path) -> None:
    """Com `clocks.core` a taxa é a desse relógio arredondada."""
    clocks = {"core": {"mhz": 76.923077, "phase_ps": 7500}}
    section = {"mtime_hz": 1000000}
    path = _write(tmp_path, clocks=clocks, interrupts=section)
    text = render_all(path, tmp_path)[tmp_path / "gen/irq_pkg.vhd"]
    assert unaligned(
        "constant CLOCK_HZ            : positive := 77000000;"
    ) in unaligned(text)
    assert unaligned(
        "constant CLINT_TICK_CYCLES : positive := 77;"
    ) in unaligned(text)
    stale = {"clock_hz": 50000000, "mtime_hz": 1000000}
    path = _write(tmp_path, clocks=clocks, interrupts=stale)
    with pytest.raises(ValueError, match="leave clock_hz out"):
        render_all(path, tmp_path)


def test_without_the_section_nothing_is_added(tmp_path: Path) -> None:
    """Sem `interrupts` não há constantes nem macros."""
    path = _write(tmp_path, interrupts=None, extras=[])
    files = render_all(path, tmp_path)
    assert unaligned("MTIME_HZ") not in unaligned(
        files[tmp_path / "gen/irq_pkg.vhd"]
    )
    assert unaligned("RV32_MTIME") not in unaligned(
        files[tmp_path / "gen/rv32.h"]
    )


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"interrupts": {"clock_hz": 50000000}}, "mtime_hz is missing"),
        (
            {"interrupts": {"clock_hz": 50000000, "mtime_hz": 3000000}},
            "not a multiple",
        ),
        ({"peripherals": []}, "no CLINT"),
        ({"extras": []}, "does not turn on priv_m_interrupts"),
    ],
)
def test_an_inconsistent_section_is_rejected(
    tmp_path: Path, changes: dict[str, Any], message: str
) -> None:
    """Cada divergência entre a seção e a plataforma é um erro."""
    with pytest.raises(ValueError, match=message):
        render_all(_write(tmp_path, **changes), tmp_path)


PLIC_PLATFORM: dict[str, Any] = {
    "peripherals": [
        {"name": "CLINT", "base": "0xE0000000", "size": "64K"},
        {"name": "PLIC", "base": "0xF0000000", "size": "4M"},
    ],
    "interrupts": {
        "clock_hz": 50000000,
        "mtime_hz": 1000000,
        "plic": {"priority_bits": 3},
        "sources": [
            {"name": "UART", "id": 1},
            {"name": "TIMER", "id": 5},
        ],
    },
}


def test_the_package_has_the_plic_and_its_sources(tmp_path: Path) -> None:
    """O pacote VHDL leva a largura da janela e os ids das fontes."""
    text = render_all(_write(tmp_path, **PLIC_PLATFORM), tmp_path)[
        tmp_path / "gen/irq_pkg.vhd"
    ]
    assert unaligned(
        "constant PLIC_N_SOURCES      : positive := 5;"
    ) in unaligned(text)
    assert unaligned(
        "constant PLIC_PRIORITY_BITS : positive := 3;"
    ) in unaligned(text)
    assert unaligned(
        "constant PLIC_ADDR_WIDTH     : positive := 20;"
    ) in unaligned(text)
    assert unaligned("constant IRQ_UART : positive := 1;") in unaligned(text)
    assert unaligned("constant IRQ_TIMER : positive := 5;") in unaligned(text)


@pytest.mark.parametrize(
    ("macro", "value"),
    [
        ("RV32_PLIC_BASE", "0xF0000000"),
        ("RV32_PLIC_PRIORITY", "0xF0000000"),
        ("RV32_PLIC_PENDING", "0xF0001000"),
        ("RV32_PLIC_ENABLE", "0xF0002000"),
        ("RV32_PLIC_THRESHOLD", "0xF0200000"),
        ("RV32_PLIC_CLAIM", "0xF0200004"),
        ("RV32_IRQ_UART", "0x00000001"),
        ("RV32_IRQ_TIMER", "0x00000005"),
    ],
)
def test_the_header_has_the_registers_of_the_plic(
    tmp_path: Path, macro: str, value: str
) -> None:
    """O header do runtime tem os registradores do PLIC e os ids."""
    files = render_all(_write(tmp_path, **PLIC_PLATFORM), tmp_path)
    assert unaligned(f"#define {macro} RV32_ADDRESS({value})") in unaligned(
        files[tmp_path / "gen/rv32.h"]
    )


def _plic_with(**changes: Any) -> dict[str, Any]:
    """Dá a plataforma do PLIC com algumas seções trocadas."""
    base = yaml.safe_load(yaml.safe_dump(PLIC_PLATFORM))
    if "interrupts" in changes:
        base["interrupts"] |= changes["interrupts"]
    if "peripherals" in changes:
        base["peripherals"] = changes["peripherals"]
    return base


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        (
            {
                "interrupts": {
                    "sources": [{"name": "A", "id": 1}, {"name": "B", "id": 1}]
                }
            },
            "repeat",
        ),
        ({"interrupts": {"sources": [{"name": "A", "id": 0}]}}, "outside"),
        ({"interrupts": {"plic": {"priority_bits": 40}}}, "priority_bits"),
        (
            {
                "peripherals": [
                    {"name": "CLINT", "base": "0xE0000000", "size": "64K"},
                    {
                        "name": "PLIC",
                        "base": "0xF0000000",
                        "size": "64K",
                    },
                ]
            },
            "power of two",
        ),
        (
            {
                "peripherals": [
                    {"name": "CLINT", "base": "0xE0000000", "size": "64K"},
                    {"name": "PLIC", "base": "0xF0000000"},
                ]
            },
            "has no size",
        ),
        (
            {
                "peripherals": [
                    {"name": "CLINT", "base": "0xE0000000", "size": "64K"}
                ]
            },
            "no PLIC",
        ),
    ],
)
def test_an_inconsistent_plic_is_rejected(
    tmp_path: Path, changes: dict[str, Any], message: str
) -> None:
    """Cada erro na descrição do PLIC é recusado."""
    with pytest.raises(ValueError, match=message):
        render_all(_write(tmp_path, **_plic_with(**changes)), tmp_path)

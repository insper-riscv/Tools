"""Testes dos timers de uso geral da plataforma (em qualquer número)."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from support import (
    ZICSR_INTERRUPTS_PLATFORM,
    check_equal,
    check_in,
    check_not_in,
    write_zicsr_platform,
)

from riscv_tools.config_package.config_pkg import render_variant
from riscv_tools.interrupt_map.interrupts import sources_of
from riscv_tools.memory_map import load_platform, render_all
from riscv_tools.top_generator.generics import timer_generics
from riscv_tools.top_generator.spec import TopSpec

CLINT = {"name": "CLINT", "base": "0xE0000000", "size": "64K"}
PLIC = {"name": "PLIC", "base": "0xF0000000", "size": "4M"}
UART = {"name": "UART", "base": "0xC0000000", "size": "1K"}


def _timer(name: str, base: int, **extra: Any) -> dict[str, Any]:
    """Escreve uma entrada de timer, de 64 bytes."""
    return {
        "name": name,
        "kind": "timer",
        "base": f"{base:#x}",
        "size": 64,
        **extra,
    }


def _platform(
    peripherals: list[dict[str, Any]], sources: list[dict[str, Any]] | None
) -> dict[str, Any]:
    """Dá uma plataforma com interrupções, o PLIC e os timers."""
    interrupts: dict[str, Any] = {"clock_hz": 50000000, "mtime_hz": 1000000}
    if sources is not None:
        interrupts |= {"plic": {"priority_bits": 3}, "sources": sources}
    return {
        **ZICSR_INTERRUPTS_PLATFORM,
        "peripherals": peripherals,
        "interrupts": interrupts,
        "generate": {
            "runtime": {"path": "gen/rv32.h", "data": "DATA"},
            "vhdl": {
                "path": "gen/map_pkg.vhd",
                "package": "map_pkg",
                "instr": "INSTR",
                "data": "DATA",
            },
        },
    }


def _three(tmp_path: Path) -> Path:
    """Grava a plataforma com UART, o PLIC e três timers."""
    peripherals = [
        UART,
        _timer("TIMER0", 0x80006000),
        _timer("TIMER1", 0x80006100),
        _timer("TIMER2", 0x80006200),
        CLINT,
        PLIC,
    ]
    sources = [{"name": "UART", "id": 1}, {"name": "FLASH", "id": 6}]
    return write_zicsr_platform(tmp_path, _platform(peripherals, sources))


def test_three_timers_get_a_window_and_a_line_each(tmp_path: Path) -> None:
    """As tabelas listam os timers na ordem de `peripherals`."""
    text = render_all(_three(tmp_path), tmp_path)[tmp_path / "gen/map_pkg.vhd"]
    check_in("constant TIMER0_BASE : addr_st", text)
    check_in("constant TIMER2_INDEX : natural := 3;", text)
    check_in("constant TIMER_COUNT : natural := 3;", text)
    check_in("0 => TIMER0_INDEX,\n\t\t1 => TIMER1_INDEX,", text)
    check_in(
        "0 => IRQ_TIMER0,\n\t\t1 => IRQ_TIMER1,\n\t\t2 => IRQ_TIMER2", text
    )
    check_in("constant IRQ_TIMER0 : positive := 5;", text)
    check_in("constant IRQ_TIMER1 : positive := 7;", text)
    check_in("constant IRQ_TIMER2 : positive := 8;", text)
    check_in("constant PLIC_N_SOURCES     : positive := 8;", text)


def test_the_header_names_each_timer(tmp_path: Path) -> None:
    """O header do runtime tem a base e a linha de cada timer."""
    header = render_all(_three(tmp_path), tmp_path)[tmp_path / "gen/rv32.h"]
    check_in("#define RV32_TIMER1_BASE RV32_ADDRESS(0x80006100)", header)
    check_in("#define RV32_IRQ_TIMER0 RV32_ADDRESS(0x00000005)", header)
    check_in("#define RV32_IRQ_TIMER2 RV32_ADDRESS(0x00000008)", header)


def test_the_package_has_no_timer_constant(tmp_path: Path) -> None:
    """Os timers não viram constante do config_pkg."""
    path = _three(tmp_path)
    text = render_variant(load_platform(path), path, tmp_path)
    check_not_in("HAS_TIMER", text)


def test_no_timer_gives_empty_tables(tmp_path: Path) -> None:
    """Sem timers a contagem é zero e as tabelas ficam vazias."""
    platform = _platform([UART, CLINT, PLIC], [{"name": "UART", "id": 1}])
    path = write_zicsr_platform(tmp_path, platform)
    text = render_all(path, tmp_path)[tmp_path / "gen/map_pkg.vhd"]
    check_in("constant TIMER_COUNT : natural := 0;", text)
    check_in("TIMER_INDICES : integer_vector(0 to TIMER_COUNT - 1)", text)
    check_not_in("TIMER0", text)


def test_the_name_timer_is_still_a_timer(tmp_path: Path) -> None:
    """A entrada TIMER sem kind mantém a linha fixa."""
    timer = {"name": "TIMER", "base": "0x80000000", "size": 32}
    sources = [{"name": "UART", "id": 1}, {"name": "TIMER", "id": 5}]
    path = write_zicsr_platform(
        tmp_path, _platform([timer, UART, CLINT, PLIC], sources)
    )
    text = render_all(path, tmp_path)[tmp_path / "gen/map_pkg.vhd"]
    check_in("constant TIMER_COUNT : natural := 1;", text)
    check_in("0 => TIMER_INDEX", text)
    check_in("0 => IRQ_TIMER\n", text)
    check_in("constant IRQ_TIMER : positive := 5;", text)


def test_a_timer_without_a_source_takes_the_old_line(tmp_path: Path) -> None:
    """Um TIMER sem linha fixa cai na 5, onde o SoC sempre o pôs."""
    timer = {"name": "TIMER", "base": "0x80000000", "size": 32}
    path = write_zicsr_platform(
        tmp_path,
        _platform([timer, UART, CLINT, PLIC], [{"name": "UART", "id": 1}]),
    )
    check_equal(sources_of(load_platform(path)), [("UART", 1), ("TIMER", 5)])


@pytest.mark.parametrize("count", [0, 1, 3, 8])
def test_the_other_sources_never_move(tmp_path: Path, count: int) -> None:
    """As fontes listadas mantêm os números, haja os timers que for."""
    timers = [_timer(f"T{i}", 0x80006000 + 0x100 * i) for i in range(count)]
    listed = [
        {"name": "UART", "id": 1},
        {"name": "KEYS", "id": 4},
        {"name": "FLASH", "id": 6},
    ]
    path = write_zicsr_platform(
        tmp_path, _platform([*timers, CLINT, PLIC], listed)
    )
    found = sources_of(load_platform(path))
    check_equal(found[:3], [(s["name"], s["id"]) for s in listed])
    lines = [ident for _, ident in found[3:]]
    check_equal(lines, [5, 7, 8, 9, 10, 11, 12, 13][:count])


def test_timers_without_a_plic_have_no_line(tmp_path: Path) -> None:
    """Sem PLIC a tabela de linhas é zero."""
    platform = _platform([_timer("T0", 0x80006000), CLINT], None)
    path = write_zicsr_platform(tmp_path, platform)
    text = render_all(path, tmp_path)[tmp_path / "gen/map_pkg.vhd"]
    check_in("constant TIMER_COUNT : natural := 1;", text)
    check_in(
        "TIMER_IRQ_IDS : integer_vector(0 to TIMER_COUNT - 1) := (\n"
        "\t\t0 => 0",
        text,
    )


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"kind": "counter"}, r"T0\.kind must be one of \['gpio'"),
        ({"size": 16}, "V-P8 peripheral T0: a timer needs"),
        ({"name": "T-0"}, "V-P9 peripheral T-0"),
        ({"base": "0x80006020"}, "V-P2 peripheral T0"),
    ],
)
def test_a_wrong_timer_is_refused(
    tmp_path: Path, change: dict[str, Any], message: str
) -> None:
    """Tipo, tamanho da janela, nome e alinhamento são conferidos."""
    timer = _timer("T0", 0x80006000) | change
    path = write_zicsr_platform(
        tmp_path, _platform([timer, CLINT, PLIC], [{"name": "UART", "id": 1}])
    )
    with pytest.raises(ValueError, match=message):
        render_all(path, tmp_path)


def test_two_timers_may_not_overlap(tmp_path: Path) -> None:
    """As janelas de dois timers são conferidas como qualquer par."""
    timers = [_timer("T0", 0x80006000), _timer("T1", 0x80006000)]
    path = write_zicsr_platform(
        tmp_path,
        _platform([*timers, CLINT, PLIC], [{"name": "UART", "id": 1}]),
    )
    with pytest.raises(ValueError, match="V-P4"):
        render_all(path, tmp_path)


def test_a_timer_cannot_take_a_fixed_line(tmp_path: Path) -> None:
    """Um id de fonte que o SoC dá à UART é recusado."""
    sources = [{"name": "T0", "id": 1}]
    path = write_zicsr_platform(
        tmp_path,
        _platform([_timer("T0", 0x80006000), CLINT, PLIC], sources),
    )
    with pytest.raises(ValueError, match="V-P10 peripheral T0"):
        render_all(path, tmp_path)


def _spec(platform: dict[str, Any]) -> TopSpec:
    """Imita o topo, cujos generics de timer leem a plataforma."""
    return cast(TopSpec, SimpleNamespace(platform=platform))


def test_the_board_top_passes_the_timer_tables(tmp_path: Path) -> None:
    """O topo gerado dá ao SoC um timer por linha da tabela."""
    platform = load_platform(_three(tmp_path))
    check_equal(
        timer_generics(_spec(platform)),
        ["timer_indices => TIMER_INDICES", "timer_irq_ids => TIMER_IRQ_IDS"],
    )


def test_the_board_top_without_timers_is_unchanged() -> None:
    """Uma plataforma sem timer não soma generic ao topo."""
    check_equal(timer_generics(_spec({"peripherals": []})), [])


def test_the_file_uses_the_block_format(tmp_path: Path) -> None:
    """A plataforma tem blocos `memory` e periféricos por nome."""
    text = _three(tmp_path).read_text()
    check_in("memory:\n  boot:", text)
    check_in("peripherals:\n  UART:", text)
    check_in("  TIMER1:\n    base: '0x80006100'\n    kind: timer\n", text)
    check_not_in("- name:", text)


def test_a_timer_must_give_its_size(tmp_path: Path) -> None:
    """A entrada de um timer pede `size`, ao contrário do grupo."""
    timer = {"name": "T0", "kind": "timer", "base": "0x80006000"}
    path = write_zicsr_platform(
        tmp_path, _platform([timer, CLINT, PLIC], [{"name": "UART", "id": 1}])
    )
    with pytest.raises(ValueError, match=r"T0\.size is required"):
        render_all(path, tmp_path)

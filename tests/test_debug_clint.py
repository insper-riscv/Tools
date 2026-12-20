"""O CLINT da plataforma no Spike de depuração."""

import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from support import GCC, check, check_equal, check_in, check_not_in

from riscv_tools.debug_session import clint
from riscv_tools.debug_session.clint import (
    covers_boot_rom,
    move_clint,
    write_dtb,
)
from riscv_tools.process import NO_LIMIT, run_tool

DTS = """\
/ {
    soc {
        clint@2000000 {
            compatible = "riscv,clint0";
            reg = <0x00 0x2000000 0x00 0xc000>;
        };

        plic@c000000 {
            compatible = "riscv,plic0";
        };

        ns16550@10000000 {
            compatible = "ns16550a";
        };
    };
};
"""

# Arma o temporizador de máquina e sai com 0 pela interrupção.
TIMER = """\
    .section .text
    .global _start
_start:
    li t0, 0xE000BFF8
    lw t1, 0(t0)
    li t2, 0xE0004000
    addi t3, t1, 20
    sw t3, 0(t2)
    sw zero, 4(t2)
    la t4, trap
    csrw mtvec, t4
    li t4, 0x80
    csrw mie, t4
    csrsi mstatus, 8
1:  j 1b
    .balign 4
trap:
    la t0, tohost
    li t1, 1
    sw t1, 0(t0)
    sw zero, 4(t0)
2:  j 2b
    .section .tohost, "aw", @progbits
    .global tohost, fromhost
    .balign 8
tohost: .dword 0
fromhost: .dword 0
"""

SCRIPT = (
    "SECTIONS { . = 0x10000; .text : { *(.text*) } "
    ". = 0x12000; .tohost : { *(.tohost) } }\n"
)


def test_the_boot_rom_needs_its_address_free() -> None:
    """Uma memória sobre 0x1000 toma o lugar da ROM do Spike."""
    check(covers_boot_rom([(0x1000, 0x4000)]))
    check(covers_boot_rom([(0x0, 0x1800)]))
    check(not covers_boot_rom([(0x2000, 0x1000), (0x40000000, 0x1000)]))


def test_the_tree_keeps_only_the_clint_of_the_platform() -> None:
    """O CLINT muda de lugar e o PLIC e a UART do Spike saem."""
    text = move_clint(DTS, 0xE0000000, 0x10000)
    check_in("clint@e0000000", text)
    check_in("reg = <0x0 0xe0000000 0x0 0x10000>;", text)
    check_not_in("plic@", text)
    check_not_in("ns16550@", text)


def test_a_tree_without_a_clint_is_refused() -> None:
    """O Spike sempre escreve um, então a falta dele é um erro."""
    with pytest.raises(ValueError, match="CLINT"):
        move_clint("/ {\n};\n", 0xE0000000, 0x10000)


@pytest.mark.skipif(
    any(shutil.which(tool) is None for tool in (GCC, "spike", "dtc")),
    reason="needs a RISC-V GCC, Spike and dtc",
)
def test_a_timer_interrupt_arrives_at_the_clint_of_the_platform(
    tmp_path: Path,
) -> None:
    """Com a árvore, o mtime roda na base que a plataforma dá."""
    (tmp_path / "t.S").write_text(TIMER)
    (tmp_path / "t.ld").write_text(SCRIPT)
    elf = tmp_path / "t.elf"
    run_tool(
        [
            GCC,
            "-nostdlib",
            "-march=rv32im_zicsr",
            "-mabi=ilp32",
            "-T",
            str(tmp_path / "t.ld"),
            str(tmp_path / "t.S"),
            "-o",
            str(elf),
        ],
        check=True,
        timeout=NO_LIMIT,
    )
    command = [
        "spike",
        "--isa=rv32im_zicsr",
        "--priv=m",
        "-m0x10000:0x4000",
        str(elf),
    ]
    blob = write_dtb(command, (0xE0000000, 0x10000), tmp_path)
    done = run_tool(
        [*command[:-1], f"--dtb={blob}", "--pc=0x10000", str(elf)],
        check=False,
        capture_output=True,
        text=True,
        timeout=30.0,
    )
    check_equal(done.returncode, 0, done.stderr)


@pytest.mark.parametrize("failing", ["spike", "dtc"])
def test_a_tool_of_the_tree_that_fails_is_a_runtime_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, failing: str
) -> None:
    """O `debug` relata a falha com o erro da ferramenta."""

    def run(command: list[str], **_kwargs: object) -> Any:
        """Falha numa ferramenta e imprime uma árvore nas outras."""
        if Path(command[0]).name == failing:
            raise subprocess.CalledProcessError(1, command, "", "boom\n")
        return subprocess.CompletedProcess(command, 0, DTS, "")

    monkeypatch.setattr(clint, "run_tool", run)
    with pytest.raises(RuntimeError, match=f"{failing} failed: boom"):
        write_dtb(["spike", "a.elf"], (0xE0000000, 0x10000), tmp_path)

"""Testes do spike_exec."""

import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
from support import check_equal, check_false, link_bare

from riscv_tools.spike_exec import (
    SpikeTarget,
    prepared_elf,
    require_spike,
    spike_command,
    symbol_address,
)

GCC = "riscv32-unknown-elf-gcc"
NM = "riscv32-unknown-elf-nm"
OBJCOPY = "riscv32-unknown-elf-objcopy"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "htif_min"

needs_toolchain = pytest.mark.skipif(
    shutil.which(GCC) is None, reason=f"needs {GCC} on PATH"
)


def _fake_spike(tmp_path: Path, name: str, stderr: str) -> Path:
    script = tmp_path / name
    script.write_text(f"#!/bin/sh\necho '{stderr}' >&2\nexit 255\n")
    script.chmod(0o755)
    return script


def test_require_spike_missing_binary_points_at_setup_doc() -> None:
    """Sem o binário do Spike, o erro aponta o guia de instalação."""
    with pytest.raises(FileNotFoundError, match=r"SPIKE_SETUP\.md"):
        require_spike("spike-that-does-not-exist")


def test_require_spike_rejects_debug_module_at_address_zero(
    tmp_path: Path,
) -> None:
    """Spike com o módulo de debug no endereço zero é recusado."""
    fake = _fake_spike(
        tmp_path,
        "spike_unpatched",
        "devices at [0, 1000) and [0, 10000) overlap",
    )

    with pytest.raises(RuntimeError, match="debug module"):
        require_spike(str(fake))


def test_require_spike_accepts_a_binary_without_the_overlap(
    tmp_path: Path,
) -> None:
    """Um Spike sem a sobreposição é aceito."""
    fake = _fake_spike(tmp_path, "spike_patched", "some other error")

    check_equal(require_spike(str(fake)), str(fake))


def test_spike_command_lists_every_region_and_the_entry_point() -> None:
    """O comando do Spike lista toda região e o ponto de entrada."""
    target = SpikeTarget(
        spike_bin="spike",
        nm_bin="nm",
        isa="rv32im",
        mem_regions=[(0, 0x8000), (0x8000, 0x1000)],
        tohost_symbol="tohost",
    )
    cmd = spike_command(
        target,
        0x40,
        Path("t.elf"),
        ("+signature=s.txt",),
    )

    check_equal(
        cmd,
        [
            "spike",
            "--isa=rv32im",
            "-m0x0:0x8000,0x8000:0x1000",
            "--disable-dtb",
            "--pc=0x40",
            "+signature=s.txt",
            "t.elf",
        ],
    )


@needs_toolchain
def test_prepared_elf_adds_fromhost_and_extra_symbols(tmp_path: Path) -> None:
    """O ELF preparado ganha fromhost e símbolos extras."""
    elf = tmp_path / "t.elf"
    link_bare(
        [FIXTURES / "crt0.S", FIXTURES / "pass_asm.S"],
        FIXTURES / "link.ld",
        elf,
    )
    tohost = symbol_address(NM, elf, "tohost")

    with prepared_elf(
        OBJCOPY, NM, elf, "tohost", {"begin_signature": 0x80000100}
    ) as prepared:
        check_equal(symbol_address(NM, prepared, "fromhost"), tohost + 8)
        check_equal(
            symbol_address(NM, prepared, "begin_signature"), 0x80000100
        )

    check_false(prepared.exists())
    with pytest.raises(RuntimeError, match="fromhost"):
        symbol_address(NM, elf, "fromhost")


@needs_toolchain
def test_prepared_elf_aliases_a_custom_tohost_symbol(
    build_bare_elf: Callable[[str, str], Path],
) -> None:
    """O ELF preparado dá um apelido ao símbolo tohost próprio."""
    elf = build_bare_elf(
        ".globl _start\n_start: j _start\n"
        ".section .bss\n.balign 8\n.globl my_tohost\nmy_tohost: .space 8\n",
        "ENTRY(_start)\n"
        "SECTIONS { . = 0x80000000; .text : { *(.text*) } "
        ".bss : { *(.bss*) } }\n",
    )

    with prepared_elf(OBJCOPY, NM, elf, "my_tohost") as prepared:
        check_equal(
            symbol_address(NM, prepared, "tohost"),
            symbol_address(NM, elf, "my_tohost"),
        )

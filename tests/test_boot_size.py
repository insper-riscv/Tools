"""Testes da medida da boot memory contra a BOOT_MEMORY."""

import shutil
from pathlib import Path
from typing import Any

import pytest
from support import (
    GCC,
    MAP_REGIONS,
    MAP_RESERVED,
    dump_platform,
)

from riscv_tools.boot_size import (
    BootSize,
    boot_size_message,
    measure_boot_size,
)
from riscv_tools.boot_size.core import measure_script
from riscv_tools.cli import main
from riscv_tools.memory_map import render_all

OBJDUMP = "riscv32-unknown-elf-objdump"
# O que `wait_restart` reserva no começo da imagem da BOOT de teste.
RESERVED = 0x100
PLATFORM: dict[str, Any] = {
    "profile": "rv32i_zicsr",
    "boot": {"entry": "0x800", "wait_restart": "0x100"},
    "reserved": MAP_RESERVED,
    "regions": MAP_REGIONS,
    "generate": {"boot_ld": {"path": "out/boot_memory.ld"}},
}
BOOT = """\
    .section .text.reset
    .global _reset
_reset:
    j    start
    .section .text.wait_restart
start:
    li   t0, 1
#include "fragment.inc"
"""
needs_toolchain = pytest.mark.skipif(
    shutil.which(GCC) is None or shutil.which(OBJDUMP) is None,
    reason=f"needs {GCC} and {OBJDUMP} on PATH",
)


def _project(root: Path, nops: int, **changes: Any) -> Path:
    """Grava plataforma, script de link e boot memory de um tamanho.

    Parameters
    ----------
    root : Path
        A raiz do projeto.
    nops : int
        O número de instruções `nop` que o fragmento incluído contém.
    **changes
        Seções do primeiro nível da plataforma a substituir.

    Returns
    -------
    Path
        O arquivo de plataforma.
    """
    platform = root / "platform.yaml"
    platform.write_text(dump_platform({**PLATFORM, **changes}))
    for path, text in render_all(platform, root).items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    out = root / "out"
    out.mkdir(exist_ok=True)
    (out / "boot_memory.S").write_text(BOOT)
    (out / "fragment.inc").write_text(
        f"    .rept {nops}\n    nop\n    .endr\n"
    )
    return platform


def _measure(root: Path, platform: Path) -> BootSize:
    """Mede o projeto com o build sob a raiz."""
    return measure_boot_size(platform, root, root / "build")


def test_the_measure_script_drops_only_the_end_assert() -> None:
    """O `ASSERT` contra a memória sai, e a memória cresce."""
    text = (
        "MEMORY { m (rx) : ORIGIN = 0x0, LENGTH = 0x1000 }\n"
        'ASSERT(SIZEOF(.a) <= 4,\n  "a grew")\n'
        'ASSERT(. <= ORIGIN(m) + LENGTH(m),\n  "exceeds")\n'
    )
    out = measure_script(text)
    assert "a grew" in out
    assert "exceeds" not in out
    assert "LENGTH = 0x10000000" in out


@needs_toolchain
def test_a_boot_memory_that_fits_is_measured(tmp_path: Path) -> None:
    """O tamanho é onde a imagem termina, com a lacuna incluída."""
    size = _measure(tmp_path, _project(tmp_path, 16))
    assert size.limit == 2048
    assert size.base == "rv32i"
    assert size.used == RESERVED + 4 + 64
    assert size.fits is True
    assert "boot size OK: 324 of 2048 bytes (rv32i)" in boot_size_message(size)


@needs_toolchain
def test_the_bytes_are_counted_by_source_file(tmp_path: Path) -> None:
    """As instruções são atribuídas ao arquivo que as escreveu."""
    size = _measure(tmp_path, _project(tmp_path, 16))
    assert size.by_file == {"out/fragment.inc": 64, "out/boot_memory.S": 8}


@needs_toolchain
def test_a_boot_memory_that_is_too_big_is_reported(tmp_path: Path) -> None:
    """O estouro é medido em vez de recusado pelo linker."""
    size = _measure(tmp_path, _project(tmp_path, 800))
    assert size.used == RESERVED + 4 + 3200
    assert size.fits is False
    text = boot_size_message(size)
    assert "V-B3 the boot memory of platform.yaml assembles to 3460" in text
    assert "the BOOT_MEMORY has 2048, 1412 bytes over" in text
    assert "out/fragment.inc" in text


@needs_toolchain
def test_a_base_e_core_is_built_for_rv32e(tmp_path: Path) -> None:
    """A base do núcleo é o `-march` do build."""
    platform = _project(tmp_path, 2, profile="rv32e")
    assert _measure(tmp_path, platform).base == "rv32e"


def test_a_platform_without_a_boot_linker_script_is_refused(
    tmp_path: Path,
) -> None:
    """Não há boot memory para medir."""
    platform = _project(tmp_path, 2, generate={})
    with pytest.raises(ValueError, match=r"no generate\.boot_ld"):
        measure_boot_size(platform, tmp_path, tmp_path / "build")


@needs_toolchain
def test_the_subcommand_exits_one_when_the_boot_is_too_big(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """O `check-boot-size` falha com V-B3 e passa quando cabe."""
    argv = ["riscv-tools", "--root", str(tmp_path)]
    _project(tmp_path, 800)
    monkeypatch.setattr(
        "sys.argv", [*argv, "check-boot-size", "--platform", "platform.yaml"]
    )
    with pytest.raises(SystemExit) as caught:
        main()
    assert caught.value.code == 1
    assert "V-B3" in capsys.readouterr().err
    _project(tmp_path, 16)
    main()
    assert "boot size OK" in capsys.readouterr().out


def test_the_subcommand_exits_two_without_a_toolchain(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Compilador ausente é falha da ferramenta, e não do boot."""
    _project(tmp_path, 16)
    monkeypatch.setattr(
        "sys.argv",
        [
            "riscv-tools",
            "--root",
            str(tmp_path),
            "check-boot-size",
            "--platform",
            "platform.yaml",
            "--gcc",
            "no-such-gcc",
        ],
    )
    with pytest.raises(SystemExit) as caught:
        main()
    assert caught.value.code == 2
    assert "no-such-gcc" in capsys.readouterr().err

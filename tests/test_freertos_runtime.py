"""Teste de ponta a ponta dos arquivos do FreeRTOS, rodado no Spike.

Eles precisam de um GCC configurado com picolibc (a imagem `ci-elf` do
repositório Infra) e do Spike. O script de link, o código de partida e
as chamadas atômicas vêm do gerador, como um projeto os recebe.
"""

import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from freertos_support import freertos_platform
from support import (
    GCC,
    check_equal,
    check_in,
    dump_platform,
    has_picolibc,
)

from riscv_tools.memory_map import write_all
from riscv_tools.process import NO_LIMIT, run_tool
from riscv_tools.spike_exec import nm_listing, run_spike

NM = "riscv32-unknown-elf-nm"
SPIKE = "spike"
SYMBOL_FIELDS = 3
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "freertos_min"
MAIN = FIXTURE / "main.c"
SYMBOLS = FIXTURE / "symbols.S"

pytestmark = pytest.mark.skipif(
    not has_picolibc() or shutil.which(SPIKE) is None,
    reason="needs a picolibc GCC and Spike",
)


def _generate(tmp_path: Path, **section: Any) -> None:
    """Grava os três arquivos do mapa de memória dos testes."""
    platform = freertos_platform(**section)
    (tmp_path / "platform.yaml").write_text(dump_platform(platform))
    write_all(tmp_path / "platform.yaml", tmp_path)


def _link(
    tmp_path: Path, march: str, *, atomics: bool = True
) -> subprocess.CompletedProcess[str]:
    """Faz o link do programa de teste com os arquivos gerados."""
    sources = [tmp_path / "out" / "crt0.S", MAIN, SYMBOLS]
    if atomics:
        sources.append(tmp_path / "out" / "atomics.c")
    return run_tool(
        [
            GCC,
            f"-march={march}",
            "-mabi=ilp32",
            "-Os",
            "-ffreestanding",
            "--specs=picolibc.specs",
            "-nostartfiles",
            "-T",
            str(tmp_path / "out" / "freertos.ld"),
            "-Wl,--no-gc-sections",
            *map(str, sources),
            "-o",
            str(tmp_path / "t.elf"),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=NO_LIMIT,
    )


def _symbols(elf: Path) -> dict[str, int]:
    """Lê os símbolos de um ELF."""
    out = nm_listing(NM, elf)
    found: dict[str, int] = {}
    for line in out.splitlines():
        fields = line.split()
        if len(fields) == SYMBOL_FIELDS:
            found[fields[2]] = int(fields[0], 16)
    return found


def _spike(elf: Path, march: str) -> int:
    """Roda o ELF de `_start` no Spike e dá o código de saída."""
    entry = _symbols(elf)["_start"]
    cmd = [SPIKE, f"--isa={march}", "-m0x0:0x200000", "--disable-dtb"]
    return run_spike([*cmd, f"--pc={entry:#x}", str(elf)], 20.0).returncode


@pytest.mark.parametrize("march", ["rv32im_zicsr", "rv32ima_zicsr"])
def test_the_program_runs_with_and_without_the_a_extension(
    tmp_path: Path, march: str
) -> None:
    """Data, bss, TLS, a pilha e as operações atômicas funcionam."""
    _generate(tmp_path)
    done = _link(tmp_path, march)
    check_equal(done.returncode, 0, done.stderr)
    check_equal(_spike(tmp_path / "t.elf", march), 0)


def test_without_the_shim_a_core_without_a_does_not_link(
    tmp_path: Path,
) -> None:
    """As chamadas atômicas são o que o arquivo gerado fornece."""
    _generate(tmp_path)
    done = _link(tmp_path, "rv32im_zicsr", atomics=False)
    check_equal(done.returncode, 1)
    check_in("__atomic_", done.stderr)


def test_the_stack_ends_at_the_top_of_the_ram(tmp_path: Path) -> None:
    """`__stack_top` é o limite da RAM e o tamanho é o pedido."""
    _generate(tmp_path, stack_size="8K")
    check_equal(_link(tmp_path, "rv32im_zicsr").returncode, 0)
    found = _symbols(tmp_path / "t.elf")
    check_equal(found["__stack_top"], 0x2FBE0)
    check_equal(found["__stack_size"], 0x2000)
    check_equal(found["__stack_bottom"], 0x2FBE0 - 0x2000)


def test_the_heap_lies_between_the_bss_and_the_stack(tmp_path: Path) -> None:
    """Sem `heap_size`, o heap ocupa o que o programa deixa livre."""
    _generate(tmp_path)
    check_equal(_link(tmp_path, "rv32im_zicsr").returncode, 0)
    found = _symbols(tmp_path / "t.elf")
    check_equal(found["__heap_start"], found["__bss_end"])
    check_equal(found["__heap_end"], found["__stack_bottom"])


def test_a_heap_size_bounds_the_heap(tmp_path: Path) -> None:
    """Com `heap_size`, o heap termina esses bytes após o começo."""
    _generate(tmp_path, heap_size="16K")
    check_equal(_link(tmp_path, "rv32im_zicsr").returncode, 0)
    found = _symbols(tmp_path / "t.elf")
    check_equal(found["__heap_end"] - found["__heap_start"], 0x4000)


def test_the_atomics_build_with_the_warnings_as_errors(
    tmp_path: Path,
) -> None:
    """Os tipos batem com as declarações embutidas do GCC."""
    _generate(tmp_path)
    flags = ["-march=rv32im_zicsr", "-mabi=ilp32", "-Os", "-std=gnu23"]
    warnings = ["-Wall", "-Wextra", "-Werror", "--specs=picolibc.specs"]
    source = str(tmp_path / "out" / "atomics.c")
    output = str(tmp_path / "atomics.o")
    run_tool(
        [GCC, *flags, *warnings, "-c", source, "-o", output],
        check=True,
        timeout=NO_LIMIT,
    )

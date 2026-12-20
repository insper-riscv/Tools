"""Sessão real no Spike, com breakpoint, pilha, console e arquivo."""

import shutil
import sys
from pathlib import Path

import pytest
from debug_support import DEBUG_ARGS, write_debug_platform
from support import check_equal, check_in

from riscv_tools.process import NO_LIMIT, run_tool

GCC = "riscv32-unknown-elf-gcc"
GXX = "riscv32-unknown-elf-g++"
# O Spike com o Debug Module em 0: a ROM de depuração dele não funciona
# noutro endereço.
NEEDED = (GCC, GXX, "riscv32-unknown-elf-gdb", "openocd", "spike-debug")

pytestmark = pytest.mark.skipif(
    any(shutil.which(tool) is None for tool in NEEDED),
    reason=f"needs {', '.join(NEEDED)} on PATH",
)

PROGRAM = """\
#include <stdio.h>

volatile int result;

{linkage} int square(int value)
{{
    int squared = value * value;
    return squared;
}}

int main(void)
{{
    result = square(7);
    printf("result %d\\n", result);
    char line[32] = {{0}};
    FILE *file = fopen("input.txt", "r");
    if (file != nullptr && fgets(line, sizeof line, file) != nullptr) {{
        printf("read %s", line);
    }}
    if (file != nullptr) {{
        fclose(file);
    }}
    return 0;
}}
"""

LINK = [
    "-march=rv32im",
    "-mabi=ilp32",
    "-g",
    "-O0",
    "--specs=picolibc.specs",
    "--oslib=semihost",
    "--crt0=semihost",
    "-Wl,--defsym=__flash=0x1000",
    "-Wl,--defsym=__flash_size=0x1f000",
    "-Wl,--defsym=__ram=0x40000000",
    "-Wl,--defsym=__ram_size=0x10000",
]


@pytest.mark.parametrize(
    ("compiler", "source", "standard", "linkage"),
    [
        (GCC, "program.c", "-std=gnu23", "static"),
        (GXX, "program.cpp", "-std=gnu++23", 'extern "C"'),
    ],
)
def test_break_inspect_continue_and_semihosting(
    tmp_path: Path,
    compiler: str,
    source: str,
    standard: str,
    linkage: str,
) -> None:
    """Para numa linha, vê a pilha, imprime e lê um arquivo do host."""
    write_debug_platform(tmp_path, "M", "124K")
    (tmp_path / "input.txt").write_text("from the host\n", encoding="utf-8")
    code = tmp_path / source
    code.write_text(PROGRAM.format(linkage=linkage), encoding="utf-8")
    run_tool(
        [compiler, standard, *LINK, code, "-o", "program.elf"],
        cwd=tmp_path,
        check=True,
        timeout=NO_LIMIT,
    )
    commands = [
        "break square",
        "continue",
        "next",
        "print squared",
        "backtrace",
        "break _exit",
        "continue",
    ]
    done = run_tool(
        [
            sys.executable,
            "-m",
            "riscv_tools.cli",
            "--root",
            tmp_path,
            *DEBUG_ARGS,
            "--jtag-port",
            "9834",
            "--gdb-port",
            "3343",
            "--out",
            "logs",
            *(arg for command in commands for arg in ("-ex", command)),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=180,
    )
    output = done.stdout + done.stderr
    check_equal(done.returncode, 0, output)
    check_in("= 49", output)
    check_in("in main ()", output)
    check_in("result 49", output)
    check_in("read from the host", output)


def test_a_failing_program_fails_the_session(tmp_path: Path) -> None:
    """O status do programa chega ao de `debug`, e não o do GDB."""
    write_debug_platform(tmp_path, "M", "124K")
    code = tmp_path / "failing.c"
    code.write_text("int main(void) { return 3; }\n", encoding="utf-8")
    run_tool(
        [GCC, "-std=gnu23", *LINK, code, "-o", "program.elf"],
        cwd=tmp_path,
        check=True,
        timeout=NO_LIMIT,
    )
    done = run_tool(
        [
            sys.executable,
            "-m",
            "riscv_tools.cli",
            "--root",
            tmp_path,
            *DEBUG_ARGS,
            "--jtag-port",
            "9835",
            "--gdb-port",
            "3344",
            "-ex",
            "continue",
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=180,
    )
    check_equal(done.returncode, 3, done.stdout + done.stderr)

"""Tests for the rv32_test.h generated for the HTIF convention."""

import shutil
from pathlib import Path

import pytest
from support import check_equal, check_in

from riscv_tools.compiler.build import C_STANDARD_FLAGS
from riscv_tools.htif import generate_header, write_header
from riscv_tools.process import NO_LIMIT, run_tool

TOHOST = 0x0002FFF0


def test_addresses_follow_tohost() -> None:
    """The fromhost word sits 8 bytes above tohost."""
    text = generate_header(TOHOST)
    check_in("RV32_TOHOST_ADDR   ((volatile unsigned int *)0x0002FFF0)", text)
    check_in("RV32_FROMHOST_ADDR ((volatile unsigned int *)0x0002FFF8)", text)


def test_fail_encoding_and_model_macros() -> None:
    """A failure is (code << 1) | 1, with the ACT4 model macro names."""
    text = generate_header(0x43FFFFE8)
    check_in("(code << 1) | 1", text)
    check_in("#define RVMODEL_HALT_PASS", text)
    check_in("#define RVMODEL_HALT_FAIL(code)", text)


def test_noreturn_uses_the_standard_attribute() -> None:
    """The header declares rv32_wait_restart with C23 [[noreturn]]."""
    text = generate_header(TOHOST)
    check_in("[[noreturn]] extern void rv32_wait_restart(void);", text)
    check_equal("__attribute__" in text, False)


def test_write_header(tmp_path: Path) -> None:
    """The file holds exactly the generated text."""
    out = tmp_path / "rv32_test.h"
    write_header(TOHOST, out)
    check_equal(out.read_text(encoding="utf-8"), generate_header(TOHOST))


@pytest.mark.skipif(
    shutil.which("gcc") is None, reason="needs a host C compiler"
)
def test_header_compiles(tmp_path: Path) -> None:
    """Every macro of the header compiles without a warning."""
    write_header(TOHOST, tmp_path / "rv32_test.h")
    src = tmp_path / "t.c"
    src.write_text(
        '#include "rv32_test.h"\n'
        "void a(void) { RV32_PASS(); }\n"
        "void b(void) { RV32_FAIL(); }\n"
        "void c(void) { RV32_FAIL(7); }\n"
        "void d(int x) { RV32_FAIL(x + 2); }\n"
        "void e(void) { RVMODEL_HALT_PASS; }\n"
        "void f(void) { RVMODEL_HALT_FAIL(3); }\n",
        encoding="utf-8",
    )
    result = run_tool(
        [
            "gcc",
            "-fsyntax-only",
            *C_STANDARD_FLAGS,
            "-I",
            str(tmp_path),
            str(src),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=NO_LIMIT,
    )
    check_equal(result.returncode, 0, result.stderr)

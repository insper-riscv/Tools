"""rv32_test.h: código de falha grande e fromhost da configuração."""

import shutil
from pathlib import Path

import pytest
from support import check_equal, check_in

from riscv_tools.compiler.build import C_STANDARD_FLAGS
from riscv_tools.htif import generate_header, write_header
from riscv_tools.process import NO_LIMIT, allow_only, run_tool

TOHOST = 0x0002FFF0


def test_fromhost_comes_from_the_config() -> None:
    """Um fromhost separado do tohost é o que vai no cabeçalho."""
    text = generate_header(TOHOST, 0x00030000)
    check_in("RV32_FROMHOST_ADDR ((volatile unsigned int *)0x00030000)", text)


def test_the_written_header_has_that_fromhost(tmp_path: Path) -> None:
    """O `write_header` repassa o endereço."""
    out = tmp_path / "rv32_test.h"
    write_header(TOHOST, out, 0x00030000)
    check_in("*)0x00030000)", out.read_text(encoding="utf-8"))


@pytest.mark.skipif(
    shutil.which("gcc") is None, reason="needs a host C compiler"
)
@pytest.mark.parametrize("code", ["0x80000000u", "0xFFFFFFFFu"])
def test_a_large_failure_code_is_not_a_pass(tmp_path: Path, code: str) -> None:
    """`(code << 1) | 1` não pode dar a volta e virar 1."""
    header = generate_header(TOHOST).replace(
        f"((volatile unsigned int *)0x{TOHOST:08X})", "fake_tohost"
    )
    (tmp_path / "rv32_test.h").write_text(header, encoding="utf-8")
    source = tmp_path / "t.c"
    source.write_text(
        "#include <stdio.h>\n"
        "#include <stdlib.h>\n"
        "static unsigned int fake_tohost[2];\n"
        '#include "rv32_test.h"\n'
        "void rv32_wait_restart(void) {\n"
        '    printf("%u", fake_tohost[0]);\n'
        "    exit(0);\n"
        "}\n"
        f"int main(void) {{ RV32_FAIL_CODE({code}); }}\n",
        encoding="utf-8",
    )
    binary = tmp_path / "t"
    run_tool(
        ["gcc", *C_STANDARD_FLAGS, str(source), "-o", str(binary)],
        check=True,
        capture_output=True,
        text=True,
        timeout=NO_LIMIT,
    )
    done = run_tool(
        [str(binary)],
        check=True,
        capture_output=True,
        text=True,
        allowed=allow_only(binary),
        timeout=NO_LIMIT,
    )
    check_equal(done.stdout, str(0xFFFFFFFF))

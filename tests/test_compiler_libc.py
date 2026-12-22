"""Testes de compiler_libc."""

import subprocess
from pathlib import Path

import pytest
from support import GCC, ISA_SECTION, has_picolibc, tc

from riscv_tools.compiler import (
    BuildSetup,
    LinkSetup,
    compile_test,
    libc_flags,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "htif_min"


needs_picolibc = pytest.mark.skipif(
    not has_picolibc(), reason=f"needs a {GCC} configured with picolibc"
)


def test_libc_flags_defaults_to_no_libc() -> None:
    """As flags de libc têm como padrão não usar libc."""
    assert libc_flags(tc({})) == ["-nostdlib"]


def test_libc_flags_picolibc_keeps_sections_the_script_does_not_reach() -> (
    None
):
    """Com picolibc ficam as seções que o script não alcança."""
    assert libc_flags(tc({"libc": "picolibc"})) == (
        [
            "--specs=picolibc.specs",
            "-Wl,--no-gc-sections",
        ]
    )


def test_libc_flags_rejects_an_unknown_library() -> None:
    """As flags de libc recusam uma biblioteca desconhecida."""
    with pytest.raises(ValueError, match=r"toolchain\.libc"):
        libc_flags(tc({"libc": "glibc"}))


def _compile(tmp_path: Path, libc: str) -> Path:
    src = tmp_path / "src.c"
    src.write_text(
        "#include <string.h>\n"
        'volatile const char *volatile text = "riscv";\n'
        "volatile unsigned int result;\n"
        "int main(void) {\n"
        "    result = (unsigned int)strlen((const char *)text);\n"
        "    return 0;\n"
        "}\n"
    )
    setup = BuildSetup(
        toolchain=tc(
            {
                "gcc": GCC,
                "objcopy": "riscv32-unknown-elf-objcopy",
                "libc": libc,
            }
        ),
        isa=ISA_SECTION,
        default_timeout_seconds=5.0,
        include_dir=tmp_path,
        link=LinkSetup(crt0=FIXTURES / "crt0.S", linker=FIXTURES / "link.ld"),
    )
    bin_, _march, _kind, _timeout = compile_test(
        setup, src, "strlen_test", tmp_path / "build"
    )
    return bin_


@needs_picolibc
def test_picolibc_provides_libc_functions(tmp_path: Path) -> None:
    """A picolibc fornece as funções da libc."""
    assert _compile(tmp_path, "picolibc").is_file()


@needs_picolibc
def test_no_libc_leaves_libc_functions_undefined(tmp_path: Path) -> None:
    """Sem libc, as funções da libc ficam indefinidas."""
    with pytest.raises(subprocess.CalledProcessError):
        _compile(tmp_path, "none")

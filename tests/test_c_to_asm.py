"""Testes do `c_to_asm`, com a chamada ao GCC substituída."""

from pathlib import Path
from typing import Any

import pytest
from support import check, check_equal, check_in

from riscv_tools.c_to_asm import c_to_asm, core

ISA = {"base": "i", "canonical_order": "MAFDQLCBJTPVNH"}


def _record_gcc(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Guarda os argumentos de cada chamada ao GCC, sem rodá-lo."""
    calls: list[list[str]] = []

    def fake(_toolchain: dict[str, Any], args: list[str]) -> None:
        calls.append(args)

    monkeypatch.setattr(core, "run_gcc", fake)
    return calls


def test_an_assembly_source_is_copied_without_the_compiler(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Um `.S` vai inalterado para a saída, em pasta criada na hora."""
    calls = _record_gcc(monkeypatch)
    source = tmp_path / "a.S"
    source.write_text("  addi x1, x0, 1\n")
    target = tmp_path / "out" / "a.s"
    result = c_to_asm({}, ISA, source, target, tmp_path)
    check_equal(result, target)
    check_equal(target.read_text(), "  addi x1, x0, 1\n")
    check_equal(calls, [])


def test_a_c_source_is_compiled_for_the_march_of_its_header(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """O `// RV32_EXT:` define o `-march`, e a saída é `-S`."""
    calls = _record_gcc(monkeypatch)
    source = tmp_path / "a.c"
    source.write_text("// RV32_EXT: M\nint main(void) { return 0; }\n")
    target = tmp_path / "asm" / "a.s"
    include = tmp_path / "include"
    c_to_asm({"gcc": "gcc"}, ISA, source, target, include)
    check_equal(len(calls), 1)
    args = calls[0]
    check(any(a.startswith("-march=rv32im") for a in args))
    check_in("-S", args)
    check_in(f"-I{include}", args)
    check_equal(args[-3:], [str(source), "-o", str(target)])

"""Testes de `toolchain.cflags` e `paths.include_dirs`, sem GCC."""

from pathlib import Path
from typing import Any

import pytest
from support import ISA, check_equal, check_in, check_not_in

from riscv_tools.cli.toolchain import build_setup, include_dirs
from riscv_tools.compiler import (
    BuildSetup,
    LinkSetup,
    c_flags,
    compile_test,
    include_flags,
)
from riscv_tools.compiler import build as compiler_build

Calls = list[list[str]]


def _record(monkeypatch: pytest.MonkeyPatch) -> Calls:
    """Troca o compilador por um registrador das linhas do gcc."""
    calls: Calls = []

    def run_gcc(_toolchain_cfg: dict[str, Any], args: list[str]) -> None:
        calls.append(args)

    def elf_to_bin(*_args: object) -> None:
        return None

    def require_libstdcxx(*_args: object) -> None:
        return None

    monkeypatch.setattr(compiler_build, "run_gcc", run_gcc)
    monkeypatch.setattr(compiler_build, "elf_to_bin", elf_to_bin)
    monkeypatch.setattr(compiler_build, "require_libstdcxx", require_libstdcxx)
    return calls


def _setup(tmp_path: Path, toolchain: dict[str, Any]) -> BuildSetup:
    return BuildSetup(
        toolchain_cfg={"gcc": "riscv32-unknown-elf-gcc", **toolchain},
        isa_cfg=ISA,
        default_timeout_seconds=5.0,
        include_dir=tmp_path / "include",
        include_dirs=[tmp_path / "kernel", tmp_path / "port"],
        link=LinkSetup(extra_sources=[tmp_path / "queue.c"]),
    )


def _source(tmp_path: Path, name: str) -> Path:
    path = tmp_path / name
    path.write_text("int main(void) { return 0; }\n")
    return path


def test_cflags_default_to_none() -> None:
    """Sem `cflags`, um fonte não recebe nenhuma flag extra."""
    check_equal(c_flags({}), [])


def test_cflags_are_read_as_given() -> None:
    """As flags saem na ordem em que foram escritas."""
    cfg = {"cflags": ["-DCONFIG_X=1", "-Wno-unused-parameter"]}
    check_equal(c_flags(cfg), ["-DCONFIG_X=1", "-Wno-unused-parameter"])


def test_cflags_must_be_a_list_of_strings() -> None:
    """Uma string solta seria lida letra a letra, e é recusada."""
    with pytest.raises(ValueError, match=r"toolchain\.cflags"):
        c_flags({"cflags": "-DX=1"})


def test_include_dirs_default_to_none(tmp_path: Path) -> None:
    """Sem `include_dirs`, o projeto só tem `include_dir`."""
    check_equal(include_dirs({"paths": {}}, tmp_path), [])


def test_include_dirs_are_under_the_project_root(tmp_path: Path) -> None:
    """Cada pasta é resolvida a partir da raiz, em ordem."""
    cfg = {"paths": {"include_dirs": ["extern/kernel", "port"]}}
    check_equal(
        include_dirs(cfg, tmp_path),
        [tmp_path / "extern" / "kernel", tmp_path / "port"],
    )


def test_include_dirs_must_be_a_list_of_strings(tmp_path: Path) -> None:
    """Uma string solta é recusada, com o nome da chave."""
    with pytest.raises(ValueError, match=r"paths\.include_dirs"):
        include_dirs({"paths": {"include_dirs": "port"}}, tmp_path)


def test_build_setup_carries_the_include_dirs(tmp_path: Path) -> None:
    """O setup do projeto recebe as pastas da configuração."""
    cfg = {
        "toolchain": {"gcc": "gcc", "objcopy": "objcopy"},
        "isa": ISA,
        "quartus": {"default_timeout_seconds": 5.0},
        "paths": {"include_dir": "include", "include_dirs": ["port"]},
    }
    setup = build_setup(cfg, tmp_path)
    check_equal(setup.include_dirs, [tmp_path / "port"])


def test_include_flags_put_the_include_dir_first(tmp_path: Path) -> None:
    """`include_dir` vem primeiro, depois as pastas extras em ordem."""
    check_equal(
        include_flags(_setup(tmp_path, {})),
        [
            f"-I{tmp_path / 'include'}",
            f"-I{tmp_path / 'kernel'}",
            f"-I{tmp_path / 'port'}",
        ],
    )


def test_a_c_test_gets_the_cflags_and_every_include(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """O teste e seus fontes extras são compilados por uma linha gcc."""
    calls = _record(monkeypatch)
    setup = _setup(tmp_path, {"cflags": ["-DCONFIG_X=1"]})
    compile_test(setup, _source(tmp_path, "src.c"), "t", tmp_path / "build")
    line = calls[0]
    check_equal(len(calls), 1)
    check_in("-DCONFIG_X=1", line)
    check_in(f"-I{tmp_path / 'kernel'}", line)
    check_in(str(tmp_path / "queue.c"), line)


def test_a_project_without_the_keys_builds_the_same_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sem nenhuma das chaves, o gcc só recebe as flags antigas."""
    calls = _record(monkeypatch)
    setup = BuildSetup(
        toolchain_cfg={"gcc": "riscv32-unknown-elf-gcc"},
        isa_cfg=ISA,
        default_timeout_seconds=5.0,
        include_dir=tmp_path / "include",
    )
    compile_test(setup, _source(tmp_path, "src.c"), "t", tmp_path / "build")
    line = calls[0]
    check_equal(len(calls), 1)
    check_equal(
        [flag for flag in line if flag.startswith("-I")],
        [f"-I{tmp_path / 'include'}"],
    )


def test_a_cxx_test_gives_the_cflags_to_its_c_extras_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """O fonte C++ usa `cxx_options` e os extras em C usam `cflags`."""
    calls = _record(monkeypatch)
    setup = _setup(
        tmp_path,
        {
            "libc": "picolibc",
            "cxx": True,
            "cflags": ["-DCONFIG_X=1", "-fno-rtti"],
            "cxx_options": ["-fno-exceptions"],
        },
    )
    compile_test(setup, _source(tmp_path, "src.cc"), "t", tmp_path / "build")
    check_equal(len(calls), 2)
    extras, main = calls[0], calls[1]
    check_in("-DCONFIG_X=1", extras)
    check_not_in("-fno-rtti", extras)
    check_not_in("-DCONFIG_X=1", main)
    check_in("-fno-exceptions", main)
    check_in(f"-I{tmp_path / 'port'}", extras)
    check_in(f"-I{tmp_path / 'port'}", main)

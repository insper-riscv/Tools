"""Testes do cli_compile."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml
from cxx_support import has_libstdcxx
from support import (
    C_ADD_SOURCE,
    C_MEM_SOURCE,
    check,
    check_equal,
    check_false,
    check_in,
    compile_args,
    read_manifest,
    toolchain_section,
    write_c_test,
    write_config,
    write_rv32_header,
)

from riscv_tools import flash_image, run_log, spike_run
from riscv_tools.cli import (
    cmd_compile,
    cmd_spike_run,
    discover_tests,
    spike_cmd,
)

GCC = "riscv32-unknown-elf-gcc"
SPIKE = "spike"


def _make_project(root: Path) -> None:
    write_c_test(root, "add", C_ADD_SOURCE)
    write_c_test(root, "mem", C_MEM_SOURCE)

    (root / "asm" / "raw").mkdir(parents=True)
    (root / "asm" / "raw" / "src.S").write_text(
        ".section .text\n.globl main\nmain:\n    jal x0, main\n"
    )

    write_rv32_header(root, 0x00003FF0)
    (root / "crt0.S").write_text(
        ".section .text\n"
        ".globl _start\n"
        ".globl rv32_wait_restart\n"
        "_start:\n"
        "    la sp, _stack_top\n"
        "    call main\n"
        "rv32_wait_restart:\n"
        "    li t0, 1\n"
        "    la t1, tohost\n"
        "    sw t0, 0(t1)\n"
        "1:  j 1b\n"
        '.section .tohost,"aw",@nobits\n'
        ".balign 8\n"
        ".globl tohost\n"
        "tohost: .space 8\n"
        ".globl fromhost\n"
        "fromhost: .space 8\n"
    )
    (root / "link.ld").write_text(
        "ENTRY(_start)\n"
        "SECTIONS {\n"
        "    . = 0x00000000;\n"
        "    .text : { *(.text*) }\n"
        "    .data : { *(.data*) }\n"
        "    . = 0x8000;\n"
        "    .bss : { *(.bss*) *(COMMON) }\n"
        "    .tohost (NOLOAD) : { *(.tohost) }\n"
        "    _stack_top = 0x9000;\n"
        "}\n"
    )

    write_config(
        root,
        {
            "toolchain": toolchain_section(),
            "paths": {
                "include_dir": "include",
                "crt0": "crt0.S",
                "linker_script": "link.ld",
                "build_dir": "build",
                "c_dir": "c",
                "asm_dir": "asm",
            },
            "quartus": {"default_timeout_seconds": 5},
            "memory": {
                "instr_base": 0,
                "instr_words": 8192,
                "data_base": 0x8000,
                "data_words": 1024,
            },
        },
    )


def _no_log(*_args: object, **_kwargs: object) -> None:
    return None


def _cfg_dict(root: Path) -> dict[str, Any]:
    return yaml.safe_load((root / "config.yaml").read_text())


@pytest.mark.skipif(
    not has_libstdcxx("rv32i"),
    reason=f"needs {GCC} with picolibc and libstdc++",
)
def test_cmd_compile_asm_lists_a_cpp_test(tmp_path: Path) -> None:
    """O teste C++ sai em .s com o g++ e os cabeçalhos da libstdc++."""
    _make_project(tmp_path)
    source = tmp_path / "c" / "cxx" / "src.cpp"
    source.parent.mkdir()
    source.write_text(
        "#include <array>\n"
        "int main() { std::array<int, 2> a{1, 2}; return a[0] - 1; }\n",
        encoding="utf-8",
    )
    cfg = _cfg_dict(tmp_path)
    cfg["toolchain"] = toolchain_section(libc="picolibc", cxx=True)
    del cfg["paths"]["crt0"], cfg["paths"]["linker_script"]
    write_config(tmp_path, cfg)

    cmd_compile(compile_args(tmp_path, "asm", only=["cxx"]))

    listing = tmp_path / "build" / "asm" / "cxx.s"
    check_in("main", listing.read_text(encoding="utf-8"))


def test_discover_tests_finds_c_and_asm_sorted_by_name(tmp_path: Path) -> None:
    """A descoberta acha testes C e asm, ordenados por nome."""
    _make_project(tmp_path)

    sources = discover_tests(tmp_path, _cfg_dict(tmp_path))

    check_equal([s.parent.name for s in sources], ["add", "mem", "raw"])
    check_equal(sources[0].name, "src.c")
    check_equal(sources[2].name, "src.S")


def test_discover_tests_empty_when_no_folders(tmp_path: Path) -> None:
    """A descoberta vem vazia quando não há pastas de teste."""
    (tmp_path / "c").mkdir()
    (tmp_path / "asm").mkdir()
    (tmp_path / "config.yaml").write_text(
        yaml.safe_dump({"paths": {"c_dir": "c", "asm_dir": "asm"}})
    )

    check_equal(discover_tests(tmp_path, _cfg_dict(tmp_path)), [])


@pytest.mark.skipif(
    shutil.which(GCC) is None or shutil.which(SPIKE) is None,
    reason=f"needs {GCC} and {SPIKE} on PATH",
)
def test_cmd_compile_mif_builds_every_kind(tmp_path: Path) -> None:
    """O `cmd_compile` em mif compila todos os tipos."""
    _make_project(tmp_path)

    cmd_compile(compile_args(tmp_path, "mif"))

    manifest = read_manifest(tmp_path, "real")
    check_equal({e["name"] for e in manifest}, {"add", "mem", "raw"})
    mem_entry = next(e for e in manifest if e["name"] == "mem")
    check_equal(mem_entry["kind"], "memory")
    golden_path = tmp_path / mem_entry["golden"]
    check_equal(
        json.loads(golden_path.read_text()),
        {
            "0x00000000": 17,
            "0x00000001": 17,
            "0x00000002": 17,
            "0x00000003": 17,
        },
    )


@pytest.mark.skipif(
    shutil.which(GCC) is None or shutil.which(SPIKE) is None,
    reason=f"needs {GCC} and {SPIKE} on PATH",
)
def test_cmd_compile_only_builds_just_the_named_tests(
    tmp_path: Path,
) -> None:
    """O `cmd_compile` com `only` compila só os testes citados."""
    _make_project(tmp_path)

    cmd_compile(compile_args(tmp_path, "mif", only=["add", "raw"]))

    manifest = read_manifest(tmp_path, "real")
    check_equal([e["name"] for e in manifest], ["add", "raw"])
    check_false((tmp_path / "build" / "real" / "mem.mif").exists())


def test_cmd_compile_only_rejects_an_unknown_test(tmp_path: Path) -> None:
    """O `cmd_compile` com `only` recusa um teste desconhecido."""
    _make_project(tmp_path)

    with pytest.raises(SystemExit):
        cmd_compile(compile_args(tmp_path, "mif", only=["add,nope"]))


@pytest.mark.skipif(
    shutil.which(GCC) is None or shutil.which(SPIKE) is None,
    reason=f"needs {GCC} and {SPIKE} on PATH",
)
def test_cmd_compile_hex_builds_every_kind(tmp_path: Path) -> None:
    """O `cmd_compile` em hex compila todos os tipos."""
    _make_project(tmp_path)

    cmd_compile(compile_args(tmp_path, "hex"))

    manifest = read_manifest(tmp_path, "sim")
    check_equal({e["name"] for e in manifest}, {"add", "mem", "raw"})
    mem_entry = next(e for e in manifest if e["name"] == "mem")
    check_equal(mem_entry["kind"], "memory")
    check(mem_entry["hex"].endswith("mem.hex"))
    check((tmp_path / mem_entry["golden"]).is_file())


@pytest.mark.skipif(
    shutil.which(GCC) is None or shutil.which(SPIKE) is None,
    reason=f"needs {GCC} and {SPIKE} on PATH",
)
def test_cmd_spike_run_passes_compiled_tests(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # O run_log.start redireciona o stdout do processo para um tee de
    # log, que não convive com a captura do próprio pytest.
    """O `cmd_spike_run` aprova os testes compilados."""
    monkeypatch.setattr(run_log, "start", _no_log)
    _make_project(tmp_path)
    cmd_compile(compile_args(tmp_path, "mif"))

    args = compile_args(tmp_path, "mif", only="add,mem")
    cmd_spike_run(args)

    out = capsys.readouterr().out
    check_in("PASS  add", out)
    check_in("PASS  mem", out)


@pytest.mark.skipif(
    shutil.which(GCC) is None or shutil.which(SPIKE) is None,
    reason=f"needs {GCC} and {SPIKE} on PATH",
)
def test_cmd_spike_run_rejects_a_test_missing_from_the_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """O `cmd_spike_run` recusa um teste ausente do manifesto."""
    monkeypatch.setattr(run_log, "start", _no_log)
    _make_project(tmp_path)
    cmd_compile(compile_args(tmp_path, "mif"))

    args = compile_args(tmp_path, "mif", only="nope")
    with pytest.raises(SystemExit):
        cmd_spike_run(args)


@pytest.mark.skipif(
    shutil.which(GCC) is None or shutil.which(SPIKE) is None,
    reason=f"needs {GCC} and {SPIKE} on PATH",
)
def test_cmd_compile_hex_uses_the_verilog_format_when_configured(
    tmp_path: Path,
) -> None:
    """O `cmd_compile` em hex usa o formato verilog se configurado."""
    _make_project(tmp_path)
    cfg = _cfg_dict(tmp_path)
    cfg["sim"] = {"hex_format": "verilog"}
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(cfg))

    cmd_compile(compile_args(tmp_path, "hex"))

    hex_text = (tmp_path / "build" / "sim" / "add.hex").read_text()
    check(hex_text.startswith("@00000000\n"))


@pytest.mark.skipif(
    shutil.which(GCC) is None or shutil.which(SPIKE) is None,
    reason=f"needs {GCC} and {SPIKE} on PATH",
)
def test_cmd_compile_packs_the_image_of_the_bank(tmp_path: Path) -> None:
    """Com flash_image no config, o mif começa com o cabeçalho."""
    _make_project(tmp_path)
    config = _cfg_dict(tmp_path)
    config["flash_image"] = {"bank": "A", "version": 3}
    config["instr_banks"] = {
        "banks": [{"name": "A", "base": 0x1000, "size": 0x7000}]
    }
    write_config(tmp_path, config)

    cmd_compile(compile_args(tmp_path, "mif", ["add"]))

    mif = (tmp_path / "build" / "real" / "add.mif").read_text().upper()
    check_in(f"{0x1000 // 4:04X} : {flash_image.MAGIC:08X}", mif)


@pytest.mark.parametrize(
    ("header", "expected"),
    [("", 60), ("// RV32_TIMEOUT_S: 7\n", 7)],
)
def test_cmd_spike_run_times_out_by_header_or_emulator(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    header: str,
    expected: float,
) -> None:
    """O timeout de placa no manifesto não limita o Spike."""
    seen: list[float] = []

    def run_elf(
        _target: object, _elf: object, timeout_s: float
    ) -> spike_run.SpikeRunResult:
        seen.append(timeout_s)
        return spike_run.SpikeRunResult(True, 0, "")

    def elf(*_args: object) -> Path:
        return tmp_path / "add.elf"

    monkeypatch.setattr(run_log, "start", _no_log)
    monkeypatch.setattr(spike_run, "run_elf", run_elf)
    monkeypatch.setattr(spike_cmd, "spike_elf", elf)
    _make_project(tmp_path)
    (tmp_path / "c" / "add" / "src.c").write_text(header + C_ADD_SOURCE)
    manifest = tmp_path / "build" / "real" / "manifest.json"
    manifest.parent.mkdir(parents=True)
    entry = {"name": "add", "march": "rv32i", "timeout_s": 5}
    manifest.write_text(json.dumps([entry]))

    cmd_spike_run(compile_args(tmp_path, "mif", only="add"))

    check_equal(seen, [expected])

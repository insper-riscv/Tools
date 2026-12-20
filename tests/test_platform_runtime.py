"""Testes de ponta a ponta do runtime picolibc (sem crt0 nem linker).

O projeto em teste (fixtures/platform_min/) descreve a plataforma num
arquivo de specs do GCC e fornece só o `_exit`, a memória de boot e um
substituto para o Spike. Os testes provam que os programas compilam e
ligam sem mais nada, que um programa pode retornar de main, que o Spike
gera os goldens da imagem que o hardware carrega e que a imagem começa
onde a memória de boot salta.
"""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml
from support import (
    C_ADD_SOURCE,
    C_MEM_SOURCE,
    GCC,
    ISA,
    check,
    check_equal,
    check_in,
    check_not_equal,
    compile_args,
    has_picolibc,
    read_manifest,
    toolchain_section,
    write_c_test,
    write_config,
    write_rv32_header,
)

from riscv_tools import run_log
from riscv_tools.cli import cmd_compile, cmd_spike_run
from riscv_tools.compiler import BuildSetup, LinkSetup, compile_test
from riscv_tools.spike_exec import nm_listing

NM = "riscv32-unknown-elf-nm"
SPIKE = "spike"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "platform_min"


pytestmark = pytest.mark.skipif(
    not has_picolibc() or shutil.which(SPIKE) is None,
    reason=f"needs a {GCC} configured with picolibc, and {SPIKE}",
)


def _make_project(root: Path) -> None:
    shutil.copytree(FIXTURE, root / "platform")

    write_c_test(root, "add", C_ADD_SOURCE)
    write_c_test(root, "mem", C_MEM_SOURCE)

    # Um `results` grande demais para a seção small-data vai para .bss,
    # depois dos objetos da plataforma. O endereço que o golden guarda
    # tem de continuar sendo o da imagem que o hardware carrega.
    write_c_test(
        root,
        "wide",
        "// RV32_TEST_KIND: memory\n"
        '#include "rv32_test.h"\n'
        "volatile unsigned int results[8];\n"
        "int main(void) {\n"
        "    for (int i = 0; i < 8; i++) { results[i] = i + 1; }\n"
        "    RV32_PASS();\n"
        "}\n",
    )

    # Declara `results` e nunca o usa. O linker ainda tem de mantê-lo,
    # porque o golden é lido dele.
    write_c_test(
        root,
        "declared",
        "// RV32_TEST_KIND: memory\n"
        '#include "rv32_test.h"\n'
        "volatile unsigned int results[1];\n"
        "int main(void) { RV32_PASS(); }\n",
    )

    # Retorna de main, como qualquer programa C. O crt0 chama exit().
    write_c_test(
        root,
        "returns",
        "int main(void) { return 0; }\n",
    )

    # Dados inicializados, dados zerados e uma constante, que o crt0 tem
    # de copiar, limpar e deixar como está. Um valor errado retorna
    # diferente de zero, e o _exit relata FAIL.
    write_c_test(
        root,
        "data",
        'char text[7] = "abcdef";\n'
        "int word = 0x12345678;\n"
        "int zero;\n"
        "const int table[2] = {0x0BADF00D, 0x1234};\n"
        "volatile int selector = 1;\n"
        "int main(void) {\n"
        "    if (text[5] != 'f' || text[6] != 0) return 1;\n"
        "    if (word != 0x12345678) return 2;\n"
        "    if (zero != 0) return 3;\n"
        "    if (table[0] != 0x0BADF00D || table[selector] != 0x1234)"
        " return 4;\n"
        "    return 0;\n"
        "}\n",
    )

    (root / "asm" / "raw").mkdir(parents=True)
    (root / "asm" / "raw" / "src.S").write_text(
        ".section .text\n"
        ".globl main\n"
        "main:\n"
        "    lui  x15, 0x30\n"
        "    addi x14, x0, 1\n"
        "    sw   x14, -16(x15)\n"
        "    sw   x0, -12(x15)\n"
        "    j    rv32_wait_restart\n"
    )

    write_rv32_header(root, 0x0002FFF0)

    write_config(
        root,
        {
            "toolchain": toolchain_section(specs="platform/rv32im-fpga.specs"),
            "isa": ISA,
            "paths": {
                "include_dir": "include",
                "sources": ["platform/_exit.c"],
                "boot_memory": "platform/boot_memory.S",
                "boot_memory_linker_script": "platform/boot_memory.ld",
                "build_dir": "build",
                "c_dir": "c",
                "asm_dir": "asm",
            },
            "emulator": {
                "sources": ["platform/spike_exit.S"],
                "gcc_flags": ["-DRV32_SPIKE"],
            },
            "quartus": {"default_timeout_seconds": 5},
            "memory": {
                "instr_base": 0x800,
                "instr_words": 7680,
                "data_base": 0x8000,
                "data_words": 40960,
            },
        },
    )


def _no_log(*_args: object, **_kwargs: object) -> None:
    return None


def _symbols(elf: Path) -> dict[str, int]:
    out = nm_listing(NM, elf)
    return {
        line.split()[2]: int(line.split()[0], 16) for line in out.splitlines()
    }


def test_compile_needs_no_crt0_or_linker_script(tmp_path: Path) -> None:
    """A compilação não precisa de crt0 nem de linker script."""
    src = tmp_path / "src.c"
    src.write_text(
        "#include <string.h>\n"
        'int main(void) { return strlen("riscv") != 5; }\n'
    )

    setup = BuildSetup(
        toolchain_cfg={
            "gcc": GCC,
            "objcopy": "riscv32-unknown-elf-objcopy",
            "specs": str(FIXTURE / "rv32im-fpga.specs"),
        },
        isa_cfg=ISA,
        default_timeout_seconds=5.0,
        include_dir=tmp_path,
        link=LinkSetup(extra_sources=[FIXTURE / "_exit.c"]),
    )
    bin_, _march, _kind, _timeout = compile_test(
        setup, src, "strlen", tmp_path / "build"
    )

    syms = _symbols(tmp_path / "build" / "strlen.elf")
    check(bin_.is_file())
    # O crt0 da toolchain começa na base da flash que o arquivo de specs
    # dá.
    check_equal(syms["_start"], 0x800)
    # A rotina da memória de boot fica no endereço fixo do arquivo de
    # specs.
    check_equal(syms["rv32_wait_restart"], 0x100)


def _compiled_manifest(root: Path) -> list[dict[str, Any]]:
    """Compila o projeto em formato mif e devolve o manifesto."""
    _make_project(root)
    cmd_compile(compile_args(root, "mif"))
    return read_manifest(root, "real")


def test_cmd_compile_builds_every_kind_and_the_goldens(tmp_path: Path) -> None:
    """O comando compile monta todos os tipos e os goldens."""
    manifest = _compiled_manifest(tmp_path)
    check_equal(
        {e["name"] for e in manifest},
        {
            "add",
            "data",
            "declared",
            "mem",
            "raw",
            "returns",
            "wide",
        },
    )
    mem_entry = next(e for e in manifest if e["name"] == "mem")
    # Os endereços do golden são relativos ao começo da RAM.
    check_equal(
        json.loads((tmp_path / mem_entry["golden"]).read_text()),
        {
            "0x00000000": 17,
            "0x00000001": 17,
            "0x00000002": 17,
            "0x00000003": 17,
        },
    )
    # O linker mantém `results`, mesmo que o teste nunca o use.
    declared_entry = next(e for e in manifest if e["name"] == "declared")
    check_equal(
        json.loads((tmp_path / declared_entry["golden"]).read_text()),
        {
            "0x00000000": 0,
            "0x00000001": 0,
            "0x00000002": 0,
            "0x00000003": 0,
        },
    )
    # A imagem que o Spike roda é o programa do teste com o substituto
    # do Spike. A imagem que o hardware carrega tem o endereço fixo da
    # rotina.
    check_equal(
        _symbols(tmp_path / "build" / "real" / "mem.elf")["rv32_wait_restart"],
        0x100,
    )
    spike_elf = _symbols(tmp_path / "build" / "real" / "mem.golden.elf")
    check_not_equal(spike_elf["rv32_wait_restart"], 0x100)
    check_in("tohost", spike_elf)
    # O substituto não ocupa espaço. Uma variável tem o mesmo endereço
    # nas duas imagens, e os endereços do golden são os do hardware.
    for name in ("mem", "wide", "declared"):
        hardware = _symbols(tmp_path / "build" / "real" / f"{name}.elf")
        spike = _symbols(tmp_path / "build" / "real" / f"{name}.golden.elf")
        check_equal(hardware["results"], spike["results"], name)


def test_cmd_spike_run_passes_programs_that_return_from_main(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """O spike run aprova programas que retornam de main."""
    monkeypatch.setattr(run_log, "start", _no_log)
    _make_project(tmp_path)
    cmd_compile(compile_args(tmp_path, "mif"))

    args = compile_args(
        tmp_path, "mif", only="add,data,declared,mem,raw,returns,wide"
    )
    cmd_spike_run(args)

    out = capsys.readouterr().out
    for name in ("add", "data", "declared", "mem", "raw", "returns", "wide"):
        check_in(f"PASS  {name}", out)


def test_cmd_compile_hex_places_the_image_at_the_flash_base(
    tmp_path: Path,
) -> None:
    """O compile hex põe a imagem na base da flash."""
    _make_project(tmp_path)
    cfg = yaml.safe_load((tmp_path / "config.yaml").read_text())
    cfg["sim"] = {"hex_format": "verilog"}
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(cfg))

    cmd_compile(compile_args(tmp_path, "hex"))

    # A primeira linha de um arquivo `objcopy -O verilog` é o endereço
    # da primeira palavra, a base da flash, para onde o boot salta.
    hex_text = (tmp_path / "build" / "sim" / "returns.hex").read_text()
    check(hex_text.startswith("@00000200\n"))

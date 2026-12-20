"""Testes do memory_map."""

import argparse
from pathlib import Path
from typing import Any

import pytest
import yaml
from support import check, check_equal, check_in, dump_platform

from riscv_tools import cli
from riscv_tools.memory_map import (
    check_memory_map,
    config_from_platform,
    evaluate,
    load_platform,
    skipped_checks,
    symbols,
    validate_platform,
)

PLATFORM: dict[str, Any] = {
    "regions": [
        {
            "name": "BOOT_MEMORY",
            "base": "0x0",
            "size": "2K",
            "kind": "rom",
            "exec": True,
        },
        {
            "name": "INSTR",
            "base": "0x800",
            "size": "30K",
            "kind": "rom",
            "exec": True,
        },
        {"name": "DATA", "base": "0x8000", "size": "160K", "kind": "ram"},
    ],
    "reserved": {
        "stdout": {"base": "0x2FBE0", "size": "1K+8"},
        "last_word": {"base": "0x2FFFC", "size": 4},
    },
    "boot": {"entry": "0x800", "wait_restart": "0x100"},
    "peripherals": [{"name": "GPIO", "base": "0xA0000000", "size": "16"}],
    "checks": [
        {
            "name": "config ram base",
            "file": "config.yaml",
            "yaml": "memory.data_base",
            "expect": "DATA.base",
        },
        {
            "name": "specs ram size",
            "file": "x.specs",
            "pattern": r"--defsym=__ram_size=(\S+)",
            "expect": "DATA.size - (DATA.end - stdout.base)",
        },
        {
            "name": "asm ram end",
            "file": "boot.S",
            "pattern": r"li\s+t0,\s*(0x[0-9A-Fa-f]+)\s*$",
            "expect": "DATA.end",
        },
        {
            "name": "vhdl boot memory size",
            "file": "core.vhd",
            "pattern": (
                r"BOOT_MEMORY_SIZE_BYTES.*to_unsigned\((16#[0-9A-Fa-f]+#)"
            ),
            "expect": "BOOT_MEMORY.size",
        },
        {
            "name": "ip words",
            "file": "ip.vhd",
            "pattern": r"numwords_a => (\d+)",
            "expect": "DATA.words",
        },
    ],
}

COPIES = {
    "config.yaml": "memory:\n  data_base: 0x8000\n",
    "x.specs": "*link:\n--defsym=__ram=0x8000 --defsym=__ram_size=160K-1056\n",
    "boot.S": "    li   t0, 0x00030000\n    li   t0, 0x00030000\n",
    "core.vhd": (
        "constant BOOT_MEMORY_SIZE_BYTES : unsigned := "
        "to_unsigned(16#00000800#, 32);\n"
    ),
    "ip.vhd": "numwords_a => 40960,\n",
}


def _project(root: Path, platform: dict[str, Any] | None = None) -> Path:
    for name, text in COPIES.items():
        (root / name).write_text(text)
    path = root / "platform.yaml"
    path.write_text(dump_platform(platform or PLATFORM))
    return path


def test_evaluate_number_notations() -> None:
    """Avalia as notações numéricas."""
    check_equal(evaluate("0x800"), 0x800)
    check_equal(evaluate("16#0800#"), 0x800)
    check_equal(evaluate("30K"), 30 * 1024)
    check_equal(evaluate("0x0002FFFCu"), 0x2FFFC)
    check_equal(evaluate("160K-24-1032"), 160 * 1024 - 1056)


def test_evaluate_symbols_and_log2() -> None:
    """Avalia símbolos e log2."""
    names = {
        "DATA.words": 40960,
        "INSTR.words": 7680,
        "BOOT_MEMORY.words": 512,
    }
    check_equal(evaluate("DATA.words / 4", names), 10240)
    check_equal(evaluate("log2(BOOT_MEMORY.words)", names), 9)
    with pytest.raises(ValueError, match="non power of two"):
        evaluate("log2(INSTR.words)", names)
    check_equal(evaluate("clog2(INSTR.words)", names), 13)
    check_equal(evaluate("clog2(BOOT_MEMORY.words)", names), 9)


def test_evaluate_rejects_unknown_symbol_inexact_division_and_code() -> None:
    """A avaliação recusa símbolo novo, divisão inexata e código."""
    with pytest.raises(ValueError, match=r"unknown symbol 'NOPE\.base'"):
        evaluate("NOPE.base")
    with pytest.raises(ValueError, match="inexact division"):
        evaluate("7/2")
    with pytest.raises(ValueError, match="unsupported"):
        evaluate("__import__('os')")


def test_symbols_flattens_regions_reserved_boot_and_peripherals() -> None:
    """Os símbolos achatam regiões, reservadas, boot e periféricos."""
    table = symbols(PLATFORM)
    check_equal(table["DATA.end"], 0x8000 + 160 * 1024)
    check_equal(table["INSTR.words"], 7680)
    check_equal(table["stdout.size"], 1032)
    check_equal(table["boot.wait_restart"], 0x100)
    check_equal(table["GPIO.index"], 0)
    check_equal(table["GPIO.size"], 16)
    check_equal(table["GPIO.window"], 16)


def test_the_reference_platform_is_consistent() -> None:
    """A plataforma de referência é coerente."""
    check_equal(validate_platform(PLATFORM), [])


def _with(**changes: Any) -> dict[str, Any]:
    return {**PLATFORM, **changes}


@pytest.mark.parametrize(
    ("platform", "message"),
    [
        (
            _with(
                regions=[
                    *PLATFORM["regions"],
                    {
                        "name": "X",
                        "base": "0x8000",
                        "size": "1K",
                        "kind": "ram",
                    },
                ]
            ),
            "regions DATA and X overlap",
        ),
        (
            _with(reserved={"w": {"base": "0x100", "size": 4}}),
            "reserved w",
        ),
        (
            _with(
                reserved={
                    "a": {"base": "0x2FFF0", "size": 8},
                    "b": {"base": "0x2FFF4", "size": 8},
                }
            ),
            "reserved a and b overlap",
        ),
        (_with(boot={"entry": "0x8000"}), "boot.entry"),
        (_with(boot={"wait_restart": "0x900"}), "boot.wait_restart"),
        (
            _with(
                peripherals=[
                    {"name": "GPIO", "base": "0x90000008", "size": "16"}
                ]
            ),
            "V-P2 peripheral GPIO base",
        ),
    ],
)
def test_validate_platform_reports_an_inconsistent_map(
    platform: dict[str, Any], message: str
) -> None:
    """A validação da plataforma relata um mapa incoerente."""
    problems = validate_platform(platform)
    check(any(message in str(p) for p in problems), str(problems))


def test_check_passes_when_every_copy_agrees(tmp_path: Path) -> None:
    """A conferência passa quando todas as cópias concordam."""
    count, problems = check_memory_map(_project(tmp_path), tmp_path)
    check_equal(count, 5)
    check_equal(problems, [])


@pytest.mark.parametrize(
    ("file", "old", "new", "raised"),
    [
        ("config.yaml", "0x8000", "0x9000", "config ram base"),
        ("x.specs", "160K-1056", "160K-1040", "specs ram size"),
        (
            "boot.S",
            "0x00030000\n    li   t0, 0x00030000",
            "0x00030000\n    li   t0, 0x00038000",
            "asm ram end",
        ),
        ("core.vhd", "16#00000800#", "16#00001000#", "vhdl boot memory size"),
        ("ip.vhd", "40960", "32768", "ip words"),
    ],
)
def test_check_fails_when_one_copy_diverges(
    tmp_path: Path, file: str, old: str, new: str, raised: str
) -> None:
    """A conferência falha quando uma cópia diverge."""
    path = _project(tmp_path)
    (tmp_path / file).write_text(COPIES[file].replace(old, new))
    _, problems = check_memory_map(path, tmp_path)
    check_equal([p.check for p in problems], [raised])


def test_check_reports_every_divergent_match_of_one_pattern(
    tmp_path: Path,
) -> None:
    """A conferência relata todo casamento divergente de um padrão."""
    path = _project(tmp_path)
    (tmp_path / "boot.S").write_text(
        "    li   t0, 0x00038000\n    li   t0, 0x00038000\n"
    )
    _, problems = check_memory_map(path, tmp_path)
    check_equal(len(problems), 2)


def test_check_fails_when_a_copy_no_longer_matches_the_pattern(
    tmp_path: Path,
) -> None:
    """A conferência falha quando uma cópia deixa de casar o padrão."""
    path = _project(tmp_path)
    (tmp_path / "ip.vhd").write_text("numwords_a=>40960\n")
    _, problems = check_memory_map(path, tmp_path)
    check_in("nothing matched", str(problems[0]))


def test_check_fails_on_a_missing_file_unless_optional(tmp_path: Path) -> None:
    """Arquivo ausente faz a conferência falhar, salvo se opcional."""
    path = _project(tmp_path)
    (tmp_path / "ip.vhd").unlink()
    _, problems = check_memory_map(path, tmp_path)
    check_in("file not found", str(problems[0]))

    platform = yaml.safe_load(path.read_text())
    platform["checks"][-1]["optional"] = True
    path.write_text(yaml.safe_dump(platform))
    check_equal(check_memory_map(path, tmp_path)[1], [])
    check_equal(
        [c.check for c in skipped_checks(path, tmp_path)], ["ip words"]
    )
    _, problems = check_memory_map(path, tmp_path, require_optional=True)
    check_in("file not found", str(problems[0]))


@pytest.mark.parametrize("require", [False, True])
def test_cmd_check_memory_map_names_a_skipped_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], require: bool
) -> None:
    """Uma conferência pulada é nomeada e falha quando é obrigatória."""
    path = _project(tmp_path)
    platform = yaml.safe_load(path.read_text())
    platform["checks"][-1]["optional"] = True
    path.write_text(yaml.safe_dump(platform))
    (tmp_path / "ip.vhd").unlink()
    args = argparse.Namespace(
        root=str(tmp_path),
        platform="platform.yaml",
        accept_inferred_pins=False,
        require_optional_checks=require,
    )
    if require:
        with pytest.raises(SystemExit) as exc:
            cli.cmd_check_memory_map(args)
        check_equal(exc.value.code, 1)
        check_in("MISMATCH ip words", capsys.readouterr().err)
        return
    cli.cmd_check_memory_map(args)
    seen = capsys.readouterr()
    check_in("memory map OK: 4 checks", seen.out)
    check_in("1 skipped", seen.out)
    check_in("SKIPPED ip words", seen.err)


def test_check_stops_at_an_inconsistent_map(tmp_path: Path) -> None:
    """A conferência para num mapa incoerente."""
    platform = _with(boot={"entry": "0x8000"})
    count, problems = check_memory_map(_project(tmp_path, platform), tmp_path)
    check_equal(count, 0)
    check_in("boot.entry", str(problems[0]))


def test_load_platform_rejects_a_non_mapping(tmp_path: Path) -> None:
    """A leitura da plataforma recusa o que não é um mapeamento."""
    path = tmp_path / "p.yaml"
    path.write_text("- 1\n")
    with pytest.raises(ValueError, match="not a YAML mapping"):
        load_platform(path)


def test_cmd_check_memory_map_exit_status(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Status de saída do comando que confere o mapa de memória."""
    _project(tmp_path)
    args = argparse.Namespace(
        root=str(tmp_path),
        platform="platform.yaml",
        accept_inferred_pins=False,
        require_optional_checks=False,
    )
    cli.cmd_check_memory_map(args)
    check_in("memory map OK: 5 checks", capsys.readouterr().out)

    (tmp_path / "ip.vhd").write_text("numwords_a => 1,\n")
    with pytest.raises(SystemExit) as exc:
        cli.cmd_check_memory_map(args)
    check_equal(exc.value.code, 1)
    check_in("MISMATCH ip words", capsys.readouterr().err)


def test_a_negative_offset_is_reported_with_its_sign(tmp_path: Path) -> None:
    """Um deslocamento negativo é relatado com o sinal."""
    platform = _with(
        checks=[
            {
                "name": "offset",
                "file": "off.S",
                "pattern": r"(-\d+)\(t0\)",
                "expect": "last_word.base - DATA.end",
            }
        ]
    )
    path = _project(tmp_path, platform)
    (tmp_path / "off.S").write_text("sw x0, -12(t0)\n")
    _, problems = check_memory_map(path, tmp_path)
    check_in(
        "found -12 (-0xC), expected last_word.base - DATA.end (-0x4)",
        str(problems[0]),
    )


@pytest.mark.parametrize(
    ("offset", "expected"),
    [
        (None, None),
        ("32M", {"base": 0x40000000, "size": 0x2000000, "offset": 0x2000000}),
    ],
)
def test_config_carries_the_windows_of_a_split_sdram(
    tmp_path: Path,
    offset: str | None,
    expected: dict[str, int] | None,
) -> None:
    """O hospedeiro só precisa das janelas com a RAM fora do byte 0."""
    ram: dict[str, Any] = {"name": "DATA", "base": 0x40000000, "size": "32M"}
    if offset:
        ram["offset"] = offset
    regions = [
        {"name": "BOOT_MEMORY", "base": 0, "size": "4K"},
        {"name": "INSTR", "base": 0x1000, "size": "60K"},
        ram,
    ]
    spec: dict[str, Any] = {
        "instr": "INSTR",
        "data": "DATA",
        "addr_widths": [],
    }
    path = tmp_path / "platform.yaml"
    platform = {"platform": "split", "regions": regions, "config": spec}
    path.write_text(dump_platform(platform))
    windows = config_from_platform(path)["memory"].get("sdram_windows", {})
    check_equal(windows.get("DATA"), expected)

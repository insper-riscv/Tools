"""Testes do `config_pkg` gerado a partir de uma plataforma."""

import argparse
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml
from support import (
    MAP_REGIONS,
    MAP_RESERVED,
    dump_platform,
    profile_matrix,
    unaligned,
)

from riscv_tools import cli
from riscv_tools.config_package.config_pkg import (
    parse_overrides,
    render_variant,
)
from riscv_tools.memory_map import (
    check_all,
    check_memory_map,
    load_platform,
    render_all,
    write_all,
)
from riscv_tools.run_overrides import NO_OVERRIDES, RunOverrides

REAL = Path(__file__).resolve().parent / "fixtures" / "real_platform"
REAL_PLATFORM = "src/cyclone-v/de0-cv/platform.yaml"

MATRIX = profile_matrix("rv32i", "rv32e", "rv64i")

# Constantes que saíram do pacote do núcleo.
REMOVED = (
    "IS_BASE_E",
    "HAS_MULDIV",
    "ROM_",
    "INSTR_EXTERNAL",
    "DATA_EXTERNAL",
    "EXT_BASE",
    "PERIPH_BASE",
    "STRICT_PERIPH",
    "HAS_UART",
    "HAS_DISPLAY",
    "HAS_SWITCHES",
    "HAS_KEYS",
    "HAS_FLASH_CTRL",
    "PERIPH_SLOTS",
    " CACHE_WINDOW_BITS",
)

PLATFORM: dict[str, Any] = {
    "profile": "rv32im_zicntr_zifencei",
    "profiles": "matrix.yaml",
    "extras": ["Interrupts", "AccessFaults"],
    "regions": MAP_REGIONS,
    "reserved": MAP_RESERVED,
    "boot": {"entry": "0x800", "wait_restart": "0x100"},
    "peripherals": [
        {"name": "UART", "base": "0xC0000000", "size": "16"},
        {"name": "CLINT", "base": "0xE0000000", "size": "64K"},
    ],
    "memory": {
        "instr": {"external": True},
        "data": {"external": False},
        "icache": {"enabled": True, "size_bits": 4096},
        "dcache": {"enabled": False},
    },
    "generate": {
        "vhdl": {
            "instr": "INSTR",
            "data": "DATA",
            "package": "map_pkg",
            "path": "out/map_pkg.vhd",
        },
        "config_pkg": {"path": "out/config_pkg.vhd"},
    },
}

SMALL: dict[str, Any] = {
    **PLATFORM,
    "address_bits": 24,
    "regions": [
        {"name": "BOOT_MEMORY", "base": "0x0", "size": "2K", "exec": True},
        {"name": "INSTR", "base": "0x800", "size": "30K", "exec": True},
        {"name": "DATA", "base": "0x8000", "size": "160K", "kind": "ram"},
    ],
    "peripherals": [
        {"name": "UART", "base": "0xC00000", "size": "16"},
        {"name": "CLINT", "base": "0xE00000", "size": "64K"},
    ],
}

WIDE: dict[str, Any] = {
    **PLATFORM,
    "profile": "rv64im_zicntr",
    "address_bits": 40,
    "peripherals": [
        {"name": "UART", "base": "0xC000000000", "size": "16"},
        {"name": "CLINT", "base": "0xE000000000", "size": "64K"},
    ],
}


def _write(root: Path, platform: dict[str, Any]) -> Path:
    """Grava a plataforma e a matriz dos seus perfis."""
    (root / "matrix.yaml").write_text(yaml.safe_dump(MATRIX))
    path = root / "platform.yaml"
    path.write_text(dump_platform(platform))
    return path


def _config_run(
    root: Path,
    platform: dict[str, Any],
    run: RunOverrides,
    variant: dict[str, bool | int],
) -> str:
    """Gera o `config_pkg` com as opções globais da linha de comando."""
    path = _write(root, platform)
    return render_variant(load_platform(path, run), path, root, variant)


def _config(
    root: Path, platform: dict[str, Any], **overrides: bool | int
) -> str:
    """Gera o `config_pkg` de uma plataforma ou de uma variante dela."""
    return _config_run(root, platform, NO_OVERRIDES, overrides)


def _has(text: str, *lines: str) -> None:
    """Confere que cada linha está no texto."""
    for line in lines:
        assert unaligned(line) in unaligned(text)


def test_a_32_bit_platform_gets_the_defaults_of_today(tmp_path: Path) -> None:
    """Sem `address_bits` o pacote é o RV32 de 32 bits."""
    text = _config(tmp_path, PLATFORM)
    _has(
        text,
        "use work.utils_pkg.all;",
        "constant RV64      : boolean := false;",
        "constant RVE : boolean := false;",
        "constant ADDR_BITS : natural := 32;",
        "constant XLEN      : natural := pick(RV64, 64, 32);",
        "subtype map_addr_st is unsigned(ADDR_BITS downto 0);",
        "constant ISA_M     : boolean := true;",
        "constant ISA_ZICNTR : boolean := true;",
        "constant ISA_ZIHPM : boolean := false;",
        "constant PRIV_M_INTERRUPTS : boolean := true;",
        "constant PRIV_ACCESS_FAULTS : boolean := true;",
        "constant MEM_L1I   : boolean := true;",
        "constant MEM_L1D   : boolean := false;",
        "constant MEM_INSTR_ON_BUS : boolean := true;",
        "constant MEM_DATA_ON_BUS : boolean := false;",
        "constant BOOT_MEMORY_BITS : natural    := 11;",
        "constant MEM_L1I_WINDOW_BITS : natural    := 26;",
        "constant MEM_L1D_WINDOW_BITS : natural    := 26;",
        "constant INSTR_BASE : map_addr_st :=",
        'unsigned\'(x"00000800"), ADDR_BITS + 1);',
        'unsigned\'(x"00008000"), ADDR_BITS + 1);',
        ":= ISA_ZICNTR or ISA_ZIHPM;",
        "function isa_string return string;",
        "function check_config return boolean;",
        "end package body config_pkg;",
    )
    assert unaligned("std_logic_arith") not in unaligned(text)
    for gone in REMOVED:
        assert gone not in text


def test_a_24_bit_platform_narrows_the_package(tmp_path: Path) -> None:
    """`address_bits: 24` dá literais de 6 dígitos e tag de 24 bits."""
    text = _config(tmp_path, SMALL)
    _has(
        text,
        "constant ADDR_BITS : natural := 24;",
        "constant MEM_L1I_WINDOW_BITS : natural    := 24;",
        "constant MEM_L1D_WINDOW_BITS : natural    := 24;",
        'unsigned\'(x"000800"), ADDR_BITS + 1);',
        'unsigned\'(x"008000"), ADDR_BITS + 1);',
    )


def test_a_64_bit_platform_gets_the_wide_package(tmp_path: Path) -> None:
    """Um perfil rv64 com 40 bits de endereço dá `RV64` e 10 dígitos."""
    text = _config(tmp_path, WIDE)
    _has(
        text,
        "constant RV64      : boolean := true;",
        "constant ADDR_BITS : natural := 40;",
        'unsigned\'(x"0000000800"), ADDR_BITS + 1);',
        'unsigned\'(x"0000008000"), ADDR_BITS + 1);',
    )


def test_the_base_e_is_a_constant_of_the_package(tmp_path: Path) -> None:
    """A base E liga `RVE`."""
    text = _config(tmp_path, {**PLATFORM, "profile": "rv32em_zicntr"})
    _has(text, "constant RVE : boolean := true;")


def test_a_variant_changes_the_width_and_the_base(tmp_path: Path) -> None:
    """`RV64` e `ADDR_BITS` da variante substituem os da plataforma."""
    text = _config(tmp_path, PLATFORM, RV64=True, ADDR_BITS=40)
    _has(
        text,
        "-- Variante: RV64=true.",
        "-- Variante: ADDR_BITS=40.",
        "constant RV64      : boolean := true;",
        "constant ADDR_BITS : natural := 40;",
        'unsigned\'(x"0000000800"), ADDR_BITS + 1);',
    )
    flipped = _config(tmp_path, PLATFORM, ISA_ZIHPM=True, RVE=True)
    _has(
        flipped,
        "constant ISA_ZIHPM : boolean := true;",
        "constant RVE : boolean := true;",
    )


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"ADDR_BITS": 40}, "V-A2"),
        ({"ADDR_BITS": 70}, "address_bits must be an integer"),
        ({"ADDR_BITS": 16}, "V-A3"),
        ({"ADDR_BITS": 2}, "V-A3"),
        ({"HAS_FOO": True}, "HAS_FOO"),
    ],
)
def test_an_invalid_variant_is_refused(
    tmp_path: Path, overrides: dict[str, bool | int], message: str
) -> None:
    """Uma variante é validada como uma plataforma própria."""
    with pytest.raises(ValueError, match=message):
        _config(tmp_path, PLATFORM, **overrides)


def test_parse_overrides_reads_booleans_and_the_width() -> None:
    """`--set` aceita booleanos e um inteiro para `ADDR_BITS`."""
    assert parse_overrides(["rv64=True", "ADDR_BITS=40", "ISA_M=false"]) == {
        "RV64": True,
        "ADDR_BITS": 40,
        "ISA_M": False,
    }
    for bad in ("RV64", "ADDR_BITS=x", "RV64=1", "=true"):
        with pytest.raises(ValueError, match="--set"):
            parse_overrides([bad])


def test_the_peripherals_are_not_constants_of_the_package(
    tmp_path: Path,
) -> None:
    """Nenhum periférico da lista vira constante do pacote."""
    text = _config(
        tmp_path,
        {
            **PLATFORM,
            "peripherals": [
                {"name": "GPIO", "base": "0xA0000000", "size": "64"},
                {"name": "PLIC", "base": "0xF0000000", "size": "4M"},
                {"name": "UART", "base": "0xC0000000", "size": "16"},
            ],
        },
    )
    for name in ("HAS_GPIO", "HAS_CLINT", "HAS_PLIC", "HAS_TIMER", "HAS_UART"):
        assert name not in text


def test_generate_writes_the_config_pkg_and_check_catches_a_change(
    tmp_path: Path,
) -> None:
    """O arquivo está no conjunto gerado que o `--check` compara."""
    platform = _write(tmp_path, PLATFORM)
    files = render_all(platform, tmp_path)
    assert tmp_path / "out/config_pkg.vhd" in list(files)
    assert tmp_path / "out/map_pkg.vhd" in list(files)
    written = write_all(platform, tmp_path)
    assert len(written) == 2
    count, problems = check_all(platform, tmp_path)
    assert count == 2
    assert problems == []
    (tmp_path / "out/config_pkg.vhd").write_text("hand edited\n")
    _, problems = check_all(platform, tmp_path)
    assert [str(p.file) for p in problems] == ["out/config_pkg.vhd"]


def test_check_memory_map_compares_the_two_packages(tmp_path: Path) -> None:
    """As constantes dos dois pacotes têm de concordar no disco."""
    platform = _write(tmp_path, PLATFORM)
    _, problems = check_memory_map(platform, tmp_path)
    assert [p.detail for p in problems] == ["file not found"] * 2
    write_all(platform, tmp_path)
    assert check_memory_map(platform, tmp_path)[1] == []
    config = tmp_path / "out/config_pkg.vhd"
    config.write_text(
        config.read_text().replace(
            "MEM_L1I          : boolean := true",
            "MEM_L1I          : boolean := false",
        )
    )
    _, problems = check_memory_map(platform, tmp_path)
    assert len(problems) == 1
    assert "MEM_L1I is False but MEM_L1I of" in str(problems[0])
    write_all(platform, tmp_path)
    config.write_text(config.read_text().replace('x"00008000"', 'x"00008400"'))
    _, problems = check_memory_map(platform, tmp_path)
    assert "INSTR_END is 33792 but INSTR_END_KIB" in str(problems[0])


def test_check_memory_map_reports_an_old_config_pkg(tmp_path: Path) -> None:
    """O arquivo de outra versão do Tools é acusado."""
    platform = _write(tmp_path, PLATFORM)
    write_all(platform, tmp_path)
    config = tmp_path / "out/config_pkg.vhd"
    text = config.read_text()
    lines = text.split("\n")
    old = [n for n in lines if "constant DBG_TRACE_CONTEXT_BITS" not in n]
    assert len(old) == len(lines) - 1
    config.write_text("\n".join(old))
    _, problems = check_memory_map(platform, tmp_path)
    assert len(problems) == 1
    assert "out of date" in str(problems[0])
    assert "DBG_TRACE_CONTEXT_BITS" in str(problems[0])


def test_a_platform_without_config_pkg_is_not_compared(
    tmp_path: Path,
) -> None:
    """Plataforma sem a entrada `config_pkg` não executa nada novo."""
    platform = {
        **PLATFORM,
        "generate": {"vhdl": PLATFORM["generate"]["vhdl"]},
    }
    path = _write(tmp_path, platform)
    assert len(render_all(path, tmp_path)) == 1
    write_all(path, tmp_path)
    count, problems = check_memory_map(path, tmp_path)
    assert count == 0
    assert problems == []


def test_cmd_generate_config_pkg_prints_and_writes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """O comando imprime ou grava o pacote, ou falha."""
    _write(tmp_path, PLATFORM)
    args = argparse.Namespace(
        root=str(tmp_path),
        platform="platform.yaml",
        set=["RV64=true", "ADDR_BITS=40"],
        output=None,
    )
    cli.cmd_generate_config_pkg(args)
    out = capsys.readouterr().out
    _has(
        out,
        "package config_pkg is",
        "constant RV64      : boolean := true;",
    )
    args.output = "rtl/config_pkg.vhd"
    cli.cmd_generate_config_pkg(args)
    assert "generated:" in capsys.readouterr().out
    assert (tmp_path / "rtl/config_pkg.vhd").read_text() == out
    args.set = ["ADDR_BITS=70"]
    with pytest.raises(SystemExit) as exc:
        cli.cmd_generate_config_pkg(args)
    assert exc.value.code == 1
    assert "ERROR address_bits" in capsys.readouterr().err


def test_the_real_platform_files_do_not_change(tmp_path: Path) -> None:
    """O pacote de mapa da DE0-CV é o mesmo que já era gravado antes."""
    shutil.copytree(REAL, tmp_path, dirs_exist_ok=True)
    platform = tmp_path / REAL_PLATFORM
    files = render_all(platform, tmp_path)
    expected = (REAL / "expected/de0_cv_map_pkg.vhd").read_text()
    assert (
        files[tmp_path / "src/cyclone-v/de0-cv/de0_cv_map_pkg.vhd"] == expected
    )


def test_the_real_platform_config_pkg_is_stable(tmp_path: Path) -> None:
    """O `config_pkg` da DE0-CV é o congelado e concorda com o mapa."""
    shutil.copytree(REAL, tmp_path, dirs_exist_ok=True)
    platform = tmp_path / REAL_PLATFORM
    text = render_variant(load_platform(platform), platform, tmp_path)
    assert text == (REAL / "expected/config_pkg.vhd").read_text()
    data = yaml.safe_load(platform.read_text())
    data["generate"]["config_pkg"] = {"path": "rtl/config_pkg.vhd"}
    data.pop("checks", None)
    platform.write_text(yaml.safe_dump(data, sort_keys=False))
    write_all(platform, tmp_path)
    assert check_memory_map(platform, tmp_path)[1] == []


DEFAULT_PLATFORM: dict[str, Any] = {
    "profile": "rv32i_zicclsm",
    "profiles": "matrix.yaml",
    "regions": [
        {"name": "BOOT_MEMORY", "base": "0x0", "size": "4K", "exec": True},
        {"name": "INSTR", "base": "0x1000", "size": "28K", "exec": True},
        {
            "name": "DATA",
            "base": "0x8000",
            "size": "0x3FFF8000",
            "kind": "ram",
        },
    ],
    "boot": {"entry": "0x1000", "wait_restart": "0x100"},
    "generate": {
        "vhdl": {
            "instr": "INSTR",
            "data": "DATA",
            "package": "map_pkg",
            "path": "out/map_pkg.vhd",
        },
    },
}


def _after_header(text: str) -> str:
    """Corta um arquivo de pacote na sua cláusula `library`."""
    return text[text.index("library ieee;") :]


def test_the_defaults_are_the_package_of_the_common_components(
    tmp_path: Path,
) -> None:
    """Com os valores padrão o pacote é o mesmo do Common."""
    default = (REAL.parent / "config_pkg_default.vhd").read_text()
    text = _config(tmp_path, DEFAULT_PLATFORM)
    assert _after_header(text) == _after_header(default)


@pytest.mark.parametrize("flash", [False, True])
@pytest.mark.parametrize("data", [False, True])
def test_on_bus_is_the_external_flag_of_the_memory(
    tmp_path: Path, flash: bool, data: bool
) -> None:
    """As duas constantes de barramento seguem `memory.*.external`."""
    memory = {
        "instr": {"external": flash},
        "data": {"external": data},
        "icache": {"enabled": False},
        "dcache": {"enabled": False},
    }
    platform = _write(tmp_path, {**PLATFORM, "memory": memory})
    write_all(platform, tmp_path)
    config = (tmp_path / "out/config_pkg.vhd").read_text()
    _has(
        config,
        f"constant MEM_INSTR_ON_BUS : boolean := {str(flash).lower()};",
        f"constant MEM_DATA_ON_BUS  : boolean := {str(data).lower()};",
    )
    mapped = (tmp_path / "out/map_pkg.vhd").read_text()
    assert unaligned(
        f"constant MEM_INSTR_ON_BUS : boolean  := {str(flash).lower()};"
    ) in unaligned(mapped)
    assert not check_memory_map(platform, tmp_path)[1]


@pytest.mark.parametrize(
    ("memory", "message"),
    [
        (
            {
                "instr": {"external": False},
                "data": {"external": True},
                "icache": {"enabled": True, "size_bits": 4096},
                "dcache": {"enabled": False},
            },
            "V-C1 icache needs memory.instructions.on_bus",
        ),
        (
            {
                "instr": {"external": True},
                "data": {"external": False},
                "icache": {"enabled": False},
                "dcache": {"enabled": True, "size_bits": 4096},
            },
            "V-C2 dcache needs memory.data.on_bus",
        ),
    ],
)
def test_a_cache_needs_its_memory_on_the_bus(
    tmp_path: Path, memory: dict[str, Any], message: str
) -> None:
    """Cada cache precisa que sua memória esteja no barramento."""
    with pytest.raises(ValueError, match=message):
        _config(tmp_path, {**PLATFORM, "memory": memory})


def test_a_variant_cannot_put_a_cache_over_a_memory_off_the_bus(
    tmp_path: Path,
) -> None:
    """Cache sobre memória de dados fora do barramento falha (V-C2)."""
    with pytest.raises(ValueError, match="V-C2 MEM_L1D needs MEM_DATA_ON_BUS"):
        _config(tmp_path, PLATFORM, MEM_L1D=True)


def test_the_core_map_must_be_in_order(tmp_path: Path) -> None:
    """V-M1 a V-M5: BOOT_MEMORY em 0, depois instruções e dados."""
    flash = {"name": "INSTR", "base": "0x800", "size": "0", "exec": True}
    empty = {**PLATFORM, "regions": [MAP_REGIONS[0], flash, MAP_REGIONS[2]]}
    with pytest.raises(ValueError, match="V-M3 the instruction memory INSTR"):
        _config(tmp_path, empty)
    late = {**MAP_REGIONS[0], "base": "0x100"}
    moved = {**PLATFORM, "regions": [late, *MAP_REGIONS[1:]]}
    with pytest.raises(ValueError, match="V-M1"):
        _config(tmp_path, moved)
    inside = {**MAP_REGIONS[1], "base": "0x400"}
    long = {**MAP_REGIONS[1], "size": "32K"}
    for region, rule in ((inside, "V-M2"), (long, "V-M4")):
        regions = [MAP_REGIONS[0], region, MAP_REGIONS[2]]
        with pytest.raises(ValueError, match=rule):
            _config(tmp_path, {**PLATFORM, "regions": regions})


def _split_platform() -> dict[str, Any]:
    """Monta instruções e dados como duas janelas de uma mesma SDRAM."""
    chip = {"external": True, "backend": "dispositivo"} | {"device": "sdram"}
    memory: dict[str, Any] = dict.fromkeys(("instr", "data"), chip)
    memory |= {key: {"enabled": False} for key in ("icache", "dcache")}
    regions = [
        {"name": "BOOT_MEMORY", "base": "0x0", "size": "4K", "exec": True},
        {
            "name": "INSTR",
            "base": "0x1000",
            "size": "28K",
            "exec": True,
            "offset": "0x1000",
        },
        {
            "name": "DATA",
            "base": "0x8000",
            "size": "160K",
            "kind": "ram",
            "offset": "0x40000",
        },
    ]
    return {**PLATFORM, "regions": regions, "memory": memory}


def test_the_split_of_the_chip_reaches_the_config_pkg(tmp_path: Path) -> None:
    """Só uma plataforma com `offset` leva as constantes de janela."""
    platform = _write(tmp_path, _split_platform())
    write_all(platform, tmp_path)
    config = " ".join((tmp_path / "out/config_pkg.vhd").read_text().split())
    _has(
        config,
        "constant INSTR_WINDOW_KIB : natural := 28;",
        "constant INSTR_CHIP_OFFSET : natural := 4096;",
        "constant INSTR_CHIP_LOW_BITS : natural := 15;",
        "constant INSTR_CHIP_ALIGNED : boolean := true;",
        "constant INSTR_CHIP_HIGH : natural := 0;",
        "constant DATA_CHIP_OFFSET : natural := 262144;",
        "constant DATA_CHIP_LOW_BITS : natural := 18;",
        "constant DATA_CHIP_ALIGNED : boolean := false;",
    )
    assert check_memory_map(platform, tmp_path)[1] == []


def test_a_platform_without_offset_keeps_the_default_package(
    tmp_path: Path,
) -> None:
    """Sem `offset` declarado não surge nenhuma constante de janela."""
    platform = _write(tmp_path, PLATFORM)
    write_all(platform, tmp_path)
    config = (tmp_path / "out/config_pkg.vhd").read_text()
    assert unaligned("CHIP_OFFSET") not in unaligned(config)
    assert unaligned("INSTR_WINDOW_KIB") not in unaligned(config)


@pytest.mark.parametrize("extra", ["Interrupts", "AccessFaults"])
def test_an_extra_that_needs_zicsr_is_refused_without_it(
    tmp_path: Path, extra: str
) -> None:
    """A plataforma é recusada, pois nada liga `Zicsr` para ela."""
    platform: dict[str, Any] = {
        **PLATFORM,
        "profile": "rv32im_zifencei",
        "extras": [extra],
    }
    with pytest.raises(ValueError, match=f"{extra} needs Zicsr"):
        _config(tmp_path, platform)


def test_a_counter_is_enough_zicsr_for_the_extras(tmp_path: Path) -> None:
    """As extensões implícitas são aplicadas antes da recusa."""
    _has(_config(tmp_path, PLATFORM), "constant ISA_ZICSR         : boolean")


def test_a_profile_override_keeps_the_extras_of_the_platform(
    tmp_path: Path,
) -> None:
    """`--profile` sem Zicsr passa mesmo com os extras da plataforma."""
    text = _config_run(
        tmp_path, PLATFORM, RunOverrides(profile="rv32im_zifencei"), {}
    )
    _has(text, "constant ISA_ZICSR         : boolean := false;")


@pytest.mark.parametrize("extra", ["PRIV_M_INTERRUPTS", "PRIV_ACCESS_FAULTS"])
def test_a_variant_that_drops_zicsr_under_an_extra_is_refused(
    tmp_path: Path, extra: str
) -> None:
    """`--set` é validado como o `check_config` faria."""
    platform: dict[str, Any] = {
        **PLATFORM,
        "profile": "rv32im_zifencei",
        "extras": list[str](),
    }
    with pytest.raises(ValueError, match=f"{extra} needs ISA_ZICSR"):
        _config(tmp_path, platform, **{extra: True})


def test_a_variant_needs_what_sscofpmf_counts_on(tmp_path: Path) -> None:
    """Sscofpmf exige Zihpm e interrupções, como no `check_config`."""
    with pytest.raises(ValueError, match="ISA_SSCOFPMF needs ISA_ZIHPM"):
        _config(tmp_path, PLATFORM, ISA_SSCOFPMF=True)
    text = _config(tmp_path, PLATFORM, ISA_ZIHPM=True, ISA_SSCOFPMF=True)
    _has(text, "constant ISA_SSCOFPMF      : boolean := true;")
    with pytest.raises(ValueError, match="ISA_SSCOFPMF needs ISA_ZIHPM"):
        _config(
            tmp_path,
            PLATFORM,
            ISA_ZIHPM=True,
            ISA_SSCOFPMF=True,
            PRIV_M_INTERRUPTS=False,
        )


def test_the_core_block_reaches_the_package_without_profiles(
    tmp_path: Path,
) -> None:
    """Sem `profiles`, o `core` ainda liga as constantes."""
    platform = {
        key: value
        for key, value in PLATFORM.items()
        if key not in ("profile", "profiles", "extras")
    }
    platform["core"] = {
        "xlen": 32,
        "base": "I",
        "extensions": ["M", "Zicsr", "Zifencei", "Sdext"],
    }
    text = _config(tmp_path, platform)
    for name in ("M", "ZMMUL", "ZICSR", "ZIFENCEI", "SDEXT"):
        assert unaligned(
            f"constant ISA_{name:<15}: boolean := true;"
        ) in unaligned(text)
    assert unaligned(
        f"constant ISA_{'ZICOND':<15}: boolean := false;"
    ) in unaligned(text)

"""Testes da seção `memory` e da opção `--memory`."""

import itertools
import re
import sys
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from support import (
    MAP_REGIONS,
    MAP_RESERVED,
    dump_platform,
    unaligned,
)

from riscv_tools import cli
from riscv_tools.memory_choice.memory import parse_override
from riscv_tools.memory_map import (
    config_from_platform,
    memory_notes,
    render_all,
    validate_platform,
)
from riscv_tools.run_overrides import Platform, RunOverrides

MEMORY: dict[str, Any] = {
    "instr": {"external": True},
    "data": {"external": True},
    "icache": {"enabled": True, "size_bits": 4096},
    "dcache": {"enabled": True, "size_bits": 1024},
}
PLATFORM: dict[str, Any] = {
    "profile": "rv32i_zifencei",
    "regions": MAP_REGIONS,
    "reserved": MAP_RESERVED,
    "boot": {"entry": "0x800", "wait_restart": "0x100"},
    "config": {"instr": "INSTR", "data": "DATA"},
    "memory": MEMORY,
    "generate": {
        "vhdl": {
            "package": "map_pkg",
            "path": "out/map_pkg.vhd",
            "data": "DATA",
            "instr": "INSTR",
        },
    },
}
PACKAGE = "out/map_pkg.vhd"


def _platform(**changes: Any) -> dict[str, Any]:
    """Copia a plataforma e troca seções do topo.

    Parameters
    ----------
    **changes : Any
        Seções a trocar. None remove a seção.

    Returns
    -------
    dict of {str: Any}
        A plataforma.
    """
    platform = deepcopy(PLATFORM)
    for key, value in changes.items():
        if value is None:
            platform.pop(key, None)
        else:
            platform[key] = value
    return platform


def _render(
    root: Path, platform: dict[str, Any], memory: str | None = None
) -> str:
    """Grava a plataforma e gera o pacote VHDL dela.

    Parameters
    ----------
    root : Path
        A raiz do projeto.
    platform : dict of {str: Any}
        A plataforma.
    memory : str or None, optional
        O valor de `--memory`.

    Returns
    -------
    str
        O pacote.
    """
    path = root / "platform.yaml"
    path.write_text(dump_platform(platform))
    overrides = RunOverrides(
        memory=None if memory is None else parse_override(memory)
    )
    return render_all(path, root, overrides)[root / PACKAGE]


def _choice(rom: str, ram: str, icache: str, dcache: str) -> str:
    """Escreve uma combinação como o valor de `--memory`.

    Parameters
    ----------
    rom : str
        `int` ou `ext`.
    ram : str
        `int` ou `ext`.
    icache : str
        `on` ou `off`.
    dcache : str
        `on` ou `off`.

    Returns
    -------
    str
        A lista separada por vírgulas.
    """
    return f"instr={rom},data={ram},icache={icache},dcache={dcache}"


def test_the_memory_section_writes_the_constants(tmp_path: Path) -> None:
    """O pacote tem a escolha, os tamanhos e as flags das portas."""
    text = _render(tmp_path, _platform())
    assert unaligned(
        "constant MEM_INSTR_ON_BUS        : boolean  := true;"
    ) in unaligned(text)
    assert unaligned(
        "constant MEM_DATA_ON_BUS         : boolean  := true;"
    ) in unaligned(text)
    assert unaligned(
        "constant MEM_L1I             : boolean  := true;"
    ) in unaligned(text)
    assert unaligned(
        "constant MEM_L1D             : boolean  := true;"
    ) in unaligned(text)
    assert unaligned(
        "constant MEM_L1I_SIZE_BITS    : positive := 4096;"
    ) in unaligned(text)
    assert unaligned(
        "constant MEM_L1D_SIZE_BITS    : positive := 1024;"
    ) in unaligned(text)
    assert unaligned("VIA_PORT") not in unaligned(text)
    assert unaligned(" CACHE_WINDOW_BITS ") not in unaligned(text)


def test_a_platform_without_memory_keeps_the_old_package(
    tmp_path: Path,
) -> None:
    """Sem `memory` nenhuma das constantes novas aparece."""
    text = _render(tmp_path, _platform(memory=None))
    for name in ("MEM_L1I", "SIZE_BITS", "VIA_PORT", "ON_BUS"):
        assert name not in text


def test_nine_of_the_sixteen_combinations_are_valid(
    tmp_path: Path,
) -> None:
    """As caches pedem a memória no barramento. Sete são recusadas."""
    packages: set[str] = set()
    refused = 0
    for rom, ram, icache, dcache in itertools.product(
        ("int", "ext"), ("int", "ext"), ("on", "off"), ("on", "off")
    ):
        choice = _choice(rom, ram, icache, dcache)
        if (icache == "on" and rom == "int") or (
            dcache == "on" and ram == "int"
        ):
            with pytest.raises(ValueError, match=r"V-C[12]"):
                _render(tmp_path, _platform(), choice)
            refused += 1
            continue
        text = _render(tmp_path, _platform(), choice)
        packages.add(text)
        assert unaligned(f"{str(rom == 'ext').lower()};") in unaligned(text)
        flag = str(dcache == "on").lower()
        assert unaligned(
            f"MEM_L1D             : boolean  := {flag};"
        ) in unaligned(text)
    assert (len(packages), refused) == (9, 7)


def test_off_caches_have_the_minimum_size(tmp_path: Path) -> None:
    """Uma cache desligada escreve 256 bits."""
    text = _render(tmp_path, _platform(), _choice("int", "int", "off", "off"))
    assert unaligned("MEM_L1I_SIZE_BITS    : positive := 256;") in unaligned(
        text
    )
    assert unaligned("MEM_L1D_SIZE_BITS    : positive := 256;") in unaligned(
        text
    )


def test_the_override_without_a_section_needs_the_four_keys(
    tmp_path: Path,
) -> None:
    """Uma plataforma sem `memory` pega a escolha de `--memory`."""
    text = _render(
        tmp_path, _platform(memory=None), _choice("ext", "int", "on", "off")
    )
    assert unaligned(
        "MEM_INSTR_ON_BUS        : boolean  := true;"
    ) in unaligned(text)
    assert unaligned("MEM_L1I_SIZE_BITS    : positive := 4096;") in unaligned(
        text
    )
    with pytest.raises(ValueError, match=r"memory\.data\.on_bus"):
        _render(tmp_path, _platform(memory=None), "instr=ext")


def test_a_size_in_the_override_turns_the_cache_on(tmp_path: Path) -> None:
    """`icache=512` é uma cache ligada de 512 bits."""
    text = _render(tmp_path, _platform(), "icache=512,dcache=off")
    assert unaligned("MEM_L1I_SIZE_BITS    : positive := 512;") in unaligned(
        text
    )
    assert unaligned("MEM_L1D             : boolean  := false;") in unaligned(
        text
    )


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("instr", "not key=value"),
        ("flash=ext", "unknown key"),
        ("instr=ext,instr=int", "given twice"),
        ("instr=maybe", "use int or ext"),
        ("icache=maybe", "use on, off or a size"),
    ],
)
def test_a_malformed_override_is_rejected(text: str, message: str) -> None:
    """A mensagem diz o par que está errado."""
    with pytest.raises(ValueError, match=message):
        parse_override(text)


def test_the_flag_reaches_the_generated_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--memory` da linha de comando escolhe a combinação."""
    (tmp_path / "platform.yaml").write_text(dump_platform(PLATFORM))
    argv = ["riscv-tools", "--root", str(tmp_path)]
    argv += ["--memory", _choice("int", "int", "off", "off")]
    argv += ["generate-memory-map", "--platform", "platform.yaml"]
    monkeypatch.setattr(sys, "argv", argv)
    cli.main()
    text = (tmp_path / PACKAGE).read_text()
    assert unaligned(
        "MEM_INSTR_ON_BUS        : boolean  := false;"
    ) in unaligned(text)


def test_a_bad_flag_stops_the_command(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Um `--memory` malformado é erro de argumento."""
    monkeypatch.setattr(
        sys,
        "argv",
        ["riscv-tools", "--memory", "instr=x", "profiles", "--spec", "s"],
    )
    with pytest.raises(SystemExit) as stop:
        cli.main()
    assert stop.value.code == 2
    assert "instr='x' is not valid" in capsys.readouterr().err


def _bad(section: dict[str, Any], **changes: Any) -> dict[str, Any]:
    """Troca entradas da seção memory da plataforma.

    Parameters
    ----------
    section : dict of {str: Any}
        Entradas de `memory`. None remove a entrada.
    **changes : Any
        Seções do topo a trocar.

    Returns
    -------
    dict of {str: Any}
        A plataforma.
    """
    memory = deepcopy(MEMORY)
    for key, value in section.items():
        if value is None:
            memory.pop(key, None)
        else:
            memory[key] = value
    return _platform(memory=memory, **changes)


@pytest.mark.parametrize(
    ("platform", "message"),
    [
        (_bad({"instr": None}), r"memory\.instructions\.on_bus is required"),
        (_bad({"dcache": {}}), r"memory\.data\.cache is not declared"),
        (_bad({"data": {"external": "yes"}}), r"memory\.data\.on_bus"),
        (_bad({"flash": {}}), r"memory\.flash is not a memory choice"),
        (
            _bad({"instr": {"external": True, "x": 1}}),
            r"memory\.instructions\.x",
        ),
        (
            _bad({"icache": {"enabled": True}}),
            r"instructions\.cache\.size_bits is required when enabled",
        ),
        (
            _bad({"icache": {"enabled": True, "size_bits": 3000}}),
            r"instructions\.cache\.size_bits \(3000\) must be a power of two",
        ),
        (
            _bad({"dcache": {"enabled": True, "size_bits": 128}}),
            r"data\.cache\.size_bits \(128\)",
        ),
        (
            _bad({"icache": {"enabled": False, "size_bits": 100}}),
            r"instructions\.cache\.size_bits \(100\)",
        ),
    ],
)
def test_a_malformed_section_is_rejected(
    platform: dict[str, Any], message: str
) -> None:
    """V1 e V2 falham dizendo o campo errado."""
    problems = [str(p) for p in validate_platform(platform)]
    assert any(re.search(message, p) for p in problems), str(problems)


def test_memory_must_be_a_mapping() -> None:
    """Uma lista sob `memory` é recusada."""
    problems = [str(p) for p in validate_platform(_platform(memory=[1]))]
    assert any("must be a mapping" in p for p in problems), str(problems)


def test_the_old_external_flags_cannot_sit_beside_memory(
    tmp_path: Path,
) -> None:
    """`instr_external` de `generate.vhdl` exclui `memory`."""
    platform = _platform()
    platform["generate"]["vhdl"]["instr_external"] = True
    with pytest.raises(ValueError, match=r"generate\.vhdl\.instr_external"):
        _render(tmp_path, platform)


def _big_ram(base: str, size: str, fromhost: str) -> dict[str, Any]:
    """Monta uma plataforma com a RAM em base e o tamanho dado.

    Parameters
    ----------
    base : str
        A base da RAM.
    size : str
        O tamanho da RAM.
    fromhost : str
        O endereço da palavra do hospedeiro, dentro da RAM.

    Returns
    -------
    dict of {str: Any}
        A plataforma.
    """
    regions = deepcopy(MAP_REGIONS)
    regions[2] |= {"base": base, "size": size}
    return _platform(
        regions=regions, reserved={"fromhost": {"base": fromhost, "size": "8"}}
    )


def test_a_region_across_the_last_window_is_rejected(tmp_path: Path) -> None:
    """V3: janela de até 512 MiB não contém região que cruze a borda."""
    platform = _big_ram("0x1FFF0000", "128K", "0x1FFFFFF0")
    with pytest.raises(ValueError, match="512 MiB window"):
        _render(tmp_path, platform)
    _render(tmp_path, platform, _choice("int", "int", "off", "off"))


def test_the_window_widens_to_hold_the_ram(tmp_path: Path) -> None:
    """V3: RAM de 128 MiB faz a janela da tag da cache ter 128 MiB."""
    platform = _big_ram("0x40000000", "128M", "0x47FFFFF0")
    assert "MEM_L1I_WINDOW_BITS : natural  := 27;" in _render(
        tmp_path, platform
    )
    assert "MEM_L1D_WINDOW_BITS : natural  := 26;" in _render(
        tmp_path, _platform()
    )


def test_a_region_that_crosses_64_mib_fits_a_wider_window(
    tmp_path: Path,
) -> None:
    """V3: 0x3FF0000 a 0x4010000 cabe numa janela de 128 MiB."""
    platform = _big_ram("0x3FF0000", "128K", "0x400FFF0")
    assert "MEM_L1I_WINDOW_BITS : natural  := 27;" in _render(
        tmp_path, platform
    )


def test_the_simulation_gets_the_window_only_when_it_is_wide(
    tmp_path: Path,
) -> None:
    """Os parâmetros só levam CACHE_WINDOW_BITS acima do padrão."""
    path = tmp_path / "platform.yaml"
    path.write_text(dump_platform(_platform()))
    parameters = config_from_platform(path)["sim"]["parameters"]
    assert "CACHE_WINDOW_BITS" not in parameters
    wide = _big_ram("0x40000000", "128M", "0x47FFFFF0")
    path.write_text(dump_platform(wide))
    parameters = config_from_platform(path)["sim"]["parameters"]
    assert parameters["CACHE_WINDOW_BITS"] == "27"


def _big_rom(device: str) -> dict[str, Any]:
    """Monta uma plataforma com ROM de 2 MiB do dispositivo dado.

    Parameters
    ----------
    device : str
        O `memory.rom.device`.

    Returns
    -------
    dict of {str: Any}
        A plataforma.
    """
    regions = deepcopy(MAP_REGIONS)
    regions[1] |= {"size": "2M"}
    regions[2] |= {"base": "0x300000"}
    reserved = {"fromhost": {"base": "0x327FF0", "size": "8"}}
    memory = deepcopy(MEMORY)
    memory["instr"] = {
        "external": True,
        "backend": "dispositivo",
        "device": device,
    }
    return _platform(regions=regions, reserved=reserved, memory=memory)


def test_a_rom_above_one_mebibyte_is_accepted(tmp_path: Path) -> None:
    """A janela do roteador de regiões segue o fim da ROM."""
    regions = deepcopy(MAP_REGIONS)
    regions[1] |= {"size": "2M"}
    regions[2] |= {"base": "0x300000"}
    reserved = {"fromhost": {"base": "0x327FF0", "size": "8"}}
    platform = _platform(regions=regions, reserved=reserved)
    assert "INSTR" in _render(tmp_path, platform)


@pytest.mark.parametrize("device", ["nor", "sdram"])
def test_a_chip_rom_above_one_mebibyte_is_accepted(
    tmp_path: Path, device: str
) -> None:
    """Um chip também não fica preso a um tamanho."""
    assert "INSTR" in _render(tmp_path, _big_rom(device))


def test_a_cache_needs_the_bypassed_host_words(tmp_path: Path) -> None:
    """V10: as palavras do hospedeiro ficam na página sem cache."""
    with pytest.raises(ValueError, match=r"needs reserved\.fromhost"):
        _render(tmp_path, _platform(reserved={}))
    moved = {"fromhost": {"base": "0x9000", "size": "8"}}
    with pytest.raises(ValueError, match="last 4 KiB page"):
        _render(tmp_path, _platform(reserved=moved))
    _render(
        tmp_path, _platform(reserved={}), _choice("ext", "ext", "off", "off")
    )


def test_notes_say_what_is_not_an_error() -> None:
    """O caminho dos periféricos é uma observação, não um erro."""
    memory = parse_override(_choice("ext", "ext", "on", "on"))
    platform = Platform(
        _platform(peripherals=[{"name": "U"}]), RunOverrides(memory=memory)
    )
    notes = memory_notes(platform)
    assert len(notes) == 1
    assert unaligned("peripherals") in unaligned(notes[0])
    assert memory_notes(_platform()) == []
    assert memory_notes(_platform(memory=None)) == []


def test_the_config_carries_the_choice_and_the_widths(
    tmp_path: Path,
) -> None:
    """A simulação recebe a escolha e as memórias internas, larguras."""
    path = tmp_path / "platform.yaml"
    path.write_text(dump_platform(_platform()))
    parameters = config_from_platform(path)["sim"]["parameters"]
    assert parameters["INSTR_ON_BUS"] is True
    assert parameters["MEM_L1I"] is True
    assert parameters["MEM_L1D_SIZE_BITS"] == "1024"
    assert "boot_memory_addr_width" in parameters
    assert "instr_addr_width" not in parameters
    overrides = RunOverrides(
        memory=parse_override(_choice("int", "int", "off", "off"))
    )
    parameters = config_from_platform(path, overrides)["sim"]["parameters"]
    assert "instr_addr_width" in parameters
    assert "data_addr_width" in parameters
    assert parameters["INSTR_ON_BUS"] is False


def test_listed_widths_win_and_no_memory_adds_nothing(
    tmp_path: Path,
) -> None:
    """`config.addr_widths` fica. Sem `memory` não entra parâmetro."""
    path = tmp_path / "platform.yaml"
    listed = _platform()
    listed["config"]["addr_widths"] = ["data"]
    path.write_text(dump_platform(listed))
    parameters = config_from_platform(path)["sim"]["parameters"]
    assert "data_addr_width" in parameters
    assert "boot_memory_addr_width" not in parameters
    path.write_text(dump_platform(_platform(memory=None)))
    parameters = config_from_platform(path)["sim"]["parameters"]
    assert "INSTR_ON_BUS" not in parameters
    assert (
        render_all(path, tmp_path)[tmp_path / PACKAGE].count("VIA_PORT") == 0
    )


def test_the_board_fields_of_a_memory_are_known_fields() -> None:
    """Os campos do catálogo de placas não são erros de digitação."""
    platform = {
        "regions": [
            {"name": "BOOT_MEMORY", "base": "0x0", "size": "4K"},
            {
                "name": "DATA",
                "base": "0x40000000",
                "size": "1M",
                "kind": "ram",
            },
        ],
        "memory": {
            "instr": {"external": False},
            "data": {
                "external": True,
                "backend": "dispositivo",
                "device": "sdram",
            },
            "icache": {"enabled": False},
            "dcache": {"enabled": False},
        },
    }
    assert [
        p for p in validate_platform(platform) if "not a field" in str(p)
    ] == []


def test_the_write_buffer_and_scratch_are_fields_of_dcache() -> None:
    """O buffer de escrita e a memória interna passam nos campos."""
    memory = deepcopy(MEMORY)
    memory["dcache"].update(
        {"write_buffer": 4, "scratch_kib": 32, "scratch_base": 0x43FE8000}
    )
    problems = [str(p) for p in validate_platform(_platform(memory=memory))]
    assert [p for p in problems if "not a field" in p] == []


@pytest.mark.parametrize("depth", [-1, 17, True, "4"])
def test_a_write_buffer_outside_zero_to_sixteen_is_rejected(
    depth: Any,
) -> None:
    """Profundidade que não é inteiro de 0 a 16 diz o campo."""
    memory = deepcopy(MEMORY)
    memory["dcache"]["write_buffer"] = depth
    problems = [str(p) for p in validate_platform(_platform(memory=memory))]
    assert any("memory.data.cache.write_buffer" in p for p in problems), str(
        problems
    )


def test_the_bypassed_page_holds_the_last_byte_of_the_ram(
    tmp_path: Path,
) -> None:
    """Uma RAM que acaba no meio de uma página contorna essa página."""
    # A DATA vai de 0x8000 a 0x30800: a última página é a 0x30.
    platform = _big_ram("0x8000", "162K", "0x307F0")
    assert 'x"00030"' in _render(tmp_path, platform)
    with pytest.raises(ValueError, match="last 4 KiB page"):
        _render(tmp_path, _big_ram("0x8000", "162K", "0x2FFF0"))

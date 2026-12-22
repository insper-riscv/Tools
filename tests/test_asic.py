"""Testes do alvo ASIC: top, arquivos, leitura da netlist e check."""

import json
import re
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from new_project_support import workspace_of, write
from support import (
    fake_which,
    ghdl_syntax_errors,
)

from riscv_tools import cli, memory_map, process
from riscv_tools.asic import check as check_module
from riscv_tools.asic import generate_files, netlist, synthesis
from riscv_tools.asic.macros import grouped, key
from riscv_tools.asic.synthesis import Synthesis, script
from riscv_tools.new_project import ProjectSpec, create_platform
from riscv_tools.new_project.asic_design import AsicDesign, load_design
from riscv_tools.sources import SourcesError, ordered_sources
from riscv_tools.top_generator.asic import render_asic_top

PERIPHERALS = ("clint", "plic", "timer", "switches", "keys", "display")
FOLDER = "src/asic/chip"


def _components(repository: str, found: dict[str, str]) -> str:
    """Escreve um `paths.yaml` com um arquivo por componente."""
    return f"repository: {repository}\nprovides:\n" + "".join(
        f"  {name}:\n    requires: []\n    sources: [{path}]\n"
        for name, path in found.items()
    )


def _workspace(root: Path) -> Path:
    """Põe no workspace pequeno as memórias das duas variantes."""
    workspace_of(root)
    memory = {
        "block_ram": "altera/block_ram.vhd",
        "block_ram_asic": "asic/block_ram.vhd",
        "boot_memory": "boot_memory.vhd",
        "flash": "flash.vhd",
        "ram_cyclone_v": "ram.vhd",
    }
    text = _components("Memory", memory)
    for name in ("boot_memory", "flash", "ram_cyclone_v"):
        entry = f"  {name}:\n    requires: []\n"
        text = text.replace(entry, f"  {name}:\n    requires: [block_ram]\n")
    write(root / "Memory/paths.yaml", text)
    units = {"flash": "flash", "data": "data", "boot_memory": "boot_memory"}
    for name, unit in units.items():
        write(root / f"Memory/{name}.vhd", f"entity {unit} is end;\n")
    write(root / "Memory/altera/block_ram.vhd", "library altera_mf;\n")
    write(root / "Memory/asic/block_ram.vhd", "entity block_ram is end;\n")
    common = _components("Common-Components", {"utils": "utils.vhd"})
    write(root / "Common-Components/paths.yaml", common)
    write(root / "Common-Components/utils.vhd", "package utils_pkg is end;\n")
    modules = root / ".gitmodules"
    modules.write_text(
        modules.read_text(encoding="utf-8")
        + '[submodule "Common-Components"]\n'
        "\tpath = Common-Components\n\turl = x\n",
        encoding="utf-8",
    )
    return root


def _spec(**changes: Any) -> ProjectSpec:
    """Fornece as escolhas de um projeto ASIC."""
    base: dict[str, Any] = {
        "name": "chip",
        "board": "",
        "target": "asic",
        "peripherals": PERIPHERALS,
    }
    return ProjectSpec(**{**base, **changes})


def _design(tmp_path: Path, **changes: Any) -> AsicDesign:
    """Cria um projeto ASIC e lê seu design."""
    root = _workspace(tmp_path)
    create_platform(root, _spec(**changes))
    platform = root / FOLDER / "platform.yaml"
    memory_map.write_all(platform, root)
    return load_design(root, platform)


def _platform(root: Path) -> dict[str, Any]:
    """Lê o arquivo de plataforma do projeto."""
    text = (root / FOLDER / "platform.yaml").read_text(encoding="utf-8")
    return cast("dict[str, Any]", yaml.safe_load(text))


def test_an_asic_project_has_onchip_memories_and_pins(
    tmp_path: Path,
) -> None:
    """Sem placa nem caches, console nos pinos e larguras escritas."""
    design = _design(tmp_path)
    data = _platform(design.root)
    assert data["target"] == "asic"
    assert "boards" not in data
    assert data["console"] == "pins"
    assert data["asic"] == {"switches": 10, "keys": 4, "display": 6}
    assert data["memory"]["data"][0]["type"] == "onchip"
    assert sorted(data["clocks"]) == ["core", "fetch"]
    config = yaml.safe_load(
        (design.folder / "config.yaml").read_text(encoding="utf-8")
    )
    assert config["extends"] == "../../../Platform/config/asic.yaml"
    assert config["sim"]["toplevel"] == "chip_asic_top"
    assert config["sim"]["variant"] == "asic"
    assert config["sim"]["env"] == {
        "SIM_CLOCK_PERIOD_NS": "20",
        "SIM_DELAYED_CLOCK_NS": "8.25",
    }
    paths = yaml.safe_load(
        (design.root / "paths.yaml").read_text(encoding="utf-8")
    )
    requires = paths["provides"]["chip_asic"]["requires"]
    assert "Memory/flash" in requires
    assert "chip_map" in requires


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"console": "jtag"}, "console pins"),
        ({"dcache_bits": 4096}, "no caches"),
        ({"board": "de0-cv"}, "no board"),
        ({"peripherals": ("leds",)}, "asic has no peripheral"),
    ],
)
def test_what_an_asic_does_not_have_is_refused(
    tmp_path: Path, change: dict[str, Any], message: str
) -> None:
    """Sem placa, console JTAG, caches nem periféricos de placa."""
    root = _workspace(tmp_path)
    with pytest.raises(ValueError, match=message):
        create_platform(root, _spec(**change))


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("console: pins", "console: jtag", "console other than pins"),
        ("phase_ps: 8250", "phase_ps: 0", "different phase_ps"),
        ("  keys: 4", "  keys: 99", "asic.keys"),
        ("target: asic", "target: simulation", "not asic"),
        ("  TIMER0:\n    kind: timer\n", "  OTHER:\n", "OTHER"),
    ],
)
def test_a_platform_the_target_cannot_build_is_refused(
    tmp_path: Path, old: str, new: str, message: str
) -> None:
    """O design é recusado antes de qualquer escrita."""
    design = _design(tmp_path)
    text = design.platform_file.read_text(encoding="utf-8")
    assert old in text
    design.platform_file.write_text(text.replace(old, new), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        load_design(design.root, design.platform_file)


def test_the_top_has_no_vendor_unit(tmp_path: Path) -> None:
    """Clocks e reset externos, console nos pinos e nenhum PLL."""
    text = render_asic_top(_design(tmp_path).top)
    for wanted in (
        "entity chip_asic_top is",
        "i_clk_fetch",
        "soc_uart_pins => true",
        "soc_uart_jtag => false",
        "switches_width => 10",
        "entity work.flash",
        "i_wren_b    => '0'",
    ):
        assert wanted in text
    for unwanted in ("virtual_jtag", "pll", "fast_mem_l1i_select", "altera"):
        assert unwanted not in text


def test_a_platform_without_pins_omits_their_ports(tmp_path: Path) -> None:
    """Um papel que não está listado não tem porta."""
    text = render_asic_top(_design(tmp_path, peripherals=()).top)
    assert "io_switches => " not in text
    assert "o_display_hex" not in text
    assert "switches_width => 0" in text
    assert "keys_width => 0" in text
    assert "soc_display => false" in text


def test_generate_writes_the_files_of_the_flow(tmp_path: Path) -> None:
    """Top, restrições, fontes com a memória ASIC e macros."""
    design = _design(tmp_path)
    done = generate_files(design, design.root / "build")
    assert done.files["top"].is_file()
    sdc = done.files["sdc"].read_text(encoding="utf-8")
    assert "-waveform {8.250 18.250} [get_ports i_clk_core]" in sdc
    assert "-waveform {0.000 10.000} [get_ports i_clk_fetch]" in sdc
    assert "Memory/asic/block_ram.vhd" in done.sources
    assert "Memory/altera/block_ram.vhd" not in done.sources
    manifest = json.loads(done.files["macros"].read_text(encoding="utf-8"))[
        "macros"
    ]
    counted = {
        (m["name"], m["generics"].get("init_file", ""), m["instances"])
        for m in manifest
    }
    assert ("rom_1r", "./boot_memory_init.mif", 1) in counted
    assert ("rom_1r", "./init.mif", 2) in counted
    assert ("sram_1rw", "", 1) in counted
    widths = [
        m["generics"]["width"] for m in manifest if m["name"] == "io_pad_bidir"
    ]
    assert sorted(widths) == [4, 10]


def test_the_variant_swaps_only_the_listed_components(
    tmp_path: Path,
) -> None:
    """Sem variante fica a memória FPGA e uma desconhecida falha."""
    root = _workspace(tmp_path)
    assert ordered_sources(root, ["Memory/flash"]) == [
        "Memory/altera/block_ram.vhd",
        "Memory/flash.vhd",
    ]
    assert ordered_sources(root, ["Memory/flash"], "asic") == [
        "Memory/asic/block_ram.vhd",
        "Memory/flash.vhd",
    ]
    with pytest.raises(SourcesError, match="unknown variant"):
        ordered_sources(root, ["Memory/flash"], "tape")


def _cell(
    kind: str,
    connections: dict[str, list[int]],
    parameters: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Monta uma célula de uma netlist em JSON."""
    return {
        "type": kind,
        "connections": connections,
        "parameters": parameters or {},
    }


def _netlist(cells: dict[str, Any], nets: dict[str, Any]) -> dict[str, Any]:
    """Monta uma netlist com um módulo `top`."""
    return {"modules": {"top": {"cells": cells, "netnames": nets}}}


def _net(bits: list[int], init: str = "") -> dict[str, Any]:
    """Monta uma net pública, com ou sem valor inicial."""
    attributes = {"init": init} if init else {}
    return {"bits": bits, "hide_name": 0, "attributes": attributes}


def test_stored_bits_are_split_by_reset_and_initial_value() -> None:
    """Um reset cobre o bit e, sem ele, o valor é relatado."""
    cells = {
        "a": _cell("$adff", {"Q": [2]}),
        "b": _cell("$dffe", {"Q": [3, 4]}),
    }
    nets = {"kept": _net([2], "0"), "pair": _net([3, 4], "x1")}
    found = check_module.init_values(
        netlist.flop_bits(_netlist(cells, nets), "top")
    )
    assert (found["reset_covered"], found["power_up"], found["no_init"]) == (
        1,
        1,
        1,
    )
    assert found["items"] == (
        [
            {"signal": "pair", "bits": 1, "init": False},
            {"signal": "pair", "bits": 1, "init": True},
        ]
    )


def test_latches_tristates_and_black_boxes_are_found() -> None:
    """Cada tipo de célula é listado, com os generics das caixas."""
    cells = {
        "l": _cell("$dlatch", {"Q": [2]}),
        "t": _cell("$tribuf", {"Y": [3]}),
        "m": _cell("$mul", {"Y": [4]}),
        "r": _cell(
            "rom_1r",
            {"i_address": [5, 6]},
            {"addr_bits": "0010", "init_file": "./init.mif"},
        ),
        "s": _cell("$scopeinfo", {}),
    }
    found = _netlist(cells, {})
    assert netlist.latches(found, "top") == ["l"]
    assert netlist.tristates(found, "top") == ["t"]
    assert netlist.multipliers(found, "top") == 1
    assert netlist.black_boxes(found, "top") == [
        key("rom_1r", addr_bits=2, init_file="./init.mif")
    ]
    assert not netlist.wrong_widths(found, "top")


def test_a_port_cut_to_another_width_is_found() -> None:
    """Uma porta de macro precisa ter a largura dita no generic."""
    cells = {
        "r": _cell("rom_1r", {"i_address": [2]}, {"addr_bits": "1110"}),
        "p": _cell("io_pad_bidir", {"io_pad": [3, 4]}, {"width": "11"}),
    }
    assert netlist.wrong_widths(_netlist(cells, {}), "top") == [
        "r.i_address has 1 bits, not 14",
        "p.io_pad has 2 bits, not 3",
    ]


def test_missing_and_undeclared_macros_are_errors() -> None:
    """As caixas-pretas precisam ser exatamente as declaradas."""
    rom = key("rom_1r", word_count=4)
    declared = grouped([rom, rom])
    assert not check_module.macro_findings(declared, [rom, rom])
    found = check_module.macro_findings(declared, [rom, key("other")])
    assert [item.code for item in found] == [
        "missing_macro",
        "unexpected_black_box",
    ]


@pytest.mark.parametrize(
    ("path", "text", "bad"),
    [
        ("a/altera/ram.vhd", "entity ram is end;", True),
        ("a/ram.vhd", "library altera_mf;", True),
        ("a/ram.vhd", "u : altsyncram port map (x);", True),
        ("a/ram.vhd", "-- altsyncram na FPGA\nentity ram is end;", False),
        ("a/ram.vhd", 'family : string := "Cyclone V";', False),
    ],
)
def test_vendor_sources_are_refused(
    tmp_path: Path, path: str, text: str, bad: bool
) -> None:
    """Pasta, biblioteca ou megafunção de fabricante falha.

    Um comentário não falha.
    """
    write(tmp_path / path, text)
    found = check_module.vendor_findings(tmp_path, [path])
    assert bool(found) == bad


def test_the_synthesis_replaces_the_boxes_of_ghdl() -> None:
    """As caixas parametrizadas são lidas antes da hierarquia."""
    text = script(("a.vhd", "b/c.vhd"), "top")
    assert text.index("delete =rom_1r") < text.index("read_verilog -lib")
    assert text.index("read_verilog -lib") < text.index("hierarchy")
    with pytest.raises(ValueError, match="unsafe"):
        script(("a.vhd; shell",), "top")


def _synthesis(netlists: dict[str, Any], problems: int = 0) -> Synthesis:
    """Fornece uma síntese que não rodou o Yosys."""
    return Synthesis("", netlists, netlists, problems)


def test_check_reports_what_the_netlist_has(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As macros ausentes e o latch reprovam o check."""
    design = _design(tmp_path)
    generate_files(design, design.root / "build")
    cells = {"l": _cell("$dlatch", {"Q": [2]})}
    found = _netlist(cells, {})
    found["modules"] = {design.top.entity: found["modules"]["top"]}

    def fake(*_: object) -> Synthesis:
        return _synthesis(found, problems=2)

    monkeypatch.setattr(check_module, "synthesize", fake)
    result = check_module.check_design(design, design.root / "build")
    codes = {item.code for item in result.findings}
    assert codes == {"missing_macro", "latch", "netlist"}
    assert not result.passed


def test_check_does_not_synthesize_a_stale_top(tmp_path: Path) -> None:
    """Sem o top gerado, nada roda."""
    design = _design(tmp_path)
    result = check_module.check_design(design, design.root / "build")
    assert [item.code for item in result.findings] == ["stale_top"]


def _run(
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    *argv: str,
) -> tuple[object, dict[str, Any]]:
    """Roda a linha de comando e lê o JSON dela."""
    monkeypatch.setattr("sys.argv", ["riscv-tools", *argv])
    with pytest.raises(SystemExit) as done:
        cli.main()
    return done.value.code, json.loads(capfd.readouterr().out)


def test_the_command_answers_in_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """O `generate` lista os arquivos e o `check` falha sem top."""
    design = _design(tmp_path)
    common = ("--root", str(design.root), "asic")
    platform = f"{FOLDER}/platform.yaml"
    status, found = _run(
        monkeypatch, capfd, *common, "check", "--platform", platform
    )
    assert (status, found["error"]["code"]) == (1, "check_failed")
    assert found["problems"][0]["code"] == "stale_top"
    status, found = _run(
        monkeypatch, capfd, *common, "generate", "--platform", platform
    )
    assert (status, found["ok"]) == (0, True)
    assert found["data"]["files"]["sdc"] == "build/asic/chip/chip_asic_top.sdc"
    status, found = _run(
        monkeypatch, capfd, *common, "check", "--platform", "none.yaml"
    )
    assert found["error"]["code"] == "not_found"


def test_a_failed_synthesis_leaves_no_old_netlist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A netlist de uma execução anterior é removida antes do Yosys."""
    out = tmp_path / "out"
    write(out / "netlist.v", "old")

    def failed(*_: object, **__: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess([], 1, "ERROR: no", "")

    def found(_: str) -> str:
        return "yosys"

    monkeypatch.setattr(synthesis.shutil, "which", found)
    monkeypatch.setattr(process.subprocess, "run", failed)
    fake_which(monkeypatch)
    done = synthesis.synthesize(tmp_path, ("a.vhd",), "top", out)
    assert done.netlist is None
    assert not (out / "netlist.v").exists()


def test_a_misaligned_flash_shifts_the_word_address(
    tmp_path: Path,
) -> None:
    """A origem do armazenamento na macro é descontada do índice."""
    top = _design(tmp_path).top
    regions = [dict(region) for region in top.platform["regions"]]
    regions[1] |= {"base": 0x30000, "size": 0x1F000}
    moved = replace(top, platform=top.platform | {"regions": regions})
    text = render_asic_top(moved)
    assert "- to_unsigned(32768 mod (INSTR_STORAGE_BYTES / 4), " in text
    assert "to_unsigned(32768" not in render_asic_top(top)


def test_every_process_closes_with_its_own_label(tmp_path: Path) -> None:
    """Cada `end process X;` fecha um process aberto com o rótulo X."""
    text = render_asic_top(_design(tmp_path).top)
    opened = re.findall(r"^\s*(\w+)\s*:\s*process\b", text, re.MULTILINE)
    closed = re.findall(r"^\s*end\s+process\s+(\w+)\s*;", text, re.MULTILINE)
    assert len(opened) > 0, "the top has no labelled process"
    assert opened == closed
    assert "proc_reset : process" in text


def test_the_top_is_valid_vhdl_syntax(tmp_path: Path) -> None:
    """O GHDL aceita a sintaxe do top ASIC gerado."""
    source = tmp_path / "asic_top.vhd"
    source.write_text(render_asic_top(_design(tmp_path).top))
    assert not ghdl_syntax_errors(source)

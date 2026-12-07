"""Tests for the ASIC target: top, files, netlist reading and check."""

import json
import re
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from new_project_support import workspace_of, write
from support import check, check_equal, check_in, check_not_in

from riscv_tools import cli, memory_map
from riscv_tools.asic import check as check_module
from riscv_tools.asic import generate_files, netlist, synthesis
from riscv_tools.asic.macros import grouped, key
from riscv_tools.asic.synthesis import Synthesis, script
from riscv_tools.new_project import ProjectSpec, create_platform
from riscv_tools.new_project.asic_design import AsicDesign, load_design
from riscv_tools.sources import SourcesError, ordered_sources
from riscv_tools.top_generator.asic import render_asic_top

PERIPHERALS = ("clint", "plic", "timer", "sw", "key", "display")
FOLDER = "src/asic/chip"


def _components(repository: str, found: dict[str, str]) -> str:
    """Write a `paths.yaml` with one file per component."""
    return f"repository: {repository}\nprovides:\n" + "".join(
        f"  {name}:\n    requires: []\n    sources: [{path}]\n"
        for name, path in found.items()
    )


def _workspace(root: Path) -> Path:
    """Add to the small workspace the memories of both variants."""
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
    units = {"flash": "flash", "ram": "ram", "boot_memory": "boot_memory"}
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
    """Give the choices of an ASIC project."""
    base: dict[str, Any] = {
        "name": "chip",
        "board": "",
        "target": "asic",
        "peripherals": PERIPHERALS,
    }
    return ProjectSpec(**{**base, **changes})


def _design(tmp_path: Path, **changes: Any) -> AsicDesign:
    """Create an ASIC project and read its design."""
    root = _workspace(tmp_path)
    create_platform(root, _spec(**changes))
    platform = root / FOLDER / "platform.yaml"
    memory_map.write_all(platform, root)
    return load_design(root, platform)


def _platform(root: Path) -> dict[str, Any]:
    """Read the platform file of the project."""
    text = (root / FOLDER / "platform.yaml").read_text(encoding="utf-8")
    return cast("dict[str, Any]", yaml.safe_load(text))


def test_an_asic_project_has_onchip_memories_and_pins(
    tmp_path: Path,
) -> None:
    """No board, no caches, console on pins and the widths written."""
    design = _design(tmp_path)
    data = _platform(design.root)
    check_equal(data["target"], "asic")
    check_not_in("boards", data)
    check_equal(data["console"], "pinos")
    check_equal(data["asic"], {"switches": 10, "keys": 4, "display": 6})
    check_equal(data["memory"]["data"][0]["type"], "onchip")
    check_equal(sorted(data["clocks"]), ["core", "fetch"])
    config = yaml.safe_load(
        (design.folder / "config.yaml").read_text(encoding="utf-8")
    )
    check_equal(config["extends"], "../../../Platform/config/asic.yaml")
    check_equal(config["sim"]["toplevel"], "chip_asic_top")
    check_equal(config["sim"]["variant"], "asic")
    check_equal(
        config["sim"]["env"],
        {"SIM_CLOCK_PERIOD_NS": "20", "SIM_DELAYED_CLOCK_NS": "8.25"},
    )
    paths = yaml.safe_load(
        (design.root / "paths.yaml").read_text(encoding="utf-8")
    )
    requires = paths["provides"]["chip_asic"]["requires"]
    check_in("Memory/flash", requires)
    check_in("chip_map", requires)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"console": "jtag"}, "console pinos"),
        ({"dcache_bits": 4096}, "no caches"),
        ({"board": "de0-cv"}, "no board"),
        ({"peripherals": ("ledr",)}, "asic has no peripheral"),
    ],
)
def test_what_an_asic_does_not_have_is_refused(
    tmp_path: Path, change: dict[str, Any], message: str
) -> None:
    """No board, no JTAG console, no caches, no board peripherals."""
    root = _workspace(tmp_path)
    with pytest.raises(ValueError, match=message):
        create_platform(root, _spec(**change))


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("console: pinos", "console: jtag", "console other than pinos"),
        ("phase_ps: 8250", "phase_ps: 0", "different phase_ps"),
        ("  keys: 4", "  keys: 99", "asic.keys"),
        ("target: asic", "target: simulation", "not asic"),
        ("  TIMER0:\n    kind: timer\n", "  OTHER:\n", "OTHER"),
    ],
)
def test_a_platform_the_target_cannot_build_is_refused(
    tmp_path: Path, old: str, new: str, message: str
) -> None:
    """The design is refused before anything is written."""
    design = _design(tmp_path)
    text = design.platform_file.read_text(encoding="utf-8")
    check_in(old, text)
    design.platform_file.write_text(text.replace(old, new), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        load_design(design.root, design.platform_file)


def test_the_top_has_no_vendor_unit(tmp_path: Path) -> None:
    """External clocks and reset, the console on pins and no PLL."""
    text = render_asic_top(_design(tmp_path).top)
    for wanted in (
        "entity chip_asic_top is",
        "i_clk_fetch",
        "has_uart_pins => true",
        "has_uart_jtag => false",
        "switches_width => 10",
        "entity work.flash",
        "i_wren_b    => '0'",
    ):
        check_in(wanted, text)
    for unwanted in ("virtual_jtag", "pll", "fast_icache_select", "altera"):
        check_not_in(unwanted, text)


def test_a_platform_without_pins_omits_their_ports(tmp_path: Path) -> None:
    """A role that is not listed has no port."""
    text = render_asic_top(_design(tmp_path, peripherals=()).top)
    check_not_in("io_switches => ", text)
    check_not_in("o_display_hex", text)
    check_in("switches_width => 0", text)
    check_in("keys_width => 0", text)
    check_in("has_display => false", text)


def test_generate_writes_the_files_of_the_flow(tmp_path: Path) -> None:
    """Top, constraints, sources with the ASIC memory and macros."""
    design = _design(tmp_path)
    done = generate_files(design, design.root / "build")
    check(done.files["top"].is_file())
    sdc = done.files["sdc"].read_text(encoding="utf-8")
    check_in("-waveform {8.250 18.250} [get_ports i_clk_core]", sdc)
    check_in("-waveform {0.000 10.000} [get_ports i_clk_fetch]", sdc)
    check_in("Memory/asic/block_ram.vhd", done.sources)
    check_not_in("Memory/altera/block_ram.vhd", done.sources)
    manifest = json.loads(done.files["macros"].read_text(encoding="utf-8"))[
        "macros"
    ]
    counted = {
        (m["name"], m["generics"].get("init_file", ""), m["instances"])
        for m in manifest
    }
    check_in(("rom_1r", "./boot_memory_init.mif", 1), counted)
    check_in(("rom_1r", "./init.mif", 2), counted)
    check_in(("sram_1rw", "", 1), counted)
    widths = [
        m["generics"]["width"] for m in manifest if m["name"] == "io_pad_bidir"
    ]
    check_equal(sorted(widths), [4, 10])


def test_the_variant_swaps_only_the_listed_components(
    tmp_path: Path,
) -> None:
    """Without a variant the FPGA memory stays; an unknown one fails."""
    root = _workspace(tmp_path)
    check_equal(
        ordered_sources(root, ["Memory/flash"]),
        ["Memory/altera/block_ram.vhd", "Memory/flash.vhd"],
    )
    check_equal(
        ordered_sources(root, ["Memory/flash"], "asic"),
        ["Memory/asic/block_ram.vhd", "Memory/flash.vhd"],
    )
    with pytest.raises(SourcesError, match="unknown variant"):
        ordered_sources(root, ["Memory/flash"], "tape")


def _cell(
    kind: str,
    connections: dict[str, list[int]],
    parameters: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Build a cell of a netlist in JSON."""
    return {
        "type": kind,
        "connections": connections,
        "parameters": parameters or {},
    }


def _netlist(cells: dict[str, Any], nets: dict[str, Any]) -> dict[str, Any]:
    """Build a netlist with one module `top`."""
    return {"modules": {"top": {"cells": cells, "netnames": nets}}}


def _net(bits: list[int], init: str = "") -> dict[str, Any]:
    """Build a public net, with an initial value or not."""
    attributes = {"init": init} if init else {}
    return {"bits": bits, "hide_name": 0, "attributes": attributes}


def test_stored_bits_are_split_by_reset_and_initial_value() -> None:
    """A reset covers a bit; without it the value is reported."""
    cells = {
        "a": _cell("$adff", {"Q": [2]}),
        "b": _cell("$dffe", {"Q": [3, 4]}),
    }
    nets = {"kept": _net([2], "0"), "pair": _net([3, 4], "x1")}
    found = check_module.init_values(
        netlist.flop_bits(_netlist(cells, nets), "top")
    )
    check_equal(
        (found["reset_covered"], found["power_up"], found["no_init"]),
        (1, 1, 1),
    )
    check_equal(
        found["items"],
        [
            {"signal": "pair", "bits": 1, "init": False},
            {"signal": "pair", "bits": 1, "init": True},
        ],
    )


def test_latches_tristates_and_black_boxes_are_found() -> None:
    """Each kind of cell is listed, with the generics of the boxes."""
    cells = {
        "l": _cell("$dlatch", {"Q": [2]}),
        "t": _cell("$tribuf", {"Y": [3]}),
        "m": _cell("$mul", {"Y": [4]}),
        "r": _cell(
            "rom_1r",
            {"i_address": [5, 6]},
            {"address_width": "0010", "init_file": "./init.mif"},
        ),
        "s": _cell("$scopeinfo", {}),
    }
    found = _netlist(cells, {})
    check_equal(netlist.latches(found, "top"), ["l"])
    check_equal(netlist.tristates(found, "top"), ["t"])
    check_equal(netlist.multipliers(found, "top"), 1)
    check_equal(
        netlist.black_boxes(found, "top"),
        [key("rom_1r", address_width=2, init_file="./init.mif")],
    )
    check_equal(netlist.wrong_widths(found, "top"), [])


def test_a_port_cut_to_another_width_is_found() -> None:
    """A macro port must have the width its generic says."""
    cells = {
        "r": _cell("rom_1r", {"i_address": [2]}, {"address_width": "1110"}),
        "p": _cell("io_pad_bidir", {"io_pad": [3, 4]}, {"width": "11"}),
    }
    check_equal(
        netlist.wrong_widths(_netlist(cells, {}), "top"),
        ["r.i_address has 1 bits, not 14", "p.io_pad has 2 bits, not 3"],
    )


def test_missing_and_undeclared_macros_are_errors() -> None:
    """The black boxes have to be exactly the declared ones."""
    rom = key("rom_1r", word_count=4)
    declared = grouped([rom, rom])
    check_equal(check_module.macro_findings(declared, [rom, rom]), [])
    found = check_module.macro_findings(declared, [rom, key("other")])
    check_equal(
        [item.code for item in found],
        ["missing_macro", "unexpected_black_box"],
    )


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
    """A vendor folder, library or megafunction fails; a comment not."""
    write(tmp_path / path, text)
    found = check_module.vendor_findings(tmp_path, [path])
    check_equal(bool(found), bad)


def test_the_synthesis_replaces_the_boxes_of_ghdl() -> None:
    """The parametrised boxes are read before the hierarchy."""
    text = script(("a.vhd", "b/c.vhd"), "top")
    check(text.index("delete =rom_1r") < text.index("read_verilog -lib"))
    check(text.index("read_verilog -lib") < text.index("hierarchy"))
    with pytest.raises(ValueError, match="unsafe"):
        script(("a.vhd; shell",), "top")


def _synthesis(netlists: dict[str, Any], problems: int = 0) -> Synthesis:
    """Give a synthesis that did not run Yosys."""
    return Synthesis("", netlists, netlists, problems)


def test_check_reports_what_the_netlist_has(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The macros that are not there and the latch fail the check."""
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
    check_equal(codes, {"missing_macro", "latch", "netlist"})
    check(not result.passed)


def test_check_does_not_synthesize_a_stale_top(tmp_path: Path) -> None:
    """Without the generated top nothing runs."""
    design = _design(tmp_path)
    result = check_module.check_design(design, design.root / "build")
    check_equal([item.code for item in result.findings], ["stale_top"])


def _run(
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    *argv: str,
) -> tuple[object, dict[str, Any]]:
    """Run the command line and read its JSON."""
    monkeypatch.setattr("sys.argv", ["riscv-tools", *argv])
    with pytest.raises(SystemExit) as done:
        cli.main()
    return done.value.code, json.loads(capfd.readouterr().out)


def test_the_command_answers_in_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """`generate` lists the files; `check` fails without a top."""
    design = _design(tmp_path)
    common = ("--root", str(design.root), "asic")
    platform = f"{FOLDER}/platform.yaml"
    status, found = _run(
        monkeypatch, capfd, *common, "check", "--platform", platform
    )
    check_equal((status, found["error"]["code"]), (1, "check_failed"))
    check_equal(found["problems"][0]["code"], "stale_top")
    status, found = _run(
        monkeypatch, capfd, *common, "generate", "--platform", platform
    )
    check_equal((status, found["ok"]), (0, True))
    check_equal(
        found["data"]["files"]["sdc"], "build/asic/chip/chip_asic_top.sdc"
    )
    status, found = _run(
        monkeypatch, capfd, *common, "check", "--platform", "none.yaml"
    )
    check_equal(found["error"]["code"], "not_found")


def test_a_failed_synthesis_leaves_no_old_netlist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The netlist of an earlier run is removed before Yosys runs."""
    out = tmp_path / "out"
    write(out / "netlist.v", "old")

    def failed(*_: object, **__: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess([], 1, "ERROR: no", "")

    def found(_: str) -> str:
        return "yosys"

    monkeypatch.setattr(synthesis.shutil, "which", found)
    monkeypatch.setattr(synthesis.subprocess, "run", failed)
    done = synthesis.synthesize(tmp_path, ("a.vhd",), "top", out)
    check(done.netlist is None)
    check(not (out / "netlist.v").exists())


def test_a_misaligned_flash_shifts_the_word_address(
    tmp_path: Path,
) -> None:
    """The storage origin inside the macro is taken out of the index."""
    top = _design(tmp_path).top
    regions = [dict(region) for region in top.platform["regions"]]
    regions[1] |= {"base": 0x30000, "size": 0x1F000}
    moved = replace(top, platform=top.platform | {"regions": regions})
    text = render_asic_top(moved)
    check_in("- to_unsigned(32768 mod (FLASH_STORAGE_BYTES / 4), ", text)
    check_not_in("to_unsigned(32768", render_asic_top(top))


def test_every_process_closes_with_its_own_label(tmp_path: Path) -> None:
    """Each `end process X;` closes a process opened with label X."""
    text = render_asic_top(_design(tmp_path).top)
    opened = re.findall(r"^\s*(\w+)\s*:\s*process\b", text, re.MULTILINE)
    closed = re.findall(r"^\s*end\s+process\s+(\w+)\s*;", text, re.MULTILINE)
    check(len(opened) > 0, "the top has no labelled process")
    check_equal(opened, closed)
    check_in("proc_reset : process", text)


def test_the_top_is_valid_vhdl_syntax(tmp_path: Path) -> None:
    """GHDL accepts the syntax of the generated ASIC top."""
    ghdl = shutil.which("ghdl")
    if ghdl is None:
        pytest.skip("ghdl not installed")
    source = tmp_path / "asic_top.vhd"
    source.write_text(render_asic_top(_design(tmp_path).top))
    done = subprocess.run(
        [ghdl, "-s", "--std=08", str(source)],
        capture_output=True,
        text=True,
        check=False,
    )
    errors = [
        line
        for line in (done.stdout + done.stderr).splitlines()
        if "error" in line
        and "not found in library" not in line
        and "no unit" not in line
        and "was not analysed" not in line
    ]
    check_equal(errors, [])

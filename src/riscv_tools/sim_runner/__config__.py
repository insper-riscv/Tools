"""Define defaults for driving cocotb/GHDL simulation.

Overridden under `sim:` in a project's config.yaml.
"""

from typing import Any

DEFAULTS: dict[str, dict[str, Any]] = {
    "sim": {
        # Top-level VHDL entity GHDL elaborates and cocotb attaches to;
        # project-specific, no sane default.
        "toplevel": None,
        # VHDL source files, in dependency order, project-specific,
        # no sane default.
        "vhdl_sources": None,
        # Components of the `provides` manifests whose files are the
        # sources, in dependency order, in place of vhdl_sources (e.g.
        # [Project/x_map, Platform/modular_sim_top]).
        "targets": [],
        # Variant of the components of `targets` (`asic` swaps the
        # memories and the pins for the ones made of macros); empty
        # takes them as listed.
        "variant": "",
        # The project's own cocotb test module (e.g.
        # "sim.test_c_program"); it knows the DUT's actual signal
        # hierarchy (instruction memory/data memory memory array
        # handles, clk/rst names), which this package can't, and polls
        # tohost the same way the htif module does for real hardware. No
        # sane default.
        "test_module": None,
        # VHDL-2008 (IEEE Std 1076-2008), the newest dialect Quartus
        # accepts (VHDL93 and VHDL_2008 only), so simulation and
        # synthesis use the same one.
        "ghdl_std": "08",
        # VHDL generics to set on toplevel at GHDL's run step (see
        # sim_runner.run_test), e.g. a project whose sim-only
        # instruction memory model loads its program image via a
        # `INSTR_FILE` generic (rather than sim_runner's own
        # INSTR_HEX/TEST_NAME env vars) sets {"INSTR_FILE":
        # "{hex_path}"} here. Templates may use {hex_path} and
        # {mif_path} (this test's image, whichever sim.image selects;
        # the other is empty) and {boot_memory_hex_path} and
        # {boot_memory_mif_path} (the boot memory's, the same for every
        # test). See run_suite. Empty by default, most toplevels need no
        # generic overrides at all.
        "parameters": {},
        # Text of the config_pkg of the profile (the base and the
        # extensions of the core are constants of that package, not
        # generics of the toplevel). `platform sync` writes it from the
        # platform; the runner compiles it in place of the
        # config_pkg.vhd of vhdl_sources. Empty keeps the file as is.
        "config_pkg": "",
        # Format of the .hex a simulation loads: "words" is one 32-bit
        # word per line, with leading zero words so a program linked
        # above address 0 lands at its real word index; "verilog" is
        # what `objcopy -O verilog` writes, with `@<word address>`
        # lines and four words per line, so the memory model loading it
        # must understand both.
        "hex_format": "words",
        # Which image a simulation loads, and so which manifest `sim`
        # reads by default: "hex" is <build_dir>/sim/manifest.json (from
        # `compile --emit hex`), "mif" is <build_dir>/real/manifest.json
        # (from `compile --emit mif`), the same images the hardware
        # loads. With "mif", `sim` also builds the boot memory's .mif
        # (`{boot_memory_mif_path}` below).
        "image": "hex",
        # Extra arguments for GHDL's analyze, elaborate and run steps,
        # e.g. ["-fsynopsys", "-fexplicit"] for a vendor simulation
        # library that needs them.
        "ghdl_flags": [],
        # VHDL libraries to analyze once per `sim` run, before
        # vhdl_sources, as {library name: [source files]} (e.g.
        # Quartus' altera_mf, for a toplevel that instantiates its
        # memory IP). `$VAR` and `${VAR}` in a path are replaced from
        # the environment; an unset variable is an error.
        "libraries": {},
        # Files copied into each test's run directory (the simulator's
        # working directory) before it runs, as {file name: source},
        # for a design that opens a file by a fixed name (e.g. an
        # altsyncram `init_file`). The source is a template, see
        # `parameters` for the names.
        "run_files": {},
        # Extra environment variables for the project's test module, as
        # {name: template}; same templates as `parameters`.
        "env": {},
        # Directories (relative to the project root) put on the module
        # search path of the simulation's test module, so `test_module`
        # can live outside the project, e.g. in the platform repository
        # a config `extends:`.
        "python_path": [],
    },
}

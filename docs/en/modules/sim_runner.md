# `sim_runner`

Drives cocotb/GHDL simulation, the simulation-side counterpart to [`orchestrator`](orchestrator.md), which drives real hardware over JTAG instead. Owns no DUT-specific knowledge itself: a project's own cocotb `test_module` (see Configuration below) knows the actual VHDL signal hierarchy and polls `tohost` from simulated signals directly, the same convention [`htif`](htif.md) uses for real hardware.

Needs GHDL on `PATH`; cocotb is already a dependency of the package.

The `sim` CLI runs every manifest entry by default (`<build_dir>/sim/manifest.json`, or the one of `--manifest`). `--only` selects named
tests and `--exclude` omits named tests; both are repeatable and accept
comma-separated names. Exclusions win when both options name the same test.
Unknown names and an empty final selection are errors.
An explicitly empty filter value is also an error, so an empty CI variable cannot
accidentally turn `--only` into a full-suite run.

## 1. Configuration

| Key | Meaning |
| :--- | :--- |
| `sim.toplevel` | Top-level VHDL entity GHDL elaborates and cocotb attaches to. No default; project-specific. |
| `sim.vhdl_sources` | VHDL source files, in dependency order (see [`vhdl_sort`](vhdl_sort.md)). No default. |
| `sim.targets` | Components of the `provides` manifests whose files, in dependency order, are the sources, in place of `sim.vhdl_sources` (for example `[Project/x_map, Platform/modular_sim_top]`). Empty by default. |
| `sim.variant` | Variant of the components of `sim.targets` ([sources.md](sources.md)); `asic` builds the memories and the pins over the macros. Empty by default. |
| `sim.test_module` | The project's own cocotb test module. No default; it's the piece that knows the DUT's signal names and polls its `tohost`. |
| `sim.ghdl_std` | VHDL standard GHDL analyzes against (default `"08"`, VHDL-2008). |
| `sim.parameters` | VHDL generics set on the toplevel at GHDL's run step, e.g. a sim-only instruction memory model that loads its image via a generic rather than an env var. Empty by default. |
| `sim.config_pkg` | Text of the `config_pkg` of the profile, which `platform sync` writes from the platform. The runner writes it to the directory of the profile and compiles it in place of the `config_pkg.vhd` of `sim.vhdl_sources`, because the base and the extensions of the core are constants of that package and not generics of the top. Empty by default, which keeps the sources as they are. |
| `sim.hex_format` | `words` (default) or `verilog`: the layout of the `.hex` that `compile --emit hex` writes ([compiler](compiler.md), section 6). |
| `sim.python_path` | Folders, relative to the project root, put on the simulation's module search path besides the root itself. Empty by default. |
| `sim.image` | `hex` (default) or `mif`: the image the simulation loads, see Simulating with the hardware memories below. |
| `sim.ghdl_flags` | Extra GHDL arguments, applied at the analyze, elaborate and run steps. Empty by default. |
| `sim.libraries` | VHDL libraries analyzed once before the sources, as `{library: [files]}`. Empty by default. |
| `sim.run_files` | Files copied into each test's run directory, as `{file name: source}`. Empty by default. |
| `sim.env` | Extra environment variables for the cocotb test module, as `{name: template}`. Empty by default. |

`sim.parameters`, `sim.run_files` and `sim.env` are templates: `{hex_path}`, `{mif_path}`, `{boot_memory_hex_path}` and `{boot_memory_mif_path}` are replaced per test (see [configuration.md](../configuration.md)).

A PLIC line generic (`*_irq_id`), or a generic turned off (`false` or `off`), that the toplevel does not declare is left out.

## 2. Simulating with the hardware memories

By default the simulation loads `.hex` images into plain VHDL array models of the memories. A design whose hardware top instantiates the vendor's memory IP (Quartus `altsyncram`) can be simulated with that IP instead, so the simulated memories behave as the ones on the FPGA do. The pieces, all configuration:

1. `sim.image: mif`, so each test loads the `.mif` that `compile --emit mif` writes and that the hardware loads, and so the boot memory's `.mif` is built too.
2. `sim.libraries`, with the vendor library (for Quartus, `altera_mf_components.vhd` then `altera_mf.vhd` from the installation's `eda/sim_lib` directory, through an environment variable so the path is not fixed) and `sim.ghdl_flags` with what that library needs (`-fsynopsys -fexplicit -frelaxed`). The library is analyzed once per `sim` run, below `<build_dir>/sim/sim_work/<simulation-profile>/libraries`. Each distinct `sim` configuration gets a stable, separate profile directory, with a readable top-level prefix and a configuration fingerprint, so incompatible GHDL units cannot cross profiles even when they use the same top-level entity.
3. `sim.run_files`, because the IP reads its initial content from a file name fixed in the VHDL (for instance `init.mif`): each entry copies the test's image, or the boot memory's, to that name in the run directory.
4. `sim.env`, to tell a test module written for a different top (other clock and reset names, other timeout) what to drive.

The clock and PLL are not part of this: a PLL's simulation model is usually not VHDL (Quartus' is SystemVerilog, which GHDL does not run), so the design provides a behavioral stand-in with the same ports and parameters.

The `extends:` key of the project's config lets this be a short second config file next to the default one, and `--config` picks it.

## 3. Simulation memory

The simulated memories are signal arrays, which GHDL allocates on the stack. Before simulating, the runner raises the stack limit of the process to the maximum the system allows.

## 4. Prerequisites

- GHDL on `PATH`.
- With `sim.libraries`: the vendor's simulation library sources.

## 5. Tests

The tests skip when GHDL is missing.

| Test | What it verifies |
| :--- | :--- |
| `tests/test_sim_runner.py::test_sim_runner_reports_pass` | A DUT whose test passes is reported as a pass. |
| `tests/test_sim_runner.py::test_sim_runner_reports_fail` | A DUT whose test fails is reported as a fail. |
| `tests/test_sim_runner_results.py` | The `results.xml` of an earlier run is deleted before simulating, so a simulation that crashes is not reported as a pass. |
| `tests/test_sim_runner.py::test_sim_runner_parameters_reach_ghdl` | `sim.parameters` become VHDL generics at the GHDL run step. |
| `tests/test_sim_runner.py::test_sim_runner_libraries_flags_run_files_and_env` | A separately analyzed library is found, `sim.ghdl_flags` reach it, `sim.run_files` land in the run directory and `sim.env` reaches the cocotb module. |
| `tests/test_sim_runner.py::test_sim_runner_env_reaches_the_test_module` | A wrong expected value in `sim.env` fails the test, so the previous one proves the value arrives. |
| `tests/test_sim_config_pkg.py::test_the_profile_copy_takes_the_place_of_the_file` | The `config_pkg` of the profile replaces the `config_pkg.vhd` of the sources in the same position and the rest is kept. |
| `tests/test_sim_config_pkg.py::test_an_empty_text_keeps_the_sources` | Without `sim.config_pkg` the sources do not change. |
| `tests/test_sim_config_pkg.py::test_a_text_with_no_file_to_replace_is_refused` | A `sim.config_pkg` with no `config_pkg.vhd` in the sources is refused. |
| `tests/test_config_from_platform.py::test_the_profile_reaches_the_core_through_the_config_pkg` | The E base and the extensions of the profile come out as constants of `sim.config_pkg`, not as `sim.parameters`. |
| `tests/test_sim_runner_python_path.py::test_extend_python_path_adds_the_root_relative_entries_once` | `sim.python_path` entries (and the project root) are added to `sys.path` once, ahead of what is there. |
| `tests/test_sim_runner.py::test_build_libraries_needs_the_flags_the_library_needs` | A library that needs `-fsynopsys` fails to analyze without it. |
| `tests/test_sim_runner.py::test_expand_env_replaces_variables` | `$VAR` and `${VAR}` in a path are replaced from the environment. |
| `tests/test_sim_runner.py::test_expand_env_rejects_an_unset_variable` | An unset variable is an error that names it. |
| `tests/test_sim_runner.py::test_run_suite_isolates_work_directories_by_simulation_profile` | Different `sim` configurations that share a top-level use different GHDL work directories, while repeating the same profile reuses its stable path. |
| `tests/test_sim_memories.py` | The stack limit goes up to the maximum. |
| `tests/test_config_extends.py` | `extends:` merges over the base, replaces lists, is relative to the file that names it, rejects a loop, and leaves a config without it unchanged. |

## 6. Usage

```bash
uv sync
uv run riscv-tools --config /path/to/project/config.yaml compile --emit hex
uv run riscv-tools --config /path/to/project/config.yaml sim
uv run riscv-tools --config /path/to/project/config.yaml sim --exclude uart-echo,uart-tx
```

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

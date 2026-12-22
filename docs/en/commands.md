# Command reference

🌐 [Português](../pt-br/commands.md) · [English](commands.md)

## 1. How to call a command

The general form is `riscv-tools [global options] <command> [options]`. The `--config` option points at the project's `config.yaml`, which describes how to build and run. `platform.yaml` describes the hardware, that is, core, memories and peripherals. The `--config` column of the tables says which commands require it.

```bash
uv run riscv-tools --version                  # or -V, the installed version
uv run riscv-tools --help                     # every command
uv run riscv-tools <command> --help           # the options of one command
```

The other global options are in [`cli`](modules/cli.md). Every option of every command is in [Options per command](command-options.md).

## 2. Create a project

| Command | `--config` | What it does |
| :--- | :--- | :--- |
| [`new-project`](modules/new_project.md) | no | Creates a project for a catalog board, for simulation or for ASIC. |
| [`project build`, `flash`, `doctor`, `help`](modules/project.md) | no | Builds, programs, checks and explains the created project. |
| [`project migrate`](modules/migrate.md) | no | Creates the project of another board from an existing one. |
| [`base status`, `fetch`, `update`](modules/app_api.md) | no | Downloads and updates the local copy of `Platform` and the modules. |
| [`describe`](modules/app_api.md) | no | Lists boards, targets, profiles and peripherals in JSON. |
| [`platform show`, `apply`, `check`](modules/app_api.md) | no | Reads, changes and checks `platform.yaml` in JSON. |
| [`platform sync`](modules/platform_sync.md) | no | Writes the `config.yaml` of a platform into the consuming project. |

```bash
uv run riscv-tools new-project --new demo --board de0-cv
```

## 3. Build

| Command | `--config` | What it does |
| :--- | :--- | :--- |
| [`compile`](modules/compiler.md) | yes | Compiles the tests into `.mif`, `.hex` or [assembly](modules/c_to_asm.md). |
| [`generate-header`](modules/htif.md) | yes | Generates `rv32_test.h`, the header a test uses to finish. |
| [`generate-memory-map`](modules/memory_map.md) | no | Generates linker flags, the boot memory script and the VHDL package. |
| [`generate-config-pkg`](modules/config_package.md) | no | Generates the VHDL package of constants of a platform. |
| [`profiles`](modules/profiles.md) | no | Lists the valid combinations of core extensions. |
| [`check-boot-size`](modules/boot_size.md) | no | Checks that the boot code fits the `BOOT_MEMORY`. |
| [`check-multilib`](modules/multilib.md) | no | Checks that the GCC libraries serve the `-march` and the `-mabi`. |
| [`build-libs`](modules/libs_build.md) | no | Generates the C, C++ or Rust libraries of a `-march` and `-mabi` in a cache of the project. |

```bash
uv run riscv-tools --config config.yaml compile --emit mif
uv run riscv-tools --config config.yaml compile --emit mif --only test-a,test-b
uv run riscv-tools --config config.yaml compile --emit asm
```

## 4. Simulate

`sim` needs GHDL on the `PATH` and `spike-run` needs Spike, the RISC-V reference instruction simulator. A golden is the expected result of a test, stored as JSON.

| Command | `--config` | What it does |
| :--- | :--- | :--- |
| [`sim`](modules/sim_runner.md) | yes | Runs the built tests in the cocotb simulation with GHDL. |
| [`spike-run`](modules/spike_run.md) | yes | Runs each test on Spike and reports whether it passed. |
| [`debug`](modules/debug_session.md) | no | Debugs the program with OpenOCD and GDB on Spike or on a JTAG, with semihosting. |
| [`debug-semihosting`](modules/debug_session.md) | no | Writes the semihosting module of a Rust program. |
| [`generate-golden`](modules/golden_generator.md) | yes | Generates a golden by running an ELF on Spike. |
| [`trace-compare`](modules/trace_compare.md) | no | Points at the first instruction where the design diverges from Spike. |
| [`trace`](modules/trace_common.md) | no | Configures (`trace configure`), starts (`start`), stops (`stop`), collects (`collect`) and decodes (`decode`) the processor trace. |

```bash
uv run riscv-tools --config config.yaml compile --emit hex
uv run riscv-tools --config config.yaml sim --only test-a,test-b
uv run riscv-tools --config config.yaml generate-golden build/real/some_test.elf \
    --march rv32im --start 0x10 --end 0x20 --out golden/some_test.json
```

## 5. Use the board

The SDRAM is the external memory chip of the board, reached through a debug port over JTAG.

### 5.1. Select and program

| Command | `--config` | What it does |
| :--- | :--- | :--- |
| [`board scan`, `select`, `lock`, `doctor`](modules/board.md) | no | Identifies, selects, locks and diagnoses the boards. |
| [`board generate`](modules/board_generate.md) | no | Generates the Quartus project of a platform on a board. |
| [`program`](modules/quartus_program.md) | yes | Compiles the Quartus project and programs the FPGA. |

### 5.2. Run and observe

| Command | `--config` | What it does |
| :--- | :--- | :--- |
| [`run`](modules/orchestrator.md) | yes | Runs the tests on the hardware and checks the results. |
| [`console`](modules/uart_console.md) | yes | Shows the program output through the JTAG UART. |
| [`display`](modules/display.md) | yes | Reads or writes the seven-segment display. |
| [`htif read`, `restart`](modules/htif.md) | yes | Reads the result of the program or restarts it. |

```bash
uv run riscv-tools --config config.yaml run
uv run riscv-tools --config config.yaml run --exclude test-a,test-b
```

### 5.3. Access the memories

| Command | `--config` | What it does |
| :--- | :--- | :--- |
| [`write-instr`](modules/rom_writer.md) | yes | Writes a `.mif` into the instruction memory without reprogramming the FPGA. |
| [`zero-data`](modules/ram_zero.md) | yes | Zeroes the data memory. |
| [`dump-data`](modules/ram_dump.md) | yes | Copies the data memory, or an SDRAM region, into a file. |
| [`load-data`](modules/ram_load.md) | yes | Loads a binary into the SDRAM, checks it and starts the program. |
| [`load-instr`](modules/flash_load.md) | yes | Writes a program into the instruction memory held in the SDRAM. |
| [`flash-image pack`, `verify`, `send`](modules/flash_image.md) | `send` | Packs, checks and sends the image of a program. |

## 6. Certify

ACT4 is the RISC-V architecture certification suite.

| Command | `--config` | What it does |
| :--- | :--- | :--- |
| [`certify`](modules/certify.md) | yes | Builds and runs ACT4 in the cocotb simulation with GHDL. |
| [`certify-board`](modules/certify.md) | yes | Builds the ACT4 tests and runs each one on the board. |

## 7. Verify

### 7.1. Repository and code

| Command | `--config` | What it does |
| :--- | :--- | :--- |
| [`check-guides`](modules/guides.md) | no | Checks the code against the contribution guides of the organization. |
| [`check-tree`](modules/tree_check.md) | no | Checks the folders and files of a repository. |
| [`check-paths`](modules/path_check.md) | no | Fails when a path listed in the project does not exist. |
| [`check-names`](modules/check_names.md) | no | Refuses the names that configuration and RTL do not take. |
| [`check-vhdl-style`](modules/vhdl_style.md) | no | Checks the style of the VHDL files with VSG. |
| [`vsg-config`, `vsg-rules`, `vhdl-files`](modules/vhdl_style.md) | no | Show the VSG configuration, rules and files. |
| [`vhdl-sort`](modules/vhdl_sort.md) | no | Orders VHDL files by dependency for the GHDL analysis. |
| [`extensions`](modules/extensions.md) | no | Checks what comes from the table of extensions and, with `--write`, rewrites it. |
| [`sources`](modules/sources.md) | no | Lists the sources of a target from the `provides` manifests. |
| [`ipxact extract`, `generate`, `check`](modules/ipxact.md) | no | Generates and checks the IP-XACT descriptions of the VHDL blocks. |

```bash
uv run riscv-tools vhdl-sort src/**/*.vhd
```

### 7.2. Platform and hardware

| Command | `--config` | What it does |
| :--- | :--- | :--- |
| [`check-memory-map`](modules/memory_map.md) | no | Checks that the copies of the memory map agree with `platform.yaml`. |
| [`check-boards`](modules/board_schema.md) | no | Checks the catalog of boards, families and chips. |
| [`check-fit`](modules/fit_estimate.md) | no | Checks that the compiled circuit fits the board. |
| [`calibrate run`, `fit`, `verify`](modules/calibration.md) | no | Measures profiles on Quartus and fits the resource estimator. |
| [`timing-paths`](modules/timing_paths.md) | yes | Lists the worst setup paths of the compiled project. |
| [`asic generate`, `check`](modules/asic.md) | no | Generates the files of the ASIC target and checks the Yosys netlist. |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../LICENSE).

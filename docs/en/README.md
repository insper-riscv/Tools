# RISC-V Tools documentation

🌐 [Português](../pt-br/README.md) · [English](README.md)

## 1. Guides and references

| Document | What it brings |
| :--- | :--- |
| [Command reference](commands.md) | Every command, grouped by task. |
| [Configuration reference](configuration.md) | The keys of `config.yaml`. |
| [Options per command](command-options.md) | Every option of every command, generated from the argument parser. |
| [Installation](installation.md) | Install from the published package or from the source. |
| [Architecture](architecture.md) | Inputs, data flow and layers of the package. |
| [Troubleshooting](troubleshooting.md) | Common errors of `./rt`, `project doctor` and the board. |
| [Creating a C test](creating-a-c-test.md) | How to write a test in C. |
| [Creating an assembly test](creating-an-asm-test.md) | How to write a test in assembly. |
| [Generating a golden with Spike](generating-a-golden.md) | How to obtain the expected result of a test. |
| [GitHub Actions workflows](github-actions.md) | One CI workflow for each task. |
| [HTIF protocol](htif-protocol.md) | How the program reports its result to the computer. |
| [Board identification in the lab](board-identification-lab.md) | Ambiguity cases between boards observed on hardware. |
| [Development](development.md) | Tests and package organization. |
| [Publishing a version](release.md) | What the release does and what the pull request of a version updates. |
| [Adding a board](https://github.com/insper-riscv/Insper-RISC-V/blob/main/docs/en/guide/adicionar-placa.md) | Guide of the Insper-RISC-V repository for a new board. |

## 2. Command line and build modules

| Module | What it does |
| :--- | :--- |
| [`cli`](modules/cli.md) | Reads the arguments and calls each command. |
| [`process`](modules/process.md) | Starts the subprocesses, without a shell and with a timeout. |
| [`proc`](modules/proc.md) | Runs a program showing and keeping its output. |
| [`settings`](modules/settings.md) | Builds the configuration with the defaults of the modules. |
| [`config_files`](modules/config_files.md) | Reads the configuration files and `extends:`. |
| [`config_section`](modules/config_section.md) | Names the missing key of the configuration. |
| [`config_schema`](modules/config_schema.md) | Checks the type and name of each key of `config.yaml`. |
| [`config_views`](modules/config_views.md) | Lists the keys each command requires from a section of the configuration. |
| [`mapping_access`](modules/mapping_access.md) | Reads a key of a YAML mapping as a table. |
| [`run_overrides`](modules/run_overrides.md) | Holds the global options `--profile`, `--memory`, `--board`, `--board-id` and `--cable`. |
| [`log_setup`](modules/log_setup.md) | Sets the level of the diagnostic records from `-v` and `-q`. |
| [`catalog_location`](modules/catalog_location.md) | Finds the board catalogue. |
| [`repo_walk`](modules/repo_walk.md) | Walks the files that belong to the repository. |
| [`rtl_names`](modules/rtl_names.md) | Reads the generics of the VHDL entities of the project. |
| [`compiler`](modules/compiler.md) | Compiles C and assembly into ELF and binary. |
| [`bin_to_image`](modules/bin_to_image.md) | Converts the binary into `.mif` and `.hex`. |
| [`c_to_asm`](modules/c_to_asm.md) | Converts C into readable assembly. |
| [`boot_memory`](modules/boot_memory.md) | Builds the bootloader shared by the tests. |
| [`boot_size`](modules/boot_size.md) | Measures the boot code against the `BOOT_MEMORY`. |
| [`multilib`](modules/multilib.md) | Checks the GCC library picked for each architecture. |
| [`libs_build`](modules/libs_build.md) | Generates on demand the C, C++ and Rust libraries of a core. |
| [`run_log`](modules/run_log.md) | Keeps the output history of each run. |

## 3. Simulation and certification modules

| Module | What it does |
| :--- | :--- |
| [`sim_runner`](modules/sim_runner.md) | Drives the cocotb simulation with GHDL. |
| [`certify`](modules/certify.md) | Builds and runs the ACT4 suite. |
| [`golden_generator`](modules/golden_generator.md) | Generates the expected result by running on Spike. |
| [`spike_exec`](modules/spike_exec.md) | Prepares and starts Spike. |
| [`spike_run`](modules/spike_run.md) | Runs the tests on Spike and reports the verdict. |
| [`debug_session`](modules/debug_session.md) | Debugs C, C++ and Rust with OpenOCD, GDB and semihosting. |
| [`jtag_bitbang`](modules/jtag_bitbang.md) | Links OpenOCD to the JTAG of a simulation. |
| [`mem_validator`](modules/mem_validator.md) | Compares the data memory dump with the golden. |
| [`trace_compare`](modules/trace_compare.md) | Compares the design and Spike instruction by instruction. |
| [`trace_common`](modules/trace_common.md) | Configures, collects and decodes the processor trace. |
| [`ntrace`](modules/ntrace.md) | Decodes the N-Trace 1.0. |
| [`etrace`](modules/etrace.md) | Decodes the E-Trace 2.1, instruction and data. |

## 4. Board modules

| Module | What it does |
| :--- | :--- |
| [`board`](modules/board.md) | Identifies, selects and locks the board. |
| [`jtag`](modules/jtag.md) | Detects the cable and runs `.tcl` scripts. |
| [`quartus_root`](modules/quartus_root.md) | Finds the installed Quartus. |
| [`quartus_program`](modules/quartus_program.md) | Recompiles the whole project and programs the FPGA. |
| [`orchestrator`](modules/orchestrator.md) | Runs the complete suite on the hardware. |
| [`htif`](modules/htif.md) | Reads the test result and restarts the core. |
| [`uart_console`](modules/uart_console.md) | Shows the program output through the JTAG UART. |
| [`display`](modules/display.md) | Drives the seven-segment display and the failure flag. |

## 5. On-board memory modules

| Module | What it does |
| :--- | :--- |
| [`mem_edit`](modules/mem_edit.md) | Reads and writes memories through the Intel content editor. |
| [`rom_writer`](modules/rom_writer.md) | Writes the instruction memory without reprogramming. |
| [`instruction_images`](modules/instruction_images.md) | Splits the program across several instruction memories. |
| [`ram_zero`](modules/ram_zero.md) | Zeroes the data memory. |
| [`ram_dump`](modules/ram_dump.md) | Copies the data memory into a file. |
| [`ram_target`](modules/ram_target.md) | Decides where the data memory is. |
| [`ram_load`](modules/ram_load.md) | Loads files into the SDRAM and starts the program. |
| [`sdram_debug`](modules/sdram_debug.md) | Reads and writes the SDRAM through the debug port. |
| [`sdram_windows`](modules/sdram_windows.md) | Defines the memory regions inside the SDRAM. |
| [`flash_image`](modules/flash_image.md) | Packs and checks the image of a program. |
| [`flash_load`](modules/flash_load.md) | Writes over JTAG the instruction memory held in the SDRAM. |
| [`flash_loader`](modules/flash_loader.md) | Writes the dual-port instruction memory over JTAG. |
| [`nor_program`](modules/nor_program.md) | Writes bank A of the NOR FLASH. |

## 6. Platform and generator modules

| Module | What it does |
| :--- | :--- |
| [`board_schema`](modules/board_schema.md) | Reads and checks the board catalog. |
| [`board_check`](modules/board_check.md) | Checks what the platform asks against what the board offers. |
| [`board_inputs`](modules/board_inputs.md) | Reads the files the generators consume. |
| [`board_ports`](modules/board_ports.md) | Builds the ports and pins of the top level. |
| [`board_video`](modules/board_video.md) | Resolves the video mode of a board. |
| [`board_clocks`](modules/board_clocks.md) | Decides the clock frequencies and phases. |
| [`board_generate`](modules/board_generate.md) | Generates the Quartus project of a platform. |
| [`board_equivalence`](modules/board_equivalence.md) | Compares the generated project with the handwritten one. |
| [`top_generator`](modules/top_generator.md) | Generates the top level of the board. |
| [`pll_generator`](modules/pll_generator.md) | Computes and writes the PLL. |
| [`sdc_generator`](modules/sdc_generator.md) | Generates the timing constraints. |
| [`pin_assignments`](modules/pin_assignments.md) | Writes the pin assignments. |
| [`chip_package`](modules/chip_package.md) | Generates the VHDL package with the timings of a chip. |
| [`quartus_project`](modules/quartus_project.md) | Generates the `.qpf` and `.qsf` files. |
| [`quartus_values`](modules/quartus_values.md) | Checks the values handed to the Quartus. |
| [`memory_map`](modules/memory_map.md) | Generates and checks the memory map. |
| [`memory_choice`](modules/memory_choice.md) | Chooses the memories, caches and banks of the platform. |
| [`core_map`](modules/core_map.md) | Reads the core, the `-march` and the `boot_config.h` of the platform. |
| [`interrupt_map`](modules/interrupt_map.md) | Reads the PLIC, the CLINT and the timers of the platform. |
| [`sdram_clock`](modules/sdram_clock.md) | Computes the SDRAM clock and the core clock. |
| [`runtime_map`](modules/runtime_map.md) | Generates the C++ support and the FreeRTOS files. |
| [`config_package`](modules/config_package.md) | Generates the `config_pkg` VHDL package. |
| [`check_names`](modules/check_names.md) | Refuses the earlier names of switches and memories. |
| [`asic`](modules/asic.md) | Generates the ASIC target and checks the netlist. |

## 7. Project modules

| Module | What it does |
| :--- | :--- |
| [`new_project`](modules/new_project.md) | Creates a project for a board. |
| [`project`](modules/project.md) | Brings the short commands of a created project. |
| [`migrate`](modules/migrate.md) | Moves a project from one board to another. |
| [`platform_sync`](modules/platform_sync.md) | Writes the `config.yaml` of a platform. |
| [`app_api`](modules/app_api.md) | Offers the JSON interface of PlatformApp. |
| [`profiles`](modules/profiles.md) | Lists the valid profiles of a core. |
| [`extensions`](modules/extensions.md) | Holds the table of extensions and checks what comes from it. |

## 8. Analysis and verification modules

| Module | What it does |
| :--- | :--- |
| [`guides`](modules/guides.md) | Checks the repository against the organization guides. |
| [`markdown_style`](modules/markdown_style.md) | Checks the Markdown files. |
| [`vhdl_style`](modules/vhdl_style.md) | Checks the VHDL style with VSG. |
| [`vhdl_sort`](modules/vhdl_sort.md) | Orders VHDL files by dependency. |
| [`sources`](modules/sources.md) | Lists the sources of a target. |
| [`ipxact`](modules/ipxact.md) | Generates and checks IP-XACT descriptions. |
| [`tree_check`](modules/tree_check.md) | Checks the folders and files of a repository. |
| [`path_check`](modules/path_check.md) | Checks that the paths of the configuration exist. |
| [`contained_path`](modules/contained_path.md) | Checks that a path stays inside a folder. |
| [`lock_file`](modules/lock_file.md) | Opens a lock file without following links. |
| [`timing_paths`](modules/timing_paths.md) | Lists the worst timing paths. |
| [`quartus_reports`](modules/quartus_reports.md) | Reads the Quartus resource reports. |
| [`fit_estimate`](modules/fit_estimate.md) | Estimates whether a profile fits a board. |
| [`calibration`](modules/calibration.md) | Fits the resource estimator with real measurements. |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../LICENSE).

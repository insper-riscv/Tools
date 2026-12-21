# Architecture

🌐 [Português](../pt-br/architecture.md) · [English](architecture.md)

## 1. Inputs and outputs

`riscv-tools` reads two files of a project and a board catalog, and produces files for the external tools.

| Input | What it describes |
| :--- | :--- |
| `config.yaml` | How to build and run, that is, tools, paths and options, on top of the defaults of each module ([configuration](configuration.md)). |
| `platform.yaml` | The hardware, that is, core, memories and peripherals. |
| Board catalog | Pins, clocks and chips of each supported board. |

| Output | Who consumes it |
| :--- | :--- |
| `.mif`, `.hex`, ELF and assembly images | The simulation, Spike and the FPGA. |
| VHDL package, top level, PLL, constraints and Quartus project | Quartus and GHDL. |
| Test verdict, trace and reports | Whoever runs the command. |

## 2. Data flow

```mermaid
flowchart LR
    P[platform.yaml] --> MM[memory map]
    C[board catalog] --> BS[board schema]
    MM --> GEN[VHDL and Quartus generators]
    BS --> GEN
    GEN --> Q[Quartus project]
    MM --> CC[C and assembly build]
    CFG[config.yaml] --> CC
    CC --> IMG[memory images]
    IMG --> SIM[simulation and Spike]
    IMG --> HW[programming and running on the board]
    Q --> HW
    SIM --> V[verdict]
    HW --> V
```

The memory map is the center of the flow. It comes from `platform.yaml`, and both the hardware generators and the software build read it, which keeps the VHDL and the linker in agreement about the addresses.

## 3. Layers

| Layer | Responsibility | Modules |
| :--- | :--- | :--- |
| Command line | Reads the arguments, merges the defaults of the modules and calls the command | [`cli`](modules/cli.md), [`settings`](modules/settings.md) |
| Project | Creates and operates a project folder | [`new_project`](modules/new_project.md), [`project`](modules/project.md), [`migrate`](modules/migrate.md), [`app_api`](modules/app_api.md) |
| Generation | Turns platform and board into VHDL and Quartus files | [`board_generate`](modules/board_generate.md), [`top_generator`](modules/top_generator.md), [`pll_generator`](modules/pll_generator.md), [`sdc_generator`](modules/sdc_generator.md) |
| Build | Produces ELF, binary and memory images | [`compiler`](modules/compiler.md), [`bin_to_image`](modules/bin_to_image.md), [`boot_memory`](modules/boot_memory.md) |
| Execution | Simulates, runs on Spike and uses the board | [`sim_runner`](modules/sim_runner.md), [`spike_run`](modules/spike_run.md), [`orchestrator`](modules/orchestrator.md), [`quartus_program`](modules/quartus_program.md) |
| Verification | Checks the repository and the configuration | [`guides`](modules/guides.md), [`tree_check`](modules/tree_check.md), [`path_check`](modules/path_check.md) |
| Base | Data and services used by all the others | [`memory_map`](modules/memory_map.md), [`board_schema`](modules/board_schema.md), [`config_files`](modules/config_files.md), [`process`](modules/process.md) |

The command line imports the project, generation, build and execution layers, and all of them import the base. `memory_map` is the most imported module, because every generator and every build depends on the map.

## 4. How a command crosses the layers

1. `cli` reads the arguments, loads `config.yaml` over the defaults of the modules and picks the command.
2. The command reads `platform.yaml` and builds the memory map.
3. The generators or the compiler receive that map and produce files.
4. An execution module starts the external tool through a subprocess without a shell and with a list of allowed programs, as [`process`](modules/process.md) describes, and returns the verdict.

Each module has a document in `docs/en/modules/`, listed in the [documentation index](README.md).

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../LICENSE).

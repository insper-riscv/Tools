# RISC-V Tools

🌐 [Português](README.md) · [English](README.en.md)

`riscv-tools` is the command line that creates, builds, simulates, runs and certifies bare-metal RISC-V projects.

In a project, `config.yaml` describes how to build and run. `platform.yaml` describes the hardware, that is, core, memories and peripherals.

## 1. What is in it

The tables list the most used commands of each task. The [command reference](docs/en/commands.md) covers all of them.

### 1.1. Create a project

| Command | What it does |
| :--- | :--- |
| `new-project` | Creates a project for a catalog board, for simulation or for ASIC. |
| `project` | Builds, programs and checks the created project, without Quartus options. |
| `platform` | Reads, changes and checks `platform.yaml`. |

### 1.2. Build

| Command | What it does |
| :--- | :--- |
| `compile` | Compiles C and assembly programs into memory images or assembly. |
| `generate-memory-map` | Generates the memory map files from `platform.yaml`. |
| `profiles` | Lists the valid combinations of core extensions. |

### 1.3. Simulate

| Command | What it does |
| :--- | :--- |
| `sim` | Runs the built tests in the cocotb simulation with GHDL. |
| `spike-run` | Runs the tests on Spike, the RISC-V reference instruction simulator. |
| `debug` | Debugs the program on Spike or on a JTAG with OpenOCD and GDB. |
| `trace-compare` | Points at the first instruction where the design diverges from Spike. |
| `trace` | Configures, collects and decodes the processor trace. |

### 1.4. Use the board

| Command | What it does |
| :--- | :--- |
| `board` | Identifies, selects and locks the board connected through the JTAG port. |
| `program` | Compiles the Quartus project and programs the FPGA. |
| `run` | Runs the tests on the hardware and checks the results. |
| `console` | Shows the program output through the JTAG UART. |

### 1.5. Certify

| Command | What it does |
| :--- | :--- |
| `certify` | Runs ACT4, the RISC-V architecture certification suite, in simulation. |
| `certify-board` | Runs the same ACT4 tests on the board. |

### 1.6. Verify

| Command | What it does |
| :--- | :--- |
| `check-guides` | Checks the code against the contribution guides of the organization. |
| `check-tree` | Checks the folders and files of a repository. |
| `check-memory-map` | Checks that the copies of the memory map agree with `platform.yaml`. |
| `check-fit` | Checks that the compiled circuit fits the board. |

## 2. How to use it

### 2.1. Prerequisites

| Item | What it is for | When it is needed |
| :--- | :--- | :--- |
| Linux | System where `rt`, Docker and Quartus are used | Always |
| [uv](https://docs.astral.sh/uv/) | Installs Python 3.14 and `riscv-tools` | Always |
| [Docker](https://docs.docker.com/engine/install/) usable by your user | Runs `./rt`, which uses the `ghcr.io/insper-riscv/dev_tools` image | To build and program a project |
| Quartus Prime Lite, in `/opt/altera_lite` or in the folder of `QUARTUS_ROOT` | Builds the FPGA project | For `project build` and `project flash` |
| USB-Blaster cable and a powered board | Programs the FPGA | Only for `project flash` |

Commands that only read or generate files, such as `new-project` and `check-guides`, need only `uv`.

### 2.2. First use

Create a project for the DE0-CV board:

```bash
git clone https://github.com/insper-riscv/Tools.git
cd Tools
uv sync
uv run riscv-tools new-project --new demo --board de0-cv --dir ..
```

The project brings the `rt` script, which runs `riscv-tools` in a Docker container with the Quartus of your computer:

```bash
cd ../demo
./rt project doctor   # checks files, Quartus and JTAG cable
./rt project build    # compiles the Quartus project, without programming
```

`project doctor` prints one line per check, starting with `ok`, `FAILED` or `warning`. It exits with status 1 if a required file or tool is missing, and only warns when there is no JTAG cable. If something fails, see [troubleshooting](docs/en/troubleshooting.md).

On a full installation, with the board connected, the output has this format (the Quartus path and the cable vary):

```text
ok      Platform/platform.yaml: found
ok      Platform/config.yaml: found
ok      quartus_sh: /opt/altera_lite/<version>/quartus/bin/quartus_sh
ok      quartus_pgm: /opt/altera_lite/<version>/quartus/bin/quartus_pgm
ok      jtagconfig: /opt/altera_lite/<version>/quartus/bin/jtagconfig
ok      JTAG cable (<IDCODE>): 1) USB-Blaster [1-2] has <IDCODE>
```

Without the cable, the last line becomes `warning JTAG cable (<IDCODE>): no cable lists <IDCODE>; check the USB cable and the power of the board`, and the command still exits with status 0.

To install `riscv-tools` without cloning the repository, see the [installation](docs/en/installation.md).

To test `riscv-tools` itself, in the `Tools` folder:

```bash
uv sync --group dev
uv run pytest
```

## 3. Where to start

| I want to ... | Read |
| :--- | :--- |
| Know what each command does | [Command reference](docs/en/commands.md) |
| Configure a project | [Configuration reference](docs/en/configuration.md) |
| Write a C test | [Creating a C test](docs/en/creating-a-c-test.md) |
| Develop `riscv-tools` | [Development](docs/en/development.md) |
| See every document | [Documentation index](docs/en/README.md) |

## 4. License

Distributed under the [Apache License, Version 2.0](LICENSE). See also the [authors](AUTHORS.en.md), the [contribution guide](CONTRIBUTING.en.md) and how to [cite the software](CITATION.cff).

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](LICENSE).

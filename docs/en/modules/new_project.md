# `new_project`

Creates a project for a board of the catalog without copying any platform. Inside the `dev_tools` image, one command downloads the common base `Platform` and the four modules, writes the platform from the choices and the board, registers it in the project, generates the files that follow from it and prints a short help with tips to change the project.

## 1. Usage

```bash
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/w/.home \
  -v "$PWD":/w -w /w ghcr.io/insper-riscv/dev_tools:latest \
  riscv-tools new-project --new "Meu Projeto" --board de0-cv \
  --peripherals clint,plic,leds
```

The project is left in `./meu-projeto`, inside the mounted folder, with the workspace in `./meu-projeto/hardware`. It does not need `--config`.

## 2. Options

| Option | Effect |
| :--- | :--- |
| `--new` | Name of the project, required without `--spec`: letters (upper and lower case, with accents), digits, spaces, hyphens and underscores; empty, only spaces or any other character is refused, and the identifier derived from it has to start with a letter |
| `--spec` | JSON document with the choices (`-` reads stdin), in place of the options; the answer is JSON too ([app_api.md](app_api.md)) |
| `--base` | Copies the local base of `base fetch` instead of downloading |
| `--board` | Board of the catalog; an unknown board is refused with the list of known ones |
| `--target` | What the project is for, `fpga` (default), `simulation` (section 7) or `asic` (section 8) |
| `--software`, `--no-software` | Writes or not what compiles C programs (default `--software`) |
| `--console` | Console of the programs, `jtag` or `pins` (the UART on two pins, only on boards that declare it in `console.uart`); without it the one of the target applies |
| `--profile` | Profile of the core; without it the core gets the `extensions` of the `core` of the target, today `M`, `Zicclsm`, `Zicntr`, `Zihpm`, `Zifencei`, `Zimop` and `Zicond`. Any profile gets `Zifencei`, since the instruction memory is on the bus, and the `hints` of the target, today `Zihintntl` and `Zihintpause` |
| `--peripherals` | Peripherals, separated by commas, among the ones the board offers (section 5); the UART of the console is always listed. The pins of the board have the names `leds`, `switches`, `keys` and `display`, the same on every target |
| `--instr`, `--data` | Size of the instruction region and of the data region, such as `64K` or `1M`; without it the default of the board applies (section 4) |
| `--icache`, `--dcache` | Size of the cache in bits, or `off`; without it the `cache` of the target applies, today 4096 in `fpga`. The `simulation` and `asic` targets take no cache |
| `--dir` | Folder the project is created in (default `.`) |
| `--source` | Address of the `Platform` repository to download |
| `--repo` | Uses an existing workspace instead of downloading one |
| `--no-generate` | Writes the platform and does not generate the files that follow from it |
| `--lang` | Language of the printed help, `pt` or `en` (default `pt`) |

## 3. The generated project

| Path | Content |
| :--- | :--- |
| `project.yaml`, `rt`, `README.md` | What the `project` module uses ([project.md](project.md)) |
| `hardware/.gitignore` | Ignores `build/` and `logs/` |
| `hardware/.gitmodules` | `Platform`, `Common-Components`, `Core`, `Memory` and `Peripherals` as submodules |
| `hardware/paths.yaml` | Repository `Project`, with the components `<name>_map` and `<name>_board` |
| `hardware/src/<family>/<name>/platform.yaml` | The platform |
| `.../config.yaml`, `.../runtime/boot_memory.S` | Only with `--software` |
| `hardware/tests/c/ola/src.c` | Only with `--software`: a program that prints through the `stdio` of the project and ends in success; nothing is written if the workspace already has an `ola` program |

The workspace is a git repository without commits. The commit of each module is the one the `Platform` records for it, and the module addresses, read from the `Platform`, must be `https`, with no space or control character. The `--source` address must be `https`, `ssh` or a local folder, and a submodule path that leads out of the clone stops the download.

The command does, in this order:

1. Checks the name and the sizes, before downloading anything.
2. Downloads the workspace, or uses the one of `--repo`.
3. Checks the board, the profile (among the ones `profiles/matrix.yaml` of the Core expands, read at `Core` or `Platform/Core`; the `chips_dir` of the generated config follows the same layout) and the peripherals.
4. Writes the platform folder.
5. Renders the board top in memory and, from the entities and packages it uses, derives the `requires` of the `<name>_board` component. If the top cannot be rendered, the folder is removed.
6. Generates the memory map, checks it and writes the Quartus project. A new project has no BOOT_MEMORY image yet, so the Quartus project is generated with `--no-boot-image`.

The `requires` are computed at creation. An external peripheral added by hand later must also join that component.

## 4. Memories, clocks and console

No project default is in the Tools: all come from the `Platform`.

| Data | File |
| :--- | :--- |
| Kind and size of the instruction and data memories | `boards/<board>/defaults.yaml` |
| Core, caches, clocks, addresses, console, interrupts, video and peripherals | `targets/fpga.yaml` |

The instruction memory is emulated, and the data memory is emulated or the SDRAM. The instruction memory of `--instr` must be a multiple of two 4 KiB sectors (the two banks) and the data memory of `--data` a multiple of 4 KiB. The `mem` clock of the target is only written with the SDRAM.

The console picks the PLIC source of the UART (`UART_JTAG` or `UART`) and the `stdio.c` the `config.yaml` compiles, beside the common `_exit.c`.

## 5. Offered peripherals

`peripherals` of the target gives, for each name, the block, the base and what the board must have.

| Field of the target | The board offers it when |
| :--- | :--- |
| none | Always |
| `io` | It has the input or output role |
| `bus` and `copy` | It has that copy of the role in `buses` |
| `output` | It has a video output of that kind |

The fields that follow from the pins (the ADC chip, the three wires of the accelerometer, the RGMII mode, the flow control of the serial UART and the PS/2 device) are filled by the Tools. With the `clint`, a core with CSRs gets `Interrupts` and `AccessFaults` (and `Sscofpmf` with `Zihpm`) and the `interrupts` section. Two peripherals that share pins on the board are refused by the project generation.

## 6. What the `Platform` must hold

| Path | Use |
| :--- | :--- |
| `boards/` | Catalog of boards, families, calibration, video modes and the `defaults.yaml` of each board |
| `targets/fpga.yaml` | The shared defaults and the peripherals |
| `paths.yaml` | `repository: Platform` and the `soc` component, with what it requires |
| `config/data-sdram.yaml`, `config/onchip.yaml` | Base of the `config.yaml` of a project with programs, by kind of data memory |
| `runtime/_exit.c`, `runtime/jtag/stdio.c`, `runtime/pins/stdio.c` | The runtime, with one `stdio.c` per console |
| `src/boot/boot_core.S` | The loader the `boot_memory.S` includes |
| `.gitmodules` and submodules | The four modules, whose commits the project adopts, without their nested submodules |

The configuration base brings the toolchain, `isa`, `paths` (`sources` with the `_exit.c` only, `build_dir`, `c_dir` and `asm_dir`), `emulator` and the `quartus` keys that do not depend on the platform. The `config.yaml` of the project extends it and writes the rest.

## 7. Simulated project

`--target simulation` creates a project without a board, simulated with GHDL and cocotb and checked on Spike.

| Part | Simulated project |
| :--- | :--- |
| Folder | `src/simulation/<name>` |
| Memories | In the core, without caches, with the sizes of `targets/simulation.yaml` |
| Peripherals | Only the ones the simulation top models, each turned on by a generic in `sim.parameters` |
| Console | `jtag` |
| Map package | `modular_map_pkg`, the name the top uses |
| `paths.yaml` | Only the map component |
| `config.yaml` | Extends `config/simulation.yaml`, with `sim.targets` naming the map and `modular_sim_top` |

A program in `tests/c/<name>/src.c` runs with `compile --emit hex` followed by `sim`, and with `compile --emit mif` followed by `spike-run`. The `Platform` needs `targets/simulation.yaml`, `config/simulation.yaml`, the `modular_sim_top` component and the `testbench/` folder.

## 8. ASIC project

`--target asic` creates a project without a board for the target of [asic.md](asic.md).

| Part | ASIC project |
| :--- | :--- |
| Folder | `src/asic/<name>` |
| Defaults | `targets/asic-generic.yaml` of the `Platform` |
| Memories | In the core, without caches; the BOOT_MEMORY and the instruction memory in mask instruction memory, the data memory in SRAM |
| Console | `pins` |
| Peripherals | Only the ones inside the SoC; the `asic` section of the platform holds the number of switch and key pins and of digits |
| Clocks | `clocks.core` and `clocks.fetch`, of the same frequency and different phases, come in on pins |
| `paths.yaml` | The map component and `<name>_asic`, with the top |
| `config.yaml` | Extends `config/asic.yaml`, with `sim.variant` `asic` and the models of the macros in `sim.targets` |

A program in `tests/c/<name>/src.c` runs on the top with `compile --emit mif` followed by `sim`. The UART transmits at 115200 baud with the core at 50 MHz, because the divisor is fixed in hardware.

## 9. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_new_project_board.py` | Data of the `Platform` and the peripherals each board offers |
| `tests/test_new_project.py` | Choices, names, written files, registration in `paths.yaml`, `requires`, workspace download and the command |
| `tests/test_starter_program.py` | When the starter program is written and that it never overwrites an existing one |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

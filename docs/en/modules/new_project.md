# `new_project`

Creates a project for a board of the catalog without copying any platform. Inside the `dev_tools` image, one command downloads the common base `Platform` and the four modules, writes the platform from the choices and the board, registers it in the project, generates the files that follow from it and prints a short help with tips to change the project.

## 1. Usage

```bash
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/w/.home \
  -v "$PWD":/w -w /w ghcr.io/insper-riscv/dev_tools:latest \
  riscv-tools new-project --new "Meu Projeto" --board de0-cv \
  --peripherals clint,plic,ledr
```

The project is left in `./meu-projeto`, inside the mounted folder, with the workspace in `./meu-projeto/hardware`. It does not need `--config`.

## 2. Options

| Option | Effect |
| :--- | :--- |
| `--new` | Name of the project, required: letters (upper and lower case, with accents), digits, spaces, hyphens and underscores; empty, only spaces or any other character is refused |
| `--board` | Board of the catalog; an unknown board is refused with the list of known ones |
| `--target` | What the project is for, `fpga` (default); `simulation` and `asic` are refused |
| `--software`, `--no-software` | Writes or not what compiles C programs (default `--software`) |
| `--profile` | Profile of the core; without it the core gets `M`, `Zicclsm`, `Zicntr`, `Zihpm`, `Zifencei`, `Zimop` and `Zicond`. `Zifencei` joins any profile, since the instruction memory is on the bus |
| `--peripherals` | Peripherals, separated by commas, among the ones the board offers (section 5); the UART of the console is always listed |
| `--rom`, `--ram` | Size of the FLASH region and of the RAM, such as `64K` or `1M`; without it the default of the board applies (section 4) |
| `--icache`, `--dcache` | Size of the cache in bits, or `off` (default 32768) |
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

The workspace is a git repository without commits. The commit of each module is the one the `Platform` records for it, and the module addresses, read from the `Platform`, must be `https`.

The command does, in this order:

1. Checks the name and the sizes, before downloading anything.
2. Downloads the workspace, or uses the one of `--repo`.
3. Checks the board, the profile (among the ones `Core/profiles/matrix.yaml` expands) and the peripherals.
4. Writes the platform folder.
5. Renders the board top in memory and, from the entities and packages it uses, derives the `requires` of the `<name>_board` component. If the top cannot be rendered, the folder is removed.
6. Generates the memory map, checks it and writes the Quartus project.

The `requires` are computed at creation. An external peripheral added by hand later must also join that component.

## 4. Memories and clocks of the board

| Board | Emulated FLASH | RAM |
| :--- | :--- | :--- |
| SDRAM with a known clock phase and 128 RAM blocks or more | 124 KiB | the whole SDRAM |
| SDRAM with a known phase and fewer blocks | 28 KiB | the whole SDRAM |
| No usable SDRAM and 128 blocks or more | 124 KiB | 64 KiB emulated |
| No usable SDRAM and fewer blocks | 12 KiB | 8 KiB emulated |

The ROM of `--rom` must be a multiple of two 4 KiB sectors (the two banks) and the RAM of `--ram` a multiple of 4 KiB. The core and the instruction fetch run at 50 MHz, the core delayed by 8250 ps, and the SDRAM at 100 MHz.

## 5. Offered peripherals

| Names | When the board offers them |
| :--- | :--- |
| `uart`, `clint`, `plic` | Always |
| `ledr`, `sw`, `key`, `hex`, `gpio` | With the matching input or output role |
| `kbd`, `mouse`, `sd`, `ir`, `lcd`, `usb`, `i2c`, `i2c1`, `audio`, `eth`, `eth1`, `tv`, `adc`, `spi`, `accel`, `hdmi`, `hdmi_audio`, `serial`, `wifi`, `mipi` | With the role in `buses`; a second name needs the second copy of the pins |
| `video` | With a VGA output; the framebuffer is 320x200 with 8-bit indices |

With the `clint`, a core with CSRs gets `Interrupts` and `AccessFaults` (and `Sscofpmf` with `Zihpm`) and the `interrupts` section. Two peripherals that share pins on the board are refused by the project generation.

## 6. What the `Platform` must hold

| Path | Use |
| :--- | :--- |
| `boards/` | Catalog of boards, families, calibration and video modes |
| `paths.yaml` | `repository: Platform` and the `soc` component, with what it requires |
| `config/sdram.yaml`, `config/internal.yaml` | Base of the `config.yaml` of a project with programs, by kind of RAM |
| `src/boot/boot_core.S` | The loader the `boot_memory.S` includes |
| `.gitmodules` and submodules | The four modules, whose commits the project adopts |

The configuration base brings the toolchain, `isa`, `paths` (`sources`, `build_dir`, `c_dir` and `asm_dir`), `emulator` and the `quartus` keys that do not depend on the platform. The `config.yaml` of the project extends it and writes the rest.

## 7. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_new_project_board.py` | Memories and peripherals that follow from the board catalog |
| `tests/test_new_project.py` | Choices, names, written files, registration in `paths.yaml`, `requires`, workspace download and the command |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

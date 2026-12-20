# `board_generate`

Composes the generators into the Quartus project of a platform on a board (`riscv-tools board generate`).

## 1. Purpose

Calls each generator and joins the text, writing no content of its own. The output folder is a build folder and is not versioned.

## 2. Generated files

| File | Generator |
| :--- | :--- |
| `<platform>_<board>_top.vhd` | `top_generator` |
| `<platform>_<board>_pll.v` | `pll_generator` |
| `<platform>_<board>.sdc` | `sdc_generator` |
| `<platform>_<board>.qpf` and `.qsf` | `quartus_project`, with the pins of `pin_assignments` |
| `chip_<chip>_pkg.vhd` | `chip_package`, one per board chip |
| `generate_ip.sh` | `vendor_ip`, only with the MAX 10 ADC; the `.qsf` gains the `QIP_FILE` line of the core it generates |
| `init.mif` and `boot_memory_init.mif` | Copy of the file of the same name next to the `platform.yaml`, when it exists; the IPs of the instruction memory and of the BOOT_MEMORY read them from the project folder, and without the copy Quartus warns (127003) and the memory goes into the bitstream zeroed |

The `generate_ip.sh` calls the `ip/generate.sh` of `Peripherals` (Platform Designer of Quartus Prime Lite) and writes `max10_adc_core/synthesis/max10_adc_core.qip` in the project folder; it runs before compilation. The file exists only when the platform has an `adc` with `chip: max10` and the sources include `max10_adc_ip.vhd`.

The memory map (VHDL package, linker script, `.specs` and headers) is not generated here: the command calls the same code as `generate-memory-map` for the platform and writes the files at the paths of `generate`. The project lives in `<out>/<platform>-<board>/`. The compile command is `program` (see [quartus_program](quartus_program.md)).

The sources of the project come from the `top` of the platform. With a `storage: lut` memory the generation adds the `Memory/lut_ram` component and, with the first instruction memory in logic, also `Memory/lut_flash`. With several instruction memories, the `init.mif` and the `init_flash<n>.mif` of the project carry the part of each one ([`instruction_images`](instruction_images.md)).

When the platform asks for video (`io.video`), the generation resolves the mode through [board_video](board_video.md) and refuses an impossible request with the message of rule V20. The resolved plan is kept in `Generated.video`, and the V21 and V22 checks run together with the fit check.

A platform that asks the `MIPI20` for a pin the trace already uses (rule V35 of [board_check](board_check.md), such as `trst_n` with four trace bits) is refused before any file is written.

Generation has a single path: `board generate`, `program` and `run` (with the `quartus.generate` key of the configuration, before reconfiguring the board) write the project and the memory map through it, never through a second piece of code.

The values written to the `.qsf` and the `.qpf` go through [`quartus_values`](quartus_values.md), including the `qsf` lines of the family file, and the path of the generator is shell quoted in `generate_ip.sh`.

## 3. Usage

```bash
uv run riscv-tools --root <workspace> --board de0-cv board generate \
    --platform <platform>.yaml --out build \
    --target de0_cv_map --target soc --target Memory/flash_chip
```

| Option | Effect |
| :--- | :--- |
| `--board` (global or after `generate`) | Board; without it the `board` field or the single entry of `boards` counts |
| `--boards-dir`, `--chips-dir` | Defaults `<root>/Platform/boards` (or `<root>/boards`) and `<root>/Memory/chips` |
| `--target` | Component whose source closure goes in the `.qsf`; repeatable; without it the `top` field of the `platform.yaml` applies |
| `--seed` | Seed of the `.qsf`, default 5 |
| `--accept-inferred-pins` | Accept building with an `inferred` pin |
| `--no-boot-image` | Do not fail when `boot_memory_init.mif` is missing next to the `platform.yaml` (a project that is only measured, or whose image is written later); see below |
| `--check` | Write nothing; exit with status 1 when the project or a memory map file on disk differs from what would be generated |
| `--hand-qsf`, `--hand-sdc`, `--hand-pll`, `--ignore-source` | Print the [board_equivalence](board_equivalence.md) report against the hand-written files. The three `--hand-*` go together or none is given |

The source list starts from the checkout of the repository that holds the platform: the closest folder above the `platform.yaml` that has a `paths.yaml`. In a consumer project such as Tests the platform is in a submodule, and the repositories the components need are submodules of it, not of the consumer root. The memory map files are also written in that checkout.

Without `boot_memory_init.mif` next to the `platform.yaml` the command exits with status 2, because the BOOT_MEMORY IP would read nothing: Quartus only warns (127003) and the bitstream goes out with the boot memory zeroed, which makes the board stop at the first fetch. Build the image with the boot memory flow (`gen_boot_memory_mifs.py` in the platform repository) or, for a project that is only measured (the calibration does it) or that gets the image after the generation (`program`, `run`), say so with `--no-boot-image`. `program` and `run` call the generator through the code, not through the option, and write the image themselves.

Warnings (unmeasured `DRAM_CLK` phase, missing optional role, backend without an entity) go to `stderr`. Exits with status 2 when an input is invalid, and with status 1 when the equivalence report finds a loss.

The project gets a `capacity.json` (estimate of logic and RAM blocks, with the warnings) when the family has a calibration table; a profile above 100 % of a resource refuses the generation with status 2 (rules V11 and V12 of [board_check](board_check.md)).

## 4. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_board_generate.py` | Files of the six boards (the `altpll` ones with a test writer), `.qsf`, determinism and writing |
| `tests/test_board_generate_cli.py` | The command writes the folder, prints the report, exits with 2 on an invalid input and on a platform without `boot_memory_init.mif` (unless `--no-boot-image`) |
| `tests/test_generator_uniqueness.py` | Each kind of generated text has a single writer module |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

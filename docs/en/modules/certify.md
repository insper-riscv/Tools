# `certify`

Builds and runs the ACT4 (RISC-V Architectural Certification Tests) suite, the official `riscv-arch-test`, instead of a project's own hand-picked tests. The ACT4 ELFs check themselves, without golden JSON, and signal completion through the HTIF `tohost`. `certify` runs them under cocotb/GHDL and `certify-board` on the board.

## 1. Stages of `certify`

1. ACT4's own `make` (in `act.vendor_dir`) builds the ELFs of the project's target. The project only supplies the DUT configuration (target YAML, UDB YAML, macros header, linker script).
2. Each ELF is split by address into the images of the table below (`.hex`, one word per line) and runs on the `sim.toplevel` toplevel, with `sim.vhdl_sources` (or `sim.targets`) and `sim.ghdl_std`.

| Keys set | Platform | Images (names used in the generics) | Test module of the project |
| :--- | :--- | :--- | :--- |
| `act.data_base` and `act.boot_memory_bytes` | Code below the data memory | `{boot_hex_path}`, `{hex_path}`, `{data_hex_path}` | `tools.riscv_build.act.sim.test_act` |
| `act.sdram_base` | Everything in the SDRAM | `{boot_hex_path}`, `{sdram_hex_path}`, `{hex_path}` (same as the boot one) | `tools.riscv_build.act.sim.test_act_sdram` |
| `act.flash_base` and `act.sdram_base` | Code in the instruction memory, data in the SDRAM | `{boot_hex_path}`, `{hex_path}`, `{sdram_hex_path}` | `tools.riscv_build.act.sim.test_act_sdram` |

The test module names are fixed, and the project supplies them. The generics come from `sim.parameters` with `act.sim_parameters` on top, and accept only the image names of the row in use.

`certify` applies to the toplevel the same `sim:` as [`sim`](sim_runner.md): environment variables in the source paths, `sim.ghdl_flags`, `sim.libraries`, `sim.run_files`, `sim.env` and the removal of the switched off generics that the top does not declare. In `sim.run_files` and `sim.env`, `{boot_memory_hex_path}` is the boot image and the names of the `.mif` images are empty, because ACT4 writes only `.hex`; an entry of `sim.run_files` that asks for an empty image is an error.

## 2. On the board (`certify-board`)

The board must already be programmed with the SDRAM platform, with the core parked. For each ELF the host zeroes the SDRAM region, loads the ELF through the debug port, restarts the core through `fromhost` and waits for `tohost`. With `act.flash_base` the code goes to the instruction memory storage and the data to the SDRAM. Without it, the instruction memory receives once a jump to `act.sdram_base`, written after the first ELF is in the SDRAM; a loader that releases the core by itself replaces the `fromhost` of that first ELF.

| Option | Effect |
| :--- | :--- |
| `--only A,B` | Runs only the named ELFs |
| `--extensions LIST` | Replaces `act.extensions` (also valid in `certify`) |
| `--build-only` | Builds the ELFs and stops, with no board |
| `--skip-build` | Uses the ELFs of an earlier build |

## 3. Configuration

| Key | Meaning |
| :--- | :--- |
| `act.vendor_dir` | Vendored ACT4 framework (default `vendor/riscv-arch-test`). |
| `act.target_config` | The `test_config.yaml` of the project's ACT4 target. Required. |
| `act.extensions` | Extensions forwarded to `make ... EXTENSIONS=` (default `"I,M"`). |
| `act.jobs` | Parallelism of `make` (default `0`, ACT4's auto-detect). |
| `act.sim_parameters` | Merged over `sim.parameters`, for example for larger memories (`instr_addr_width`). Empty by default. |
| `act.data_base`, `act.boot_memory_bytes` | First address of the data memory and size of the boot memory. Required without `act.sdram_base`. |
| `act.sdram_base` | First address of the SDRAM, 4 KiB aligned. Required by `certify-board` and with `act.flash_base`. |
| `act.flash_base` | First address of the instruction memory, when the code sits in it. |
| `act.sdram_region_bytes` | Board: SDRAM bytes zeroed before each ELF (default `0x100000`); an ELF that ends after them, or with `tohost` outside them, is reported as FAIL without running. |
| `act.board_timeout_s` | Board: seconds to wait per ELF (default `30`). |
| `act.board_display` | Board: shows `AC` and the ELF number on the display and keeps the first red LED lit after a failure (default `false`). |
| `act.flash_words` | Board: words of the instruction memory storage, required with `act.flash_base`; an ELF with larger code is reported as FAIL without running, and the suite goes on. |
| `act.flash_bank`, `act.flash_entry` | Board: for a boot memory that only runs a valid bank (`instr_banks.banks`), the bank name and the address the code is linked at. |
| `act.data_tests` | ELFs that rewrite their own code and come from a variant of the target, with the body of the test in the data memory (empty by default). |
| `act.data_target_config` | The `test_config.yaml` of the variant. Required with `act.data_tests`. |
| `act.data_extensions` | Extensions of the variant; empty means `act.extensions`. |

`certify-board` also uses `memory.data_base`, `memory.fromhost_addr` and the `quartus` keys of the writing and of the data memory.

## 4. Prerequisites

- The RISC-V GCC toolchain on `PATH`, provided by the `ci-elf` image of [insper-riscv/Infra](https://github.com/insper-riscv/Infra), or installed as in its `manual/GCC_SETUP.md`.
- GHDL on `PATH` (cocotb is already a dependency of the package).
- ACT4's Ruby, Bundler and UDB toolchain and the checkout `act.vendor_dir` points at.
- For `certify-board`, Quartus and the board.

## 5. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_certify_images.py` | The images and the jump of the boot memory |
| `tests/test_certify_suite_elfs.py` | The choice between the target ELFs and the variant ones |
| `tests/test_certify_sim_settings.py` | The `sim:` that `certify` passes to the simulation |
| `tests/test_certify_board.py` | The jump in the instruction memory, the bank image, the display and the write method |
| `tests/test_certify_board_order.py` | The order between the SDRAM load, the jump and `fromhost` |
| `tests/test_certify_board_region.py` | The SDRAM image and the refusal of an ELF that does not fit the region |
| `tests/test_certify_board_root.py` | `--root` reaches the instruction memory writer |
| `tests/test_certify_elf_checks.py` | The refusal of a file that is not a little-endian ELF32 and of an undefined symbol |

No test runs ACT4 itself.

## 6. Usage

```bash
uv run riscv-tools --config /path/to/project/config.yaml certify
uv run riscv-tools --config /path/to/project/config.yaml certify-board --build-only
uv run riscv-tools --config /path/to/project/config.yaml certify-board --skip-build
```

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

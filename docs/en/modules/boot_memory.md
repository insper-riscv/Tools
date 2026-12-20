# `boot_memory`

Builds the fixed, shared bootloader (a project's own `boot_memory.S`/`boot_memory.ld`) into a flat binary and converts it to `.hex` (`program` uses the binary for the `.mif`). Built once per invocation, not once per test: BOOT_MEMORY has no test source, no `crt0` pairing, and isn't part of any test's own manifest. `sim` builds it (whenever `paths.boot_memory` is set, with the `.mif` too when `sim.image: mif`) and so does `program` (with a `.mif` and `quartus.boot_memory_mif_target`, converting it to `.mif` to embed it in the bitstream). `run` and the JTAG write of the instruction memory do not rebuild it.

## 1. Configuration

Uses the same `toolchain.gcc`/`toolchain.objcopy` settings as [`compiler`](compiler.md), plus a project's own `paths.boot_memory`/`paths.boot_memory_linker_script` (project-specific, no default).

## 2. Prerequisites

- The RISC-V GCC toolchain (`riscv32-unknown-elf-gcc`, `-objcopy`, `-nm`) on `PATH`, provided by the `ci-elf` image of [insper-riscv/Infra](https://github.com/insper-riscv/Infra), or installed as in its `manual/GCC_SETUP.md`.

## 3. Tests

The `tests/test_cli_filters.py` checks that `sim` rejects an invalid filter before building the boot memory, and the `tests/test_boot_size.py` measures its size, in eight tests, with the same compiler arguments (the `e` base becomes `rv32e`, the linker script is required and `check-boot-size` exits with 1 when it goes over the limit). The build itself runs in the real-hardware and simulation suites of a consuming project (`riscv-tools program`, `riscv-tools sim`), and its `sim` workflow runs it on every push.

## 4. Usage

Not its own CLI subcommand: it runs once inside `sim` and `program` (see [`sim_runner`](sim_runner.md) and [`quartus_program`](quartus_program.md)).

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

# `spike_exec`

Prepares and launches Spike runs. It is the shared step behind [`golden_generator`](golden_generator.md) and [`spike_run`](spike_run.md): neither builds a Spike command line or touches an ELF on its own.

## 1. What it does

| Step | Behaviour |
| :--- | :--- |
| Preflight | Finds `emulator.spike_bin` on `PATH` (or as a path) and probes it once per process. A Spike that places its debug module at address 0 aborts with `devices at [0, 1000) and [0, 10000) overlap` whenever the target's instruction memory starts at address 0, so it is rejected with a pointer to the `manual/SPIKE_SETUP.md` of Infra. |
| ELF preparation | Copies the ELF to a temporary directory and, with `objcopy --add-symbol`, defines what Spike needs: `fromhost` right after `tohost` when the link script doesn't define it (without both, Spike warns and never exits on completion), a `tohost` alias when `emulator.tohost_symbol` names it differently, and any extra symbols a caller asks for (such as `begin_signature`). The original ELF is never modified. |
| Command line | `--isa`, one `-m` region per real memory, `--disable-dtb` and `--pc`. Spike's own default memory sits at `0x80000000` and its reset vector goes through a boot memory at `0x1000`, both of which collide with a target whose memory starts near address 0. |

## 2. Configuration

| Key | Meaning |
| :--- | :--- |
| `emulator.spike_bin` | Name or path of the `spike` binary (default `spike`). |
| `emulator.tohost_symbol` | Symbol the program writes on completion (default `tohost`). |
| `toolchain.nm`, `toolchain.objcopy` | Resolve symbol addresses and add symbols to the ELF copy. |

## 3. Prerequisites

- `spike` on `PATH`, provided by the `ci-elf` image of [insper-riscv/Infra](https://github.com/insper-riscv/Infra), or installed as in its `manual/SPIKE_SETUP.md` (the build keeps Spike's debug module away from address 0).
- The RISC-V GCC toolchain (`riscv32-unknown-elf-nm` and `-objcopy`) on `PATH`, provided by the `ci-elf` image of Infra, or installed as in its `manual/GCC_SETUP.md`.

## 4. Tests

| Behavior checked |
| :--- |
| A missing Spike raises an error that points at `SPIKE_SETUP.md`. |
| A Spike whose debug module overlaps an instruction memory at address 0 is rejected. |
| A Spike without the overlap is accepted. |
| The command line carries every memory region, the entry point and the extra arguments. |
| `fromhost` and the requested symbols are added to a temporary copy, and the original is untouched. |
| A project's own `tohost` name gets a `tohost` alias. |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

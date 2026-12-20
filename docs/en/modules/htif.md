# `htif`

Reads the HTIF `tohost`, the 64-bit word a test writes its result to on completion, and writes `fromhost` to tell the parked core to restart from its entry point. Also generates `rv32_test.h`, the C header a test `#include`s to finish, from a project's own `config.yaml` (so a consuming project never hand-writes and maintains a copy that could drift out of sync with its actual `memory.tohost_addr`).

## 1. The `tohost` convention

The low word of `tohost` is `0` while the test runs. A test that passed writes `1`. A test that failed writes `(code << 1) | 1`, with a nonzero `code`, the number of the `RV32_FAIL(code)` call that failed. The host sees the end by bit 0 set. `fromhost` is the one of `memory.fromhost_addr`, or sits 8 bytes above `tohost` without that key, and a restart is any nonzero value written to it. A code above `0x7FFFFFFF` is reported as `0x7FFFFFFF`.

## 2. Word offsets: relative vs. absolute

A byte address can be converted to a word offset two different, non-interchangeable ways whenever `data_base != 0`:

| Mode | Formula | Used by |
| :--- | :--- | :--- |
| Relative (default) | `(addr - data_base) // 4` | [`mem_edit`](mem_edit.md)'s JTAG primitives, since the In-System Memory Content Editor addresses the data memory through its own 0-based internal word index, not the CPU's byte address. |
| Absolute | `addr // 4` | Anything reasoning about the CPU's own byte-addressed view of memory. |

## 3. Configuration

| Key | Meaning |
| :--- | :--- |
| `quartus.data_mem_name` | Name (the IP's `INSTANCE_NAME`, e.g. `DATA`) of the data memory instance; it wins over `quartus.data_mem_instance`. |
| `quartus.data_mem_instance` | Instance index for the data memory debug tap (default `1`). |
| `quartus.poll_interval_seconds` | How often to re-read `tohost` while waiting for a result (default `0.5`). |
| `memory.data_base` | Base byte address of the data memory. No default; project-specific. |
| `memory.tohost_addr` | Byte address of `tohost` (8 bytes). No default; project-specific. |
| `memory.fromhost_addr` | Byte address of `fromhost` (8 bytes). Without the key, `memory.tohost_addr + 8`. |

## 4. Prerequisites

- Quartus Prime Lite on `PATH` (`quartus_stp`, `quartus_sh`, `quartus_pgm`, `jtagconfig`), installed as in Infra's `QUARTUS_INSTALL.md`, and a board with a USB-Blaster attached over JTAG, with the In-System Memory Content Editor instances the project's design exposes.

## 5. Tests

The `tests/test_header.py` covers the header the module generates, in five tests: the addresses (`fromhost` sits 8 bytes above `tohost`), the encoding of a failure as `(code << 1) | 1` and the model macros, the standard `noreturn` attribute, the writing of the file and the compilation of the header. The `tests/test_sdram_debug.py` checks the read of `tohost`, the pulse of `fromhost` and the clearing of `tohost` when the data memory is the SDRAM, and the `tests/test_flash_loader.py` uses the module through a simulator. The read and the restart through the board run only in the real-hardware suite: a self-hosted runner set up as in Infra's `RUNNER_SETUP.md` runs the suite of a consuming project (`riscv-tools run`).

## 6. Usage

```bash
uv run riscv-tools --config /path/to/project/config.yaml htif read
uv run riscv-tools --config /path/to/project/config.yaml htif restart
uv run riscv-tools --config /path/to/project/config.yaml generate-header
```

`read`/`restart` are mostly for manual debugging; [`orchestrator`](orchestrator.md) calls the same functions directly as part of its own per-test loop.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

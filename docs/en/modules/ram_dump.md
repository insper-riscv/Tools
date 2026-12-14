# `ram_dump`

Saves the content of the data memory to a `.mif` over JTAG: the whole instance of a data memory inside the FPGA or, for a data memory in the SDRAM, only the words asked for. Used for `RV32_TEST_KIND: memory` tests, where the PASS/FAIL result alone isn't enough to prove a test did the right thing (it wrote the right values to memory, not just that it reached its own pass signal): see [`mem_validator`](mem_validator.md), which compares the resulting dump against a golden JSON.

## 1. Region in the SDRAM

With `--region INSTR` or `--region DATA` the command reads a range of a region that sits in the SDRAM, in its window of the chip ([`sdram_windows`](sdram_windows.md)), instead of the data memory instance of the FPGA.

| Option | Effect |
| :--- | :--- |
| `--range ADDRESS:LENGTH` | Byte address of the SoC and length in bytes of the range, for example `0x41FFF000:0x1000` |
| `--full` | Reads the whole region, in bursts when the bitstream has them ([`sdram_debug`](sdram_debug.md), section 3) |
| `--platform` | `platform.yaml` (relative to `--root`) that gives the windows, in place of `memory.sdram_windows` |

An output file with the extension `.bin` receives the bytes, and any other extension receives a `.mif` with one line per word, numbered from the start of the region. The read is valid with the core running, because the data cache is write-through and the SDRAM holds the latest value.

Without `--region`, a data memory in the SDRAM requires `--words N`, the number of words starting at `--start-word` (0 by default). With `--region`, exactly one of `--range` and `--full` is given.

## 2. Configuration

| Key | Meaning |
| :--- | :--- |
| `quartus.data_mem_name` | Name (the IP's `INSTANCE_NAME`, e.g. `DATA`) of the data memory instance; it wins over `quartus.data_mem_instance`. |
| `quartus.data_mem_instance` | Instance index Quartus' In-System Memory Content Editor assigns to the data memory debug tap. `1` is the common case. |

## 3. Prerequisites

- Quartus Prime Lite on `PATH` (`quartus_stp`, `quartus_sh`, `quartus_pgm`, `jtagconfig`), installed as in Infra's `QUARTUS_INSTALL.md`, and a board with a USB-Blaster attached over JTAG, with the data memory instance the project's design exposes.

## 4. Tests

`tests/test_flash_load.py` covers reading a region and the `.bin` and `.mif` output against a model of the board. A self-hosted runner set up as in Infra's `RUNNER_SETUP.md` runs the real-hardware suite of a consuming project (`riscv-tools run`), which is the only place this module is exercised.

## 5. Usage

```bash
uv run riscv-tools --config /path/to/project/config.yaml dump-data <output.mif>
uv run riscv-tools --config /path/to/project/config.yaml dump-data <output.mif> --start-word 0 --words 64
uv run riscv-tools --config /path/to/project/config.yaml dump-data <output.bin> --region DATA --full
```

Also called internally by [`orchestrator`](orchestrator.md) after each `memory`-kind test, before handing the dump to [`mem_validator`](mem_validator.md).

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

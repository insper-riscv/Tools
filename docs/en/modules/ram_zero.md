# `ram_zero`

Clears every word of the RAM over JTAG, without reprogramming the board. The path depends on the [RAM target](ram_target.md).

| Target | How it is zeroed |
| :--- | :--- |
| Memory instance of the FPGA | writes a full-depth all-zero `.mif` via [`mem_edit.write_full`](mem_edit.md) |
| SDRAM | the board itself fills the range with zeros via [`sdram_debug.fill`](sdram_debug.md) |
| Several memories (`memory.ram_segments`) | zeroes each one by its own path; a memory in logic is not reached and prints a warning |

## 1. Configuration

| Key | Meaning |
| :--- | :--- |
| `quartus.ram_mem_name` | Name (the IP's `INSTANCE_NAME`, e.g. `RAM`) of the RAM instance; it wins over `quartus.ram_mem_instance`. |
| `quartus.ram_mem_instance` | Instance index Quartus' In-System Memory Content Editor assigns to the RAM debug tap. `1` is the common case (RAM instantiated right after ROM). |
| `memory.ram_words` | RAM depth in words, project-specific. |
| `quartus.ram_backend` | `ismce` (default) or `sdram_debug`, the RAM target. |

## 2. Prerequisites

- Quartus Prime Lite on `PATH` (`quartus_stp`, `quartus_sh`, `quartus_pgm`, `jtagconfig`), installed as in Infra's `QUARTUS_INSTALL.md`, and a board with a USB-Blaster attached over JTAG, with the RAM instance the project's design exposes.

## 3. Tests

Three tests call `zero_ram`: the `tests/test_sdram_debug.py` checks that the SDRAM is filled with zeros by a single call, the `tests/test_flash_load.py` checks that the word of the target with a window goes back to zero, and the `tests/test_sram_memories.py` checks that every memory of a RAM in pieces is zeroed. The run on a real board happens in the hardware suite: a self-hosted runner set up as in Infra's `RUNNER_SETUP.md` runs the suite of a consuming project (`riscv-tools run`).

## 4. Usage

```bash
uv run riscv-tools --config /path/to/project/config.yaml zero-ram
```

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

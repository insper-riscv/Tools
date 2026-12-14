# `rom_writer`

Loads a new instruction memory image into an already-programmed board over JTAG, without a full recompile/reprogram. Pairs with the `fromhost` write of [`htif`](htif.md) to make the core jump back to its entry point and run the newly written image (see a consuming project's own `crt0.S`).

A project with more than one physical copy of the same instruction memory content (see [`quartus_program`](quartus_program.md)'s `instr_mif_target`/`instr_mem_instances`) writes to every listed instance in one call, keeping all copies in sync.

With `quartus.instr_write_method` set to `sdram_debug`, the instruction memory is a window of the SDRAM and [`flash_load`](flash_load.md) writes it through the debug port, with the core held and checked by the CRC-32 of the board; the core restarts by itself and the caller does not write `fromhost`. The window comes from `memory.sdram_windows`.

With several instruction memories only the first one is written, and a program that goes past it is refused (see [`instruction_images`](instruction_images.md)).

With `quartus.instr_write_method` set to `jtag_loader`, the image goes into the single instruction memory copy through [`flash_loader`](flash_loader.md), with the core halted, and the loader itself restarts the core from the BOOT_MEMORY. With that method the caller does not write `fromhost`.

With `memory.sram_code`, the words of the instructions in the SRAM go through the debug port of the chip, with the core held and checked by the CRC-32 of the board. With the SRAM as the first memory that is all, and the core restarts by itself; with it after the first, the rest of the program goes by the method of the platform.

## 1. Configuration

| Key | Meaning |
| :--- | :--- |
| `quartus.instr_write_method` | `mem_edit` (default) writes each listed instance through the In-System Memory Content Editor; `jtag_loader` uses the JTAG loader of the instruction memory; [`nor_program`](nor_program.md) writes the NOR chip; `sdram_debug` writes the instruction memory window in the SDRAM. |
| `quartus.instr_mem_names` | Names (the IP's `INSTANCE_NAME`, e.g. `[INST, INST_MEM]`) of the instruction memory instances; the host turns them into the board's indices once per session. It wins over `quartus.instr_mem_instances`. |
| `quartus.instr_mem_instances` | Instance index/indices Quartus' In-System Memory Content Editor assigns to the instruction memory debug tap(s), in declaration order in the project. `[0]` is the common case (a single instruction memory instantiated first). |
| `memory.instr_words` | Instruction memory depth in words, project-specific. Used to validate/format a program's `.mif` before writing it. |

## 2. Prerequisites

- Quartus Prime Lite on `PATH` (`quartus_stp`, `quartus_sh`, `quartus_pgm`, `jtagconfig`), installed as in Infra's `QUARTUS_INSTALL.md`, and a board with a USB-Blaster attached over JTAG, with the instruction memory instances the project's design exposes.

## 3. Tests

`tests/test_flash_loader.py` covers the choice of the method against a stand-in for the script. A self-hosted runner set up as in Infra's `RUNNER_SETUP.md` runs the real-hardware suite of a consuming project (`riscv-tools run`), which exercises the module on the board.

## 4. Usage

```bash
uv run riscv-tools --config /path/to/project/config.yaml write-instr <path-to.mif>
```

Also called internally by [`orchestrator`](orchestrator.md)'s per-test JTAG-reload loop, the fast path used instead of a full recompile between tests.

An empty `quartus.instr_mem_instances` list is valid: the single-copy instruction memory is not an editor instance (only the data memory is). Then only the `jtag_loader` method writes the instruction memory, and `mem_edit` fails with an error saying so.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

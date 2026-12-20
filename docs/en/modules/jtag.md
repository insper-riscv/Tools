# `jtag`

Identifies the live JTAG connection and runs this package's bundled `.tcl` scripts against it. The shared plumbing every other JTAG-touching module ([`mem_edit`](mem_edit.md), [`rom_writer`](rom_writer.md), [`ram_zero`](ram_zero.md), [`ram_dump`](ram_dump.md), [`htif`](htif.md), [`quartus_program`](quartus_program.md)) builds on.

## 1. Identifying a connection: `JtagLink`

The fields of a JTAG connection behave differently over time:

| Field | What it is | Stability |
| :--- | :--- | :--- |
| `hardware_name` | The `"USB-Blaster [<bus>-<port>]"` cable name | Drifts across reboots/hub renumbering, so it's always live-detected via `detect_jtag_hardware()`, never read from config; it takes the cable whose chain lists the IDCODE of `jtag_device` (with a single cable, that one, even if it does not list the IDCODE; with several and none listing it, it is an error). The identification of the board, with the USB port as the tie-break, is in [`board`](board.md). |
| `device_name` | The target chip's JTAG identity string | Stable across reboots; comes from a project's own config (`quartus.jtag_device`). |
| `sdram_instance` | The index of the Virtual JTAG instance of the SDRAM debug port | Fixed in the top of the platform (`sld_instance_index`); comes from the config (`quartus.sdram_debug_instance`) and reaches the `sdram_dbg.tcl` script through the environment variable `RV32_SDRAM_DEBUG_INSTANCE`. |

## 2. Reading `jtagconfig`

`read_cables()` runs `jtagconfig` once and returns every cable, each with its name, the devices of the chain (position, IDCODE and name) and the error that `jtagconfig` printed in place of the chain. `parse_jtagconfig()` does the same reading over a text, and the tests use it with fixtures. `same_idcode()` compares two IDCODEs without the 4 version bits. No other module or repository reads `jtagconfig`; the [`board`](board.md) module and the Tests runner start from this reading.

## 3. Chain health

`jtag_chain_healthy()` runs `jtagconfig` and returns `False` if its output contains "chain broken" (case-insensitive) or if `jtagconfig` is not found; `True` otherwise, including when no cable is listed. Meant to be polled in a loop, e.g. while waiting for someone to physically power-cycle a wedged board (see [`orchestrator`](orchestrator.md)).

## 4. Configuration

| Key | Meaning |
| :--- | :--- |
| `quartus.jtag_device` | The FPGA's own JTAG IDCODE string. A project without it selects the board through the [`board`](board.md) module. |
| `quartus.board` | Board identifier or `auto`, a key of the `config.yaml`. |
| `quartus.boards` | List of boards that `auto` may take. |
| `quartus.sdram_debug_instance` | The index of the Virtual JTAG instance of the SDRAM debug port. The default is 0; a platform that also has the instruction memory loader gives the debug port another index. |
| `quartus.sdram_debug_protocol` | Protocol of the SDRAM debug port, `capabilities` (default) or `memory-v0.6` (see [`sdram_debug`](sdram_debug.md)). |
| `quartus.display_digits` | Digits of the display register, 6 by default (see [`display`](display.md)). |

## 5. Prerequisites

- Quartus Prime Lite on `PATH` (`quartus_stp`, `quartus_sh`, `quartus_pgm`, `jtagconfig`), installed as in Infra's `QUARTUS_INSTALL.md`, and a board with a USB-Blaster attached over JTAG.

The scripts that take a file open it by its absolute path, so a name starting with `|` is a file and not a command.

## 6. Tests

The reading of `jtagconfig` and the cable choice are tested with fixtures in `tests/test_jtag_link.py` and `tests/test_board_*.py`. Access to the cable itself has no automated test here; a self-hosted runner set up as in Infra's `RUNNER_SETUP.md` runs the real-hardware suite of a consuming project (`riscv-tools run`), which is the only place this module is exercised.

## 7. Usage

Not its own CLI subcommand: every other JTAG-touching module takes a `JtagLink` as an argument rather than constructing one itself, and calls `jtag.run`/`jtag.run_tcl` to actually invoke a `.tcl` script against it.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

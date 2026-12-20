# `bin_to_image`

Converts an already-compiled flat `.bin` into hardware/simulation-loadable formats.

## 1. What it produces

| Format | Function | Used by |
| :--- | :--- | :--- |
| `.mif` (Intel/Altera Memory Initialization File) | `bin_to_mif` | Real hardware: baked into a Quartus project as an instruction or data memory instance's `init_file`, or JTAG-written by [`rom_writer`](rom_writer.md). |
| `.hex` (plain text, one 32-bit word per line; the default `sim.hex_format: words`) | `bin_to_hex` | Simulation: loaded by [`sim_runner`](sim_runner.md)'s VHDL testbench. |

The `.mif` is padded with zero words to a fixed word depth (project-specific memory size), so a program shorter than the target memory still produces a full-depth image. The `.hex` has the size of the program.

## 2. Configuration

None: takes the binary path, output path and, for the `.mif`, the word depth as direct arguments from its caller; no `config.yaml` section of its own.

## 3. Tests

No dedicated test. It is exercised through `compile`:

| Test | What it verifies |
| :--- | :--- |
| `tests/test_cli_compile.py::test_cmd_compile_mif_builds_every_kind` | The `.mif` of every test is written from the compiled binary. |
| `tests/test_cli_compile.py::test_cmd_compile_hex_builds_every_kind` | The `.hex` of every test is written from the compiled binary. |

## 4. Usage

Not its own CLI subcommand: called internally by `compile --emit mif` and `compile --emit hex` (see the top-level [README](../../../README.en.md#2-how-to-use-it)) right after [`compiler`](compiler.md) produces the `.bin`.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

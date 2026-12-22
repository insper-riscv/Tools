# `mem_edit`

Generic In-System Memory Content Editor primitives, shared by [`rom_writer`](rom_writer.md), [`ram_zero`](ram_zero.md), [`ram_dump`](ram_dump.md), and [`htif`](htif.md). Pure mechanism, no policy: each of those modules decides which instance, address, or content to use; this module only knows how to read/write a memory instance over JTAG.

## 1. Functions

| Function | Does |
| :--- | :--- |
| `write_full` | Overwrite a memory instance's entire depth from a `.mif`. |
| `write_full_multi` | Same, but writes the same `.mif` to several instances in one call (a design with more than one physical copy of the same content, kept in sync). |
| `write_word` | Overwrite a single word at a given offset. |
| `read_words` | Read back a range of words, in address order, also when the editor returns them glued in one string of bits. |
| `dump` | Save an instance's entire content to a `.mif`. |
| `instances` | List the instances of the programmed board (index, depth, width and name), asking the board once per cable and keeping the list. |
| `invalidate` | Forget the kept lists; it runs whenever the board is programmed again, because the indices may change. |
| `rom_instances` | Return the instruction memory indices: it converts `quartus.instr_mem_names` or, without names, uses `quartus.instr_mem_instances`. |
| `ram_instance` | Return the data memory index: it converts `quartus.data_mem_name` or, without a name, uses `quartus.data_mem_instance`. |

## 2. Resolution by name

The index of an instance changes when the design gains or loses a memory with `ENABLE_RUNTIME_MOD`, while the IP's `INSTANCE_NAME` stays; so `config.yaml` names the memories and the host finds the indices on the board.

| Situation | Result |
| :--- | :--- |
| Name and index in the same `config.yaml` | The name wins. |
| Indices only | They work as before, without asking the board. |
| Name missing on the board | Error that lists the names and indices found. |
| Data memory name that fits more than one instance | Error, because the data memory cannot be told apart. |

The editor keeps only the first four characters of an `INSTANCE_NAME`: `INSTR` is listed as `INST`. A name listed with four characters fits every wanted name that starts with it, so `INSTR` and `INSTR_MEM` point to the instances listed as `INST`, and the instruction memory writes the same image to all of them. For the data memory, the name must differ from the others within the first four characters.

## 3. Configuration

It takes a JTAG connection (see [`jtag`](jtag.md)), an instance index, and paths/addresses as direct arguments; `rom_instances` and `ram_instance` read the keys `quartus.instr_mem_names`, `quartus.data_mem_name`, `quartus.instr_mem_instances` and `quartus.data_mem_instance`. Callers decide which instance index and depth apply to their own use case.

## 4. Prerequisites

- Quartus Prime Lite on `PATH` (`quartus_stp`, `quartus_sh`, `quartus_pgm`, `jtagconfig`), installed as in Infra's `QUARTUS_INSTALL.md`, and a board with a USB-Blaster attached over JTAG, with the In-System Memory Content Editor instances the project's design exposes.

## 5. Tests

The decoding of the words read has an automated test. The board access has none: a self-hosted runner set up as in Infra's `RUNNER_SETUP.md` runs the real-hardware suite of a consuming project (`riscv-tools run`), which is the only place that access is exercised.

## 6. Usage

Not its own CLI subcommand: it's the mechanism [`rom_writer`](rom_writer.md), [`ram_zero`](ram_zero.md), [`ram_dump`](ram_dump.md), and [`htif`](htif.md) each call to actually talk to a memory instance over JTAG.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

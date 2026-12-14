# `ram_target`

Where a project's data memory lives, and how the host reaches it over JTAG. `htif`, `ram_dump` and `ram_zero` take a data memory target and call this module, so they work with either kind of target.

| Target | The data memory is | Reached through |
| :--- | :--- | :--- |
| an `int` | a memory instance inside the FPGA | [`mem_edit`](mem_edit.md), by the instance index |
| `SdramDebugRam` | the SDRAM | [`sdram_debug`](sdram_debug.md) |

`SdramDebugRam` carries `chip_words`, the word of the chip where the data memory starts (the `offset` of the window of that memory over 4, read from `memory.sdram_windows`), and adds it to every word offset, so it also works in a chip split with the instruction memory.

`target_from_config(cfg, link)` picks one from `quartus.data_backend` (`ismce`, the default, with `quartus.data_mem_name` or, without a name, `quartus.data_mem_instance`, or `sdram_debug`).

With `memory.data_segments` (several data memories, or the data in the SRAM) the target is the list of the memories, and each word goes to the one that holds it: the SDRAM and the SRAM through the debug port, each at its instance index, and the emulated one through the instance of the memory editor, by name. Reads, writes, zeroing, sparse dumps and `load-data` cross the borders.

A data memory kept in logic (`memory.data_storage` set to `lut`, which comes from `storage: lut` in the platform) has no target: the function refuses it with `ValueError`, and with it `htif`, `ram_load`, `ram_dump`, `ram_zero` and the tests on the board.

A data memory of 64 MB cannot be dumped whole over JTAG, and a golden only checks a few words. For the SDRAM, `ram_dump` saves a sparse `.mif` with just the words the golden names (`mem_validator.golden_word_offsets`), which `mem_validator` reads like any other dump. `riscv-tools dump-data --start-word N --words M` does the same by hand.

## 1. Tests

`tests/test_sdram_debug.py` and `tests/test_flash_load.py` (`SdramDebugRam` with the window of the data memory) and `tests/test_sram_memories.py` (the memories by parts).

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

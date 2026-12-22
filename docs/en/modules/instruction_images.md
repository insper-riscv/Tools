# `instruction_images`

🌐 [Português](../../pt-br/modules/instruction_images.md) · [English](instruction_images.md)

Splits the program image among several instruction memories.

## 1. Purpose

With several instruction memories (section 2.6 of [`memory_choice`](memory_choice.md)), the program is linked over the whole set and its `.mif` has word 0 at address 0 of the map. This module gives each block of the FPGA its file and bounds the writes at run time.

## 2. Images of the project

`board generate` reads the `init.mif` beside the `platform.yaml` and writes the files below into the project folder. Without the `init.mif`, they come out as zeros.

| File | Memory | Content |
| :--- | :--- | :--- |
| `init.mif` | The first, when emulated | From address 0 of the map to its end, at the depth of the storage |
| `init_flash<position>.mif` | Each emulated memory after the first | Only its range, from word 0 |

The NOR FLASH and the SDRAM have no file in the bitstream.

A full compile that bakes a program in (`program` and `project flash`) splits its `.mif` again into the same files, from `memory.instr_emulated` of the derived configuration.

## 3. Writes at run time

`write-instr` and `run` only write the first memory. A `.mif` with only zeros past it is cut into a `<name>.first.mif` copy and written by the method of the platform. A program with any word past the first memory is refused before the board is touched.

| Memory after the first | How it gets its content |
| :--- | :--- |
| Emulated | Rebuild the project with the `init.mif` of the program |
| NOR FLASH | Program the chip beforehand |
| SDRAM | `load-instr` with `--address` inside its range |

## 4. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_instruction_memories.py::test_the_images_are_split_by_memory` | Each emulated memory gets its part of the image. |
| `tests/test_instruction_memories.py::test_only_the_first_memory_is_written_at_run_time` | Writes at run time stop at the first memory. |
| `tests/test_instruction_memories.py::test_a_full_compile_splits_the_program_again` | A full compile splits the program again. |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

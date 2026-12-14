# `nor_program`

Writes bank A of the NOR chip of a board with no JTAG loader for the instruction memory. The NOR only changes through the commands a program of the core issues to the controller, so the host leaves that programmer in the SDRAM and makes it run.

## 1. Flow

1. `compile --emit mif` builds the programmer (`paths.nor_programmer`, together with `paths.sources`) into `<build_dir>/nor_programmer/`, for `rv32im_zifencei`/`ilp32`.
2. To write, the host sends through the SDRAM debug port the programmer, the bank image (header and payload, taken from the `.mif` starting at `memory.instr_base`) and the job.
3. It writes into the data memory the entry of the BOOT_MEMORY, clears `tohost` and restarts the core through `fromhost`.
4. The programmer erases and writes the bank and writes its verdict to `tohost` (`1` is success).

| Position, from `memory.data_base` | Content |
| :--- | :--- |
| 1 MiB | Programmer |
| 2 MiB, up to the stdout buffer | Its data and stack |
| 16 MiB minus 32 bytes | Job: magic, destination, length |
| 16 MiB | Bank image |
| Last 8 bytes of the data memory | Magic and entry address for the BOOT_MEMORY |

The write fails if the BOOT_MEMORY does not consume the magic within 10 s (stuck core: reprogram the bitstream) or if the programmer does not finish within 600 s.

## 2. Configuration

| Key | Meaning |
| :--- | :--- |
| `quartus.instr_write_method` | `nor_program` selects this module in `write-instr` and `run` |
| `paths.nor_programmer` | C source of the programmer |
| `toolchain.specs`, `paths.include_dir`, `paths.sources` | Used to build it |
| `memory.data_base`, `data_words`, `tohost_addr`, `instr_base` | The map of the write |
| `flash_image.bank` | Absent or `A`; another bank is refused |

`write-instr` and `run` look for the programmer under `paths.build_dir` inside the project root (`--root`).

## 3. Prerequisites

- The RISC-V GCC toolchain and Quartus on `PATH`, and a board with the SDRAM debug port.

## 4. Tests

`tests/test_nor_program.py` covers the map of the write, the slicing of the image and the wait for the magic, with no board.

## 5. Usage

```bash
uv run riscv-tools --config /path/to/project/config.yaml compile --emit mif
uv run riscv-tools --config /path/to/project/config.yaml write-instr build/real/<test>.mif
```

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

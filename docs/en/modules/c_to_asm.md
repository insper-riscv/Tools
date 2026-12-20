# `c_to_asm`

Compiles a single C source straight to human-readable RISC-V assembly (`gcc -S`), for inspecting or debugging codegen. A `.S` source is already assembly and is copied through unchanged rather than reprocessed.

## 1. Configuration

Shares the same toolchain/ISA settings as [`compiler`](compiler.md) (`toolchain.gcc`, `isa.base`, `isa.canonical_order`), since it's the same compiler and the same `RV32_EXT` header convention, only a different output format.

## 2. Prerequisites

- The RISC-V GCC toolchain (`riscv32-unknown-elf-gcc`, `-objcopy`, `-nm`) on `PATH`, provided by the `ci-elf` image of [insper-riscv/Infra](https://github.com/insper-riscv/Infra), or installed as in its `manual/GCC_SETUP.md`.

## 3. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_c_to_asm.py::test_an_assembly_source_is_copied_without_the_compiler` | A `.S` is copied without calling GCC. |
| `tests/test_c_to_asm.py::test_a_c_source_is_compiled_for_the_march_of_its_header` | The `RV32_EXT` header sets the `-march` of a `.c`. |

The tests replace GCC; the output of the compiler is not checked in this repository.

## 4. Usage

```bash
uv run riscv-tools --config /path/to/project/config.yaml compile --emit asm
```

Writes only one `.s` file per discovered test, in `<build_dir>/asm/`, for reading rather than running. It writes no `.mif`, `.hex` or manifest. The compile of a `.c` uses `-ffreestanding -nostdlib` and `paths.include_dir`, without `toolchain.specs` or `toolchain.libc`. A C++ test (`.cc` or `.cpp`) does not go through this module: the [`compiler`](compiler.md) compiles it with `g++` and the same flags as the test, with the headers of the libc and of `libstdc++`.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

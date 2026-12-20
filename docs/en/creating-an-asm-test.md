# Creating a RISC-V test in assembly

🌐 [Português](../pt-br/creating-an-asm-test.md) · [English](creating-an-asm-test.md)

Useful when you need to pin down an exact instruction sequence or addressing mode that a compiler is free to avoid: e.g. proving whether `x0` as a load/store base register with a large immediate behaves correctly, which GCC may or may not choose to emit for an equivalent C expression.

## 1. Where it goes

A folder under `paths.asm_dir` (typically `asm/`), named for what the test does, containing a `src.S`:

```text
asm/
└── section6-loadstore/
    └── src.S
```

Same convention as C tests (see [creating-a-c-test.md](creating-a-c-test.md#1-where-it-goes)): just `asm_dir`/`src.S` instead of `c_dir`/`src.c`.

## 2. Header comments

Identical convention to C tests (`RV32_EXT`, `RV32_TEST_KIND`, `RV32_TIMEOUT_S`), written as `//` comments (GNU `as` accepts C++-style line comments, not just `#`/`;`). See [creating-a-c-test.md](creating-a-c-test.md#2-header-comments) for the full reference.

## 3. Entry point

The startup code (the consuming project's `crt0.S`, or the toolchain's `crt0-hosted` with `toolchain.specs`) calls a symbol named `main` after `.data`/`.bss` setup, so your `.S` file must define exactly that:

```asm
    .section .text
    .globl main
main:
    ...
```

## 4. Signaling PASS/FAIL

`rv32_test.h`'s `RV32_PASS()`/`RV32_FAIL()` are `static inline` C functions, so a separate `.S` file can't `call` them: there's no linkable symbol. Use the `RVMODEL_HALT_PASS` and `RVMODEL_HALT_FAIL(code)` macros of the project's `rv32_platform.h` (the names of the riscv-arch-test model), which write `tohost` (`1` for PASS, `(code << 1) | 1` for FAIL) and jump to `rv32_wait_restart`. They use `t0` and `t1`.

```asm
    RVMODEL_HALT_PASS          // or RVMODEL_HALT_FAIL(3)
```

Without the macros, the same steps by hand are:

```asm
    li   t0, RV32_TOHOST       // the project's memory.tohost_addr
    li   t1, 1                 // (code << 1) | 1 for FAIL
    sw   t1, 0(t0)
    sw   x0, 4(t0)

    // Jump back into crt0.S's restart loop: NOT an infinite spin.
    // This is what lets the orchestrator JTAG-reload the next test
    // onto the same, already-programmed bitstream (see
    // rv32_wait_restart in crt0.S) instead of needing a full
    // recompile+reprogram after every single test.
    j rv32_wait_restart
```

Ending in your own `1: j 1b` spin loop instead of `j rv32_wait_restart` will make the whole suite hang on the *next* test: the core never returns to the state the orchestrator expects to JTAG-reload it from.

## 5. Full example

See [asm/section6-loadstore/src.S in insper-riscv/Tests](https://github.com/insper-riscv/Tests/blob/main/asm/section6-loadstore/src.S) for a complete worked example (loads a base register, does a LUI+SW+LW round trip, then signals PASS as above).

## 6. Building, inspecting, running

Same CLI as C tests:

```bash
uv run riscv-tools --config <project>/config.yaml compile --emit mif   # every test, real
uv run riscv-tools --config <project>/config.yaml compile --emit hex   # every test, sim
uv run riscv-tools --config <project>/config.yaml run                  # real hardware suite
uv run riscv-tools --config <project>/config.yaml sim                  # sim suite (cocotb/GHDL)
```

`compile --emit asm` is a no-op passthrough for `.S` files: they're already assembly, there's nothing to compile down to.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../LICENSE).

# Creating a RISC-V test in C

🌐 [Português](../pt-br/creating-a-c-test.md) · [English](creating-a-c-test.md)

## 1. Where it goes

Create a folder under the consuming project's `paths.c_dir` (typically `c/`), named for what the test does, containing a `src.c`:

```text
c/
└── example-add/
    └── src.c
```

`riscv-tools compile` picks up every `<c_dir>/<name>/src.c` folder automatically (or `src.cc`/`src.cpp`, with `toolchain.cxx`): the folder name becomes the test's name in the manifest. A folder with a `.off` file is skipped, and its content is printed as the reason.

## 2. Header comments

Three optional `//` comments at the top of `src.c` configure how [`compiler`](modules/compiler.md) builds and runs the test:

| Header | Meaning |
| :--- | :--- |
| `RV32_EXT: M` | Extensions added to the implicit base (`rv32i`, or `rv32e` for an RV32E profile), comma-separated, in any order (`M,A` and `A,M` become `rv32ima`). `Z*` and `S*` ones are appended with `_`, the `Z*` first (`M,Zicsr` becomes `rv32im_zicsr`). |
| `RV32_TEST_KIND: unit` | Default if omitted. Checked via `tohost` (PASS or FAIL) only. Builds for both real hardware and sim. See [`unit` vs `memory` tests](#4-unit-vs-memory-tests) below. |
| `RV32_TEST_KIND: memory` | A `unit` test, expanded: also gets a `results` global checked against golden.json after `tohost` reads PASS. See [`unit` vs `memory` tests](#4-unit-vs-memory-tests) below. |
| `RV32_TIMEOUT_S: 5` | In `run` and `spike-run`: how long to wait for this test's `tohost` (in `run`, before recovery). Defaults to `quartus.default_timeout_seconds` in `run` and `emulator.timeout_s` in `spike-run`. Keep simple unit tests low; give slower/memory tests more. |

```c
// RV32_EXT: M
// RV32_TEST_KIND: memory
// RV32_TIMEOUT_S: 5
```

## 3. Writing the test

```c
// c/example-mem/src.c
#include <stdint.h>

#include "rv32_test.h"

int main(void) {
    volatile uint32_t *buf = (volatile uint32_t *)0x1000;
    buf[0] = 0x11111111;

    if (buf[0] == 0x11111111) {
        RV32_PASS();
    } else {
        RV32_FAIL();
    }
}
```

`RV32_PASS()` writes `1` to `tohost`. `RV32_FAIL()` reports failure code 1 and `RV32_FAIL(n)` reports code `n` (a code of 0 is reported as 1), written as `(n << 1) | 1`; `run` prints it as `FAIL (code n)`, so each failed check can use its own code.

`rv32_test.h` is generated from your `config.yaml`'s `memory.tohost_addr`, so don't hand-write it; generate (or regenerate, after changing that address) with:

```bash
uv run riscv-tools --config <project>/config.yaml generate-header
```

Writes to `<paths.include_dir>/rv32_test.h` by default (`--out` to override). `rv32_wait_restart` itself comes from your project's boot code (the `crt0.S`, or the address the `toolchain.specs` file fixes): this package only owns the `tohost` side.

Avoid `(volatile unsigned int *)0x0`: GCC treats a literal null pointer as undefined behavior and may optimize the whole access away regardless of `volatile`. An address below `0x1000` also fails the compilation (`-Werror=array-bounds`), so pick an address from `0x1000` on.

## 4. `unit` vs `memory` tests

`memory` is `unit`, expanded, not a separate, unrelated kind: take any working `unit` test, add a `results` global it writes its answer into, change the header comment to `memory`, and it's now a `memory` test. Nothing about its `RV32_PASS()`/`RV32_FAIL()` logic changes.

- `unit` (the default): passing means `tohost` reads PASS. Good enough when the test can fully judge itself with an `if`. Builds for both `compile --emit mif` (real) and `--emit hex` (sim).
- `memory`: `tohost` PASS, **and then** a `results` global is checked against golden.json, on both real hardware (a JTAG dump of the data memory) and sim (the same check, done live off the write bus of the data memory instead, since sim has no way to dump a memory array directly; see a project's own `sim/test_c_program.py`). A test signaling FAIL, or timing out, never reaches that second check at all, the same as a `unit` test failing the same way. This is what catches a test that reached `RV32_PASS()` with a wrong computed value (e.g. a sum that came out off by one): `tohost` alone can't tell "ran to completion" apart from "ran to completion and got the wrong answer."

  Unlike an asm memory test (see [creating-an-asm-test.md](creating-an-asm-test.md)), a C memory test carries **no checked-in golden.json**, so declare a `results` global instead:

  ```c
  // RV32_TEST_KIND: memory
  #include <stdint.h>

  #include "rv32_test.h"

  volatile uint32_t results[3];

  int main(void) {
      results[0] = ...;
      results[1] = ...;
      results[2] = ...;
      RV32_PASS();
  }
  ```

  At compile time (both `--emit mif` and `--emit hex`), the golden is generated automatically: it resolves `results`' address/size from the compiled ELF's symbol table (`nm -S`, same mechanism as `generate-golden --symbol`), runs the ELF under Spike (see [golden_generator](modules/golden_generator.md)), and writes a fresh `<name>.golden.json` under `<build_dir>/real/` or `<build_dir>/sim/`, never a file you write or commit. Correctness is validated as "this project's CPU produces the same memory contents Spike does for the same program," not against a value someone worked out by hand once that can silently go stale after an edit. Requires Spike on `PATH` (see [generating-a-golden.md](generating-a-golden.md) for the mechanics if you want to run Spike by hand instead, e.g. to debug a mismatch).

  `results` can hold whatever the test wants checked (plain values, a small struct, an array); the only requirement is that it's a real, sized global (`volatile`, so the compiler can't optimize the writes away), not a raw pointer to a hardcoded address.

  Both `compile --emit mif` (real) and `--emit hex` (sim) build and fully verify a `memory` test now: the golden compare against Spike runs the same way for both, so a wrong computed value is caught on the fast per-push GHDL suite, not just once run for real.

## 5. Building, inspecting, running

```bash
uv run riscv-tools --config <project>/config.yaml compile --emit mif   # real/FPGA, every test
uv run riscv-tools --config <project>/config.yaml compile --emit hex   # sim, every test
uv run riscv-tools --config <project>/config.yaml compile --emit asm   # inspect codegen (gcc -S)
uv run riscv-tools --config <project>/config.yaml run                  # real hardware suite
uv run riscv-tools --config <project>/config.yaml sim                  # sim suite (cocotb/GHDL)
```

See [creating-an-asm-test.md](creating-an-asm-test.md) for writing a test directly in RISC-V assembly instead: e.g. to pin down an exact addressing mode a compiler might not choose on its own.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../LICENSE).

# `runtime_map`

🌐 [Português](../../pt-br/modules/runtime_map.md) · [English](runtime_map.md)

Generates, from the platform map, the C++ support and the FreeRTOS files that a program needs.

## 1. C++ on the platform

A C++ program needs two things more than a C one in `rv-fpga.specs`.

1. `cxx: true` in the `specs` section (or in a `bank_specs` entry) generates the file with `*startfile: crt0-hosted%O%s crtbegin%O%s` and `*endfile: crtend%O%s`. `picolibc.specs` leaves both objects out, so nothing would register the unwind frames and a `throw` would fail. Since `*startfile` is redefined, the `--crt0=` option of `picolibc.specs` no longer applies, which is why the file already picks `crt0-hosted`. The file also makes `picolibcpp.ld` the default linker script, through a `*self_spec` that only acts when the command has no `-T`. Without `cxx` the file is the C one, byte for byte.
2. `syscalls: {path: ...}` writes the C file with `getentropy`, `read`, `open` and `close`, which `libstdc++` asks for and picolibc does not give. The file goes into the project's `paths.sources`, next to `_exit.c` and `stdio.c`.

```yaml
generate:
  specs: {path: runtime/rv-fpga.specs, instr: INSTR, data: DATA, data_limit: stdout, cxx: true}
  syscalls: {path: runtime/syscalls.c}
```

The project's `toolchain.cxx` turns on the compiler side (see [`compiler`](compiler.md)). `libatomic` is out of scope: an 8-byte `std::atomic`, and any on a variant without the A extension, ends up undefined.

## 2. FreeRTOS on the platform

The key `generate.freertos` (`memory_map/freertos.py`) writes the three files a FreeRTOS program needs from the map, so no size is typed by hand.

```yaml
generate:
  freertos:
    ld: runtime/freertos.ld
    crt0: runtime/freertos_crt0.S
    atomics: runtime/freertos_atomics.c
    instr: INSTR
    data: DATA
    data_limit: stdout
    stack_size: 8K
    heap_size: 64K
    tls: true
```

| Key | Meaning |
| :--- | :--- |
| `ld` | Path of the linker script. The instruction memory holds `.text`, `.rodata` and the load image of `.data`; the data memory holds `.data`, `.tdata`, `.tbss`, `.bss`, the heap and, at its top, the stack. It defines the symbols of the picolibc and `__stack_top` and `__stack_bottom`. It also defines the `__bothinit_array_*` symbols that run the constructors and keeps `.eh_frame` and `.gcc_except_table`, which the C++ exceptions need. |
| `crt0` | Path of the start-up code: it sets `sp`, `gp`, `tp`, `.data` and `.bss`, keeps the hart in `__boot_hart` and installs no `mtvec`, because the FreeRTOS port does it when the scheduler starts. |
| `atomics` | Path of the C file with the `__atomic_*` calls of a core without the A extension; each one switches the interrupts off around the access. The types are the ones of the built-in declarations of GCC, so the file builds with `-Werror`. |
| `instr`, `data` | The regions of the program, as in `generate.specs`. Both are needed when `ld` is named. |
| `data_limit` | The reserved range where the data memory ends, as in `generate.specs`. |
| `stack_size`, `heap_size` | Sizes, as a number or an expression such as `8K`. Without `stack_size` the stack is a sixteenth of the data memory; without `heap_size` the heap is what lies between the end of the `.bss` and the stack. A size must be positive and the stack cannot be the whole data memory. |
| `tls` | `false` leaves the thread pointer alone. |

Each path is optional and only the files named are written. A key outside this table is refused, and a platform without the section writes nothing. `--check` compares the files like the others.

The boundary with the boot memory is that `BOOT_MEMORY` (`boot_core.S`) jumps to the program with `a0` holding the hart and sets none of `sp`, `gp`, `tp`, `.data` or `.bss`; the `crt0` generated here does all of them. The `_exit` of the project, which writes to `tohost`, is the one `exit` ends in.

## 3. Tests

| Test | What it verifies |
| :--- | :--- |
| `tests/test_cxx_generate.py` | `cxx: true` replaces `*startfile`, adds `*endfile` and `*self_spec`; without it the file does not change; `syscalls` writes the four functions and is valid only with `cxx`. |
| `tests/test_freertos_generate.py` | The three files come out of the map and only the ones named are written; the data memory follows `data_limit`; the stack is a sixteenth of the data memory unless `stack_size` says otherwise and the heap lies below it; the symbols of the runtime; the `crt0` sets what the boot memory does not; `tls: false`; the atomic calls switch the interrupts off; an unknown key, a missing region, a size that is not positive, a stack as large as the data memory and a `tls` that is not a boolean are refused; `--check`. |
| `tests/test_freertos_runtime.py` | A program linked with the generated files runs with and without the A extension, a core without A does not link without the `atomics` file, the stack ends at the top of the data memory and the heap lies between the `.bss` and the stack, bounded by `heap_size`. |
| `tests/test_freertos_cxx.py` | A C++ program linked with the `freertos.ld` runs its global constructor and catches the exception it throws. |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

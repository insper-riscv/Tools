# `debug_session`

Debugs a C, C++ or Rust program at the source level. `riscv-tools debug` starts the target, OpenOCD and GDB with the `-march` and the memory map of the platform, with semihosting on, which lets the program use the console and the files of the computer.

## 1. Targets

| `--target` | What happens |
| :--- | :--- |
| `spike` (default) | Starts Spike halted, with the memories of the platform, and links OpenOCD to it over `remote_bitbang`. |
| `remote-bitbang` | Links OpenOCD to a JTAG server that already listens, such as the one of the simulation ([`jtag_bitbang`](jtag_bitbang.md)). |
| `--adapter file.cfg` | The OpenOCD script of a board replaces `remote_bitbang`. |

The debug module of Spike takes the addresses `0x0` to `0xFFF`. A memory wholly inside that range, such as the 4 KiB `BOOT_MEMORY`, is left out, because the program starts at the entry of its ELF. A memory that only partly falls in it is refused, and so is a platform with no memory above it.

The debug ROM of Spike only works with the debug module at `0x0`. The command takes `spike-debug` when it is on the `PATH`, and `spike` otherwise. A Spike built with the module elsewhere does not halt the hart, and OpenOCD reports `Unable to halt`.

The CLINT of the platform comes from a device tree written for each session, which needs `dtc`. With the tree Spike puts a boot ROM at `0x1000`. On a platform with memory there, such as the board ones, Spike starts without a CLINT, timer interrupts never arrive and the command warns. Debug such a program on the simulated JTAG (`--target remote-bitbang`).

## 2. Usage

```bash
riscv-tools debug build/program.elf --platform platform.yaml
riscv-tools debug build/program.elf --platform platform.yaml --rust
riscv-tools debug build/program.elf --platform platform.yaml -ex "break main" -ex continue -ex backtrace
riscv-tools debug build/program.elf --platform platform.yaml --target remote-bitbang --jtag-port 9824
```

| Option | Meaning |
| :--- | :--- |
| `--march` | Replaces the `-march` of the platform. |
| `--rust` | Uses `rust-gdb`. |
| `--gdb` | The GDB to run, in place of `riscv32-unknown-elf-gdb` or of the `rust-gdb` of `--rust`. |
| `--spike` | The Spike with the debug module at `0x0`; `spike-debug` by default when installed, and `spike` otherwise. |
| `--adapter` | OpenOCD script of a board, in place of `remote_bitbang`. |
| `--jtag-port` | Port of the `remote_bitbang` server (default 9824). |
| `--gdb-port` | Port where OpenOCD waits for GDB (default 3333). |
| `--irlen` | Bits of the JTAG instruction register (default 5). |
| `-ex` | A GDB command, repeatable. With it GDB runs in batch and ends. |
| `--gdb-script` | One more GDB script, such as the `gdbinit` of the libraries of [`build-libs`](libs_build.md). |
| `--no-load` | Does not write the program into the target. |
| `--serve` | Starts the servers and waits, for the GDB of an editor. |
| `--files-only` | Only writes `openocd.cfg` and `gdbinit`. |
| `--out` | Folder that keeps the scripts and the logs. |

Relative paths of the program, `--platform`, `--adapter`, `--gdb-script` and `--out` start from the project root (`--root`, or the current folder).

`riscv-tools debug` ends with the status of GDB and, when that is 0, with the status the program left through semihosting. A `main` that returns 3 makes the command end with 3. The status comes from the OpenOCD log, and a program that never exits does not change the one of GDB. With `--serve` the editor drives the session, and the status of the program is not propagated.

## 3. Semihosting

Compile with `-g` and link the semihosting layer of the language.

| Language | How to link it |
| :--- | :--- |
| C | `--oslib=semihost`, for instance in `toolchain.cflags`. |
| C++ | `--oslib=semihost` in `toolchain.cxx_options` as well. |
| Rust | `riscv-tools debug-semihosting --out src` copies the `semihosting.rs` module; declare `mod semihosting;` in the crate. |

The Rust module has a single `unsafe` block, the one of the instruction. A crate with `#![forbid(unsafe_code)]` puts it in a crate of its own.

The relative paths the program opens start from the project root (`--root`, or the current folder), or from the one of `--semihosting-dir`.

> [!WARNING]
> Semihosting lets the debugged program read and write files of this computer, and the chosen folder is not a barrier: an absolute path leaves it. Only debug programs you trust, preferably inside a container. `--no-semihosting` turns it off.

Without a debugger attached, the `ebreak` of the call raises an exception. A program that runs on its own is linked without this layer.

## 4. Ports and processes

OpenOCD only listens on the loopback, with no telnet and no Tcl server. Spike opens the `remote_bitbang` port on every interface, so do not run it on a network you do not trust. The ports go from 1 to 65535, and without `--adapter` the JTAG and GDB ones differ. The command refuses to start when the GDB port is taken, or the JTAG one when it is the command that starts Spike, and at the end it stops only the processes it started.

## 5. Requirements

- `openocd` and `riscv32-unknown-elf-gdb` on the `PATH`, and `rust-gdb` for Rust.
- A Spike with the debug module at `0x0`, for the `spike` target.
- `dtc` on the `PATH`, for the CLINT of the platform on Spike.

## 6. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_debug_session.py` | The map, the scripts, the Spike command, the ports and the `debug` command. |
| `tests/test_debug_exit_status.py` | The status of the program read from the OpenOCD log. |
| `tests/test_debug_clint.py` | The tree with the CLINT of the platform, the boot ROM against the memory and a timer interrupt on Spike. |
| `tests/test_debug_flow.py` | A real session in C and C++: stop, step, stack, console and reading a file. Runs where there are `openocd` and `spike-debug`. |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

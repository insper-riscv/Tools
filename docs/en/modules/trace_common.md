# `trace_common`

Configures the processor trace, collects what the hardware recorded and rebuilds the execution down to the source line. E-Trace and N-Trace use the same parts of this module; the packets of each protocol are read by its own decoder.

## 1. Platform parameters

The trace the hardware has is described in `core.parameters` of `platform.yaml`. A value out of range, or a combination that the rules of the table forbid, is refused. The accepted values and the defaults are the ones of the [extension](extensions.md) table, with the names in upper case.

| Constant | Values | Default |
| :--- | :--- | :--- |
| `DBG_TRACE` | `true`, `false` | `false` |
| `DBG_TRACE_FORMAT` | `ETRACE`, `NTRACE` | `ETRACE` |
| `DBG_TRACE_DATA` | `true`, `false` | `false` |
| `DBG_TRACE_NTRACE_MODE` | `BTM`, `HTM`, `BOTH` | `BOTH` |
| `DBG_TRACE_SINK` | `RAM`, `PIB`, `ATB` (`SMEM` is refused) | `RAM` |
| `DBG_TRACE_RAM_KB` | 0 or a power of 2 up to 1024 | 4 |
| `DBG_TRACE_PIB_WIDTH` | 0, 1, 2, 4, 8, 16, with 0 for the serial mode | 0 |
| `DBG_TRACE_CONNECTOR` | `NONE`, `MIPI20`, `MICTOR38` | `NONE` |
| `DBG_TRACE_RETURN_MODE` | `NONE`, `COUNTER`, `PARTIAL`, `FULL` | `NONE` |
| `DBG_TRACE_RETURN_STACK` | 0 to 7 | 0 |
| `DBG_TRACE_BPRED_BITS` | 0 to 7 | 0 |
| `DBG_TRACE_JTC_BITS` | 0 to 7 | 0 |
| `DBG_TRACE_TIME_BITS` | 0, 16, 32, 48 | 0 |
| `DBG_TRACE_CONTEXT_BITS` | 0, 32 (só na `ETRACE`) | 0 |

## 2. Configure and collect

The commands talk to the encoder, the funnel and the sink through the registers of the *Trace Control Interface* 1.0, by way of a running OpenOCD (Tcl server, port 6666). `--te-base` and `--sink-base` are the base addresses of the encoder and of the sink, never negative, and `--port` goes from 1 to 65535. With a funnel between them, `configure` takes `--funnel-base` and turns it on, since a funnel that is off drops the trace. `stop` takes the same `--funnel-base` to drain the funnel.

```bash
uv run riscv-tools trace configure --te-base 0x4000 --sink-base 0x5000 --platform platform.yaml
uv run riscv-tools trace start --te-base 0x4000 --sink-base 0x5000
uv run riscv-tools trace stop --te-base 0x4000 --sink-base 0x5000  # with a funnel, --funnel-base
uv run riscv-tools trace collect --te-base 0x4000 --sink-base 0x5000 --output trace.bin
```

| Command | Effect |
| :--- | :--- |
| `configure` | Wakes the components and writes the protocol and the modes of the platform, with a `RAM`, `PIB` or `ATB` sink. In the `PIB`, the mode comes from `DBG_TRACE_PIB_WIDTH` and the divider is left alone. `collect` only reads the RAM. `--option` enables optimizations (`sequential-jump`, `repeated-history`, `all-jumps` and `extend-address`, with `true` or `false`) and picks `mode=btm` or `mode=htm` in N-Trace. |
| `start` | Enables the sink, the encoder and the instruction trace. With `--stop-on-wrap`, the trace stops when the RAM is full. |
| `stop` | Disables the trace and waits for what is in flight. With `--funnel-base`, drains the funnel before disabling the sink and leaves it on for a new `start`. |
| `collect` | Writes the content of the RAM, oldest byte first, and warns when the beginning was lost. |

The four commands find the Tcl server of OpenOCD through `--host` (default `localhost`) and `--port` (default 6666).

## 3. Decode

```bash
uv run riscv-tools trace decode --platform platform.yaml --elf program.elf --input trace.bin
```

| Option | Effect |
| :--- | :--- |
| `--protocol` | Replaces the protocol of the platform. |
| `--format json` | One JSON object per line; instructions have `pc` and `insn`, which [trace_compare](trace_compare.md) reads, plus `file`, `line` and `function`. |
| `--addr2line` | The `addr2line` of the toolchain; the default is `riscv32-unknown-elf-addr2line`. |
| `--option KEY=VALUE` | Option of the protocol decoder; repeatable. |

The architecture of the program comes from the `.riscv.attributes` section, and the `Zcmt` jump table may be in the code or in the read-only data of the ELF.

The program is built with `-g`. Without debug information the file comes out as `??`. Exit status `2` means a bad file, parameter or target.

## 4. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_trace_common.py` | The classification of instructions, the ELF, the parameters, the configuration and collection registers, the Tcl server and the output. |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

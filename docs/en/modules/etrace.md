# `etrace`

Decodes the *Efficient Trace for RISC-V* (E-Trace) 2.1, instruction and data. The command is the `trace decode` of [trace_common](trace_common.md), which also configures and collects the trace; this document describes what belongs to E-Trace.

## 1. What is decoded

| Part | Content |
| :--- | :--- |
| Envelope | *Unformatted Trace & Diagnostic Data Packet Encapsulation* 1.0, with `srcID`, timestamp, `type` field, null packets and synchronization sequence. |
| Instructions | Formats 0 to 3: full or differential address, branch map, trap, context, support, predictor count and jump target cache index. |
| Optional modes | Implicit exception, sequentially inferable jumps, implicit return with `irets`, branch predictor and jump target cache. |
| Data | Loads, stores, multiple accesses (`Zcmp`), atomics, *compare-and-swap* failure, CSRs and loads split into request and response. |

The `irdepth` of version 2.0, which the implicit return extension replaces, is refused. Each access of an instruction with several of them comes in its own packet, with the same body as a load or store. A trace that does not match the program ends the command with the number of the packet.

The `cm.jt` and `cm.jalt` jumps are inferable: the RHTI treats them as direct jumps, with a static table read from the ELF.

A packet with `irreport` stops at the predicted return number `irets`. With the return stack empty, the stop is provisional: a following address packet makes the path go on to the return that was not predicted, which comes back to the same address, as in a recursion deeper than the stack. A trap right after that return cannot be told apart from the packets, and the path stops at the predicted return.

## 2. Parameters

Sizes and modes come, in this order, from `platform.yaml`, from the support packet recorded in the trace and from the options. The support packet does not give the sizes below, so they come from the platform or the default, unless an option says otherwise. It also gives the data trace modes (`mmacas_ext`, `noaddr`, `nodata`, `full_daddress` and `full_data`).

| Option | Default |
| :--- | :--- |
| `address-width` | width of the ELF |
| `address-lsb` | 1 with the `Zca` extension in `core.extensions` or without `--platform`; 2 without it |
| `privilege-width` | 2 |
| `ecause-width` | 5 |
| `context-width` | `DBG_TRACE_CONTEXT_BITS` of the platform (0) |

Each option is given as `--option KEY=VALUE`.

| Option | When to use it |
| :--- | :--- |
| `trap-vector=<mtvec>` | Implicit exception enabled. |
| `jvt=<address>` | The program uses `cm.jt` or `cm.jalt` and the ELF has no `__jvt_base$` symbol. |
| `source-bits`, `source` | Several encoders in one stream; `source` picks one. |
| `time-bytes` | The envelope has a timestamp; without the option, a packet with a timestamp is refused. |
| `type-bits` | Width of the `type` field; 1 with `DBG_TRACE_DATA`. |
| `wrapped=true` | The RAM wrapped; reading starts at the first synchronization. |
| `no-address`, `no-data` | The data trace was configured without addresses or without values. |
| `data-format-width`, `lrid-width` | Width of the `format` of data packets (2) and of the split load identifier (0). |
| `legacy-data=true` | Data header of version 2.0. |
| `full-daddress=true`, `full-data=true` | Data addresses or values always full. |
| `reference-support=true` | Support packet of the reference model of the specification. |

```bash
uv run riscv-tools trace decode --platform platform.yaml --elf program.elf --input trace.bin --option trap-vector=0x80000101
```

## 3. Validation

| Independent reference | What it checks |
| :--- | :--- |
| Python encoder of the `riscv-trace-spec` repository, over the execution of a program on Spike | Instructions in the basic mode, with differential and full addresses, traps and interrupts; loads and stores of the data trace. |
| Vectors of `riscv-etrace`, in Rust | Flow, traps, sequential jumps and implicit return. |

The branch predictor, the jump target cache, the implicit exception and the packets of CSRs, atomics and split loads are checked only against the text of the specification.

## 4. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_etrace.py` | The `riscv-etrace` vectors, the packets, the envelope, the predictor, the stack, the cache and the data trace. |
| `tests/test_etrace_reference.py` | The path and the accesses decoded from streams recorded by the reference encoder. |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

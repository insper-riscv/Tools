# `ntrace`

Decodes the RISC-V Nexus trace (N-Trace 1.0). Configuring, collecting, reading the ELF and taking each address to its source line belong to [trace_common](trace_common.md); `riscv-tools trace decode` uses this module when `DBG_TRACE_FORMAT` is `NTRACE`.

## 1. Messages and terms

Each trace byte carries 6 message bits (`MDO`) and 2 bits that mark the end of a field or of the message (`MSEO`). Each message is identified by its `TCODE`.

| Term | Meaning |
| :--- | :--- |
| `I-CNT` | Halfwords executed since the previous message |
| `HIST` | One bit per conditional branch, 1 for taken |
| `SRC` | Number of the hart that generated the message |
| `BTM` | Mode with one message per taken branch |
| `HTM` | Mode with the branches in the history |

| `TCODE` | Message | Effect on decoding |
| :--- | :--- | :--- |
| 2 | `Ownership` | Reports the privilege and the context |
| 3 and 11 | `DirectBranch` and the synchronizing version | Follows the taken branch |
| 4 and 12 | `IndirectBranch` and the synchronizing version | Goes to the reported address, by jump or trap |
| 8 | `Error` | Marks the lost stretch and waits for the next synchronization |
| 9 | `ProgTraceSync` | Gives the full address |
| 27 | `ResourceFull` | Adds the full `I-CNT` or consumes the full history, with or without repetition |
| 28 and 29 | `IndirectBranchHist` and the synchronizing version | Applies the history and goes to the reported address |
| 30 | `RepeatBranch` | Repeats the previous branch message |
| 33 | `ProgTraceCorrelation` | Walks the final stretch and ends |

The `SRC` field and the timestamp are accepted on every message. The address is the full one on synchronization and the `XOR` difference on the others. Reserved and vendor messages do not change the path.

## 2. Optimizations

The decoder has to know what the encoder left out.

| Optimization | How it is reported |
| :--- | :--- |
| Implicit return, with a counter or a stack of $2^n$ levels, up to 32 | `DBG_TRACE_RETURN_MODE` and `DBG_TRACE_RETURN_STACK` ($n$) of the platform |
| Sequentially inferable jump | `--option sequential-jump=true` |
| All jumps | `--option all-jumps=true` |
| Upper address bits | `--option extend-address=true` |
| Repeated history and `RepeatBranch` | No option, they come in the messages |

The options have the same name in `trace configure`, which turns them on in the hardware.

In a sequentially inferable jump, the target is the register loaded by the previous instruction, truncated to the address width of the program. `cm.popret` does not count, because its `ra` comes from the stack.

## 3. Decoder options

| Option | Values | Effect |
| :--- | :--- | :--- |
| `src-bits` | 0 to 12, default 0 | Width of the `SRC` field |
| `source` | number, default 0 | Hart to decode |
| `jvt` | address | Base of the `Zcmt` jump table; without the option the `__jvt_base$` symbol of the ELF applies |
| `wrapped` | `true` or `false` | Drops the message remainder at the start, when the RAM wrapped |

```bash
uv run riscv-tools trace decode --platform platform.yaml --elf program.elf --input trace.bin \
    --option sequential-jump=true --option src-bits=2 --option source=1
```

A trace that does not match the program stops the decoding and reports the message and the byte where it happened.

## 4. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_ntrace_messages.py` | The transport, the round trip of each message and the bytes of the specification example. |
| `tests/test_ntrace_flow.py` | The `I-CNT`, `HIST` and address examples of the specification, each optimization and the errors. |
| `tests/test_ntrace_protocol.py` | The options and three traces of the C reference encoder, compared address by address. |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

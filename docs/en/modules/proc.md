# `proc`

🌐 [Português](../../pt-br/modules/proc.md) · [English](proc.md)

Runs a program showing its output as it arrives and keeping the text for the caller.

## 1. Guarantees

1. Standard output and standard error are read together, without waiting for the end of a line, so one does not stall the other.
2. The program does not outlive the call: it is terminated on a timeout, on an error or on an interrupt, and killed if it stays.
3. A non-zero exit status raises `CalledProcessError` with the text of both outputs.

The program is started by [`process`](process.md), under the same rules. The calls to Quartus use this module.

## 2. Tests

`tests/test_proc.py` covers the capture, the timeout and the end of the program.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

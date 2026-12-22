# `log_setup`

🌐 [Português](../../pt-br/modules/log_setup.md) · [English](log_setup.md)

Chooses how many diagnostic records the command line shows.

## 1. Behaviour

1. What a command prints as its result stays on the standard output and does not go through `logging`.
2. The diagnostic records, such as the external program about to run, the configuration file read and the full error of a command that failed, go through `logging` to the error output, with the prefix `riscv-tools:`.
3. The level comes from the global options.

| Option | Level | What shows |
| :--- | :--- | :--- |
| None | `WARNING` | Warnings and errors |
| `-v` | `INFO` | Information |
| `-vv` | `DEBUG` | Also the external programs, the files read and the traceback of an expected error |
| `-q` | `ERROR` | Errors only |

## 2. Tests

`tests/test_log_setup.py` covers the level of each combination of options and the level of the package logger.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

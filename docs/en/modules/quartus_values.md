# `quartus_values`

Checks what goes to a Quartus file or command before it is written.

## 1. Purpose

The `.qsf` and the `.qpf` are Tcl, and the `-o` of `quartus_pgm` has its own syntax. The values come from YAML manifests and from the board catalog. The module refuses a value instead of escaping it.

## 2. What is refused

| Value | Refused |
| :--- | :--- |
| Tcl text (family, I/O standard, revision) | Empty, control characters, `[`, `]`, `$`, `{`, `}`, `;`, `\` and `"` |
| Unquoted word (device, top, `.sdc`, sources, pin, role) | The same, and spaces |
| Signal of `-to` | What is not `NAME`, `NAME[3]` or `NAME[*]` |
| `qsf` line of the family | What is not a single literal `set_global_assignment` or `set_instance_assignment`, and any script assignment |
| Revision name on the command line | Empty or starting with `-` |
| `.sof` path in `quartus_pgm -o` | `;`, `@` and line breaks |

## 3. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_quartus_values.py` | Each refusal of the `.qsf`, the `.qpf` and the pins, and the lines of the real catalog |
| `tests/test_program_arguments.py` | The `-o` of `quartus_pgm` and the revision name |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

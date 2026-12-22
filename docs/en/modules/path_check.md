# `path_check`

Checks that every file path a project's configuration references exists. Moving a VHDL file between repositories breaks every list that names it: the simulation's source list, the tests' `tests.json`, the Quartus project's `VHDL_FILE` lines. Each breaks only when something runs it. This module reads those lists and fails when a listed path does not exist, so a move is checked before anything is built.

## 1. Configuration

No `config.yaml` section: a manifest lists the references, passed with `--manifest`.

```yaml
references:
  - name: sim sources
    file: Tests/tools/riscv_build/config.yaml   # relative to --root
    yaml: sim.vhdl_sources                      # dotted path; `*` walks a mapping's values or a list
    base: Tests                                 # what the paths are relative to (default: the file's directory)
  - name: quartus project
    file: tests/FPGA/core/quartus/core_fpga_test.qsf
    pattern: 'VHDL_FILE (\S+)'                  # group 1 of every match
  - name: directories
    paths: [src, tests/FPGA]                    # literal, relative to --root
```

- `base` is `@file` (the referencing file's directory) by default, or a directory relative to `--root`.
- A value with an environment variable (`$QUARTUS_ROOTDIR/...`) is skipped: it depends on the machine.
- A reference that yields no path fails, so a list renamed or reformatted out of reach is noticed; `optional: true` allows it.

## 2. Tests

| Behavior checked |
| :--- |
| A YAML list resolves against `base`; values with `$VARIABLE` are skipped. |
| `*` walks the values of a mapping (`tests.json`'s `*.sources`). |
| Without `base`, paths are relative to the referencing file. |
| YAML, JSON, `.qsf` and literal references all pass when the files exist. |
| A moved file is reported once per list that names it. |
| A renamed or reformatted list fails instead of passing empty. |
| `optional: true` allows an empty reference. |
| An absent file and a malformed entry are reported. |
| The command prints OK, or exits 1 listing the problems. |

## 3. Usage

```bash
uv run riscv-tools --root <project> check-paths --manifest paths.yaml
```

No `--config` needed. Exit status 1 and one `PATH` line per problem; meant for CI, before and after each file move.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

# `app_api`

The JSON interface the PlatformApp uses. The app collects choices and the Tools validate, derive and write, so the app holds no rule of the platform.

## 1. Common rules

| Item | Rule |
| :--- | :--- |
| Output | One JSON document on `stdout`; what the steps print goes to `stderr` |
| Exit status | `0` with `ok` true, `1` with `ok` false, `2` with an invalid command line |
| Envelope | `schema_version` 1, `command`, `tools_version`, `ok`, `data`, `problems` and, on failure, `error` with `code` and `message` |
| Finding | `severity` (`error`, `warning` or `note`), `code`, `message` and `path` in the platform document |
| `error.code` | `invalid_request`, `unsupported_schema`, `invalid_spec`, `invalid_platform`, `check_failed`, `generation_failed`, `git_failed`, `base_missing`, `exists`, `not_found` or `stale_revision` |
| Addresses | As in the file, as `0x` text; `*_bytes` fields are numbers |

## 2. Commands

| Command | Effect |
| :--- | :--- |
| `describe [--base DIR] [--board BOARD]` | Boards, targets, limits, profiles, peripherals and field types of the local base, or of the project of `--root`; `--board` adds the pins and notes |
| `base status [--base DIR] [--no-remote]` | Commits of the local copy and whether a newer one exists |
| `base fetch [--base DIR] [--source URL]` | Downloads a new local copy |
| `base update [--base DIR]` | Downloads beside and swaps at the end, so a failure keeps the old copy |
| `new-project --spec FILE` | Creates the project of a document of choices ([new_project.md](new_project.md)) |
| `platform show --platform FILE` | The platform document, its revision and what it resolves to |
| `platform check --platform FILE` | Map, board rules and the board top rendered in memory |
| `platform apply --platform FILE --changes FILE [--dry-run] [--generate]` | Changes the platform keeping its comments |
| `asic generate\|check --platform FILE` | The files and the netlist check of an ASIC platform ([asic.md](asic.md)) |

The folder of the local copy is `--base`, else `RISCV_TOOLS_BASE`, else `riscv-tools/base` in the cache folder of the user.

### 2.1. The `new-project --spec` document

An unknown field is refused, and `null` counts as absent.

| Field | Value |
| :--- | :--- |
| `schema_version`, `name`, `target` | Required; `target` is `fpga`, `simulation` or `asic` |
| `board` | Board of the catalog |
| `software`, `generate` | Booleans, default `true` |
| `console` | `jtag` or `pinos` |
| `profile` | Core profile |
| `rom`, `ram` | Number of bytes or text such as `"64K"` |
| `icache_bits`, `dcache_bits` | Integers; `0` turns the cache off |
| `peripherals` | List of names, without repeats |

## 3. `platform apply`

The request has `schema_version`, `changes`, and optionally `revision` and `derive`.

| Operation | Effect |
| :--- | :--- |
| `set` | Writes `value` at the path, creating the missing mappings |
| `delete` | Removes what is at the path |
| `rename` | Changes the key to `to` without moving it |

A peripheral block whose `base` is `auto` gets a free and aligned window.

With `derive`, what follows from the changes is updated, except what the request itself wrote.

| Change | Updates |
| :--- | :--- |
| Base or size of the RAM | The `reserved` words |
| Base or size of the FLASH | `boot.entry` and the banks |
| Kind of the RAM | The `mem` clock and the base of `config.yaml` |
| CLINT, PLIC, UART, CSRs or console | The interrupt extensions and the `interrupts` section |
| Video comes or goes | `io.video` |
| Console | The `stdio.c` of `config.yaml` |
| Board top | The `requires` of the component in `paths.yaml` |

The result is checked before writing. With an error nothing is written, and the findings are in the reply. The project files (`paths.yaml` and `config.yaml`) are only touched for platforms `new-project` created. A board platform without the `UART` peripheral is an error, since the top does not elaborate without the console UART.

## 4. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_app_api.py` | Editing with comments, derivations, writing, revision, local copy, `describe` documents and the refusals |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

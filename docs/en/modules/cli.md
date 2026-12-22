# `cli`

The command line of `riscv-tools`: it builds the argument parser, registers every subcommand and calls the handler of the one the person typed.

## 1. Layout

| Piece | Role |
| :--- | :--- |
| `parser.py` | The `main` function, the global options and the list of subcommands that run without `--config`. |
| `parser_*.py` | One function for each group of subcommands (table in section 3), which registers them in the argument parser. |
| `*_cmd.py` | The `cmd_*` handler of each subcommand, which receives the parsed arguments. |
| `common.py`, `project.py`, `toolchain.py`, `discovery.py` | What the handlers share, such as the loading of the configuration, the toolchain and the discovery of the tests. |

## 2. Global options

| Option | Meaning |
| :--- | :--- |
| `--config` | The `config.yaml` of the consuming project. Required, except for the subcommands of section 4. |
| `--root` | The root of the project; the current folder by default. |
| `--profile` | A core profile in place of the one the `core` block of the platform stands for. |
| `--memory` | Memories and caches in place of the ones of the platform. |
| `--board`, `--board-id`, `--cable` | The board, the entry of the host inventory and the JTAG cable to use (also read from `RISCV_TOOLS_BOARD`, `RISCV_TOOLS_BOARD_ID` and `RISCV_TOOLS_CABLE`). |
| `-v`, `-q` | More or fewer diagnostic records on the error output (see [`log_setup`](log_setup.md)); `-v` counts more than once. |
| `-V`, `--version` | Prints the installed version and exits. |

An option the parser doesn't know is an error, and so is a name shortened to a prefix.

A failure of the project, of a file or of a tool (invalid configuration, missing program, timeout, command that ends with an error) comes out as one `riscv-tools <subcommand>: <message>` line on `stderr`, with status 1. Only a defect of the package itself prints the Python traceback.

## 3. Groups of subcommands

| Group | Subcommands |
| :--- | :--- |
| Build | `compile`, `generate-header`, `generate-golden` |
| Execution and certification | `run`, `spike-run`, `sim`, `certify`, `certify-board` |
| Board use | `write-instr`, `zero-data`, `dump-data`, `load-data`, `load-instr`, `console`, `display`, `program`, `htif` |
| Board identification | `board scan`, `select`, `lock`, `doctor` and `generate` |
| Tools and checks | `profiles`, `vhdl-sort`, `check-memory-map`, `check-boot-size`, `generate-memory-map`, `generate-config-pkg`, `check-paths`, `check-tree`, `sources`, `check-vhdl-style`, `trace-compare`, `check-guides`, `vsg-config`, `vsg-rules`, `vhdl-files`, `flash-image`, `timing-paths`, `check-names` |
| Extensions | `extensions` |
| Debugging | `debug`, `debug-semihosting` |
| Trace | `trace` |
| Libraries | `check-multilib`, `build-libs` |
| Options shared by the libraries | The `--march`, `--mabi`, `--platform`, `--gcc` and `--readelf` options the two share |
| Board catalog | `check-boards` |
| Board fit | `calibrate`, `check-fit` |
| IP-XACT | `ipxact extract`, `generate`, `check` |
| ASIC | `asic generate`, `check` |
| JSON interface | `describe`, `base`, `platform` |
| Project | `new-project`, `project` |

`riscv-tools --help` lists them all, and `riscv-tools <subcommand> --help` gives the options of each one.

## 4. Subcommands without `--config`

The subcommands in `_COMMANDS_WITHOUT_CONFIG` run without it, because they read only files given on the command line or the platform YAML. Any other subcommand without `--config` is a usage error. `flash-image send` is the one of that list that still needs it.

## 5. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_cli_options.py` | `board generate` takes the board on either side, an option prefix is refused and the help lists the subcommands that need no config. |
| `tests/test_cli_filters.py` | The `--only` and `--exclude` filters of the suites. |
| `tests/test_cli_compile.py` | The handlers of `compile`, `spike-run` and the related ones. |
| `tests/test_error_boundaries.py` | A known failure comes out in one line, with no traceback. |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

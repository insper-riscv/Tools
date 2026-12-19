# `orchestrator`

Composes every other real-hardware module into a full test-suite run. The real-hardware counterpart to [`sim_runner`](sim_runner.md), which drives the same kind of run against cocotb/GHDL simulation instead of a physical board.

## 1. Running a suite

Before the first test, `run` compiles the project with its image and programs the board.

For each test in a manifest: reload its instruction image over JTAG (see [`rom_writer`](rom_writer.md)), write `fromhost` to restart (see [`htif`](htif.md)), wait for `tohost`, and for `memory`-kind tests, dump and validate the data memory (see [`ram_dump`](ram_dump.md), [`mem_validator`](mem_validator.md)).

The CLI runs the entire manifest by default, except the programs of `orchestrator.interactive`, which only run when an `--only` is given and names them. `--only` selects named tests and
`--exclude` omits named tests; both options are repeatable and accept
comma-separated names. Exclusions are applied after selections, and an unknown
name or an empty final selection is an error. This safely routes tests that
need dedicated external equipment to a separate harness without a typo
silently putting them back into the generic suite.
An explicitly empty filter value is also rejected, so an empty CI variable
cannot turn `--only` into a full hardware run.

| Option | Effect |
| :--- | :--- |
| `--skip-reconfigure` | Neither compiles nor programs before the suite. Only with the board already programmed with a compatible bitstream |
| `--skip-recompile` | Programs the already built `.sof` without recompiling. Only if the VHDL did not change |
| `--wait-for-hardware` | On a hardware failure, waits for the board to come back instead of stopping |

A test whose `tohost` never changes, or whose write the core does not serve (a stuck core does not start the NOR programmer), goes through recovery. Three recovery tiers run in order, each only attempted if the one before it didn't already succeed:

1. **JTAG reload retry**: try the same instruction reload once more, in case the previous attempt was a one-off glitch.
2. **Reprogram from the existing `.sof`**: cheap (~10s), safe only if the VHDL source hasn't changed since that `.sof` was built (see [`quartus_program`](quartus_program.md)'s `program_only`).
3. **Full recompile + reprogram**: the slow path, only attempted if tier 2 failed specifically because the `.sof` doesn't exist yet, not because the board was simply unreachable. A full recompile produces the same bitstream tier 2 already tried, so retrying it when the board itself is the problem wastes minutes without recovering anything.

After the recompile, recovery waits `quartus.program_wait_seconds` and polls `tohost` until the test ends or its timeout expires.

## 2. When no automated retry can help

A failure whose own error text matches a known hardware/cable signature (e.g. `"can't scan jtag chain"`, `"jtag chain broken"`, `"hardware is not found"`) skips the remaining tiers: none of them can fix a JTAG chain that's physically down, and grinding through recompiles at ~4-5 minutes each has been observed to recover nothing in this situation.

This also holds for the writes to the display. The result of the test is saved before the display is updated.

By default the suite stops and the command exits with status 2, leaving `<build_dir>/real/run_progress.json`; repeating the same command resumes from the failed test. With `--wait-for-hardware` the command polls the JTAG chain every few seconds (see [`jtag`](jtag.md)) and resumes by itself when it comes back, for example after someone power-cycles the board. It is for an interactive session; CI keeps the default. A failed test in a completed suite exits with status 1.

## 3. Configuration

| Key | Meaning |
| :--- | :--- |
| `quartus.program_wait_seconds` | How long to wait after a reprogram made by the recovery (tiers 2 and 3) before the test goes on (default `15`). |
| `quartus.default_timeout_seconds` | Default per-test timeout if a test doesn't set its own `RV32_TIMEOUT_S` header (default `15`; see [`compiler`](compiler.md)). |
| `orchestrator.interactive` | Names of the programs that wait for a host to talk to them, such as a monitor. A suite without `--only` leaves them out. |
| `orchestrator.board_display` | `true` shows the number of the running program on the display and keeps the first red LED lit after a failure (see [`display`](display.md)). |

## 4. Prerequisites

- Quartus Prime Lite on `PATH` (`quartus_stp`, `quartus_sh`, `quartus_pgm`, `jtagconfig`), installed as in Infra's `QUARTUS_INSTALL.md`, and a board with a USB-Blaster attached over JTAG.

## 5. Tests

The `tests/test_recovery.py` checks that a stuck core is reprogrammed and the test runs again, the `tests/test_runner_display.py` checks that the display shows the number of each program (and nothing when it is off), and the `tests/test_flash_loader.py` checks `run_test_via_jtag`: with the loader the core restarts by itself and the host does not pulse `fromhost`, which only follows the write by the editor. The whole suite runs on the board: a self-hosted runner set up as in Infra's `RUNNER_SETUP.md` runs the suite of a consuming project (`riscv-tools run`).

## 6. Usage

```bash
uv run riscv-tools --config /path/to/project/config.yaml run
uv run riscv-tools --config /path/to/project/config.yaml run --wait-for-hardware
uv run riscv-tools --config /path/to/project/config.yaml run --skip-recompile
uv run riscv-tools --config /path/to/project/config.yaml run --only test-a,test-b
uv run riscv-tools --config /path/to/project/config.yaml run --exclude uart-echo,uart-tx
```

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

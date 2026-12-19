# `run_log`

Rotates and tees a run's full console output into a persistent per-kind log history. `run`, `sim`, `spike-run`, `certify` and `certify-board` (see [`orchestrator`](orchestrator.md), [`sim_runner`](sim_runner.md), [`spike_run`](spike_run.md), [`certify`](certify.md)) print a lot of progress output that's otherwise gone the moment a terminal scrolls past it or the session ends; this module writes everything to `<root>/<run_log.logs_dir>/<kind>/latest.log` too, so there's always a `tail -f` target for the run in progress plus a rotated history of every run before it.

A stale `latest.log` from a previous run is archived under its own recorded start timestamp before a new one begins, rather than silently overwritten.

When the process ends, the output goes back to where it was and the module waits up to 10 seconds for `tee` to finish the file.

## 1. Configuration

| Key | Meaning |
| :--- | :--- |
| `run_log.logs_dir` | Where log history is kept, relative to the project root (default `"logs"`). Deliberately not under `paths.build_dir`, since `compile` can wipe/regenerate the build directory freely, while a run's own log history is worth keeping around independently of that. |

## 2. Prerequisites

- `tee` (GNU coreutils).

## 3. Tests

`tests/test_run_log.py` runs the module in a separate process and checks that the log reaches the last line. `tests/test_cli_compile.py`, `tests/test_cli_filters.py` and `tests/test_platform_runtime.py` replace it with a no-op, because it redirects the standard output of the process, and the pytest capture itself cannot share it.

## 4. Usage

Not its own CLI subcommand: automatic on every invocation of those five subcommands. Nothing to configure to get it; only `run_log.logs_dir` is worth overriding, and only if a project wants log history somewhere other than the default.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

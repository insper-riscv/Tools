# `calibration`

Measures the area of the profiles of a family with the compile command of the project and fits the coefficients of the `fit_estimate` estimator. The module does not synthesize by itself. With a hand-written project it runs the script that the profile list names in `project.synth`; with a board project (`project.board` in the profile list) it writes the project with `board generate` and runs the single `compile.tcl` of `program`, only up to the synthesis (`quartus_map`) or, with `--stop-after fit`, also up to the fitter.

## 1. Measuring a profile

For each profile of the list the loop does, in this order:

1. copies the project to a work folder (the original project never changes);
2. writes the profile into the `platform.yaml` of the copy (profile, `extras`, cache sizes) and regenerates the memory map package with `generate-memory-map`;
3. completes the package with the interrupt constants that the top still reads when the profile has no interrupts;
4. with `project.board`, writes the board project with `riscv-tools --board <board> board generate`, so the memory map package of the copy enters the `.qsf` as a source (the sources come from the `top` field of the platform, or from `project.targets` of the profile list, which becomes `--target`);
5. hashes the sources the Quartus reads (those of the `.qsf` and the `platform.yaml`);
6. takes the machine lock (`quartus-<machine>.lock` in the temporary folder of the system, `/tmp` or that of `TMPDIR`, the same one the other tracks use; a link or a non-regular file in its place is refused) and runs `quartus_sh -t <script> <seed> <map|fit> [GENERIC=value ...]`, where the script is the project's or the `compile.tcl` of `program --stop-after`, with a limit of 3600 s per compilation;
7. reads `*.map.rpt` and `*.map.summary` (and, with `fit`, `*.fit.rpt` and `*.fit.summary`) and writes a YAML record.

The name of a profile starts with `rv32i`, `rv32e`, `rv64i` or `rv64e`. A profile whose record already holds the same hash, seed and generics is skipped, so an interrupted run resumes where it stopped.

## 2. Raw record

One file per profile, in `Platform/boards/calibration/raw/<family>/<id>.yaml`. The `id` names that file and the work folder: only letters, digits, `_`, `.` and `-`, with no `..` and no leading `.` or `-`, and neither of the two may leave its own folder ([`contained_path`](contained_path.md)).

| Field | Contents |
| :--- | :--- |
| `id`, `group`, `profile`, `extras`, `icache_kbit`, `dcache_kbit`, `generics`, `holdout` | the measured profile |
| `seed` | seed passed to the script |
| `family`, `unit`, `device`, `measured_on`, `elapsed_s` | family, logic unit, device, date and duration of the measurement |
| `tool` | Quartus version |
| `sources_hash` | SHA-256 of the paths and contents of the sources |
| `revisions` | commit of the project and of each submodule (the Core's identifies the calibrated core) |
| `added_constants` | constants completed in the package |
| `command` | compile command that ran |
| `result` | logic, registers, RAM bits, multipliers, PLLs and pins after the synthesis |
| `fit_result` | the same fields read from the fitter (only with `--stop-after fit`) |
| `entities` | hierarchy down to the first level |

## 3. Fit

The model is linear in the coefficients, and the fit is a least squares over the profiles that are not validation ones. Columns that no combination of the earlier ones separates stay `null` (list `unseparated`). The terms that the fixed top of the board carries in every measurement go to `fixed` with value zero (the SDRAM, the instruction memory, the display, the JTAG UART and the FLASH controller stay inside the core term), and the term of each cache is $c_0 = -s_{ref}\,c_1$, because the reference size is already in the core.

The recorded error holds the root mean square error over the fit profiles (`rms_pct`), the largest absolute error over the validation ones (`max_pct`) and the ratio between the fit and the synthesis estimate (`map_to_fit_ratio`). The ratio is the mean of `fit_result.logic` over `result.logic` of the records that carry `fit_result` (`fit_ratio_check`); with none, the known range of the full profile applies (`known_fit` of the profile list, used on the Cyclone V).

A profile marked `outside: true` in the profile list was measured but lies outside the linear domain of the model (for instance a cache the synthesis turns into registers). It enters neither the fit nor the errors, and its residual stays in the table with `outside` true.

## 4. Verification on another device

The table of a family is the fit of one device and one top. `calibrate verify` compares the table with profiles measured on another device of the same family (its profile list carries its `board`). Each profile is compared twice: with the table as it is (`error_pct`) and with the core term moved by the difference measured on the anchor profile (`anchored_error_pct`, default `p1_rv32i`), so the part of the top that changes from one board to the other leaves the account and the increments of the extensions and caches remain. The result carries the shift (`shift`), the largest error and the root mean square error of the profiles other than the anchor.

## 5. Functions

| Function | Does |
| :--- | :--- |
| `load_profile_list(file)` | reads the profile list of a family |
| `run_all(plan, settings, ids)` | measures the profiles, one at a time |
| `measure(plan, profile, settings)` | measures one profile and writes the record |
| `machine_lock(file)` | exclusive lock of the machine (`flock`) |
| `load_records(folder)`, `fit_table(plan, records)`, `write_table(content, file)` | fits and writes the calibration table |
| `verify_table(plan, table, records, anchor)` | compares the table with the records of another device |
| `fit_ratio_check(plan, records)` | fit over synthesis ratio measured on the records with `fit_result` |

The data of the plan have groups. The `ProfileDef` keeps `id`, `group`, `profile`, `extras` and `generics`, and the groups `caches` (`CacheSizes`, with `icache_kbit` and `dcache_kbit`) and `role` (`Role`, with `holdout` and `outside`). The `ProfileList` keeps `family`, `unit`, `seed` and `profiles`, and the groups `project` (`ProjectFiles`, with `platform`, `synth`, `qsf`, `board` and `targets`) and `model` (`ModelTerms`, with `bits_per_block`, `reference_kbit`, `fixed` and `known_fit`). The `Settings` keep the four paths and the groups `tools` (`Tools`, with `riscv_tools` and `quartus_sh`) and `run` (`RunOptions`, with `keep`, `log` and `stop_after`).

## 6. Command

```bash
riscv-tools --root <Insper-RISC-V> calibrate run --profiles Platform/boards/calibration/profiles/cyclone-v.yaml --raw Platform/boards/calibration/raw/cyclone-v [--only id1,id2] [--stop-after map|fit] [--riscv-tools "<command>"] [--work-dir FOLDER] [--lock FILE] [--keep] [--quartus-sh PROG]
riscv-tools --root <Insper-RISC-V> calibrate fit --profiles Platform/boards/calibration/profiles/cyclone-v.yaml --raw Platform/boards/calibration/raw/cyclone-v --table Platform/boards/calibration/cyclone-v.yaml
riscv-tools --root <Insper-RISC-V> calibrate verify --profiles Platform/boards/calibration/profiles/verify-de0-nano.yaml --raw Platform/boards/calibration/raw/verify-de0-nano --table Platform/boards/calibration/cyclone-iv-e.yaml --output Platform/boards/calibration/verification/de0-nano.yaml [--anchor p1_rv32i]
```

`calibrate fit` requires `--table`, and `verify` requires `--table` and `--output`. `--quartus-sh` (default `quartus_sh`) replaces the executable of the measurement.

A measurement, fit or verification that fails ends with status 1.

Without `--work-dir`, the copies go to a new temporary folder, private to the user, removed at the end (except with `--keep`); its path is printed.

## 7. Tests

`tests/test_calibration.py` uses a fake `riscv-tools` and a fake `quartus_sh` and covers the profile names, writing the profile into the `platform.yaml`, completing the package, the sources hash, the record, resuming, the synthesis error, the lock and the fit that recovers known coefficients.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

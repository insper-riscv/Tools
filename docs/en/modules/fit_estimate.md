# `fit_estimate`

Estimates whether a profile fits a board and judges the result. The estimate adds the cost of each block of the profile with the calibration table of the family (a data file, replaceable); the same policy judges the estimate and the fit report of the Quartus.

## 1. Policy

The constants belong to the Tools and there is no option to force the result.

| Utilization $u$ of a resource | Result |
| :--- | :--- |
| $u \le 0.85$ | passes |
| $0.85 < u \le 1.00$ | warning (the estimate is off by a few percentage points; only the fit decides) |
| $u > 1.00$ | error |

The estimated logic only fails when the family is validated, that is, the maximum validation error of the table is up to 10 %. Before that the result is the V18 warning and the fit decides. The memories in logic (section 2.1) are the exception, because what they do not let fit is an error even without a validated table.

## 2. Messages

| Rule | Origin | Severity |
| :--- | :--- | :--- |
| V11 | RAM blocks of the emulated memory and of the caches above the budget, or MLAB blocks of the memories in logic above the available ones | error; warning between 85 % and 100 % |
| V12 | estimated logic, or that of the memories in logic, above the capacity | error |
| V13 | estimated logic between 85 % and 100 % | warning |
| V14 | fit report exceeds resources; all are listed at once (logic, RAM bits and blocks, multipliers, PLLs, pins) | error; warning in the 85 % to 100 % band |
| V18 | family without calibration, or coefficient without measurement | warning |

### 2.1. The memories in logic

The blocks of a memory of 32-bit words count only $2^{\lfloor \log_2 b_{block} \rfloor}$ bits of each block. A `storage: lut` memory of $s$ bytes counts no block and costs what follows, measured in the Quartus fit of the memory alone.

| Memory | ALM (Cyclone V) | LE (without MLAB) | MLAB blocks |
| :--- | :--- | :--- | :--- |
| First instruction memory | 16 per MLAB block | 212 per kbit (two ROMs) | $4 \lceil s / 128 \rceil$ |
| Data | 14 per MLAB block | 1.3 per bit | $4 \lceil s / 128 \rceil$ |
| Other instruction memories and BOOT_MEMORY (instruction memory, worst case) | 21.1 per kbit | 106 per kbit | none |

The MLAB blocks available are taken as 23 for each thousand ALM, a little below the 484 of the 5CEBA4.

## 3. Calibration table

`boards/calibration/<family>.yaml`, in the `Platform` repository, holds the unit (`alm` or `le`), the coefficients, the error (`rms_pct`, `max_pct`, validation profiles and `map_to_fit_ratio`) and the Fmax by grade. A `null` coefficient is a measurement not yet made and makes the estimator emit V18. The keys of extensions, extras, peripherals and controllers come from the vocabulary of the catalogs, and a key outside it is refused.

The estimated logic cost is

$$ \hat{L} = r \left( L_{core} + \sum_e L_e + L_{hpm}(n, w) + \sum_c L_c(s_c) + \sum_p L_p + \sum_b L_b + g N_{glue} \right) + L_{lut} $$

with $L_{hpm} = a_0 + a_1 n + a_2 n w$, $L_c = c_0 + c_1 s_c$ and $r$ the ratio between the fit and the synthesis (`map_to_fit_ratio`, 1 when not measured). The term $g$ is the `per_block_glue` coefficient, $N_{glue}$ are the blocks of the emulated and word memories, and $L_{lut}$ is the logic of the memories in logic. The RAM blocks are

$$ N_{blocks} = \sum_m \left\lceil \frac{8 s_m}{b_{block}} \right\rceil + N_{caches} + N_{regs} $$

The implications of the ISA hold in the `terms` function: Zicntr and Zihpm imply Zicsr, M implies Zmmul, and Sscofpmf needs Zihpm and interrupts. The calibration uses the same function to fit, so the fit and the estimate do not diverge.

Each external kind of the platform (section 9.6 of [memory_map](memory_map.md)) adds the term `peripherals.<ENTITY>`, with the name of the `Peripherals` entity in capitals (`PS2_KEYBOARD`, `LTC2308`, `HDMI_TX`). The table of the family may list it as `null` or not cite it at all, and both are "no measurement", a V18 warning that names the term and not an error. A term counts once for each entity, even with two instances, until it is measured.

## 4. Functions

| Function | Does |
| :--- | :--- |
| `estimate(spec, table, capacity, board)` | blocks, logic and the V11, V12, V13 and V18 messages |
| `terms(spec, bits_per_block)` | value of each term of the model for a profile |
| `estimate_logic(spec, table, bits_per_block)` | sum of the terms with a coefficient and the list of those without |
| `blocks_needed(spec, bits_per_block)` | RAM blocks of the profile |
| `report_findings(usage, capacity)` | V14 from the fit report |
| `classify(used, total)` | applies the policy |
| `capacity_from_resources(map)`, `load_capacity(file)` | capacities from the `resources` of a `board.yaml` |
| `load_table(file, vocabulary)`, `table_from_mapping`, `empty_table` | calibration table |

The `ProfileSpec` gathers what the estimate reads in six groups: `isa` (`IsaSpec`, with `base`, `extensions` and `extras`), `hpm` (`HpmSpec`, with `counters` and `width`), `caches` (`CacheSpec`, with `icache_kbit` and `dcache_kbit`), `peripherals`, `backends` and `memories` (`MemorySpec`, with `emulated_bytes`, `register_blocks`, `word_bytes` and `lut_memories`). Each one has an empty default.

## 5. Command

```bash
riscv-tools --root <Insper-RISC-V> check-fit --reports <folder with *.fit.summary> --board Platform/boards/<board>/board.yaml
```

Lists every resource over the capacity, exits with status 1 when there is an error and with status 2 when the reports or the board cannot be read.

## 6. Tests

`tests/test_fit_estimate.py` covers the thresholds, the absence of a force option, the ISA implications, the sum over made-up tables, each V11 to V14 and V18 message, the empty table, the vocabulary validation and the `check-fit` command.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

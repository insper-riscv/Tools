# `names`

The two names of each switch that turns a feature on. The `HAS_` and `IS_` prefixes give way to prefixes that say what the name switches, one repository at a time, and in the meantime the Tools read both.

## 1. Table

| Current name | New name |
| :--- | :--- |
| `IS_64`, `IS_E` | `RV64`, `RVE` |
| `HAS_M` and the other extensions | `ISA_M` and `ISA_<EXTENSION>` |
| `HAS_INTERRUPTS`, `HAS_ACCESS_FAULTS` | `PRIV_M_INTERRUPTS`, `PRIV_ACCESS_FAULTS` |
| `HAS_ICACHE`, `HAS_DCACHE` | `MEM_L1I`, `MEM_L1D` |
| `HAS_ANY_COUNTER` | `CAP_COUNTERS` |
| `has_dcache_bypass`, `has_trace`, `has_e` | `mem_l1d_bypass`, `dbg_trace`, `rve` |
| `has_uart`, `has_uart_jtag`, `has_uart_pins`, `has_timer`, `has_switches`, `has_keys`, `has_display`, `has_peripherals` | The same with `soc_` in place of `has_` |
| `has_flash_ctrl`, `has_flash_controller` | `soc_flash_ctrl` |
| `has_dp`, `has_rw`, `has_tone`, `has_flow_control` | `opt_dp`, `opt_rw`, `opt_tone`, `opt_flow_control` |

Constants are upper case and generics lower case, with the same prefix. `HAS_MULTIPLICATION` and `HAS_SSCOF` have no new name, because they are derived switches the RTL stops using.

## 2. Inputs

Both names work in everything written for the Tools. Two names of one switch with different values are an error that names both.

| Input | Example with the new name |
| :--- | :--- |
| `--set` of `generate-config-pkg` | `--set RV64=true --set ISA_M=true` |
| Matrix of profiles (`generics`, `generic` and `implies`) | `{name: M, generic: isa_m, base_letter: m}` |
| Fields of a peripheral in `platform.yaml` | `opt_flow_control: true` |

## 3. Tests

| Test | What it covers |
| :--- | :--- |
| `tests/test_names.py` | Both names read in `--set`, in the matrix and in the peripherals, and different values refused |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

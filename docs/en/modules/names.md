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

`platform show` and `platform apply` give the fields under the name that `describe` offers, the current one, and `apply` writes the name the file already uses.

## 3. Generated files

What the Tools write has to compile with the RTL next to it, before and after that RTL takes the new names.

| Output | Which name comes out |
| :--- | :--- |
| `config_pkg`, package of the map and `boot_config.h` | The current name always, and the new one as an alias when the default `config_pkg` of the Common-Components of the project already declares `ISA_M` |
| Generics of the SoC, of the external peripherals and of the ASIC top | The name the entity of the project declares; the current one when it is not found |
| `sim.parameters` and `act.sim_parameters` | The name the toplevel declares, whichever one is written |

An alias is a constant worth the current one, such as `constant ISA_M : boolean := HAS_M;`, or a macro that points to the current one, such as `#define RV_ISA_M RV32_HAS_M`. The new macros do not say 32, so that they serve RV64 too: `RV_ISA_<EXTENSION>`, `RV_PRIV_M_INTERRUPTS`, `RV_PRIV_ACCESS_FAULTS` and `RV_RVE`. A project whose Common-Components does not have the new names yet gets none of them. Values may still change, because the `config_pkg` and the package of the map turn on the extensions that the chosen one carries, such as `HAS_ZMMUL` with `HAS_M` ([memory_map](memory_map.md)).

The default `config_pkg` is looked for from the platform file, walking up the folders, in `Common-Components/src`, `src/common/src` and `src`. A generic takes no alias, so the Tools read the entity in the `provides` manifests of the project and of its submodules.

## 4. Tests

| Test | What it covers |
| :--- | :--- |
| `tests/test_names.py` | Both names read in `--set`, in the matrix and in the peripherals, and different values refused |
| `tests/test_rtl_names.py` | The aliases, the new macros, the name of each generic after the entity and the simulation parameters |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

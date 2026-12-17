# check_names

🌐 [Português](../../pt-br/modules/check_names.md) · [English](check_names.md)

Refuses the names that configuration and RTL do not take. `riscv-tools check-names` reads the tracked files of a repository and fails when one of them writes such a name.

## 1. What is refused

| Refused | What to write |
| :--- | :--- |
| The `HAS_*`, `IS_64` and `IS_E` constants | `ISA_*`, `PRIV_*`, `MEM_*`, `CAP_COUNTERS`, `RV64` and `RVE` |
| The `RV32_HAS_<EXTENSION>` and `RV32_IS_E` macros | `RV_ISA_*`, `RV_PRIV_*` and `RV_RVE` |
| The `has_*` generics that turn a feature on | `isa_*`, `priv_*`, `mem_*`, `soc_*`, `dbg_trace` and `opt_*` |
| `FLASH_*` and `RAM_*` that describe a region, and the core ports with `flash`, `rom` or `ram` | `INSTR_*`, `DATA_*`, `i_imem_*`, `o_imem_*`, `i_dmem_*` and `o_dmem_*` |
| The `rom` and `ram` keys, regions and options, and the `flash:` section of the banks | `instr`, `data`, `INSTR`, `DATA` and `instr_banks:` |
| Generics `icache_size_bits`, `dcache_*`, `fast_icache_select`, `bypass_page` and `flash_irq_id`, and the constants `ICACHE_SIZE_BITS` and `DCACHE_SIZE_BITS` | `mem_l1i_size_bits`, `mem_l1d_*`, `fast_mem_l1i_select`, `mem_l1d_bypass_page`, `flash_ctrl_irq_id`, `MEM_L1I_SIZE_BITS` and `MEM_L1D_SIZE_BITS` |
| The key `default_timeout_s` and the bases `config/internal.yaml` and `config/sdram.yaml` | `default_timeout_seconds`, `config/onchip.yaml` and `config/data-sdram.yaml` |
| The `write-rom`, `zero-ram`, `dump-ram`, `load-ram` and `load-flash` commands | `write-instr`, `zero-data`, `dump-data`, `load-data` and `load-instr` |

What is a technology stays: a FLASH controller or chip, the SDRAM, the SRAM, the memory blocks of an FPGA, the `type` field of a memory, the picolibc symbols `__flash` and `__ram` and the macros `RV32_HAS_DISPLAY` and `RV32_HAS_TIMER`.

Reading a `platform.yaml` or a `config.yaml` and the `--set` option apply the same rules and stop at the first file that breaks them.

## 2. Files left out

`.github/`, `vendor/` folders, lock files and binaries are not read, and submodules are checked in their own repository. A file that has to write a refused name goes in `paths.yaml`:

```yaml
tree:
  check_names:
    exclude: [docs/history/*]
```

## 3. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_check_names.py` | The refused names, what is a technology, the files left out and the refusal on reading |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

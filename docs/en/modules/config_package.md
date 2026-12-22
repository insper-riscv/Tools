# `config_package`

🌐 [Português](../../pt-br/modules/config_package.md) · [English](config_package.md)

Generates the `config_pkg` VHDL package with the platform constants and its variants.

## 1. The `config_pkg`

### 1.1. Contents

The `config_pkg` is the VHDL package of constants of a platform, written from the `platform.yaml`. It has the contract of the default package of the Common-Components (`src/config_pkg.vhd`), with the same unit name, constants, types and functions, and only the values change, so the generated version takes its place in the list of sources. With the default values (RV32I with Zicclsm, 32 address bits, no peripherals) the text is identical to the Common-Components one, except for the generation header and the cache windows. It is a package of constants, not a generic one, because Quartus Lite refuses the generic package.

| Group | Constants |
| :--- | :--- |
| Base and widths | `RV64`, `RVE`, `ADDR_BITS`, `XLEN`, `REG_BITS`, `NUM_REGS` and the subtypes `word_st`, `reg_st`, `addr_st` and `map_addr_st` |
| Memory system | `MEM_INSTR_ON_BUS`, `MEM_DATA_ON_BUS`, `MEM_L1I` and `MEM_L1D` |
| Extensions | One constant per row of the [table of extensions](extensions.md), such as `ISA_<EXTENSION>` and `PRIV_*` |
| Chip split | `INSTR_WINDOW_KIB` and, per region, `<R>_CHIP_OFFSET`, `<R>_CHIP_LOW_BITS`, `<R>_CHIP_ALIGNED` and `<R>_CHIP_HIGH`, only when the platform declares `offset` (section 2.5 of [`memory_choice`](memory_choice.md)) |
| Memory | `BOOT_MEMORY_BITS`, `BOOT_MEMORY_BASE` and `BOOT_MEMORY_END` (from 0 to $2^{\text{BOOT\_MEMORY\_BITS}}$), `INSTR_BASE`, `INSTR_END`, `DATA_BASE` and `DATA_END` of type `map_addr_st`, and `MEM_L1I_WINDOW_BITS` and `MEM_L1D_WINDOW_BITS` |
| Composed | `CAP_COUNTERS` (`ISA_ZICNTR or ISA_ZIHPM`) and `CAP_B` (`ISA_ZBA and ISA_ZBB and ISA_ZBS`) |
| Functions | `isa_string`, the ISA text (`rv32im_zicsr_zicntr`), and `check_config`, which fails at elaboration when a dependency between constants does not hold |

`map_addr_st` is `unsigned(ADDR_BITS downto 0)`, one bit wider to represent the exclusive end $2^{\text{ADDR\_BITS}}$. Each address comes out as `resize(unsigned'(x"..."), ADDR_BITS + 1)`, with the hexadecimal digits that `ADDR_BITS` asks for (eight with 32 bits), so the width holds below and above 32 bits too. `MEM_INSTR_ON_BUS` and `MEM_DATA_ON_BUS` say that the memory is reached through the bus, and they are the `on_bus` of `instructions` and of `data` of the platform. The two cache windows have the width of the tag window of section 2.1 of [`memory_choice`](memory_choice.md). The package has no constants for the peripherals of the SoC (UART, display, switches, keys, FLASH controller), nor `EXT_BASE`, `PERIPH_BASE` and `STRICT_PERIPH`, which stay in the map package.

`check_config` checks that the counters, the interrupts and the access faults have `Zicsr`, that `Sscofpmf` has `Zihpm` and interrupts, that `ADDR_BITS` goes up to `XLEN` (the core has no MMU, so the effective address never passes `XLEN` bits), that the instruction cache requires `MEM_INSTR_ON_BUS` and the data cache requires `MEM_DATA_ON_BUS`, and the order of the BOOT_MEMORY, the instruction memory and the data memory inside $2^{\text{ADDR\_BITS}}$. The entities call it once, in an `if check_config generate`.

The choices the package mirrors form the `Config`, in four groups: `base` (`BaseChoice`, with `is_64`, `is_e` and `address_bits`), `flags`, `bus` (`BusChoice`, with `flash_on_bus`, `ram_on_bus` and `cache_window_bits`) and `memory` (`MemoryChoice`, with `boot_bits`, `addresses`, `windows` and `sizes`).

The `config_pkg` is faithful to the ISA: the extension chosen turns on the ones it contains or requires, even when a `--set` variant writes otherwise.

| Choice | Turns on |
| :--- | :--- |
| `ISA_M` | `ISA_ZMMUL` |
| `ISA_ZICNTR` | `ISA_ZICSR` |
| `ISA_ZIHPM` | `ISA_ZICSR` |
| `ISA_B` | `ISA_ZBA`, `ISA_ZBB`, `ISA_ZBS` |
| `ISA_ZBC` | `ISA_ZBKC` |
| `ISA_C`, `ISA_ZCB`, `ISA_ZCMP`, `ISA_ZCMOP` | `ISA_ZCA` |
| `ISA_ZCMT` | `ISA_ZCA`, `ISA_ZICSR` |
| `ISA_ZCE` | `ISA_ZCA`, `ISA_ZCB`, `ISA_ZCMP`, `ISA_ZCMT`, `ISA_ZICSR` |
| `ISA_ZCLSD` | `ISA_ZILSD`, `ISA_ZCA` |

The profile name and `isa_string` do not change, and `rv32im` is still `rv32im`. The package of the map carries the same values, because `check-memory-map` compares the two.

Each `assert` of `check_config` has a refusal in the Tools before any file, with one exception. A `--profile` of a base without `Zicsr` over a platform that lists `Interrupts` or `AccessFaults` is not refused, because the extras of the platform survive the change of profile. The package comes out with `PRIV_M_INTERRUPTS` or `PRIV_ACCESS_FAULTS` true and `ISA_ZICSR` false, and `check_config` fails at elaboration unless whoever uses it turns those extras off.

| `assert` of `check_config` | Refusal of the Tools |
| :--- | :--- |
| Zicntr and Zihpm need Zicsr | Cannot happen, because the Tools turn Zicsr on |
| Interrupts and access faults need Zicsr | When the platform is read and in `--set` variants (section 1.3 of [`core_map`](core_map.md)), with the `--profile` exception |
| Sscofpmf needs Zihpm and interrupts | In the profile of the platform and in `--set` variants |
| Sdext needs Zicsr | In the `core` block and in `--set` variants |
| `ADDR_BITS` up to `XLEN` | V-A1 and V-A2 |
| `ADDR_BITS` within the limit of the PMP | V-A7 |
| `BOOT_MEMORY_BITS` below `ADDR_BITS` | V-A3 with V-M2 and V-M3 |
| BOOT_MEMORY at address 0 and before the instruction memory | V-M1 and V-M2, with V-B1 for the size in a power of two |
| Instruction and data memories in order, with a positive size and inside the space | V-M3, V-M4 and V-M5 |
| A cache needs its memory on the bus | V-C1 and V-C2 |

### 1.2. Generating it with the map

The key `generate.config_pkg` asks for the file, and `generate-memory-map` writes it (and `--check` compares it) with the others.

```yaml
generate:
  vhdl: {path: rtl/map_pkg.vhd, package: map_pkg, instr: INSTR, data: DATA}
  config_pkg: {path: rtl/config_pkg.vhd}
```

A platform without the key does not generate the package, and its files do not change.

### 1.3. Split with the map package

The `config_pkg` sits next to the map package. The constants that both carry must agree. `check-memory-map` also compares every constant of the file on disk with the ones the Tools would write and reports an old `config_pkg`, naming the constants that are missing, left over or changed.

| Constant of the `*_map_pkg` | Constant of the `config_pkg` |
| :--- | :--- |
| `RVE` | `RVE` |
| `ISA_<EXTENSION>`, `MEM_INSTR_ON_BUS`, `MEM_DATA_ON_BUS`, `MEM_L1I`, `MEM_L1D`, `BOOT_MEMORY_BITS`, `MEM_L1I_WINDOW_BITS`, `MEM_L1D_WINDOW_BITS` | The same |
| `INSTR_BASE_KIB`, `INSTR_END_KIB`, `DATA_BASE_KIB`, `DATA_END_KIB` | `INSTR_BASE`, `INSTR_END`, `DATA_BASE`, `DATA_END`, in bytes |

Only the map package has `BOOT_MEMORY_SIZE_BYTES`, the `*_STORAGE_BYTES`, `DATA_LAST_PAGE`, the cache sizes, `PERIPH_COUNT`, `STRICT_PERIPH`, the `PERIPH_BASES` and `PERIPH_MASKS` tables, `<NAME>_BASE` and `<NAME>_INDEX` of each peripheral and the constants of the CLINT, the PLIC and the SDRAM clock. Only the `config_pkg` has the base and the widths, the types, the composites, the constants of the peripherals of the core and the functions. The map package uses `addr_st` and `ADDR_BITS` of the `config_pkg`, so the `config_pkg` comes first in the compilation order. A map package does not write a KiB value that does not fit a `natural`, nor the last page of the data memory above 32 bits.

When the platform asks for both files, `check-memory-map` reads both from disk and fails with `config-pkg` for a missing file or for a constant with different values in the two.

### 1.4. Variants for the formal proof

`generate-config-pkg` writes the package of a platform or of a variant of it, with no need for `--config`.

```bash
uv run riscv-tools --root <project> generate-config-pkg --platform src/platform/platform.yaml
uv run riscv-tools --root <project> generate-config-pkg --platform src/platform/platform.yaml \
    --set RV64=true --set ADDR_BITS=40 --output formal/config_rv64.vhd
```

| Option | Effect |
| :--- | :--- |
| `--platform` | The `platform.yaml` the package comes from |
| `--set NAME=VALUE` | Replaces `RV64`, `RVE` or an `ISA_`, `PRIV_` or `MEM_` constant (`true` or `false`) or `ADDR_BITS` (integer). It also accepts a parameter of the package that the table does not mark `planned` ([extensions](extensions.md)). The constant is one of the package ([check_names](check_names.md)). |
| `--output` | File to write. Without it the package goes to the standard output |

The variant is validated as a platform of its own, with V-A1 to V-A7 for its `ADDR_BITS` and `RV64`, and the peripherals of the upper half of the space move to the upper half of the new width, in the same 1/16 slot of the space and at the same offset inside it. A name that is not a constant of the package is an error, and so is a variant with `MEM_L1I` or `MEM_L1D` over a memory that is not on the bus. The header of the file lists the variant.

### 1.5. List of sources

`sources` keeps a single `config_pkg.vhd` in the list. When the file of the Common-Components and the one generated by the platform both appear, the generated one stays, at the position of the default, so every unit that uses it comes after it (see [sources](sources.md)).

### 1.6. Platforms that must declare more

Some platforms need one more declaration so that the generated `config_pkg` reflects their choice.

| Case | What to declare |
| :--- | :--- |
| Interrupts without `Zicsr` in the default profile (`check_config` fails at elaboration) | Generate the variant with `--set ISA_ZICSR=true`, or turn `Zicsr` on in the profile |
| Address width below 26 bits with caches | The cache windows never go past `address_bits`, so the tag window is the whole space |

## 2. Tests

| Test | What it verifies |
| :--- | :--- |
| `tests/test_config_pkg.py` | The `config_pkg` for 32, 24 and 40 bits, the E base, the variants and what they refuse, the constants of the peripherals of the core, `MEM_INSTR_ON_BUS` and `MEM_DATA_ON_BUS`, the cache rule (V-C1 and V-C2), the order of the map of the core (V-M), writing with the map and `--check`, the coherence between the two packages, the command and the proof that the map package and the `config_pkg` of the DE0-CV do not change. |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

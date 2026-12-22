# `interrupt_map`

🌐 [Português](../../pt-br/modules/interrupt_map.md) · [English](interrupt_map.md)

Reads the interrupts of the platform: the PLIC, the CLINT, the sources of each peripheral and the general-purpose timers.

## 1. The interrupts of the platform

A platform with the machine interrupts turns on the `Interrupts` extension of `core` (the core enables them only with `Zicsr`), lists the `CLINT` and, for the external lines, the `EXT_IRQ` among the `peripherals`, and describes the clock in the `interrupts` section.

```yaml
core: {xlen: 32, base: I, extensions: [Zicsr, Interrupts]}
peripherals:
  CLINT:   {base: 0xE0000000, size: 64K}
  EXT_IRQ: {base: 0xF0000000, size: 16}
interrupts:
  clock_hz: 50000000   # clock of the domain of the core and the CLINT
  mtime_hz: 1000000    # rate at which the mtime of the CLINT counts
```

The `mtime` of the CLINT is a counter of its own, set by `mtime_hz`, and it is independent of the CSR `time` of Zicntr, which the core serves. With `clocks.core` in the platform `clock_hz` is left out and is the core clock rounded to a whole number of cycles per increment; when written, it must be that value. `clock_hz` must be a multiple of `mtime_hz`, the core must have `Interrupts`, and `peripherals` must have the `CLINT`; the absence of any of them is an error before generating and in `check-memory-map`.

| Output | Constants |
| :--- | :--- |
| VHDL package (`vhdl`) | `PRIV_M_INTERRUPTS`, `CLOCK_HZ`, `MTIME_HZ` and `CLINT_TICK_CYCLES` (clock cycles per increment of `mtime`, the `tick_cycles` generic of the CLINT), besides `CLINT_BASE`, `CLINT_INDEX`, `EXT_IRQ_BASE` and `EXT_IRQ_INDEX` |
| Runtime header (`runtime`) | `RV32_CLINT_BASE`, `RV32_MSIP`, `RV32_MTIMECMP`, `RV32_MTIME` and `RV32_MTIME_HZ`, which `FreeRTOSConfig.h` uses in `configMTIMECMP_BASE_ADDRESS`, `configMTIME_BASE_ADDRESS` and `configCPU_CLOCK_HZ` |

The offsets of the registers inside the 64 KiB window of the CLINT follow the SiFive layout that the FreeRTOS port expects.

### 1.1. PLIC and interrupt sources

A platform with a PLIC lists it in `peripherals` with a `size` (the window it decodes, a power of two of at least `0x200008` bytes) and describes it in `interrupts`.

```yaml
peripherals:
  PLIC: {base: 0xF0000000, size: 4M}
interrupts:
  plic: {priority_bits: 3}
  sources:                 # ids of the lines wired to the PLIC
    - {name: UART, id: 1}
    - {name: TIMER, id: 5}
```

| Output | Constants |
| :--- | :--- |
| VHDL package (`vhdl`) | `PLIC_N_SOURCES` (the largest id), `PLIC_PRIORITY_BITS`, `PLIC_ADDR_WIDTH` (the window in words, as a power of two) and `IRQ_<NAME>` per source |
| Runtime header (`runtime`) | `RV32_PLIC_PRIORITY`, `RV32_PLIC_PENDING`, `RV32_PLIC_ENABLE`, `RV32_PLIC_THRESHOLD`, `RV32_PLIC_CLAIM` and `RV32_IRQ_<NAME>` per source |

Repeated ids, ids outside 1 to 1023, `priority_bits` outside 1 to 32 and a window with no `size` or an invalid one are errors before generating.

$$ \text{msip} = base, \quad \text{mtimecmp} = base + \texttt{0x4000}, \quad \text{mtime} = base + \texttt{0xBFF8} $$

### 1.2. General-purpose timers

The platform can have any number of timers. Each one is an entry of `peripherals` with `kind: timer`, a free name, its own `base` and a `size` of at least 32 bytes (the eight registers).

```yaml
peripherals:
  TIMER0:
    kind: timer
    base: 0x80006000
    size: 64
  TIMER1:
    kind: timer
    base: 0x80006100
    size: 64
```

The entry named `TIMER` with no `kind` is a timer too, so the platforms with a single one stay as they are. Each timer has an interrupt source of its own in the PLIC, and the `interrupts.sources` list does not need to name it.

| Case | Source number |
| :--- | :--- |
| The timer is in `interrupts.sources` | The number written (it cannot be 1, 2, 3, 4 or 6, the fixed lines of the SoC) |
| The timer is not in `sources` | The smallest number from 5 up that no source uses and that is not a fixed line, in the order of `peripherals` |

The rule depends only on the file, so the sources of the other peripherals keep their numbers whatever the number of timers.

| Output | Constants |
| :--- | :--- |
| VHDL package (`vhdl`) | `<NAME>_BASE` and `<NAME>_INDEX` of each one, `IRQ_<NAME>`, `TIMER_COUNT` and the tables `TIMER_INDICES` (the index of each one in the window tables) and `TIMER_IRQ_IDS` (the source of each one, 0 without a PLIC), empty without timers |
| Runtime header (`runtime`) | `RV32_<NAME>_BASE` and `RV32_IRQ_<NAME>` of each one |
| Board top (`board generate`) | `timer_indices => TIMER_INDICES` and `timer_irq_ids => TIMER_IRQ_IDS` on the SoC, only when there is a timer |

The `kind` is one of `timer`, `gpio`, `seg_display` and the external ones of section 4.6 of [`memory_map`](memory_map.md) (the list is in one place, the registry of kinds). A timer must give `size`, which a `gpio` or `seg_display` block must not (its window comes from the groups). An unknown `kind` (V-P7), a window under 32 bytes (V-P8), a name that is not a VHDL identifier or that repeats in upper case (V-P9) and a source pinned to a fixed line (V-P10) are errors before generating. The alignment and the overlap of the windows follow the rules of the other peripherals (V-P2, V-P4 and V-P5).

## 2. Tests

| Test | What it verifies |
| :--- | :--- |
| `tests/test_interrupts.py` | The package has `PRIV_M_INTERRUPTS`, `CLOCK_HZ`, `MTIME_HZ` and `CLINT_TICK_CYCLES`, the header has the registers of the CLINT and the rate of `mtime`, and an inconsistent section (rate, missing CLINT, profile without the interrupts) is rejected. |
| `tests/test_timers.py` | Zero, one, three and eight timers give the tables, the lines and the header, the sources of the other peripherals never move, the name `TIMER` stays valid, and a wrong kind, size, name, alignment, overlap or fixed line is rejected. |
| `tests/test_irq_lines.py` | Only the listed sources become `*_irq_id`, and the generic only reaches a SoC or toplevel that declares it. |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

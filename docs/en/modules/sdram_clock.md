# `sdram_clock`

🌐 [Português](../../pt-br/modules/sdram_clock.md) · [English](sdram_clock.md)

Computes and checks the SDRAM clock and the core clock of the platform.

## 1. The clocks of the platform

The `clocks` section of the `platform.yaml` is the single source of the frequencies: the PLL, the `.sdc` and the VHDL package come from it (see [pll_generator](pll_generator.md)). The memory map reads the SDRAM controller clock and the core clock from it.

```yaml
clocks:
  core:  {mhz: 76.923077, phase_ps: 7500}  # core clock
  mem:   {mhz: 100}                        # SDRAM controller clock
```

| Output | Content |
| :--- | :--- |
| VHDL package (`vhdl`) | `SDRAM_CLOCK_HZ` and `SDRAM_TCK_PS` from `clocks.mem`, the period in picoseconds with which the controller and the chip model convert the chip timings into cycles |
| `checks` symbols | `CLOCKS.mem_mhz`, `CLOCKS.mem_tck_ps`, `CLOCKS.core_mhz` (rounded) and `CLOCKS.core_phase_ps` |

Every declared clock needs a positive `mhz`, and `clocks.mem` must be a whole number of hertz whose whole period in picoseconds gives the frequency back within 1 Hz (133.333333 MHz stands for 7500 ps); a missing or bad value is an error before generating and in `check-memory-map`. The phase of the `DRAM_CLK` pin belongs to the board (`memories.sdram.clk_phase_ps` of the `board.yaml`), and `clocks.mem.pin_phase_ps` replaces it when the frequency of the platform needs another one. The `interrupts` section names `INTERRUPTS.tick_cycles`, the clock cycles per `mtime` tick, for the checks.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

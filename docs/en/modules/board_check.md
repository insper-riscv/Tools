# `board_check`

Checks what a platform requires against what its boards offer. The platform declares what it needs (regions, backends, clocks, console, I/O roles) and the board declares what it has. The module derives both sides and compares them, and each difference is an error (`E`) or warning (`W`) message with a rule code. The files it reads are the ones of [board_schema](board_schema.md).

## 1. Where it runs

The check runs inside `check-memory-map`, next to the check of the map, and not in `platform sync`. A platform that writes neither `board` nor `boards` is not checked, so the platforms that predate the catalog keep passing. With `board: auto` and no `boards`, the board is only known at run time and nothing is checked here.

An error makes the command exit with status 1, and a warning is only printed. The `--accept-inferred-pins` option allows the use of a pin that the `pins.yaml` marks as `inferred`.

## 2. Where `requires` and `provides` come from

Both sides are computed and never written. `requires` gathers what the `platform.yaml` asks for and the union of the `needs` keys of the components in the closure of the top. `provides` comes from the `board.yaml`, from the chip of the catalog and from the `pins.yaml`.

The `needs` key sits beside `sources` and `requires` in the `paths.yaml` of the repository that owns the component, with the types `block_ram`, `sdram`, `sram`, `nor`, `onchip_flash`, `serial_flash` and `vjtag`. `sources` and this module walk the closure with the same code, so there is no second format and no second graph; the `top` field of the platform picks the starting point.

## 3. Rules

| Rule | Level | What it checks |
| :--- | :--- | :--- |
| V1 | E | The board, the family and the chips exist and the files follow the schema |
| V2 | E | Every `needs` type is on the board, and the sum of the regions of a device fits in it |
| V3 | E | The device of a `dispositivo` backend exists on the board |
| V4 | E | The `pins` console requires `console.uart` |
| V5 | E | `required` role missing or with fewer units |
| V6 | W | `optional` role missing or with fewer units; the peripheral is omitted |
| V7 | E | Clock above the PLL range of the family or the ceiling of the chip |
| V8 | W | Core clock above the measured Fmax of the family and grade |
| V9 | E | Instruction memory bank off the sector multiple, counted from the start of the region |
| V10 | E | Region bigger than the capacity of the device, or whose `offset` plus size passes the end of the chip |
| V15 | E | More PLL outputs (distinct clocks, RGMII Ethernet and video ones included, plus the SDRAM clock) than the PLL of the family has, or a board without a PLL |
| V16 | E | `inferred` pin in use without `--accept-inferred-pins` |
| V17 | E | The JTAG chain read from the cable is not the board's |
| V11 | E or W | Blocks of data memory that the emulated memories and the caches need, above the capacity (E) or above 85 % of it (W) |
| V12 | E | Estimated logic above the capacity, only for a family whose maximum validation error is up to 10 % |
| V13 | W | Estimated logic between 85 % and 100 % of the capacity |
| V18 | W | Family without a calibration file, or `null` capacity on the board, or a `null` coefficient of a term of the profile |
| V19 | E | Bus width the backend cannot slice |
| V20 | E or W | A video request the board cannot meet (mode missing from the catalog, proportion that does not match the size, mode outside `modes` without `outside_manual`, more bits per channel than the board, framebuffer larger than the visible area, board without `io.video`), or the warning of a mode outside the manual marked with `outside_manual` |
| V21 | E | Pixel clock of the mode that the PLL of the board cannot make together with the clocks of the platform |
| V22 | E | Framebuffer that does not fit the free memory blocks |
| V23 | E or W | An external peripheral the board does not serve (role, copy or chip missing in `buses`); an error when `need` is `required`, a warning and an omitted peripheral when it is `optional` |
| V24 | E | A pin the entity needs and the board role does not wire (`gtx_clk` of the RGMII, `miso` of the `adxl345` with `three_wire` false, `lanes` of the `mipi` different from the width of the pin `d`, or the pin `tmds` of the `hdmi_tmds` with a width other than three) |
| V25 | E | A signal of the board that two peripherals wire (the `I2C_SCLK` and `I2C_SDAT` pair of the DE0-Nano on the EEPROM and the ADXL345); the platform keeps only one |
| V26 | E | A signal chosen in `pins` that the board lacks, whose direction does not fit the pin or in a number other than its width |
| V27 | E | A pin of the device chosen in `pins` and already used by another peripheral, a GPIO block, the clock, the reset, a requested role, the console, a memory or the video |
| V28 | W | A signal chosen in `pins` that the board wires to one of its components |
| V29 | W | `storage: lut` in the first instruction memory of an FPGA without MLAB, which is two ROMs the JTAG does not rewrite, or in the data memory, which JTAG does not reach |
| V30 | E | `DBG_TRACE_CONNECTOR` without a header declared in the `connectors` of the board |
| V31 | E | Signal of `debug_pins` that is missing, that the parameters do not use, badly written or in a width different from `DBG_TRACE_PIB_WIDTH` |
| V32 | E | Signal of `debug_pins` the board lacks, whose direction does not fit, or two on one pin |
| V33 | E | Pin of `debug_pins` already used by the clock, the reset, the console, a requested role, a GPIO block, a memory, the video or a peripheral |
| V34 | E | Signals of the connector outside one header of it, or with more than one I/O standard |
| V35 | E | On the `MIPI20`, `trst_n` with more than one trace bit, or `trace.aux` with more than two |

Rules V11 to V13 run the estimator of [fit_estimate](fit_estimate.md) on the profile, the caches, the peripherals and the memories of the platform, with the calibration table of the family of the board. An emulated region counts a power of two of bytes, because the address width decides the blocks. Without the `core` block in the platform, or without the table, nothing is estimated. V14 (pins and PLLs) stays with the report of the Quartus. Rules V20 to V22, for the video, are described in [board_video](board_video.md).

A memory of 32-bit words (the BOOT_MEMORY, the data memory and an `onchip` one) uses 8 of each 10 bits of an M10K block, or of each 9 of an M9K, and is counted so. A `storage: lut` memory, also an `onchip` one and the BOOT_MEMORY, counts no block. Its logic enters the estimate, and what exceeds the MLAB blocks (V11) or the logic of the board (V12) is an error even without a calibration of the family.

### 3.1. Details

- In V9 the sector comes from the chip of a `dispositivo` NOR FLASH, or from the `sector_bytes` of an `emulado` instruction memory.
- In V15 a PLL output is a pair of frequency and phase. The generated project has a single PLL, so the other PLLs of the board add no outputs.
- In V16 the pins in use are the one of the reference clock, the reset, the ones of the requested roles, the UART ones when the console is `pins`, the ones of the `buses` roles that the external peripherals use and the ones that start with the prefixes of the memories and of the video in use. A `gpio` peripheral in a platform without `io.gpio` uses the signals of the `gpio` role of the board. A device that several memories use gives a single V2 and V7 error.
- In V17 the check is the `check_chain` function, which receives the IDCODEs read from the cable; the command that identifies the board by the JTAG is the one that reads them.
- In V19 the accepted widths are 8 and 16 for the NOR, 16 and 32 for the SRAM and 16 and 32 for the SDRAM (the chip width times the number of chips).
- Rules V30 to V35 read `DBG_JTAG`, `DBG_TRACE_SINK`, `DBG_TRACE_PIB_WIDTH` and `DBG_TRACE_CONNECTOR` from `core.parameters`, and the `debug_pins` section described in [board_schema](board_schema.md). `DBG_JTAG PINS` asks for `tck`, `tms`, `tdi` and `tdo`, and `DBG_TRACE_SINK PIB` asks for `clk` and `data`; with `DBG_TRACE_PIB_WIDTH` 0, the serial mode, it asks only for `data`, with one signal. The connector `NONE` takes any free pins. On the `MICTOR38` the header and the I/O standard are only demanded from the trace signals.
- V16 counts the signals of `debug_pins` as pins in use.
- A bit of a signal is written flat (`X1`) or indexed (`X[1]`). The board, the `pins.yaml` and the `debug_pins` may differ in this, and V16, V27, V32 and V33 take both spellings as one signal.
- An RV64 profile (`rv64i` or `rv64e`) is estimated with the terms the table has. While the core term is missing, V18 names it and the logic estimate is a lower bound.
- In the report of `capacity.json`, a resource with a capacity of zero has a `null` utilization.

## 4. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_board_check.py::test_the_base_platform_passes_without_a_message` | The base platform produces no message |
| `tests/test_board_check.py::test_a_platform_without_a_board_is_not_checked` | Without `board` nothing is checked |
| `tests/test_board_check.py::test_v1_unknown_board` | V1, unknown board |
| `tests/test_board_check.py::test_v1_unknown_family` | V1, unknown family |
| `tests/test_board_check.py::test_v1_unknown_chip` | V1, unknown chip |
| `tests/test_board_check.py::test_v1_a_malformed_board_is_reported` | V1, board outside the schema |
| `tests/test_board_check.py::test_v2_size_across_regions` | V2, sum of the regions above the device |
| `tests/test_board_check.py::test_v2_needs_of_the_closure` | V2, `needs` of the closure that the board does not offer |
| `tests/test_board_check.py::test_v2_top_that_cannot_be_resolved` | V2, top that no manifest declares |
| `tests/test_board_check.py::test_v3_device_the_board_lacks` | V3 |
| `tests/test_board_check.py::test_v4_console_on_pins_without_a_uart` | V4 |
| `tests/test_board_check.py::test_v5_required_role_missing_or_short` | V5 |
| `tests/test_board_check.py::test_v6_optional_role_missing_or_short` | V6 |
| `tests/test_board_check.py::test_v7_clock_over_the_chip_limit` | V7, chip ceiling |
| `tests/test_board_check.py::test_v7_clock_over_the_pll_range` | V7, PLL range |
| `tests/test_board_check.py::test_v8_core_above_the_measured_fmax` | V8 |
| `tests/test_board_check.py::test_v9_flash_bank_not_aligned_to_the_sector` | V9, NOR sector |
| `tests/test_board_check.py::test_v9_emulated_sector` | V9, emulated sector |
| `tests/test_board_check.py::test_v10_region_above_the_device` | V10 |
| `tests/test_board_check.py::test_v15_more_clocks_than_pll_outputs` | V15 |
| `tests/test_board_check.py::test_v16_inferred_pin_in_use` | V16, with and without the option |
| `tests/test_debug_pins.py` | Rules V30 to V35, with each width, connector and `DBG_JTAG` |
| `tests/test_board_check.py::test_v17_chain_that_is_not_the_boards` | V17 |
| `tests/test_board_check.py::test_v18_family_without_calibration` | V18, family |
| `tests/test_board_check.py::test_v18_capacity_that_is_not_known` | V18, `null` capacity |
| `tests/test_board_check.py::test_v19_bus_width_the_backend_cannot_slice` | V19, three widths |
| `tests/test_board_video.py` | V20 to V22 and the check of the catalog of modes |
| `tests/test_board_fit.py` | V11 to V13 with a fictitious table, V18 of a `null` coefficient, an invalid table (V1) and the report of `capacity.json` |
| `tests/test_board_check.py::test_the_catalog_check_finds_what_a_board_cites_wrongly` | Cited signal that does not exist and repeated pin |
| `tests/test_board_check.py::test_the_catalog_check_passes_a_consistent_catalog` | A consistent catalog passes |
| `tests/test_board_check.py::test_the_subcommands_exit_with_the_findings` | `check-memory-map` and `check-boards` exit with status 1 |
| `tests/test_manifest_needs.py::test_needs_of_the_closure_are_the_union` | Only the components of the closure contribute |
| `tests/test_manifest_needs.py::test_an_unknown_need_is_a_manifest_problem` | An unknown `needs` type is refused |

## 5. Usage

```bash
uv run riscv-tools --root <Insper-RISC-V> check-memory-map --platform src/cyclone-v/de0-cv/platform.yaml
uv run riscv-tools --root <Insper-RISC-V> check-memory-map --platform <platform> --accept-inferred-pins
```

It needs no `--config`.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

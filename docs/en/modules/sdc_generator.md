# `sdc_generator`

Generates the `.sdc` with clocks, chip I/O delays, read paths and domain crossings.

## 1. Purpose

Writes the timing constraints of a platform on a board from the clock plan, the ports, the chip delays and the family clock node pattern.

## 2. File order

| # | Block |
| ---: | :--- |
| 1 | `create_clock` of the reference input, `derive_pll_clocks` and `derive_clock_uncertainty` |
| 2 | Generated clock of the SDRAM pin and the chip I/O delays |
| 3 | Memory read path (multicycle 2 and 1) |
| 4 | Crossings between the `mem`, `core` and `fetch` domains, and between them and the JTAG clock |
| 5 | Clock of the video DAC pin and output delays of the colors and `BLANK_N` (section 4.1) |
| 6 | RGMII Ethernet clocks: the 125 MHz `RXC` as an input clock, `GTX_CLK` as a generated clock of the PLL node, one asynchronous group for each `RXC`, one for the transmit side and one for the SoC, and false paths of MDC, MDIO, INT_N and RESET_N |
| 7 | The 10 MHz `ADC_CLK_10` clock of the MAX 10 ADC, with the group asynchronous to the SoC |
| 8 | The `CLK` clock of the MIPI camera as a 200 MHz input clock (a ceiling of 400 Mbit/s per lane), with the group asynchronous to the SoC |
| 9 | False paths of the pins of the Wi-Fi module, which are slow and asynchronous to the core |
| 10 | False paths of the pairs and the `hpd` of the direct TMDS HDMI output, which leave from the DDR register of the serial clock and have no timing requirement |
| 11 | False paths of the reset, switches, keys, LEDs, displays and the pins of the NOR FLASH and the SRAM |

The crossings of the pixel clock (section 4) come after row 4, and the debug and trace pins (section 6) before row 11.

## 3. Crossing bound

Each crossing is bounded by a delay shorter than the latency of the two-flip-flop synchronizer, with no hold check. The bound is the smallest period among the SoC clocks,

$$ b = \min_{r} T_r $$

which gives 10 ns for the DE0-CV at 50 MHz core and 100 MHz controller, and follows the core period when it changes.

## 4. Pixel clock

With the `pixel` output in the plan, the `.sdc` declares the pixel clock node and bounds the two crossings with the core domain by the smaller of the pixel period and the bound of section 3. `pixel_x5` is one more node, from the same PLL, and joins the pixel in the `video_clocks` set, so the two crossings with the core hold for both clocks.

The PLL merges outputs of the same frequency and phase. A video clock merged with the core or the fetch one stays out of `video_clocks`, because the exception would apply to the paths of the core itself and drop their hold. An Ethernet transmit clock merged with a SoC one takes the whole transmit side into the SoC group, because the TimeQuest ignores a `set_clock_groups` that has a clock in two groups.

### 4.1. Output to a clocked DAC

When the video output has the `clk` pin (the ADV7123 of the DE2-115), the `.sdc` declares a generated clock on it, inverted with respect to the pixel clock, and constrains the colors and `BLANK_N` against that clock with the setup and hold of the DAC. The maximum and minimum output delays are

$$ d_{max} = t_{su} \qquad d_{min} = -t_{h} $$

| Parameter | Value (ns) |
| :--- | ---: |
| $t_{su}$ | 1.5 |
| $t_{h}$ | 2.5 |

The calculation assumes traces of equal length for clock and data on the board. `HS` and `VS` go straight to the connector and `SYNC_N` is constant, so the three have no output delay. Without the `clk` pin (the resistor DAC of the DE0-CV and the DE10-Lite) the `.sdc` gains none of these lines.

## 5. PLL clock nodes

The node name comes from the family field `pll.clock_node_pattern`, with `<instance>` and `[N]`, replaced by the PLL instance name and the output index. A family without the pattern, or with a character outside the hierarchical name (the pattern goes between Tcl braces), fails with `SdcError`; the family reader refuses the same value when it reads the YAML.

Two PLL outputs with the same frequency and phase are the same clock, and Quartus merges them into the one with the lowest index; the `.sdc` names the node of that output for every role involved, and the crossing between the controller and the core leaves out the domain that coincides with the controller one.

## 6. Debug and trace pins

The `TCK` of `debug_pins` is a 10 MHz clock unrelated to those of the PLL, with a bounded delay on the crossings with the core. `TMS`, `TDI` and `TDO` have input and output delays relative to it, and `TRST` is a false path. The trace pins are false paths too, since the probe adjusts its delay with the calibration pattern.

## 7. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_sdc_domains.py` | Clocks merged by the PLL and the asynchronous groups of the Ethernet |
| `tests/test_video_clocks.py` | The pixel clock domain, the crossings, the DAC pin clock and the output delays |
| `tests/test_board_equivalence.py` | The generated DE0-CV `.sdc` has the constraints of the hand-written `de0-cv.sdc` |
| `tests/test_board_generate.py` | `.sdc` of the boards with a test PLL |
| `tests/test_top_generics_and_clocks.py` | The cast of the window tables, the floor of 6 PLIC sources, switches and keys only with a window and the node of the merged PLL clock |
| `tests/test_eth_rgmii.py` | The RGMII Ethernet block and the crossing bound without its clocks |
| `tests/test_external_top.py` | The MIPI camera clock and its asynchronous group, and the false paths of the Wi-Fi module and the TMDS output |
| `tests/test_vendor_ip.py` | The ADC clock, the IP and the script in the project, the USB `dreq` and `dack`, and rule V25 |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

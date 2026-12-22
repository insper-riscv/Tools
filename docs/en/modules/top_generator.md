# `top_generator`

Generates the thin board top, which only wires the PLL, the SoC, one backend per region and the pin ring.

## 1. Purpose

The generated top has no logic besides the reset. It wires, in this order, the board ports, the PLL (a Verilog module, instantiated by component), the `soc` entity instance, the boot memory, the I/O roles, the console and one backend per external region, with the tri-state pin ring.

## 2. Content

| Part | Origin |
| :--- | :--- |
| Generics `HPM_COUNTERS` and `HPM_WIDTH` | Present when the profile has Zihpm, passed to the SoC |
| Reset | User reset normalized to active `'1'`, SoC reset released two `core` cycles after the PLL locks |
| SoC generics | Constants of the map package (`generate.vhdl.package`), including `periph_count`, `periph_bases` and `periph_masks` (the `PERIPH_*` tables), converted to the address vector type of the interconnect package, `strict_periph` and one `<peripheral>_index` (`clint_index`, `plic_index`, `uart_jtag_index`, `flash_ctrl_index` and the like) for each peripheral the platform lists, taken from its `<NAME>_INDEX`, so the top fixes no peripheral number; with timers (`kind: timer`), `timer_indices => TIMER_INDICES` and `timer_irq_ids => TIMER_IRQ_IDS`, one SoC instance per row; one `<peripheral>_irq_id => IRQ_<NAME>` (`uart_pins`, `uart_jtag`, `switches`, `keys` and `flash`) for each source `interrupts.sources` lists, only when the SoC of the project declares the generic; with a PLIC, `plic_n_sources` takes the largest id with a floor of 6, the minimum of the SoC; without a PLIC in the platform, the PLIC and CLINT generics take the SoC defaults, so the top never reads constants the package lacks; ISA extension generics are not passed, the SoC reads them from the platform `config_pkg` |
| Polarity | The SoC generics `switches_active_low`, `keys_active_low` and `display_active_low`; switches and keys are `inout` ports wired straight to the GPIO pins; `soc_switches` and `soc_keys` are true only when the platform maps `SWITCHES` and `KEYS` as peripherals; `switches_width` and `keys_width` carry the number of board pins with or without the mapping; `soc_display` follows the same rule, and without `DISPLAY` in `peripherals` the segments stay off and the Virtual JTAG node of the display is not instantiated |
| Wiring of each entity | A module of its own, `wiring`, writes the local signals, the `port map` and the `'Z'` of each external peripheral |
| Expansion pins | The `gpio` bank connects vectors and one-bit ports; an input-only pin arrives through a local signal, and the `pin_dirs` generic fixes it as an input |
| LED, switch, key and display blocks | A `gpio` block with the `role` of an I/O role, or a `seg_display`, brings the pins of the role even without it in `io`, and becomes an instance on the external peripheral bus (`gpio` or `seg_display` of Peripherals). The SoC no longer drives those pins, a role has one block only and the Virtual JTAG side of `seg_display` stays idle |
| Local signals of the external peripherals | They take the name of the peripheral; when one would repeat the name of a port, ignoring case, the prefix gets `_local` |
| I2C of the `hdmi` | SCL is only driven, since the transmitter has no input to read it back |
| `emulado` instruction memory backend | `flash_chip` (latencies from the `latency` of the `instructions` segment), the dual-port `flash`, `flash_loader` and `flash_jtag_shell`; the loader holds the SoC in reset while it writes |
| Program update | With the `FLASH_CTRL` peripheral the SoC carries the controller (`soc_flash_ctrl`) and the instruction memory backend adds the `flash_cmd_port` on port B of the storage, which the loader takes while the core is stopped, and returns the rewritten region to the SoC so it drops the cache lines |
| Critical path cuts | The top turns on `registered_irqs`, `fast_mem_l1i_select` (with the fetch clock defined and an instruction cache), `early_fetch_addr` (when the fetch clock has the frequency and phase of `core`) and the page at the top of the data memory outside the data cache (`DATA_LAST_PAGE`, only with the data cache), the same cuts as the hand-written top; without an instruction cache `early_fetch_addr` applies to the BOOT_MEMORY |
| `emulado` data memory backend | `onchip_ram_port` over the `ram` block, with the requested latency; with `fetch`, a `ram_port_arbiter` joins the data and the instruction ports |
| Instructions inside the core | With the `instructions` segment read directly (`on_bus: false`), the dual-port `flash` wired to the direct ports of the SoC, initialized by the bitstream, and the `flash_loader` with the `flash_jtag_shell`, which takes the data port while the core is stopped |
| Data inside the core | With the `data` segment read directly (`on_bus: false`), the `ram` block wired to the data memory port of the SoC, on the core clock |
| `dispositivo/sdram` backend | One controller for both regions (section 2.1): `sdram_arbiter`, `sdram_dbg_master`, `sdram_jtag_shell`, `sdram_ctrl` and one `tristate_buffer_1bit` per data bit in a `generate`; the data bridge exists when the data memory is in the SDRAM and the instruction bridge when the instruction memory is, or when the data memory has `fetch`; the 16 or 32-bit width and the row, column and bank bits come from the chip and from `memories.sdram.chips` |
| `dispositivo/nor` backend | 8-bit `nor_flash_ctrl` with page read and the program update commands, which stay at zero without `FLASH_CTRL`, and the NOR FLASH pin ring |
| `dispositivo/sram` backend | The subsystem of section 2.4 |

### 2.1. The shared SDRAM

With the instruction and data memories in the SDRAM the memory is a single chip, and the top instantiates one `sdram_ctrl`, one `sdram_arbiter` and one set of `DRAM_*` pins. The requests arrive through three masters of the arbiter.

| Master | Origin | Exists when |
| :--- | :--- | :--- |
| A | Data port of the SoC, through the data bridge | The data memory is `sdram` |
| I | Face of the instruction memory and, with `fetch`, the fetch face of the data memory, through the instruction bridge | The instruction memory is `sdram`, or the data memory is `sdram` with `fetch` |
| B | Debug through the JTAG | Always |

With the instructions in the SDRAM and `fetch` both on, a `flash_arbiter` joins the two origins before the instruction bridge, one request at a time and in round robin. Without master I the top leaves it without requests. The address of each origin goes through the `offset` of the region (section 2.4 of [`memory_choice`](memory_choice.md)) before it enters the bridge, by a constant in the high bits or by a constant adder, and a region without `offset` keeps the address of the SoC. The elaboration assertions check that the region fits the chip.

With the instruction memory in the SDRAM the top also wires the `o_core_hold` output of `sdram_dbg_master`, takes the level to the core clock through two flip-flops and adds it to the reset of the SoC, so that the JTAG writes it with the core held. The reset of the controller depends only on the PLL lock, and the reset button of the board restarts only the core, so the content of the SDRAM survives it. That platform has no `FLASH_CTRL` nor its PLIC line, and the top does not instantiate `flash_cmd_port`, `flash_loader` nor the storage of the emulated instruction memory.

The instruction memory is a choice of the platform among five options that coexist with the data memory in any of the combinations.

| Option | `instructions.type` | `on_bus` | Backend |
| :--- | :--- | :--- | :--- |
| a | `onchip` | `false` | FPGA blocks read straight from the port of the CPU |
| b | `emulated` | `true` | `flash_chip` and `flash` with the requested latency |
| c | `sdram` | `true` | Window of the SDRAM chip of this section |
| d | `flash` | `true` | `nor_flash_ctrl`, the NOR chip of the board |
| e | `sram` | `true` | `sram_ctrl` with the loader of section 2.4; without the cache the face delivers the data one cycle after the chip |

### 2.2. Several instruction memories

With several memories in `instructions` (section 2.6 of [`memory_choice`](memory_choice.md)), the instruction port of the SoC goes to the `mem_range_decoder` of the Memory, with the window of the cache, the start of the first memory on the bus, the size of each one in KiB and `late_rdata` true only for the SDRAM with the instruction cache. With holes between the memories, out of address order, or with the first one on the bus after the end of the direct window, the top also passes the start of each one in `bases_kib` and delays the out-of-range answer by 3 cycles (`hole_wait`), because the caches copy the line in the four cycles after the advance and an immediate zero would arrive in the middle of the copy. Each memory on the bus sits on its own face of the decoder, with the backend below.

| Memory | Backend | Address it receives |
| :--- | :--- | :--- |
| Emulated, first | The one of the single emulated instruction memory, with a storage of its size | The one of the map |
| Emulated, later | `flash_chip` over a read-only `block_ram`, initialized by `init_flash<position>.mif` | The offset inside it |
| `flash` (NOR) | `nor_flash_ctrl` | The offset inside it; without `FLASH_CTRL`, or after the first on the bus, the command face is tied to zero |
| `sdram` | The one of the SDRAM, which also serves the data memory when both share the chip | The one of the map or of the `offset` |

The reset of the SoC adds the request of the loader of the emulated instruction memory and the one of the SDRAM debug. A chip the board cannot wire is an error, because its range would get no answer. The SoC and the core do not change.

### 2.3. Several data memories

With several memories in `data` (section 2.8 of [`memory_choice`](memory_choice.md)), the data memory port of the SoC goes to a `mem_range_decoder` of the Memory, with writes, and the instruction port to another, read only, which exists with `fetch`. Both have `late_rdata` true in every range and `late_outside`, because every data memory chip only changes the read data on the edge of the advance. Each memory receives the address minus the start of its own range. With holes between the memories, or out of the order of the addresses, the top also passes the start of each range in `bases_kib` and delays by 3 cycles the answer outside every range (`hole_wait`), as on the instruction side; the hole reads zero and drops the write. Without holes and in order the two decoders keep the generics they always had.

| Memory | Wiring to the decoders |
| :--- | :--- |
| `sdram` | One bridge for the data and one for the instructions, on the arbiter of the SDRAM, which also serves the instruction memory when both share the chip |
| `sram` | The subsystem of section 2.4 |
| Emulated and `onchip` | `ram_port_arbiter`, `onchip_ram_port` and a `block_ram` of its own; `onchip` has no wait |

Without `fetch`, the instruction port of the data memory gets no answer and the arbiter of each single-port chip serves the data only. The SoC and the core do not change.

### 2.4. The SRAM with the loader

Every SRAM, holding instructions, data or both, has its own subsystem in the top, also when it is the only data memory.

| Stage | What it does |
| :--- | :--- |
| `flash_arbiter` | Joins the fetch in the instruction memory and the fetch in the data memory, when both use the chip |
| `ram_port_arbiter` | Joins the data and the instruction reads |
| `ram_dbg_port` | Puts the host in front of the chip |
| `sram_ctrl` | Drives the pins |

The host uses the JTAG shell and the debug master of the SDRAM, at instance index 4 (the one of the SDRAM is 3). The controller, the port and the master only leave reset with the lock of the PLL, and the hold request of the master is added to the reset of the SoC when the chip holds instructions. Each emulated data memory among several is an instance of the memory editor, named `RM<position>`.

### 2.5. The first instruction memory inside the core

With the first memory inside the core (section 2.7 of [`memory_choice`](memory_choice.md)), it is not a slave of the decoder. The top gives it a dual-port block, the fetch port on the fetch clock and the data port on the core clock, with the JTAG loader, and joins its output to the one of the boot block through a selector registered on the edge of the address. The SoC receives both as one BOOT_MEMORY of $W$ bytes.

Without the instruction cache, the instruction bridge of the SDRAM takes `early_rdata`, which shows the read word in the cycle of `ready`, where the fetch without a cache takes it.

A fetch without a cache takes the data in the cycle of `ready`. The SRAM, the emulated data memory and the range decoder only change the data on the edge of the advance, so, with `fetch` and the data in several memories, in the SRAM or emulated, a register between the SoC and the instruction port of the data memory advances the memory and delivers the data in the next cycle. The instruction face of the SRAM does the same.

### 2.6. The memories kept in logic

With `storage: lut` the storage becomes the memory in logic of Memory, which the project generation adds to the sources. It applies to the `emulated` memory, which keeps the latency model, the loader and the wiring, to the `onchip` memory inside the core, of instructions or of data, and to the BOOT_MEMORY.

| Memory | Storage | Families | Content |
| :--- | :--- | :--- | :--- |
| First instruction memory (`emulated` or `onchip`) | `lut_flash`: two reads, written through the port of the loader | With MLAB (Cyclone V) | Bitstream and JTAG |
| First instruction memory, without MLAB | `lut_flash`: two ROMs, one per read port | Cyclone IV E and MAX 10 | Bitstream only |
| Other instruction memories | instruction memory in look-up tables | All | Bitstream |
| BOOT_MEMORY | instruction memory in look-up tables | All | Bitstream |
| Data (`emulated` or `onchip`) | One port with byte enables, in MLAB or in registers | All | Starts zeroed |

Without MLAB registers do not take the content of a file, so the first memory is two ROMs and the JTAG loader does not rewrite it. The program changes by generating the bitstream again, and V29 warns. A data memory in logic is out of reach of JTAG, so the configuration of the platform carries `memory.data_storage` and [ram_target](ram_target.md) refuses the access. In every case the capacity is small, and the physical limit is the one of the fit (V11 and V12).

### 2.7. The ASIC top

A platform of target `asic` has no board, and its top connects only the SoC, the BOOT_MEMORY, the instruction memory, the data memory and the pins ([asic.md](asic.md)). The SoC generics that do not depend on pins are those of the board top, except the fast selection of the instruction cache, which the ASIC does not have.

### 2.8. Debug and trace

The `i_nmi` port of the `soc` (`Smrnmi`) is tied to `'0'`, because no board role raises an NMI, and the tie creates no FPGA pin.

Each key of `debug_pins` becomes a port of the top, wired to the `soc`. The `aux` signals have no port.

| Key | Port of the top |
| :--- | :--- |
| `jtag.tck`, `jtag.tms`, `jtag.tdi`, `jtag.tdo` and `jtag.trst_n` | `DBG_TCK`, `DBG_TMS`, `DBG_TDI`, `DBG_TDO` and `DBG_TRST_N` |
| `trace.clk` and `trace.data` | `TRC_CLK` and `TRC_DATA` |

The windows `TRACE_ENCODER`, `TRACE_FUNNEL`, `TRACE_RAM`, `TRACE_PIB` and `TRACE_ATB` of `peripherals` reach the `soc` through the indices of the map package.

With `DBG_JTAG` set to `VIRTUAL`, the top instantiates a Virtual JTAG node of index 5 for the JTAG transport of the debug module. An OpenOCD adapter for that board uses the same index.

## 3. What the top does not wire

A backend without an entity (`flash-interna` and `serial`) generates no instance: the top warns and leaves the region idle. The SoC does not export the LED role: the LED pins stay at the off level, except the first one, which, when the platform maps `DISPLAY`, lights with the failure flag the host writes to the display (Virtual JTAG node of index 2). The text of each backend lives in `templates/`, with the real names and ports of the Memory entities.

### 3.1. Video

When the platform asks for video, the `TopSpec` carries the `VideoPlan` and `video_generics` writes the generics of timing, channel width and framebuffer ([board_video](board_video.md)). The top wires the generics of the entity to the `video` peripheral (section 3.2): `fb_width`, `fb_height`, `channel_bits`, `pixel_format`, `scale` and the timing. The clock plan gains the `pixel` output of the PLL and the `clk_pixel` signal, and the generic map of the SoC does not receive the generics of the plan.

### 3.2. External peripherals

Each entry of `peripherals` with an external `kind` (section 4.6 of [memory_map](memory_map.md)) becomes an instance of the `Peripherals` entity, labelled `inst_<name>`, wired to the pins of the board role and to an external bus of the SoC. Without an external peripheral the top gets nothing, and a peripheral the board omits (`need: optional`) has its read data and its interrupt tied to zero.

The contract with the SoC is the following.

| Item | Content |
| :--- | :--- |
| Generics | `ext_indices => EXT_INDICES`, `ext_irq_ids => EXT_IRQ_IDS` (the tables of the map package) and `ext_addr_width`, the largest word address width among the entities |
| Output ports | `o_ext_addr`, `o_ext_wdata`, `o_ext_byteena`, `o_ext_we` and `o_ext_re`, the latter and the one before it with one bit per peripheral |
| Input ports | `i_ext_rdata` (32 bits per peripheral) and `i_ext_irq` (one bit per peripheral) |
| Position | `<NAME>_EXT_POS`, from the map package, picks the slice of each peripheral |

The instance wires `i_clk` to the core clock and `i_rst` to the SoC reset, and the frequency generics receive the core clock in hertz. The fields of the kind (for example `phy_addr`, `cs_count`, `three_wire`, `opt_flow_control`, `sample_rate`) become generics with the same name as the field, and only the fields written in the platform enter the `generic map`. The types of the fields and the literal of each one are in section 4.7 of [memory_map](memory_map.md).

| Entity | Pins |
| :--- | :--- |
| `ps2_keyboard`, `ps2_mouse_top` | `clk` and `dat` straight to the `inout` ports |
| `sd_spi` | MOSI on `cmd`, MISO on `dat(0)`, CS on `dat(3)`, and the other bits of `dat` at `'Z'` |
| `sd_native` | `cmd` and each bit of `dat` go out through `'Z'` with the enable of the entity |
| `eth_rgmii_mac` | `i_tx_clk` takes `clk_eth_tx` and `i_tx_clk_dly` takes `clk_eth_tx_dly` (or `clk_eth_tx` with `shifted_txc` false); `GTX_CLK`, `TXD` and `TX_CTL` leave directly, `RXC`, `RXD` and `RX_CTL` enter directly, and the MDIO leaves with enable |
| `lcd`, `usb_bridge`, `eth` (MDIO), `hdmi_tx` (I2C), `adxl345` (`mosi`) | Output with enable, `'Z'` when disabled, and a signal back with the read of the pin |
| `video` | Colors, `HS`, `VS`, `BLANK_N` and `SYNC_N` direct, the last two when the board has them. The `clk` pin of the DAC (`VGA_CLK` of the DE2-115) takes the inverted `clk_pixel`, which rises in the middle of the window of each data word |
| `i2c_master` | Open drain, `'0'` when the entity asks for low and `'Z'` otherwise |
| `audio` | The FPGA is the master of the codec clocks, and the inputs `i_bclk`, `i_adclrck` and `i_daclrck` stay at `'0'` |
| `hdmi_audio` | Four output lines (`o_mclk`, `o_sclk`, `o_lrclk`, `o_i2s0`), the entity being the I2S master |
| `uart` | `rx` and `tx` direct; without the `cts` pin the input is tied to `'0'`, and without `rts` the output is left open |
| `usb_bridge` | `dreq` and `dack` are optional: without them `i_otg_dreq` stays at `'0'` and `o_otg_dack` open |
| `adc128s022`, `ltc2308`, `ir_receiver`, `tv`, `spi` | Straight; the `cs_n` of the `spi` is sliced to the width of the board port |
| `wifi` | `gpio0` goes out as `'Z'` with the enable of the entity, with no read back. The SPI and UART pins are optional: with no pin, an output is left open and an input rests at its idle level (`cipo` and `rts` at `'0'`, `tx` at `'1'`) |
| `hdmi_tmds_tx` | `tmds` goes to `o_tmds_d` (three pairs, positive side) and `clk` to `o_tmds_clk`; the negative side comes from the differential pin assignment. Without the `hpd` pin the `i_hpd` input is `'0'`, monitor absent. The entity has no DDC, and the `scl` and `sda` of the connector are wired by a separate `i2c` peripheral, on the copy of the `i2c` role that the `instance` field points to |
| `mipi` | The top instantiates the DDR input register between the LVDS pins and the entity: `clk` goes to `i_mipi_clk` and to the clock of the register, and `d` to its data, which gives each lane the oldest bit (`i_mipi_early`) and the newest bit (`i_mipi_late`) of the pair. The `lanes` generic is the width of the pin `d` |

The `video` and the `hdmi_tx` receive `i_pixel_clk` from the `clk_pixel` signal, declared when the clock plan has the `pixel` output; without it (no source gives the frequency) the instance is left out with a warning. The `hdmi_tmds_tx` also receives `i_serial_clk` from the `clk_pixel_x5` signal, the clock of five times the pixel that the plan makes when a peripheral asks for it; without `pixel_x5` the instance is left out with a warning. The `max10_adc_shell` wires `i_adc_clk_10` to the `clk10` pin (`ADC_CLK_10`), and the IP of the core enters the project through [board_generate](board_generate.md). The timing generics of `ps2_keyboard` and `ps2_mouse_top` (`filter_cycles`, `inhibit_cycles`, `timeout_cycles` and, on the mouse, `init_timeout_cycles` and `packet_timeout_cycles`) count cycles and default to a 50 MHz clock, so the top rewrites them for the core clock, rounding up.

## 4. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_board_generate.py` | DE0-CV top content, latencies, pin ring, polarity and syntax accepted by GHDL |
| `tests/test_top_generics_and_clocks.py` | The cast of the window tables, the floor of 6 PLIC sources, switches and keys only with a window and the node of the merged PLL clock |
| `tests/test_sdram_split_top.py` | One controller for the instruction and data memories in the splits of 32 and 32, 48 and 16, 16 and 48 MiB, the `hold`, the reset, the `fetch` and the options a, b, c and d of the instruction memory |
| `tests/test_board_video_generate.py` | The video generics reach the `TopSpec` without changing the top |
| `tests/test_top_without_cache.py` | Without each cache its generics leave the top, the aligned fetch clock works without the cache and the NOR without `FLASH_CTRL` has its commands at zero |
| `tests/test_flash_storage.py` | The instruction memory storage follows its size, and the top takes the origin out of the addresses only when there is one |
| `tests/test_video_clocks.py` | The pixel clock and the inverted clock on the DAC pin |
| `tests/test_external_top.py` | The instance and the pins of each external kind, the open drain, the `'Z'` and what is left out of the top, the idle pins of the `wifi`, the DDR register and the `lanes` of the `mipi`, the `hdmi_tmds` output with the `hpd`, the serial clock and the separate DDC, and the `.sdc` constraints of the three |
| `tests/test_eth_rgmii.py` | The RGMII MAC instance, the two PLL clocks and the Ethernet `.sdc` |
| `tests/test_data_memories.py` | The limits of several data memories, the two decoders, the arbiters and the bridges in the top, the windows and the refusal of the host access |
| `tests/test_data_free_base.py` | The free base of the data memories, the free order, the hole in the decoder, the specs and the header of the loose memories, the contiguous project without new keys and the map of `platform show` |
| `tests/test_sram_memories.py` | The SRAM subsystem, the split of the chip, the access of the host, the write of the program and `memory_support` |
| `tests/test_instruction_memories.py` | The limits of several instruction memories, the decoder and the faces in the top, the windows, the fit and the images |
| `tests/test_onchip_first.py` | The first memory inside the core: the direct window, the packages, the top, the FLASH controller and the SDRAM without cache |
| `tests/test_io_blocks.py` | The LED, switch, key and display blocks reach the pins without the role in `io` |
| `tests/test_debug_wiring.py` | JTAG, trace and trace windows go from `platform.yaml` to the top |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

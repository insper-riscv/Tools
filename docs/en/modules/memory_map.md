# `memory_map`

🌐 [Português](../../pt-br/modules/memory_map.md) · [English](memory_map.md)

Checks that every hand-written copy of a platform's memory map agrees. The map (region bases and sizes, the words the boot memory reserves at the top of the data memory, the boot entry points, the peripheral windows) is needed in many files: linker flags, boot memory, C runtime, VHDL, Quartus IPs, the project's `config.yaml`. Each copy is only noticed when it disagrees on the board. One YAML file, the platform, is the source of truth; this module reads each copy and reports every disagreement.

What left this module has a page of its own: [`memory_choice`](memory_choice.md) (memories, caches and banks), [`core_map`](core_map.md) (core and `-march`), [`interrupt_map`](interrupt_map.md) (PLIC, CLINT and timers), [`sdram_clock`](sdram_clock.md) (clocks), [`runtime_map`](runtime_map.md) (C++ and FreeRTOS) and [`config_package`](config_package.md) (the `config_pkg`).

## 1. Configuration

No `config.yaml` section: the platform file is self-describing and is passed with `--platform`.

```yaml
memory:                       # the map itself: three blocks of fixed names
  boot:
    base: 0x0
    size: 2K
  instructions:
    - type: onchip
      base: 0x800
      size: 30K
  data:
    - type: onchip
      base: 0x8000
      size: 160K
reserved:                     # words at the top of the data
  stdout:
    base: 0x2FBE0
    size: 1K+8
  tohost:
    base: 0x2FFF0
    size: 16
boot:
  entry: 0x800
  wait_restart: 0x100
peripherals:                  # one block per name, in the order of the indexes
  GPIO:
    base: 0xA0000000
    size: 64
checks:                       # where each copy lives
  - name: config ram base
    file: tools/riscv_build/config.yaml      # relative to --root
    yaml: memory.data_base                     # dotted path, or:
    expect: DATA.base
  - name: specs ram size
    file: rv-fpga.specs
    pattern: '--defsym=__ram_size=(\S+)'      # one capture group
    expect: DATA.size - (DATA.end - stdout.base)
```

- **Symbols** in `expect`: `<REGION>.base|size|end|words`, `<reserved>.base|size|end`, `boot.entry|wait_restart`, `<PERIPHERAL>.base|size|window|index`.
- **Numbers** accept hexadecimal, decimal, VHDL-based (`16#800#`), suffixes (`30K`, `0x800u`) and `+ - * /` (exact division), plus `log2()` (exact) and `clog2()` (rounded up, for address widths).
- A check whose pattern matches nothing **fails** ("the copy moved"); `optional: true` skips a file that is absent, and the command names each skipped check in a `SKIPPED` line. With `--require-optional-checks` the absent file fails, for the CI of the repository that holds the files. A pattern with several matches must agree at every match.
- Before the copies are read the map itself is validated: no address is negative, every size of a region and of a reserved word is positive, regions and reserved words do not overlap, reserved words sit inside a data region, `boot.entry` is in an executable region, `boot.wait_restart` is in the first region, the window of each peripheral is aligned, fits the space and overlaps neither another window nor a region, and the BOOT_MEMORY, the instruction memory and the data memory are in order (see section 4).

## 2. Generating the files of the map

The same YAML can say, in the `generate` section, which files come out of it, so no copy of the map has to be written by hand.

| Key | Generated file | Content |
| :--- | :--- | :--- |
| `specs` | GCC specs file | The linker flags: `__flash`, `__flash_size`, `__ram`, `__ram_size` and `rv32_wait_restart`. The data memory of the linker ends where the reserved word `data_limit` begins; with `cxx: true` the file also links the C++ objects (see "C++ on the platform" below) |
| `boot_ld` | Boot memory linker script | The `boot_memory` memory in the first region and the `RESET_RESERVED` from `boot.wait_restart` |
| `runtime` | Runtime header (`.h`, also included by `.S`) | `RV_DATA_END` (end of the `data` region), `RV32_TOHOST_ADDR`, `RV32_FROMHOST_ADDR` and `RV32_STDOUT_BASE`, from the `reserved` ranges the map has, `RV32_BOOT_ENTRY` (where the boot memory jumps) and `RV32_<NAME>_BASE` for each peripheral; the runtime in C and assembly (`_exit.c`, `stdio.c`, `boot_memory.S`, `spike_exit.S`) uses these names instead of hand-written addresses |
| `syscalls` | C file with the system calls of `libstdc++` | `getentropy`, `read`, `open` and `close`, each returning -1 with `errno = ENOSYS`. Valid only with `cxx: true` in some specs file, and it does not clash with `_exit.c` or `stdio.c` |
| `freertos` | Linker script, start-up code and `__atomic_*` calls of a FreeRTOS program | Section 2.2 |
| `config_pkg` | VHDL package of the constants of the platform | The `config_pkg` of section 1 of [`config_package`](config_package.md), next to the map package |
| `boot_config_h` | Header (`.h`, also included by `.S`) | One `RV_ISA_<EXTENSION>` per extension and extra of the `core` block (0 or 1), `RV_RVE` and `RV32_TEST_WAIT` (section 1.2 of [`core_map`](core_map.md)) |
| `platform_h` | Header of the test programs (`rv32_platform.h`) | Section 9.5 |
| `bank_specs` and `banks_h` | One specs per bank of the instruction memory and the header of the banks | Section 3 |
| `vhdl` | VHDL package | The constants `BOOT_MEMORY_BITS`, `BOOT_MEMORY_SIZE_BYTES`, `INSTR_BASE_KIB`, `INSTR_END_KIB`, `INSTR_STORAGE_BYTES`, `DATA_BASE_KIB`, `DATA_END_KIB`, `DATA_STORAGE_BYTES` and `DATA_LAST_PAGE`, the `MEM_INSTR_ON_BUS` and `MEM_DATA_ON_BUS` flags (from `generate.vhdl` or from the `memory` section), the cache constants of the `memory` section, `PERIPH_COUNT`, `STRICT_PERIPH`, the `PERIPH_BASES` and `PERIPH_MASKS` tables and, for each peripheral, `<NAME>_BASE` and `<NAME>_INDEX` |

```yaml
generate:
  specs: {path: runtime/rv-fpga.specs, instr: INSTR, data: DATA, data_limit: stdout}
  boot_ld: {path: runtime/boot_memory.ld}
  runtime: {path: runtime/memory_map.h, data: DATA}
  vhdl:
    path: rtl/map_pkg.vhd
    package: map_pkg
    instr: INSTR
    data: DATA
```

`DATA_STORAGE_BYTES` is the smallest power of two that covers the data memory size. `INSTR_STORAGE_BYTES` is the smallest power of two that covers from the origin of the storage to the end of the instruction memory. The origin depends on the base and on the size $T$ of the instruction memory, with $P$ the smallest power of two greater than or equal to $T$:

| Base | Origin |
| :--- | :--- |
| below $P$ | 0 |
| $P$ or above | the multiple of $P$ just below the base |

With an origin other than zero, the config gets `memory.instr_origin` and the generic `INSTR_STORAGE_ORIGIN_KIB` of the simulation top, and the images count from it. `DATA_LAST_PAGE` is bits 31:12 of the last 4 KiB page of the data memory.

The `specs` section and each entry of `bank_specs` accept two optional keys.

| Key | Effect |
| :--- | :--- |
| `march` | When true, adds the `-march` and the `-mabi` of the core to the file (section 1.1 of [`core_map`](core_map.md)). When absent, the file is the same as ever |
| `default_march` | The `-march` the GCC of the image assumes without the option, `rv32i` when left out |

Without `boot.wait_restart` the boot memory is the one of an application (section 1.2 of [`core_map`](core_map.md)). The specs file no longer carries `--defsym=rv32_wait_restart`, and the linker script of the boot memory pins no symbol, with `.text.reset` first and the rest right after it.

The limits of the VHDL package are the generics of the `core`, in KiB, so an address that is not a multiple of 1 KiB is an error. The map is validated before generating, and an inconsistent map generates nothing.

```bash
uv run riscv-tools --root <project> generate-memory-map --platform src/platform/platform.yaml
uv run riscv-tools --root <project> generate-memory-map --platform src/platform/platform.yaml --check
```

With `--check` nothing is written, and the command exits with status 1 when a file is missing or differs from what the map would generate. It needs no `--config`.

### 2.1. Names of the memories in the generated files

The constants and macros that the Tools write use `INSTR` for the instruction memory and `DATA` for the data memory, such as `INSTR_BASE_KIB` and `DATA_BASE_KIB`.

In the generated top, the ports and generics of the memories take the name that the instantiated entity declares, such as `o_imem_*`, `o_dmemd_*`, `i_dmemd_*`, `o_dmemi_*` and `i_dmemi_*` for the ports.

## 3. Reading the configuration from the map

 Each source of `interrupts.sources` that belongs to a single-instance peripheral (`UART`, `UART_JTAG`, `SWITCHES`, `KEYS` and `FLASH`) becomes `sim.parameters.<peripheral>_irq_id` (`memory_map/irq_lines.py`), passed only to a toplevel that declares the generic.
A project `config.yaml` declares `memory_map: <path of the platform.yaml>`, and the configuration loader replaces the keys the map fixes with the map's own: `isa.base`, `memory.boot_memory_base`, `boot_memory_words`, `instr_base`, `instr_words`, `data_base`, `data_words`, `tohost_addr`, `fromhost_addr`, `launch_addr` (from the `reserved.launch` word), `sim.env.TOHOST_ADDR`, `sim.env.STDOUT_ADDR` (the testbench reads the address from the environment) and, for the memories the `config.addr_widths` section of the map lists, `sim.parameters.<memory>_addr_width`. What the map fixes wins over what the file or its `extends` say, so no address or size is written twice.

The same `memory_map` gives, as defaults, `toolchain.specs` and `paths.boot_memory_linker_script`, read from the `generate` of the map: `generate.specs.path` or, when the config has `flash_image.bank` (in the file itself or in a base of its `extends`), the `bank_specs` entry whose `instr` is `BANK_<bank>_PAYLOAD`, and `generate.boot_ld.path`. These two apply only when the config does not write them, so a path written by hand still wins.

```yaml
config:
  instr: INSTR
  data: DATA
  addr_widths: [boot_memory, instr, data]
```

`platform sync` writes the values already replaced, so Tests and Certification do not need the `platform.yaml`.

## 4. The width of the physical address

### 4.1. The `address_bits` field

The top-level `address_bits` field of the `platform.yaml` is an integer up to `XLEN` (the `xlen` of the `core` block: 32 or 64) with the width of the physical address, with no fixed minimum, because the map only has to fit in $2^{\text{address\_bits}}$ bytes. When absent it is `XLEN`, that is, 32 on RV32 and 64 on RV64. A `xlen: 64` turns on `RV64` of the `config_pkg` and accepts up to 64 bits, including fewer than 64.

```yaml
address_bits: 24      # optional, XLEN by default
core: {xlen: 32, base: I, extensions: [M]}
peripherals:          # absolute base and size in bytes of registers
  UART: {base: 0xC00000, size: 16}
```

### 4.2. The window of each peripheral

The core only knows the BOOT_MEMORY, the instruction memory and the data memory, and every address outside them leaves through the external port. The interconnect decodes the peripherals from a table with one window per peripheral. The window is derived from the `size`.

$$ \text{window} = \max\left(16,\ 2^{\lceil \log_2 \text{size} \rceil}\right), \quad \text{peripheral } i \text{ answers when } (\text{address} \wedge \text{mask}_i) = \text{base}_i $$

The mask of a peripheral has the address bits above its window, so a 64 KiB peripheral with 32 address bits has the mask `0xFFFF0000`. There is no fixed peripheral window, no cap on the count and no slot identifier, and the position of a peripheral in `peripherals` is its `<NAME>_INDEX` in the tables.

### 4.3. Validations

Each validation is a `platform` problem before generation and in `check-memory-map`, with the field name and the cause in the message.

| Rule | Rejection condition |
| :--- | :--- |
| V-A1 | `address_bits` is not an integer or is outside 1 to 64 |
| V-A2 | `address_bits` greater than `XLEN` (32 with `xlen: 32`, 64 with `xlen: 64`), message "ADDR_BITS maior que XLEN" |
| V-A3 | A region (`base + size`) goes past $2^{\text{address\_bits}}$ bytes |
| V-A4 | The window of a peripheral goes past $2^{\text{address\_bits}}$ bytes |
| V-A5 | `address_bits` below `xlen` without `AccessFaults` in the core (an access above the window must raise an access fault) |
| V-A6 | `boot.entry` or `boot.wait_restart` outside $2^{\text{address\_bits}}$ |
| V-A7 | With `PRIV_PMP_ENTRIES` above 0, `address_bits` above 34 in RV32 or 56 in RV64 |
| V-M1 | The BOOT_MEMORY (the first region) does not start at address 0 |
| V-M2 | The BOOT_MEMORY ends after the start of the instruction memory |
| V-M3 | The instruction memory does not have a positive size |
| V-M4 | The instruction memory ends after the start of the data memory |
| V-M5 | The data memory does not have a positive size or goes past $2^{\text{address\_bits}}$ bytes |

V-A5 is only checked when the profile is resolved, which `generate-memory-map` and `check-memory-map` do whenever `address_bits` is below `xlen`. The V-M rules hold when the platform names the instruction and data regions in `generate.vhdl` or in `config`.

### 4.4. Peripherals by base and size

Each `peripherals` entry gives the absolute address `base` and the `size`, the bytes of registers of the peripheral. The `base` must be a multiple of the window.

```yaml
address_bits: 32
peripherals:
  DISPLAY:  {base: 0x80001000, size: 4}
  SWITCHES: {base: 0x80003000, size: 64}
  CLINT:    {base: 0xE0000000, size: 64K}
```

| Field | Meaning |
| :--- | :--- |
| `base` | Absolute address of the start of the window, aligned to its size |
| `size` | Bytes of registers. What is left of the window after them follows `strict_periph` |
| `id`, `offset`, `padding` | Refused with the migration message: the entry gives the `base` that the `id` used to give (`id: 5` becomes `base: 0xD0000000`) and the `size` |

| Rule | Rejection condition |
| :--- | :--- |
| V-P1 | The entry lacks `base` or `size`, the `size` is not positive, or it has `id`, `offset` or `padding` |
| V-P2 | The `base` is not a multiple of the window |
| V-P4 | Two peripheral windows overlap |
| V-P5 | The window of a peripheral overlaps a region |
| V-P6 | The top-level `periph_window` field, or `ext_base` or `periph_base` of `generate.vhdl`, which the core no longer knows |
| V-P7 | The `kind` of a peripheral is not one of the registry (`timer`, `gpio`, `seg_display` and the external ones of section 4.6) |
| V-P8 | A timer has a `size` under 32 bytes |
| V-P9 | A peripheral name is not a VHDL identifier, or repeats in upper case |
| V-P10 | A timer is pinned to a fixed line of the SoC (1, 2, 3, 4 or 6) |
| V-S1 | The `strict_periph` key, when given, is not a boolean |

The `strict_periph` key of the platform, true when absent, is a policy of the interconnect: when on, an access to what is left of the window after the `size` ends with an error, and with `strict_periph: false` that access reads zero and ignores the write. It comes out as `STRICT_PERIPH` in the map package, not in the `config_pkg`.

The symbols of a peripheral in the `checks` are `<NAME>.base`, `<NAME>.size`, `<NAME>.window` and `<NAME>.index`. The map package gains, for each peripheral, `<NAME>_BASE` (of type `addr_st`) and `<NAME>_INDEX`, and the tables below.

| Constant | Type | Value |
| :--- | :--- | :--- |
| `PERIPH_COUNT` | natural | Number of `peripherals` entries |
| `STRICT_PERIPH` | boolean | The `strict_periph` key |
| `periph_addr_array_t` | type | `array (natural range <>) of addr_st` |
| `PERIPH_BASES` | `periph_addr_array_t(0 to PERIPH_COUNT - 1)` | The `base` of each peripheral, indexed by `<NAME>_INDEX` |
| `PERIPH_MASKS` | `periph_addr_array_t(0 to PERIPH_COUNT - 1)` | The window mask of each peripheral |

### 4.5. Blocks of the GPIO and of the display, with groups

A peripheral with `kind: gpio` or `kind: seg_display` is a block that gathers the pins of one or more roles of the board into groups, each group with its own register file. `size` is not written, because the window is derived from the groups.

```yaml
peripherals:
  LEDS:
    kind: gpio
    role: leds
    base: 0x80002000
    groups: solo
  KEYS:
    kind: gpio
    role: keys
    base: 0x80004000
    groups: [[0, 1], [2, 3]]
  DISPLAY:
    kind: seg_display
    base: 0x80005000
    groups: [[0, 1, 2, 3], [4, 5]]
```

| Field | Meaning |
| :--- | :--- |
| `kind` | `gpio` or `seg_display` |
| `role` or `roles` | Role of the pins (`leds`, `switches`, `keys`, `display`, `leds_green`, `gpio`, `ex_io`, `hsmc`); `roles: [a, b]` gathers the pins of `a` and then those of `b`. A `seg_display` shows only the role `display`, and a `gpio` with `role: display` has one pin per segment (7 per digit). The roles `gpio`, `ex_io` and `hsmc` have a free direction, and a role of several groups of signals numbers its pins in the order of the list (see [board_schema](board_schema.md)) |
| `base` | Base of the block, aligned to the window |
| `groups` | `solo` (a group per pin), `all` (one group with all), `pairs` or `trios` (groups of 2 or 3 consecutive pins, the last one may be smaller) or a list of lists of pin indexes |

The pins of a role are numbered from 0, and a pin that is in no group is off. Each group takes 64 bytes, so the block has $64 G$ bytes and the window is the smallest power of two that covers them, with at least 16 bytes. The number of pins and the polarity of each role come from the `io` of the `board.yaml` of each board in `boards`, and the `gpio` has the fixed direction of the role (output for `leds`, `leds_green` and `display`, input for `switches` and `keys`).

| Rule | Rejection condition |
| :--- | :--- |
| G-0 | A shortcut that needs the pins (`solo`, `pairs`, `trios`) without `boards` or without the catalog of boards |
| G-1 | A pin index at or above the number of pins of the roles on the board |
| G-2 | A repeated pin, in two groups or twice in the same one |
| G-3 | An empty group or one with more than 32 pins |
| G-4 | The board lacks one of the roles of the block |
| G-5 | `groups` that is neither a shortcut nor a list of lists of integers |
| G-6 | The boards of `boards` give the same block a different number of groups, and the window would differ |

The off pins come out as notes (`NOTE`) of `generate-memory-map`, and a `required` role of `io` whose blocks have no group at all comes out as a warning. The map package gains `<NAME>_BASE`, `<NAME>_INDEX` and the entries of the `PERIPH_BASES` and `PERIPH_MASKS` tables as for the other peripherals, and `memory_map.h` gains `RV32_<NAME>_G<k>_BASE`, the base plus $64k$ bytes.

The expansion banks are the `gpio` blocks whose `roles` is only `["gpio"]`, listed by `memory_map/board_gpio.py`; the top-level generator, the board checks and the board ports wire them to the external expansion pins of the board.

The key `generate.platform_h` writes the `rv32_platform.h` of the test programs from the platform: `RV_DATA_BASE`, `RV_DATA_END`, `RV32_STDOUT_BASE`, `RV32_TOHOST`, the `RV32_<NAME>_BASE` of each peripheral, the `RV32_<NAME>_G<k>_BASE`, the instruction memory banks, `RV32_TICK_CYCLES` and the macros `RVMODEL_HALT_PASS` and `RVMODEL_HALT_FAIL`.

### 4.6. External peripherals of `Peripherals`

An entry of `peripherals` with one of the external `kind` values is a peripheral of the `Peripherals` repository that the generated top of the board instantiates next to the SoC and wires to the pins of a role of the board (the `buses` section of `board.yaml`, see [board_schema](board_schema.md)). The registry of kinds (`memory_map/kinds.py`) is the only place that lists them.

```yaml
peripherals:
  KBD:
    kind: ps2
    device: keyboard
    base: 0x80007000
  MOUSE:
    kind: ps2
    device: mouse
    base: 0x80007100
  ADC0:
    kind: adc
    chip: ltc2308
    base: 0x80010000
    instance: 1
  SD:
    kind: sd_spi
    base: 0x80008000
    need: optional
```

| Kind | Entity | Board role | Minimum window | PLIC line | Own fields |
| :--- | :--- | :--- | ---: | :--- | :--- |
| `ps2` | `ps2_keyboard` or `ps2_mouse_top` | `ps2` | 16 or 32 bytes | yes | `device` (`keyboard` or `mouse`, default `keyboard`) and those of section 4.7 |
| `video` | `video` | `io.video` | 256 KiB | no | none |
| `sd_spi` | `sd_spi` | `sd` | 32 bytes | yes | section 4.7 |
| `sd_native` | `sd_native` | `sd` | 64 bytes | yes | section 4.7 |
| `ir` | `ir_receiver` | `ir` | 32 bytes | yes | section 4.7 |
| `lcd` | `lcd` | `lcd` | 32 bytes | yes | section 4.7 |
| `usb` | `usb_bridge` | `usb` | 64 bytes | yes | section 4.7 |
| `i2c` | `i2c_master` | `i2c` | 32 bytes | yes | section 4.7 |
| `audio` | `audio` | `audio` | 64 bytes | yes | section 4.7 |
| `eth` | `eth` (MII) or `eth_rgmii_mac` (RGMII) | `eth` | 256 bytes | yes | `mode` (`mii` or `rgmii`, default `mii`) and those of section 4.7 |
| `hdmi` | `hdmi_tx` | `hdmi` | 256 KiB | yes | section 4.7 |
| `hdmi_audio` | `hdmi_audio` | `hdmi_audio` | 64 bytes | yes | section 4.7 |
| `hdmi_tmds` | `hdmi_tmds_tx` | `hdmi_tmds` | 256 KiB | yes | section 4.7 |
| `uart` | `uart` | `serial` | 16 bytes | yes | section 4.7 |
| `tv` | `tv` | `tv` | 64 bytes | yes | section 4.7 |
| `adc` | `adc128s022`, `ltc2308` or `max10_adc_shell` | `adc` | 64, 64 or 128 bytes | yes | `chip` (required) and those of section 4.7 |
| `spi` | `spi` | `spi` | 32 bytes | yes | section 4.7 |
| `adxl345` | `adxl345` | `adxl345` | 32 bytes | yes | section 4.7 |
| `wifi` | `wifi` | `wifi` | 128 bytes | yes | section 4.7 |
| `mipi` | `mipi` | `mipi` | 64 bytes | yes | section 4.7 |

The minimum window is one word of 4 bytes for each address the entity decodes. The common fields are the following.

| Field | Meaning |
| :--- | :--- |
| `base` | Address of the window, aligned to it |
| `size` | Bytes of registers; when omitted it is the minimum window of the entity |
| `instance` | The copy of the board role the peripheral uses; when omitted, each peripheral of a role takes the least copy that no earlier one took, in the order of `peripherals` |
| `need` | `required` (default) or `optional`; with `optional`, a board without the role only gives a warning and the peripheral is left out of the top |

Each entity with an interrupt line gets a PLIC source by the same rule as the timers of section 1.2 of [`interrupt_map`](interrupt_map.md), either the source written in `interrupts.sources` or the least free number from 5, in the order of `peripherals`, counting the timers and the external peripherals together. The `video` has no line.

| Rule | Rejection condition |
| :--- | :--- |
| V-P11 | The `size` is smaller than the registers of the entity |
| V-P12 | The field that picks the entity (`device`, `chip`, `mode`) is missing or is not one of the values of the registry |
| V-P13 | Two peripherals take the same copy of the same role |
| V-P10 | A source of `interrupts.sources` pinned to a fixed line of the SoC (1, 2, 3, 4 or 6) |

A key the kind does not know, a field of the wrong type and a `need` that is neither `required` nor `optional` are refused when the platform is read. A board that lacks the role, the copy or the chip asked for is handled by `board_check` (V23).

| Output | Constants |
| :--- | :--- |
| VHDL package (`vhdl`) | Only with at least one external peripheral. `EXT_COUNT`, the tables `EXT_INDICES` (the index of each one in the window tables) and `EXT_IRQ_IDS` (the source of each one, 0 without a line or without a PLIC) and `<NAME>_EXT_POS`, the position of each one in the two tables |
| Runtime header (`runtime`) | `RV32_<NAME>_BASE` and, for those with a line, `RV32_IRQ_<NAME>` |
| Top of the board (`board generate`) | The instance of each peripheral and its pins, see [top_generator](top_generator.md) |

#### 4.6.1. Pins chosen by the platform

The optional field `pins` of an external peripheral says which signal of `pins.yaml` wires each pin of the entity. It takes precedence over the `buses` section of the board, pin by pin, and lets a board that lacks the role use the peripheral, as the UART on the expansion headers of the DE0-CV.

```yaml
peripherals:
  UART2:
    kind: uart
    base: 0x80009000
    pins:
      rx: "GPIO_0[0]"
      tx: "GPIO_0[1]"
```

| Aspect | Behavior |
| :--- | :--- |
| Value | One signal; a pin of several bits takes a group (`GPIO_0[3:0]`) or a list of signals, from bit 0 up |
| Pin not written | The one of the copy of the board role applies, when there is one |
| Copy of the role | Peripherals without `pins` take the copies first |
| Direction | An output needs an `out` or `inout` signal, an input needs `in` or `inout` and a bidirectional pin needs `inout` |
| Several boards | The signals must exist on every board of `boards` |
| `video` | Does not accept `pins`, since its pins come from `io.video` |

The console UART with `console: pins` stays on the pins of `console.uart`. The checks are the rules V26 to V28 of [board_check](board_check.md).

### 4.7. Fields of the kinds

Each field of a kind is the generic of the entity with the same name, and only the fields written in the platform enter the `generic map` of the top; the omitted ones keep the default of the entity. The field registry (`memory_map/kind_fields.py`) gives each one of these types, and reading the platform refuses a value that does not fit.

| Type | Accepted value | Literal in the `generic map` |
| :--- | :--- | :--- |
| `int` | An integer of at least the minimum of the field (0 for `natural`, 1 for `positive`) and at most the limit, when there is one | The number |
| `bool` | `true` or `false` | `true` or `false` |
| `choice` | One of the values of the field | The quoted string |
| `hex` | Hexadecimal digits, in a multiple of four | The quoted string |
| `addr7` | An integer from 0 to 127 | The 7-bit string |

A field that exists in only one entity of a kind (`rx_fifo_depth` of the PS/2 keyboard, `scan_hz` of `max10_adc_shell`) is refused when the `device`, the `chip` or the `mode` written is another one.

| Kind | Integer fields | Fields of another type |
| :--- | :--- | :--- |
| `ps2` | `filter_cycles`, `inhibit_cycles` and `timeout_cycles`; `rx_fifo_depth` (`keyboard` only); `init_timeout_cycles` and `packet_timeout_cycles` (`mouse` only) | none |
| `sd_spi` | `init_sclk_hz`, `rx_fifo_depth` and `tx_fifo_depth` | none |
| `sd_native` | `init_clk_hz`, `default_timeout` and `input_sync_stages` | none |
| `ir` | `tolerance_percent`, `glitch_us`, `timeout_us` and `fifo_depth` | `opt_raw` and `active_low` (`bool`) |
| `lcd` | `fifo_depth`, `setup_ns`, `pulse_ns`, `hold_ns`, `power_up_us`, `exec_us`, `exec_long_us` and `busy_timeout_us` | `opt_rw` and `auto_start` (`bool`) |
| `usb` | `setup_cycles`, `pulse_cycles` and `recovery_cycles`, from 0 to 255 | `int_active_low` (`bool`) |
| `i2c` | `scl_hz` | none |
| `audio` | `xck_hz`, `sample_rate`, `slot_bits`, `word_bits`, `tx_fifo_depth`, `rx_fifo_depth`, `tone_hz` and `tone_amp` | `opt_tone` and `auto_start` (`bool`) |
| `eth` | `phy_addr`, `mdc_hz`, `poll_cycles`, `tx_buffer_addr_bits`, `rx_buffer_addr_bits`, `rx_fifo_addr_bits`, `sync_stages` and `reset_cycles` | `shifted_txc` (`bool`, only `rgmii`) |
| `hdmi` | `fb_width`, `fb_height`, `scale`, `h_visible`, `h_front_porch`, `h_sync`, `h_back_porch`, `v_visible`, `v_front_porch`, `v_sync`, `v_back_porch`, `mode_id`, `pixel_clock_khz` and `scl_hz` | `pixel_format` (`choice`, `indexed` or `direct`); `h_sync_positive`, `v_sync_positive`, `opt_init`, `init_auto_start` and `int_active_low` (`bool`); `init_table` and `audio_init_table` (`hex`); `i2c_dev_addr` (`addr7`) |
| `hdmi_tmds` | `fb_width`, `fb_height`, `scale`, `h_visible`, `h_front_porch`, `h_sync`, `h_back_porch`, `v_visible`, `v_front_porch`, `v_sync`, `v_back_porch`, `mode_id` and `pixel_clock_khz` | `pixel_format` (`choice`, `indexed` or `direct`); `h_sync_positive` and `v_sync_positive` (`bool`) |
| `hdmi_audio` | `sample_rate`, `mclk_ratio`, `word_bits`, `tx_fifo_depth`, `tone_hz` and `tone_amp` | `opt_tone` and `auto_start` (`bool`) |
| `uart` | `baud_freq`, `baud_limit`, `rx_fifo_depth` and `tx_fifo_depth` | `opt_flow_control` (`bool`) |
| `tv` | `fb_width`, `fb_height`, `src_width`, `src_height` and `present_cycles` | `check_protection` (`bool`) |
| `adc` | `sclk_hz` (`adc128s022` and `ltc2308`); `channel_latency`, from 0 to 1 (`adc128s022` and `ltc2308`); `convst_ns`, `conversion_ns` and `acquisition_ns` (`ltc2308` only); `scan_hz` (`max10` only) | none |
| `spi` | `cs_count`, from 1 to 64; `word_width`, from 1 to 32; `reset_sclk_hz`, `rx_fifo_depth` and `tx_fifo_depth` | none |
| `adxl345` | `sclk_hz`, `sample_hz` and `cs_high_ns` | `three_wire` (`bool`) |
| `wifi` | `reset_pulse_ms`, `spi_reset_sclk_hz`, `spi_rx_fifo_depth`, `spi_tx_fifo_depth`, `uart_baud_freq`, `uart_baud_limit`, `uart_rx_fifo_depth` and `uart_tx_fifo_depth` | `run_at_reset` and `opt_flow_control` (`bool`) |
| `mipi` | `lanes`, from 1 to 4; `fb_line_bytes`, from 4 up (the entity wants a multiple of four); `fb_lines`; `default_dt`, from 0 to 63 | none |

The data width and word address width generics (`data_width`, `addr_width`) come from the registry and are not fields, and neither are the `master` of `audio` and the `gigabit` of `eth`, because the wiring of the top is that of the master `audio`, and the `gigabit` is the one that `eth_rgmii_mac` sets in its own MAC. The `video` has no fields, because its timing comes from the `io.video` block.

The `lanes` of the `mipi` is the number of bits of the pin `d` of the `mipi` role; when omitted the top uses the width of the pin, and written with another value both the generation and rule V24 of `check-boards` refuse it. The camera has its own I2C, but the `mipi` entity has no I2C pins, so the camera bus is a separate `i2c` peripheral that takes the copy of the `i2c` role wired to the `SCL` and `SDA` of the camera (field `instance`).

The `hdmi_tmds` has neither the sequencer fields of the ADV7513 (`init_*`, `i2c_*`, `int_active_low`) nor the core clock as a generic. The DDC channel of the connector (`SCL` and `SDA`) is also outside the entity, so the EDID is read through a separate `i2c` peripheral that takes the copy of the `i2c` role wired to those two pins (field `instance`).

Each field of an entry of `peripherals` is a `FieldSpec`, with `name`, `type`, `generic`, `group`, `choices`, `only` and the `limits` (`Limits`, with `minimum` and `maximum`); the properties `minimum` and `maximum` of the `FieldSpec` read the `limits`.

### 4.8. Trace windows

The trace components of the `soc` are windows of `peripherals` with fixed names, checked against the `DBG_TRACE*` parameters.

| Rule | Refuses |
| :--- | :--- |
| V-D1 | `DBG_TRACE` without `TRACE_ENCODER` or without the window of the chosen sink |
| V-D2 | A trace window without `DBG_TRACE` |
| V-D3 | A trace window smaller than 4 KiB |

## 5. Tests

| Test | What it verifies |
| :--- | :--- |
| `tests/test_memory_map.py::test_evaluate_number_notations` | Hex, VHDL-based, `K`, `u` suffix and arithmetic. |
| `tests/test_memory_map.py::test_evaluate_symbols_and_log2` | Symbols in expressions, `log2`/`clog2`, and `log2` rejecting non powers of two. |
| `tests/test_memory_map.py::test_evaluate_rejects_unknown_symbol_inexact_division_and_code` | Unknown symbols, inexact division and arbitrary code are rejected. |
| `tests/test_memory_map.py::test_symbols_flattens_regions_reserved_boot_and_peripherals` | The symbol table. |
| `tests/test_memory_map.py::test_the_reference_platform_is_consistent` | A consistent map has no problems. |
| `tests/test_memory_map.py::test_validate_platform_reports_an_inconsistent_map` | Overlaps, reserved outside the data memory, bad boot entries and peripheral ids. |
| `tests/test_memory_map.py::test_check_passes_when_every_copy_agrees` | Five copies in five formats agree. |
| `tests/test_memory_map.py::test_check_fails_when_one_copy_diverges` | Changing any one copy fails exactly its check. |
| `tests/test_memory_map.py::test_check_reports_every_divergent_match_of_one_pattern` | Each divergent match is reported. |
| `tests/test_memory_map.py::test_check_fails_when_a_copy_no_longer_matches_the_pattern` | A reformatted copy is noticed. |
| `tests/test_memory_map.py::test_check_fails_on_a_missing_file_unless_optional` | Missing file fails unless `optional`. |
| `tests/test_memory_map.py::test_check_stops_at_an_inconsistent_map` | No copy is read when the map itself is inconsistent. |
| `tests/test_memory_map.py::test_load_platform_rejects_a_non_mapping` | A non-mapping file is rejected. |
| `tests/test_memory_map.py::test_cmd_check_memory_map_exit_status` | The command prints OK, or exits 1 listing the mismatches. |
| `tests/test_memory_map.py::test_cmd_check_memory_map_names_a_skipped_check` | The command names a skipped check, and `--require-optional-checks` makes it fail. |
| `tests/test_config_from_platform.py` | The `memory` keys, the `tohost` and `stdout` environment and the address widths come from the map, and the map wins over the file and its `extends`. |
| `tests/test_groups.py` | The `gpio` and `seg_display` blocks: the size of 64 bytes per group for `solo`, `all`, `pairs`, `trios` and the explicit list, the off pins, `roles`, rules G-0 to G-6 against each board, the size that is not written, `RV32_<NAME>_G<k>_BASE` and the generated `rv32_platform.h`. |
| `tests/test_layout.py` | The `memory` block becomes the regions and the four choices, a repeated chip in the data is refused, the old keys (`regions`, `memory.rom`, `kind`, `exec`) are refused with the migration, and `on_bus` comes in both segments or in none. `tests/test_peripheral_offsets.py` proves that the order of the peripherals in the file is the order of the indexes. |
| `tests/test_peripheral_offsets.py` | The window derived from `size`, the `base`, `size`, `window` and `index` symbols, one rejection for each V-P1 to V-P5, the refusal of `id`, `offset` and `padding` with the migration message, the `PERIPH_BASES` and `PERIPH_MASKS` tables, V-S1 and `STRICT_PERIPH` in the map package. |
| `tests/test_address_bits.py` | The `address_bits` field, one rejection for each V-A1 to V-A6, the refusal of `periph_window` (V-P6), `resolve` with the `rv64` profiles, `--profile` and the new keys of `config.yaml`. |
| `tests/test_phase1_parameters.py` | The `C`, `Zilsd`, `Zclsd`, `Smepmp`, `Ztso` and `Sdtrig` rows, the profiles, V-A7 and the rules of the `DBG_*` parameters. |
| `tests/test_generate_memory_map.py` | The specs, the linker script and the VHDL package come out of the map; `--check` catches a missing or edited file; an address off a KiB, a peripheral window over a region and a removed key are rejected; the command writes and checks. |
## 6. Usage

```bash
uv run riscv-tools --root <project> check-memory-map --platform platforms/internal-mem.yaml
```

No `--config` needed. Exit status 1 and one `MISMATCH` line per disagreement when a copy diverges; meant for CI.

The assembled boot memory is measured apart, with the toolchain (see [boot_size.md](boot_size.md)).

```bash
uv run riscv-tools --root <project> check-boot-size --platform platforms/internal-mem.yaml
```

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

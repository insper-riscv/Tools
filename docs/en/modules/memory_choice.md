# `memory_choice`

🌐 [Português](../../pt-br/modules/memory_choice.md) · [English](memory_choice.md)

Chooses the memories and caches of the platform and splits them between instructions and data, with the banks of the instruction memory.

## 1. The instruction memory banks

The `instr_banks` section of the `platform.yaml` splits the instruction memory into banks, each holding an image in the format of [`flash_image`](flash_image.md), for the program update in the field. The section is optional: without `instr_banks.banks`, the program is linked in the whole instruction memory and the boot jumps to `boot.entry`. `platform apply` turns the banks on and off ([`app_api`](app_api.md)).

```yaml
instr_banks:
  region: INSTR
  banks:
    - {name: A, base: 0x1000,  size: 124K}
    - {name: B, base: 0x20000, size: 128K}
generate:
  bank_specs:
    - {path: runtime/bank-b.specs, instr: BANK_B_PAYLOAD, data: DATA, data_limit: stdout}
  banks_h: {path: runtime/instr_banks.h}
```

Each bank starts with a 256-byte header page, so its program is linked from `base + 256`. For the bank `A` the map gains the symbols `BANK_A.base|size|end|words` and `BANK_A_PAYLOAD.base|size|end|words` (the part after the header), which serve as `expect` in the checks and as `instr` in the specs sections.

| Key | Generated file | Content |
| :--- | :--- | :--- |
| `bank_specs` | List of GCC specs files, one per entry | Like `specs`, with `__flash` and `__flash_size` of the region chosen in `instr`, usually `BANK_<name>_PAYLOAD` |
| `banks_h` | Header (`.h`, also included by `.S`) | `RV32_IMAGE_MAGIC`, `RV32_IMAGE_HEADER_SIZE` and, for each bank, `RV32_BANK_<NAME>_BASE`, `_SIZE` and `_ENTRY` (where the program starts) |

The map refuses banks that are not aligned to the sector of the instruction memory ([app_api.md](app_api.md), section 3.2), that leave no room for a program after the header, that leave the region named in `instr_banks.region`, that overlap or that repeat a name.

## 2. The memories and caches of the platform

The `memory` section of the `platform.yaml` describes the three memories of the core in blocks with fixed names and picks four independent things per platform, and 9 of the 16 combinations are valid. `boot` is a single block (`base` 0, `size` and the optional `storage`). `instructions` and `data` are lists of segments. `instructions` takes several memories (section 2.6) and so does `data` (section 2.8). `boot` and `instructions` are executable and `data` is not, and the names of the regions in the package are fixed (`BOOT_MEMORY`, `INSTR` and `DATA`). The module `riscv_tools.memory_map.layout` reads the block.

The `INSTR` and `DATA` regions are the envelope of each list, the address range its segments occupy. With one segment, the envelope repeats `base`, `size` and `offset` as written. With several segments the envelope runs from the lowest `base` to the highest end, without `offset`, and the holes between the memories lie inside it (sections 7.6 and 7.8). `riscv_tools.memory_map.segments` computes it and refuses two segments that overlap. The loaded platform keeps both lists under the `_segments` key.

```yaml
memory:
  boot:
    base: 0x00000000
    size: 4K
    storage: lut         # optional: block (default) or lut
  instructions:
    - type: emulated
      base: 0x00001000
      size: 252K
      on_bus: true
      latency:
        first: 24
        next: 4
      sector_bytes: 4096
      cache:
        size_bits: 32768
  data:
    - type: sdram
      base: 0x40000000
      size: 64M
      on_bus: true
      cache:
        size_bits: 32768
```

| Segment field | Type | Meaning |
| :--- | :--- | :--- |
| `type` | `flash`, `sdram`, `sram`, `onchip` or `emulated` | What the memory is: a NOR chip, the SDRAM or the SRAM of the board, memory blocks of the FPGA, or FPGA blocks with the latency of a chip (`emulated`). `instructions` takes the five types and `data` takes all but `flash`, which the CPU does not write by an ordinary access |
| `base`, `size` | address and size | Where the segment sits. `size` is required and `base` is optional in every segment. The first of `instructions` starts where `boot` ends, and a `base` that leaves a hole there is refused; with the A and B banks the next 4 KiB sector is valid too and is the computed base. The first of `data`, when left out, starts at `0x40000000` or, if the instructions go past it, at the next MiB after them. The others, when left out, start where the one before in the list ends; written, `base` puts the memory wherever you want (sections 7.6 and 7.8) |
| `on_bus` | boolean | `false` is the memory read straight from the port of the CPU, without going through the bus, and `true` is the memory that the CPU reads through the bus (`MEM_INSTR_ON_BUS` and `MEM_DATA_ON_BUS`). `onchip` is `on_bus: false`, and `emulated`, `sdram`, `sram` and `flash` need `on_bus: true`. It is given in both segments or in none, and without it the choice comes from `--memory` |
| `offset` | bytes, multiple of 4096 | Only with `type: sdram` or `sram`: the byte of the chip where the segment starts (section 2.4) |
| `fetch` | boolean | Only in `data` on the bus, one memory or, in the first of several segments, for the whole side: the instruction port of the core also reaches the data memory, to execute code from it; the default is `false`. The `onchip` memory that is the only data memory and the `asic` target with a single memory do not take it |
| `latency` | `first` and `next` | Only in the `emulated` memory: cycles of the first access and of the following ones |
| `sector_bytes` | power of two | Erase sector of the emulated instruction memory |
| `storage` | `block` or `lut` | `emulated` or `onchip` memory only: where the FPGA keeps the content, in blocks of RAM (`block`, the default) or in logic, LUT or MLAB (`lut`). `boot` takes the same key. The limits of `lut` are in [top_generator](top_generator.md), section 2.6 |
| `cache` | `size_bits` and, only in `data`, `write_buffer`, `scratch_kib` and `scratch_base` | Present: the cache of the segment exists (instruction cache in `instructions`, data cache in `data`); `size_bits` is a power of two of at least 256. `write_buffer` is the write queue in words (0 to 16), and `scratch_kib` and `scratch_base` give the size in KiB and the address of an internal memory of the data cache, passed to the SoC by the generated top |

The old keys are refused with the migration: the `regions` list (the boot, instruction and data regions become `boot`, `instructions` and `data`, and `kind` and `exec` no longer exist), `memory.rom` and `memory.ram` (they become the segments, with `external` becoming `on_bus` and `backend` and `device` becoming `type`) and `memory.icache` and `memory.dcache` (they become the `cache` of the segment). A `peripherals` list is refused too: it is a mapping by name, in the order of the indexes.

The `instr_external` and `data_external` fields of `generate.vhdl` come from `on_bus`, and the two together with it are an error.

### 2.1. Generated constants

The VHDL package gains the constants below. `MEM_INSTR_ON_BUS` and `MEM_DATA_ON_BUS` say that the memory is reached through the bus, inside or outside the chip, and not through the direct port of the core. A cache only exists over a memory on the bus.

| Constant | Type | Value |
| :--- | :--- | :--- |
| `MEM_INSTR_ON_BUS` | boolean | `on_bus` of `instructions` |
| `MEM_DATA_ON_BUS` | boolean | `on_bus` of `data` |
| `MEM_L1I` | boolean | `instructions` has a `cache` |
| `MEM_L1D` | boolean | `data` has a `cache` |
| `MEM_L1I_SIZE_BITS` | positive | `cache.size_bits` of `instructions`, or 256 without the cache |
| `MEM_L1D_SIZE_BITS` | positive | `cache.size_bits` of `data`, or 256 without the cache |
| `MEM_L1I_WINDOW_BITS`, `MEM_L1D_WINDOW_BITS` | natural | Smallest width from 26 to 29 such that the instruction and data regions each fit one aligned window of $2^{\text{width}}$ bytes (26 is 64 MiB, 27 is 128 MiB), derived from the regions; both have the same value. With `ADDR_BITS` below 26, they are `ADDR_BITS` |

In the `config.yaml` the values arrive as `sim.parameters` named `INSTR_ON_BUS`, `DATA_ON_BUS`, `MEM_L1I`, `MEM_L1D`, `MEM_L1I_SIZE_BITS` and `MEM_L1D_SIZE_BITS`, and `CACHE_WINDOW_BITS` only when it is above 26, and the simulation top must declare the matching generics. Without `config.addr_widths` in the platform, the address widths come from the choice, and the `boot_memory` and each internal memory come out, since an external memory is a chip that the top sizes by itself. With `config.addr_widths` listed, the list wins.

### 2.2. Validation

| Rule | Condition | Result |
| :--- | :--- | :--- |
| V1 | `on_bus` in both segments or in none, and no unknown key | Error |
| V2 | `size_bits` is a power of two and at least 256 | Error |
| V3 | With any cache, the instruction and data regions each fit one aligned window of up to 512 MiB (the tag of the caches keeps the bits below the window) | Error |
| V9 | A platform with peripherals | Note |
| V10 | With any cache, `reserved.fromhost` exists and sits in the last 4 KiB page of the data memory, the one the cache skips | Error |
| V-C1 | A cache in `instructions` without `on_bus: true` (the instruction cache needs `MEM_INSTR_ON_BUS`) | Error |
| V-C2 | A cache in `data` without `on_bus: true` (the data cache needs `MEM_DATA_ON_BUS`) | Error |

Of the 16 combinations of `on_bus` and `cache` over the two segments, 9 are valid and 7 are refused by V-C1 and V-C2. The instruction memory on the bus without an instruction cache is valid. The note comes out as `NOTE` on the standard error of `generate-memory-map`, and the errors stop the generation.

### 2.3. The `--memory` option

`--memory`, a global option of `riscv-tools`, replaces fields of the `memory` section without editing the platform, to run the same platform over the combinations. The value is a comma list of `key=value` pairs.

| Key | Values |
| :--- | :--- |
| `instr`, `data` | `int` or `ext` |
| `icache`, `dcache` | `on`, `off` or a size in bits, which turns the cache on |

A key that is not named keeps the choice of the platform, and a platform without the `memory` section needs the four keys. `on` without a size uses the `size_bits` of the platform, or 4096 if it has none. A malformed value is rejected before anything runs.

```bash
uv run riscv-tools --root <project> --memory instr=ext,data=int,icache=on,dcache=off generate-memory-map --platform src/platform/platform.yaml
```

### 2.4. Splitting a chip between instructions and data

A SDRAM chip serves the instruction memory and the data memory at the same time, and the platform chooses the size of each one: the split of 32 MiB and 32 MiB is one case, and 48 and 16 MiB, or 16 and 48 MiB, are others. The `offset` of each segment says at which byte of the chip it starts, and the module `riscv_tools.memory_choice.chip_split` derives the rest.

```yaml
memory:
  instructions:
    - {type: sdram, base: 0x00001000, size: 0x1FFF000, offset: 0x1000, on_bus: true}
  data:
    - {type: sdram, base: 0x40000000, size: 32M, offset: 32M, on_bus: true}
```

The byte of the chip of an address $A$ of the SoC is $\text{offset} + (A - \text{base})$. The generated top gets it without a subtraction whenever the offset is aligned.

| Quantity | Definition |
| :--- | :--- |
| `low_bits` ($w$) | Smallest $w$ such that $(\text{base} \bmod 2^w) + \text{size} \le 2^w$, the width of the low bits of the SoC address that walk the region |
| `delta` | $\text{offset} - (\text{base} \bmod 2^w)$ |
| aligned | `delta` is a non-negative multiple of $2^w$, the chip bits above $w$ hold the constant $\text{delta} / 2^w$ and there is no logic |
| not aligned | The chip address is `delta` added to the $w$ low bits, a constant adder, and the generation warns |

With the instruction memory in `[0x1000, 32 MiB)` and the data memory in `[0x40000000, +32 MiB)`, the instruction memory has 25 low bits and constant 0, and the data memory has 25 low bits and constant 1 (`offset` 32 MiB). With 48 and 16 MiB the instruction memory has 26 low bits and the data memory 24 low bits with constant 3. With 16 and 48 MiB the `offset` of the data memory, 16 MiB, is not a multiple of $2^{26}$, and the address of the data memory takes the adder.

Validation refuses an `offset` on a type other than `sdram` and `sram`, an `offset` or a size that is not a multiple of 4096, two regions in the same chip without `offset` in both, and two regions whose ranges of the chip overlap. Whether `offset` plus size fits the capacity of the chip is rule V10 of the board ([board_check](board_check.md)), and the sum of the regions is V2. Without the `offset` field the region keeps the address of the SoC, as before.

The constants package (`config_pkg`) and the `rv32_platform.h` header carry the split when the platform declares `offset` (sections 7.5 and 10.1). A `FLASH_CTRL` among the peripherals with the instruction memory in the SDRAM or the SRAM is refused, because the core neither erases nor programs those chips; the instruction memory of the SDRAM is only written through the debug port ([flash_load](flash_load.md)), and the platform has no PLIC line for it.

### 2.5. Constants of the split

| Constant | Value |
| :--- | :--- |
| `INSTR_WINDOW_KIB` | Size of the instruction region in KiB, the window that the region router covers |
| `<R>_CHIP_OFFSET` | `offset` of the instruction or data region (`<R>` is `INSTR` or `DATA`), in bytes |
| `<R>_CHIP_LOW_BITS` | The `low_bits` of the region |
| `<R>_CHIP_ALIGNED` | The region is aligned |
| `<R>_CHIP_HIGH` | The constant of the high bits, valid when aligned |

These constants only enter the `config_pkg` when the platform declares `offset`. The `rv32_platform.h` carries them as `RV_<R>_CHIP_OFFSET`, `RV_<R>_CHIP_LOW_BITS`, `RV_<R>_CHIP_HIGH` and `RV_INSTR_WINDOW_KIB`.

### 2.6. Several instruction memories

`instructions` may list several read-only memories. The first sits right after `boot`, and the others at any address above it, below the data memory. The core, the caches and the SoC keep seeing one instruction memory on the bus, up to the end of the highest memory, and the generated top puts a range decoder between the instruction port of the SoC and the memories ([top_generator](top_generator.md)).

```yaml
memory:
  boot: {base: 0x00000000, size: 4K}
  instructions:
    - type: flash          # boot, banks and cache
      size: 256K
      on_bus: true
      cache: {size_bits: 32768}
    - type: emulated       # computed base
      size: 64K
      on_bus: true
```

| Limit | Refusal |
| :--- | :--- |
| Types | On the bus, only `emulated`, `flash`, `sdram` and `sram`, with at most one of each chip; the emulated memory may repeat. Only the first one may be `onchip` |
| Bus | All with `on_bus: true`, except a first `onchip` one, with `on_bus: false`; `--memory instr=int` is refused |
| Addresses | Without overlap, below the data memory and in any order after the first; each base is a multiple of 1 KiB, each `size` is a multiple of 4 KiB and the whole set fits one aligned window of up to 512 MiB |
| SDRAM without `offset` | The chip sees the address of the map, so the segment must end within its capacity |
| Cache | Only in the first segment on the bus |
| Keys by type | `latency` and `sector_bytes` only in `emulated`, `offset` only in `sdram` and `sram` |
| Banks A and B | Whole inside the first segment |
| Target | An `asic` target has one instruction memory only |

The block RAM of each memory made of FPGA blocks counts separately in the fit, and the capacity of each chip is checked against its segment.

An address between two memories is in the instruction region and has no chip. It reads zero, without an access fault, and a write is dropped. A jump there fetches the zero word, which is an illegal instruction; it only raises an exception in a core with CSRs (Zicsr), and without them the core runs through it as if it did nothing. The specs file links the program only in the stretch without holes from the first memory, and what goes beyond needs a linker script of its own.

The boot jumps to the start of the first memory, and the FLASH controller (`FLASH_CTRL`) only commands the first memory on the bus. The derived configuration carries `memory.instr_first_end`, the first byte after the first memory, which bounds the writes at run time ([instruction_images](instruction_images.md)).

Each memory is a `Part`, with `index`, `kind`, `extent`, `latency`, `data` and `storage`. The `extent` (`Extent`) gathers `base`, `size` and `offset`, which the properties of the same names of the `Part` read.

### 2.7. The first memory inside the core

The first memory may sit in the blocks of the FPGA, read through the direct port of the core, with the others on the bus.

```yaml
memory:
  boot: {base: 0x00000000, size: 4K}
  instructions:
    - type: onchip         # program entry and menu
      size: 60K
      on_bus: false
    - type: sdram          # computed base: the end of the direct window
      size: 1M
      on_bus: true
      cache: {size_bits: 32768}
```

The core reads directly what is below the end of the BOOT_MEMORY of the `config_pkg`, which is a power of two. The direct window goes from zero to the first power of two that covers the BOOT_MEMORY and the first memory, and the following ones start at its end or later. The first one takes the whole window, even with a smaller `size`.

$$W = 2^{\lceil \log_2(\text{boot} + \text{first}) \rceil}$$

| Reader | BOOT_MEMORY | Instruction memory |
| :--- | :--- | :--- |
| Program (linker, headers, boot) | The `size` of `boot` | From the end of the boot to the end of the last memory |
| `config_pkg` and SoC | The window $W$ | From $W$ to the end of the last memory, on the bus |

The map package gains `DIRECT_MEMORY_SIZE_BYTES`, `DIRECT_MEMORY_BITS` and `DIRECT_MEMORY_END_KIB`, in this case only. The blocks of the direct memory take $W$ bytes. The data memory of the program, the stack and the constants follow the usual rules, and a misaligned access inside the direct window raises an exception, as in an internal instruction memory.

### 2.8. Several data memories

`data` may list several memories, each with a free `base`, like the instructions and the peripherals. The only addressing rule is that all the data memories sit above all the instruction memories (the core sees one instruction zone and one data zone). The core, the cache and the SoC keep seeing one data memory, from the lowest base to the highest end, and the generated top puts a range decoder between the data memory ports of the SoC and the memories ([top_generator](top_generator.md)). The size of the whole set does not have to be a power of two.

```yaml
memory:
  data:
    - type: sdram          # base, cache and fetch of the side
      base: 0x40000000
      size: 128M
      on_bus: true
      fetch: true
      cache: {size_bits: 32768}
    - type: sram           # base left out: follows the SDRAM; highest, so it holds tohost, fromhost, stdout and stack
      size: 2M
      on_bus: true
reserved:
  tohost: {base: 0x481FFFE8, size: 8}
```

With a higher `base` for the SRAM, what lies between the two is a hole. The example below, for the DE2-115, puts a data SDRAM at byte 0 of the chip and the SRAM higher up, with a 64 MiB hole between them.

```yaml
memory:
  data:
    - type: sdram
      base: 0x40000000
      size: 64K
      offset: 0
      on_bus: true
      cache: {size_bits: 32768}
    - type: sram
      base: 0x44000000     # hole from 0x40010000 to 0x44000000
      size: 64K
      on_bus: true
reserved:
  stdout:   {base: 0x4400FBE0, size: 1K+8}
  tohost:   {base: 0x4400FFE8, size: 8}
  fromhost: {base: 0x4400FFF0, size: 8}
```

| Limit | Refusal |
| :--- | :--- |
| Types | Only `emulated`, `onchip`, `sdram` and `sram`, with at most one `sdram` and one `sram`; `emulated` and `onchip` may repeat |
| Bus | All with `on_bus: true`, except `onchip`, written with `on_bus: false`; `--memory data=int` is refused |
| Addresses | Free `base` in any order, no overlap, a multiple of 1 KiB; each `size` is a multiple of 4 KiB, the set sits above the instructions and fits one aligned window of up to 512 MiB (the tag of the caches keeps the bits below the window) |
| `fetch` | Only in the first segment of the list, and it holds for the whole side |
| Cache | One for the whole side, in the first segment of the list that is not `onchip` |
| Keys by type | `latency` only in `emulated`, `offset` only in `sdram` and `sram`, no `sector_bytes` |
| Host words | `reserved.tohost`, `fromhost` and `stdout` in the memory of the highest address, where the stack also sits |
| Target | An `asic` target has one data memory only |

The capacity of each chip is checked against its segment, and the block RAM of each emulated memory counts separately in the fit. A SDRAM shared with the instructions declares `offset` in both segments, as in section 2.4. Without `offset`, byte 0 of the chip is the start of the range.

An `onchip` segment among several is a block of the FPGA behind the same decoder, with no wait cycles: it is not read through the direct port of the core, which exists only when the whole data memory sits inside it. The host reaches it through the memory editor, like an emulated memory.

The derived configuration carries `memory.data_segments`, the range and the path of the host to each memory ([ram_target](ram_target.md)), which `memory_map/host_map.py` works out from the platform.

#### 2.8.1. Holes

What lies between two data memories, inside the envelope of the data region, is a hole. An access to it always answers and never hangs the core, because the range decoder waits 3 cycles (`hole_wait`) and then returns zero. A write is discarded and reaches no memory, and there is no access fault. With the data cache on, the line read from a hole comes back zeroed, and a write to it stays in the cache line until the line is replaced, when the decoder drops it; until then a read of the same address returns the value written.

The hole belongs to the `DATA` region, so a peripheral or a `reserved` word inside it is refused (V-P5 and the rule of the host words). A host access over JTAG to a word in a hole is refused with the message that no memory holds it.

When the memories sit at contiguous addresses in the order of the list, the generated top, the specs file and the header come out as they always did, with no new key.

#### 2.8.2. Roles of the memories

With loose memories, each role follows a fixed rule.

| Role | Memory |
| :--- | :--- |
| `tohost`, `fromhost`, `stdout` and the stack | The one of the highest address, which is the last of the list when they are in order. The cache ignores the last 4 KiB page of the envelope, so `reserved.fromhost` sits in it |
| Data cache | The first of the list that is not `onchip` |
| `fetch` | The first of the list, for the whole side |
| Data memory of the program (`__ram` and `__ram_size` of the specs, `data_limit` included) | The chain of memories glued together that ends at the one of the highest address, with the stack at its top; without holes it is the whole data region |
| Memories outside that chain | Each has the symbols `__data<n>` and `__data<n>_size` in the specs (`--defsym`) and the macros `RV32_DATA<n>_BASE` and `RV32_DATA<n>_SIZE` in `rv32_platform.h`, `n` being the position in `memory.data` |

A program uses a memory outside its data memory through the symbols, for instance `extern char __data0[];` to put the WAD of a game in a separate SDRAM, or through a fixed address. The linker places no section in it.

#### 2.8.3. Map of each memory in the app

`platform show` carries in `resolved` the list `memories`, with the side, the position, the type, the `base`, the `end` and the `size_bytes` of each memory already computed, `holes`, the holes of each side, and `data_roles`, the position in `memory.data` of the memory that holds the host words and the stack (`host_words_and_stack`), the cache (`cache`) and the `fetch` ([app_api](app_api.md)).

### 2.9. The SRAM

The SRAM holds data, instructions or both, and as an instruction memory it serves alone or among several. The host writes and reads the chip over JTAG in every case, including when it is the only data memory. Without the instruction cache a fetch from the SRAM takes one more cycle per word.

| Rule | Specification |
| :--- | :--- |
| Split | With both sides in the SRAM, each segment declares `offset`, the byte of the chip where it starts; the two do not overlap |
| Values | `offset` and `size` multiples of 4 KiB, ending inside the chip of the board |
| Cache | Instructions in the SRAM work with and without the instruction cache. Without it, as the controller only changes the read word on the edge of the advance, a register of the top delivers the data to the fetch one cycle later |
| `fetch` | With the data in the SRAM, the first data segment may turn `fetch` on |

```yaml
memory:
  instructions:
    - {type: sram, size: 1M, offset: 0, on_bus: true,
       cache: {size_bits: 32768}}
  data:
    - {type: sram, base: 0x40000000, size: 1M, offset: 1M, on_bus: true,
       cache: {size_bits: 32768}}
```

With instructions in the SRAM, the derived configuration carries `memory.sram_code` (range in the map, byte of the chip and instance of the port), through which the program is written ([rom_writer](rom_writer.md)), also derived by `memory_map/host_map.py`.

## 3. Tests

| Test | What it verifies |
| :--- | :--- |
| `tests/test_memory_choice.py` | The `memory` section and the `--memory` option generate the 9 valid combinations as 9 different packages and refuse the 7 invalid ones, the constants and the simulation parameters come from the choice, and the rules of section 2.2 fail with a clear message. |
| `tests/test_chip_split.py` | The `offset` of the splits of 32 and 32, 48 and 16, 16 and 48 MiB, the overlap and the missing `offset` in the same chip, `FLASH_CTRL` over the instruction memory of the SDRAM, `data` without `flash` and with the other types, `instructions` with the five, the `on_bus` of each type, `fetch`, the constants of the header and the window table of the host |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

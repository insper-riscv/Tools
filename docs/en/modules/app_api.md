# `app_api`

The JSON interface the PlatformApp uses. The app collects choices and the Tools validate, derive and write, so the app holds no rule of the platform.

## 1. Common rules

| Item | Rule |
| :--- | :--- |
| Output | One JSON document on `stdout`; what the steps print goes to `stderr` |
| Exit status | `0` with `ok` true, `1` with `ok` false, `2` with an invalid command line |
| Envelope | `schema_version` 1, `command`, `tools_version`, `ok`, `data`, `problems` and, on failure, `error` with `code` and `message` |
| Finding | `severity` (`error`, `warning` or `note`), `code`, `message` and `path` in the platform document |
| `error.code` | `invalid_request`, `unsupported_schema`, `invalid_spec`, `invalid_platform`, `check_failed`, `generation_failed`, `git_failed`, `base_missing`, `exists`, `not_found`, `unknown_board` or `stale_revision` |
| Addresses | As in the file, as `0x` text; `*_bytes` fields are numbers |

## 2. Commands

| Command | Effect |
| :--- | :--- |
| `describe [--base DIR] [--board BOARD]` | Boards, targets, limits (among them `onchip_first_with_bus`, the first instruction memory inside the core with the others on the bus), profiles, peripherals and field types of the local base, or of the project of `--root`; `--board` adds the pins and notes |
| `base status [--base DIR] [--no-remote]` | Commits of the local copy and whether a newer one exists |
| `base fetch [--base DIR] [--source URL]` | Downloads a new local copy |
| `base update [--base DIR]` | Downloads beside and swaps at the end, so a failure keeps the old copy |
| `new-project --spec FILE` | Creates the project of a document of choices ([new_project.md](new_project.md)) |
| `platform show --platform FILE` | The platform document, its revision and what it resolves to |
| `platform check --platform FILE` | Map, board rules and the board top rendered in memory |
| `platform apply --platform FILE --changes FILE [--dry-run] [--generate]` | Changes the platform keeping its comments; the files are swapped only after all are written |
| `project migrate --dir FOLDER --board BOARD --to FOLDER [--base DIR] [--dry-run]` | Creates the project of another board from one and lists the pending items ([migrate.md](migrate.md)) |
| `asic generate\|check --platform FILE` | The files and the netlist check of an ASIC platform ([asic.md](asic.md)) |

The folder of the local copy is `--base`, else `RISCV_TOOLS_BASE`, else `riscv-tools/base` in the cache folder of the user.

In `describe`, `profiles.valid` is a sample of valid profiles, up to 512: each base, each extension alone and spread combinations, in the order of the matrix. With the bit manipulation the matrix has more than a hundred thousand profiles, and `new-project` and `platform check` accept any valid name, listed or not.

`describe` also reports what the `core` block takes besides the extensions.

| Field of `profiles` | Content |
| :--- | :--- |
| `extra_implies` | What each extra turns on, such as `C` with `Zca` |
| `riscv_profiles` | The profiles of `core.riscv_profile`, with the width, the base, the required extensions and the parameter values they accept |
| `parameters` | The parameters of `core.parameters`, with the type, the values, the default and the mark of those without hardware yet |

In `describe`, `limits.emulated_storage`, `limits.onchip_storage` and `limits.boot_storage` list where the base can keep an `emulated` memory, an `onchip` one and the BOOT_MEMORY: `block`, and also `lut` when its Memory provides the memory in logic and the instruction memory in logic. What each board accepts is checked by `platform check` and `platform apply`.

`describe` carries what is needed to choose the pins of a peripheral ([memory_map.md](memory_map.md), section 4.6.1).

| Field | Content |
| :--- | :--- |
| `limits.peripheral_pins` | True when the platform accepts `pins` |
| `peripheral_kinds[].pins` | By the value that picks the entity (empty when there is only one), each pin with `name`, `direction`, `accepts` (the signal directions that fit), `required`, `width` (0 when variable) and `when`, the field that turns it on |
| `boards[].buses` and `boards[].console.uart` | The signals the board gives by default |
| `boards[].pins[]`, with `--board` | `direction`, `io_standard`, `conflict`, `free` (expansion header), `header`, `header_index` (the number the GPIO blocks use) and `component`, the component of the board that occupies the signal |

### 2.1. The `new-project --spec` document

An unknown field is refused, and `null` counts as absent.

| Field | Value |
| :--- | :--- |
| `schema_version`, `name`, `target` | Required; `target` is `fpga`, `simulation` or `asic` |
| `board` | Board of the catalog |
| `software`, `generate` | Booleans, default `true` |
| `console` | `jtag` or `pins` |
| `profile` | Core profile |
| `instr`, `data` | Number of bytes or text such as `"64K"` |
| `icache_bits`, `dcache_bits` | Integers; `0` turns the cache off |
| `peripherals` | List of names, without repeats |

## 3. `platform apply`

The request has `schema_version`, `changes`, and optionally `revision`, `derive` and `resolve` (the `id`s of the pending items of a migration the request settles). The reply has the ones still open in `pending`, `platform show` returns them in `migration` and `platform check` repeats them in `problems` with the code `migration` ([migrate.md](migrate.md)). `describe` lists in `features` what exists beyond the initial contract (`project.migrate`).

| Operation | Effect |
| :--- | :--- |
| `set` | Writes `value` at the path, creating the missing mappings |
| `delete` | Removes what is at the path |
| `rename` | Changes the key to `to` without moving it |

A `base` of `auto` asks the Tools to pick the address. It applies to a whole block and also to the `base` field alone, and the file keeps the chosen address.

| Where `auto` is | Address written |
| :--- | :--- |
| Memory of `memory.instructions` or of `memory.data` | The one the memory would have without `base` |
| `CLINT` and `PLIC` | `0xE0000000` and `0xF0000000`, when free |
| Other peripherals | The first free and aligned window of the size of the block, from the first window after `0x80000000` |

With `derive`, what follows from the changes is updated, except what the request itself wrote.

| Change | Updates |
| :--- | :--- |
| Base or size of the data memory | The `reserved` words |
| Base or size of the instruction memory | `boot.entry` and the banks, when the platform has them |
| Banks turned on or off | What section 3.1 lists |
| Kind of the data memory | The `mem` clock (kept while a memory uses a chip) and the base of `config.yaml` |
| CLINT, PLIC, UART, CSRs or console | The interrupt extensions and the `interrupts` section |
| Video comes or goes | `io.video` |
| Console | The `stdio.c` of `config.yaml` |
| Board top | The `requires` of the component in `paths.yaml` |

The result is checked before writing. With an error nothing is written, and the findings are in the reply. The project files (`paths.yaml`, `config.yaml` and `runtime/boot_memory.S`) are only touched for platforms `new-project` created. A board platform without the `UART` peripheral is an error, since the top does not elaborate without the console UART.

### 3.1. Instruction memory banks A and B

A platform has banks while `instr_banks.banks` lists them, and `new-project` creates them for a board. That section is the only change a request needs to make.

| Request | Operation |
| :--- | :--- |
| Turn off | `{"op": "delete", "path": ["instr_banks", "banks"]}`, or the same on `["instr_banks"]` |
| Turn on | `{"op": "set", "path": ["instr_banks", "banks"], "value": "auto"}` |

The value `auto` becomes the banks A and B, side by side and in multiples of the sector (section 3.2), of the instruction memory as it is after all the changes. It applies even without `derive`, and a platform without a board refuses it. With `derive`, the switch updates the rest.

| Item | Without banks | With banks |
| :--- | :--- | :--- |
| `instr_banks` | Removed, if it only names the region | `region` and `banks` |
| `boot.entry` | Instruction memory base, where the boot jumps to | Instruction memory base |
| `generate.bank_specs` and `generate.banks_h` | Removed | One specs file per bank and the header, beside `generate.specs` |
| `config.yaml` | No `flash_image`, with the specs file that uses the whole instruction memory | `flash_image` on bank A, with its specs file |
| `runtime/boot_memory.S` | Does not include the banks header | Includes the banks header |

Bank files already generated stay on disk when the banks go. Nothing includes or checks them, and the next generation with banks rewrites them.

### 3.2. Sector of the banks

The base and the size of each bank are multiples of the sector of the first instruction memory. Only a memory that is erased before it is written needs 4 KiB sectors.

| First instruction memory | Sector |
| :--- | :--- |
| With `sector_bytes` written | The written value |
| `flash`, or a platform without `type` | 4 KiB |
| `onchip`, `sdram`, `sram` or `emulated` | 1 KiB |

Switching to a type with a larger sector recomputes the banks, even without a change of base or size.

## 4. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_app_api.py` | Editing with comments, derivations, writing, revision, local copy, `describe` documents and the refusals |
| `tests/test_bank_choice.py` | Banks turned off and on again in a created project, with the map generated and checked, the instruction memory size changing and the leftover files |

## 5. Memory support in `describe`

### 5.1. Fields that say what the base accepts

| Field | Content |
| :--- | :--- |
| `features` | What exists beyond the initial contract; `project.migrate` is the command `project migrate` ([migrate.md](migrate.md)) |
| `limits.bank_step_bytes` | The sector of the banks in a memory that is not erased (section 3.2) |
| `limits.peripheral_pins` | True when an external peripheral takes `pins` ([memory_map.md](memory_map.md), section 4.6.1) |
| `limits.emulated_storage` | `["block"]`, or `["block", "lut"]` when the Memory of the base provides the memory in logic |
| `limits.onchip_storage` | The same for the `onchip` memory, of instructions or of data, inside the core |
| `limits.boot_storage` | The same for the BOOT_MEMORY (`memory.boot.storage`) |
| `limits.onchip_first_with_bus` | True when the first instruction memory may be `onchip` with the others on the bus |
| `limits.data_free_base` | True: every memory of `memory.data` takes `base` (left out, it follows the one before) and may sit in any order, as long as it is above the instructions and does not overlap |
| `limits.data_holes` | True: what lies between two data memories is a hole that reads zero and drops the write ([memory_choice.md](memory_choice.md), section 2.8.1) |
| `boards[].memory_support` | The memory types of each side on a board (section 5.2) |

In `platform show`, `resolved` carries the computed map of each memory, so the app does not add sizes.

| Field of `resolved` | Content |
| :--- | :--- |
| `memories[]` | One per segment of `instructions` and of `data`, with `side`, `index` (the position in the list), `type`, `base` and `end` (`0x...` text), `size_bytes` and `on_bus` |
| `holes.instructions[]`, `holes.data[]` | The holes between the memories of each side, by address, with `base` and `size_bytes` |
| `data_roles.host_words_and_stack` | The position in `memory.data` of the memory of the highest address, which holds `tohost`, `fromhost`, `stdout` and the stack |
| `data_roles.cache`, `data_roles.fetch` | The position of the memory that declares the data cache (the first that is not `onchip`) and the one of `fetch` (`null` when off) |

With `derive`, changing the base or the size of a data memory moves the `reserved` words to the end of the memory of the highest address.

### 5.2. `memory_support`

Each board carries `memory_support`, with `instructions`, `data`, `boot`, `logic` and `shared_chips` (the chips both sides split, each with its `offset`). Each side has `max_memories` (null is no fixed limit) and the list `types`.

| Field of a type | Meaning |
| :--- | :--- |
| `type` | `emulated`, `onchip`, `flash`, `sdram` or `sram` |
| `max` | Most of this type on the side; null is no fixed limit |
| `alone` | Valid as the only memory of the side |
| `combined` | Valid among several memories of the side |
| `position` | `first` when, among several, it is only valid as the first; null otherwise |
| `cache` | The segment takes `cache`; false for `onchip`, which has no cache of its own |
| `needs_cache` | Null: no type requires a cache |
| `loader` | On instructions: `any` (written at any position), `first` (only as the first) or null |
| `host_access` | On data: `always` |
| `storage` | Where the FPGA can keep the type: `["block"]` on the chips of the board, and `["block", "lut"]` on `emulated` and `onchip` when `limits.onchip_storage` has `lut` |

JTAG does not reach an `emulated` or `onchip` data segment with `storage: lut`, and the `onchip` segments take `on_bus: false`.

| Field of `memory_support` | Meaning |
| :--- | :--- |
| `boot.storage` | Where the BOOT_MEMORY can be, `["block"]` or `["block", "lut"]` |
| `logic` | Null when the base has no memory in logic; otherwise what the board offers for it |
| `logic.mlab` | The family has MLAB (Cyclone V), so the memory with writes uses MLAB blocks; without it, registers |
| `logic.logic_unit`, `logic.logic_total` | The logic unit of the board (`alm` or `le`) and its total |
| `logic.writable_bytes_estimate` | Estimate of the bytes of memory with writes that fit in MLAB; the fit decides, and the cost of a memory is in [fit_estimate](fit_estimate.md) |
| `logic.first_instructions_loader` | True with MLAB, so the JTAG loader rewrites the first instruction memory in logic; false without MLAB, so it is two ROMs and the program only changes by generating the bitstream again |
| `logic.rom_from_bitstream` | True: the other instruction memories and the BOOT_MEMORY in logic only take their content from the bitstream |
| `logic.data_host_access` | False: JTAG does not reach the data memory in logic, so tests, `tohost`, load, dump and zero need `block` |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

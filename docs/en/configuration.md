# Configuration

🌐 [Português](../pt-br/configuration.md) · [English](configuration.md)

Commands that compile, simulate or use the board take `--config <path>`, the **consuming project's own** `config.yaml`; those that only read files (such as `check-tree`, `sources` and `generate-memory-map`) do not ask for it. This package never ships a specific project's values, only defaults.

## 1. How it's assembled

Each module ships a small set of built-in defaults. `riscv-tools` merges all of them together, then layers your project's `config.yaml` on top: your config.yaml always wins. A key with no sane cross-project default (a memory address, a path inside your repo) is `None` in the built-in defaults, meaning your `config.yaml` **must** set it: every such key is marked "**required**" below.

A config file can start from another one with `extends: <path>` (relative to the file that names it). The file is merged over its base with the same rules: a section present in both is merged key by key, and any other value (including a list) replaces the base's. A variant then only lists what differs, for example a simulation profile that changes `sim:` and keeps everything else. A chain that loops back is an error.

The top-level key `memory_map: <path to platform.yaml>`, relative to the file that names it, fills from the platform the addresses and sizes of `memory`, `isa.base`, `sim` parameters and, when the file does not write them, `toolchain.specs` and `paths.boot_memory_linker_script` (see [memory_map](modules/memory_map.md), section 8).

## 2. Reference

Your `config.yaml` is a nested YAML file with these top-level sections. Any key you omit falls back to the built-in default shown.

### 2.1. `toolchain:`

| Key | Default | Used by |
| :--- | :--- | :--- |
| `gcc` | `riscv32-unknown-elf-gcc` | `compiler`, `c_to_asm`, `boot_memory` |
| `objcopy` | `riscv32-unknown-elf-objcopy` | `compiler`, `boot_memory`, `certify`, `golden_generator` |
| `nm` | `riscv32-unknown-elf-nm` | `golden_generator` (`generate-golden`) |
| `cxx` | `false` | `compiler`: turns on C++ (see [compiler.md](modules/compiler.md#3-c)) |
| `gxx` | `gcc` with `g++` | `compiler`: the C++ driver |
| `cxx_options` | `[]` | `compiler`: flags for C++ sources only |
| `cflags` | `[]` | `compiler`: flags and `-D` for the C and assembly sources of every test (the test and `paths.sources`), such as `["-DCONFIG_X=1"]`. The C++ test takes `cxx_options`; the boot memory, `c-to-asm` and the NOR programmer do not get them |
| `libc` | `none` | `compiler`: the C library tests link against. `none` passes `-nostdlib`, so a project supplies what it needs (such as `malloc`) through `paths.syscalls`. `picolibc` passes `--specs=picolibc.specs` (and `-Wl,--no-gc-sections`, see [compiler.md](modules/compiler.md#2-c-library)) for a GCC configured with picolibc, such as the one Infra's `manual/GCC_SETUP.md` builds (and its `ci-elf` image carries) |
| `specs` | unset | `compiler`: path (relative to your project root) of a GCC specs file that describes your platform. It includes `picolibc.specs` and adds the memory map (`--defsym=__flash=...`, `__ram=...`) and the crt0 to use, so tests link against the toolchain's own crt0 and `picolibc.ld` and need no `crt0.S` or linker script of yours. Tests are then compiled as hosted programs (`main` may return), and `libc` is ignored. See [compiler.md](modules/compiler.md#5-platform-specs-file) |
| `libs_cache` | `build/libs` | `compiler`: folder (relative to the project root) of the `build-libs` cache, used without configuration when the machine has `libs-build` and its sources; `false` turns it off (see [libs_build.md](modules/libs_build.md)) |
| `threads` | automatic | `compiler`: the threading model of `libstdc++`, `single` or `posix`; without it, `posix` in a C++ test of FreeRTOS with the `pthread.h` of the port (see [libs_build.md](modules/libs_build.md)) |
| `libs_build` | `libs-build` | `compiler`: the library generator of the image |

### 2.2. `isa:`

| Key | Default | Used by |
| :--- | :--- | :--- |
| `base` | `i` | `compiler`, `c_to_asm`: the base ISA letter, always implied even when a test has no `RV32_EXT` header |
| `canonical_order` | `MAFDQLCBJTPVNH` | `compiler`, `c_to_asm`: the letter order a test's `RV32_EXT` extensions get sorted into (see [creating-a-c-test.md](creating-a-c-test.md#2-header-comments)) |

### 2.3. `paths:` (no generic default; paths inside YOUR repo)

`include_dir`, `build_dir`, `c_dir` and `asm_dir` are **required**; `crt0` and `linker_script` only without `toolchain.specs`; the others are optional.

| Key | Meaning |
| :--- | :--- |
| `include_dir` | Passed as `-I` to gcc: where your `rv32_test.h` lives |
| `include_dirs` | Optional list of folders (relative to the project root), each one a `-I` after `include_dir`, for the headers of a library the project builds. It applies to the test and to `paths.sources`, in C and in C++ |
| `crt0` | Path to your project's `crt0.S`, compiled+linked into every test. Leave it unset with `toolchain.specs`, which selects the toolchain's crt0 |
| `linker_script` | Path to your project's linker script. Leave it unset with `toolchain.specs`: the GCC driver then adds the toolchain's `picolibc.ld` |
| `sources` | List of source files (relative to the project root) compiled into every test: the platform's own parts of the runtime, such as the `_exit` the toolchain's crt0 ends in. Empty by default |
| `build_dir` | Where compiled artifacts (`.elf`/`.bin`/`.mif`/`.hex`/`manifest.json`) are written |
| `c_dir` | Directory holding one `<name>/src.c` folder per C test (see [creating-a-c-test.md](creating-a-c-test.md)) |
| `asm_dir` | Directory holding one `<name>/src.S` folder per assembly test (see [creating-an-asm-test.md](creating-an-asm-test.md)) |
| `boot_memory`, `boot_memory_linker_script` | Source and linker script of the boot memory of a project that splits it from the instruction memory (see [boot_memory](modules/boot_memory.md)) |
| `syscalls` | C file compiled into every test with the calls `libc: none` lacks |
| `golden_linker_script` | Linker script that links the test together with `boot_memory` into one ELF for Spike, when `emulator.sources` is not used |
| `nor_programmer` | Source of the NOR FLASH programmer (see [nor_program](modules/nor_program.md)) |

No `tests_real_dir`/`tests_sim_dir`/`golden_dir` split. Every test under `c_dir`/`asm_dir` builds for both `compile --emit mif` (real) and `--emit hex` (sim), regardless of kind, and a `RV32_TEST_KIND: memory` test's `results` are checked against golden.json the same way on both (see [creating-a-c-test.md](creating-a-c-test.md#4-unit-vs-memory-tests), where `memory` is `unit`, expanded, `tohost` PASS first, then the golden compare). A `memory` test's expected `{byte address: byte value}` map lives at `<name>/golden.json`, next to its `src.c`/`src.S`, not in a separate golden directory.

### 2.4. `quartus:`

| Key | Default | Used by |
| :--- | :--- | :--- |
| `jtag_device` | optional | `jtag`: the FPGA's own JTAG IDCODE string. The cable name (`USB-Blaster [...]`) is auto-detected live instead, since it drifts across reboots. Without it, the board is selected by the [`board`](modules/board.md) module |
| `board` | optional | `jtag`: board identifier or `auto`; applies when `jtag_device` is not set |
| `boards` | optional | `jtag`: list of boards that `auto` may take |
| `sdram_debug_instance` | `0` | `jtag`: index of the Virtual JTAG instance of the SDRAM debug port; a platform that also has the instruction memory loader gives the port another index |
| `sdram_debug_protocol` | `capabilities` | `jtag`: protocol of the SDRAM debug port; `memory-v0.6` for the master without `INFO` (see [`sdram_debug`](modules/sdram_debug.md)) |
| `project_dir` | **required** | `quartus_program`: path to the Quartus project directory |
| `project_name` | **required** | `quartus_program`: passed to `quartus_sh --flow compile` |
| `sof_file` | **required** | `quartus_program`: path (relative to `project_dir`) to the compiled `.sof`, passed to `quartus_pgm` |
| `instr_mif_target` | **required** | `quartus_program`: path (relative to `project_dir`) the instruction memory megafunction reads its `init_file` from at compile time |
| `boot_memory_mif_target` | optional | `program`: path (relative to `project_dir`) of the `init_file` of the BOOT_MEMORY; with `paths.boot_memory`, `program` builds the boot memory and embeds it |
| `generate` | optional | `program` and `run`: `platform`, `out` and, if needed, `boards_dir`, `chips_dir` and `accept_inferred_pins`; with it `program` runs the `board generate` of the platform before compiling, and `project_dir` points to the generated project under `out` |
| `stale_cache_dirs` | `[db, incremental_db, output_files, simulation]` | `quartus_program`: directories (relative to `project_dir`) deleted before every compile, since an instruction memory `init_file` isn't a tracked project source |
| `instr_mem_instances` | `[0]` | `rom_writer`: In-System Memory Content Editor instance index/indices of the instruction memory (a list; a project with more than one physical instruction memory copy, e.g. one per read port if a true dual-port memory isn't available, lists every one, all kept in sync on every write) |
| `instr_write_method` | `mem_edit` | `rom_writer`: `mem_edit` writes each instance through the In-System Memory Content Editor and needs the `fromhost` pulse afterwards; `jtag_loader` writes the single instruction memory copy through the [JTAG loader](modules/flash_loader.md) with the core halted and restarts it by itself; `nor_program` writes the NOR chip ([nor_program](modules/nor_program.md)); `sdram_debug` writes the instruction memory window in the SDRAM through [`flash_load`](modules/flash_load.md) and restarts the core by itself |
| `data_mem_instance` | `1` | `ram_zero`, `ram_dump`, `htif`: same, for the data memory |
| `instr_mem_names` | unset | `rom_writer`: names (the IP's `INSTANCE_NAME`, e.g. `[INST, INST_MEM]`) of the instruction memory instances; the host asks the board and turns each name into its current index. It wins over `instr_mem_instances` when both are set |
| `data_mem_name` | unset | `ram_zero`, `ram_dump`, `htif`: same, for the data memory (e.g. `DATA`); it wins over `data_mem_instance` |
| `data_backend` | `ismce` | `ram_zero`, `ram_dump`, `htif`: `ismce` (memory instance of the FPGA) or `sdram_debug` (SDRAM debug port, see [ram_target](modules/ram_target.md)) |
| `display_digits` | `6` | `display`: seven-segment digits of the board |
| `poll_interval_seconds` | `0.5` | `htif` / `orchestrator`: how often to poll `tohost` while waiting on a test |
| `program_wait_seconds` | `15` | `orchestrator`: how long to wait after a full reconfigure (fallback path only) before reading `tohost` |
| `default_timeout_seconds` | `15` | `compiler` / `orchestrator`: per-test timeout without the `RV32_TIMEOUT_S` header; `compile` writes it to the manifest |

### 2.5. `memory:` (no generic default; depends on your instruction and data memories)

| Key | Meaning |
| :--- | :--- |
| `data_base` | Base byte address of the data memory. Required, like `data_words`, `instr_base`, `instr_words` and `tohost_addr` |
| `tohost_addr` | Byte address of the HTIF `tohost` (8 bytes) |
| `fromhost_addr` | Byte address of `fromhost` (8 bytes), which the host writes to restart the core. Without the key, it is 8 bytes above `tohost` |
| `data_words` | Data memory depth in words: used to zero the whole memory and to validate a program's `.mif` |
| `instr_base` | Byte address the program image is linked at (0 for an instruction memory that starts at address 0). The `.mif`/`.hex` of a test linked above 0 gets `instr_base / 4` leading zero words, because the memory is addressed raw, without subtracting a base |
| `instr_origin` | Byte address that the first word of the instruction memory storage has (0 by default); the `memory_map` writes it when the instruction memory does not start right after the BOOT_MEMORY. The leading padding of the `.mif`/`.hex` becomes `(instr_base - instr_origin) / 4` words and the memory regions of Spike start there: an instruction memory behind the caches starts at its own base and has no padding |
| `instr_words` | Instruction memory depth in words: used to validate/format a program's `.mif` |
| `sdram_windows` | Optional. Map `INSTR` and `DATA`, each with `base`, `size` and `offset` (the window of each region in the SDRAM chip, see [`sdram_windows`](modules/sdram_windows.md)); it holds when the commands do not receive `--platform`. With `memory_map`, it comes from the platform when a region does not start at byte 0 of the chip. Without it the data memory is a window at byte 0 of the chip |
| `boot_memory_words` | Depth of the BOOT_MEMORY in words, for its `.mif` (`program`, and `sim` with `image: mif`) |
| `launch_addr` | Launch word that `load-data` writes last (see [ram_load](modules/ram_load.md)) |

### 2.6. `instr_banks:` and `flash_image:` (optional; platform with banks in the instruction memory)

`instr_banks.banks` comes from the `platform.yaml` (`instr_banks.banks`, see [`memory_map`](modules/memory_map.md)) and lists, for each bank, `name`, `base` and `size` in bytes. Nobody writes it by hand. `flash_image` chooses the bank the programs of the project run in, and `compile` packs each binary into the image of that bank before converting it to `.mif` or `.hex`.

| Key | Meaning |
| :--- | :--- |
| `flash_image.bank` | Name of the bank (from `instr_banks.banks`) the programs are linked for, with `rv-fpga-bank-<name>.specs` in `toolchain.specs` |
| `flash_image.version` | Version written to the image header (default 1) |

With `flash_image` the image starts at the base of the bank: the 256-byte header and then the program, which the linker places at `base + 256`. This is what the boot memory of a platform with banks requires to run the program (see [`flash_image`](modules/flash_image.md)). Without `flash_image`, `compile` delivers the binary as the linker produced it.

### 2.7. `emulator:`

| Key | Default | Used by |
| :--- | :--- | :--- |
| `spike_bin` | `spike` | `golden_generator`: name/path of the `spike` binary. It must keep its debug module away from address 0 (see [generating-a-golden.md](generating-a-golden.md#1-requirements)) |
| `timeout_s` | `60` | `golden_generator`: seconds for a test to write `tohost` before the generation fails; in `spike-run`, the limit of a test without the `RV32_TIMEOUT_S` header |
| `tohost_symbol` | `tohost` | `golden_generator`: the HTIF symbol Spike watches for a nonzero write. Standard convention; rarely needs overriding |
| `entry_symbol` | `_start` | `golden_generator`, `spike_run`: the symbol whose address Spike starts executing at. The usual `crt0` entry label; change it only if your boot code names it differently |
| `sources` | `[]` | `golden_generator`, `spike_run`, source files (relative to the project root) linked into the ELF Spike runs and not into the test's own image. For an image that ends in code living elsewhere on the hardware (a boot memory routine at a fixed address) needs a stand-in for it, plus the `tohost` and `fromhost` symbols Spike needs. With it empty, Spike runs the test's own image |
| `gcc_flags` | `[]` | `golden_generator`, `spike_run`: extra gcc arguments for that ELF, for example a `-D` that makes the specs file leave the hardware's fixed address out |

### 2.8. `sim:`

| Key | Default | Used by |
| :--- | :--- | :--- |
| `toplevel` | **required** | `sim_runner`: top-level VHDL entity name GHDL elaborates and cocotb attaches to |
| `vhdl_sources` | **required** without `targets` | `sim_runner`: list of VHDL source paths (relative to your project root), in dependency order |
| `targets`, `variant` | `[]`, `""` | `sim_runner`: components of the `provides` manifests whose files are the sources, in place of `vhdl_sources`, and their variant (see [sources](modules/sources.md)) |
| `config_pkg` | `""` | `sim_runner`: text of the `config_pkg` of the profile, written by `platform sync`, which replaces the `config_pkg.vhd` of the sources |
| `test_module` | **required** | `sim_runner`: your project's own cocotb test module (e.g. `sim.test_c_program`), which knows the DUT's actual signal hierarchy and polls `tohost`, the same convention `htif` uses for real hardware, just reading simulated signals directly instead of JTAG |
| `ghdl_std` | `08` | `sim_runner`, GHDL `--std=` value. VHDL-2008 (IEEE Std 1076-2008) by default, matching Quartus' own ceiling, since Quartus (even the latest, 25.1std) only accepts `VHDL93`/`VHDL_2008` for `VHDL_INPUT_VERSION`, `VHDL_2019` is rejected outright, so this keeps simulation and synthesis on the same dialect |
| `parameters` | `{}` | `sim_runner`, VHDL generics to set on `toplevel` at GHDL's run step, e.g. `{"INSTR_FILE": "{hex_path}"}` for a project whose sim-only instruction memory model loads its program image via a VHDL generic rather than reading `sim_runner`'s own `INSTR_HEX` env var. `"{hex_path}"` is substituted with each test's compiled `.hex` path; any other value is passed through as-is (e.g. a fixed memory-depth generic). Empty by default, as most toplevels need no generic overrides |
| `hex_format` | `words` | `compile --emit hex`, `sim`, `certify`: layout of the `.hex` a simulation loads. `words` is one 32-bit word per line with leading zero words for a program linked above address 0. `verilog` is what `objcopy -O verilog` writes (see [compiler.md](modules/compiler.md#6-hex-file-format)), so the memory model that loads it must handle `@<word address>` lines and four words per line |
| `image` | `hex` | `sim`: which image a simulation loads. `hex` reads `<build_dir>/sim/manifest.json` (from `compile --emit hex`). `mif` reads `<build_dir>/real/manifest.json` (from `compile --emit mif`), the same images the hardware loads, and also builds the boot memory's `.mif` |
| `ghdl_flags` | `[]` | `sim_runner`: extra GHDL arguments for the analyze, elaborate and run steps, e.g. `["-fsynopsys", "-fexplicit"]` for a vendor simulation library |
| `libraries` | `{}` | `sim_runner`: VHDL libraries analyzed once per `sim` run before `vhdl_sources`, as `{library: [files]}`, e.g. Quartus' `altera_mf` for a toplevel that instantiates its memory IP. Paths are relative to the project root, and `$VAR` or `${VAR}` is replaced from the environment (an unset variable is an error) |
| `run_files` | `{}` | `sim_runner`: files copied into each test's run directory before it runs, as `{file name: source}`, for a design that opens a file by a fixed name, e.g. an `altsyncram` `init_file`. The source takes the same templates as `parameters` |
| `env` | `{}` | `sim_runner`: extra environment variables for your cocotb test module, as `{name: template}`, with the same templates as `parameters` |
| `python_path` | `[]` | `sim_runner`: directories (relative to your project root) put on the module search path of the simulation, so `test_module` can live outside your project, for example in the platform repository a config `extends:` |

A parameter switched off (`false`) that the `toplevel` does not declare is not passed to GHDL; the others always are.

The templates of `parameters`, `run_files` and `env` are `{hex_path}` and `{mif_path}` (the test's image, for whichever `image` selects; the other is empty), and `{boot_memory_hex_path}` and `{boot_memory_mif_path}` (the boot memory's, the same for every test).

### 2.9. `act:` (only needed for `riscv-tools certify` and `certify-board`)

| Key | Default | Used by |
| :--- | :--- | :--- |
| `vendor_dir` | `vendor/riscv-arch-test` | `certify`: path to the vendored ACT4 framework |
| `target_config` | **required** | `certify`: the project's own ACT4 target config file |
| `extensions` | `I,M` | `certify`: comma-separated extension list passed to ACT4's own `make ... EXTENSIONS=` |
| `jobs` | `0` | `certify`: parallelism of ACT4's `make` (`0` lets ACT4 detect it) |
| `sim_parameters` | `{}` | `certify`: merged over `sim.parameters`, to size the memories for ACT4's larger images (for example `instr_addr_width`/`data_addr_width`) |
| `board_display` | `false` | `certify-board`: shows `AC` and the ELF number on the seven-segment display while the ELFs run, and keeps the first red LED lit after a failure |
| `data_base`, `boot_memory_bytes`, `sdram_base`, `flash_*`, `sdram_region_bytes`, `board_timeout_s`, `data_*` | depends on the platform | `certify` and `certify-board`, described in [certify.md](modules/certify.md#3-configuration) |

### 2.10. `orchestrator:` (optional)

| Key | Default | Used by |
| :--- | :--- | :--- |
| `interactive` | `[]` | `run`: names of manifest tests that wait for a host to talk to them. They would only time out inside a suite, so `run` skips them unless `--only` names them |
| `board_display` | `false` | `run`: shows the number of the running test (decimal, six digits) on the seven-segment display and keeps the first red LED lit once any test has failed |

### 2.11. `run_log:`

Where `run`, `sim`, `spike-run`, `certify` and `certify-board` keep their gitignored log history.

| Key | Default | Used by |
| :--- | :--- | :--- |
| `logs_dir` | `logs` | Path (relative to the project root) with one subdirectory per subcommand (`real`, `sim`, `spike`, `certification`, `certification-board`), each with `latest.log` and the earlier runs archived by start time. Add `logs/` to `.gitignore` |

## 3. Example

A minimal `config.yaml` covering every required key:

```yaml
toolchain:
  gcc: riscv32-unknown-elf-gcc
  objcopy: riscv32-unknown-elf-objcopy

paths:
  include_dir: tools/riscv_build/include
  crt0: tools/riscv_build/crt0.S
  linker_script: tools/riscv_build/link.ld
  build_dir: build
  c_dir: c
  asm_dir: asm

memory:
  data_base: 0x00000000
  data_words: 4096
  instr_base: 0x00000000
  instr_words: 8192
  tohost_addr: 0x00003FE8
  fromhost_addr: 0x00003FF0

quartus:
  jtag_device: "@1: 5CE(BA4|FA4) (0x02B050DD)"
  project_dir: ../Platform/build/de0-cv-de0-cv
  project_name: de0_cv_de0_cv
  sof_file: output_files/de0_cv_de0_cv.sof
  instr_mif_target: init.mif
```

Everything else (`isa.*`, `quartus.instr_mem_names`/`data_mem_name`/`instr_mem_instances`/`data_mem_instance`/`poll_interval_seconds`/`program_wait_seconds`/`default_timeout_seconds`, `emulator.*`) is optional: override only what doesn't match your setup.

`sim:` isn't in this minimal example at all: the real-hardware and golden-generation paths never touch it, so it's only needed once you actually use `sim_runner`/`riscv-tools sim`, at which point `toplevel`/`vhdl_sources`/`test_module` become required (see the Configuration reference above).

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../LICENSE).

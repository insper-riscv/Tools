# Options per command

🌐 [Português](../pt-br/command-options.md) · [English](command-options.md)

This document is generated from the argument parser of `riscv-tools`, and the test `tests/test_options_reference.py` checks that it is up to date. The text of each option is the one of `--help`. To regenerate, run `UPDATE_OPTIONS_REFERENCE=1 uv run pytest tests/test_options_reference.py`.

## 1. Global options

| Option | Value | Description |
| :--- | :--- | :--- |
| `-V, --version` |  | Print the installed version of riscv-tools and exit |
| `--config` | `CONFIG` | Path to the consuming project's config.yaml (not needed by: asic, base, board, build-libs, calibrate, check-boards, check-boot-size, check-fit, check-guides, check-memory-map, check-multilib, check-names, check-paths, check-tree, check-vhdl-style, debug, debug-semihosting, describe, extensions, flash-image, generate-config-pkg, generate-memory-map, ipxact, new-project, platform, profiles, project, sources, trace, trace-compare, vhdl-files, vhdl-sort, vsg-config, vsg-rules; `flash-image send` needs it) |
| `--root` | `ROOT` | Consuming project's root dir (default: cwd) |
| `--profile` | `PROFILE` | Profile (rv32im, rv32em_zicsr, ...) in place of the one the `core` block of the platform.yaml stands for, whose extensions outside the specification stay; it sets the base ISA, the generics of the simulation and the generated VHDL package |
| `--memory` | `MEMORY` | Memories and caches in place of the ones of the platform: a comma list such as instr=ext,data=int,icache=on,dcache=4096 (instr, the instructions, and data take int or ext; icache and dcache take on, off or a size in bits) |
| `--board` | `SELECT_BOARD` | Board to use, in place of the `board:` of the platform (RISCV_TOOLS_BOARD) |
| `--board-id` | `SELECT_BOARD_ID` | Entry of the host inventory to use (RISCV_TOOLS_BOARD_ID) |
| `--cable` | `SELECT_CABLE` | Force the JTAG cable name; the IDCODE is still checked (RISCV_TOOLS_CABLE) |
| `-v, --verbose` |  | Show diagnostics on stderr (twice for debug), such as the external programs that run |
| `-q, --quiet` |  | Show only errors on stderr |

## 2. Commands

### 2.1. `compile`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--emit` | `mif` `hex` `asm` |  |
| `--manifest` | `MANIFEST` | Full path override for the combined manifest.json (default: <build_dir>/real/manifest.json with --emit mif, <build_dir>/sim/manifest.json with --emit hex; asm writes none) |
| `--only` | `NAME[,NAME...]` | Only build these test(s) (by folder name), instead of every test, repeatable, and/or comma-separated in one use. The manifest.json written then lists just these tests. |
| `--manifest-per-test` | `MANIFEST_PER_TEST` | Full path template containing "{name}" (e.g. "some/dir/{name}.json"), if given, also writes each test's own manifest entry to its own file |

### 2.2. `generate-header`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--out` | `OUT` | Output path (default: <paths.include_dir>/rv32_test.h) |

### 2.3. `generate-golden`

| Option | Value | Description |
| :--- | :--- | :--- |
| `elf` | `ELF` |  |
| `--march` | `MARCH` | e.g. rv32im |
| `--symbol` | `SYMBOL` | Data symbol to snapshot (e.g. a C global), its address and size are resolved automatically via `nm -S`, instead of --start/--end. Mutually exclusive with --start/--end. |
| `--start` | `START` | First byte address to snapshot (hex or decimal) |
| `--end` | `END` | One past the last byte address to snapshot (hex or decimal) |
| `--word-bytes` | `4` `8` | Write one entry per word instead of one per byte: the address of the word's first byte maps to its 4 (32 bits) or 8 (64 bits) bytes joined little-endian. --start must be a multiple of it and the range is rounded up to whole words. |
| `--out` | `OUT` | Where to write the golden .json |

### 2.4. `write-instr`

| Option | Value | Description |
| :--- | :--- | :--- |
| `mif` | `MIF` |  |

### 2.5. `zero-data`

-

### 2.6. `dump-data`

| Option | Value | Description |
| :--- | :--- | :--- |
| `out` | `OUT` |  |
| `--start-word` | `START_WORD` | first word offset to dump from the base of the data memory (with --words) |
| `--words` | `WORDS` | how many words to dump; required when the data memory is in the SDRAM |
| `--region` | `{INSTR,DATA}` | dump a region that sits in the SDRAM instead of the data memory instance; out ending in .bin is written as bytes, else as a .mif |
| `--range` | `ADDRESS:LENGTH` | with --region = byte address and length in bytes of the part to read (for example 0x41FFF000:0x1000) |
| `--full` |  | with --region: read the whole region (uses the burst of the debug port) |
| `--platform` | `PLATFORM` | with --region: platform YAML (relative to --root) that gives the windows of the SDRAM, in place of memory.sdram_windows |

### 2.7. `load-data`

| Option | Value | Description |
| :--- | :--- | :--- |
| `binary` | `BINARY` | file loaded at --address |
| `--address` | `ADDRESS` | byte address of the binary; the base of the data memory by default |
| `--wad` | `WAD` | second file, loaded at --wad-address |
| `--wad-address` | `WAD_ADDRESS` | byte address of the second file (required with --wad) |
| `--launch-address` | `LAUNCH_ADDRESS` | byte address of the launch word; memory.launch_addr by default |
| `--magic` | `MAGIC` | value written to the launch word last (default 0x4D4F4F44) (default `1297043268`) |
| `--no-launch` |  | load without writing the launch word |
| `--no-verify` |  | skip the read-back of each file |

### 2.8. `load-instr`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--image` | `IMAGE` | packed bank image (.bin) |
| `--elf` | `ELF` | ELF of the program |
| `--bank` | `BANK` | bank of the platform that receives it (an ELF is packed with the header of the bank) |
| `--address` | `ADDRESS` | byte address of --image without a bank |
| `--version` | `VERSION` | version of the image packed from an ELF (default 1) (default `1`) |
| `--platform` | `PLATFORM` | platform YAML (relative to --root) that gives the windows and the banks, in place of the project config |

### 2.9. `console`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--seconds` | `SECONDS` | how long to listen; 0 (the default) listens until Ctrl-C |
| `--send` | `SEND` | text to give to the program as it starts listening (default ``) |
| `--interactive` |  | give the program each line you type, until the input ends (Ctrl-D) |

### 2.10. `display`

| Option | Value | Description |
| :--- | :--- | :--- |
| `value` | `VALUE` | six hex digits to show (HEX5 first); omit to only read the register |
| `--check` | `N` | write N pseudo-random values and read each back; exit 1 on a difference |

### 2.11. `program`

| Option | Value | Description |
| :--- | :--- | :--- |
| `mif` | `MIF` | .mif to bake in as the init_file of the instruction memory before compiling (required unless --compile-only or --stop-after) |
| `--project-dir` | `PROJECT_DIR` | Quartus project folder, in place of quartus.project_dir (for a project written by `board generate`) |
| `--project-name` | `PROJECT_NAME` | Quartus revision, in place of quartus.project_name |
| `--seed` | `SEED` | placement seed (compiles through the single compile script) |
| `--generic` | `NAME=VALUE` | top-level generic changed for this compile only; repeatable (default `[]`) |
| `--stop-after` | `map` `fit` `sta` | stop the compile after this stage (the board is not programmed) |
| `--compile-only` |  | compile without programming the board |

### 2.12. `htif`

| Option | Value | Description |
| :--- | :--- | :--- |
| `action` | `read` `restart` |  |

### 2.13. `board`

-

### 2.14. `board generate`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--platform` | `PLATFORM` | platform.yaml |
| `--out` | `OUT` | output (build) folder |
| `--board` | `SELECT_BOARD` | board identifier, as the global --board |
| `--boards-dir` | `BOARDS_DIR` |  |
| `--chips-dir` | `CHIPS_DIR` |  |
| `--target` | `TARGET` | component whose source closure goes in the .qsf; repeatable (default: the `top` field of the platform) (default `[]`) |
| `--seed` | `SEED` |  (default `5`) |
| `--accept-inferred-pins` |  |  |
| `--check` |  | write nothing; fail when the project or the memory map files on disk differ from what would be generated |
| `--no-boot-image` |  | do not fail when boot_memory_init.mif is missing next to the platform (a project that is only measured, or whose image is written later); without the file the BOOT_MEMORY of the bitstream is empty |
| `--hand-qsf` | `HAND_QSF` |  |
| `--hand-sdc` | `HAND_SDC` |  |
| `--hand-pll` | `HAND_PLL` |  |
| `--ignore-source` | `IGNORE_SOURCE` |  (default `[]`) |

### 2.15. `board scan`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--boards-dir` | `BOARDS_DIR` | directory of the board packages (<dir>/<board>/board.yaml); repeatable; RISCV_TOOLS_BOARDS and the catalog of <root> and of <root>/hardware and <root>/Insper-RISC-V also count; in each, Platform/boards wins over boards (default `[]`) |
| `--inventory` | `INVENTORY` | inventory file in place of ~/.config/riscv-tools/boards.yaml |
| `--host` | `HOST` | label of the host in the lock file names (default: the short hostname, or RISCV_TOOLS_HOST) |
| `--json` |  |  |
| `--save` |  | record the certain cables |
| `--assign` | `PORT=BOARD` | board of an ambiguous port, for --save (default `[]`) |

### 2.16. `board select`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--boards-dir` | `BOARDS_DIR` | directory of the board packages (<dir>/<board>/board.yaml); repeatable; RISCV_TOOLS_BOARDS and the catalog of <root> and of <root>/hardware and <root>/Insper-RISC-V also count; in each, Platform/boards wins over boards (default `[]`) |
| `--inventory` | `INVENTORY` | inventory file in place of ~/.config/riscv-tools/boards.yaml |
| `--host` | `HOST` | label of the host in the lock file names (default: the short hostname, or RISCV_TOOLS_HOST) |
| `--board` | `BOARD` | board identifier |
| `--board-id` | `BOARD_ID` | entry of the inventory |
| `--cable` | `CABLE` | force the cable name (IDCODE still checked) |
| `--platform` | `PLATFORM` | platform.yaml whose `board:` and `boards:` apply |
| `--free` |  | among equal boards take the first one whose lock is free |
| `--json` |  |  |
| `--all` |  | list every present board |

### 2.17. `board lock`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--boards-dir` | `BOARDS_DIR` | directory of the board packages (<dir>/<board>/board.yaml); repeatable; RISCV_TOOLS_BOARDS and the catalog of <root> and of <root>/hardware and <root>/Insper-RISC-V also count; in each, Platform/boards wins over boards (default `[]`) |
| `--inventory` | `INVENTORY` | inventory file in place of ~/.config/riscv-tools/boards.yaml |
| `--host` | `HOST` | label of the host in the lock file names (default: the short hostname, or RISCV_TOOLS_HOST) |
| `--board` | `BOARD` | board identifier |
| `--board-id` | `BOARD_ID` | entry of the inventory |
| `--cable` | `CABLE` | force the cable name (IDCODE still checked) |
| `--platform` | `PLATFORM` | platform.yaml whose `board:` and `boards:` apply |
| `--free` |  | among equal boards take the first one whose lock is free |
| `--wait` | `WAIT` | seconds to wait for a busy board (default 0; 14400 alone) |
| `--hold` |  | print the selection and hold the lock until stdin closes |
| `lock_command` | `command` |  |

### 2.18. `board doctor`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--boards-dir` | `BOARDS_DIR` | directory of the board packages (<dir>/<board>/board.yaml); repeatable; RISCV_TOOLS_BOARDS and the catalog of <root> and of <root>/hardware and <root>/Insper-RISC-V also count; in each, Platform/boards wins over boards (default `[]`) |
| `--inventory` | `INVENTORY` | inventory file in place of ~/.config/riscv-tools/boards.yaml |
| `--host` | `HOST` | label of the host in the lock file names (default: the short hostname, or RISCV_TOOLS_HOST) |
| `--json` |  |  |

### 2.19. `run`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--manifest` | `MANIFEST` |  |
| `--only` | `NAME[,NAME...]` | Only run these test(s) (by manifest name), instead of the whole suite, repeatable, and/or comma-separated in one use. Implies you probably also want --skip-reconfigure if the board is already running a compatible bitstream. (default `[]`) |
| `--exclude` | `NAME[,NAME...]` | Omit these test(s) by manifest name, repeatable, and/or comma-separated in one use. Unknown names are errors. (default `[]`) |
| `--skip-reconfigure` |  | Skip the initial compile+program step and go straight to JTAG-loading each test's program, only safe if the board is ALREADY programmed with a compatible bitstream (e.g. re-running a few tests that failed earlier in the same session). Getting this wrong looks like every test timing out, not a clean error. |
| `--wait-for-hardware` |  | On a hardware failure that would normally stop the suite (see NeedsHumanInterventionError), stay running instead of exiting: print the same message, poll `jtagconfig` every few seconds until the chain reports healthy again (e.g. after you physically power-cycle the board), then automatically resume from the exact step that failed, no need to re-invoke this command by hand. Meant for an interactive local session someone is actively watching; CI should keep the default stop-and-exit-2 behavior instead, since nothing there could power-cycle the board on its own anyway. |
| `--skip-recompile` |  | On the initial reconfigure step, reprogram from the already-built .sof (quartus_pgm only, ~10s) instead of doing a full quartus_sh --flow compile first, only safe if the VHDL source hasn't changed since that .sof was built (e.g. the board just lost its configuration to a power-cycle, not a source edit). Repeated full recompiles in one session have been observed to destabilize the JTAG chain, so prefer this over a full reconfigure when you know the .sof is still current. Unlike --skip-reconfigure, this still reprograms the board, only the compile step is skipped. |

### 2.20. `spike-run`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--manifest` | `MANIFEST` |  |
| `--only` | `ONLY` | Comma-separated test names to run |

### 2.21. `sim`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--manifest` | `MANIFEST` |  |
| `--only` | `NAME[,NAME...]` | Only run these test(s) by manifest name, repeatable, and/or comma-separated in one use. (default `[]`) |
| `--exclude` | `NAME[,NAME...]` | Omit these test(s) by manifest name, repeatable, and/or comma-separated in one use. Unknown names are errors. (default `[]`) |

### 2.22. `certify`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--extensions` | `EXTENSIONS` | Comma-separated extension list forwarded to ACT4's own `make ... EXTENSIONS=` (default: config.yaml's act.extensions) |

### 2.23. `certify-board`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--extensions` | `EXTENSIONS` | Overrides act.extensions |
| `--only` | `ONLY` | Comma-separated ELF names to run |
| `--skip-build` |  | Use the ELFs that an earlier `certify` built, without ACT4's `make` |
| `--build-only` |  | Build the ELFs with ACT4's `make` and stop: no board is needed, so a machine without a cable can prepare them |

### 2.24. `debug`

| Option | Value | Description |
| :--- | :--- | :--- |
| `elf` | `ELF` | The program, built with -g |
| `--platform` | `PLATFORM` | Platform YAML: gives the -march and the memory map |
| `--target` | `spike` `remote-bitbang` | spike starts the reference simulator; remote-bitbang attaches to a JTAG server that already listens, such as the cocotb one (default `spike`) |
| `--march` | `MARCH` | -march in place of the platform's |
| `--spike` | `SPIKE` | Spike with the debug module at address 0 (default: spike-debug when installed, else spike) |
| `--adapter` | `FILE` | OpenOCD script of a board adapter, in place of remote_bitbang |
| `--jtag-port` | `JTAG_PORT` |  (default `9824`) |
| `--gdb-port` | `GDB_PORT` |  (default `3333`) |
| `--irlen` | `IRLEN` | Bits of the JTAG instruction register (default `5`) |
| `--rust` |  | Use rust-gdb |
| `--gdb` | `GDB` | GDB to run, in place of the default |
| `-ex, --ex` | `COMMAND` | GDB command to run after attaching, repeatable; GDB then runs in batch (default `[]`) |
| `--gdb-script` | `FILE` | More GDB script to source, such as the gdbinit of build-libs (default `[]`) |
| `--no-load` |  | Do not write the program into the target |
| `--semihosting-dir` | `DIR` | Folder of the host files of semihosting (default: the project root) |
| `--no-semihosting` |  |  |
| `--serve` |  | Start the servers and wait, for the GDB of an editor |
| `--files-only` |  | Write openocd.cfg and gdbinit and stop |
| `--out` | `DIR` | Keep the scripts and the logs here (default: a temporary folder, or build/debug with --files-only) |

### 2.25. `debug-semihosting`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--out` | `OUT` | Source folder of the crate, e.g. src |

### 2.26. `profiles`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--spec` | `SPEC` | YAML with the extensions and their rules |
| `--format` | `names` `json` `generics` | names = one per line; generics = name and GHDL -g flags; json = all (default `names`) |
| `--sample` | `SAMPLE` | print at most this many profiles, checked by the rules without listing them all; always the same ones |

### 2.27. `vhdl-sort`

| Option | Value | Description |
| :--- | :--- | :--- |
| `files` | `FILES` | VHDL source files to order |

### 2.28. `check-memory-map`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--platform` | `PLATFORM` | Platform YAML (relative to --root): the map and the checks |
| `--accept-inferred-pins` |  | Allow a board pin that is only inferred (rule V16) |
| `--require-optional-checks` |  | Fail an `optional` check whose file is absent instead of skipping it, for the repository that holds those files |

### 2.29. `check-boot-size`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--platform` | `PLATFORM` | Platform YAML (relative to --root) with generate.boot_ld |
| `--gcc` | `GCC` | Compiler of the toolchain (default `riscv32-unknown-elf-gcc`) |
| `--objdump` | `OBJDUMP` | objdump of the toolchain (default `riscv32-unknown-elf-objdump`) |
| `--build-dir` | `BUILD_DIR` | Where to write the measure build (default: a temporary folder) |

### 2.30. `generate-memory-map`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--platform` | `PLATFORM` | Platform YAML (relative to --root): the map and `generate` |
| `--check` |  | Only compare the generated files with what is on disk |

### 2.31. `generate-config-pkg`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--platform` | `PLATFORM` | Platform YAML (relative to --root) |
| `--set` | `NAME=VALUE` | Variant: RV64, RVE and the ISA_, PRIV_ and MEM_ constants take true or false and ADDR_BITS an integer (repeatable) |
| `--output` | `OUTPUT` | File to write (relative to --root); default: standard output |

### 2.32. `check-paths`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--manifest` | `MANIFEST` | Manifest YAML (relative to --root) listing the references to check |

### 2.33. `check-tree`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--kind` | `common-components` `core` `memory` `peripherals` `top` `tests` `certification` `infra` `tools` | Kind of repository, which decides the rules that apply |
| `--only` | `ONLY` | Comma-separated rules to run (default: every rule of the kind); a repository that has not finished its reorganization names the rules it already meets |

### 2.34. `check-names`

-

### 2.35. `sources`

| Option | Value | Description |
| :--- | :--- | :--- |
| `target` | `TARGET` | Component to build, as <repository>/<component>; a bare name is a component of the repository at --root |
| `--variant` | `asic` | Swap the components the variant replaces (asic: memories and pins made of macros) |

### 2.36. `check-vhdl-style`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--full` |  | Apply every rule of vsg.yaml (default: the rules the CI gate demands) |

### 2.37. `trace-compare`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--spike-log` | `SPIKE_LOG` | Spike -l --log-commits |
| `--hw-trace` | `HW_TRACE` | Retirement trace (JSON Lines) |
| `--hw-format` | `jsonl` `rvfi` | Layout of --hw-trace: the JSON Lines of the project or the file of the Core testbench (RVFI) (default `jsonl`) |
| `--hart` | `HART` | Hart of the Spike log |
| `--mask-csr` | `NAME[,NAME...]` | CSRs (name or number) whose reads aren't compared, such as time,mcycle |
| `--mask-mmio` | `BASE:SIZE` | Range whose loads aren't compared (peripherals Spike lacks; map it to Spike as memory), repeatable (default `[]`) |
| `--mask-interrupts` |  | Skip each interrupt handler of the design (from the record marked intr to its mret) |
| `--strict-length` |  | Fail when the design retires more than Spike |
| `--format` | `text` `json` | Report for a person or for the CI (default `text`) |

### 2.38. `check-guides`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--lang` | `LANG` | Languages to check, separated by commas (default: the ones the repository has) |
| `--format` | `text` `json` | Report for a person or for the CI (default `text`) |
| `--fix` |  | Apply the formatters, then check again |
| `--list` |  | List the languages found and the tools of each, and the ones the image lacks, without running any |

### 2.39. `vsg-config`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--board` |  | Print the layer for the top-levels of the board instead |

### 2.40. `vsg-rules`

-

### 2.41. `vhdl-files`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--board` |  | List the top-levels of the board (folders of a device family) instead of the other files |

### 2.42. `flash-image`

| Option | Value | Description |
| :--- | :--- | :--- |
| `action` | `pack` `verify` `send` | pack = header and payload into an image; verify = check an image; send = give an image to the program that updates the instruction memory (needs --config) |
| `input` | `INPUT` | pack = the program (.bin); verify and send = the image |
| `--output` | `OUTPUT` | pack: the image to write |
| `--version` | `VERSION` | pack: version of the image (default 0) |
| `--platform` | `PLATFORM` | pack: platform YAML (relative to --root) with the bank |
| `--via` | `uart` `debug` | send: uart gives the image to the program that updates the instruction memory; debug writes it into its bank in the SDRAM through the debug port, with the core held (needs --bank and --platform or memory.sdram_windows) (default `uart`) |
| `--bank` | `BANK` | pack: name of the bank of the platform the image must fit |

### 2.43. `timing-paths`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--npaths` | `NPATHS` | Setup paths to ask for in each clock domain (default: 30) (default `30`) |
| `--model` | `slow` `fast` | Timing model (default: slow, 1100 mV and 85 C) (default `slow`) |
| `--out` | `OUT` | Also write the table to this file |

### 2.44. `trace`

-

### 2.45. `trace configure`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--te-base` | `TE_BASE` |  |
| `--sink-base` | `SINK_BASE` |  |
| `--host` | `HOST` |  (default `localhost`) |
| `--port` | `PORT` |  (default `6666`) |
| `--funnel-base` | `FUNNEL_BASE` |  |
| `--platform` | `PLATFORM` | platform.yaml of the hardware |
| `--protocol` | `ETRACE` `NTRACE` | Overrides DBG_TRACE_FORMAT of the platform |
| `--option` | `KEY=VALUE` | Protocol mode or optimization, repeatable (default `[]`) |

### 2.46. `trace start`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--te-base` | `TE_BASE` |  |
| `--sink-base` | `SINK_BASE` |  |
| `--host` | `HOST` |  (default `localhost`) |
| `--port` | `PORT` |  (default `6666`) |
| `--stop-on-wrap` |  |  |

### 2.47. `trace stop`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--te-base` | `TE_BASE` |  |
| `--sink-base` | `SINK_BASE` |  |
| `--host` | `HOST` |  (default `localhost`) |
| `--port` | `PORT` |  (default `6666`) |
| `--funnel-base` | `FUNNEL_BASE` |  |

### 2.48. `trace collect`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--te-base` | `TE_BASE` |  |
| `--sink-base` | `SINK_BASE` |  |
| `--host` | `HOST` |  (default `localhost`) |
| `--port` | `PORT` |  (default `6666`) |
| `--output` | `OUTPUT` |  |

### 2.49. `trace decode`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--platform` | `PLATFORM` | platform.yaml of the hardware |
| `--protocol` | `ETRACE` `NTRACE` | Overrides DBG_TRACE_FORMAT of the platform |
| `--elf` | `ELF` | Program built with -g |
| `--input` | `INPUT` | Recorded trace bytes |
| `--format` | `text` `json` |  (default `text`) |
| `--addr2line` | `ADDR2LINE` |  (default `riscv32-unknown-elf-addr2line`) |
| `--option` | `KEY=VALUE` | Option of the protocol decoder, repeatable (default `[]`) |

### 2.50. `extensions`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--write` |  | Rewrite the stale files |
| `--table` | `TABLE` | Another table (default: the one of the package) |

### 2.51. `check-multilib`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--march` | `MARCH` | -march of the request, with --mabi |
| `--mabi` | `MABI` | -mabi of the request, with --march |
| `--platform` | `PLATFORM` | Platform YAML (relative to --root) whose `core` block gives the pair |
| `--gcc` | `GCC` | Compiler of the toolchain (default `riscv32-unknown-elf-gcc`) |
| `--readelf` | `READELF` | readelf of the toolchain (default: the one beside --gcc) |
| `--libs-build` | `LIBS_BUILD` | Generator of the image, called with --march, --mabi, --width and --out (default `libs-build`) |
| `--all` | `DIR` | Check every platform and every profile of every profile specification found under the folders (default: --root) |
| `--json` |  | Print the JSON document of the Tools instead of the text |

### 2.52. `build-libs`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--march` | `MARCH` | -march of the request, with --mabi |
| `--mabi` | `MABI` | -mabi of the request, with --march |
| `--platform` | `PLATFORM` | Platform YAML (relative to --root) whose `core` block gives the pair |
| `--gcc` | `GCC` | Compiler of the toolchain (default `riscv32-unknown-elf-gcc`) |
| `--readelf` | `READELF` | readelf of the toolchain (default: the one beside --gcc) |
| `--libs-build` | `LIBS_BUILD` | Generator of the image, called with --march, --mabi, --width and --out (default `libs-build`) |
| `--rust` |  | Build core and alloc with cargo -Zbuild-std |
| `--rustc` | `RUSTC` | Compiler of Rust (default `rustc`) |
| `--cargo` | `CARGO` | cargo of Rust (default `cargo`) |
| `--threads` | `single` `posix` | Threading model of libstdc++ (C and C++ only) (default `single`) |
| `--pthread-include` | `PTHREAD_INCLUDE` | Folder of the pthread.h of the port, with --threads posix |
| `--cache` | `CACHE` | Cache folder (default: build/libs under --root) |
| `--prefix` | `PREFIX` | Toolchain folder with the .tag and .picolibc.tag files (default: the one above the bin of --gcc) |
| `--dry-run` |  | Do not generate: say where the libraries are, if anywhere |
| `--print-flags` |  | Print only the options (or RUSTFLAGS), for a script or SDK |
| `--json` |  | Print the JSON document of the Tools instead of the text |

### 2.53. `check-boards`

-

### 2.54. `calibrate`

| Option | Value | Description |
| :--- | :--- | :--- |
| `action` | `run` `fit` `verify` |  |
| `--profiles` | `PROFILES` | Profile list of the family (relative to --root) |
| `--raw` | `RAW` | Directory of the raw records (relative to --root) |
| `--table` | `TABLE` | fit = calibration file to write; verify = table to check |
| `--work-dir` | `WORK_DIR` | run = directory of the throwaway project copies (default = a new private temporary directory) |
| `--lock` | `LOCK` | run: Quartus lock (default quartus-<host>.lock in the temporary directory) |
| `--riscv-tools` | `RISCV_TOOLS` | run: command that starts riscv-tools for the generator (default `riscv-tools`) |
| `--anchor` | `ANCHOR` | verify: profile that fixes the shift of the core term (default `p1_rv32i`) |
| `--output` | `OUTPUT` | verify: file to write the comparison (YAML) |
| `--quartus-sh` | `QUARTUS_SH` |  (default `quartus_sh`) |
| `--stop-after` | `map` `fit` | run: last stage; fit also records what the fitter reports (the ratio between the fitter and the synthesis) (default `map`) |
| `--only` | `ONLY` | run: comma list of profile ids |
| `--keep` |  | run: keep the work copies |

### 2.55. `check-fit`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--reports` | `REPORTS` | Directory with the *.fit.summary |
| `--board` | `BOARD` | board.yaml with the resources |

### 2.56. `ipxact`

-

### 2.57. `ipxact extract`

-

### 2.58. `ipxact generate`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--check` |  | Write nothing; fail when a stored document differs from the one the VHDL gives |

### 2.59. `ipxact check`

-

### 2.60. `new-project`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--new` | `NAME` | Name of the new project: letters, digits, spaces, hyphens and underscores; the identifier for the folder and the platform is derived from it |
| `--board` | `PROJECT_BOARD` | Board of the catalog the platform is built on |
| `--profile` | `PROJECT_PROFILE` | Profile of the core, such as rv32im_zicclsm_zicntr_zihpm (default: every extension of the core) |
| `--peripherals` | `LIST` | Peripherals to write, separated by commas, among the ones the board offers (uart, clint, plic, leds, switches, keys, display, gpio and the ones of its buses); the uart of the console is always listed |
| `--instr` | `SIZE` | Instruction memory size, such as 64K |
| `--data` | `SIZE` | Data memory size, such as 64K |
| `--icache` | `ICACHE` | Instruction cache size in bits, or off |
| `--dcache` | `DCACHE` | Data cache size in bits, or off |
| `--dir` | `DIR` | Folder the project folder is created in (default: .) (default `.`) |
| `--source` | `SOURCE` | Address of the Platform repository to download (default `https://github.com/insper-riscv/Platform.git`) |
| `--repo` | `REPO` | Use this workspace (the folder that mounts the Platform and the modules) instead of downloading one |
| `--target` | `fpga` `simulation` `asic` | What the project is for (default: fpga; simulation and asic have no board) (default `fpga`) |
| `--console` | `jtag` `pins` | Console of the programs = jtag or pins (the UART on two pins of the board); default = the one of the target |
| `--software, --no-software` |  | Write what compiles C programs (default: --software) (default `True`) |
| `--spec` | `FILE` | JSON document with the choices (- reads stdin); the answer is a JSON document and the other choices are not read |
| `--base` | `BASE` | Copy this local base (`base fetch`) instead of downloading |
| `--no-generate` |  | Write the platform but do not generate the files from it |
| `--lang` | `pt` `en` | Language of the printed help (default: pt) (default `pt`) |

### 2.61. `describe`

| Option | Value | Description |
| :--- | :--- | :--- |
| `--base` | `BASE` | Folder of the local base (default: RISCV_TOOLS_BASE or the cache folder) |
| `--board` | `DESCRIBED_BOARD` | Add the pins and notes of this board |

### 2.62. `base`

| Option | Value | Description |
| :--- | :--- | :--- |
| `action` | `status` `fetch` `update` |  |
| `--base` | `BASE` | Folder of the copy |
| `--source` | `SOURCE` | Address of the Platform repository (fetch) (default `https://github.com/insper-riscv/Platform.git`) |
| `--no-remote` |  | Do not ask the remote for its current commit |

### 2.63. `platform`

| Option | Value | Description |
| :--- | :--- | :--- |
| `action` | `sync` `show` `apply` `check` | What to do with it |
| `--platform` | `PLATFORM_FILE` | platform.yaml, relative to --root (show, apply, check) |
| `--changes` | `FILE` | JSON document with the changes (apply; - reads stdin) |
| `--dry-run` |  | Do everything but write (apply) |
| `--generate` |  | Run the generation after writing (apply) |
| `--source` | `SOURCE` | Platform config.yaml (relative to --root), its extends chain is resolved (sync) |
| `--prefix` | `PREFIX` | Folder of the platform repository in the consumer, put in front of the platform's paths (sync) |
| `--output` | `OUTPUT` | File to write, relative to --root (sync) |
| `--check` |  | Write nothing and fail when the file is missing or differs (sync) |

### 2.64. `asic`

| Option | Value | Description |
| :--- | :--- | :--- |
| `action` | `generate` `check` |  |
| `--platform` | `PLATFORM_FILE` | platform.yaml, relative to --root |
| `--out` | `OUT` | Folder of the constraints, lists, netlist and report (default: build/asic/<name>) |

### 2.65. `project`

| Option | Value | Description |
| :--- | :--- | :--- |
| `action` | `build` `flash` `doctor` `help` `migrate` | build = compile the Quartus project; flash = program the board with a .mif; doctor = check files, Quartus and cable; help = how to run the tests and compile a program; migrate = make the project of --board from the one of --dir |
| `target` | `TARGET` | flash: the .mif of a program |
| `--dir` | `DIR` | Folder inside the project (default: .) (default `.`) |
| `--stop-after` | `map` `fit` `sta` | build = last Quartus step to run (default = sta) (default `sta`) |
| `--lang` | `pt` `en` | help = language of the text (default = pt) (default `pt`) |
| `--board` | `MIGRATE_BOARD` | migrate: board of the new project |
| `--to` | `TO` | migrate: folder of the new project, which must not exist |
| `--base` | `BASE` | migrate: folder of the local base the new project copies |
| `--dry-run` |  | migrate: only report, leaving no new project |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../LICENSE).

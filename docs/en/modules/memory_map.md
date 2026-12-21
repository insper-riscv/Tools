# `memory_map`

Checks that every hand-written copy of a platform's memory map agrees. The map (region bases and sizes, the words the boot memory reserves at the top of the data memory, the boot entry points, the peripheral windows) is needed in many files: linker flags, boot memory, C runtime, VHDL, Quartus IPs, the project's `config.yaml`. Each copy is only noticed when it disagrees on the board. One YAML file, the platform, is the source of truth; this module reads each copy and reports every disagreement.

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
- Before the copies are read the map itself is validated: no address is negative, every size of a region and of a reserved word is positive, regions and reserved words do not overlap, reserved words sit inside a data region, `boot.entry` is in an executable region, `boot.wait_restart` is in the first region, the window of each peripheral is aligned, fits the space and overlaps neither another window nor a region, and the BOOT_MEMORY, the instruction memory and the data memory are in order (see section 9).

## 2. Generating the files of the map

The same YAML can say, in the `generate` section, which files come out of it, so no copy of the map has to be written by hand.

| Key | Generated file | Content |
| :--- | :--- | :--- |
| `specs` | GCC specs file | The linker flags: `__flash`, `__flash_size`, `__ram`, `__ram_size` and `rv32_wait_restart`. The data memory of the linker ends where the reserved word `data_limit` begins; with `cxx: true` the file also links the C++ objects (see "C++ on the platform" below) |
| `boot_ld` | Boot memory linker script | The `boot_memory` memory in the first region and the `RESET_RESERVED` from `boot.wait_restart` |
| `runtime` | Runtime header (`.h`, also included by `.S`) | `RV_DATA_END` (end of the `data` region), `RV32_TOHOST_ADDR`, `RV32_FROMHOST_ADDR` and `RV32_STDOUT_BASE`, from the `reserved` ranges the map has, `RV32_BOOT_ENTRY` (where the boot memory jumps) and `RV32_<NAME>_BASE` for each peripheral; the runtime in C and assembly (`_exit.c`, `stdio.c`, `boot_memory.S`, `spike_exit.S`) uses these names instead of hand-written addresses |
| `syscalls` | C file with the system calls of `libstdc++` | `getentropy`, `read`, `open` and `close`, each returning -1 with `errno = ENOSYS`. Valid only with `cxx: true` in some specs file, and it does not clash with `_exit.c` or `stdio.c` |
| `freertos` | Linker script, start-up code and `__atomic_*` calls of a FreeRTOS program | Section 2.2 |
| `config_pkg` | VHDL package of the constants of the platform | The `config_pkg` of section 10, next to the map package |
| `boot_config_h` | Header (`.h`, also included by `.S`) | One `RV_ISA_<EXTENSION>` per extension and extra of the `core` block (0 or 1), `RV_RVE` and `RV32_TEST_WAIT` (section 4.2) |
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
| `march` | When true, adds the `-march` and the `-mabi` of the core to the file (section 4.1). When absent, the file is the same as ever |
| `default_march` | The `-march` the GCC of the image assumes without the option, `rv32i` when left out |

Without `boot.wait_restart` the boot memory is the one of an application (section 4.2). The specs file no longer carries `--defsym=rv32_wait_restart`, and the linker script of the boot memory pins no symbol, with `.text.reset` first and the rest right after it.

The limits of the VHDL package are the generics of the `core`, in KiB, so an address that is not a multiple of 1 KiB is an error. The map is validated before generating, and an inconsistent map generates nothing.

```bash
uv run riscv-tools --root <project> generate-memory-map --platform src/platform/platform.yaml
uv run riscv-tools --root <project> generate-memory-map --platform src/platform/platform.yaml --check
```

With `--check` nothing is written, and the command exits with status 1 when a file is missing or differs from what the map would generate. It needs no `--config`.

### 2.1. C++ on the platform

A C++ program needs two things more than a C one in `rv-fpga.specs`.

1. `cxx: true` in the `specs` section (or in a `bank_specs` entry) generates the file with `*startfile: crt0-hosted%O%s crtbegin%O%s` and `*endfile: crtend%O%s`. `picolibc.specs` leaves both objects out, so nothing would register the unwind frames and a `throw` would fail. Since `*startfile` is redefined, the `--crt0=` option of `picolibc.specs` no longer applies, which is why the file already picks `crt0-hosted`. The file also makes `picolibcpp.ld` the default linker script, through a `*self_spec` that only acts when the command has no `-T`. Without `cxx` the file is the C one, byte for byte.
2. `syscalls: {path: ...}` writes the C file with `getentropy`, `read`, `open` and `close`, which `libstdc++` asks for and picolibc does not give. The file goes into the project's `paths.sources`, next to `_exit.c` and `stdio.c`.

```yaml
generate:
  specs: {path: runtime/rv-fpga.specs, instr: INSTR, data: DATA, data_limit: stdout, cxx: true}
  syscalls: {path: runtime/syscalls.c}
```

The project's `toolchain.cxx` turns on the compiler side (see [`compiler`](compiler.md)). `libatomic` is out of scope: an 8-byte `std::atomic`, and any on a variant without the A extension, ends up undefined.

### 2.2. FreeRTOS on the platform

The key `generate.freertos` (`memory_map/freertos.py`) writes the three files a FreeRTOS program needs from the map, so no size is typed by hand.

```yaml
generate:
  freertos:
    ld: runtime/freertos.ld
    crt0: runtime/freertos_crt0.S
    atomics: runtime/freertos_atomics.c
    instr: INSTR
    data: DATA
    data_limit: stdout
    stack_size: 8K
    heap_size: 64K
    tls: true
```

| Key | Meaning |
| :--- | :--- |
| `ld` | Path of the linker script. The instruction memory holds `.text`, `.rodata` and the load image of `.data`; the data memory holds `.data`, `.tdata`, `.tbss`, `.bss`, the heap and, at its top, the stack. It defines the symbols of the picolibc and `__stack_top` and `__stack_bottom`. It also defines the `__bothinit_array_*` symbols that run the constructors and keeps `.eh_frame` and `.gcc_except_table`, which the C++ exceptions need. |
| `crt0` | Path of the start-up code: it sets `sp`, `gp`, `tp`, `.data` and `.bss`, keeps the hart in `__boot_hart` and installs no `mtvec`, because the FreeRTOS port does it when the scheduler starts. |
| `atomics` | Path of the C file with the `__atomic_*` calls of a core without the A extension; each one switches the interrupts off around the access. The types are the ones of the built-in declarations of GCC, so the file builds with `-Werror`. |
| `instr`, `data` | The regions of the program, as in `generate.specs`. Both are needed when `ld` is named. |
| `data_limit` | The reserved range where the data memory ends, as in `generate.specs`. |
| `stack_size`, `heap_size` | Sizes, as a number or an expression such as `8K`. Without `stack_size` the stack is a sixteenth of the data memory; without `heap_size` the heap is what lies between the end of the `.bss` and the stack. A size must be positive and the stack cannot be the whole data memory. |
| `tls` | `false` leaves the thread pointer alone. |

Each path is optional and only the files named are written. A key outside this table is refused, and a platform without the section writes nothing. `--check` compares the files like the others.

The boundary with the boot memory is that `BOOT_MEMORY` (`boot_core.S`) jumps to the program with `a0` holding the hart and sets none of `sp`, `gp`, `tp`, `.data` or `.bss`; the `crt0` generated here does all of them. The `_exit` of the project, which writes to `tohost`, is the one `exit` ends in.


### 2.3. Names of the memories in the generated files

The constants and macros that the Tools write use `INSTR` for the instruction memory and `DATA` for the data memory, such as `INSTR_BASE_KIB` and `DATA_BASE_KIB`.

In the generated top, the ports and generics of the memories take the name that the instantiated entity declares, such as `o_imem_*`, `o_dmemd_*`, `i_dmemd_*`, `o_dmemi_*` and `i_dmemi_*` for the ports.

## 3. The instruction memory banks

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

## 4. The core of the platform

The `platform.yaml` has no profile name. It describes the core in the `core` block, and the Tools infer from it the profile of the specification of the Core, which the platform locates in `profiles:`, a path relative to the `platform.yaml` (the `profiles/matrix.yaml` of the Core).

```yaml
core:
  xlen: 32          # 32 or 64 (RV32 or RV64)
  base: I           # I or E (32 or 16 registers)
  extensions:       # or `extensions: []`
    - M
    - Zicsr
    - Zicclsm
    - Zicntr
    - Zihpm
    - Zifencei
    - Zimop
    - Zicond
    - Zihintntl
    - Zihintpause
    - Interrupts
    - Sscofpmf
    - AccessFaults
profiles: ../../../Core/profiles/matrix.yaml
```

The keys are `xlen`, `base` and `extensions`, in lower case, and the names of the extensions are not case sensitive. The module `riscv_tools.memory_map.core_profile` does the inference.

| Rule | Effect |
| :--- | :--- |
| Extensions of the matrix (`M`, `Zmmul`, `Zicsr`, `Zicntr`, `Zihpm`, `Zifencei`, `Zicclsm`, `Zimop`, `Zicond`, `B`, `Zba`, `Zbb`, `Zbs`, `Zbc`, `Zbkb`, `Zbkc`, `Zbkx`, `Zca`, `Zcb`, `Zcmp`, `Zcmt`, `Zcmop`, `Zce`, `Zilsd`, `Zclsd`) | Pick the profile `rv<xlen><base>` with the extensions in the canonical order of the name, such as `rv32im_zicclsm_zicntr_zihpm_zifencei` |
| Extensions the matrix does not list (`Ztso`, `Zihintntl`, `Zihintpause`, `Interrupts`, `Sscofpmf`, `AccessFaults`, `U`, `Sdext`, `Sdtrig`, `Smrnmi`, `Smepmp`, `C`; also `Zimop` and `Zicond` if the matrix lacks them) | They are the extras, turned on over the profile |
| Normalization | `M` implies `Zmmul`; `Zicntr` and `Zihpm` imply `Zicsr`; `B` implies `Zba`, `Zbb` and `Zbs`; `Zbc` implies `Zbkc`; `C`, `Zcb`, `Zcmp` and `Zcmop` imply `Zca`; `Zcmt` implies `Zca` and `Zicsr`; `Zce` implies `Zca`, `Zcb`, `Zcmp`, `Zcmt` and `Zicsr`; `Zclsd` implies `Zilsd` and `Zca`. Listing `Zicsr` beside `Zicntr` or `Zihpm` is accepted, and the inferred name does not cite it |
| Error | An unknown or repeated extension; the extension `Q`, which the GCC 16.1.0 does not support; a combination the matrix refuses (`M` with `Zmmul`); `xlen: 64` without an `rv64` base in the matrix; `isa` in place of `base` ("the key is called base"); `type` instead of `xlen`; an unknown or missing key |
| Migration | `profile:` and `extras:` are refused, with the message of the block that replaces them: `profile: rv32em_zicntr` becomes `xlen` 32, `base` E and `extensions` M, Zicntr |

The profile gives:

| Output | Content |
| :--- | :--- |
| VHDL package | `RVE` (true on the RV32E) and one boolean `ISA_<EXTENSION>` per extension of the core (one constant per row of the [table of extensions](extensions.md), such as `ISA_M`, `ISA_ZICSR`, `ISA_ZBA`, `PRIV_M_INTERRUPTS` and `PRIV_ACCESS_FAULTS`) |
| `config.yaml` | `isa.base`, which picks `-march` and `-mabi` of the programs and of the boot memory (`rv32e` with `ilp32e`, the others with `ilp32`), and the `sim.config_pkg`, the text of the `config_pkg` of the profile that the runner compiles in place of the `config_pkg.vhd` of the sources (the base and the extensions of the core are constants of that package, not generics of the top) |

`--profile NAME`, a global option of `riscv-tools`, replaces only the profile part of the matrix, without editing the platform, to run the same platform over many profiles in a test matrix. The extensions the matrix does not list stay on. It applies to `generate-memory-map` (writes the package of that profile), to `platform sync` and to every command that reads the configuration. A name that the specification does not list is rejected before anything runs.

`Sscofpmf` needs `Zihpm` and `Interrupts`, and `Sdext`, the debug mode of the core, needs `Zicsr`; generation fails without them. Every switch that neither the profile nor the extras turn on comes out `false` in the package. A platform without `profiles:` keeps only the profile name, in the order of the matrix of the Core. Its `config_pkg` still turns on every extension that `core` lists.

```bash
uv run riscv-tools --root <project> --profile rv32em_zicsr generate-memory-map --platform src/platform/platform.yaml
```

### 4.1. The `-march`, the `-mabi` and the multilib

The `core` block also says how a program is compiled for the core. The module `riscv_tools.memory_map.march` writes the `-march` in this order.

1. `rv32i` or `rv32e` (`rv64i` or `rv64e` with `xlen: 64`), with an `m` when the core has `M` and a `b` when it has `B` (`Zba`, `Zbb` and `Zbs`).
2. The extensions of the matrix, each as `_<name>`, in the order of the matrix of the Core (`Zicclsm`, `Zicsr`, `Zicntr`, `Zihpm`, `Zifencei`, `Zimop`, `Zicond`, `Zmmul`, then the bit manipulation and the compressed ones, with `Zilsd` and `Zclsd` between `Zcmop` and `Zce`). An extension that another turns on stays out, and `Zce` takes the place of `Zca`, `Zcb`, `Zcmp` and `Zcmt`. `Zicntr`, `Zihpm` and `Zcmt` also write `_zicsr`, which the GCC wants explicit.
3. `Ztso`, `Zihintntl` and `Zihintpause`, which the GCC accepts in the `-march`.

The `C` extension is another name of `Zca`, with the same `-march` and multilib, and `Zclsd` takes the compressed variant.

`Interrupts`, `Sscofpmf` and `AccessFaults` are not ISA and stay out of the `-march`. The `-mabi` is `ilp32` on the base I and `ilp32e` on the base E (`lp64` and `lp64e` with `xlen: 64`). Only the base, the multiplication, the compressed instructions and the letter `B` (`Zba`, `Zbb` and `Zbs` together) choose the picolibc library. Without a compressed extension and without `B` there are six multilibs, the ones in the table. With any of `Zca`, `Zcb`, `Zcmp`, `Zcmt`, `Zcmop` or `Zce`, the variant gets the `c` and the `_zca` suffix (`rv32ic_zca`, `rv32ic_zmmul_zca`, `rv32imc_zmmul_zca` and the same ones on the base E and in 64 bits). With `B`, the suffix `_zba_zbb_zbs` goes at the end (`rv32im_zmmul_zba_zbb_zbs`, `rv32imc_zmmul_zca_zba_zbb_zbs`), so twenty-four multilibs cover the matrix of a width. A core with only one or two of the three bit extensions uses the library without them, as the compiler picks it. The image has no library built with `Zcb`, `Zcmp` or `Zcmt`.

| Base | No multiplication | `Zmmul` | `M` |
| :--- | :--- | :--- | :--- |
| I | `.` | `rv32i_zmmul/ilp32` | `rv32im_zmmul/ilp32` |
| E | `rv32e/ilp32e` | `rv32e_zmmul/ilp32e` | `rv32em_zmmul/ilp32e` |
| I, 64 bits | `rv64i/lp64` | `rv64i_zmmul/lp64` | `rv64im_zmmul/lp64` |
| E, 64 bits | `rv64e/lp64e` | `rv64e_zmmul/lp64e` | `rv64em_zmmul/lp64e` |

In the GCC of the image the default is `rv32i`, the variant `rv32i/ilp32` is the root of `lib/` and `-print-multi-directory` writes it as `.`; the `M` multiplication uses the `rv32im_zmmul` variant. With `march: true` in the `specs` section (section 2), the specs file gets the rule below, so a program compiled without `-march` takes the pair of the core.

```text
*self_spec:
%{march=rv32i:%<march=* %<mabi=* -march=rv32im_zicsr_zicntr -mabi=ilp32}
```

The GCC puts its default `-march` on the command line before it reads any spec, so a spec cannot tell a missing option from the default. The rule swaps the pair only when the `-march` is the `default_march`, and keeps any other. A `-march=rv32i` given by hand is also the default, so it receives the pair of the core.

### 4.2. The `boot_config.h`

The boot memory is assembled from one fragment per extension, and a `.S` file picks the fragments with the preprocessor. The header comes out of the `core` block, so no switch is written twice.

```yaml
generate:
  boot_config_h:
    path: runtime/boot_config.h
```

An extension is 1 when it is in the list or when another one in the list turns it on, along any number of steps (`Zce` turns on `Zca`, `Zcb`, `Zcmp` and `Zcmt`, and `B` turns on `Zba`, `Zbb` and `Zbs`).

| Macro | Value 1 when |
| :--- | :--- |
| `RV_ISA_M` | `M` is in the list |
| `RV_ISA_ZMMUL` | `Zmmul` is in the list, or `M` |
| `RV_ISA_ZICSR` | `Zicsr`, `Zicntr` or `Zihpm` is in the list |
| `RV_ISA_ZICNTR`, `RV_ISA_ZIHPM`, `RV_ISA_ZIFENCEI`, `RV_ISA_ZICCLSM`, `RV_ISA_ZIMOP`, `RV_ISA_ZICOND` | The extension is in the list |
| `RV_ISA_ZIHINTNTL`, `RV_ISA_ZIHINTPAUSE`, `RV_PRIV_M_INTERRUPTS`, `RV_ISA_SSCOFPMF`, `RV_PRIV_ACCESS_FAULTS`, `RV_ISA_SDEXT` | The extra is in the list |
| The other `RV_ISA_<EXTENSION>` | The extension is in the list or another one in it turns it on |
| `RV_RVE` | The base is E |
| `RV32_TEST_WAIT` | The `boot` section has `wait_restart` |

`RV32_TEST_WAIT` separates the two builds of the boot memory. With `boot.wait_restart` it is 1, and the boot memory is the one of the tests, which keeps the wait point that a finished test jumps to, fixed at that address. Without the key it is 0, the boot memory is the one of an application and the wait point is not assembled.

### 4.3. Cores and boot memories that are refused

Each rule is a problem of the platform, found before any file is generated and by `check-memory-map`, with what to do in the message.

| Rule | Condition of rejection |
| :--- | :--- |
| V-B1 | The size of the BOOT_MEMORY (`memory.boot.size`) is not a power of two |
| V-B2 | `boot.wait_restart` is less than 20 bytes from the end of the BOOT_MEMORY, which is what the wait loop takes |
| V-I2 | The platform has an instruction cache, instruction memory on the bus or a data memory that the fetch reaches (`fetch`), and `core.extensions` has no `Zifencei` |

The extension `Q` is refused when the `core` block is read, because the GCC 16.1.0 does not support it. The image has the 32-bit and the 64-bit multilibs, so the toolchain refuses no width.

`Interrupts`, `AccessFaults`, `U`, `Sdext`, `Sdtrig` and `Smrnmi` need `Zicsr`, `Zicntr` or `Zihpm` in `core.extensions`, and without one of them the platform is refused before any file. The Tools do not turn `Zicsr` on for them. A `--set` variant that leaves one of them without `ISA_ZICSR` is refused too. `--profile` replaces the base and not the extras of the platform, and that combination follows the profile asked for. The exception of the table in section 10.1 is that one.

V-I2 exists because `fence.i` is the instruction that makes the fetch see what the boot wrote, and it only has an effect when the fetch can keep a copy of the code or read a memory that the write does not reach at once.

| The platform has | `Zifencei` |
| :--- | :--- |
| Instruction cache (`memory.instructions[].cache`) | Required |
| Instruction memory on the bus (`memory.instructions[].on_bus: true`) | Required |
| Data memory with `fetch: true` | Required |
| Only a data cache | Not required, because the data cache never holds code that the fetch reads and `fence.i` would only flush data |
| None of the above | Not required, because `fence.i` has no effect |

A platform that lists `Zifencei` without needing it stays valid. V-I2 holds for the platform and not for the variants of the `config_pkg` (section 10.4), which a formal proof may leave without `Zifencei`.

The size of the assembled boot memory against the BOOT_MEMORY is checked before the hardware by `check-boot-size` (section 12), and the generated linker script repeats the check with `ASSERT(. <= ORIGIN + LENGTH)` when someone links the boot memory.

The `core` block also takes the optional key `riscv_profile`, with the name of a RISC-V profile of the table of extensions ([extensions](extensions.md)), `RVI20U32`, `MC100-32` or `MC200-32` (all RV32 with the I base). The Tools refuse the platform, or the `--set` variant, that does not turn on everything the profile requires, with the name of what is missing, and write in the `config_pkg` the constant `ISA_PROFILE` with the matching `assert`s. Without the key the package does not change.

| Profile | Required extensions | `PRIV_PMP_ENTRIES` |
| :--- | :--- | :--- |
| `RVI20U32` | none beyond the I base, as in the ratified profile | any |
| `MC100-32` | `M`, `Zca`, `Zicsr`, `Zicntr`, `Zihpm`, `Zifencei`, `Zicclsm`, `Ztso`, `Interrupts` and `AccessFaults` | 16 or 64 |
| `MC200-32` | the ones of `MC100-32`, `Zba`, `Zbb`, `Zbs`, `Zcb`, `Zcmp`, `Zcmt` and `U` | 16 or 64 |

The `core` block also takes the optional key `parameters`, which chooses how an extension is built. Each name is that of a parameter constant of the table of extensions, and a `--set` of the same name wins over the platform. The Tools refuse an unknown name, a value out of range and a combination that `check_config` would refuse.

```yaml
core:
  xlen: 32
  base: I
  extensions: [M]
  parameters: {MUL_IMPL: ASIC_TREE, MUL_RADIX: 4, MUL_STAGES: 3, DIV_RADIX: 4}
```

| Parameter | Values | Default |
| :--- | :--- | :--- |
| `MUL_IMPL` | `FPGA_DSP`, `ASIC_ITER`, `ASIC_TREE`, `ASIC_SYNTH` | `FPGA_DSP` |
| `MUL_RADIX` | 2, 4 (4 only with `ASIC_ITER` or `ASIC_TREE`) | 2 |
| `MUL_STAGES` | 1 to 4 (other than 2 only with `ASIC_TREE` or `ASIC_SYNTH`) | 2 |
| `DIV_IMPL` | `ITER` | `ITER` |
| `DIV_RADIX` | 2, 4 | 2 |
| `PRIV_PMP_ENTRIES` | 0, 16, 64 | 0 |
| `DBG_MODULE` | `true`, `false` | `false` |
| `DBG_JTAG` | `NONE`, `PINS`, `VIRTUAL` | `NONE` |
| `DBG_TRIGGERS` | 0 to 8 | 0 |

The `DBG_TRACE*` ones describe the trace to the decoders, and reading the platform already checks their type, range and dependencies. Generating the `config_pkg` refuses a `planned` parameter off its default.

## 5. The interrupts of the platform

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

### 5.1. PLIC and interrupt sources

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

### 5.2. General-purpose timers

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

The `kind` is one of `timer`, `gpio`, `seg_display` and the external ones of section 9.6 (the list is in one place, `memory_map/kinds.py`). A timer must give `size`, which a `gpio` or `seg_display` block must not (its window comes from the groups). An unknown `kind` (V-P7), a window under 32 bytes (V-P8), a name that is not a VHDL identifier or that repeats in upper case (V-P9) and a source pinned to a fixed line (V-P10) are errors before generating. The alignment and the overlap of the windows follow the rules of the other peripherals (V-P2, V-P4 and V-P5).

## 6. The clocks of the platform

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

## 7. The memories and caches of the platform

The `memory` section of the `platform.yaml` describes the three memories of the core in blocks with fixed names and picks four independent things per platform, and 9 of the 16 combinations are valid. `boot` is a single block (`base` 0, `size` and the optional `storage`). `instructions` and `data` are lists of segments. `instructions` takes several memories (section 7.6) and so does `data` (section 7.8). `boot` and `instructions` are executable and `data` is not, and the names of the regions in the package are fixed (`BOOT_MEMORY`, `INSTR` and `DATA`). The module `riscv_tools.memory_map.layout` reads the block.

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
| `offset` | bytes, multiple of 4096 | Only with `type: sdram` or `sram`: the byte of the chip where the segment starts (section 7.4) |
| `fetch` | boolean | Only in `data` on the bus, one memory or, in the first of several segments, for the whole side: the instruction port of the core also reaches the data memory, to execute code from it; the default is `false`. The `onchip` memory that is the only data memory and the `asic` target with a single memory do not take it |
| `latency` | `first` and `next` | Only in the `emulated` memory: cycles of the first access and of the following ones |
| `sector_bytes` | power of two | Erase sector of the emulated instruction memory |
| `storage` | `block` or `lut` | `emulated` or `onchip` memory only: where the FPGA keeps the content, in blocks of RAM (`block`, the default) or in logic, LUT or MLAB (`lut`). `boot` takes the same key. The limits of `lut` are in [top_generator](top_generator.md), section 2.6 |
| `cache` | `size_bits` and, only in `data`, `write_buffer`, `scratch_kib` and `scratch_base` | Present: the cache of the segment exists (instruction cache in `instructions`, data cache in `data`); `size_bits` is a power of two of at least 256. `write_buffer` is the write queue in words (0 to 16), and `scratch_kib` and `scratch_base` give the size in KiB and the address of an internal memory of the data cache, passed to the SoC by the generated top |

The old keys are refused with the migration: the `regions` list (the boot, instruction and data regions become `boot`, `instructions` and `data`, and `kind` and `exec` no longer exist), `memory.rom` and `memory.ram` (they become the segments, with `external` becoming `on_bus` and `backend` and `device` becoming `type`) and `memory.icache` and `memory.dcache` (they become the `cache` of the segment). A `peripherals` list is refused too: it is a mapping by name, in the order of the indexes.

The `instr_external` and `data_external` fields of `generate.vhdl` come from `on_bus`, and the two together with it are an error.

### 7.1. Generated constants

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

### 7.2. Validation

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

### 7.3. The `--memory` option

`--memory`, a global option of `riscv-tools`, replaces fields of the `memory` section without editing the platform, to run the same platform over the combinations. The value is a comma list of `key=value` pairs.

| Key | Values |
| :--- | :--- |
| `instr`, `data` | `int` or `ext` |
| `icache`, `dcache` | `on`, `off` or a size in bits, which turns the cache on |

A key that is not named keeps the choice of the platform, and a platform without the `memory` section needs the four keys. `on` without a size uses the `size_bits` of the platform, or 4096 if it has none. A malformed value is rejected before anything runs.

```bash
uv run riscv-tools --root <project> --memory instr=ext,data=int,icache=on,dcache=off generate-memory-map --platform src/platform/platform.yaml
```

### 7.4. Splitting a chip between instructions and data

A SDRAM chip serves the instruction memory and the data memory at the same time, and the platform chooses the size of each one: the split of 32 MiB and 32 MiB is one case, and 48 and 16 MiB, or 16 and 48 MiB, are others. The `offset` of each segment says at which byte of the chip it starts, and the module `riscv_tools.memory_map.chip_split` derives the rest.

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

### 7.5. Constants of the split

| Constant | Value |
| :--- | :--- |
| `INSTR_WINDOW_KIB` | Size of the instruction region in KiB, the window that the region router covers |
| `<R>_CHIP_OFFSET` | `offset` of the instruction or data region (`<R>` is `INSTR` or `DATA`), in bytes |
| `<R>_CHIP_LOW_BITS` | The `low_bits` of the region |
| `<R>_CHIP_ALIGNED` | The region is aligned |
| `<R>_CHIP_HIGH` | The constant of the high bits, valid when aligned |

These constants only enter the `config_pkg` when the platform declares `offset`. The `rv32_platform.h` carries them as `RV_<R>_CHIP_OFFSET`, `RV_<R>_CHIP_LOW_BITS`, `RV_<R>_CHIP_HIGH` and `RV_INSTR_WINDOW_KIB`.

### 7.6. Several instruction memories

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

### 7.7. The first memory inside the core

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

### 7.8. Several data memories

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

The capacity of each chip is checked against its segment, and the block RAM of each emulated memory counts separately in the fit. A SDRAM shared with the instructions declares `offset` in both segments, as in section 7.4. Without `offset`, byte 0 of the chip is the start of the range.

An `onchip` segment among several is a block of the FPGA behind the same decoder, with no wait cycles: it is not read through the direct port of the core, which exists only when the whole data memory sits inside it. The host reaches it through the memory editor, like an emulated memory.

The derived configuration carries `memory.data_segments`, the range and the path of the host to each memory ([ram_target](ram_target.md)), which `memory_map/host_map.py` works out from the platform.

#### 7.8.1. Holes

What lies between two data memories, inside the envelope of the data region, is a hole. An access to it always answers and never hangs the core, because the range decoder waits 3 cycles (`hole_wait`) and then returns zero. A write is discarded and reaches no memory, and there is no access fault. With the data cache on, the line read from a hole comes back zeroed, and a write to it stays in the cache line until the line is replaced, when the decoder drops it; until then a read of the same address returns the value written.

The hole belongs to the `DATA` region, so a peripheral or a `reserved` word inside it is refused (V-P5 and the rule of the host words). A host access over JTAG to a word in a hole is refused with the message that no memory holds it.

When the memories sit at contiguous addresses in the order of the list, the generated top, the specs file and the header come out as they always did, with no new key.

#### 7.8.2. Roles of the memories

With loose memories, each role follows a fixed rule.

| Role | Memory |
| :--- | :--- |
| `tohost`, `fromhost`, `stdout` and the stack | The one of the highest address, which is the last of the list when they are in order. The cache ignores the last 4 KiB page of the envelope, so `reserved.fromhost` sits in it |
| Data cache | The first of the list that is not `onchip` |
| `fetch` | The first of the list, for the whole side |
| Data memory of the program (`__ram` and `__ram_size` of the specs, `data_limit` included) | The chain of memories glued together that ends at the one of the highest address, with the stack at its top; without holes it is the whole data region |
| Memories outside that chain | Each has the symbols `__data<n>` and `__data<n>_size` in the specs (`--defsym`) and the macros `RV32_DATA<n>_BASE` and `RV32_DATA<n>_SIZE` in `rv32_platform.h`, `n` being the position in `memory.data` |

A program uses a memory outside its data memory through the symbols, for instance `extern char __data0[];` to put the WAD of a game in a separate SDRAM, or through a fixed address. The linker places no section in it.

#### 7.8.3. Map of each memory in the app

`platform show` carries in `resolved` the list `memories`, with the side, the position, the type, the `base`, the `end` and the `size_bytes` of each memory already computed, `holes`, the holes of each side, and `data_roles`, the position in `memory.data` of the memory that holds the host words and the stack (`host_words_and_stack`), the cache (`cache`) and the `fetch` ([app_api](app_api.md)).

### 7.9. The SRAM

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

## 8. Reading the configuration from the map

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

## 9. The width of the physical address

### 9.1. The `address_bits` field

The top-level `address_bits` field of the `platform.yaml` is an integer up to `XLEN` (the `xlen` of the `core` block: 32 or 64) with the width of the physical address, with no fixed minimum, because the map only has to fit in $2^{\text{address\_bits}}$ bytes. When absent it is `XLEN`, that is, 32 on RV32 and 64 on RV64. A `xlen: 64` turns on `RV64` of the `config_pkg` and accepts up to 64 bits, including fewer than 64.

```yaml
address_bits: 24      # optional, XLEN by default
core: {xlen: 32, base: I, extensions: [M]}
peripherals:          # absolute base and size in bytes of registers
  UART: {base: 0xC00000, size: 16}
```

### 9.2. The window of each peripheral

The core only knows the BOOT_MEMORY, the instruction memory and the data memory, and every address outside them leaves through the external port. The interconnect decodes the peripherals from a table with one window per peripheral. The window is derived from the `size`.

$$ \text{window} = \max\left(16,\ 2^{\lceil \log_2 \text{size} \rceil}\right), \quad \text{peripheral } i \text{ answers when } (\text{address} \wedge \text{mask}_i) = \text{base}_i $$

The mask of a peripheral has the address bits above its window, so a 64 KiB peripheral with 32 address bits has the mask `0xFFFF0000`. There is no fixed peripheral window, no cap on the count and no slot identifier, and the position of a peripheral in `peripherals` is its `<NAME>_INDEX` in the tables.

### 9.3. Validations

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

### 9.4. Peripherals by base and size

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
| V-P7 | The `kind` of a peripheral is not one of the registry (`timer`, `gpio`, `seg_display` and the external ones of section 9.6) |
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

### 9.5. Blocks of the GPIO and of the display, with groups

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

### 9.6. External peripherals of `Peripherals`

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
| `ps2` | `ps2_keyboard` or `ps2_mouse_top` | `ps2` | 16 or 32 bytes | yes | `device` (`keyboard` or `mouse`, default `keyboard`) and those of section 9.7 |
| `video` | `video` | `io.video` | 256 KiB | no | none |
| `sd_spi` | `sd_spi` | `sd` | 32 bytes | yes | section 9.7 |
| `sd_native` | `sd_native` | `sd` | 64 bytes | yes | section 9.7 |
| `ir` | `ir_receiver` | `ir` | 32 bytes | yes | section 9.7 |
| `lcd` | `lcd` | `lcd` | 32 bytes | yes | section 9.7 |
| `usb` | `usb_bridge` | `usb` | 64 bytes | yes | section 9.7 |
| `i2c` | `i2c_master` | `i2c` | 32 bytes | yes | section 9.7 |
| `audio` | `audio` | `audio` | 64 bytes | yes | section 9.7 |
| `eth` | `eth` (MII) or `eth_rgmii_mac` (RGMII) | `eth` | 256 bytes | yes | `mode` (`mii` or `rgmii`, default `mii`) and those of section 9.7 |
| `hdmi` | `hdmi_tx` | `hdmi` | 256 KiB | yes | section 9.7 |
| `hdmi_audio` | `hdmi_audio` | `hdmi_audio` | 64 bytes | yes | section 9.7 |
| `hdmi_tmds` | `hdmi_tmds_tx` | `hdmi_tmds` | 256 KiB | yes | section 9.7 |
| `uart` | `uart` | `serial` | 16 bytes | yes | section 9.7 |
| `tv` | `tv` | `tv` | 64 bytes | yes | section 9.7 |
| `adc` | `adc128s022`, `ltc2308` or `max10_adc_shell` | `adc` | 64, 64 or 128 bytes | yes | `chip` (required) and those of section 9.7 |
| `spi` | `spi` | `spi` | 32 bytes | yes | section 9.7 |
| `adxl345` | `adxl345` | `adxl345` | 32 bytes | yes | section 9.7 |
| `wifi` | `wifi` | `wifi` | 128 bytes | yes | section 9.7 |
| `mipi` | `mipi` | `mipi` | 64 bytes | yes | section 9.7 |

The minimum window is one word of 4 bytes for each address the entity decodes. The common fields are the following.

| Field | Meaning |
| :--- | :--- |
| `base` | Address of the window, aligned to it |
| `size` | Bytes of registers; when omitted it is the minimum window of the entity |
| `instance` | The copy of the board role the peripheral uses; when omitted, each peripheral of a role takes the least copy that no earlier one took, in the order of `peripherals` |
| `need` | `required` (default) or `optional`; with `optional`, a board without the role only gives a warning and the peripheral is left out of the top |

Each entity with an interrupt line gets a PLIC source by the same rule as the timers of section 5.2, either the source written in `interrupts.sources` or the least free number from 5, in the order of `peripherals`, counting the timers and the external peripherals together. The `video` has no line.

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

#### 9.6.1. Pins chosen by the platform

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

### 9.7. Fields of the kinds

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

### 9.8. Trace windows

The trace components of the `soc` are windows of `peripherals` with fixed names, checked against the `DBG_TRACE*` parameters.

| Rule | Refuses |
| :--- | :--- |
| V-D1 | `DBG_TRACE` without `TRACE_ENCODER` or without the window of the chosen sink |
| V-D2 | A trace window without `DBG_TRACE` |
| V-D3 | A trace window smaller than 4 KiB |

## 10. The `config_pkg`

### 10.1. Contents

The `config_pkg` is the VHDL package of constants of a platform, written from the `platform.yaml`. It has the contract of the default package of the Common-Components (`src/config_pkg.vhd`), with the same unit name, constants, types and functions, and only the values change, so the generated version takes its place in the list of sources. With the default values (RV32I with Zicclsm, 32 address bits, no peripherals) the text is identical to the Common-Components one, except for the generation header and the cache windows. It is a package of constants, not a generic one, because Quartus Lite refuses the generic package.

| Group | Constants |
| :--- | :--- |
| Base and widths | `RV64`, `RVE`, `ADDR_BITS`, `XLEN`, `REG_BITS`, `NUM_REGS` and the subtypes `word_st`, `reg_st`, `addr_st` and `map_addr_st` |
| Memory system | `MEM_INSTR_ON_BUS`, `MEM_DATA_ON_BUS`, `MEM_L1I` and `MEM_L1D` |
| Extensions | One constant per row of the [table of extensions](extensions.md), such as `ISA_<EXTENSION>` and `PRIV_*` |
| Chip split | `INSTR_WINDOW_KIB` and, per region, `<R>_CHIP_OFFSET`, `<R>_CHIP_LOW_BITS`, `<R>_CHIP_ALIGNED` and `<R>_CHIP_HIGH`, only when the platform declares `offset` (section 7.5) |
| Memory | `BOOT_MEMORY_BITS`, `BOOT_MEMORY_BASE` and `BOOT_MEMORY_END` (from 0 to $2^{\text{BOOT\_MEMORY\_BITS}}$), `INSTR_BASE`, `INSTR_END`, `DATA_BASE` and `DATA_END` of type `map_addr_st`, and `MEM_L1I_WINDOW_BITS` and `MEM_L1D_WINDOW_BITS` |
| Composed | `CAP_COUNTERS` (`ISA_ZICNTR or ISA_ZIHPM`) and `CAP_B` (`ISA_ZBA and ISA_ZBB and ISA_ZBS`) |
| Functions | `isa_string`, the ISA text (`rv32im_zicsr_zicntr`), and `check_config`, which fails at elaboration when a dependency between constants does not hold |

`map_addr_st` is `unsigned(ADDR_BITS downto 0)`, one bit wider to represent the exclusive end $2^{\text{ADDR\_BITS}}$. Each address comes out as `resize(unsigned'(x"..."), ADDR_BITS + 1)`, with the hexadecimal digits that `ADDR_BITS` asks for (eight with 32 bits), so the width holds below and above 32 bits too. `MEM_INSTR_ON_BUS` and `MEM_DATA_ON_BUS` say that the memory is reached through the bus, and they are the `on_bus` of `instructions` and of `data` of the platform. The two cache windows have the width of the tag window of section 7.1. The package has no constants for the peripherals of the SoC (UART, display, switches, keys, FLASH controller), nor `EXT_BASE`, `PERIPH_BASE` and `STRICT_PERIPH`, which stay in the map package.

`check_config` checks that the counters, the interrupts and the access faults have `Zicsr`, that `Sscofpmf` has `Zihpm` and interrupts, that `ADDR_BITS` goes up to `XLEN` (the core has no MMU, so the effective address never passes `XLEN` bits), that the instruction cache requires `MEM_INSTR_ON_BUS` and the data cache requires `MEM_DATA_ON_BUS`, and the order of the BOOT_MEMORY, the instruction memory and the data memory inside $2^{\text{ADDR\_BITS}}$. The entities call it once, in an `if check_config generate`.

The choices the package mirrors form the `Config`, in four groups: `base` (`BaseChoice`, with `is_64`, `is_e` and `address_bits`), `flags`, `bus` (`BusChoice`, with `flash_on_bus`, `ram_on_bus` and `cache_window_bits`) and `memory` (`MemoryChoice`, with `boot_bits`, `addresses`, `windows` and `sizes`).

The `config_pkg` is faithful to the ISA: the extension chosen turns on the ones it contains or requires, even when a `--set` variant writes otherwise.

| Choice | Turns on |
| :--- | :--- |
| `ISA_M` | `ISA_ZMMUL` |
| `ISA_ZICNTR` | `ISA_ZICSR` |
| `ISA_ZIHPM` | `ISA_ZICSR` |
| `ISA_B` | `ISA_ZBA`, `ISA_ZBB`, `ISA_ZBS` |
| `ISA_ZBC` | `ISA_ZBKC` |
| `ISA_C`, `ISA_ZCB`, `ISA_ZCMP`, `ISA_ZCMOP` | `ISA_ZCA` |
| `ISA_ZCMT` | `ISA_ZCA`, `ISA_ZICSR` |
| `ISA_ZCE` | `ISA_ZCA`, `ISA_ZCB`, `ISA_ZCMP`, `ISA_ZCMT`, `ISA_ZICSR` |
| `ISA_ZCLSD` | `ISA_ZILSD`, `ISA_ZCA` |

The profile name and `isa_string` do not change, and `rv32im` is still `rv32im`. The package of the map carries the same values, because `check-memory-map` compares the two.

Each `assert` of `check_config` has a refusal in the Tools before any file, with one exception. A `--profile` of a base without `Zicsr` over a platform that lists `Interrupts` or `AccessFaults` is not refused, because the extras of the platform survive the change of profile. The package comes out with `PRIV_M_INTERRUPTS` or `PRIV_ACCESS_FAULTS` true and `ISA_ZICSR` false, and `check_config` fails at elaboration unless whoever uses it turns those extras off.

| `assert` of `check_config` | Refusal of the Tools |
| :--- | :--- |
| Zicntr and Zihpm need Zicsr | Cannot happen, because the Tools turn Zicsr on |
| Interrupts and access faults need Zicsr | When the platform is read and in `--set` variants (section 4.3), with the `--profile` exception |
| Sscofpmf needs Zihpm and interrupts | In the profile of the platform and in `--set` variants |
| Sdext needs Zicsr | In the `core` block and in `--set` variants |
| `ADDR_BITS` up to `XLEN` | V-A1 and V-A2 |
| `ADDR_BITS` within the limit of the PMP | V-A7 |
| `BOOT_MEMORY_BITS` below `ADDR_BITS` | V-A3 with V-M2 and V-M3 |
| BOOT_MEMORY at address 0 and before the instruction memory | V-M1 and V-M2, with V-B1 for the size in a power of two |
| Instruction and data memories in order, with a positive size and inside the space | V-M3, V-M4 and V-M5 |
| A cache needs its memory on the bus | V-C1 and V-C2 |

### 10.2. Generating it with the map

The key `generate.config_pkg` asks for the file, and `generate-memory-map` writes it (and `--check` compares it) with the others.

```yaml
generate:
  vhdl: {path: rtl/map_pkg.vhd, package: map_pkg, instr: INSTR, data: DATA}
  config_pkg: {path: rtl/config_pkg.vhd}
```

A platform without the key does not generate the package, and its files do not change.

### 10.3. Split with the map package

The `config_pkg` sits next to the map package. The constants that both carry must agree. `check-memory-map` also compares every constant of the file on disk with the ones the Tools would write and reports an old `config_pkg`, naming the constants that are missing, left over or changed.

| Constant of the `*_map_pkg` | Constant of the `config_pkg` |
| :--- | :--- |
| `RVE` | `RVE` |
| `ISA_<EXTENSION>`, `MEM_INSTR_ON_BUS`, `MEM_DATA_ON_BUS`, `MEM_L1I`, `MEM_L1D`, `BOOT_MEMORY_BITS`, `MEM_L1I_WINDOW_BITS`, `MEM_L1D_WINDOW_BITS` | The same |
| `INSTR_BASE_KIB`, `INSTR_END_KIB`, `DATA_BASE_KIB`, `DATA_END_KIB` | `INSTR_BASE`, `INSTR_END`, `DATA_BASE`, `DATA_END`, in bytes |

Only the map package has `BOOT_MEMORY_SIZE_BYTES`, the `*_STORAGE_BYTES`, `DATA_LAST_PAGE`, the cache sizes, `PERIPH_COUNT`, `STRICT_PERIPH`, the `PERIPH_BASES` and `PERIPH_MASKS` tables, `<NAME>_BASE` and `<NAME>_INDEX` of each peripheral and the constants of the CLINT, the PLIC and the SDRAM clock. Only the `config_pkg` has the base and the widths, the types, the composites, the constants of the peripherals of the core and the functions. The map package uses `addr_st` and `ADDR_BITS` of the `config_pkg`, so the `config_pkg` comes first in the compilation order. A map package does not write a KiB value that does not fit a `natural`, nor the last page of the data memory above 32 bits.

When the platform asks for both files, `check-memory-map` reads both from disk and fails with `config-pkg` for a missing file or for a constant with different values in the two.

### 10.4. Variants for the formal proof

`generate-config-pkg` writes the package of a platform or of a variant of it, with no need for `--config`.

```bash
uv run riscv-tools --root <project> generate-config-pkg --platform src/platform/platform.yaml
uv run riscv-tools --root <project> generate-config-pkg --platform src/platform/platform.yaml \
    --set RV64=true --set ADDR_BITS=40 --output formal/config_rv64.vhd
```

| Option | Effect |
| :--- | :--- |
| `--platform` | The `platform.yaml` the package comes from |
| `--set NAME=VALUE` | Replaces `RV64`, `RVE` or an `ISA_`, `PRIV_` or `MEM_` constant (`true` or `false`) or `ADDR_BITS` (integer). It also accepts a parameter of the package that the table does not mark `planned` ([extensions](extensions.md)). The constant is one of the package ([check_names](check_names.md)). |
| `--output` | File to write. Without it the package goes to the standard output |

The variant is validated as a platform of its own, with V-A1 to V-A7 for its `ADDR_BITS` and `RV64`, and the peripherals of the upper half of the space move to the upper half of the new width, in the same 1/16 slot of the space and at the same offset inside it. A name that is not a constant of the package is an error, and so is a variant with `MEM_L1I` or `MEM_L1D` over a memory that is not on the bus. The header of the file lists the variant.

### 10.5. List of sources

`sources` keeps a single `config_pkg.vhd` in the list. When the file of the Common-Components and the one generated by the platform both appear, the generated one stays, at the position of the default, so every unit that uses it comes after it (see [sources](sources.md)).

### 10.6. Platforms that must declare more

Some platforms need one more declaration so that the generated `config_pkg` reflects their choice.

| Case | What to declare |
| :--- | :--- |
| Interrupts without `Zicsr` in the default profile (`check_config` fails at elaboration) | Generate the variant with `--set ISA_ZICSR=true`, or turn `Zicsr` on in the profile |
| Address width below 26 bits with caches | The cache windows never go past `address_bits`, so the tag window is the whole space |

## 11. Tests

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
| `tests/test_interrupts.py` | The package has `PRIV_M_INTERRUPTS`, `CLOCK_HZ`, `MTIME_HZ` and `CLINT_TICK_CYCLES`, the header has the registers of the CLINT and the rate of `mtime`, and an inconsistent section (rate, missing CLINT, profile without the interrupts) is rejected. |
| `tests/test_timers.py` | Zero, one, three and eight timers give the tables, the lines and the header, the sources of the other peripherals never move, the name `TIMER` stays valid, and a wrong kind, size, name, alignment, overlap or fixed line is rejected. |
| `tests/test_irq_lines.py` | Only the listed sources become `*_irq_id`, and the generic only reaches a SoC or toplevel that declares it. |
| `tests/test_memory_choice.py` | The `memory` section and the `--memory` option generate the 9 valid combinations as 9 different packages and refuse the 7 invalid ones, the constants and the simulation parameters come from the choice, and the rules of section 7.2 fail with a clear message. |
| `tests/test_config_from_platform.py` | The `memory` keys, the `tohost` and `stdout` environment and the address widths come from the map, and the map wins over the file and its `extends`. |
| `tests/test_groups.py` | The `gpio` and `seg_display` blocks: the size of 64 bytes per group for `solo`, `all`, `pairs`, `trios` and the explicit list, the off pins, `roles`, rules G-0 to G-6 against each board, the size that is not written, `RV32_<NAME>_G<k>_BASE` and the generated `rv32_platform.h`. |
| `tests/test_layout.py` | The `memory` block becomes the regions and the four choices, a repeated chip in the data is refused, the old keys (`regions`, `memory.rom`, `kind`, `exec`) are refused with the migration, and `on_bus` comes in both segments or in none. `tests/test_peripheral_offsets.py` proves that the order of the peripherals in the file is the order of the indexes. |
| `tests/test_chip_split.py` | The `offset` of the splits of 32 and 32, 48 and 16, 16 and 48 MiB, the overlap and the missing `offset` in the same chip, `FLASH_CTRL` over the instruction memory of the SDRAM, `data` without `flash` and with the other types, `instructions` with the five, the `on_bus` of each type, `fetch`, the constants of the header and the window table of the host |
| `tests/test_core_profile.py` | The `core` block and the inferred profile (matrix order, `Zicsr` beside `Zicntr`, extras), `--profile` keeping the extras, each error (unknown or repeated extension, refused combination, `xlen: 64` without an `rv64` base, `isa` in place of `base`), the refusal of `profile:` and `extras:` with the migration, and the name without a matrix. |
| `tests/test_march.py` | The `-march`, the `-mabi` and the multilib of the 480 profiles of the matrix of the Core, with and without `Zihintntl` and `Zihintpause` (960 cases), against the measured table of the six variants, and, when `riscv32-unknown-elf-gcc` is on the `PATH`, the compiler accepting each pair and choosing the library of the table, with `libc.a` and `crt0-hosted.o`. |
| `tests/test_boot_config.py` | The `boot_config.h` (one macro per extension, `RV_RVE`, `RV32_TEST_WAIT`, reading it from a `.S`), the `march` of the specs file with the GCC of the image and the specs without `march` that do not change, the platform without `boot.wait_restart`, the refusal of the extension `Q`, V-B1, V-B2 and V-I2 in the generation and in `check-memory-map`, and `rv64` accepted. |
| `tests/test_peripheral_offsets.py` | The window derived from `size`, the `base`, `size`, `window` and `index` symbols, one rejection for each V-P1 to V-P5, the refusal of `id`, `offset` and `padding` with the migration message, the `PERIPH_BASES` and `PERIPH_MASKS` tables, V-S1 and `STRICT_PERIPH` in the map package. |
| `tests/test_address_bits.py` | The `address_bits` field, one rejection for each V-A1 to V-A6, the refusal of `periph_window` (V-P6), `resolve` with the `rv64` profiles, `--profile` and the new keys of `config.yaml`. |
| `tests/test_phase1_parameters.py` | The `C`, `Zilsd`, `Zclsd`, `Smepmp`, `Ztso` and `Sdtrig` rows, the profiles, V-A7 and the rules of the `DBG_*` parameters. |
| `tests/test_config_pkg.py` | The `config_pkg` for 32, 24 and 40 bits, the E base, the variants and what they refuse, the constants of the peripherals of the core, `MEM_INSTR_ON_BUS` and `MEM_DATA_ON_BUS`, the cache rule (V-C1 and V-C2), the order of the map of the core (V-M), writing with the map and `--check`, the coherence between the two packages, the command and the proof that the map package and the `config_pkg` of the DE0-CV do not change. |
| `tests/test_generate_memory_map.py` | The specs, the linker script and the VHDL package come out of the map; `--check` catches a missing or edited file; an address off a KiB, a peripheral window over a region and a removed key are rejected; the command writes and checks. |
| `tests/test_cxx_generate.py` | `cxx: true` replaces `*startfile`, adds `*endfile` and `*self_spec`; without it the file does not change; `syscalls` writes the four functions and is valid only with `cxx`. |
| `tests/test_freertos_generate.py` | The three files come out of the map and only the ones named are written; the data memory follows `data_limit`; the stack is a sixteenth of the data memory unless `stack_size` says otherwise and the heap lies below it; the symbols of the runtime; the `crt0` sets what the boot memory does not; `tls: false`; the atomic calls switch the interrupts off; an unknown key, a missing region, a size that is not positive, a stack as large as the data memory and a `tls` that is not a boolean are refused; `--check`. |
| `tests/test_freertos_runtime.py` | A program linked with the generated files runs with and without the A extension, a core without A does not link without the `atomics` file, the stack ends at the top of the data memory and the heap lies between the `.bss` and the stack, bounded by `heap_size`. |
| `tests/test_freertos_cxx.py` | A C++ program linked with the `freertos.ld` runs its global constructor and catches the exception it throws. |

## 12. Usage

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

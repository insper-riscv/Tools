# `core_map`

🌐 [Português](../../pt-br/modules/core_map.md) · [English](core_map.md)

Reads the core of the platform: the profile, the `-march` and `-mabi`, the `boot_config.h` and the cores and boot memories that are refused.

## 1. The core of the platform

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

The keys are `xlen`, `base` and `extensions`, in lower case, and the names of the extensions are not case sensitive. The module `riscv_tools.core_map.core_profile` does the inference.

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

### 1.1. The `-march`, the `-mabi` and the multilib

The `core` block also says how a program is compiled for the core. The module `riscv_tools.core_map.march` writes the `-march` in this order.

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

In the GCC of the image the default is `rv32i`, the variant `rv32i/ilp32` is the root of `lib/` and `-print-multi-directory` writes it as `.`; the `M` multiplication uses the `rv32im_zmmul` variant. With `march: true` in the `specs` section (section 2 of [`memory_map`](memory_map.md)), the specs file gets the rule below, so a program compiled without `-march` takes the pair of the core.

```text
*self_spec:
%{march=rv32i:%<march=* %<mabi=* -march=rv32im_zicsr_zicntr -mabi=ilp32}
```

The GCC puts its default `-march` on the command line before it reads any spec, so a spec cannot tell a missing option from the default. The rule swaps the pair only when the `-march` is the `default_march`, and keeps any other. A `-march=rv32i` given by hand is also the default, so it receives the pair of the core.

### 1.2. The `boot_config.h`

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

### 1.3. Cores and boot memories that are refused

Each rule is a problem of the platform, found before any file is generated and by `check-memory-map`, with what to do in the message.

| Rule | Condition of rejection |
| :--- | :--- |
| V-B1 | The size of the BOOT_MEMORY (`memory.boot.size`) is not a power of two |
| V-B2 | `boot.wait_restart` is less than 20 bytes from the end of the BOOT_MEMORY, which is what the wait loop takes |
| V-I2 | The platform has an instruction cache, instruction memory on the bus or a data memory that the fetch reaches (`fetch`), and `core.extensions` has no `Zifencei` |

The extension `Q` is refused when the `core` block is read, because the GCC 16.1.0 does not support it. The image has the 32-bit and the 64-bit multilibs, so the toolchain refuses no width.

`Interrupts`, `AccessFaults`, `U`, `Sdext`, `Sdtrig` and `Smrnmi` need `Zicsr`, `Zicntr` or `Zihpm` in `core.extensions`, and without one of them the platform is refused before any file. The Tools do not turn `Zicsr` on for them. A `--set` variant that leaves one of them without `ISA_ZICSR` is refused too. `--profile` replaces the base and not the extras of the platform, and that combination follows the profile asked for. The exception of the table in section 1.1 of [`config_package`](config_package.md) is that one.

V-I2 exists because `fence.i` is the instruction that makes the fetch see what the boot wrote, and it only has an effect when the fetch can keep a copy of the code or read a memory that the write does not reach at once.

| The platform has | `Zifencei` |
| :--- | :--- |
| Instruction cache (`memory.instructions[].cache`) | Required |
| Instruction memory on the bus (`memory.instructions[].on_bus: true`) | Required |
| Data memory with `fetch: true` | Required |
| Only a data cache | Not required, because the data cache never holds code that the fetch reads and `fence.i` would only flush data |
| None of the above | Not required, because `fence.i` has no effect |

A platform that lists `Zifencei` without needing it stays valid. V-I2 holds for the platform and not for the variants of the `config_pkg` (section 1.4 of [`config_package`](config_package.md)), which a formal proof may leave without `Zifencei`.

The size of the assembled boot memory against the BOOT_MEMORY is checked before the hardware by `check-boot-size` (section 6 of [`memory_map`](memory_map.md)), and the generated linker script repeats the check with `ASSERT(. <= ORIGIN + LENGTH)` when someone links the boot memory.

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

## 2. Tests

| Test | What it verifies |
| :--- | :--- |
| `tests/test_core_profile.py` | The `core` block and the inferred profile (matrix order, `Zicsr` beside `Zicntr`, extras), `--profile` keeping the extras, each error (unknown or repeated extension, refused combination, `xlen: 64` without an `rv64` base, `isa` in place of `base`), the refusal of `profile:` and `extras:` with the migration, and the name without a matrix. |
| `tests/test_march.py` | The `-march`, the `-mabi` and the multilib of the 480 profiles of the matrix of the Core, with and without `Zihintntl` and `Zihintpause` (960 cases), against the measured table of the six variants, and, when `riscv32-unknown-elf-gcc` is on the `PATH`, the compiler accepting each pair and choosing the library of the table, with `libc.a` and `crt0-hosted.o`. |
| `tests/test_boot_config.py` | The `boot_config.h` (one macro per extension, `RV_RVE`, `RV32_TEST_WAIT`, reading it from a `.S`), the `march` of the specs file with the GCC of the image and the specs without `march` that do not change, the platform without `boot.wait_restart`, the refusal of the extension `Q`, V-B1, V-B2 and V-I2 in the generation and in `check-memory-map`, and `rv64` accepted. |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

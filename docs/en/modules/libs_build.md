# `libs_build`

Generates on demand the libraries of a core and keeps the result in a cache of the project. For C and C++ they are the libc, the libm, the `libstdc++`, the `libsupc++` and the C++ headers of the variant, made by the `libs-build` of the `ci-elf` image. For Rust they are `core` and `alloc`, made by `cargo -Zbuild-std`. None of this has to be prebuilt in the image.

## 1. The command

The command is `build-libs` and needs no `--config`. The request comes from one of the modes of [`check-multilib`](multilib.md): `--march` with `--mabi`, `--platform` or the global `--profile`.

```bash
uv run riscv-tools build-libs --march rv32imc_zca_zcb_zcmp_zmmul --mabi ilp32
uv run riscv-tools --profile rv32im_zicsr build-libs --print-flags
uv run riscv-tools --root <project> build-libs --rust --platform src/de0-cv/platform.yaml --json
```

| Option | Effect |
| :--- | :--- |
| `--rust` | Builds `core` and `alloc` of Rust instead of the C and C++ libraries |
| `--cache` | The cache folder; `build/libs` under `--root` by default |
| `--gcc`, `--readelf` | The compiler of the toolchain and its `readelf`, as in `check-multilib` |
| `--prefix` | The toolchain folder with the `.tag` and `.picolibc.tag` files; by default the one above the `bin` of `--gcc` |
| `--libs-build` | The C and C++ generator of the image; `libs-build` by default |
| `--rustc`, `--cargo` | The Rust compiler and `cargo` |
| `--threads` | The threading model of `libstdc++`, `single` (default) or `posix` (section 3) |
| `--pthread-include` | The folder with the `pthread.h` of the port; required with `--threads posix` and refused without it |
| `--dry-run` | Does not generate: says where the libraries are, if anywhere |
| `--print-flags` | Prints only the compiler options (or the `RUSTFLAGS`), for a script or an SDK |
| `--json` | Prints the JSON document of the Tools instead of the text |

## 2. C and C++

### 2.1. Decision

The `-march` of the request first loses the extensions that do not change the code of a library (system instructions, hints and platform properties: `Zicsr`, `Zifencei`, `Zicntr`, `Zihpm`, `Zihintpause`, `Zihintntl`, `Zicbom`, `Zicbop`, `Zicboz`, `Zawrs`, `Zimop`, `Zicclsm`, `Ziccif`, `Ziccrse`, `Ziccamoa`, `Zic64b`, `Za64rs`, `Za128rs` and `Zkt`; `Zcmop` becomes the `Zca` it brings), so that two requests that differ only by them use the same library. Then the command asks the compiler of the image, through the [`multilib`](multilib.md) module, the architecture the request expands to. The image serves only when there is a variant with the same width, the same ABI and the same extensions and its `libgcc.a`, `libc.a` and `libstdc++.a` are in the folder of the variant. The GCC lists every variant it was built with, even those the image left without a library, so the list alone is not enough. Otherwise the command uses the cache and, if it is missing, calls `libs-build`.

### 2.2. Cache

Each key has its own folder at `<cache>/<march>-<mabi>-<width>-<digest>`, with `-posix` before the digest in the model with threads, and the digest is the SHA-256 of the fields of the key.

| Field | Where it comes from |
| :--- | :--- |
| `march`, `mabi` | The request, without the extensions of section 2.1 |
| `width` | 32 or 64, read from the `march` |
| `picolibc_commit` | The first line of `.picolibc.tag`, in the toolchain prefix |
| `gcc_commit` | The first line of `.tag`, in the toolchain prefix |
| `libgcc` | Present only when the prefix has `.libgcc-root-only`, the mark of the image that carries the `libgcc` and the GCC `crt`s of the default variant only |
| `builder` | The first 16 digits of what `libs-build --digest` prints, the digest of the scripts of the generator; a generator without that option leaves the field out |

A folder is valid only when its `stamp.json` repeats the key, `libc.a`, `libstdc++.a`, `libsupc++.a`, `picolibc.ld`, `include/bits/c++config.h` and some `crt0*.o` exist, and each required `.a` has its SHA-256 in the stamp, which matches as do all the others listed. In the image with the mark, the folder also needs `libgcc.a`, `crtbegin.o` and `crtend.o`, because without them the GCC would use those of the default variant.

### 2.3. Interface with the image

```bash
libs-build --march <string> --mabi <abi> --width 32|64 --out <folder>
libs-build --digest
```

The Tools expects in the folder the libraries, the `crt0*.o` (and, in the image with the mark of section 2.2, the `libgcc.a` and the GCC `crt*.o`), the `picolibc.ld`, the `include` folder and the `stamp.json` with `picolibc_commit`, `gcc_commit`, `march`, `mabi`, `width` and the `sha256` of each `.a`. Any status other than zero is a failure, and the cause comes on the stderr of the generator.

### 2.4. Compiler options

| Option | When | What for |
| :--- | :--- | :--- |
| `-isystem<folder>/include` | C++ sources | The `bits/c++config.h` of the variant |
| `-B<folder>/` | Compile and link | The generated `crt0` |
| `-L<folder>` | Compile and link | The generated libraries, before those of the image |

The `--specs=picolibc.specs` and `picolibcpp.ld` stay those of the image, because the build without multilib does not make them.

## 3. Threads

The `libstdc++` without threads is the default. With the `posix` model it is generated over the `pthread.h` of the port, for exceptions, `static` variables, `std::shared_ptr`, `std::thread`, `std::mutex` and `std::condition_variable`.

| Where | How |
| :--- | :--- |
| `compile`, automatic | A C++ test (`toolchain.cxx`) with `FreeRTOS.h` and `pthread.h` in the include folders |
| `compile`, chosen | `toolchain.threads: posix` or `single` |
| `build-libs` | `--threads posix --pthread-include <folder>` |

The Tools calls `libs-build ... --threads posix` with the folder in `LIBS_PTHREAD_INCLUDE`; a folder without `pthread.h` is refused. The cache key gets the model and the digest of the headers of that folder, and `stamp.json` carries `threads`. The C++ compile gets `-D_GLIBCXX_GTHREAD_USE_WEAK=0`, because in a static link a weak reference to `pthread` brings no definition. The image has no library with threads, so they are always generated. The program links the `pthread` implementation of the port through its own sources (`paths.sources`).

## 4. Rust

The target and the extensions come from the `-march`. Extensions that the `rustc` does not know are left out.

| Core | Target | Extensions |
| :--- | :--- | :--- |
| 32 bits, base I | `riscv32i-unknown-none-elf` | `-C target-feature` with those of the core |
| 32 bits, base I with `A` | `riscv32imac-unknown-none-elf` | Those of the core on, and off those of the target it lacks |
| 32 bits, base E | `riscv32e-unknown-none-elf` | `-C target-feature` with those of the core |
| 64 bits | A JSON specification of its own, `riscv64i` or `riscv64e` | Inside the specification |

`cargo build --release -Zbuild-std=core,alloc` runs with `RUSTC_BOOTSTRAP=1` on the stable toolchain, in an empty crate, with `debug = 2`, `panic = "abort"` and embedded bitcode, to serve a program with `lto`. The result becomes a `sysroot` in the `rust-<target>-<digest>` folder, where the digest covers the version and commit of the `rustc`, the target and the extensions. A new Rust version makes another folder. The folder is valid when each library has the hash of the stamp and, for a target with a specification, `<target>.json` is the one of the key.

The program uses the `sysroot` without `-Zbuild-std`:

```bash
RUSTFLAGS="$(riscv-tools build-libs --rust --march rv32imc --mabi ilp32 --print-flags)" \
  cargo build --release --target riscv32i-unknown-none-elf
```

A 64-bit target comes with the JSON path in `target` and needs `-Zjson-target-spec` and `RUSTC_BOOTSTRAP=1`, given in `cargo_flags` and `env` of the JSON.

The first generation downloads from the `cargo` index the dependencies of the standard library that `CARGO_HOME` does not have yet.

## 5. Use by `compile`

`compile` uses the cache of the project without configuration when the machine has `libs-build` and its sources (`<prefix>/libs-src`, or `LIBS_SRC`; the `LIBS_PREFIX` variable replaces `<prefix>`, which by default is that of the toolchain), including `gcc-support` in the image with the mark of section 2.2. For each test that links a C library (`toolchain.specs`, `libc: picolibc` or C++), it resolves the `-march` of the header, generates the variant if the image does not have it and puts the options of section 2.4 on the line. `toolchain.libs_cache` replaces the folder and `false` turns it off; `toolchain.libs_build` replaces the generator.

## 6. Debugging

`compile` uses `-g`, and `core` and `alloc` come with debug information. The cache gets the `gdbinit` file, with a `set substitute-path` for each path the debug information records.

```bash
riscv32-unknown-elf-gdb -x build/libs/gdbinit program.elf
```

| Recorded path | Source used |
| :--- | :--- |
| `../../src` (picolibc) | `<prefix>/libs-src/picolibc` |
| `/gcc-src/gcc` (`libstdc++`) and `/src/gcc` (`libgcc`) | `<prefix>/libs-src/gcc` |
| `/rustc/<commit>` | The `rust-src` of the `sysroot` of the `rustc` |

A `sources` object in `stamp.json`, from the recorded path to the folder, wins over the first two.

## 7. Cache and lock

The generation runs in a temporary folder of the cache itself and takes its place by renaming, so nobody sees a half-made folder. A file lock per key (`.<folder>.lock`, with `flock`) makes two processes that ask for the same variant generate it once: the second waits and finds the folder ready. A folder that fails the check is swapped by renaming, and `gdbinit`, which gathers the lines of every key, has a lock of its own and is replaced whole.

## 8. Module layout

| File | Role |
| :--- | :--- |
| `key.py` | The C and C++ key, the width and the removal of the neutral extensions |
| `image.py` | Reading the commits in `.tag` and `.picolibc.tag` |
| `choice.py` | The decision between the image and the generation |
| `stamp.py` | Reading and checking the `stamp.json` and the hashes |
| `cache.py` | The folders, the lock, the temporary folder and the publication |
| `generate.py` | The call of `libs-build` and the single generation per key |
| `resolve.py` | The whole C and C++ request and the compiler options |
| `rust_target.py` | The Rust target and extensions |
| `rust.py` | `cargo -Zbuild-std`, the `sysroot` and its check |
| `threads.py` | The choice of the threading model and the digest of the headers |
| `debug.py` | The `gdbinit` |
| `integration.py` | What `compile` asks for, once per request |

## 9. Tests

`tests/test_libs_build.py` uses a fake GCC (the one of `check-multilib`) and a fake `libs-build` in bash that follows the interface of section 2.3. It checks the key, the commits, the decision, the single generation, a changed hash, the stamp of another key, the failure of the generator, four requests at once, the options of `compile` and the command. `tests/test_libs_build_rust.py` uses a fake `rustc` and `cargo` for the target, the `sysroot`, the single generation, the failure and the command. `tests/test_libs_build_threads.py` covers the threading model of section 3, in the key, in `compile` and in the command. `tests/test_libs_robustness.py` covers the `gdbinit` under its lock, the swap of a folder already published, the reading of the variants, the normalization of the `-march` and the refusals of an invalid stamp or target specification.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

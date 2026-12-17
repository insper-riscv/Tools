# `libs_build`

Generates on demand the libc, the libm, the `libstdc++` and the `libsupc++` of a `-march` and `-mabi` pair that the image does not carry prebuilt, and keeps the result in a cache of the project. The `ci-elf` image carries only a small set of variants. The rest comes from the `libs-build` of the image in about 2 minutes, with the same output the prebuilt one would have.

## 1. The command

The command is `build-libs` and needs no `--config`. The request comes from one of the modes of [`check-multilib`](multilib.md): `--march` with `--mabi`, `--platform` or the global `--profile`.

```bash
uv run riscv-tools build-libs --march rv32imc_zca_zcb_zcmp_zmmul --mabi ilp32
uv run riscv-tools --profile rv32im_zicsr build-libs --print-link-flags
uv run riscv-tools --root <project> build-libs --platform src/de0-cv/platform.yaml --json
```

| Option | Effect |
| :--- | :--- |
| `--cache` | The cache folder; `build/libs` under `--root` by default |
| `--gcc`, `--readelf` | The compiler of the toolchain and its `readelf`, as in `check-multilib` |
| `--prefix` | The toolchain folder with the `.tag` and `.picolibc.tag` files; by default the one above the `bin` of `--gcc` |
| `--libs-build` | The generator of the image; `libs-build` by default |
| `--dry-run` | Does not generate: says where the libraries are, if anywhere |
| `--print-link-flags` | Prints only the link options, for a script or an SDK |
| `--json` | Prints the JSON document of the Tools instead of the text |

## 2. Decision

The `-march` of the request first loses the extensions that do not change the code of a library (`Zicsr`, `Zifencei`, `Zicntr`, `Zihpm` and `Zihintpause`), so that two requests that differ only by them use the same library. Then the command asks the compiler of the image, through the [`multilib`](multilib.md) module, the architecture the request expands to, and compares it with the variants of the GCC and with the default one.

| Situation | Result |
| :--- | :--- |
| Some variant has the same width, the same ABI and the same extensions, and its `libc.a` and `libstdc++.a` are in the folder of the variant | The image serves; nothing is generated and there is no link option |
| No variant matches, or the GCC lists the variant but the image does not carry its files | The command uses the cache and, if it is missing, calls `libs-build` |

The GCC lists every variant it was built with, even those the image left without a library, and then the driver falls back to the library of another folder. That is why the existence of the files in the folder of the variant counts too.

## 3. Cache

Each key has its own folder at `<cache>/<march>-<mabi>-<width>-<digest>`, and the digest is the SHA-256 of the five fields of the key.

| Field | Where it comes from |
| :--- | :--- |
| `march`, `mabi` | The request, without the extensions of section 2 |
| `width` | 32 or 64, read from the `march` |
| `picolibc_commit` | The first line of `.picolibc.tag`, in the toolchain prefix |
| `gcc_commit` | The first line of `.tag`, in the toolchain prefix |

A folder is valid only when its `stamp.json` repeats the key, the files `libc.a`, `libstdc++.a`, `libsupc++.a`, `picolibc.ld` and some `crt0*.o` exist, and the SHA-256 of each `.a` is the one of the stamp. A library changed by hand, or from another image, is generated again.

The generation runs in a temporary folder of the cache itself and takes its place by renaming, so nobody sees a half-made folder. A file lock per key (`.<folder>.lock`, with `flock`) makes two processes that ask for the same variant generate it once: the second waits and finds the folder ready. The first generation warns on stderr that it takes about 2 minutes.

## 4. Interface with the image

The Tools calls

```bash
libs-build --march <string> --mabi <abi> --width 32|64 --out <folder>
```

and expects in the folder `libc.a`, `libm.a` (when it exists), `libstdc++.a`, `libsupc++.a`, `crt0*.o`, `picolibc.ld` and the `stamp.json` with `picolibc_commit`, `gcc_commit`, `gcc_version`, `march`, `mabi`, `width`, `flags` and the `sha256` of each `.a`. Any status other than zero is a failure, and the cause comes on the stderr of the generator.

## 5. Link and `compile`

The link options are `-L<cache folder>`. The driver puts the `-L` of the command line before the folders of the image, so the `libc.a` and `libstdc++.a` of the cache win over those of the image. `picolibc.specs` stays the one of the image, because the build without multilib does not make one, and the `picolibcpp.ld` and the `crt0` that the cache does not carry come from it too.

`compile` uses the cache when `toolchain.libs_cache` (relative to the project root) is set. For each test it resolves the `-march` of the header, generates the variant if it is missing and puts the `-L` on the compile and link line. With the library in the cache, the C++ test skips the check that the image has the `libstdc++` of the variant. `toolchain.libs_build` replaces the generator.

```yaml
toolchain:
  libc: picolibc
  cxx: true
  libs_cache: build/libs
```

## 6. Module layout

| File | Role |
| :--- | :--- |
| `key.py` | The cache key, the digest, the width and the removal of the neutral extensions |
| `image.py` | Reading the commits in `.tag` and `.picolibc.tag` |
| `choice.py` | The decision between the image and the generation |
| `stamp.py` | Reading and checking the `stamp.json` and the hashes |
| `cache.py` | The folders, the lock, the temporary folder and the publication |
| `generate.py` | The call of `libs-build` and the single generation per key |
| `resolve.py` | The whole request and the link options |
| `integration.py` | What `compile` asks for, once per request |

## 7. Tests

`tests/test_libs_build.py` uses a fake GCC (the one of `check-multilib`) and a fake `libs-build` in bash that follows the interface of section 4. It checks the key and the digest, the commits, the decision, the single generation, a changed hash, the stamp of another key, the failure of the generator leaving no folder behind, four requests at once, the options of `compile` and the command.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

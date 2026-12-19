# `multilib`

Checks which library (picolibc, `libgcc` and `libstdc++`) a `-march` and `-mabi` pair links with. The GCC picks one of the prebuilt variants of the toolchain and, when none matches, uses the default library without saying so. The program then links, and the problem only shows on the hardware, as an illegal instruction, or in performance, as a multiplication done in software.

## 1. Modes

The command is `check-multilib` and needs no `--config`. Each run uses one mode.

| Mode | What it checks |
| :--- | :--- |
| `--march X --mabi Y` | The pair given |
| `--profile NAME` (global option) | The pair the Tools derives from the profile |
| `--platform FILE` | The pair of the `core` block of the platform |
| `--profile NAME` with `--platform FILE` | The profile in place of the one of the platform, with its extras |
| `--all [DIR ...]` | Every platform and every profile of every profile specification of the folders (without one, `--root`) |

A platform is any YAML with a `core` block with `xlen`, `base` and `extensions`, and the `hints` of a `new-project` target count as extensions. A profile specification is the YAML that [`profiles`](profiles.md) expands, such as the `profiles/matrix.yaml` of the Core. The folders `.git`, `.venv`, `venv`, `node_modules` and `build` are left out. Repeated pairs are checked once, with every source. Submodules have to be on disk to be searched.

With the bit manipulation the matrix of the Core has more than a hundred thousand profiles, so `--all` checks a sample (each extension alone and spread combinations) and the profiles that pick a library (the base, `M`, `Zmmul` and `B`), not every profile.

```bash
uv run riscv-tools check-multilib --march rv32imv --mabi ilp32
uv run riscv-tools --profile rv32im_zicsr check-multilib
uv run riscv-tools --root <Platform> check-multilib --platform src/test/board/de0-cv/platform.yaml
uv run riscv-tools check-multilib --all <Core> <Insper-RISC-V> --json
```

| Option | Effect |
| :--- | :--- |
| `--gcc` | The compiler of the toolchain, `riscv32-unknown-elf-gcc` by default |
| `--readelf` | The `readelf` of the toolchain, by default the one beside `--gcc` |
| `--libs-build` | The generator of the image, `libs-build` by default; with its sources, a variant without prebuilt library passes |
| `--json` | Prints the JSON document of the Tools in place of the text |

## 2. How it checks

1. Compiles an empty object with the pair and reads the architecture that the compiler itself records in it, implied extensions included (`M` brings `Zmmul`, `V` brings `F` and `D`).
2. Asks for the folder of the variant (`-print-multi-directory`) and for the path of `libc.a`, `libm.a`, `libgcc.a`, `crt0.o`, `libstdc++.a` and `libsupc++.a`, always with `--specs=picolibc.specs`.
3. Reads every object of those files with `readelf -h -A`. The width and the ABI come from the ELF header, and the architecture from the `Tag_RISCV_arch` attribute. The folder name decides nothing.

The attribute tells which extensions the compiler was allowed to use, not which instructions it emitted. The check is therefore conservative, and fails a library built with an extension to spare even when no instruction of it is in the code.

## 3. Results

| Code | Severity | When |
| :--- | :--- | :--- |
| `march-refused` | Error | The GCC refuses the pair |
| `root-fallback` | Error | The default library was picked and it is not the right one, because it has another width or ABI or because a variant with no extension to spare serves better |
| `wrong-width` | Error | The library has another width |
| `abi-mismatch` | Error | The library was built for another `-mabi` |
| `extra-extension` | Error | The library uses an extension the request does not have |
| `no-arch-attribute` | Error | No object of the file records the architecture, so it cannot be checked |
| `library-missing` | Error or warning | File not found, an error for the ones of C and a warning for the ones of C++ |
| `library-generated` | Note | The image does not carry the library of the variant, but `libs-build` and its sources are there and generate it; only the files the image carries in the folder of the variant are checked |
| `empty-library` | Note | The file has no object, so it has no code |
| `partial-arch-attribute` | Note | Only some objects of the file record the architecture |
| `unused-extension` | Note | Extensions asked for that the library does not use |

A request passes when it has no error. The default library is right when no compatible variant offers more than it. That is the case of `rv32i_zicsr`, because the variants with `Zicsr` require `F`.

| Output | Meaning |
| :--- | :--- |
| Text | One block per pair, with `OK` or `FAIL`, the folder picked, the sources and the findings, and the count at the end |
| `--json` | The [envelope of the Tools](app_api.md), with `data.requests` (pair, expanded architecture, folder, libraries with extensions and ABIs, findings) and `data.unreadable` (invalid files). A failure has `error.code` equal to `check_failed` |
| Status | `0` when everything passes and `1` when a request fails, a file cannot be read or the toolchain is missing |

It needs the toolchain on `PATH`, which the `ci-elf` and `dev_tools` images of [Infra](https://github.com/insper-riscv/Infra) carry.

## 4. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_multilib.py` | The reading of the architecture, of the headers and of `readelf`, each result code with a fake GCC and `readelf`, the discovery of platforms and specifications, the modes, statuses and JSON of the command and, where there is a toolchain, the default pair and the refusal of `Q` by the real GCC. |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

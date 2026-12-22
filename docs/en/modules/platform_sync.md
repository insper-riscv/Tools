# `platform_sync`

Writes the `config.yaml` of a platform for the project that consumes it. A platform keeps the paths of its `config.yaml` from the root of the repository that owns it, but the project that runs tests on it (Tests, Certification) has that repository as a submodule, and the same paths start one folder deeper. Writing the prefix by hand in each config makes the path of one file change in dozens of places when the platform is reorganized. This module resolves the `extends:` chain of the platform, puts the folder of the submodule in front of each path it owns and writes one complete file, which the variant config of the consumer extends.

## 1. Keys that get the prefix

| Key | Content |
| :--- | :--- |
| `toolchain.specs` | The GCC specs file of the platform |
| `paths.boot_memory`, `paths.boot_memory_linker_script`, `paths.nor_programmer` | Source and linker script of the BOOT_MEMORY and source of the NOR programmer |
| `paths.sources`, `emulator.sources` | C and assembly sources of the runtime and of the Spike substitute |
| `quartus.project_dir` | The Quartus project folder |
| `quartus.generate.platform`, `.out`, `.boards_dir`, `.chips_dir` | Platform, output folder and catalogs of the project that `program` generates with `board generate` before compiling |
| `sim.vhdl_sources`, `sim.python_path` | VHDL sources of the simulation top and the testbench folder |

The consumer's paths (`paths.include_dir`, `paths.build_dir`, `paths.c_dir` and `paths.asm_dir`) and the names (`quartus.project_name`) stay as they are. So does an absolute path.

## 2. Usage

```bash
uv run riscv-tools --root <consumer> platform sync \
  --source Platform/src/test/board/de0-cv/config.yaml \
  --prefix Platform \
  --output tools/riscv_build/config.de0-cv.yaml
```

The written file starts with a header saying it is generated and where it came from. A variant config of the consumer then says `extends: config.de0-cv.yaml` and adds only its own paths.

With `--check` nothing is written, and the command exits with status 1 when the file is missing or differs from what would be written. It is the CI step that stops anyone from editing the file by hand or forgetting to regenerate it after the platform changes.

It does not need `--config`.

## 3. Tests

| Behavior checked |
| :--- |
| The `extends:` chain of the platform is resolved |
| Strings and lists of paths get the prefix |
| The consumer's paths and the names stay as they are |
| An absolute path stays and the input does not change |
| The written file passes `--check` until the platform changes |
| The command runs without `--config` |
| The `Platform` prefix moves every path into the submodule |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

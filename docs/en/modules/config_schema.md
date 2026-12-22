# `config_schema`

🌐 [Português](../../pt-br/modules/config_schema.md) · [English](config_schema.md)

Checks the name and type of each key of `config.yaml` before any command uses them.

## 1. Behaviour

1. Each file read by [`config_files`](config_files.md), with the ones it extends, is checked before the merge.
2. The sections `toolchain`, `isa`, `paths`, `memory`, `emulator` and `run_log` have a schema, written as frozen dataclasses with the type of each key.
3. A key with the wrong type, such as `cxx: maybe` where true or false is expected, is refused. A true or false value does not count as an integer.
4. In the `toolchain`, `emulator` and `run_log` sections, a key the schema does not know, such as a typo, is also refused and the error lists the valid keys. In `paths`, `memory` and `isa`, other modules and the platform add keys of their own, and only the type of the schema keys is checked.
5. The error names the file, the line, the key and what was expected, as in `config.yaml:3: `toolchain.cxx` must be bool, got 'maybe'`, and the command line reports it in one line, without a traceback.
6. The commands read the configuration through typed dataclasses that list only the keys they need. A key with no default is required, and the one that is missing is named with its section, as in ``missing config key `data_base` in `memory` ``.
7. The compiler, the C-to-assembly conversion, the boot memory and the on-demand libraries receive the `toolchain` and `isa` sections already typed, not as a mapping.

## 2. Tests

The tests cover the wrong type with file and line, the unknown key of a closed section, the open sections, the `bool` that is not an `int`, the line map, the typed section and the missing required key.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

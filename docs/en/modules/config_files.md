# `config_files`

🌐 [Português](../../pt-br/modules/config_files.md) · [English](config_files.md)

Reads the configuration files and resolves the `extends:` chain, without loading the defaults of the domain modules.

## 1. Reading rules

1. `extends` names the base file, by a path relative to the one that writes it.
2. The file is merged over the base: mappings combine key by key and any other value replaces the previous one.
3. `memory_map` names the map of the platform, whose addresses and sizes win over what the files say.
4. Each file read is checked against the typed schema of [`config_schema`](config_schema.md), and the error names the line and the key.
5. A chain that returns to a file already read, an invalid YAML or a document that is not a mapping are errors.

The chip catalogue uses the same merge with its own rule to name the base.

## 2. Tests

`tests/test_config_from_platform.py` and `tests/test_config_paths_from_platform.py` read configurations that name a platform.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

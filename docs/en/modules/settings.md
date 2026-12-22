# `settings`

🌐 [Português](../../pt-br/modules/settings.md) · [English](settings.md)

Builds the complete configuration that the commands use.

## 1. Order of the merge

1. The defaults of each module that has a configuration file of its own.
2. The `config.yaml` of the project, read by [`config_files`](config_files.md), which always wins.

The result is delivered as sections of [`config_section`](config_section.md), so a key missing from a `cfg["section"]["key"]` becomes an error that names the section and the key, instead of a traceback.

A new module with defaults of its own enters the list of this module. Code that does not need the defaults reads the file directly through `config_files`.

## 2. Tests

The tests of the commands that read a `config.yaml` go through this module.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

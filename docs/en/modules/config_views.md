# `config_views`

🌐 [Português](../../pt-br/modules/config_views.md) · [English](config_views.md)

Lists the keys each command requires from a section of `config.yaml`.

## 1. Behaviour

1. Each frozen dataclass gathers only the keys of one use: the base and size of the data memory, the base and origin of the instruction memory, the output folder, the files of the boot memory, Spike and others.
2. A key with no default is required, and the one that is missing is named with its section, as in ``missing config key `data_words` in `memory` ``.
3. A key of the wrong type is refused with the name of the section and of the key.
4. The keys the dataclass does not list are ignored, so a platform can add keys of its own.
5. The full schema and the read are in [`config_schema`](config_schema.md).

## 2. Tests

The tests of [`config_schema`](config_schema.md) cover the missing required key, the default of the optional ones and the wrong type.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

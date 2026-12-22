# `mapping_access`

🌐 [Português](../../pt-br/modules/mapping_access.md) · [English](mapping_access.md)

Reads a key of a YAML mapping as a table.

## 1. Behaviour

1. A YAML file arrives as a mapping of loose values, and many keys hold another table.
2. The read returns the table of the key and an empty table when the key is missing or empty.
3. The code that reads platforms, boards and configurations uses this read, instead of repeating the type conversion at each point.

## 2. Tests

The tests of each module that reads a YAML exercise the read.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

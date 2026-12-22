# `run_overrides`

🌐 [Português](../../pt-br/modules/run_overrides.md) · [English](run_overrides.md)

Holds the global options of the command line that apply to the whole command, in a single frozen object.

## 1. Behaviour

1. `--profile`, `--memory`, `--board`, `--board-id` and `--cable` make up a `RunOverrides`, with one field for each.
2. The command line activates the object at the start of the command. The modules that decide from it, the profile and the memories of [`memory_map`](memory_map.md) and the choice of the board, read it through `current`.
3. The object lives in a `ContextVar`, not in a one-element list in each module. `scoped` activates another object during a block and restores the previous one on exit, which isolates each test.
4. With no option active, `current` returns an empty object, and each platform follows its own profile and memories.

## 2. Tests

`tests/test_run_overrides.py` covers the empty object, the change of a single field and the restore on leaving the block.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

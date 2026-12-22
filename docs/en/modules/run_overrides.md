# `run_overrides`

🌐 [Português](../../pt-br/modules/run_overrides.md) · [English](run_overrides.md)

Holds the global options of the command line that apply to the whole command, in a single frozen object.

## 1. Behaviour

1. `--profile`, `--memory`, `--board`, `--board-id` and `--cable` make up a frozen object, with one field for each.
2. The command line builds the object once, at the start of the command, and hands it to each subcommand.
3. Reading the configuration and the platform takes the object. The platform read by [`memory_map`](memory_map.md) and the configuration carry the options that affect them, and the profile, the memories and the choice of the board are decided from them.
4. With no option, the object is empty, and each platform follows its own profile and memories.
5. There is no global state: two reads with different options, in the same run, do not affect each other.

## 2. Tests

The tests cover the empty object, the change of a single field and the restore on leaving the block.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

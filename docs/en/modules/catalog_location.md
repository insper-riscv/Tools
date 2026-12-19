# `catalog_location`

🌐 [Português](../../pt-br/modules/catalog_location.md) · [English](catalog_location.md)

Finds the `boards/` folder of the board catalogue.

## 1. Rule

The catalogue lives in `boards/` in the repository of the platforms, or in `Platform/boards/` when the workspace mounts the `Platform` base as a folder. The second form wins when it exists.

| Function | What it gives |
| :--- | :--- |
| `boards_folder` | The `boards/` folder of a root, whether it exists or not. |
| `find_boards_folder` | The nearest catalogue above a file that has the `families` folder, or nothing. |

## 2. Tests

`tests/test_catalog_location.py` covers both forms of the workspace.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

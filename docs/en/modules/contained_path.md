# `contained_path`

Checks that a path from a configuration or a repository stays inside a folder.

## 1. Purpose

Resolves `..` and symbolic links and refuses a path that is the folder itself or lies outside it. [`quartus_program`](quartus_program.md) uses it before copying and deleting, and [`new_project`](new_project.md) before removing the folder of a submodule. [`calibration`](calibration.md) uses it before deleting the work folder and writing the record.

## 2. Tests

| Behavior checked |
| :--- |
| Absolute paths, `..`, escaping links and the folder itself |
| The submodule path of a clone |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

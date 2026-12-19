# `repo_walk`

🌐 [Português](../../pt-br/modules/repo_walk.md) · [English](repo_walk.md)

Walks the files that belong to a repository, so that the checks agree on what is part of it.

## 1. What is left out

| Folder | Reason |
| :--- | :--- |
| Hidden ones | Not source. |
| Build output (`build`, `sim_build`, `output_files`, `db` and the like) | Generated. |
| `vendor` | Third-party code. |
| Submodules, by `.gitmodules` or by a `.git` entry | Checked in their own repository. |

The module also reads the `tree` section of `paths.yaml`, the paths and addresses of the submodules and finds the folder of a module in a project.

## 2. Tests

The checks that use the walk exercise it in `tests/test_tree_check.py` and `tests/test_vhdl_style.py`.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

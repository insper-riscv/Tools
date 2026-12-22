# `sources`

Prints the ordered list of the files of a target, read from the `provides` manifests of the repositories. The source lists of the `config*.yaml`, of `tests.json` and of the Quartus project repeat the same paths in several places, and adding a file meant editing all of them. With the manifest, each file is declared once in the repository that owns it, and this module builds the list of any target from it.

## 1. Resolution

The target is a component, written as `<repository>/<component>`; a name without a prefix is a component of the repository at the root. The output has the components of `requires` before the target, depth first and in the order the manifest lists them, and then the `sources` of the component itself in the declared order. No file appears twice, and the paths come out relative to the root, also for files of repositories mounted below it.

The manifests read are the one of the root itself and the ones of the repositories mounted below it: the submodules of `.gitmodules`, those of the submodules below them (a root whose only submodule is the `Platform` reaches the modules as `Platform/Core`, `Platform/Memory` and so on, and a root that lists the modules itself reaches them as `Core` and `Memory`) and `src/common`. A repository seen twice keeps the first folder found. The files of a submodule never come from the folder listing of the root, only from the manifest of the submodule itself, and a `requires: <repository>/<component>` follows into that manifest when the other repository declares `provides`. The manifest format is in [tree_check](tree_check.md).

## 2. Generated configuration package

The `config_pkg.vhd` of the Common-Components is the default package of constants, and the platform generates another with the same unit name (see [config_package](config_package.md)). The list keeps a single file with that name, the one from a repository that is not the Common-Components, at the position where the default would be, so every unit that uses it comes after it. With no generated one in the list the default stays.

## 3. Variants

`--variant asic` replaces whole components with the ones of the ASIC target before following their `requires`. The components that depend on the replaced one do not change.

| Component | In the `asic` variant |
| :--- | :--- |
| `Memory/block_ram` | `Memory/block_ram_asic` |
| `Peripherals/gpio_pads` | `Peripherals/gpio_pads_asic` |

## 4. Board resources

A component may declare in `needs` the board resource types it depends on (`block_ram`, `sdram`, `sram`, `nor`, `onchip_flash`, `serial_flash`, `vjtag`). The file listing ignores the key. The board validator walks the same closure and unites the `needs` of the components it reaches (see [board_check](board_check.md)).

## 5. Errors

The command exits with status 2 and a `sources:` line when a manifest is malformed, when the repository or the component of a target or of a `requires` is not found, and when the requirements form a cycle.

## 6. Tests

| Test | What it verifies |
| :--- | :--- |
| `tests/test_manifest_sources.py::test_sources_orders_dependencies_first` | The requirements of another repository come before the target. |
| `tests/test_manifest_sources.py::test_sources_rejects_unknown_targets` | A missing component, repository or manifest fails. |
| `tests/test_manifest_sources.py::test_the_repository_name_defaults_to_the_folder` | Without `repository`, the root folder gives the name. |
| `tests/test_manifest_sources.py::test_the_subcommand_prints_and_fails` | The command prints one path per line and exits with 2 on an error. |
| `tests/test_sources_workspace.py::test_a_top_resolves_requires_across_the_submodules` | A top resolves `requires` of Core and Memory, which in turn need the Common-Components, with no repeated file. |
| `tests/test_sources_workspace.py::test_a_root_with_only_the_platform_follows_its_nested_modules` | A root whose only submodule is the Platform mounts `Platform/Core`, `Platform/Memory` and `Platform/Common-Components`. |
| `tests/test_sources_config_pkg.py` | The generated `config_pkg` takes the place of the default, in any order of `requires`, and without it the default stays. |
| `tests/test_sources_workspace.py::test_a_leaf_reaches_the_common_components_at_src_common` | A repository that mounts the Common-Components at `src/common` finds it there. |

## 7. Usage

```bash
uv run riscv-tools --root <repository> sources core
uv run riscv-tools --root <repository> sources Core/core Memory/cache
```

It needs no `--config`.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

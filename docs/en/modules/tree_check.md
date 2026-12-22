# `tree_check`

Checks that the tree of a repository follows the layout all of them share. The repositories of the project swap submodules, documents and configuration files, and each one fails only when somebody trips on what was left out of place: a `README` without its English half, a VHDL file in a folder the build does not read, a folder with a space in its name that Quartus splits in two. This module reads the tree and fails on the first change that strays from the layout, so a move of files is checked before anything is built.

## 1. Rules

Each rule looks at one aspect of the tree and applies to some kinds of repository. The kind decides which rules run.

| Rule | What it checks | Kinds |
| :--- | :--- | :--- |
| `standard-files` | The files every repository of the kind has: licence, `README`, `CONTRIBUTING`, `AUTHORS`, `CITATION.cff`, `.gitignore` and `.github/workflows`; in the VHDL ones also `Makefile`, `paths.yaml`, `pyproject.toml`, `uv.lock`, `src/` and, in `tests/python/`, `runner.py`, `tests.json` and `unittests/`; in those with proofs, `formal/run.py` (the old `formal/run.sh` still counts, so the repositories can move one at a time) | all |
| `language-pairs` | `README`, `CONTRIBUTING` and `AUTHORS` exist in both languages, and every `.md` of `docs/pt-br/` has its mirror in `docs/en/` with the same path, except the `.en.md` twins, which a language folder does not need | all |
| `vhdl-location` | No `.vhd` outside `src/`, `base/src/` and `tests/vhdl/` | VHDL |
| `common-submodule` | Common-Components is mounted at `src/common` | `core`, `memory`, `peripherals` |
| `folder-names` | Folder names in lowercase letters, digits, hyphen, dot and underscore, with no space or accent | VHDL |
| `entity-coverage` | Every RTL entity of `src/` and `base/src/` has an entry in `tests/python/tests.json` with it (or the testbench `<name>_tb`) as `toplevel` and its file in `sources`; every entity of the `formal` table has its proof in `formal/` | VHDL |
| `manifest` | The `provides` section of `paths.yaml` lists each `.vhd` of `src/` and `base/src/` exactly once, only files that exist, and acyclic requirements; without the section the rule checks nothing. It also checks the shape of the `ipxact` and `interfaces` sections (see [ipxact](ipxact.md)) | VHDL |
| `provides-required` | `paths.yaml` declares the `provides` section; a VHDL repository that loses it (through a merge or a rewrite of the file) fails instead of silently turning off the `manifest` rule and `riscv-tools sources`. The `tree.require_provides` key changes the default of the kind | all (requires it on the VHDL kinds) |

The `vhdl-style` rule is optional and only runs when `--only` names it, because the CI has a step of its own for style.

| Rule | What it checks | Kinds |
| :--- | :--- | :--- |
| `vhdl-style` | The VHDL files follow the style guide, as `check-vhdl-style` checks it (see [vhdl_style](vhdl_style.md)) | VHDL |

The `purity` rule is optional too and only runs when `--only` names it, because each repository turns it on once its vendor names are inside the vendor folders.

| Rule | What it checks | Kinds |
| :--- | :--- | :--- |
| `purity` | No board, FPGA family, device or vendor primitive name in a file outside the vendor folders (see [Purity](#3-purity)) | VHDL |

The coverage rule leaves out simulation models (folders `sim` and `tests`), `vendor/` code, Quartus IPs (including every file whose text cites `altera_mf`) and the files of FPGA family folders, such as `cyclone-v/` and `max-10/`. The proof of an entity is `formal/<name>.sv`, `formal/<name>_props.sv` or `formal/<name>/props.sv`, or the files the `formal` table names for it. An exception excuses only the entity test, never the proof.

The kinds are `common-components`, `core`, `memory`, `peripherals`, `top`, `tests`, `certification`, `infra` and `tools`. The first five are the VHDL ones. Only `common-components` has no `formal/`.

The walk leaves out hidden folders, build output (`build`, `sim_build`, `output_files`, `db`, `incremental_db`), third-party code in `vendor/` and any folder that is a repository of its own, such as a submodule, whose layout is checked in its own repository. A submodule is recognized by the path declared in the root `.gitmodules`, so a copy without `.git` (made by `rsync`, for instance) also leaves it out, and by a `.git` entry inside the folder. Every rule that lists files uses this same walk: the `.vhd` files of `src/common` belong to the manifest of Common-Components and do not enter the `manifest`, `entity-coverage`, `vhdl-location`, `folder-names` and `vhdl-style` rules of the repository that mounts it.

## 2. Configuration

No `config.yaml` section. The `paths.yaml` of the repository may have a `tree` section with the folders that are identifiers of the ISA or of a peripheral and so keep their capitals.

```yaml
tree:
  identifier_folders: [I, M, Zicsr, Zicntr, Zihpm, Zifencei, Zicclsm, ISA]
```

The coverage rule reads the `coverage` subsection. The `formal` table is a list of entities or a map from the entity to the files of its proof. The exceptions (for example a wrapper that only instantiates an IP) always carry their justification, and an exception without text or for an entity that does not exist is a problem.

```yaml
tree:
  coverage:
    formal:
      sdram_arbiter: []
      axi_master_bridge: [formal/axi_master/props.sv]
    exceptions:
      boot_memory_shell: only instantiates the IP, covered by synthesis and the board
```

The `manifest` rule reads the `provides` section at the root of `paths.yaml`. Each component lists in `sources` its files in the order GHDL analyzes them and in `requires` the components it needs: a name without a prefix belongs to the same repository, and `<repository>/<component>` to another one. The repository name comes from the `repository` key at the root, or from the folder when it is absent. A component without `sources` and with `requires` only groups others (the top of a generated board uses it to give the source list of the project). A component may also have `needs`, the list of board resource types it depends on; a type outside the known set is a manifest problem.

```yaml
repository: Core
provides:
  Zicntr:
    requires: [constants]
    sources: [src/Zicntr/counter64.vhd, src/Zicntr/tick_divider.vhd]
```

The `provides-required` rule demands the section on the five VHDL kinds. A repository that must not have it writes `require_provides: false` in the `tree` section, and a kind that is not VHDL asks for the section with `require_provides: true`. Any other value is a problem.

```yaml
tree:
  require_provides: true
```

## 3. Purity

The portable part of a repository (the SoC, the core, the memories) talks to its neighbours through interface contracts and does not name a board, a family or a vendor primitive. Those names live in the vendor folders (`altera/`) and in the board data (`boards/`). In the same walk as the other rules, the `purity` rule reads the files outside those folders and reports each term it finds, with the first line and the count:

```text
TREE purity src/instruction memory/Cyclone-V/flash.vhd:2: primitives:altsyncram* (4x) outside the vendor folders
```

The terms are data. The file `src/riscv_tools/tree_check/purity.yaml` carries the defaults in five groups: `primitives` (`altsyncram`, `altpll`, `altera_*`, `sld_virtual_jtag`, `intended_device_family`), `families`, `boards`, `devices` and `idcodes`. The comparison ignores case, has a word boundary on the left, accepts a hyphen, an underscore, a space or nothing where the term has `-` or a space, and refuses a letter right after the term unless it ends in `*`. The same file names the vendor folders (`altera`, `boards`, at any depth, case-insensitive) and the extensions read (`.vhd`, `.vhdl`, `.v`, `.sv`, `.vh`).

The `paths.yaml` of the repository adds to this data in the `purity` subsection of the `tree` section: `terms` (group and terms), `vendor_folders`, `suffixes` and `exceptions`. An exception is a path, a folder or a pattern (`fnmatch`) with its justification. An exception without justification and one that excuses no file are problems.

```yaml
tree:
  purity:
    terms:
      boards: [new-board]
    vendor_folders: [intel]
    exceptions:
      src/legacy/top.vhd: wrapper kept until the board package exists
```

## 4. Rule selection

The `--only` option restricts the check to the listed rules. A rule that does not apply to the kind is an error, not an empty step.

## 5. Tests

| Behavior checked |
| :--- |
| A tree that meets every rule passes. |
| Each missing standard file is reported by name. |
| The kind without proofs does not need `formal/run.py`. |
| A repository that still has `formal/run.sh` passes. |
| With neither `run.py` nor `run.sh`, the reported problem names `formal/run.py`. |
| A `README` without its English half is reported. |
| A document without its mirror in the other language is reported both ways. |
| A `.vhd` outside `src/` and `tests/vhdl/` fails. |
| Build output and submodule folders are not checked. |
| Common-Components must be declared at `src/common`. |
| The submodule at `src/common` must be Common-Components. |
| Without `.gitmodules`, the submodule is not mounted. |
| The `manifest` rule does not ask for the files of a mounted submodule. |
| A copy without `.git` also leaves out the submodule of `.gitmodules`. |
| `entity-coverage` and `vhdl-location` skip the files of the submodule. |
| Only the paths of `.gitmodules` are left out. |
| Space, accent and capitals in a folder name are reported. |
| The identifiers listed in `paths.yaml` keep their capitals. |
| Third-party code keeps the names it came with. |
| The VHDL rules do not apply to the other kinds. |
| A kind or rule that does not exist or apply fails. |
| The command prints OK, or exits 1 listing the problems, or 2 on an unknown rule. |
| The subcommand runs without `--config`. |
| `entity-coverage` and `manifest` run by default on the VHDL kinds, and `vhdl-style` only with `--only`. |
| A test with the entity as `toplevel` and its file in `sources` covers it. |
| The `toplevel` `<name>_tb` counts as the entity. |
| A system test that only lists the file does not cover the entity. |
| A `toplevel` without the file in `sources` fails. |
| Simulation models, IPs and `vendor/` need no test. |
| An exception needs its justification and a stale one fails. |
| Each entity of the `formal` table needs the file of its proof. |
| `<name>_props.sv`, `<name>/props.sv` and a file named in the table count as the proof. |
| An exception excuses the entity test and keeps the proof required. |
| The `manifest` rule reports a malformed `interfaces` section. |
| Without the `provides` section, the `manifest` rule checks nothing. |
| Each file listed once and existing passes. |
| A missing file, a file listed twice, a file with no component, an unknown requirement and a cycle are reported. |
| A component without `sources` and without `requires` is reported. |
| A component without `sources` and with `requires` only groups and passes. |
| A VHDL repository without the `provides` section fails. |
| Without `paths.yaml` there is no section either. |
| Declaring the section meets the rule on every kind. |
| A malformed section is a problem for the `manifest` rule, not an absence. |
| `require_provides: false` waives the section on a VHDL kind. |
| `require_provides: true` requires the section on a non-VHDL kind. |
| Only `true` or `false` is accepted. |
| A `check-tree` without `--only` already catches the loss. |
| Naming `vhdl-style` in `--only` reports the deviations of the guide. |
| A file that names no board, family or primitive passes. |
| Each primitive of the data is reported with file and line. |
| Case, hyphen, underscore and a missing separator are the same board. |
| Family, device and JTAG IDCODE are board names too. |
| `altera/` and `boards/` may name vendor, family and board at any depth. |
| The word boundary lets `alteração` and `altera o valor` through. |
| Documents and board files are not RTL sources. |
| Many hits of one term in a file make a single problem. |
| A path, a folder and a pattern cover the files they match. |
| An exception without justification or without a file to excuse is a problem. |
| `paths.yaml` adds to the data without replacing it. |
| Changing `purity.yaml` changes the verdict: nothing is in the code. |
| The folders of `.gitmodules` are left out. |
| The default run leaves it out and the kinds without VHDL reject it. |
| The command exits 1 with a `TREE purity` line, or 0 when clean. |

## 6. Usage

```bash
uv run riscv-tools --root <repository> check-tree --kind core
uv run riscv-tools --root <repository> check-tree --kind core --only standard-files,language-pairs
uv run riscv-tools --root <repository> check-tree --kind core --only purity
```

No `--config` needed. Status 1 and one `TREE` line per problem; made for the CI of each repository, before and after every move of files.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

# `extensions`

Holds the single table of extensions of the project and checks, in each repository, what comes from it. A new extension enters with one row in the table and one `src/<name>/` folder in `Core`.

## 1. The table

The table is `src/riscv_tools/extensions/table.yaml`. The order of the rows is the order of the declarations in the `config_pkg`.

| Key | Meaning |
| :--- | :--- |
| `name` | Name of the extension |
| `constant` | Constant of the `config_pkg` |
| `switch` | Key used by the Tools and in the generated packages; without it, the constant in lower case |
| `section` | Group of the declaration: `memory`, `base`, `misa`, `bitmanip`, `compressed`, `control` or `hint` |
| `default` | Value in the default `config_pkg`; without the key, `false` |
| `comment`, `generated_comment` | Comment of the declaration, and the one of the generated package when it differs; `{Name}` becomes the constant of that row |
| `rank`, `map_rank` | Position in a profile name and in the `-march`, and in the package of the map |
| `matrix` | The extension is in the profile matrix of `Core` |
| `march` | Extension outside the matrix that also goes into the `-march` |
| `optional` | May come as an extra when the matrix of the project does not list it |
| `isa` | Goes into `isa_string`; without the key, `true` |
| `letter` | Letter of `misa` and of the base name |
| `hidden_by` | Extension that hides this one in `isa_string` |
| `implies` | What it turns on |
| `folder` | Folder in `src/` of `Core`; its `.vhd` files are the sources |
| `uses` | Components the folder requires |
| `boot` | Order of the `boot.inc` fragment, when there is one |
| `planned` | The extension has no hardware: the constant is declared, and nothing offers it |
| `group` | The row names the set of `implies`, and with all of it on the profile uses the group name |
| `misa` | Letter of the `misa` bit that the row turns on without entering the base name |
| `derived` | Constant that `misa` and `isa_string` use in place of `constant` |

The `shared_folders` key covers a `Core` folder that has no row, because it comes from a parameter and not from an extension. For each one, it lists the extension folders that the component requires, and those folders do not enter `core`:

```yaml
shared_folders:
  Smpmp: [Smepmp]
```

The `rules` list says what each combination requires. With any extension of `when` on, all of `requires` are on too. Each rule is an `assert` of `check_config`, and the Tools check it when they build the package of a platform.

The `riscv_profiles` list of the same table says what each RISC-V profile requires: `xlen`, `base` and `requires`. From it come the check of `core.riscv_profile` ([memory_map](memory_map.md)) and the `assert`s of `ISA_PROFILE` in the `config_pkg`.

A row with `planned: true` stays out of the profile matrix, the `core` block, the extras and `--set`, and the `config_pkg` always has it `false`. Whoever delivers the hardware deletes the key, and an extension with hardware cannot turn on one without.

The `parameters` list declares the constants that choose a circuit, a size or a feature (`MUL_IMPL`, `PRIV_PMP_ENTRIES`, `DBG_TRACE`).

| Key | Meaning |
| :--- | :--- |
| `name` | Name of the constant |
| `type` | Enumerated type; `boolean` for one that turns something on or off, without `values`; without the key, a number |
| `values`, `default`, `comment` | Accepted values, value in the default package and comment of the declaration |
| `planned` | No hardware: `--set` does not accept it, and the `config_pkg` only takes its default |
| `planned_values` | Values declared in the type but refused |

Each item of `parameter_rules` refuses a combination and becomes an `assert` of `check_config`.

| Key | Meaning |
| :--- | :--- |
| `parameter` | Parameter or extension constant, or a list of them, which gives one rule per name |
| `is` | Values that make the rule apply; without the key, a parameter off its default or an extension turned on |
| `also` | Further conditions for the rule to apply |
| `needs` | What must hold; each name with a list of accepted values or `{not: [..]}` |
| `not_on` | Targets (`target` of the platform) that refuse the combination; only the Tools check it |
| `message` | Message of the Tools and of the `assert`; `{parameter}` becomes the name |

An item of `riscv_profiles` may have `parameters`, with the values each parameter accepts in that profile:

```yaml
riscv_profiles:
  - name: Example32
    xlen: 32
    base: I
    requires: [Zicsr]
    parameters: {PRIV_PMP_ENTRIES: [16, 64]}
```

## 2. What comes from it

| Repository | File | Content |
| :--- | :--- | :--- |
| `Common-Components` | `src/config_pkg.vhd` | Declarations, `isa_string` and `check_config` of the extensions |
| `Core` | `paths.yaml` and `profiles/` | Components, sources and the profile matrix |
| `Core` | `formal/netlist.py` and `formal/configs.yaml` | Decoders of the `decode_hub` proof |
| `Core` | `tests/boot/check.S` | `#include` of the boot fragments |
| `Core` | `src/Zicsr/csr_value_consts.vhd` | Bits of `misa` |
| `Platform` | `src/boot/boot_core.S` | `#include` of the boot fragments |

Inside the Tools, the `-march`, profile and extras lists and the generated `config_pkg` read the same table. The `*_consts.vhd` and `*_pkg.vhd` packages of a folder go into the `constants` component, and the other files into the component of the extension.

## 3. Use

```bash
riscv-tools --root . extensions           # fails when a file is out of date
riscv-tools --root . extensions --write   # rewrites the stale ones
```

`--table FILE` uses another table in place of the one of the package.

The comparison ignores the alignment with spaces, and an up to date file is not touched. A new source goes to the end of the list, or before what uses it.

The decoder of a new extension still has to be instantiated in `decode_hub` and tested, which does not come from the table.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

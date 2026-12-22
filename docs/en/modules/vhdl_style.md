# `vhdl_style`

Makes the [VSG](https://vhdl-style-guide.readthedocs.io) check the style of the VHDL files of a repository, with the configuration and the local rules of the project. The style guide is the [VHDL guide of the organisation](https://github.com/insper-riscv/.github/blob/main/contributing/pt-br/vhdl.md), and each repository used to learn that a file breaks it only when somebody reviewed it by hand. The VSG is the only style tool: it brings the rules of format, naming and length, and the local rules add what the VSG does not know.

## 1. What the module keeps

| Data | Content |
| :--- | :--- |
| `vsg.yaml` | VSG configuration for the whole project, each deviation from the default justified in a comment |
| `vsg-board.yaml` | Layer for the board top-levels, which turns the naming rules off |
| `local_rules/` | The local rules, one file for each, plus the support module they share |
| `vendor_primitives.yaml` | List of the vendor primitives that `component_900` accepts as `component`, each with its justification and, when required, the visible library |

## 2. Local rules

Each rule has the identifier `<group>_900` and its message in Portuguese, with the section of `CONTRIBUTING.md` it enforces. None of them fixes the file.

| Rule | What it checks |
| :--- | :--- |
| `header_900` | The file opens with the header: a line of `=` (of any width), the description and a closing line |
| `library_900` | From the IEEE library, only `std_logic_1164` and `numeric_std` |
| `component_900` | No declaration or instance with `component`, except the vendor primitives of `vendor_primitives.yaml`; the instance is direct, `inst_x : entity work.x` |
| `port_map_900` | Every association of a `port map` is by name (`i_port => signal`) |
| `docstring_900` | Every `generic`, `port`, `constant`, `subtype`, `type`, `signal`, `alias` and `variable` has a comment on the line right above; a comment at the end of the line or a separator-only line does not count |

`component_900` has no exception for our own code or for generated IP that is not in the list (the `pll_0002` PLL), whose file the repository leaves out in `tree.vhdl_style.exclude` of `paths.yaml`. The only exception is the names of `vendor_primitives.yaml`: the macros of the ASIC target (`rom_1r`, `sram_1rw`, `sram_2rw` and `io_pad_bidir`), which have no architecture so that synthesis keeps them as black boxes and pass in any file, `altsyncram` and `sld_virtual_jtag`, which the Quartus Lite exposes only as a `component` of the `altera_mf_components` package, and `sdram_platform_pll`, IP that Quartus generates in Verilog, with no VHDL entity visible in the `work` library. None has a primary entity unit, and `quartus_map` 25.1 rejects `entity` for them with error 10481. An entry that declares `requires_library` (the two of `altera_mf`) holds only in a file where the library is visible, through `library altera_mf;` or `use altera_mf.altera_mf_components.all;`; `sdram_platform_pll` holds in any file. The exception covers the declaration, `inst_x : component name` and `inst_x : name`; any other name is still reported. To add a name, add its name, justification and, when it applies, `requires_library` to `vendor_primitives.yaml`. The `instantiation_034` of the VSG, which does not know the list, is disabled in `vsg.yaml`. The parameters of a function or a procedure are not declarations for `docstring_900`. A VSG `--fix` that splits `signal a, b : t;` into two lines leaves the second one without a comment, and `docstring_900` reports it.

The port prefixes, the `UPPER_SNAKE_CASE` constants, the `_t` types, the `_st` subtypes, the `inst_` instance labels, the `gen_` generate labels and the `proc_` process labels are rules of the VSG itself (`port_600` to `port_602`, `constant_004`, `type_600`, `subtype_600`, `instantiation_601`, `process_036` and `generate_017`), configured in `vsg.yaml`; all of them apply the configured prefix. The `process_600` of the VSG accepts only a suffix (`_proc`) and is disabled; the `proc_` prefix is checked by `process_036`.

## 3. Files checked

`riscv-tools vhdl-files` lists `src/**/*.vhd` and `tests/vhdl/*.vhd`, without third-party code, submodules and what `paths.yaml` excludes.

| File | How it is recognized |
| :--- | :--- |
| Third-party code | `vendor/` folder |
| Submodule | Path in `.gitmodules` or folder with `.git`, such as `src/common` |
| Others | The globs of `tree.vhdl_style.exclude` in `paths.yaml`, relative to the root |

```yaml
tree:
  vhdl_style:
    exclude: ["src/generated/*.vhd"]
```

The board top-levels live in the folder of a device family (`cyclone-v/`, `cyclone-v-soc/`, `cyclone-iv-e/`, `cyclone-10-lp/` or `max-10/`, in any case), the one where `new-project` writes the platform. They are in the list but apart: `vhdl-files --board` lists them, and the VSG checks them with `vsg-board.yaml` over `vsg.yaml`. The pin and signal names come from the Quartus `.qsf` and do not follow the naming rules, but header, libraries, `component`, `port map` and docstrings apply as in the other files.

## 4. Subcommands

None needs `--config`.

| Subcommand | What it does |
| :--- | :--- |
| `vsg-config` | Prints the path of `vsg.yaml`; with `--board`, the one of `vsg-board.yaml` |
| `vsg-rules` | Prints the path of the folder with the local rules |
| `vhdl-files` | Lists the files checked, one per line; with `--board`, the board top-levels |
| `check-vhdl-style` | Shortcut that runs the VSG with the configuration and the rules of the project over those files |

`check-vhdl-style` applies the rules that the CI demands, the five local ones plus the port prefixes, the constants, the types, the subtypes and the instance and process labels. With `--full` it applies every rule of `vsg.yaml`, including indentation, alignment, case and length. It exits with status 1 when the VSG reports a deviation.

## 5. Usage

```bash
uv run riscv-tools --root <repository> check-vhdl-style
uv run riscv-tools --root <repository> check-vhdl-style --full
uv run riscv-tools --root <repository> check-tree --kind memory --only vhdl-style
```

The VSG also runs directly, and `--fix` corrects the format:

```bash
cd <repository>
vsg -c "$(riscv-tools vsg-config)" -lr "$(riscv-tools vsg-rules)" -ap -f $(riscv-tools vhdl-files)
vsg -c "$(riscv-tools vsg-config)" "$(riscv-tools vsg-config --board)" -lr "$(riscv-tools vsg-rules)" -ap -f $(riscv-tools vhdl-files --board)
```

To deviate locally, create a `vsg.local.yaml` at the root and pass it after `vsg.yaml`, in `-c`. The `vhdl-style` rule of `check-tree` runs the same check and only enters when `--only` names it.

## 6. CI step

Each VHDL repository calls the subcommand in a step of the `VHDL: Syntax` job, after setting up the environment.

```yaml
      - name: VHDL style
        run: riscv-tools --root . check-vhdl-style
```

## 7. Writing a local rule

1. A file `<group>_900` in `local_rules/`, with a rule of the same name that inherits from the local rule of the VSG and implements the search, returning `(line, message)` pairs.
2. The message, in Portuguese, cites the section of `CONTRIBUTING.md` it enforces.
3. The file imports only the support module, never `riscv_tools`, because the VSG may run in an environment of its own.
4. The rule enters the list of required rules when the CI starts to demand it, and gets passing and failing fixtures in the VHDL style tests.

## 8. Tests

| Behavior checked |
| :--- |
| A file that follows the guide passes every rule. |
| Without the header, the deviation is on line 1. |
| A header without description or without a closing line fails. |
| Headers of 40 and 100 columns pass. |
| Another IEEE package fails. |
| `component` fails, and a comment that names it does not. |
| A PLL wrapper fails as well. |
| `altsyncram` and `sld_virtual_jtag` as `component` pass with `library altera_mf`. |
| `inst_x : altsyncram` passes with `use altera_mf...` visible. |
| The declaration of a listed primitive passes. |
| `sdram_platform_pll` passes in a file with no `altera_mf`. |
| Without `altera_mf` visible the primitive is reported. |
| `meu_bloco` and `pll_0002` fail even with the library. |
| `proc_x` and `proc_x_proc` pass. |
| `x` and `p_x` fail, on the label and on `end process`. |
| A process with no label is reported by `process_016`. |
| Ports, instances and generates apply the configured prefix. |
| The arrow aligned after `others` is not reported (`element_association_100` disabled). |
| The instance `inst_x : component x` fails. |
| A positional association in a `port map` fails. |
| A missing comment, a trailing comment and a separator fail. |
| Generics and ports need a comment. |
| Function parameters are not declarations. |
| The real signals of the Memory, with one comment for five names, pass. |
| The four names that `--fix` split lose their comment and fail. |
| The real signals of the Insper-RISC-V after `--fix` fail. |
| Prefix, constant, type and label follow the VSG rules. |
| `vendor/` is not listed. |
| A file with `altera_mf` is listed. |
| The instance `inst_x : name` with no `entity` fails. |
| The globs of `paths.yaml` are left out. |
| Only `src/**` and `tests/vhdl/*.vhd` are listed. |
| The files of a submodule are not listed. |
| The `cyclone-v/` top-levels come only with `--board`. |
| Every family folder sets the top-levels apart; `test/board/` does not. |
| A board top-level keeps its pin names and still needs a header. |
| A long line passes by default and fails with `--full`. |
| The configuration, the layer, the primitive list and the five rules are package files. |
| The message cites the `CONTRIBUTING`. |
| The command prints OK, or exits with 1 listing. |
| The subcommands print paths and files. |
| The subcommands run without `--config`. |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

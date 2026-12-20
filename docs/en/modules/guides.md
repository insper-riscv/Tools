# `guides`

Checks a repository against the contribution guides of the organization (`contributing/` of the `insper-riscv/.github` repository). Each guide has its own tools, and running them one by one on the machine of the developer and again in the CI leaves the two results different. This module detects the languages of the repository, calls the tools of each one with the reference configuration of the `.github` and joins the results in a single report, so the command is the same in both places.

## 1. Command

```bash
riscv-tools --root <repo> check-guides [--lang <list>] [--format text|json] [--fix] [--list]
```

| Option | Effect |
| :--- | :--- |
| `--lang` | Languages to check, separated by commas; without the option, the ones the repository has |
| `--format` | `text` (default) for a reader and `json` for the CI |
| `--fix` | Applies only the formatters (`ruff format`, `clang-format`, `shfmt`, `cargo fmt`, `dart format`) and checks again |
| `--list` | Shows the languages detected, the tools of each and the ones the image lacks, without running any |

It does not need `--config`. The repository must be a git repository, because the files come from `git ls-files`. If git cannot list them, for example in a container where another user owns the folder and `git config --global --add safe.directory <folder>` is missing, or if it lists no file, the command exits with `2` and says why, instead of passing with nothing checked.

| Exit code | Means |
| :--- | :--- |
| 0 | No violation |
| 1 | There are violations |
| 2 | Wrong use, a local configuration different from the reference, an unknown language or a folder without `.git` |
| 3 | A tool is missing from the image; the command says which and runs none |

Code 3 applies only to a language the repository has. An absent language does not ask for its tool.

## 2. Languages and tools

The detection uses the tracked files and leaves out submodules, hidden folders (except `.github`, whose scripts and documents are checked like the others), `vendor`, `node_modules`, `build`, `sim_build`, `third_party` and the paths that the `tree.guides.exclude` section of `paths.yaml` names (generated files and copies of other projects).

| Language | Files | Tools |
| :--- | :--- | :--- |
| Python | `*.py` | `ruff check`, `ruff format --check`, `pycodestyle`, `pydocstyle`, `pylint`, `pyright`, `pyrefly`, `deptry`, `complexipy`, `codeclone`, `semgrep`, `uv audit` |
| VHDL | `*.vhd` | VSG with the rules of `check-vhdl-style`, called in process |
| C and C++ | `*.c`, `*.h`, `*.cpp`, `*.hpp`, `*.cc` | `clang-format --dry-run --Werror`, `clang-tidy` (`-std=gnu23` for C and `-std=gnu++23` for C++) |
| Rust | `*.rs` | `cargo fmt --check`, `cargo clippy -D warnings`, `cargo audit`, `cargo deny check`; `rustfmt --check` when there is no `Cargo.toml` |
| Bash | `*.sh` | `shellcheck`, `shfmt`, limit of 100 lines, `#!/bin/bash`, 80 columns and `[[ ... ]]` |
| Dockerfile | `Dockerfile*` | `hadolint` |
| Markdown | `*.md` | `markdown_style` (see [markdown_style](markdown_style.md)), in process |
| Dart and Flutter | `*.dart`, `pubspec.yaml` | `dart format -o none --set-exit-if-changed`, `dart analyze --fatal-infos` |

`pytest` and the formal proofs are not part of it, because they are tests of the repository and stay in the jobs of the CI.

Three Python tools run only when the repository has the file they read: `deptry` needs `pyproject.toml`, `codeclone` needs `codeclone.baseline.json` and `uv audit` needs `uv.lock`.

`cargo` needs a manifest. A repository with no `Cargo.toml` at all, outside submodules and `vendor`, has only the format of its `.rs` files checked. With a `Cargo.toml` only in a subfolder, the `cargo` commands run at the root and fail.

A `pyproject.toml` that is not valid TOML ends the command with code 2.

`semgrep`, `uv audit`, `cargo audit` and `cargo deny` need the network. Without it the command fails, with the message `needs the network` in the violation, and never skips the tool with a warning.

The Bash limit of 100 lines counts the lines of the script after formatting it with `shfmt`, not the lines of the file as written.

The `bash-style` check covers three rules of the Bash guide that `shellcheck` and `shfmt` do not look at. It reads the file as written and has no exceptions, not even for libraries that are only loaded with `source`.

| Code | Rule |
| :--- | :--- |
| `shebang` | The first line is exactly `#!/bin/bash` |
| `line-length` | No line is longer than 80 characters |
| `double-bracket` | Tests use `[[ ... ]]`, never `[ ... ]` nor `test`. The script is parsed by `shfmt`, so a bracket in a comment, a string or a here-document does not count |

A script that `shfmt` cannot parse gets the code `parse`.

`dart analyze` runs in each folder that has a `pubspec.yaml`. A package with its own `analysis_options.yaml` is analyzed in place. Without that file, the command copies the repository to a temporary folder, puts the reference file there (`dart` or, when the pubspec depends on the Flutter SDK, `flutter`) and analyzes the copy, writing nothing in the tree of the user. The paths of the findings point to the original files.

The copy leaves out `.git`, `node_modules`, the `build` folder of a package and the cache of the `.dart_tool` folders, of which the loose files and `flutter_gen` stay. A link into the repository is made again in the copy. A link out of it is not followed, and an import that depends on it is reported as unresolved. A relative path of `package_config.json` that leaves the repository becomes absolute, so local dependencies are still read.

## 3. Configuration

The configuration comes from `referencias/<language>/` of the `.github`. The command looks for the folder in `$ORG_GUIDES_DIR` and, without it, in `/opt/org-guides`, which Infra writes into the images. If neither exists, it uses the copy the package carries in `src/riscv_tools/guides/packaged/` and warns on `stderr`. A tool receives the file of the folder through its own argument (`--config`, `--rcfile`, `--style=file:` and the like). `pyright` and `pyrefly` read a file generated in a temporary folder, which starts from the reference one and carries the paths of the repository. Both run in `strict`, as the reference file demands. The VSG reads `vsg.yaml` and `vsg-board.yaml` from `referencias/vhdl/` and, when the folder lacks them, those of the [vhdl_style](vhdl_style.md) module. It checks every `.vhd` the guides cover, in any folder, except those of `tree.vhdl_style.exclude`, while `check-vhdl-style` looks only at `src/` and `tests/vhdl/`. The files that `tree.guides.exclude` takes out do not show in the report, and each violation carries file, line and rule. The check runs only the rules the gate demands, like `check-vhdl-style` without `--full`, so what `vsg.yaml` leaves out of the gate is not checked here (`check-vhdl-style --full` applies every rule of the file).

`shfmt` receives the options that the reference `.editorconfig` describes (`-i 2 -ln bash -ci -bn`).

In `[tool.ruff]`, the repository also declares `src` and the `exclude` of `[tool.ruff.format]`, which are paths.

### 3.1. What the repository adds

The repository does not replace the reference configuration. What is its own stays in three places.

| Place | What it may contain |
| :--- | :--- |
| `pyproject.toml` | The paths and the exceptions by file. Of `ruff`, the `per-file-ignores` and the exclusions; of `pyright`, `extraPaths`, `stubPath`, `venvPath`, `venv` and `exclude`; of `pyrefly`, `search-path`, `project-includes` and `project-excludes`; of `pylint`, `ignore` and `source-roots`; of `complexipy`, `paths` and `exclude`; of `deptry`, everything that declares paths, packages and exceptions by module, except `ignore`. The paths of `pyrefly` and `complexipy` filter the files before the call, and a tool with no file left does not run |
| `paths.yaml`, `tree.guides.exclude` | Globs of the files no guide checks; `semgrep`, which walks the folder, gets each one as `--exclude`, and `deptry` as `--extend-exclude`, added to the one of `pyproject.toml`. `codeclone` has no such option and runs over a copy of the Python files without the excluded ones |
| `paths.yaml`, `tree.guides.arguments` | Arguments added to the command line of a tool, by name (`pylint`, `clang-tidy`, `vsg`), in the check and in `--fix`. `markdown-style`, `bash-length` and `bash-style` have no command line, and an argument for them gives code 2 (`bash-length` uses the ones of `shfmt`) |

Any other key of these tables, such as `select`, `line-length` or `max-complexity-allowed`, is a rule the guide already defines, and the command ends with code 2 and says which key it is. The same goes for a `ruff.toml`, a `.clang-format`, a `.hadolint.yaml` or another configuration file of the repository that differs from the reference one. A file equal to the reference is accepted, and the rule covers `vsg.yaml` and `vsg-board.yaml` too.

## 4. Report

Each violation is a line `<tool>: <file>:<line>: <code> <message>`, and the end brings the count by language and tool. The output of a tool that no reader understands is kept as a violation without a file, with the code `exit` and the last lines of what it printed.

With `--format json`, the report is the only text printed, an object with the fields below.

| Field | Content |
| :--- | :--- |
| `status` | The exit code |
| `guides` | The folder the configuration came from |
| `packaged` | `true` when it was the copy of the package |
| `tools` | The tools of each language of the repository |
| `problems` | Why the run did not start (code 2) or the tools that are missing (code 3) |
| `summary` | The count of each `language/tool` with violations |
| `violations` | A list with `tool`, `language`, `path`, `line`, `code` and `message` |

## 5. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_guides_parsers.py` | Each output reader (`ruff`, `pyright`, `pyrefly`, `pydocstyle`, `shellcheck`, `hadolint`, `dart`, `cargo` and the `path:line` format) gives the findings of a fixed output |
| `tests/test_guides_adapters.py` | Each language builds the command line with the reference configuration, the standard (`gnu23`, `gnu++23`) and what the repository adds; only the formatters have `--fix` |
| `tests/test_guides_core.py::test_a_missing_tool_is_status_3_and_is_named` | A missing tool gives code 3 and is named |
| `tests/test_guides_core.py::test_violations_are_status_1_and_clean_is_status_0` | The result of the tools decides code 0 or 1 |
| `tests/test_guides_core.py::test_a_local_copy_that_differs_from_the_guide_is_refused` | A local copy different from the reference gives code 2 |
| `tests/test_guides_core.py::test_a_git_that_cannot_list_is_a_wrong_use` | A git that refuses the folder gives code 2 with the reason |
| `tests/test_guides_core.py::test_a_repository_with_no_tracked_file_is_a_wrong_use` | A repository with no tracked file gives code 2 |
| `tests/test_guides_adapters.py::test_pyrefly_skips_the_files_its_exclusions_name` | `project-excludes` takes the files off the `pyrefly` command |
| `tests/test_guides_core.py::test_a_rule_set_in_pyproject_is_refused` | A rule of its own in `pyproject.toml` gives code 2 |
| `tests/test_guides_core.py::test_a_script_longer_than_the_limit_is_reported` | The Bash limit counts after `shfmt` |
| `tests/test_guides_adapters.py::test_bash_style_follows_the_rules_of_the_guide` | The first line, the width and the tests with double brackets |
| `tests/test_guides_adapters.py::test_dart_analyze_reads_a_copy_and_leaves_the_tree_alone` | The analysis writes nothing in the tree, follows no link out of it and points to the originals |
| `tests/test_guides_adapters.py::test_dart_analyze_uses_the_options_of_the_package_in_place` | A package with its own options is analyzed in place |
| `tests/test_guides_core.py::test_fix_runs_the_formatter_before_checking` | `--fix` runs the formatter and checks again |
| `tests/test_guides_core.py::test_the_command_prints_json_and_exits_with_the_status` | `--format json` writes the report and exits with the code |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

# `process`

The one place of the package that starts a subprocess. Every program of the toolchain (GHDL, GCC, Spike, Quartus, git and the others) runs through `Tool`, so the rules below hold for all of them, and the only exception to the `S603` rule of Ruff is the file of this module.

## 1. Guarantees

| Guarantee | What happens otherwise |
| :--- | :--- |
| The program comes in by name and the name matches the list the caller allows (`KNOWN_TOOLS` by default). | `ToolRefusedError`. |
| The name is resolved to an absolute path with `shutil.which`, so the program that runs is the one that was checked. | A relative path, a path with `..`, an empty name or a program that isn't there raises `ToolRefusedError`. |
| No shell reads the command. | `shell=True` and `executable=` raise `ToolRefusedError`. |
| An argument is a non-empty `str` or `Path` without NUL. | `ToolRefusedError`; `allow_empty=True` on the `Tool` accepts an empty one. |
| An argument that comes from a configuration or from outside goes in `External`, and one that starts with `-` is refused. | With `External(values, dashdash=True)` the values go after a `--` and may start with `-`. |
| The timeout is a required keyword (`NO_LIMIT` says on purpose that there is none). | A run past it is killed and raises `ToolTimeoutError`. |
| The resolved program lives in a trusted directory: the system ones (`/usr`, `/bin`, `/sbin`, `/opt`, `/snap`), those of the running Python, `~/.local/bin`, `~/.cargo/bin`, the absolute `PATH` entries and those of `RISCV_TOOLS_TRUSTED_DIRS` (a `:` separated list). | An absolute path outside them, or one found through a relative `PATH` entry, raises `ToolRefusedError` even with an allowed name. |
| The environment is only what the toolchain needs (session, language, terminal, display, Docker, Quartus, RISC-V, Rust, `uv`, proxy and certificates), minus what looks like a secret (`*TOKEN*`, `*SECRET*`, `*PASSWORD*`, `*KEY*`, `*CREDENTIAL*`, `*AUTH*`, `NETRC`, `GH_*`, `SSH_*`). | A variable outside the list does not reach the child; `env=` replaces the environment entirely. |

## 2. Usage

```python
from riscv_tools.process import QUICK, External, run_tool

done = run_tool(
    ["git", "clone", "--quiet", "--depth", "1"],
    external=External((source, target), dashdash=True),
    check=True,
    timeout=QUICK,
)
```

`run_tool(argv, timeout=..., allowed=...)` and `start_tool(argv, allowed=...)` take the whole command, and `Tool(name, allowed).run(args, timeout=...)` and `.popen(args)` the program apart from its arguments. The result is the `subprocess.CompletedProcess` of `subprocess.run`.

`allowed` takes `fnmatch` patterns. A program that a configuration or a person chose (the compiler, the `nm` of the toolchain, the command of `board lock`) is allowed by its own name with `allow_only(program)`, which escapes the glob characters of the name. A caller that needs to add variables passes `env={**clean_environment(), ...}`.

The name that reaches `allow_only` comes from the project `config.yaml` or from the command line, so the `config.yaml` is trusted input: whoever writes it already chooses the compiler and the programs the package runs. The trusted directory check keeps an absolute path from elsewhere from passing just by having the right name.

## 3. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_process.py::test_a_name_outside_the_list_is_refused` | A name outside the list. |
| `tests/test_process.py::test_a_relative_or_empty_name_is_refused` | A relative or empty name. |
| `tests/test_process.py::test_a_program_that_is_not_there_is_refused` | A program that `which` does not find. |
| `tests/test_process.py::test_the_program_is_resolved_to_an_absolute_path` | The absolute path. |
| `tests/test_process.py::test_an_absolute_path_needs_an_allowed_name` | The base name of an absolute path. |
| `tests/test_process.py::test_a_nul_an_empty_and_a_wrong_type_are_refused` | NUL, empty and wrong type. |
| `tests/test_process.py::test_an_empty_argument_can_be_allowed` | `allow_empty`. |
| `tests/test_process.py::test_a_shell_is_refused_and_metacharacters_stay_text` | No shell, and `;`, `$(...)` and backticks stay text. |
| `tests/test_process.py::test_the_timeout_is_required_and_kills_the_program` | The required timeout and the kill. |
| `tests/test_process.py::test_no_limit_is_a_choice_that_runs_to_the_end` | `NO_LIMIT`. |
| `tests/test_process.py::test_the_secrets_do_not_reach_the_program` | The cleaned environment. |
| `tests/test_process.py::test_an_explicit_environment_replaces_everything` | `env=`. |
| `tests/test_process.py::test_only_the_variables_the_tools_need_are_passed` | The environment allowlist and the secret list. |
| `tests/test_process.py::test_a_program_outside_the_trusted_directories_is_refused` | A program outside the trusted directories. |
| `tests/test_process.py::test_a_relative_path_entry_does_not_make_a_program_trusted` | A relative `PATH` entry. |
| `tests/test_process.py::test_an_external_value_that_starts_with_a_dash_is_refused` | External values and a leading `-`. |
| `tests/test_process.py::test_an_external_value_goes_after_a_double_dash_when_asked` | `dashdash`. |
| `tests/test_process.py::test_the_result_is_typed_and_check_raises` | The result and `check`. |
| `tests/test_process.py::test_start_tool_gives_a_process_that_can_be_waited_on` | `start_tool`. |
| `tests/test_process.py::test_allow_only_names_the_program_that_was_chosen` | `allow_only`. |
| `tests/test_process.py::test_allow_only_takes_the_name_literally` | The glob characters of the chosen name allow no other program. |
| `tests/test_process.py::test_a_path_that_climbs_with_dot_dot_is_refused` | A path with `..`. |
| `tests/test_child_environment.py` | A caller that adds variables (Tcl scripts, display, `git` queries and `check-guides`) starts from the cleaned environment. |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

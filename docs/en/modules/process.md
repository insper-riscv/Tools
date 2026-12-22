# `process`

The one place of the package that starts a subprocess. Every program of the toolchain (GHDL, GCC, Spike, Quartus, git and the others) runs through `Tool`, so the rules below hold for all of them, and the only exception to the `S603` rule of Ruff is the file of this module.

## 1. Guarantees

| Guarantee | What happens otherwise |
| :--- | :--- |
| The program comes in by name and the name matches the list the caller allows (`KNOWN_TOOLS` by default). | The run is refused. |
| The name is resolved to an absolute path with `shutil.which`, so the program that runs is the one that was checked. | A relative path, a path with `..`, an empty name or a program that isn't there is refused. |
| No shell reads the command. | `shell=True` and `executable=` are refused. |
| An argument is a non-empty `str` or `Path` without NUL. | The run is refused; `allow_empty=True` on the `Tool` accepts an empty one. |
| An argument that comes from a configuration or from outside goes in `External`, and one that starts with `-` is refused. | With `External(values, dashdash=True)` the values go after a `--` and may start with `-`. |
| The timeout is a required keyword (`NO_LIMIT` says on purpose that there is none). | A run past it is killed and fails with a timeout. |
| The resolved program lives in a trusted directory: the system ones (`/usr`, `/bin`, `/sbin`, `/opt`, `/snap`), those of the running Python, `~/.local/bin`, `~/.cargo/bin`, the absolute `PATH` entries and those of `RISCV_TOOLS_TRUSTED_DIRS` (a `:` separated list). | An absolute path outside them, or one found through a relative `PATH` entry, is refused even with an allowed name. |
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

| Behavior checked |
| :--- |
| A name outside the list. |
| A relative or empty name. |
| A program that `which` does not find. |
| The absolute path. |
| The base name of an absolute path. |
| NUL, empty and wrong type. |
| `allow_empty`. |
| No shell, and `;`, `$(...)` and backticks stay text. |
| The required timeout and the kill. |
| `NO_LIMIT`. |
| The cleaned environment. |
| `env=`. |
| The environment allowlist and the secret list. |
| A program outside the trusted directories. |
| A relative `PATH` entry. |
| External values and a leading `-`. |
| `dashdash`. |
| The result and `check`. |
| `start_tool`. |
| `allow_only`. |
| The glob characters of the chosen name allow no other program. |
| A path with `..`. |
| A caller that adds variables (Tcl scripts, display, `git` queries and `check-guides`) starts from the cleaned environment. |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

# Contribution Guide

🌐 [Português](CONTRIBUTING.md) · [English](CONTRIBUTING.en.md)

This document defines the mandatory coding, structural organization, documentation, and verification rules for any contribution to the `Tools` repository.

## 1. Language Guides

The per-language coding rules live in the [organization contribution guides](https://github.com/insper-riscv/.github/tree/main/contributing/en) and apply here unchanged. The `Tools` repository uses the languages below.

| Language | Where it is used | Guide |
| :--- | :--- | :--- |
| Python | The whole `riscv_tools` package and the tests | [python.md](https://github.com/insper-riscv/.github/blob/main/contributing/en/python.md) |
| VHDL | The files checked by the `vhdl_style` module | [vhdl.md](https://github.com/insper-riscv/.github/blob/main/contributing/en/vhdl.md) |
| C | The test programs and minimal runtime in `tests/fixtures/` | [c.md](https://github.com/insper-riscv/.github/blob/main/contributing/en/c.md) |
| Rust | The `semihosting.rs` template of `debug_session`, with no crate, checked only by `rustfmt` | [rust.md](https://github.com/insper-riscv/.github/blob/main/contributing/en/rust.md) |
| Dockerfile | The `Dockerfile` at the root | [dockerfile.md](https://github.com/insper-riscv/.github/blob/main/contributing/en/dockerfile.md) |
| Bash | The shell scripts of the fixtures in `tests/fixtures` | [bash.md](https://github.com/insper-riscv/.github/blob/main/contributing/en/bash.md) |
| Markdown | The documentation in `docs/`, the `README`, `CONTRIBUTING` and `AUTHORS` files | [markdown.md](https://github.com/insper-riscv/.github/blob/main/contributing/en/markdown.md) |

The commands the CI runs for these languages are in section 4, and this repository's VSG configuration is in section 5.

## 2. Module Organization

Every module of the package (the [documentation index](docs/en/README.md) lists them all) owns exactly one job. When adding or
changing code:

- New functionality that doesn't fit an existing module's
  responsibility gets its **own new module**; don't bolt it onto the
  nearest unrelated one just because it's convenient to import from
  there.
- Logic needed by **two or more** modules gets factored into its own
  module (or a small private helper shared via an explicit import),
  not copy-pasted into each caller. Duplication between modules is how
  a fix applied to one copy silently leaves the other one broken, with
  nothing at either call site hinting that a second copy even exists.
- If you're unsure whether something is a new responsibility or fits
  an existing one, prefer the smaller, more specific module: merging
  two modules later is easy; un-tangling a module that grew several
  unrelated jobs is not.
- All code, tests and documentation that read or write `tohost` and `fromhost` follow the HTIF protocol described in [docs/en/htif-protocol.md](docs/en/htif-protocol.md): the command format, the pass and fail encoding and the use of `fromhost` as a restart. Changing any of these requires updating that document in the same pull request.

## 3. Markdown Documentation Rules

The rules for every `.md` file are in the [organization Markdown guide](https://github.com/insper-riscv/.github/blob/main/contributing/en/markdown.md) and apply here unchanged. Every `README`, `CONTRIBUTING` and `AUTHORS` keeps the `*.md` and `*.en.md` versions.

## 4. Mandatory Verification Before Opening a Pull Request

Any change to code, configuration, or documentation must pass all commands below without errors before submission. Suppressions (`# noqa`, `# type: ignore`, `# nosec`) are prohibited; fix the root cause.

```bash
uv run riscv-tools --root . check-guides  # Org guides for every language of the repository
uv run pytest                        # Test suite
uv run riscv-tools --root . check-tree --kind tools                                    # Repository tree
```

The part of `check-guides` that checks C, Rust, Bash, Dockerfile, VHDL and Markdown runs in the `Repository: Guides` job, in the `ci-elf` image of the Infra repository, which carries `clang-format`, `clang-tidy`, `rustfmt` and picolibc; the Python part runs in the `Python: Lint` job, in the `ci-vhdl` image. `paths.yaml` gives `clang-tidy` the RISC-V target and the header path of that toolchain.

The `Repository: Tree` job, in its own workflow, runs `riscv-tools check-tree --kind tools` and `riscv-tools check-names` (the job first marks the checkout as safe for git, because it runs inside the container). A PR that changes code or configuration raises the version in `pyproject.toml` and `uv.lock` above `main` (job `Repository: Version-Bump`); one that changes only documentation, CI files or submodule pointers does not.

The CI runs on every pull request and every push to `main`, and executes these commands in three jobs, `Repository: Guides` (the `check-guides` of Markdown, Bash, Dockerfile, VHDL, C and Rust, in a single job in the `ci-elf` image with a single checkout, after `uv sync --locked`), `Python: Lint` (the `check-guides` of the repository itself, after `uv sync --locked`, and not the `riscv-tools` of the image, so the check runs the code under test) and `Python: Unit-Test` (the test suite, in an image the runner's Docker builds from the `Dockerfile`). The `CI: Gate` job always runs and gathers the result of the others: it fails if `CI: Reuse` fails or if a job was skipped without a valid reuse. The name `CI: Gate` is the check the default-branch Only-PR ruleset requires, so renaming it means updating the ruleset too.

When adding, renaming, or removing any versioned file, immediately update:
- `docs/pt-br/` and `docs/en/`
- `README.md`, `README.en.md`, and the affected documentation

## 5. VSG Rules

The VHDL style of the repositories is checked by the VSG, with the configuration and the local rules of this repository (the `vhdl_style` module).

| Rule | Specification |
| :--- | :--- |
| Configuration | `src/riscv_tools/vhdl_style/vsg.yaml` is the single configuration of the project; every rule that is disabled or changed has its justification in a comment above it |
| Local rules | One file for each rule in `src/riscv_tools/vhdl_style/local_rules/`, with the identifier `<group>_900` and a message in Portuguese that cites the section of `CONTRIBUTING.md` it enforces |
| Prefixes | A VSG rule that accepts only a suffix (`process_600`) cannot enforce a prefix: disable it in `vsg.yaml` and use the built-in rule that accepts a prefix (`process_036`, process label with `proc_`) or, when there is none, write a local rule |
| `component` | `component_900` accepts `component` only for the names of `src/riscv_tools/vhdl_style/vendor_primitives.yaml`: the macros of the ASIC target (`rom_1r`, `sram_1rw`, `sram_2rw` and `io_pad_bidir`, without architecture and accepted in any file), `altsyncram` and `sld_virtual_jtag` (megafunctions that the Quartus Lite exposes only through the `altera_mf_components` package, accepted only with `altera_mf` visible in the file) and `sdram_platform_pll` (generated Verilog IP, no visible VHDL entity, accepted in any file); the other generated IP (`pll_0002`) is left out of the check through `tree.vhdl_style.exclude` of `paths.yaml`; adding a name requires a justification, `requires_library` when it applies, and a fixture in `tests/test_vhdl_style.py` |
| Isolation | A local rule imports only `capstone_rule`, never `riscv_tools`, because the VSG may run in an environment of its own |
| Tests | Every local rule and every change to `vsg.yaml` come with passing and failing fixtures in `tests/test_vhdl_style.py` |
| File list | Changing what `riscv-tools vhdl-files` lists updates `docs/pt-br/modules/vhdl_style.md` and `docs/en/modules/vhdl_style.md` in the same pull request |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](LICENSE).

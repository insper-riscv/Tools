# Installation

🌐 [Português](../pt-br/installation.md) · [English](installation.md)

## 1. From the published package

Each version of `riscv-tools` is published on the [releases page](https://github.com/insper-riscv/Tools/releases) with a `riscv_tools-<version>-py3-none-any.whl` package. With [uv](https://docs.astral.sh/uv/) installed, the command below installs `riscv-tools` in an isolated environment and puts it on the `PATH`:

```bash
uv tool install https://github.com/insper-riscv/Tools/releases/download/v<version>/riscv_tools-<version>-py3-none-any.whl
riscv-tools --version
```

The package requires Python 3.14, which `uv` downloads by itself. To update, repeat the command with the new version.

## 2. From the source

```bash
git clone https://github.com/insper-riscv/Tools.git
cd Tools
uv sync
uv run riscv-tools --version
```

## 3. External tools

Each command uses the tools that the [command reference](commands.md) and the module document list. A project created by `new-project` runs everything through the `rt` script, which uses the `ghcr.io/insper-riscv/dev_tools` image and the Quartus of the computer, as the [prerequisites](../../README.en.md) describe.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../LICENSE).

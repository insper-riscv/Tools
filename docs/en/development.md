# Development

🌐 [Português](../pt-br/development.md) · [English](development.md)

## 1. Package organization

`riscv-tools` is a Python package with one module per responsibility, all listed in the [documentation index](README.md). The modules that have defaults keep them in their `__config__.py`, and the consuming project's `config.yaml` overrides those defaults, as the [configuration reference](configuration.md) describes.

The commands that use external tools run on a computer with all of them installed or in the CI Docker images of the [Infra](https://github.com/insper-riscv/Infra) repository.

## 2. Tests

```bash
uv sync --group dev
uv run pytest
```

Tests that need GHDL, the RISC-V GCC or Spike skip when the tool is missing. The document of each module lists its prerequisites and the tests that cover it. The tests check the tooling of this package; the processor is verified by the consuming project's suites.

`tests/test_static_analysis.py` runs `deptry` over the whole package, so it belongs to no single module. Style and types follow the configuration of the organization and are checked by `riscv-tools check-guides`.

## 3. Tests in Docker

The `Dockerfile` starts from the `ci-elf` image that [Infra](https://github.com/insper-riscv/Infra) publishes (`ghcr.io/insper-riscv/ci-elf`, described in `docs/en/docker/ci-elf.md` of that repository). It brings GHDL, the RISC-V GCC with picolibc, a Spike with its debug module away from address 0, and `uv`. The `Dockerfile` adds the dependencies of this project, so nothing is skipped.

```bash
docker build -t riscv-tools-tests .
docker run --rm --security-opt=no-new-privileges --cap-drop all --cap-add DAC_OVERRIDE \
    -v "$PWD:/workspace" riscv-tools-tests
docker run --rm --security-opt=no-new-privileges --cap-drop all --cap-add DAC_OVERRIDE \
    -v "$PWD:/workspace" riscv-tools-tests tests/test_sim_runner.py -v
```

The container runs as `root` and the mounted folder belongs to your user; `DAC_OVERRIDE` is the only capability it keeps, so it can write there.

The base image is the `latest` of `ci-elf`. To test against a specific publication, pass its `sha-` tag:

```bash
docker build --build-arg TOOLCHAIN_IMAGE=ghcr.io/insper-riscv/ci-elf:sha-<commit> \
    -t riscv-tools-tests .
```

The `Python: Unit-Test` job of the `ci` workflow builds this image and runs the suite on every pull request and push to `main`. The job is skipped when the same inputs already passed, as in a documentation-only change.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../LICENSE).

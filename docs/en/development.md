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

Tests that need GHDL, the RISC-V GCC, Spike or another external tool skip when it is missing. With the `RISCV_TOOLS_REQUIRE_TOOLS` variable set, that skip becomes a failure, so an environment without the tool does not pass green without running the test. The test image of section 3 sets the variable. The libstdc++ is the exception: the image does not carry it, and the tests that ask for it stay skipped.

Line and branch coverage come from `uv run pytest --cov`. A run of the whole suite fails when coverage falls below the `fail_under` minimum in `[tool.coverage.report]` of `pyproject.toml`, which only goes up. A run of a few files covers little by nature, so it takes `--no-cov`. The CI publishes the report (`coverage.xml` and `htmlcov`) as the `coverage-report` artifact of the `Python: Unit-Test` job; the tests assert with `assert`, and pytest shows both compared values when an assertion fails. The document of each module lists its prerequisites and the tests that cover it. The tests check the tooling of this package; the processor is verified by the consuming project's suites.

`tests/test_static_analysis.py` runs `deptry` over the whole package, so it belongs to no single module. Style and types follow the configuration of the organization and are checked by `riscv-tools check-guides`.

## 3. Tests in Docker

The `Dockerfile` starts from the `ci-elf` image that [Infra](https://github.com/insper-riscv/Infra) publishes (`ghcr.io/insper-riscv/ci-elf`, described in `docs/en/docker/ci-elf.md` of that repository). It brings GHDL, the RISC-V GCC with picolibc, a Spike with its debug module away from address 0, and `uv`. The `Dockerfile` adds the dependencies of this project, so nothing is skipped. The image also turns coverage on and sets the `RISCV_TOOLS_REQUIRE_TOOLS` variable.

```bash
docker build -t riscv-tools-tests .
docker run --rm --security-opt=no-new-privileges --cap-drop all --cap-add DAC_OVERRIDE \
    -v "$PWD:/workspace" riscv-tools-tests
docker run --rm --security-opt=no-new-privileges --cap-drop all --cap-add DAC_OVERRIDE \
    -v "$PWD:/workspace" riscv-tools-tests tests/test_sim_runner.py -v --no-cov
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

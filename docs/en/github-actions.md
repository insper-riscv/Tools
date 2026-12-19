# Creating a GitHub Actions workflow per task

🌐 [Português](../pt-br/github-actions.md) · [English](github-actions.md)

`riscv-tools` doesn't ship a single "the" CI workflow: different tasks need different runners and different triggers, and bundling them into one workflow makes each slower and harder to reason about. Split by task instead: one workflow per concern, each with the trigger and runner that actually fits it.

| Task | Needs | Typical trigger |
| :--- | :--- | :--- |
| Simulation-only tests | The `ci-elf` image (GHDL, RISC-V GCC, Spike, uv, Python and cocotb) on a GitHub-hosted runner | Every push/PR |
| Real-hardware tests | A self-hosted runner with Quartus, the board and the JTAG cable, running the `ci-elf` image in a container | Push to the main branch, or `workflow_dispatch` |
| Regenerating goldens | The `ci-elf` image (GCC and Spike) on a GitHub-hosted runner, no hardware | `workflow_dispatch`, on demand |

## 1. The CI images

The images come from [insper-riscv/Infra](https://github.com/insper-riscv/Infra) and already carry everything a job needs, so a workflow installs no toolchain and no `uv`: it runs the job inside the image.

| Image | Adds | Use it for |
| :--- | :--- | :--- |
| `ghcr.io/insper-riscv/ci-vhdl` | GHDL, Yosys, `uv`, Python 3.14, cocotb | Jobs that only simulate VHDL |
| `ghcr.io/insper-riscv/ci-elf` | The RISC-V GCC with picolibc and Spike | Jobs that compile tests and run `riscv-tools` |
| `ghcr.io/insper-riscv/ci-act4` | The ACT4 dependencies | `certify` |

`latest` is the last publication. For a reproducible run, use the `sha-<commit>` tag of the publication you want.

The `ci-vhdl`, `ci-elf`, `ci-act4` and `dev_tools` images of Infra already carry `riscv-tools` at the version of this repository, so the job calls `riscv-tools` directly, with nothing to install. `uv sync` only serves the dependencies of the project itself, such as the cocotb of the entity tests. Every job below starts the same way:

```yaml
runs-on: ubuntu-26.04
container:
  image: ghcr.io/insper-riscv/ci-elf:latest
steps:
  - uses: actions/checkout@v7
    with:
      submodules: recursive
  - run: uv sync
```

`submodules: recursive` brings the submodules of the project, such as Insper-RISC-V and, inside it, Core, Memory, Peripherals and Common-Components. If the project's config refers to sibling repositories, the job also clones them next to the checkout, since a bare CI checkout has no parent directory with them.

A job that runs `check-guides` (or any command that lists files with git) must allow the folder first, because `actions/checkout` inside a container leaves the folder with another owner and git refuses with `dubious ownership`:

```yaml
- run: git config --global --add safe.directory "$GITHUB_WORKSPACE"
```

Without this step `check-guides` exits with `2` and says why, instead of passing with nothing checked.

## 2. Simulation-only tests

The cheapest to run: no hardware and no self-hosted runner. `sim` drives cocotb/GHDL against the `.hex` of every test, polling the same `tohost` convention as real hardware (see [configuration.md](configuration.md#28-sim) for the `sim:` keys). Your project still supplies its own `sim.test_module`, the cocotb test that knows the real VHDL signal names of the design under test.

```yaml
name: sim
on: [push, pull_request]

concurrency:
  group: sim-${{ github.ref }}
  cancel-in-progress: true

jobs:
  sim:
    runs-on: ubuntu-26.04
    container:
      image: ghcr.io/insper-riscv/ci-elf:latest

    steps:
      - uses: actions/checkout@v7
        with:
          submodules: recursive
      - run: uv sync

      - run: riscv-tools --config config.yaml generate-header
      - run: riscv-tools --config config.yaml compile --emit hex
      - run: riscv-tools --config config.yaml sim
        env:
          WAVES: "1"

      - name: Upload waveforms
        if: failure()
        uses: actions/upload-artifact@v7
        with:
          name: waveforms
          path: "**/*.ghw"
          if-no-files-found: ignore
```

`compile` also generates the golden of every C `memory` test under Spike, which is why this job needs the `ci-elf` image and not only `ci-vhdl`.

## 3. Real-hardware tests

Needs a self-hosted runner with Quartus, the board and the JTAG cable. Its setup is in the `RUNNER_SETUP.md` and `QUARTUS_INSTALL.md` guides of Infra. The host provides only Quartus, Docker, the JTAG server (`jtagd`) and the runner: the job runs everything else in the `ci-elf` image, with Quartus mounted read-only.

The `concurrency` block matters here. Canceling a run in the middle of a `quartus_pgm` leaves the board half programmed, so every ref shares one group and `cancel-in-progress` stays `false`. A manual run also asks for a `confirm` input that must equal a repository secret, as a second check on top of the write access that already gates who can trigger it. The input and the secret reach the step through `env:`, never through `${{ }}` inside `run:`, which would paste the text into the shell script, and an empty secret refuses the run. A [GitHub Environment](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments) with required reviewers gives this second check with no typed secret.

```yaml
name: real
on:
  push:
    branches: [main]
  workflow_dispatch:
    inputs:
      confirm:
        description: "Value of the FPGA_RUN_SECRET secret"
        required: true

concurrency:
  group: physical-fpga
  cancel-in-progress: false

jobs:
  real:
    runs-on: [self-hosted, quartus, fpga]   # the labels your runner was registered with
    env:
      IMAGE: ghcr.io/insper-riscv/ci-elf:latest

    steps:
      - name: Authorize manual run
        if: github.event_name == 'workflow_dispatch'
        env:
          CONFIRM: ${{ inputs.confirm }}
          SECRET: ${{ secrets.FPGA_RUN_SECRET }}
        run: |
          # An empty or missing secret refuses the run.
          [ -n "$SECRET" ] && [ "$CONFIRM" = "$SECRET" ] \
            || { echo "::error::confirmation does not match"; exit 1; }

      - uses: actions/checkout@v7
        with:
          submodules: recursive

      - run: docker pull "$IMAGE"

      # jtagconfig starts the host's jtagd if none is running.
      - name: Start the JTAG server of the host
        run: /opt/altera_lite/25.1std/quartus/bin/jtagconfig

      - name: Build, program and run
        run: |
          # A new HOME for the runner only, outside the shared /tmp.
          home=$(mktemp -d "$RUNNER_TEMP/home.XXXXXX")
          docker run --rm --network host --userns=host \
            --security-opt=no-new-privileges --cap-drop all \
            --user "$(id -u):$(id -g)" \
            -v "$home:/home/runner" -e HOME=/home/runner \
            -v /opt/altera_lite:/opt/altera_lite:ro \
            -v "$PWD:/workspace" -w /workspace "$IMAGE" bash -ec '
              export PATH=/opt/altera_lite/25.1std/quartus/bin:$PATH
              uv sync
              riscv-tools --config config.yaml generate-header
              riscv-tools --config config.yaml compile --emit mif
              riscv-tools --config config.yaml run'
```

| Option | What it does |
| :--- | :--- |
| `-v /opt/altera_lite:/opt/altera_lite:ro` | The Quartus installation of the host, read-only; the image has none |
| `--network host` | The `jtagd` of the host listens on `localhost:1309`, and the programmer inside the container connects to it there |
| `--user "$(id -u):$(id -g)"` | The files the build writes belong to the runner user |
| `-v "$home:/home/runner"` and `-e HOME=/home/runner` | Quartus and `uv` get a writable home, in a new folder that `mktemp` creates for the runner user only |
| `--security-opt=no-new-privileges --cap-drop all` | The container has no Linux capability and no way to gain privileges |
| `bash -ec` | The first command that fails stops the step, before the board is programmed with what an earlier build left |
| `--userns=host` | Keeps `--network host` valid on a Docker daemon that remaps users, and does nothing on one that does not |

## 4. Regenerating goldens

On demand only: `workflow_dispatch`, not on every push. It needs Spike and the RISC-V GCC but no hardware, so it runs on a GitHub-hosted runner inside the `ci-elf` image.

C `memory` tests need nothing here, since `compile` regenerates their golden every time. The goldens to regenerate are the versioned ones that sit next to an assembly test's `src.S` (see [creating-an-asm-test.md](creating-an-asm-test.md)). A gap the CLI doesn't hide: `generate-golden` needs `--symbol` or `--start`/`--end` to know what to capture, and nothing records it for a *new* test, so you still choose it by hand the first time. What CI can fully automate is **re**generating the existing goldens (for example after an RTL or toolchain change, to confirm the expected values did not move), reading the address range from the existing golden JSON itself:

```yaml
name: regenerate-goldens
on: workflow_dispatch

jobs:
  regenerate:
    runs-on: ubuntu-26.04
    container:
      image: ghcr.io/insper-riscv/ci-elf:latest

    steps:
      - uses: actions/checkout@v7
        with:
          submodules: recursive
      - run: uv sync

      - run: riscv-tools --config config.yaml compile --emit mif

      - name: Regenerate every existing golden
        run: |
          data_base=0x00000000   # memory.data_base of config.yaml
          for golden in asm/*/golden.json; do
            [ -f "$golden" ] || continue
            name=$(basename "$(dirname "$golden")")
            elf="build/real/$name.elf"
            march=$(jq -r --arg n "$name" '.[] | select(.name == $n) | .march' build/real/manifest.json)
            # The keys are relative to the data memory and --start/--end are absolute.
            # With a fixed width, the lexicographic minimum and maximum
            # of the keys are the numeric ones.
            min_key=$(jq -r 'keys | min' "$golden")
            max_key=$(jq -r 'keys | max' "$golden")
            start=$(printf '0x%X' $((data_base + min_key)))
            end=$(printf '0x%X' $((data_base + max_key + 1)))
            riscv-tools --config config.yaml generate-golden "$elf" \
                --march "$march" --start "$start" --end "$end" --out "$golden"
          done

      # then diff/commit/open a PR with what changed, using your own git
      # steps: regenerating on its own never pushes anything
```

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../LICENSE).

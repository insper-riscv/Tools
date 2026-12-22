# Troubleshooting

🌐 [Português](../pt-br/troubleshooting.md) · [English](troubleshooting.md)

## 1. `./rt` does not run

| Symptom | Cause | What to do |
| :--- | :--- | :--- |
| `docker: command not found` or `permission denied` on the socket | Docker is not installed or your user cannot use it | Install Docker and add the user to the `docker` group, then open a new session |
| `pull access denied` or a failure to download the image | No network or no access to `ghcr.io` | Check the network; the `ghcr.io/insper-riscv/dev_tools` image is public, and `RISCV_TOOLS_IMAGE` changes the image used |

## 2. `project doctor` fails

`doctor` prints one line per check, with `ok`, `FAILED` or `warning`.

| Line | Cause | What to do |
| :--- | :--- | :--- |
| `FAILED` on a Quartus tool | Quartus is not in the expected folder | Install Quartus Prime Lite in `/opt/altera_lite`, or point `QUARTUS_ROOT` and `QUARTUS_VERSION` to the installation |
| `FAILED` on a platform file | The project is incomplete or was moved | Run the command in the project folder, where `project.yaml` is |
| `warning` on the JTAG cable | No USB-Blaster visible | Check the USB cable, the power of the board and the USB-Blaster `udev` rules; the warning does not stop `build` |

## 3. Command errors

| Message | Cause | What to do |
| :--- | :--- | :--- |
| `--config is required for this subcommand` | The command needs the `config.yaml` of the project | Pass `--config <file>`; the [command reference](commands.md) says which commands require it |
| `riscv-tools <command>: <text>` | An expected error, such as a missing file or key | Read the text, which names what is missing; the command exits with status 1 |

## 4. The board is busy

Each board has a lock file, and whoever uses it keeps it taken during the session. `riscv-tools board select` exits with 3 when all boards are busy, and `board lock --wait` waits for a turn. [`board`](modules/board.md) describes the lock and `board doctor` checks the connected boards.

## 5. Skipped tests

The suite skips the tests that need GHDL, the RISC-V GCC, Spike or `tclsh` when the tool does not exist. Run the suite in the image of the [`Dockerfile`](development.md), which brings all of them.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../LICENSE).

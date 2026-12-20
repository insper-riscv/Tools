# `board`

Finds out which board is plugged into the host, chooses the right board for a platform, locks it for exclusive use and tells which cable to use. The reading of `jtagconfig` is the one of the [`jtag`](jtag.md) module (`read_cables`); this module only interprets what it returns.

## 1. Reference

The module implements the identification algorithm, the nine ambiguity cases (section 6) and the per-board lock (section 7). The known boards come from the catalog read by the `board_schema` module (`Catalog`, packages `boards/<board>/board.yaml` of Platform); only the `jtag` part is used here.

```yaml
board: de0-cv
device: 5CEBA4F23C7
jtag:
  cable: usb-blaster      # usb-blaster-ii, samd21-usbblaster, external
  chain: [{name: "5CE(BA4|FA4)", idcode: "02B050DD", fpga: true}]
```

## 2. What identifies a board

A board is the pair (chain IDCODE, stable path of the USB port). The IDCODE says what the board can be, and the port says which of the candidates it is.

| Source | Use |
| :--- | :--- |
| IDCODE without the 4 version bits | Candidates of the chain; `031050DD` does not tell `10M50DA` from `10M50DC`, and the module warns |
| udev `ID_PATH` of the port (`pci-0000:00:14.0-usb-0:2`) | Disambiguation key; without `udevadm`, the position under `/sys/devices` with the prefix `sys:` serves |
| Cable name (`USB-Blaster [1-2]`) | Only the `-c` argument of the session, never a key |
| USB serial number | Discarded, because the same value shows up on several cables |

The chain of a candidate is compared with the one of the `board.yaml` by rule V17 of the validator (`board_check.check_chain`), the same function that checks the platform. The `DE-SoC` and `USB-BlasterII` cables are of kind `usb-blaster-ii`, and the others are `usb-blaster`.

## 3. Host inventory

The inventory ties a USB port to a board. It is read from `~/.config/riscv-tools/boards.yaml`, or from `/etc/riscv-tools/boards.yaml`, and the first one that exists applies.

```yaml
host: ws
lock_dir: /tmp
boards:
- {id: de0-cv-ws, board: de0-cv, usb_path: "pci-0000:00:14.0-usb-0:2"}
- {id: de2-115-ws, board: de2-115, usb_path: "pci-0000:00:14.0-usb-0:3"}
```

Without the file, a board with a single candidate is still identified, and the `host` is the short machine name or the value of `RISCV_TOOLS_HOST`. The command `board scan --save` records the certain cables; a cable with several candidates asks for `--assign PORT=BOARD`. When the cable of a board moves to another port, the new cable takes the port of the only entry of the same board left without a cable, and the `id` stays.

An entry without `usb_path` matches no cable, so `--board-id` with it is refused.

## 4. Subcommands

| Command | Effect |
| :--- | :--- |
| `board scan [--save] [--assign PORT=BOARD] [--json]` | Lists each cable with chain, port, possible boards and inventory entry |
| `board select [--cable C] [--board-id I] [--board B] [--platform platform.yaml] [--free] [--all] [--json]` | Chooses the board and the cable; `--all` lists every present one |
| `board lock <select options> [--wait [S]] (-- command \| --hold)` | Selects, locks and runs the command under the lock, or holds the lock until standard input closes |
| `board doctor [--json]` | Checks cable, chain, processes and the special boards, changing nothing |

The location options are `--boards-dir` (repeatable, the `boards/` folder of a catalog, besides `RISCV_TOOLS_BOARDS` and the catalogs of the root, of `<root>/hardware` and of `<root>/Insper-RISC-V`, each in `Platform/boards` or in `boards`), `--inventory` and `--host`.

The output of `select` carries `board`, `id`, `cable`, `device` (the `@N: name (0xIDCODE)` identity of the FPGA on the chain, in the format of `quartus.jtag_device`), `idcode`, `port`, `lock_file`, `warnings` and `free`. The exit code is 2 for a selection error, with the case number, and 3 when every board is busy. `board lock` exits with the code of the command it ran, and `board doctor` exits with 1 when a check fails.

## 5. Selection precedence

From the strongest source to the weakest the order is `--cable`, `--board-id`, `--board`, the `board:` of the `platform.yaml` and `auto`. The first three also exist as global options (`riscv-tools --board X run`) and as the variables `RISCV_TOOLS_CABLE`, `RISCV_TOOLS_BOARD_ID` and `RISCV_TOOLS_BOARD`. In `board select` and `lock`, an option written after the subcommand wins over the global one and the variable of the same name. `board scan` and `doctor` look at the whole computer and ignore the three.

| Source | Effect |
| :--- | :--- |
| `--cable` | Forces the cable and dispenses with the inventory; the chain is still checked against the expected board |
| `--board-id` | Picks the inventory entry and checks the cable of its port |
| `--board` or `board: <name>` | Fixes the board and chooses among the cables that present it |
| `board: auto` | Chooses among the present and free boards of `boards:` |

Two equal candidates with no tie-break are a case 2 error with the list of cables. The `--free` option picks, among equal ones, the first free in port order, and never the listing order of `jtagconfig`.

## 6. The nine cases

| # | Case | Result |
| :--- | :--- | :--- |
| 1 | One cable, one candidate | Chosen |
| 2 | Two equal boards on the same host | Error with the list of cables, or the inventory (or `--free`) breaks the tie |
| 3 | Equal boards on different hosts | Each host has its own inventory and the `id` carries the host name |
| 4 | Same IDCODE for different devices | Candidates are the boards that cite the IDCODE; variant warning |
| 5 | Same device on different boards | The inventory, or `--board`, breaks the tie |
| 6 | Revisions of the same device | Warning that the IDCODE does not prove the variant |
| 7 | Unknown IDCODE | Error with the IDCODEs searched and the cables seen |
| 8 | Broken chain | Infrastructure error; only powering the board off and on fixes it |
| 9 | Busy cable | The lock refuses and shows the owner; `--wait` waits |

## 7. Per-board lock

Each board has a lock file, taken with an exclusive `flock` for the whole session. The name is the board identifier without hyphens plus the short hostname of the machine (`de0cv-D-20003267-LINUX.lock`), the name the lab files already use. A host with two boards of the same kind uses the inventory `id`, and an entry can fix the file with `lock_file`.

The owner writes the host, the user, the process, the command and the time into the file. Whoever finds the board busy reads that record; a plain `flock` records nothing, and the message says so. Without `--wait` the lock fails at once, and `--wait` alone waits up to 4 hours.

The lock has to be a regular file; a link or a FIFO in its place is refused, and the owner is not read through them. Asking whether a board is free (`board select`, `board doctor`) does not create the file. The default folder is the same for every user of the computer and does not follow `TMPDIR`.

### 7.1. Host label in the lock

Without the `host` field, the lock name carries the short hostname of the machine (`de0cv-<hostname>.lock`), which is what the lab files use. The laptop uses the label `laptop`. The `host` field of the inventory overrides the label when the file name has to be different.

| Machine | Inventory | DE0-CV file |
| :--- | :--- | :--- |
| Workstation | no `host` (hostname) | `/tmp/de0cv-D-20003267-LINUX.lock` |
| Laptop | `host: laptop` (optional) | `/tmp/de0cv-laptop.lock` |

```yaml
host: laptop
lock_dir: /tmp
boards:
- {id: de0-cv-laptop, board: de0-cv, usb_path: "pci-0000:00:14.0-usb-0:1"}
```

The label also comes from the `RISCV_TOOLS_HOST` variable, when the inventory has no `host`. An entry that needs a file name outside this rule writes it in `lock_file`, and the value applies as is.

```yaml
boards:
- {id: de0-cv-laptop, board: de0-cv, usb_path: "pci-0000:00:14.0-usb-0:1", lock_file: /tmp/de0cv-laptop.lock}
```

## 8. Boards without a standard USB-Blaster

The DE10-Nano uses the USB-Blaster II, with the cable `DE-SoC [USB-1]` and a chain of two devices, the HPS (`4BA00477`) and the FPGA (`02D020DD`). The FPGA is the second on the chain, and the device identity uses position `@2`. The `doctor` warns about firmware not yet loaded (`09fb:6010`), about a cable that does not show up (`09fb:6810` with no `DE-SoC` cable) and suggests removing the HPS from the chain in the programmer on error 209025, without applying anything.

The MKR Vidor 4000 only has the USB of the SAMD21 (`2341:8056`). The `doctor` says that the `USBBlaster` sketch must be loaded into the SAMD21 through the bootloader mode, and the tools do not write the sketch.

The DE0-Nano-SoC has the same cable and the same HPS, and is told apart by the FPGA IDCODE (`02D010DD` instead of `02D020DD`).

`board scan` also lists the boards the USB shows without a readable chain (`usb_only`). The rule reads the IDs of `jtag.usb` of each package, so a new board with a cable of its own needs no code. The plain USB-Blaster ID (`09fb:6001`) names no board, a board that some cable already presents is not listed, and neither are the IDs it shares with another board (the two DE-SoC boards).

## 9. Configuration integration

`riscv-tools` builds the `JtagLink` through the selection when `quartus.jtag_device` is not set, or when `--board` or `--board-id` is given. With `jtag_device` and neither option, the cable is the one that lists its IDCODE, or the one that `--cable` forces, as long as its chain lists the IDCODE. When no cable lists the IDCODE and there is no `--cable`, the cable of the computer is taken if it is the only one; with several, the command stops with an error, because the first one would belong to another board. The keys `quartus.board` (identifier or `auto`) and `quartus.boards` (list that `auto` may take) belong to the `config.yaml` of the project.

The command that `board lock` runs receives the selected cable and board in `RISCV_TOOLS_CABLE` and `RISCV_TOOLS_BOARD`.

## 10. Tests

The observation of each case on hardware is in [Board identification in the laboratory](../board-identification-lab.md).

The tests use fixtures of `jtagconfig` (`tests/fixtures/jtagconfig`), of `lsusb` and of board packages (`tests/fixtures/boards`), with no board or Quartus. They cover cases 1, 2, 4, 5, 6, 7, 8 and 9, the precedence, the inventory registration, the lock against an external `flock`, the subcommands end to end and the handling of the DE10-Nano and the MKR Vidor.

```bash
uv run pytest tests/test_board_scan_select.py tests/test_board_special.py \
  tests/test_board_lock.py tests/test_board_cli.py
```

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

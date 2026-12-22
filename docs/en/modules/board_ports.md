# `board_ports`

Builds the ports of a board top (name, width, direction and pin of each bit) from the roles.

## 1. Purpose

Turns the reference clock, the reset, the I/O roles, the console on pins and the device memories into ports. The pin, `.sdc` and top generators read the same ports, so the name, width and pin of each signal are born once.

A `Port` keeps `alias`, `owner` and `pin` in `link` (`PortLink`), and a `Placement` keeps `pins`, `reason` and `custom` in `wiring` (`PlacementPins`); each field stays readable by its flat name (`port.owner`, `place.pins`).

The port model and the shared helpers live in `model.py`, and the bus, debug and video ports in `buses.py`; `core.py` builds the plan.

## 2. Rules

| Rule | Effect |
| :--- | :--- |
| Bus formats | `LEDR[3]` and `LEDR3` form the vector `LEDR`; a stem with a single member without brackets stays scalar |
| One-bit signal with an index | The port turns the brackets into a suffix (`bMKR_D[12]` becomes `bMKR_D_12`), since brackets are not valid VHDL, and the `.qsf` uses the same name |
| Expansion pin used by an external peripheral | The port of the `gpio` role splits into one-bit ports, and the used pin stays out of the top and of the bank, which keeps its numbering; a group that lists it is refused |
| Bidirectional role | The ports are `inout`, except those of pins the `pins.yaml` says are input only, which stay `in` |
| `gpio` or `seg_display` block | Brings the ports of the role even without the role in `io` |
| Display | One 7-bit `HEX<d>` port per digit, from `HEX[5:0][6:0]` |
| Memory | Signals with the group prefix and `_` (`DRAM_`) form one port per stem; `signals` may be a list of prefixes |
| Video | Does not become a role port: the video pins arrive with the `video` peripheral (one port for each signal of the prefix, `VGA_R`, `VGA_HS` and so on) |
| External peripheral | One port for each pin of the `buses` role of the copy the peripheral uses, with the direction of the registry of kinds, the owner (`owner`) and the pin of the role (`pin`); a bus (`SD_DAT[3:0]`) becomes a vector. A board without the role is an error with `required` and a warning with `optional`, and the peripheral is left out. A pin chosen by the `pins` of the peripheral is named after the signal or, with several signals, `<NAME>_<pin>_pins` |
| Signal of `debug_pins` | Takes the flat (`X1`) or the indexed (`X[1]`) spelling of the bit, whatever the `pins.yaml` uses, and the port takes the name of the `pins.yaml` |
| Missing required role | Error V5 |
| Missing optional role | Warning V6 and no port |
| Console `pins` without a UART | Error V4 |
| Reset on a bit of another role (`KEY[0]`) | Becomes an alias (`KEY(0)`) of that role's port, with no pin of its own, so the pin is never assigned twice; without the role it becomes the scalar port `KEY_0` |

## 3. Clock that leaves by a pin

`memory_clock_port` finds the scalar output port whose name ends in `CLK` inside a memory group, the clock the `.sdc` constrains.

## 4. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_board_ports.py` | DE0-CV ports, flat names, reset alias, two-prefix groups, SRAM, V4 to V6 and the clock plan |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

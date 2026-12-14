# `asic`

Delivers and checks the ASIC target: a netlist synthesized in Yosys, without a process library, in which the BOOT_MEMORY and the instruction memory are mask ROMs, the data memory is SRAM and the bidirectional pins are I/O cells, all as black boxes.

## 1. Commands

```bash
riscv-tools --root . asic generate --platform src/asic/<name>/platform.yaml
riscv-tools --root . asic check --platform src/asic/<name>/platform.yaml
```

`--out` chooses the folder of the files that are not part of the project (default `build/asic/<name>`). The answer is the JSON document of [app_api.md](app_api.md).

| Command | Writes |
| :--- | :--- |
| `generate` | The top `<name>_asic_top.vhd` in the platform folder and, in `--out`, the `.sdc`, `sources.txt` and `macros.json` |
| `check` | `netlist.v`, `netlist.json`, `yosys.log` and `asic-check.json` in `--out`; a synthesis that fails leaves no netlist |

The `.sdc` declares the two clocks, the fetch one and the core one shifted from it, and the false path of the reset. Input and output delays depend on what surrounds the chip and are not written.

## 2. The top

The top connects the SoC to the `boot_memory`, the `flash` and the `ram` of Memory, analyzed in the `asic` variant of the sources ([sources.md](sources.md)). The two clocks and the reset are ports, the console is the UART on two pins and there is no PLL, Virtual JTAG or vendor primitive.

## 3. The check

`check` fails, with exit code 1 and `error.code` `check_failed`, when there is a finding of severity `error`.

| Code | Fails when |
| :--- | :--- |
| `stale_top` | The top is missing or differs from what the platform generates |
| `missing_source` | A file of the project was not generated |
| `vendor_source` | A source is in an `altera/` folder, uses a vendor library or instantiates a megafunction |
| `synthesis` | Yosys or GHDL refuse the design, which includes a latch in the VHDL |
| `latch`, `tristate` | A latch or a tri-state driver is left in the netlist |
| `missing_macro` | A declared macro is not in the netlist |
| `unexpected_black_box` | There is a black box that is not declared, or with other generics |
| `port_width` | A macro port has a width other than its generics say |
| `inferred_memory` | A memory of more than 2048 bits was made of logic |
| `netlist` | The `check` of Yosys found problems |

The declared macros come from the sizes of the map and the widths of the pins, not from the netlist.

The GHDL plugin creates a single module for each component without architecture, with the widths of the first instance, and Yosys would cut the ports of the others. The synthesis replaces those modules with parametrised black boxes before building the hierarchy.

## 4. The report

| Field | Content |
| :--- | :--- |
| `macros`, `black_boxes` | The declared and the found ones, with generics and count |
| `cells`, `cell_types`, `flip_flop_bits` | Size of the netlist in Yosys cells |
| `init_values` | `reset_covered`, `power_up`, `no_init` and the signals without reset (`items`) |
| `multipliers` | Multipliers left to the library |
| `inferred_memories` | Memories made of logic |

In `init_values`, a bit counts as covered when Yosys recognises a reset on the flip-flop. `power_up` are the bits without reset with an initial value in the VHDL, which an ASIC ignores, and `no_init` those without reset and without value. A reset written as a data multiplexer counts as not covered. The report informs and does not fail.

## 5. What the check does not tell

The check is structural. Behaviour is verified by running programs on the top, with the models of the macros, through `riscv-tools sim`, and a netlist without that simulation is not called verified. The simulation is of the VHDL of the top, not of the netlist, and there is no measure of frequency or area.

## 6. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_asic.py` | The project, the top, the generated files, the source variant, the netlist reading, the findings and the answer of the command |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

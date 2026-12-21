# `quartus_values`

Checks what goes to a Quartus file or command before it is written.

## 1. Purpose

The `.qsf` and the `.qpf` are Tcl, and the `-o` of `quartus_pgm` has its own syntax. The values come from YAML manifests and from the board catalog. The module refuses a value instead of escaping it.

## 2. What is refused

| Value | Refused |
| :--- | :--- |
| Tcl text (family, I/O standard, revision) | Empty, control characters, `[`, `]`, `$`, `{`, `}`, `;`, `\` and `"` |
| Unquoted word (device, top, `.sdc`, sources, pin, role) | The same, and spaces |
| PLL clock node pattern (`clock_node_pattern`, between braces in the `.sdc`) | Anything but letters, digits and `_ . \| ~ : < > [ ] * -`, which bars spaces, braces, quotes, `$`, `;` and `\` |
| Signal of `-to` | What is not `NAME`, `NAME[3]` or `NAME[*]` |
| `qsf` line of the family | What is not a single literal `set_global_assignment` or `set_instance_assignment`, and every name outside the allowed list (section 3) |
| Revision name on the command line | Empty or starting with `-` |
| `.sof` path in `quartus_pgm -o` | `;`, `@` and line breaks |

## 3. Assignments allowed in the family file

The list holds only settings of the device and of the pins. A name that points to a file or a command is left out, because Quartus would read the target as Tcl. A new assignment enters the list together with its test.

| Group | Names |
| :--- | :--- |
| Device configuration | `INTERNAL_FLASH_UPDATE_MODE`, `ENABLE_BOOT_SEL_PIN`, `ENABLE_CONFIGURATION_PINS`, `ENABLE_INIT_DONE_OUTPUT`, `CRC_ERROR_OPEN_DRAIN`, `ERROR_CHECK_FREQUENCY_DIVISOR`, `ON_CHIP_BITSTREAM_DECOMPRESSION`, `ACTIVE_SERIAL_CLOCK`, `USE_CONFIGURATION_DEVICE`, `STRATIX_CONFIGURATION_DEVICE`, `STRATIXIII_CONFIGURATION_SCHEME`, `STRATIXV_CONFIGURATION_SCHEME`, `CYCLONEII_RESERVE_NCEO_AFTER_CONFIGURATION`, `RESERVE_FLASH_NCE_AFTER_CONFIGURATION` |
| Pins | `IO_STANDARD`, `STRATIX_DEVICE_IO_STANDARD`, `SLEW_RATE`, `WEAK_PULL_UP_RESISTOR`, `RESERVE_PIN`, `RESERVE_ALL_UNUSED_PINS`, `RESERVE_ALL_UNUSED_PINS_WEAK_PULLUP` |
| Supply, temperature and effort | `NOMINAL_CORE_SUPPLY_VOLTAGE`, `MIN_CORE_JUNCTION_TEMP`, `MAX_CORE_JUNCTION_TEMP`, `POWER_PRESET_COOLING_SOLUTION`, `POWER_BOARD_THERMAL_MODEL`, `OPTIMIZATION_MODE`, `FITTER_EFFORT` |

## 4. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_quartus_values.py` | Each refusal of the `.qsf`, the `.qpf`, the pins and the clock node pattern, and the lines of the real catalog |
| `tests/test_program_arguments.py` | The `-o` of `quartus_pgm` and the revision name |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

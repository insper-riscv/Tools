# `jtag_bitbang`

Links OpenOCD to a simulated design. OpenOCD moves the JTAG pins with the `remote_bitbang` protocol, one character at a time over TCP, and this module applies them to the signals of a `cocotb` test.

## 1. Use in the testbench

```python
import cocotb
from cocotb.triggers import Timer
from riscv_tools import jtag_bitbang


@cocotb.test()
async def openocd_session(dut):
    pins = jtag_bitbang.JtagPins(
        dut.i_tck, dut.i_tms, dut.i_tdi, dut.o_tdo, dut.i_trst_n
    )
    with jtag_bitbang.BitbangServer(9824) as server:
        await jtag_bitbang.serve(
            server,
            pins,
            lambda: Timer(50, unit="ns"),
            lambda: Timer(5, unit="us"),
        )
```

The signal names are the ones of the design, and `trst_n` is optional. The clock of the design runs apart, so the hart keeps executing while OpenOCD sends nothing. The simulation ends when OpenOCD disconnects. The fourth argument is optional and spaces out the polls after 64 in a row without a command, so that the simulator does not wake the testbench at every half `TCK` period.

On the other side, with the test running:

```bash
riscv-tools debug build/program.elf --platform platform.yaml --target remote-bitbang --jtag-port 9824
```

## 2. Protocol

| Character | Effect |
| :--- | :--- |
| `0` to `7` | Writes `tck`, `tms` and `tdi`, from the highest bit to the lowest. |
| `R` | Answers the level of `tdo`. |
| `r`, `s`, `t`, `u` | Reset lines; only `trst` reaches a pin. |
| `Q` | Ends; what follows in the same packet is dropped. |

The server only listens on the loopback and serves one connection. An undefined or floating `tdo`, as before the reset of the TAP, is answered as 0.

## 3. Tests

`tests/test_jtag_bitbang.py` checks the protocol, the pins and, where there is an `openocd`, a real OpenOCD reading the IDCODE of a TAP modelled in Python.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

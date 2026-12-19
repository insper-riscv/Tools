# `jtag_bitbang`

Liga o OpenOCD a um projeto simulado. O OpenOCD move os pinos JTAG pelo protocolo `remote_bitbang`, um caractere por vez sobre TCP, e este módulo os aplica nos sinais de um teste `cocotb`.

## 1. Uso no testbench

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

Os nomes dos sinais são os do projeto, e o `trst_n` é opcional. O relógio do projeto roda à parte, então o hart continua executando enquanto o OpenOCD não manda nada. A simulação termina quando o OpenOCD se desconecta. O quarto argumento é opcional e espaça as consultas depois de 64 seguidas sem comando, para o simulador não acordar o testbench a cada meio período de `TCK`.

Do outro lado, com o teste no ar:

```bash
riscv-tools debug build/programa.elf --platform platform.yaml --target remote-bitbang --jtag-port 9824
```

## 2. Protocolo

| Caractere | Efeito |
| :--- | :--- |
| `0` a `7` | Escreve `tck`, `tms` e `tdi`, do bit mais alto ao mais baixo. |
| `R` | Responde o nível de `tdo`. |
| `r`, `s`, `t`, `u` | Linhas de *reset*; só o `trst` chega a um pino. |
| `Q` | Encerra; o que vem depois no mesmo pacote é descartado. |

O servidor escuta só no *loopback* e atende uma conexão. Um `tdo` indefinido ou flutuante, como antes do *reset* do TAP, é respondido como 0.

## 3. Testes

`tests/test_jtag_bitbang.py` confere o protocolo, os pinos e, onde há `openocd`, a leitura do IDCODE de um TAP modelado em Python por um OpenOCD de verdade.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

# `sdram_clock`

🌐 [Português](sdram_clock.md) · [English](../../en/modules/sdram_clock.md)

Calcula e confere o relógio da SDRAM e o do núcleo da plataforma.

## 1. Os relógios da plataforma

A seção `clocks` do `platform.yaml` é a fonte única das frequências: o PLL, o `.sdc` e o pacote VHDL saem dela (ver [pll_generator](pll_generator.md)). O mapa de memória lê dela o relógio do controlador da SDRAM e o do núcleo.

```yaml
clocks:
  core:  {mhz: 76.923077, phase_ps: 7500}  # relógio do núcleo
  mem:   {mhz: 100}                        # relógio do controlador da SDRAM
```

| Saída | Conteúdo |
| :--- | :--- |
| Pacote VHDL (`vhdl`) | `SDRAM_CLOCK_HZ` e `SDRAM_TCK_PS` de `clocks.mem`, o período em picossegundos com que o controlador e o modelo do chip convertem os tempos do chip em ciclos |
| Símbolos dos `checks` | `CLOCKS.mem_mhz`, `CLOCKS.mem_tck_ps`, `CLOCKS.core_mhz` (arredondado) e `CLOCKS.core_phase_ps` |

Todo relógio declarado precisa de `mhz` positivo, e `clocks.mem` precisa ser um número inteiro de hertz cujo período inteiro em picossegundos devolva a frequência com menos de 1 Hz de diferença (133,333333 MHz vale 7500 ps); a falta ou o excesso é um erro antes de gerar e no `check-memory-map`. A fase do pino `DRAM_CLK` pertence à placa (`memories.sdram.clk_phase_ps` do `board.yaml`), e `clocks.mem.pin_phase_ps` a substitui quando a frequência da plataforma pede outra. A seção `interrupts` nomeia `INTERRUPTS.tick_cycles`, os ciclos de clock por incremento do `mtime`, para os `checks`.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

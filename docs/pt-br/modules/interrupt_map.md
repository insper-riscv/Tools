# `interrupt_map`

🌐 [Português](interrupt_map.md) · [English](../../en/modules/interrupt_map.md)

Lê as interrupções da plataforma: o PLIC, o CLINT, as fontes de cada periférico e os temporizadores de uso geral.

## 1. As interrupções da plataforma

Uma plataforma com as interrupções de máquina liga a extensão `Interrupts` em `core` (o núcleo só as habilita se tiver `Zicsr`), lista o `CLINT` e, para as linhas externas, o `EXT_IRQ` entre os `peripherals`, e descreve o relógio na seção `interrupts`.

```yaml
core: {xlen: 32, base: I, extensions: [Zicsr, Interrupts]}
peripherals:
  CLINT:   {base: 0xE0000000, size: 64K}
  EXT_IRQ: {base: 0xF0000000, size: 16}
interrupts:
  clock_hz: 50000000   # relógio do domínio do núcleo e do CLINT
  mtime_hz: 1000000    # taxa com que o mtime do CLINT conta
```

O `mtime` do CLINT é um contador próprio, ajustado por `mtime_hz`, e é independente do CSR `time` da Zicntr, que o núcleo atende. Com `clocks.core` na plataforma o `clock_hz` é omitido e vale o relógio do núcleo arredondado para um número inteiro de ciclos por incremento; escrito, ele precisa ser esse valor. O `clock_hz` precisa ser múltiplo de `mtime_hz`, o núcleo precisa ter `Interrupts`, e `peripherals` precisa ter o `CLINT`; a ausência de qualquer um deles é um erro antes de gerar e no `check-memory-map`.

| Saída | Constantes |
| :--- | :--- |
| Pacote VHDL (`vhdl`) | `PRIV_M_INTERRUPTS`, `CLOCK_HZ`, `MTIME_HZ` e `CLINT_TICK_CYCLES` (ciclos de relógio por incremento do `mtime`, o genérico `tick_cycles` do CLINT), além de `CLINT_BASE`, `CLINT_INDEX`, `EXT_IRQ_BASE` e `EXT_IRQ_INDEX` |
| Cabeçalho do runtime (`runtime`) | `RV32_CLINT_BASE`, `RV32_MSIP`, `RV32_MTIMECMP`, `RV32_MTIME` e `RV32_MTIME_HZ`, que o `FreeRTOSConfig.h` usa em `configMTIMECMP_BASE_ADDRESS`, `configMTIME_BASE_ADDRESS` e `configCPU_CLOCK_HZ` |

Os deslocamentos dos registradores dentro da janela de 64 KiB do CLINT seguem o leiaute da SiFive que o porte do FreeRTOS espera.

### 1.1. PLIC e fontes de interrupção

Uma plataforma com PLIC o lista em `peripherals` com um `size` (a janela que ele decodifica, potência de dois de pelo menos `0x200008` bytes) e o descreve em `interrupts`.

```yaml
peripherals:
  PLIC: {base: 0xF0000000, size: 4M}
interrupts:
  plic: {priority_bits: 3}
  sources:                 # identificadores das linhas ligadas ao PLIC
    - {name: UART, id: 1}
    - {name: TIMER, id: 5}
```

| Saída | Constantes |
| :--- | :--- |
| Pacote VHDL (`vhdl`) | `PLIC_N_SOURCES` (o maior identificador), `PLIC_PRIORITY_BITS`, `PLIC_ADDR_WIDTH` (a janela em palavras, como potência de dois) e `IRQ_<NOME>` por fonte |
| Cabeçalho do runtime (`runtime`) | `RV32_PLIC_PRIORITY`, `RV32_PLIC_PENDING`, `RV32_PLIC_ENABLE`, `RV32_PLIC_THRESHOLD`, `RV32_PLIC_CLAIM` e `RV32_IRQ_<NOME>` por fonte |

Identificadores repetidos, fora de 1 a 1023, `priority_bits` fora de 1 a 32 e janela sem `size` ou de tamanho inválido são erros antes de gerar.

$$ \text{msip} = base, \quad \text{mtimecmp} = base + \texttt{0x4000}, \quad \text{mtime} = base + \texttt{0xBFF8} $$

### 1.2. Temporizadores de uso geral

A plataforma pode ter qualquer quantidade de temporizadores. Cada um é uma entrada de `peripherals` com `kind: timer`, nome livre, `base` própria e `size` de pelo menos 32 bytes (os oito registradores).

```yaml
peripherals:
  TIMER0:
    kind: timer
    base: 0x80006000
    size: 64
  TIMER1:
    kind: timer
    base: 0x80006100
    size: 64
```

A entrada chamada `TIMER` sem `kind` também é um temporizador, então as plataformas com um só continuam como estão. Cada temporizador tem uma fonte própria no PLIC, e a lista `interrupts.sources` não precisa nomeá-lo.

| Situação | Número da fonte |
| :--- | :--- |
| O temporizador está em `interrupts.sources` | O que está escrito (não pode ser 1, 2, 3, 4 nem 6, as linhas fixas do SoC) |
| O temporizador não está em `sources` | O menor número a partir de 5 que nenhuma fonte usa e que não é linha fixa, na ordem de `peripherals` |

A regra só depende do arquivo, então as fontes dos outros periféricos não mudam de número com a quantidade de temporizadores.

| Saída | Constantes |
| :--- | :--- |
| Pacote VHDL (`vhdl`) | `<NOME>_BASE` e `<NOME>_INDEX` de cada um, `IRQ_<NOME>`, `TIMER_COUNT` e as tabelas `TIMER_INDICES` (o índice de cada um nas tabelas de janelas) e `TIMER_IRQ_IDS` (a fonte de cada um, 0 sem PLIC), vazias sem temporizador |
| Cabeçalho do runtime (`runtime`) | `RV32_<NOME>_BASE` e `RV32_IRQ_<NOME>` de cada um |
| Topo da placa (`board generate`) | `timer_indices => TIMER_INDICES` e `timer_irq_ids => TIMER_IRQ_IDS` no SoC, só quando há temporizador |

O `kind` é um entre `timer`, `gpio`, `seg_display` e os externos da seção 4.6 de [`memory_map`](memory_map.md) (a lista fica num só lugar, `memory_map/kinds.py`). O temporizador precisa de `size`, que um bloco `gpio` ou `seg_display` não pode ter (a janela vem dos grupos). Um `kind` desconhecido (V-P7), uma janela menor que 32 bytes (V-P8), um nome que não é identificador VHDL ou que repete em maiúsculas (V-P9) e uma fonte presa numa linha fixa (V-P10) são erros antes de gerar. O alinhamento e a sobreposição das janelas seguem as regras dos outros periféricos (V-P2, V-P4 e V-P5).

## 2. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_interrupts.py` | O pacote traz `PRIV_M_INTERRUPTS`, `CLOCK_HZ`, `MTIME_HZ` e `CLINT_TICK_CYCLES`, o cabeçalho traz os registradores do CLINT e a taxa do `mtime`, e uma seção inconsistente (taxa, CLINT ausente, perfil sem as interrupções) é rejeitada. |
| `tests/test_timers.py` | Zero, um, três e oito temporizadores dão as tabelas, as linhas e o cabeçalho, as fontes dos outros periféricos nunca mudam, o nome `TIMER` continua válido, e um tipo, tamanho, nome, alinhamento, sobreposição ou linha fixa errados é rejeitado. |
| `tests/test_irq_lines.py` | Só as fontes listadas viram `*_irq_id`, e o generic só chega ao SoC ou ao toplevel que o declara. |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

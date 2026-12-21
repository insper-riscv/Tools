# `quartus_values`

Confere o que vai para um arquivo ou comando do Quartus antes de ser escrito.

## 1. Função

O `.qsf` e o `.qpf` são Tcl, e o `-o` do `quartus_pgm` tem sintaxe própria. Os valores vêm de manifestos YAML e do catálogo de placas. O módulo recusa o valor, em vez de escapá-lo.

## 2. O que é recusado

| Valor | Recusado |
| :--- | :--- |
| Texto em Tcl (família, padrão de E/S, revisão) | Vazio, caracteres de controle, `[`, `]`, `$`, `{`, `}`, `;`, `\` e `"` |
| Palavra sem aspas (dispositivo, topo, `.sdc`, fontes, pino, papel) | O mesmo, e espaços |
| Padrão do nó de relógio do PLL (`clock_node_pattern`, entre chaves no `.sdc`) | Tudo fora de letras, dígitos e `_ . \| ~ : < > [ ] * -`, o que barra espaço, chaves, aspas, `$`, `;` e `\` |
| Sinal de `-to` | O que não é `NOME`, `NOME[3]` ou `NOME[*]` |
| Linha `qsf` da família | O que não é uma única `set_global_assignment` ou `set_instance_assignment` literal, e todo nome fora da lista de permitidos (seção 3) |
| Nome de revisão na linha de comando | Vazio ou começado por `-` |
| Caminho do `.sof` no `quartus_pgm -o` | `;`, `@` e quebras de linha |

## 3. Atribuições permitidas no arquivo de família

A lista só tem configuração do dispositivo e dos pinos. Um nome que aponta para um arquivo ou um comando fica de fora, porque o Quartus leria o alvo como Tcl. Uma atribuição nova entra na lista junto com o teste dela.

| Grupo | Nomes |
| :--- | :--- |
| Configuração do dispositivo | `INTERNAL_FLASH_UPDATE_MODE`, `ENABLE_BOOT_SEL_PIN`, `ENABLE_CONFIGURATION_PINS`, `ENABLE_INIT_DONE_OUTPUT`, `CRC_ERROR_OPEN_DRAIN`, `ERROR_CHECK_FREQUENCY_DIVISOR`, `ON_CHIP_BITSTREAM_DECOMPRESSION`, `ACTIVE_SERIAL_CLOCK`, `USE_CONFIGURATION_DEVICE`, `STRATIX_CONFIGURATION_DEVICE`, `STRATIXIII_CONFIGURATION_SCHEME`, `STRATIXV_CONFIGURATION_SCHEME`, `CYCLONEII_RESERVE_NCEO_AFTER_CONFIGURATION`, `RESERVE_FLASH_NCE_AFTER_CONFIGURATION` |
| Pinos | `IO_STANDARD`, `STRATIX_DEVICE_IO_STANDARD`, `SLEW_RATE`, `WEAK_PULL_UP_RESISTOR`, `RESERVE_PIN`, `RESERVE_ALL_UNUSED_PINS`, `RESERVE_ALL_UNUSED_PINS_WEAK_PULLUP` |
| Alimentação, temperatura e esforço | `NOMINAL_CORE_SUPPLY_VOLTAGE`, `MIN_CORE_JUNCTION_TEMP`, `MAX_CORE_JUNCTION_TEMP`, `POWER_PRESET_COOLING_SOLUTION`, `POWER_BOARD_THERMAL_MODEL`, `OPTIMIZATION_MODE`, `FITTER_EFFORT` |

## 4. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_quartus_values.py` | Cada recusa do `.qsf`, do `.qpf`, dos pinos e do padrão do nó de relógio, e as linhas do catálogo real |
| `tests/test_program_arguments.py` | O `-o` do `quartus_pgm` e o nome da revisão |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

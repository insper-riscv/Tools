# `jtag`

Identifica a conexão JTAG ativa e roda contra ela os scripts `.tcl` que acompanham este pacote. É a base compartilhada em que todo outro módulo que toca JTAG se apoia ([`mem_edit`](mem_edit.md), [`rom_writer`](rom_writer.md), [`ram_zero`](ram_zero.md), [`ram_dump`](ram_dump.md), [`htif`](htif.md), [`quartus_program`](quartus_program.md)).

## 1. Identificando uma conexão: `JtagLink`

Os campos de uma conexão JTAG se comportam de forma diferente ao longo do tempo:

| Campo | O que é | Estabilidade |
| :--- | :--- | :--- |
| `hardware_name` | O nome do cabo `"USB-Blaster [<bus>-<port>]"` | Muda entre reboots e renumeração do hub, então é sempre detectado em tempo real por `detect_jtag_hardware()`, que escolhe o cabo cuja cadeia lista o IDCODE de `jtag_device` (se há um cabo só, ele, mesmo sem listar o IDCODE; com vários e nenhum que o liste, é um erro), nunca lido da configuração. A identificação da placa, com a porta USB como desempate, está em [`board`](board.md). |
| `device_name` | A string de identidade JTAG do chip alvo | Estável entre reboots; vem da configuração do próprio projeto (`quartus.jtag_device`). |
| `sdram_instance` | O índice da instância do Virtual JTAG da porta de depuração da SDRAM | Fixado no topo da plataforma (`sld_instance_index`); vem da configuração (`quartus.sdram_debug_instance`) e chega ao script `sdram_dbg.tcl` pela variável de ambiente `RV32_SDRAM_DEBUG_INSTANCE`. |

## 2. Leitura do `jtagconfig`

`read_cables()` roda o `jtagconfig` uma só vez e devolve todos os cabos, cada um com o nome, os dispositivos da cadeia (posição, IDCODE e nome) e o erro que o `jtagconfig` imprimiu no lugar da cadeia. `parse_jtagconfig()` faz a mesma leitura sobre um texto, e é o que os testes usam com fixtures. `same_idcode()` compara dois IDCODEs sem os 4 bits de versão. Nenhum outro módulo nem repositório lê o `jtagconfig`; o módulo [`board`](board.md) e o runner do Tests partem desta leitura.

## 3. Saúde da chain

O `jtag_chain_healthy()` roda o `jtagconfig` e devolve `False` se a saída contém "chain broken" (sem diferenciar maiúsculas) ou se o `jtagconfig` não é encontrado; `True` caso contrário, inclusive quando nenhum cabo é listado. Feito para ser consultado num laço, por exemplo enquanto se espera alguém desligar e ligar fisicamente uma placa travada (veja o [`orchestrator`](orchestrator.md)).

## 4. Configuração

| Chave | Significado |
| :--- | :--- |
| `quartus.jtag_device` | A string de IDCODE JTAG da própria FPGA. Um projeto sem ela seleciona a placa pelo módulo [`board`](board.md). |
| `quartus.board` | Identificador da placa ou `auto`, chave do `config.yaml`. |
| `quartus.boards` | Lista de placas que o `auto` pode tomar. |
| `quartus.sdram_debug_instance` | O índice da instância do Virtual JTAG da porta de depuração da SDRAM. O padrão é 0; uma plataforma que também tem o carregador da memória de instruções dá outro índice à porta de depuração. |
| `quartus.sdram_debug_protocol` | Protocolo da porta de depuração da SDRAM, `capabilities` (padrão) ou `memory-v0.6` (ver [`sdram_debug`](sdram_debug.md)). |
| `quartus.display_digits` | Dígitos do registrador do display, 6 por padrão (ver [`display`](display.md)). |

## 5. Pré-requisitos

- O Quartus Prime Lite no `PATH` (`quartus_stp`, `quartus_sh`, `quartus_pgm`, `jtagconfig`), instalado como no `QUARTUS_INSTALL.md` do Infra, e uma placa com um USB-Blaster conectado por JTAG.

Os scripts que recebem um arquivo o abrem pelo caminho absoluto, então um nome começado por `|` é um arquivo e não um comando.

## 6. Testes

A leitura do `jtagconfig` e a escolha do cabo têm testes com fixtures em `tests/test_jtag_link.py` e `tests/test_board_*.py`. O acesso ao cabo em si não tem teste automatizado aqui; um runner self-hosted preparado como no `RUNNER_SETUP.md` do Infra roda a suíte de hardware real de um projeto consumidor (`riscv-tools run`), que é o único lugar onde este módulo é exercitado.

## 7. Uso

Não é um subcomando próprio da CLI: todo outro módulo que toca JTAG recebe um `JtagLink` como argumento em vez de construir um, e chama `jtag.run`/`jtag.run_tcl` para de fato invocar um script `.tcl` contra ele.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

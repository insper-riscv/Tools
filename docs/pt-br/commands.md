# Referência de comandos

🌐 [Português](commands.md) · [English](../en/commands.md)

## 1. Como chamar um comando

A forma geral é `riscv-tools [opções globais] <comando> [opções]`. A opção `--config` indica o `config.yaml` do projeto, que descreve como compilar e rodar. O `platform.yaml` descreve o hardware, ou seja, núcleo, memórias e periféricos. A coluna `--config` das tabelas diz quais comandos o exigem.

```bash
uv run riscv-tools --version                  # ou -V, a versão instalada
uv run riscv-tools --help                     # todos os comandos
uv run riscv-tools <comando> --help           # as opções de um comando
```

As demais opções globais estão em [`cli`](modules/cli.md). Cada opção de cada comando está em [Opções por comando](command-options.md).

## 2. Criar um projeto

| Comando | `--config` | O que faz |
| :--- | :--- | :--- |
| [`new-project`](modules/new_project.md) | não | Cria um projeto para uma placa do catálogo, para simulação ou para ASIC. |
| [`project build`, `flash`, `doctor`, `help`](modules/project.md) | não | Compila, grava, confere e explica o projeto criado. |
| [`project migrate`](modules/migrate.md) | não | Cria o projeto de outra placa a partir de um existente. |
| [`base status`, `fetch`, `update`](modules/app_api.md) | não | Baixa e atualiza a cópia local da `Platform` e dos módulos. |
| [`describe`](modules/app_api.md) | não | Lista, em JSON, placas, alvos, perfis e periféricos. |
| [`platform show`, `apply`, `check`](modules/app_api.md) | não | Lê, altera e confere o `platform.yaml` em JSON. |
| [`platform sync`](modules/platform_sync.md) | não | Escreve o `config.yaml` de uma plataforma no projeto que a consome. |

```bash
uv run riscv-tools new-project --new demo --board de0-cv
```

## 3. Compilar

| Comando | `--config` | O que faz |
| :--- | :--- | :--- |
| [`compile`](modules/compiler.md) | sim | Compila os testes para `.mif`, `.hex` ou [assembly](modules/c_to_asm.md). |
| [`generate-header`](modules/htif.md) | sim | Gera o `rv32_test.h`, o cabeçalho que um teste usa para terminar. |
| [`generate-memory-map`](modules/memory_map.md) | não | Gera opções do ligador, script da memória de boot e pacote VHDL. |
| [`generate-config-pkg`](modules/config_package.md) | não | Gera o pacote VHDL de constantes de uma plataforma. |
| [`profiles`](modules/profiles.md) | não | Lista as combinações válidas de extensões do núcleo. |
| [`check-boot-size`](modules/boot_size.md) | não | Confere se o código de boot cabe na `BOOT_MEMORY`. |
| [`check-multilib`](modules/multilib.md) | não | Confere se as bibliotecas do GCC servem ao `-march` e ao `-mabi`. |
| [`build-libs`](modules/libs_build.md) | não | Gera num cache do projeto as bibliotecas C, C++ ou Rust de um `-march` e um `-mabi`. |

```bash
uv run riscv-tools --config config.yaml compile --emit mif
uv run riscv-tools --config config.yaml compile --emit mif --only test-a,test-b
uv run riscv-tools --config config.yaml compile --emit asm
```

## 4. Simular

O `sim` precisa do GHDL no `PATH` e o `spike-run` precisa do Spike, o simulador de instruções de referência do RISC-V. Um golden é o resultado esperado de um teste, guardado em JSON.

| Comando | `--config` | O que faz |
| :--- | :--- | :--- |
| [`sim`](modules/sim_runner.md) | sim | Roda os testes compilados na simulação cocotb com GHDL. |
| [`spike-run`](modules/spike_run.md) | sim | Roda cada teste no Spike e informa se passou. |
| [`debug`](modules/debug_session.md) | não | Depura o programa com OpenOCD e GDB no Spike ou num JTAG, com *semihosting*. |
| [`debug-semihosting`](modules/debug_session.md) | não | Escreve o módulo de *semihosting* de um programa Rust. |
| [`generate-golden`](modules/golden_generator.md) | sim | Gera um golden rodando um ELF no Spike. |
| [`trace-compare`](modules/trace_compare.md) | não | Aponta a primeira instrução em que o projeto diverge do Spike. |
| [`trace`](modules/trace_common.md) | não | Configura (`trace configure`), liga (`start`), desliga (`stop`), coleta (`collect`) e decodifica (`decode`) o trace do processador. |

```bash
uv run riscv-tools --config config.yaml compile --emit hex
uv run riscv-tools --config config.yaml sim --only test-a,test-b
uv run riscv-tools --config config.yaml generate-golden build/real/some_test.elf \
    --march rv32im --start 0x10 --end 0x20 --out golden/some_test.json
```

## 5. Usar a placa

A SDRAM é o chip de memória externa da placa, alcançado por uma porta de depuração na JTAG.

### 5.1. Escolher e programar

| Comando | `--config` | O que faz |
| :--- | :--- | :--- |
| [`board scan`, `select`, `lock`, `doctor`](modules/board.md) | não | Identifica, escolhe, trava e diagnostica as placas. |
| [`board generate`](modules/board_generate.md) | não | Gera o projeto do Quartus de uma plataforma em uma placa. |
| [`program`](modules/quartus_program.md) | sim | Compila o projeto do Quartus e grava a FPGA. |

### 5.2. Rodar e observar

| Comando | `--config` | O que faz |
| :--- | :--- | :--- |
| [`run`](modules/orchestrator.md) | sim | Roda os testes no hardware e confere os resultados. |
| [`console`](modules/uart_console.md) | sim | Mostra a saída do programa pela UART JTAG. |
| [`display`](modules/display.md) | sim | Lê ou escreve o display de sete segmentos. |
| [`htif read`, `restart`](modules/htif.md) | sim | Lê o resultado do programa ou o reinicia. |

```bash
uv run riscv-tools --config config.yaml run
uv run riscv-tools --config config.yaml run --exclude test-a,test-b
```

### 5.3. Acessar as memórias

| Comando | `--config` | O que faz |
| :--- | :--- | :--- |
| [`write-instr`](modules/rom_writer.md) | sim | Grava um `.mif` na memória de instruções sem reprogramar a FPGA. |
| [`zero-data`](modules/ram_zero.md) | sim | Zera a memória de dados. |
| [`dump-data`](modules/ram_dump.md) | sim | Copia a memória de dados, ou uma região da SDRAM, para um arquivo. |
| [`load-data`](modules/ram_load.md) | sim | Carrega um binário na SDRAM, confere e dispara o programa. |
| [`load-instr`](modules/flash_load.md) | sim | Grava um programa na memória de instruções que fica na SDRAM. |
| [`flash-image pack`, `verify`, `send`](modules/flash_image.md) | `send` | Empacota, confere e envia a imagem de um programa. |

## 6. Certificar

A ACT4 é a suíte de certificação da arquitetura RISC-V.

| Comando | `--config` | O que faz |
| :--- | :--- | :--- |
| [`certify`](modules/certify.md) | sim | Compila e roda a ACT4 na simulação cocotb com GHDL. |
| [`certify-board`](modules/certify.md) | sim | Compila os testes da ACT4 e roda cada um na placa. |

## 7. Verificar

### 7.1. Repositório e código

| Comando | `--config` | O que faz |
| :--- | :--- | :--- |
| [`check-guides`](modules/guides.md) | não | Confere o código contra os guias de contribuição da organização. |
| [`check-tree`](modules/tree_check.md) | não | Confere as pastas e os arquivos de um repositório. |
| [`check-paths`](modules/path_check.md) | não | Falha quando um caminho listado no projeto não existe. |
| [`check-names`](modules/check_names.md) | não | Recusa os nomes que a configuração e o RTL não aceitam. |
| [`check-vhdl-style`](modules/vhdl_style.md) | não | Confere o estilo dos arquivos VHDL com o VSG. |
| [`vsg-config`, `vsg-rules`, `vhdl-files`](modules/vhdl_style.md) | não | Mostram a configuração, as regras e os arquivos do VSG. |
| [`vhdl-sort`](modules/vhdl_sort.md) | não | Ordena arquivos VHDL por dependência para a análise do GHDL. |
| [`extensions`](modules/extensions.md) | não | Confere o que sai da tabela de extensões e, com `--write`, reescreve. |
| [`sources`](modules/sources.md) | não | Lista os fontes de um alvo a partir dos manifestos `provides`. |
| [`ipxact extract`, `generate`, `check`](modules/ipxact.md) | não | Gera e confere as descrições IP-XACT dos blocos VHDL. |

```bash
uv run riscv-tools vhdl-sort src/**/*.vhd
```

### 7.2. Plataforma e hardware

| Comando | `--config` | O que faz |
| :--- | :--- | :--- |
| [`check-memory-map`](modules/memory_map.md) | não | Confere se as cópias do mapa de memória concordam com o `platform.yaml`. |
| [`check-boards`](modules/board_schema.md) | não | Confere o catálogo de placas, famílias e chips. |
| [`check-fit`](modules/fit_estimate.md) | não | Confere se o circuito compilado cabe na placa. |
| [`calibrate run`, `fit`, `verify`](modules/calibration.md) | não | Mede perfis no Quartus e ajusta o estimador de recursos. |
| [`timing-paths`](modules/timing_paths.md) | sim | Lista os piores caminhos de setup do projeto compilado. |
| [`asic generate`, `check`](modules/asic.md) | não | Gera os arquivos do alvo ASIC e confere a netlist do Yosys. |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../LICENSE).

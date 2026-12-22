# Documentação do RISC-V Tools

🌐 [Português](README.md) · [English](../en/README.md)

## 1. Guias e referências

| Documento | O que traz |
| :--- | :--- |
| [Referência de comandos](commands.md) | Cada comando, agrupado por tarefa. |
| [Referência de configuração](configuration.md) | As chaves do `config.yaml`. |
| [Opções por comando](command-options.md) | Cada opção de cada comando, gerada do leitor de argumentos. |
| [Instalação](installation.md) | Instalar a partir do pacote publicado ou do código. |
| [Arquitetura](architecture.md) | Entradas, fluxo de dados e camadas do pacote. |
| [Solução de problemas](troubleshooting.md) | Erros comuns do `./rt`, do `project doctor` e da placa. |
| [Criando um teste em C](creating-a-c-test.md) | Como escrever um teste em C. |
| [Criando um teste em assembly](creating-an-asm-test.md) | Como escrever um teste em assembly. |
| [Gerando um golden pelo Spike](generating-a-golden.md) | Como obter o resultado esperado de um teste. |
| [Workflows do GitHub Actions](github-actions.md) | Um workflow de CI para cada tarefa. |
| [Protocolo HTIF](htif-protocol.md) | Como o programa informa o resultado ao computador. |
| [Identificação da placa no laboratório](board-identification-lab.md) | Casos de ambiguidade entre placas observados em hardware. |
| [Desenvolvimento](development.md) | Testes e organização do pacote. |
| [Publicação de uma versão](release.md) | O que o release faz e o que o pull request de uma versão atualiza. |
| [Adicionar uma placa](https://github.com/insper-riscv/Insper-RISC-V/blob/main/docs/pt-br/guide/adicionar-placa.md) | Guia do repositório Insper-RISC-V para uma placa nova. |

## 2. Módulos de linha de comando e compilação

| Módulo | O que faz |
| :--- | :--- |
| [`cli`](modules/cli.md) | Lê os argumentos e chama cada comando. |
| [`process`](modules/process.md) | Inicia os subprocessos, sem shell e com tempo limite. |
| [`proc`](modules/proc.md) | Roda um programa mostrando e guardando a saída. |
| [`settings`](modules/settings.md) | Monta a configuração com os padrões dos módulos. |
| [`config_files`](modules/config_files.md) | Lê os arquivos de configuração e o `extends:`. |
| [`config_section`](modules/config_section.md) | Nomeia a chave ausente da configuração. |
| [`config_schema`](modules/config_schema.md) | Confere o tipo e o nome de cada chave do `config.yaml`. |
| [`config_views`](modules/config_views.md) | Lista as chaves que cada comando exige de uma seção da configuração. |
| [`mapping_access`](modules/mapping_access.md) | Lê uma chave de um mapa de YAML como uma tabela. |
| [`run_overrides`](modules/run_overrides.md) | Guarda as opções globais `--profile`, `--memory`, `--board`, `--board-id` e `--cable`. |
| [`log_setup`](modules/log_setup.md) | Escolhe o nível dos registros de diagnóstico por `-v` e `-q`. |
| [`catalog_location`](modules/catalog_location.md) | Acha o catálogo de placas. |
| [`repo_walk`](modules/repo_walk.md) | Percorre os arquivos que são do repositório. |
| [`rtl_names`](modules/rtl_names.md) | Lê os generics das entidades VHDL do projeto. |
| [`compiler`](modules/compiler.md) | Compila C e assembly para ELF e binário. |
| [`bin_to_image`](modules/bin_to_image.md) | Converte o binário em `.mif` e `.hex`. |
| [`c_to_asm`](modules/c_to_asm.md) | Converte C em assembly legível. |
| [`boot_memory`](modules/boot_memory.md) | Compila o bootloader compartilhado pelos testes. |
| [`boot_size`](modules/boot_size.md) | Mede o código de boot contra a `BOOT_MEMORY`. |
| [`multilib`](modules/multilib.md) | Confere a biblioteca do GCC escolhida para cada arquitetura. |
| [`libs_build`](modules/libs_build.md) | Gera sob demanda as bibliotecas C, C++ e Rust de um núcleo. |
| [`run_log`](modules/run_log.md) | Guarda o histórico da saída de cada execução. |

## 3. Módulos de simulação e certificação

| Módulo | O que faz |
| :--- | :--- |
| [`sim_runner`](modules/sim_runner.md) | Dirige a simulação cocotb com GHDL. |
| [`certify`](modules/certify.md) | Compila e roda a suíte ACT4. |
| [`golden_generator`](modules/golden_generator.md) | Gera o resultado esperado rodando no Spike. |
| [`spike_exec`](modules/spike_exec.md) | Prepara e dispara o Spike. |
| [`spike_run`](modules/spike_run.md) | Roda os testes no Spike e informa o veredito. |
| [`debug_session`](modules/debug_session.md) | Depura C, C++ e Rust com OpenOCD, GDB e *semihosting*. |
| [`jtag_bitbang`](modules/jtag_bitbang.md) | Liga o OpenOCD ao JTAG de uma simulação. |
| [`mem_validator`](modules/mem_validator.md) | Compara a cópia da memória de dados com o golden. |
| [`trace_compare`](modules/trace_compare.md) | Compara instrução a instrução o projeto e o Spike. |
| [`trace_common`](modules/trace_common.md) | Configura, coleta e decodifica o trace do processador. |
| [`ntrace`](modules/ntrace.md) | Decodifica a N-Trace 1.0. |
| [`etrace`](modules/etrace.md) | Decodifica a E-Trace 2.1 de instruções e de dados. |

## 4. Módulos de placa

| Módulo | O que faz |
| :--- | :--- |
| [`board`](modules/board.md) | Identifica, escolhe e trava a placa. |
| [`jtag`](modules/jtag.md) | Detecta o cabo e executa scripts `.tcl`. |
| [`quartus_root`](modules/quartus_root.md) | Localiza o Quartus instalado. |
| [`quartus_program`](modules/quartus_program.md) | Recompila o projeto inteiro e grava a FPGA. |
| [`orchestrator`](modules/orchestrator.md) | Roda a suíte completa no hardware. |
| [`htif`](modules/htif.md) | Lê o resultado do teste e reinicia o núcleo. |
| [`uart_console`](modules/uart_console.md) | Mostra a saída do programa pela UART JTAG. |
| [`display`](modules/display.md) | Controla o display de sete segmentos e o indicador de falha. |

## 5. Módulos de memória na placa

| Módulo | O que faz |
| :--- | :--- |
| [`mem_edit`](modules/mem_edit.md) | Lê e escreve memórias pelo editor de conteúdo da Intel. |
| [`rom_writer`](modules/rom_writer.md) | Grava a memória de instruções sem reprogramar. |
| [`instruction_images`](modules/instruction_images.md) | Reparte o programa entre várias memórias de instruções. |
| [`ram_zero`](modules/ram_zero.md) | Zera a memória de dados. |
| [`ram_dump`](modules/ram_dump.md) | Copia a memória de dados para um arquivo. |
| [`ram_target`](modules/ram_target.md) | Decide onde fica a memória de dados. |
| [`ram_load`](modules/ram_load.md) | Carrega arquivos na SDRAM e dispara o programa. |
| [`sdram_debug`](modules/sdram_debug.md) | Lê e escreve a SDRAM pela porta de depuração. |
| [`sdram_windows`](modules/sdram_windows.md) | Define as regiões das memórias dentro da SDRAM. |
| [`flash_image`](modules/flash_image.md) | Empacota e confere a imagem de um programa. |
| [`flash_load`](modules/flash_load.md) | Grava pela JTAG a memória de instruções que fica na SDRAM. |
| [`flash_loader`](modules/flash_loader.md) | Grava pela JTAG a memória de instruções de porta dupla. |
| [`nor_program`](modules/nor_program.md) | Grava a banca A da FLASH NOR. |

## 6. Módulos de plataforma e geradores

| Módulo | O que faz |
| :--- | :--- |
| [`board_schema`](modules/board_schema.md) | Lê e confere o catálogo de placas. |
| [`board_check`](modules/board_check.md) | Confere o que a plataforma pede contra o que a placa oferece. |
| [`board_inputs`](modules/board_inputs.md) | Lê os arquivos que os geradores consomem. |
| [`board_ports`](modules/board_ports.md) | Monta as portas e os pinos do topo. |
| [`board_video`](modules/board_video.md) | Resolve o modo de vídeo de uma placa. |
| [`board_clocks`](modules/board_clocks.md) | Decide as frequências e fases dos relógios. |
| [`board_generate`](modules/board_generate.md) | Gera o projeto do Quartus de uma plataforma. |
| [`board_equivalence`](modules/board_equivalence.md) | Compara o projeto gerado com o escrito à mão. |
| [`top_generator`](modules/top_generator.md) | Gera o topo da placa. |
| [`pll_generator`](modules/pll_generator.md) | Calcula e escreve o PLL. |
| [`sdc_generator`](modules/sdc_generator.md) | Gera as restrições de temporização. |
| [`pin_assignments`](modules/pin_assignments.md) | Escreve as atribuições de pinos. |
| [`chip_package`](modules/chip_package.md) | Gera o pacote VHDL com os tempos de um chip. |
| [`quartus_project`](modules/quartus_project.md) | Gera os arquivos `.qpf` e `.qsf`. |
| [`quartus_values`](modules/quartus_values.md) | Confere os valores entregues ao Quartus. |
| [`memory_map`](modules/memory_map.md) | Gera e confere o mapa de memória. |
| [`memory_choice`](modules/memory_choice.md) | Escolhe as memórias, as caches e as bancas da plataforma. |
| [`core_map`](modules/core_map.md) | Lê o núcleo, o `-march` e o `boot_config.h` da plataforma. |
| [`interrupt_map`](modules/interrupt_map.md) | Lê o PLIC, o CLINT e os temporizadores da plataforma. |
| [`sdram_clock`](modules/sdram_clock.md) | Calcula o relógio da SDRAM e o do núcleo. |
| [`runtime_map`](modules/runtime_map.md) | Gera o suporte a C++ e os arquivos do FreeRTOS. |
| [`config_package`](modules/config_package.md) | Gera o pacote VHDL `config_pkg`. |
| [`check_names`](modules/check_names.md) | Recusa os nomes antigos de chaves e de memórias. |
| [`asic`](modules/asic.md) | Gera o alvo ASIC e confere a netlist. |

## 7. Módulos de projeto

| Módulo | O que faz |
| :--- | :--- |
| [`new_project`](modules/new_project.md) | Cria um projeto para uma placa. |
| [`project`](modules/project.md) | Traz os comandos curtos de um projeto criado. |
| [`migrate`](modules/migrate.md) | Leva um projeto de uma placa para outra. |
| [`platform_sync`](modules/platform_sync.md) | Escreve o `config.yaml` de uma plataforma. |
| [`app_api`](modules/app_api.md) | Oferece a interface JSON do PlatformApp. |
| [`profiles`](modules/profiles.md) | Lista os perfis válidos de um núcleo. |
| [`extensions`](modules/extensions.md) | Guarda a tabela de extensões e confere o que sai dela. |

## 8. Módulos de análise e verificação

| Módulo | O que faz |
| :--- | :--- |
| [`guides`](modules/guides.md) | Confere o repositório contra os guias da organização. |
| [`markdown_style`](modules/markdown_style.md) | Confere os arquivos Markdown. |
| [`vhdl_style`](modules/vhdl_style.md) | Confere o estilo VHDL com o VSG. |
| [`vhdl_sort`](modules/vhdl_sort.md) | Ordena arquivos VHDL por dependência. |
| [`sources`](modules/sources.md) | Lista os fontes de um alvo. |
| [`ipxact`](modules/ipxact.md) | Gera e confere descrições IP-XACT. |
| [`tree_check`](modules/tree_check.md) | Confere as pastas e os arquivos de um repositório. |
| [`path_check`](modules/path_check.md) | Confere se os caminhos da configuração existem. |
| [`contained_path`](modules/contained_path.md) | Confere que um caminho fica dentro de uma pasta. |
| [`lock_file`](modules/lock_file.md) | Abre um arquivo de trava sem seguir links. |
| [`timing_paths`](modules/timing_paths.md) | Lista os piores caminhos de temporização. |
| [`quartus_reports`](modules/quartus_reports.md) | Lê os relatórios de recursos do Quartus. |
| [`fit_estimate`](modules/fit_estimate.md) | Estima se um perfil cabe em uma placa. |
| [`calibration`](modules/calibration.md) | Ajusta o estimador de recursos com medidas reais. |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../LICENSE).

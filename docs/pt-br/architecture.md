# Arquitetura

🌐 [Português](architecture.md) · [English](../en/architecture.md)

## 1. Entradas e saídas

O `riscv-tools` lê dois arquivos de um projeto e um catálogo de placas, e produz arquivos para as ferramentas externas.

| Entrada | O que descreve |
| :--- | :--- |
| `config.yaml` | Como compilar e rodar, ou seja, ferramentas, caminhos e opções, sobre os padrões de cada módulo ([configuração](configuration.md)). |
| `platform.yaml` | O hardware, ou seja, núcleo, memórias e periféricos. |
| Catálogo de placas | Pinos, relógios e chips de cada placa suportada. |

| Saída | Quem a consome |
| :--- | :--- |
| Imagens `.mif`, `.hex`, ELF e assembly | A simulação, o Spike e a FPGA. |
| Pacote VHDL, topo, PLL, restrições e projeto do Quartus | O Quartus e o GHDL. |
| Veredito de teste, trace e relatórios | Quem roda o comando. |

## 2. Fluxo de dados

```mermaid
flowchart LR
    P[platform.yaml] --> MM[mapa de memória]
    C[catálogo de placas] --> BS[esquema da placa]
    MM --> GEN[geradores de VHDL e de Quartus]
    BS --> GEN
    GEN --> Q[projeto do Quartus]
    MM --> CC[compilação de C e assembly]
    CFG[config.yaml] --> CC
    CC --> IMG[imagens de memória]
    IMG --> SIM[simulação e Spike]
    IMG --> HW[gravação e execução na placa]
    Q --> HW
    SIM --> V[veredito]
    HW --> V
```

O mapa de memória é o centro do fluxo. Ele vem do `platform.yaml`, e tanto os geradores de hardware quanto a compilação de software o leem, o que mantém o VHDL e o ligador de acordo sobre os endereços.

## 3. Camadas

| Camada | Responsabilidade | Módulos |
| :--- | :--- | :--- |
| Linha de comando | Lê os argumentos, junta os padrões dos módulos e chama o comando | [`cli`](modules/cli.md), [`settings`](modules/settings.md) |
| Projeto | Cria e opera a pasta de um projeto | [`new_project`](modules/new_project.md), [`project`](modules/project.md), [`migrate`](modules/migrate.md), [`app_api`](modules/app_api.md) |
| Geração | Transforma plataforma e placa em VHDL e arquivos do Quartus | [`board_generate`](modules/board_generate.md), [`top_generator`](modules/top_generator.md), [`pll_generator`](modules/pll_generator.md), [`sdc_generator`](modules/sdc_generator.md) |
| Compilação | Produz ELF, binário e imagens de memória | [`compiler`](modules/compiler.md), [`bin_to_image`](modules/bin_to_image.md), [`boot_memory`](modules/boot_memory.md) |
| Execução | Simula, roda no Spike e usa a placa | [`sim_runner`](modules/sim_runner.md), [`spike_run`](modules/spike_run.md), [`orchestrator`](modules/orchestrator.md), [`quartus_program`](modules/quartus_program.md) |
| Verificação | Confere o repositório e a configuração | [`guides`](modules/guides.md), [`tree_check`](modules/tree_check.md), [`path_check`](modules/path_check.md) |
| Base | Dados e serviços usados por todas as outras | [`memory_map`](modules/memory_map.md), [`board_schema`](modules/board_schema.md), [`config_files`](modules/config_files.md), [`process`](modules/process.md) |

A linha de comando importa as camadas de projeto, geração, compilação e execução, e todas elas importam a base. O `memory_map` é o módulo mais importado, porque todo gerador e todo compilador dependem do mapa.

## 4. Como um comando percorre as camadas

1. O `cli` lê os argumentos, carrega o `config.yaml` sobre os padrões dos módulos e escolhe o comando.
2. O comando lê o `platform.yaml` e monta o mapa de memória.
3. Os geradores ou o compilador recebem esse mapa e produzem arquivos.
4. Um módulo de execução inicia a ferramenta externa por um subprocesso sem shell e com lista de programas permitidos, como descreve [`process`](modules/process.md), e devolve o veredito.

Cada módulo tem um documento em `docs/pt-br/modules/`, listado no [índice da documentação](README.md).

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../LICENSE).

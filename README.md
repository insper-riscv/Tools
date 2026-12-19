# RISC-V Tools

🌐 [Português](README.md) · [English](README.en.md)

`riscv-tools` é a linha de comando que cria, compila, simula, executa e certifica projetos RISC-V bare-metal.

Em um projeto, o `config.yaml` descreve como compilar e rodar. O `platform.yaml` descreve o hardware, ou seja, núcleo, memórias e periféricos.

## 1. O que há nele

As tabelas trazem os comandos mais usados de cada tarefa. A [referência de comandos](docs/pt-br/commands.md) cobre todos.

### 1.1. Criar um projeto

| Comando | O que faz |
| :--- | :--- |
| `new-project` | Cria um projeto para uma placa do catálogo, para simulação ou para ASIC. |
| `project` | Compila, grava e confere o projeto criado, sem opções do Quartus. |
| `platform` | Lê, altera e confere o `platform.yaml`. |

### 1.2. Compilar

| Comando | O que faz |
| :--- | :--- |
| `compile` | Compila programas em C e assembly para imagens de memória ou assembly. |
| `generate-memory-map` | Gera os arquivos do mapa de memória a partir do `platform.yaml`. |
| `profiles` | Lista as combinações válidas de extensões do núcleo. |

### 1.3. Simular

| Comando | O que faz |
| :--- | :--- |
| `sim` | Roda os testes compilados na simulação cocotb com GHDL. |
| `spike-run` | Roda os testes no Spike, o simulador de instruções de referência do RISC-V. |
| `debug` | Depura o programa no Spike ou num JTAG com OpenOCD e GDB. |
| `trace-compare` | Aponta a primeira instrução em que o projeto diverge do Spike. |
| `trace` | Configura, coleta e decodifica o trace do processador. |

### 1.4. Usar a placa

| Comando | O que faz |
| :--- | :--- |
| `board` | Identifica, escolhe e trava a placa ligada pela porta JTAG. |
| `program` | Compila o projeto do Quartus e grava a FPGA. |
| `run` | Roda os testes no hardware e confere os resultados. |
| `console` | Mostra a saída do programa pela UART JTAG. |

### 1.5. Certificar

| Comando | O que faz |
| :--- | :--- |
| `certify` | Roda em simulação a ACT4, suíte de certificação da arquitetura RISC-V. |
| `certify-board` | Roda na placa os mesmos testes da ACT4. |

### 1.6. Verificar

| Comando | O que faz |
| :--- | :--- |
| `check-guides` | Confere o código contra os guias de contribuição da organização. |
| `check-tree` | Confere as pastas e os arquivos de um repositório. |
| `check-memory-map` | Confere se as cópias do mapa de memória concordam com o `platform.yaml`. |
| `check-fit` | Confere se o circuito compilado cabe na placa. |

## 2. Como usar

Instale o [uv](https://docs.astral.sh/uv/) e crie um projeto para a placa DE0-CV:

```bash
git clone https://github.com/insper-riscv/Tools.git
cd Tools
uv sync
uv run riscv-tools new-project --new demo --board de0-cv --dir ..
```

O projeto traz o script `rt`, que roda o `riscv-tools` em um contêiner Docker com o Quartus do seu computador:

```bash
cd ../demo
./rt project doctor   # confere arquivos, Quartus e cabo JTAG
./rt project build    # compila o projeto do Quartus, sem gravar
```

Para testar o próprio `riscv-tools`, na pasta `Tools`:

```bash
uv sync --group dev
uv run pytest
```

## 3. Por onde começar

| Quero ... | Leia |
| :--- | :--- |
| Saber o que cada comando faz | [Referência de comandos](docs/pt-br/commands.md) |
| Configurar um projeto | [Referência de configuração](docs/pt-br/configuration.md) |
| Escrever um teste em C | [Criando um teste em C](docs/pt-br/creating-a-c-test.md) |
| Desenvolver o `riscv-tools` | [Desenvolvimento](docs/pt-br/development.md) |
| Ver todos os documentos | [Índice da documentação](docs/pt-br/README.md) |

## 4. Licença

Distribuído sob a [Apache License, Version 2.0](LICENSE). Veja também os [autores](AUTHORS.md), o [guia de contribuição](CONTRIBUTING.md) e como [citar o software](CITATION.cff).

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](LICENSE).

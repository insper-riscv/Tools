# `new_project`

Cria um projeto para uma placa do catálogo sem copiar nenhuma plataforma. Dentro da imagem `dev_tools`, um único comando baixa a base comum `Platform` e os quatro módulos, escreve a plataforma a partir das escolhas e da placa, registra-a no projeto, gera os arquivos que dela decorrem e imprime um help curto com as dicas para mudar o projeto.

## 1. Uso

```bash
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/w/.home \
  -v "$PWD":/w -w /w ghcr.io/insper-riscv/dev_tools:latest \
  riscv-tools new-project --new "Meu Projeto" --board de0-cv \
  --peripherals clint,plic,leds
```

O projeto fica em `./meu-projeto`, dentro da pasta montada, com o espaço de trabalho em `./meu-projeto/hardware`. Não precisa de `--config`.

## 2. Opções

| Opção | Efeito |
| :--- | :--- |
| `--new` | Nome do projeto, obrigatório sem `--spec`: letras (maiúsculas e minúsculas, com acentos), dígitos, espaços, hifens e sublinhados; vazio, só espaços ou qualquer outro caractere é recusado, e o identificador derivado dele precisa começar por letra |
| `--spec` | Documento JSON com as escolhas (`-` lê a entrada padrão), no lugar das opções; a resposta também é JSON ([app_api.md](app_api.md)) |
| `--base` | Copia a base local de `base fetch` no lugar de baixar |
| `--board` | Placa do catálogo; uma placa desconhecida é recusada com a lista das conhecidas |
| `--target` | Alvo do projeto, `fpga` (padrão), `simulation` (seção 7) ou `asic` (seção 8) |
| `--software`, `--no-software` | Escreve ou não o que compila programas em C (padrão `--software`) |
| `--console` | Console dos programas, `jtag` ou `pins` (a UART em dois pinos, só nas placas que a declaram em `console.uart`); sem a opção vale o do alvo |
| `--profile` | Perfil do núcleo; sem a opção entram as `extensions` de `core` do alvo, hoje `M`, `Zicclsm`, `Zicntr`, `Zihpm`, `Zifencei`, `Zimop` e `Zicond`. Em qualquer perfil entram `Zifencei`, porque a memória de instruções fica no barramento, e as `hints` do alvo, hoje `Zihintntl` e `Zihintpause` |
| `--peripherals` | Periféricos, separados por vírgulas, entre os que a placa oferece (seção 5); a UART do console entra sempre. Os pinos da placa têm os nomes `leds`, `switches`, `keys` e `display`, iguais em todos os alvos |
| `--instr`, `--data` | Tamanho da região de instruções e da região de dados, como `64K` ou `1M`; sem a opção vale o padrão da placa (seção 4) |
| `--icache`, `--dcache` | Tamanho da cache em bits, ou `off`; sem a opção vale o `cache` do alvo, hoje 4096 em `fpga`. Os alvos `simulation` e `asic` não aceitam cache |
| `--dir` | Pasta onde o projeto é criado (padrão `.`) |
| `--source` | Endereço do repositório `Platform` a baixar |
| `--repo` | Usa um espaço de trabalho existente em vez de baixar um |
| `--no-generate` | Escreve a plataforma e não gera os arquivos que decorrem dela |
| `--lang` | Idioma do help impresso, `pt` ou `en` (padrão `pt`) |

## 3. O projeto gerado

| Caminho | Conteúdo |
| :--- | :--- |
| `project.yaml`, `rt`, `README.md` | O que o módulo `project` usa ([project.md](project.md)) |
| `hardware/.gitignore` | Ignora `build/` e `logs/` |
| `hardware/.gitmodules` | `Platform`, `Common-Components`, `Core`, `Memory` e `Peripherals` como submódulos |
| `hardware/paths.yaml` | Repositório `Project`, com os componentes `<nome>_map` e `<nome>_board` |
| `hardware/src/<família>/<nome>/platform.yaml` | A plataforma |
| `.../config.yaml`, `.../runtime/boot_memory.S` | Só com `--software` |
| `hardware/tests/c/ola/src.c` | Só com `--software`: um programa que imprime pelo `stdio` do projeto e termina com sucesso; nada é escrito se o espaço de trabalho já tem um programa `ola` |

O espaço de trabalho é um repositório git sem commits. O commit de cada módulo é o que a `Platform` registra para ele, e os endereços dos módulos, lidos da `Platform`, precisam ser `https`, sem espaços nem caracteres de controle. O endereço de `--source` precisa ser `https`, `ssh` ou uma pasta local, e o caminho de um submódulo que sai do clone interrompe o download.

O comando faz, nesta ordem:

1. Confere o nome e os tamanhos, antes de baixar qualquer coisa.
2. Baixa o espaço de trabalho, ou usa o de `--repo`.
3. Confere a placa, o perfil (entre os que `profiles/matrix.yaml` do Core expande, lido em `Core` ou `Platform/Core`; o `chips_dir` do config gerado segue o mesmo layout) e os periféricos.
4. Escreve a pasta da plataforma.
5. Gera em memória o topo da placa e, das entidades e pacotes que ele usa, deriva os `requires` do componente `<nome>_board`. Se a geração do topo falha, a pasta é apagada.
6. Gera o mapa de memória, confere o mapa e escreve o projeto do Quartus. Um projeto novo ainda não tem a imagem da BOOT_MEMORY, então o projeto do Quartus é gerado com `--no-boot-image`.

Os `requires` são calculados na criação. Um periférico externo acrescentado depois à mão precisa entrar também nesse componente.

## 4. Memórias, relógios e console

Nenhum padrão de projeto está no Tools: todos vêm da `Platform`.

| Dado | Arquivo |
| :--- | :--- |
| Tipo e tamanho das memórias de instruções e de dados | `boards/<placa>/defaults.yaml` |
| Núcleo, caches, relógios, endereços, console, interrupções, vídeo e periféricos | `targets/fpga.yaml` |

A memória de instruções é emulada, e a de dados é emulada ou a SDRAM. A memória de instruções pedida em `--instr` precisa ser múltiplo de dois setores de 4 KiB (as duas bancas) e a de dados, de `--data`, múltiplo de 4 KiB. O relógio `mem` do alvo só é escrito com a SDRAM.

O console escolhe a fonte do PLIC da UART (`UART_JTAG` ou `UART`) e o `stdio.c` que o `config.yaml` compila, junto do `_exit.c` comum.

## 5. Periféricos oferecidos

`peripherals` do alvo dá, para cada nome, o bloco, a base e o que a placa precisa ter.

| Campo do alvo | A placa oferece quando |
| :--- | :--- |
| nenhum | Sempre |
| `io` | Tem o papel de entrada e saída |
| `bus` e `copy` | Tem essa cópia do papel em `buses` |
| `output` | Tem saída de vídeo desse tipo |

Os campos que seguem os pinos (o chip do ADC, os três fios do acelerômetro, o modo RGMII, o controle de fluxo da UART serial e o dispositivo PS/2) são preenchidos pelo Tools. Com o `clint`, um núcleo com CSRs ganha `Interrupts` e `AccessFaults` (e `Sscofpmf` com `Zihpm`) e a seção `interrupts`. Dois periféricos que dividem pinos na placa são recusados pela geração do projeto.

## 6. O que a `Platform` precisa ter

| Caminho | Uso |
| :--- | :--- |
| `boards/` | Catálogo de placas, famílias, calibração, modos de vídeo e o `defaults.yaml` de cada placa |
| `targets/fpga.yaml` | Os padrões comuns e os periféricos |
| `paths.yaml` | `repository: Platform` e o componente `soc`, com o que ele requer |
| `config/data-sdram.yaml`, `config/onchip.yaml` | Base do `config.yaml` de um projeto com programas, conforme a memória de dados |
| `runtime/_exit.c`, `runtime/jtag/stdio.c`, `runtime/pins/stdio.c` | O suporte de execução, com um `stdio.c` por console |
| `src/boot/boot_core.S` | O carregador que o `boot_memory.S` inclui |
| `.gitmodules` e submódulos | Os quatro módulos, cujos commits o projeto adota, sem os submódulos aninhados deles |

A base de configuração traz a toolchain, `isa`, `paths` (`sources` só com o `_exit.c`, `build_dir`, `c_dir` e `asm_dir`), `emulator` e as chaves de `quartus` que não dependem da plataforma. O `config.yaml` do projeto a estende e escreve o resto.

## 7. Projeto simulado

`--target simulation` cria um projeto sem placa, simulado com GHDL e cocotb e conferido no Spike.

| Parte | Projeto simulado |
| :--- | :--- |
| Pasta | `src/simulation/<nome>` |
| Memórias | No núcleo, sem cache, com os tamanhos de `targets/simulation.yaml` |
| Periféricos | Só os que o topo de simulação modela, cada um ligado por um generic em `sim.parameters` |
| Console | `jtag` |
| Pacote do mapa | `modular_map_pkg`, o nome que o topo usa |
| `paths.yaml` | Só o componente do mapa |
| `config.yaml` | Estende `config/simulation.yaml`, com `sim.targets` apontando o mapa e o `modular_sim_top` |

Um programa em `tests/c/<nome>/src.c` roda com `compile --emit hex` seguido de `sim`, e com `compile --emit mif` seguido de `spike-run`. A `Platform` precisa ter `targets/simulation.yaml`, `config/simulation.yaml`, o componente `modular_sim_top` e a pasta `testbench/`.

## 8. Projeto ASIC

`--target asic` cria um projeto sem placa para o alvo de [asic.md](asic.md).

| Parte | Projeto ASIC |
| :--- | :--- |
| Pasta | `src/asic/<nome>` |
| Padrões | `targets/asic-generic.yaml` da `Platform` |
| Memórias | No núcleo, sem cache; a BOOT_MEMORY e a memória de instruções em memória de instruções de máscara, a memória de dados em SRAM |
| Console | `pins` |
| Periféricos | Só os de dentro do SoC; a seção `asic` da plataforma guarda a quantidade de pinos de chaves, botões e dígitos |
| Relógios | `clocks.core` e `clocks.fetch`, de mesma frequência e fases diferentes, entram por pinos |
| `paths.yaml` | O componente do mapa e o `<nome>_asic`, com o topo |
| `config.yaml` | Estende `config/asic.yaml`, com `sim.variant` `asic` e os modelos das macros em `sim.targets` |

Um programa em `tests/c/<nome>/src.c` roda no topo com `compile --emit mif` seguido de `sim`. A UART transmite a 115200 baud com o núcleo a 50 MHz, porque o divisor é fixo em hardware.

## 9. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_new_project_board.py` | Dados da `Platform` e os periféricos que cada placa oferece |
| `tests/test_new_project.py` | Escolhas, nomes, arquivos escritos, registro no `paths.yaml`, `requires`, download do espaço de trabalho e o comando |
| `tests/test_starter_program.py` | Quando o programa inicial é escrito e que ele nunca sobrescreve um existente |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

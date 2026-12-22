# Configuração

🌐 [Português](configuration.md) · [English](../en/configuration.md)

Os comandos que compilam, simulam ou usam a placa recebem `--config <path>`, o `config.yaml` **do próprio projeto consumidor**; os que só leem arquivos (como `check-tree`, `sources` e `generate-memory-map`) não o pedem. Este pacote nunca traz os valores de um projeto específico, só padrões.

## 1. Como é montada

Cada módulo traz um pequeno conjunto de padrões embutidos. O `riscv-tools` mescla todos eles e depois aplica o `config.yaml` do seu projeto por cima: o seu config.yaml sempre vence. Uma chave sem um padrão razoável entre projetos (um endereço de memória, um caminho dentro do seu repositório) é `None` nos padrões embutidos, o que significa que o seu `config.yaml` **precisa** defini-la: toda chave assim está marcada como "**obrigatória**" abaixo.

Um arquivo de configuração pode partir de outro com `extends: <caminho>` (relativo ao arquivo que o declara). O arquivo é mesclado por cima da sua base com as mesmas regras: uma seção presente nos dois é mesclada chave a chave, e qualquer outro valor (inclusive uma lista) substitui o da base. Uma variante lista só o que muda, por exemplo um perfil de simulação que altera o `sim:` e mantém o resto. Uma cadeia que volta a si mesma é um erro.

A chave de topo `memory_map: <caminho do platform.yaml>`, relativa ao arquivo que a declara, preenche a partir da plataforma os endereços e tamanhos de `memory`, `isa.base`, parâmetros de `sim` e, quando o arquivo não os escreve, `toolchain.specs` e `paths.boot_memory_linker_script` (ver [memory_map](modules/memory_map.md), seção 3).

## 2. Referência

O seu `config.yaml` é um YAML aninhado com estas seções de nível superior. Qualquer chave omitida volta ao padrão embutido mostrado.

### 2.1. `toolchain:`

| Chave | Padrão | Usada por |
| :--- | :--- | :--- |
| `gcc` | `riscv32-unknown-elf-gcc` | `compiler`, `c_to_asm`, `boot_memory` |
| `objcopy` | `riscv32-unknown-elf-objcopy` | `compiler`, `boot_memory`, `certify`, `golden_generator` |
| `nm` | `riscv32-unknown-elf-nm` | `golden_generator` (`generate-golden`) |
| `cxx` | `false` | `compiler`: liga o C++ (ver [compiler.md](modules/compiler.md#3-c)) |
| `gxx` | o `gcc` com `g++` | `compiler`: o driver de C++ |
| `cxx_options` | `[]` | `compiler`: flags só para fontes C++ |
| `cflags` | `[]` | `compiler`: flags e `-D` das fontes C e assembly de todo teste (o teste e `paths.sources`), como `["-DCONFIG_X=1"]`. O teste em C++ usa `cxx_options`; a memória de boot, o `c-to-asm` e o programador de NOR não recebem as flags |
| `libc` | `none` | `compiler`: a biblioteca C com que os testes linkam. `none` passa `-nostdlib`, então o projeto fornece o que precisar (como `malloc`) por `paths.syscalls`. `picolibc` passa `--specs=picolibc.specs` (e `-Wl,--no-gc-sections`, veja [compiler.md](modules/compiler.md#2-biblioteca-c)) para um GCC configurado com picolibc, como o que o `manual/GCC_SETUP.md` do Infra compila |
| `specs` | não definida | `compiler`: caminho (relativo à raiz do projeto) de um arquivo de especificação do GCC que descreve a sua plataforma. Ele inclui o `picolibc.specs` e acrescenta o mapa de memória (`--defsym=__flash=...`, `__ram=...`) e o `crt0` a usar, então os testes linkam com o `crt0` e o `picolibc.ld` da própria toolchain e não precisam de `crt0.S` nem de linker script seu. Os testes são então compilados como programas hospedados (o `main` pode retornar), e `libc` é ignorada. Veja [compiler.md](modules/compiler.md#5-arquivo-de-especificação-da-plataforma) |
| `libs_cache` | `build/libs` | `compiler`: pasta (relativa à raiz do projeto) do cache de `build-libs`, usado sem configuração quando a máquina tem o `libs-build` e os fontes dele; `false` desliga (veja [libs_build.md](modules/libs_build.md)) |
| `threads` | automático | `compiler`: o modelo de threads da `libstdc++`, `single` ou `posix`; sem ele, `posix` num teste C++ de FreeRTOS com o `pthread.h` do porte (veja [libs_build.md](modules/libs_build.md)) |
| `libs_build` | `libs-build` | `compiler`: o gerador de bibliotecas da imagem |

### 2.2. `isa:`

| Chave | Padrão | Usada por |
| :--- | :--- | :--- |
| `base` | `i` | `compiler`, `c_to_asm`: a letra da ISA base, sempre implícita mesmo quando um teste não tem o cabeçalho `RV32_EXT` |
| `canonical_order` | `MAFDQLCBJTPVNH` | `compiler`, `c_to_asm`: a ordem das letras em que as extensões de `RV32_EXT` de um teste são ordenadas (veja [creating-a-c-test.md](creating-a-c-test.md#2-comentários-de-cabeçalho)) |

### 2.3. `paths:` (sem padrão genérico; caminhos dentro do SEU repositório)

São **obrigatórias** `include_dir`, `build_dir`, `c_dir` e `asm_dir`; `crt0` e `linker_script` só sem `toolchain.specs`; as demais são opcionais.

| Chave | Significado |
| :--- | :--- |
| `include_dir` | Passado como `-I` ao gcc: onde fica o seu `rv32_test.h` |
| `include_dirs` | Lista opcional de pastas (relativas à raiz do projeto), cada uma um `-I` depois do `include_dir`, para os cabeçalhos de uma biblioteca que o projeto compila. Vale para o teste e para `paths.sources`, em C e em C++ |
| `crt0` | Caminho do `crt0.S` do seu projeto, compilado e linkado em todo teste. Deixe sem definir com `toolchain.specs`, que seleciona o `crt0` da toolchain |
| `linker_script` | Caminho do linker script do seu projeto. Deixe sem definir com `toolchain.specs`: o driver do GCC então acrescenta o `picolibc.ld` da toolchain |
| `sources` | Lista de arquivos-fonte (relativos à raiz do projeto) compilados em todo teste: as partes do runtime que são da plataforma, como o `_exit` em que o `crt0` da toolchain termina. Vazia por padrão |
| `build_dir` | Onde os artefatos compilados (`.elf`/`.bin`/`.mif`/`.hex`/`manifest.json`) são escritos |
| `c_dir` | Diretório com uma pasta `<name>/src.c` por teste em C (veja [creating-a-c-test.md](creating-a-c-test.md)) |
| `asm_dir` | Diretório com uma pasta `<name>/src.S` por teste em assembly (veja [creating-an-asm-test.md](creating-an-asm-test.md)) |
| `boot_memory`, `boot_memory_linker_script` | Fonte e linker script da memória de boot de um projeto que a separa da memória de instruções (ver [boot_memory](modules/boot_memory.md)) |
| `syscalls` | Arquivo C compilado em todo teste com as chamadas que o `libc: none` não traz |
| `golden_linker_script` | Linker script que liga o teste junto de `boot_memory` num ELF só para o Spike, quando `emulator.sources` não é usado |
| `nor_programmer` | Fonte do programador da FLASH NOR (ver [nor_program](modules/nor_program.md)) |

Não há divisão `tests_real_dir`/`tests_sim_dir`/`golden_dir`. Todo teste em `c_dir`/`asm_dir` é compilado tanto para `compile --emit mif` (real) quanto para `--emit hex` (sim), qualquer que seja o tipo, e os `results` de um teste `RV32_TEST_KIND: memory` são comparados com o golden.json da mesma forma nos dois (veja [creating-a-c-test.md](creating-a-c-test.md#4-testes-unit-versus-memory), em que `memory` é `unit`, expandido, com PASS no `tohost` primeiro, depois a comparação com o golden). O mapa `{endereço de byte: valor de byte}` esperado de um teste `memory` fica em `<name>/golden.json`, ao lado do `src.c`/`src.S`, e não num diretório de goldens separado.

### 2.4. `quartus:`

| Chave | Padrão | Usada por |
| :--- | :--- | :--- |
| `jtag_device` | opcional | `jtag`: a string de IDCODE JTAG da própria FPGA. O nome do cabo (`USB-Blaster [...]`) é detectado em tempo real, já que muda entre reboots. Sem ela, a placa é selecionada pelo módulo [`board`](modules/board.md) |
| `board` | opcional | `jtag`: identificador da placa ou `auto`; vale quando `jtag_device` não está definido |
| `boards` | opcional | `jtag`: lista de placas que `auto` pode tomar |
| `sdram_debug_instance` | `0` | `jtag`: índice da instância do Virtual JTAG da porta de depuração da SDRAM; uma plataforma que também tem o carregador da memória de instruções dá outro índice à porta |
| `sdram_debug_protocol` | `capabilities` | `jtag`: protocolo da porta de depuração da SDRAM; `memory-v0.6` para o mestre sem `INFO` (ver [`sdram_debug`](modules/sdram_debug.md)) |
| `project_dir` | **obrigatória** | `quartus_program`: caminho do diretório do projeto Quartus |
| `project_name` | **obrigatória** | `quartus_program`: passado a `quartus_sh --flow compile` |
| `sof_file` | **obrigatória** | `quartus_program`: caminho (relativo a `project_dir`) do `.sof` compilado, passado ao `quartus_pgm` |
| `instr_mif_target` | **obrigatória** | `quartus_program`: caminho (relativo a `project_dir`) de onde a megafunção da memória de instruções lê o `init_file` na compilação |
| `boot_memory_mif_target` | opcional | `program`: caminho (relativo a `project_dir`) do `init_file` do BOOT_MEMORY; com `paths.boot_memory`, o `program` compila a memória de boot e a embute |
| `generate` | opcional | `program` e `run`: `platform`, `out` e, se preciso, `boards_dir`, `chips_dir` e `accept_inferred_pins`; com ela o `program` roda o `board generate` da plataforma antes de compilar, e `project_dir` aponta o projeto gerado em `out` |
| `stale_cache_dirs` | `[db, incremental_db, output_files, simulation]` | `quartus_program`: diretórios (relativos a `project_dir`) apagados antes de toda compilação, já que o `init_file` da memória de instruções não é um fonte rastreado do projeto |
| `instr_mem_instances` | `[0]` | `rom_writer`: índice(s) da instância do In-System Memory Content Editor da memória de instruções (uma lista; um projeto com mais de uma cópia física da memória de instruções, por exemplo uma por porta de leitura quando uma memória dual-port verdadeira não está disponível, lista todas, mantidas em sincronia a cada escrita) |
| `instr_write_method` | `mem_edit` | `rom_writer`: `mem_edit` grava cada instância pelo In-System Memory Content Editor e exige o pulso do `fromhost` depois; `jtag_loader` grava a única cópia da memória de instruções pelo [carregador JTAG](modules/flash_loader.md) com o núcleo parado e o reinicia sozinho; `nor_program` grava o chip NOR ([nor_program](modules/nor_program.md)); `sdram_debug` grava a janela da memória de instruções na SDRAM pelo [`flash_load`](modules/flash_load.md) e reinicia o núcleo sozinho |
| `data_mem_instance` | `1` | `ram_zero`, `ram_dump`, `htif`: o mesmo, para a memória de dados |
| `instr_mem_names` | ausente | `rom_writer`: nomes (`INSTANCE_NAME` do IP, por exemplo `[INST, INST_MEM]`) das instâncias da memória de instruções; o host consulta a placa e converte cada nome no índice atual. Vale mais que `instr_mem_instances` quando as duas aparecem |
| `data_mem_name` | ausente | `ram_zero`, `ram_dump`, `htif`: o mesmo, para a memória de dados (por exemplo `DATA`); vale mais que `data_mem_instance` |
| `data_backend` | `ismce` | `ram_zero`, `ram_dump`, `htif`: `ismce` (instância de memória da FPGA) ou `sdram_debug` (porta de depuração da SDRAM, ver [ram_target](modules/ram_target.md)) |
| `display_digits` | `6` | `display`: dígitos de sete segmentos da placa |
| `poll_interval_seconds` | `0.5` | `htif` / `orchestrator`: de quanto em quanto tempo consultar o `tohost` enquanto espera um teste |
| `program_wait_seconds` | `15` | `orchestrator`: quanto esperar após uma reconfiguração completa (só no caminho de fallback) antes de ler o `tohost` |
| `default_timeout_seconds` | `15` | `compiler` / `orchestrator`: timeout por teste sem o cabeçalho `RV32_TIMEOUT_S`; o `compile` o grava no manifest |

### 2.5. `memory:` (sem padrão genérico; dependem das suas memórias de instruções e de dados)

| Chave | Significado |
| :--- | :--- |
| `data_base` | Endereço de byte base da memória de dados. Obrigatória, como `data_words`, `instr_base`, `instr_words` e `tohost_addr` |
| `tohost_addr` | Endereço de byte do `tohost` do HTIF (8 bytes) |
| `fromhost_addr` | Endereço de byte do `fromhost` (8 bytes), em que o host escreve para reiniciar o núcleo. Sem a chave, fica 8 bytes acima do `tohost` |
| `data_words` | Profundidade da memória de dados em palavras: usada para zerar a memória inteira e validar o `.mif` de um programa |
| `instr_base` | Endereço de byte em que a imagem do programa é linkada (0 para uma memória de instruções que começa no endereço 0). O `.mif`/`.hex` de um teste linkado acima de 0 recebe `instr_base / 4` palavras zero à esquerda, porque a memória é endereçada de forma crua, sem subtrair uma base |
| `instr_origin` | Endereço de byte que a primeira palavra do armazenamento da memória de instruções tem (padrão 0); o `memory_map` o escreve quando a memória de instruções não começa logo depois da BOOT_MEMORY. Com ele o preenchimento à esquerda do `.mif`/`.hex` passa a ser `(instr_base - instr_origin) / 4` palavras e as regiões de memória do Spike começam nele: uma memória de instruções atrás das caches começa na própria base e não tem preenchimento |
| `instr_words` | Profundidade da memória de instruções em palavras: usada para validar/formatar o `.mif` de um programa |
| `sdram_windows` | Opcional. Mapa `INSTR` e `DATA`, cada um com `base`, `size` e `offset` (a janela de cada região no chip de SDRAM, ver [`sdram_windows`](modules/sdram_windows.md)); vale quando os comandos não recebem `--platform`. Com `memory_map`, sai da plataforma quando uma região não começa no byte 0 do chip. Sem ele a memória de dados é uma janela no byte 0 do chip |
| `boot_memory_words` | Profundidade do BOOT_MEMORY em palavras, para o `.mif` dele (`program` e `sim` com `image: mif`) |
| `launch_addr` | Palavra de partida que o `load-data` escreve por último (ver [ram_load](modules/ram_load.md)) |

### 2.6. `instr_banks:` e `flash_image:` (opcionais; plataforma com bancas na memória de instruções)

`instr_banks.banks` vem do `platform.yaml` (`instr_banks.banks`, ver [`memory_map`](modules/memory_map.md)) e lista, de cada banca, `name`, `base` e `size` em bytes. Ninguém o escreve à mão. `flash_image` escolhe em qual banca os programas do projeto rodam, e o `compile` empacota cada binário na imagem dessa banca antes de convertê-lo em `.mif` ou `.hex`.

| Chave | Significado |
| :--- | :--- |
| `flash_image.bank` | Nome da banca (de `instr_banks.banks`) para a qual os programas são ligados, com o `rv-fpga-bank-<nome>.specs` em `toolchain.specs` |
| `flash_image.version` | Versão escrita no cabeçalho da imagem (padrão 1) |

Com `flash_image` a imagem começa na base da banca: o cabeçalho de 256 bytes e depois o programa, que o linker põe em `base + 256`. É o que a memória de boot de uma plataforma com bancas exige para executar o programa (ver [`flash_image`](modules/flash_image.md)). Sem `flash_image` o `compile` entrega o binário como o linker o gerou.

### 2.7. `emulator:`

| Chave | Padrão | Usada por |
| :--- | :--- | :--- |
| `spike_bin` | `spike` | `golden_generator`: nome/caminho do binário `spike`. Ele precisa manter o módulo de debug longe do endereço 0 (veja [generating-a-golden.md](generating-a-golden.md#1-requisitos)) |
| `timeout_s` | `60` | `golden_generator`: segundos até um teste escrever `tohost`, antes de a geração falhar; no `spike-run`, o limite de um teste sem o cabeçalho `RV32_TIMEOUT_S` |
| `tohost_symbol` | `tohost` | `golden_generator`: o símbolo HTIF que o Spike observa até uma escrita diferente de zero. Convenção padrão; raramente precisa ser alterado |
| `entry_symbol` | `_start` | `golden_generator`, `spike_run`: o símbolo cujo endereço é onde o Spike começa a executar. O rótulo de entrada usual do `crt0`; só mude se o seu código de boot o nomear de outro jeito |
| `sources` | `[]` | `golden_generator`, `spike_run`, arquivos-fonte (relativos à raiz do projeto) linkados no ELF que o Spike executa e não na imagem do próprio teste. Para uma imagem que termina em código que, no hardware, fica em outro lugar (uma rotina da memória de boot num endereço fixo) precisa de um substituto dela, mais os símbolos `tohost` e `fromhost` de que o Spike precisa. Vazia, o Spike executa a imagem do próprio teste |
| `gcc_flags` | `[]` | `golden_generator`, `spike_run`: argumentos extras do gcc para esse ELF, por exemplo um `-D` que faz o arquivo de especificação omitir o endereço fixo do hardware |

### 2.8. `sim:`

| Chave | Padrão | Usada por |
| :--- | :--- | :--- |
| `toplevel` | **obrigatória** | `sim_runner`: nome da entidade VHDL de topo que o GHDL elabora e à qual o cocotb se conecta |
| `vhdl_sources` | **obrigatória** sem `targets` | `sim_runner`: lista de caminhos de fontes VHDL (relativos à raiz do seu projeto), em ordem de dependência |
| `targets`, `variant` | `[]`, `""` | `sim_runner`: componentes dos manifestos `provides` cujos arquivos são as fontes, no lugar de `vhdl_sources`, e a variante deles (ver [sources](modules/sources.md)) |
| `config_pkg` | `""` | `sim_runner`: texto do `config_pkg` do perfil, escrito pelo `platform sync`, que substitui o `config_pkg.vhd` das fontes |
| `test_module` | **obrigatória** | `sim_runner`: o módulo de teste cocotb do seu projeto (por exemplo `sim.test_c_program`), que conhece a hierarquia real de sinais do DUT e consulta o `tohost`, a mesma convenção que o `htif` usa no hardware real, só que lendo direto os sinais simulados em vez de JTAG |
| `ghdl_std` | `08` | `sim_runner`, valor do `--std=` do GHDL. VHDL-2008 (IEEE Std 1076-2008) por padrão, acompanhando o teto do próprio Quartus, pois o Quartus (mesmo o mais recente, 25.1std) só aceita `VHDL93`/`VHDL_2008` em `VHDL_INPUT_VERSION`, e `VHDL_2019` é rejeitado de cara, então isso mantém simulação e síntese no mesmo dialeto |
| `parameters` | `{}` | `sim_runner`, generics VHDL a definir no `toplevel` na etapa de execução do GHDL, por exemplo `{"INSTR_FILE": "{hex_path}"}` para um projeto cujo modelo de memória de instruções só de simulação carrega a imagem do programa por um generic VHDL, em vez de ler a variável de ambiente `INSTR_HEX` do próprio `sim_runner`. `"{hex_path}"` é substituído pelo caminho do `.hex` compilado de cada teste; qualquer outro valor é repassado como está (por exemplo um generic de profundidade de memória fixa). Vazio por padrão, pois a maioria dos toplevels não precisa sobrescrever generics |
| `hex_format` | `words` | `compile --emit hex`, `sim`, `certify`: layout do `.hex` que uma simulação carrega. `words` é uma palavra de 32 bits por linha, com palavras zero à esquerda para um programa linkado acima do endereço 0. `verilog` é o que o `objcopy -O verilog` escreve (veja [compiler.md](modules/compiler.md#6-formato-do-arquivo-hex)), então o modelo de memória que o carrega precisa tratar linhas `@<endereço de palavra>` e quatro palavras por linha |
| `image` | `hex` | `sim`: qual imagem a simulação carrega. `hex` lê `<build_dir>/sim/manifest.json` (de `compile --emit hex`). `mif` lê `<build_dir>/real/manifest.json` (de `compile --emit mif`), as mesmas imagens que o hardware carrega, e também gera o `.mif` da memória de boot |
| `ghdl_flags` | `[]` | `sim_runner`: argumentos extras do GHDL nas etapas de análise, elaboração e execução, por exemplo `["-fsynopsys", "-fexplicit"]` para uma biblioteca de simulação de fornecedor |
| `libraries` | `{}` | `sim_runner`: bibliotecas VHDL analisadas uma vez por execução do `sim`, antes de `vhdl_sources`, como `{biblioteca: [arquivos]}`, por exemplo a `altera_mf` do Quartus para um toplevel que instancia a IP de memória dele. Os caminhos são relativos à raiz do projeto, e `$VAR` ou `${VAR}` é substituído a partir do ambiente (variável não definida é um erro) |
| `run_files` | `{}` | `sim_runner`: arquivos copiados para o diretório de execução de cada teste antes de ele rodar, como `{nome do arquivo: origem}`, para um projeto que abre um arquivo por um nome fixo, por exemplo o `init_file` de um `altsyncram`. A origem aceita os mesmos modelos que `parameters` |
| `env` | `{}` | `sim_runner`: variáveis de ambiente extras para o módulo de teste cocotb, como `{nome: modelo}`, com os mesmos modelos que `parameters` |
| `python_path` | `[]` | `sim_runner`: diretórios (relativos à raiz do seu projeto) colocados no caminho de módulos da simulação, para que o `test_module` possa ficar fora do seu projeto, por exemplo no repositório da plataforma que um `extends:` da configuração usa |

Um parâmetro desligado (`false`) que o `toplevel` não declara não vai ao GHDL; os demais sempre vão.

Os modelos de `parameters`, `run_files` e `env` são `{hex_path}` e `{mif_path}` (a imagem do teste, a que o `image` seleciona; a outra fica vazia), e `{boot_memory_hex_path}` e `{boot_memory_mif_path}` (as da memória de boot, iguais para todos os testes).

### 2.9. `act:` (só necessária para `riscv-tools certify` e `certify-board`)

| Chave | Padrão | Usada por |
| :--- | :--- | :--- |
| `vendor_dir` | `vendor/riscv-arch-test` | `certify`: caminho do framework ACT4 vendorizado |
| `target_config` | **obrigatória** | `certify`: o arquivo de configuração de alvo ACT4 do próprio projeto |
| `extensions` | `I,M` | `certify`: lista de extensões, separadas por vírgula, repassada ao `make ... EXTENSIONS=` do próprio ACT4 |
| `jobs` | `0` | `certify`: paralelismo do `make` do ACT4 (`0` deixa o ACT4 detectar) |
| `sim_parameters` | `{}` | `certify`: mesclado por cima de `sim.parameters`, para dimensionar as memórias para as imagens maiores do ACT4 (por exemplo `instr_addr_width`/`data_addr_width`) |
| `board_display` | `false` | `certify-board`: mostra `AC` e o número do ELF no display de sete segmentos enquanto os ELFs rodam, e mantém o primeiro LED vermelho aceso depois de uma falha |
| `data_base`, `boot_memory_bytes`, `sdram_base`, `flash_*`, `sdram_region_bytes`, `board_timeout_s`, `data_*` | conforme a plataforma | `certify` e `certify-board`, descritas em [certify.md](modules/certify.md#3-configuração) |

### 2.10. `orchestrator:` (opcional)

| Chave | Padrão | Usada por |
| :--- | :--- | :--- |
| `interactive` | `[]` | `run`: nomes de testes do manifest que esperam um host falar com eles. Numa suíte eles só estourariam o timeout, então o `run` os pula, a menos que o `--only` os nomeie |
| `board_display` | `false` | `run`: mostra o número do teste em execução (decimal, seis dígitos) no display de sete segmentos e mantém o primeiro LED vermelho aceso depois que qualquer teste falha |

### 2.11. `run_log:`

Onde `run`, `sim`, `spike-run`, `certify` e `certify-board` guardam o histórico de logs, ignorado pelo git.

| Chave | Padrão | Usada por |
| :--- | :--- | :--- |
| `logs_dir` | `logs` | Caminho (relativo à raiz do projeto) com um subdiretório por subcomando (`real`, `sim`, `spike`, `certification`, `certification-board`), cada um com o `latest.log` e as execuções anteriores arquivadas pelo horário de início. Adicione `logs/` ao `.gitignore` |

## 3. Exemplo

Um `config.yaml` mínimo que cobre todas as chaves obrigatórias:

```yaml
toolchain:
  gcc: riscv32-unknown-elf-gcc
  objcopy: riscv32-unknown-elf-objcopy

paths:
  include_dir: tools/riscv_build/include
  crt0: tools/riscv_build/crt0.S
  linker_script: tools/riscv_build/link.ld
  build_dir: build
  c_dir: c
  asm_dir: asm

memory:
  data_base: 0x00000000
  data_words: 4096
  instr_base: 0x00000000
  instr_words: 8192
  tohost_addr: 0x00003FE8
  fromhost_addr: 0x00003FF0

quartus:
  jtag_device: "@1: 5CE(BA4|FA4) (0x02B050DD)"
  project_dir: ../Platform/build/de0-cv-de0-cv
  project_name: de0_cv_de0_cv
  sof_file: output_files/de0_cv_de0_cv.sof
  instr_mif_target: init.mif
```

Todo o resto (`isa.*`, `quartus.instr_mem_names`/`data_mem_name`/`instr_mem_instances`/`data_mem_instance`/`poll_interval_seconds`/`program_wait_seconds`/`default_timeout_seconds`, `emulator.*`) é opcional: sobrescreva só o que não combina com o seu setup.

A `sim:` nem aparece neste exemplo mínimo: os caminhos de hardware real e de geração de goldens nunca a tocam, então ela só é necessária quando você passa a usar o `sim_runner`/`riscv-tools sim`, e nesse momento `toplevel`/`vhdl_sources`/`test_module` passam a ser obrigatórias (veja a Referência de configuração acima).

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../LICENSE).

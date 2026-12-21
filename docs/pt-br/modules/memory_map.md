# `memory_map`

Confere que todas as cópias escritas à mão do mapa de memória de uma plataforma concordam. O mapa (bases e tamanhos das regiões, as palavras que a memória de boot reserva no topo da memória de dados, os pontos de entrada do boot, as janelas dos periféricos) é necessário em muitos arquivos: flags do linker, memória de boot, runtime C, VHDL, IPs do Quartus, o `config.yaml` do projeto. Cada cópia só é notada quando diverge na placa. Um arquivo YAML, a plataforma, é a fonte da verdade; este módulo lê cada cópia e reporta toda divergência.

## 1. Configuração

Sem seção no `config.yaml`: o arquivo da plataforma se descreve sozinho e é passado com `--platform`.

```yaml
memory:                       # o mapa em si: três blocos de nomes fixos
  boot:
    base: 0x0
    size: 2K
  instructions:
    - type: onchip
      base: 0x800
      size: 30K
  data:
    - type: onchip
      base: 0x8000
      size: 160K
reserved:                     # palavras no topo dos dados
  stdout:
    base: 0x2FBE0
    size: 1K+8
  tohost:
    base: 0x2FFF0
    size: 16
boot:
  entry: 0x800
  wait_restart: 0x100
peripherals:                  # um bloco por nome, na ordem dos índices
  GPIO:
    base: 0xA0000000
    size: 64
checks:                       # onde mora cada cópia
  - name: config ram base
    file: tools/riscv_build/config.yaml      # relativo a --root
    yaml: memory.data_base                     # caminho com pontos, ou:
    expect: DATA.base
  - name: specs ram size
    file: rv-fpga.specs
    pattern: '--defsym=__ram_size=(\S+)'      # um grupo de captura
    expect: DATA.size - (DATA.end - stdout.base)
```

- **Símbolos** em `expect`: `<REGIÃO>.base|size|end|words`, `<reservado>.base|size|end`, `boot.entry|wait_restart`, `<PERIFÉRICO>.base|size|window|index`.
- **Números** aceitam hexadecimal, decimal, VHDL (`16#800#`), sufixos (`30K`, `0x800u`) e `+ - * /` (divisão exata), além de `log2()` (exato) e `clog2()` (arredonda para cima, para larguras de endereço).
- Um check cujo padrão não casa nada **falha** ("a cópia mudou de lugar"); `optional: true` pula um arquivo ausente, e o comando nomeia cada verificação pulada numa linha `SKIPPED`. Com `--require-optional-checks` o arquivo ausente falha, para o CI do repositório que guarda os arquivos. Um padrão com vários casamentos precisa concordar em todos.
- Antes de ler as cópias, o próprio mapa é validado: nenhum endereço é negativo, todo tamanho de região e de palavra reservada é positivo, regiões e palavras reservadas não se sobrepõem, as reservadas ficam dentro de uma região de dados, `boot.entry` está numa região executável, `boot.wait_restart` está na primeira região, a janela de cada periférico está alinhada, cabe no espaço e não se sobrepõe a outra janela nem a uma região, e a BOOT_MEMORY, a memória de instruções e a memória de dados estão em ordem (ver a seção 9).

## 2. Gerar os arquivos do mapa

O mesmo YAML pode dizer, na seção `generate`, quais arquivos saem dele, de modo que nenhuma cópia do mapa precise ser escrita à mão.

| Chave | Arquivo gerado | Conteúdo |
| :--- | :--- | :--- |
| `specs` | Arquivo de specs do GCC | As flags do linker: `__flash`, `__flash_size`, `__ram`, `__ram_size` e `rv32_wait_restart`. A memória de dados do linker termina onde começa a palavra reservada `data_limit`; com `cxx: true`, o arquivo também liga os objetos de C++ (ver "C++ na plataforma" abaixo) |
| `boot_ld` | Linker script da memória de boot | A memória `boot_memory` na primeira região e o `RESET_RESERVED` de `boot.wait_restart` |
| `runtime` | Cabeçalho do runtime (`.h`, também incluído por `.S`) | `RV_DATA_END` (fim da região `data`), `RV32_TOHOST_ADDR`, `RV32_FROMHOST_ADDR` e `RV32_STDOUT_BASE`, das faixas `reserved` que o mapa tem, `RV32_BOOT_ENTRY` (para onde a memória de boot salta) e `RV32_<NOME>_BASE` de cada periférico; o runtime em C e em assembly (`_exit.c`, `stdio.c`, `boot_memory.S`, `spike_exit.S`) usa esses nomes no lugar de endereços escritos à mão |
| `syscalls` | Arquivo C com as chamadas de sistema da `libstdc++` | `getentropy`, `read`, `open` e `close`, cada uma devolvendo -1 com `errno = ENOSYS`. Só vale com `cxx: true` em algum arquivo de specs, e não colide com o `_exit.c` nem com o `stdio.c` |
| `freertos` | Script de ligação, código de partida e chamadas `__atomic_*` de um programa FreeRTOS | Seção 2.2 |
| `config_pkg` | Pacote VHDL de constantes da plataforma | O `config_pkg` da seção 10, ao lado do pacote do mapa |
| `boot_config_h` | Cabeçalho (`.h`, também incluído por `.S`) | Um `RV_ISA_<EXTENSÃO>` por extensão e extra do bloco `core` (0 ou 1), `RV_RVE` e `RV32_TEST_WAIT` (seção 4.2) |
| `platform_h` | Cabeçalho dos programas de teste (`rv32_platform.h`) | Seção 9.5 |
| `bank_specs` e `banks_h` | Um specs por banca da memória de instruções e o cabeçalho das bancas | Seção 3 |
| `vhdl` | Pacote VHDL | As constantes `BOOT_MEMORY_BITS`, `BOOT_MEMORY_SIZE_BYTES`, `INSTR_BASE_KIB`, `INSTR_END_KIB`, `INSTR_STORAGE_BYTES`, `DATA_BASE_KIB`, `DATA_END_KIB`, `DATA_STORAGE_BYTES` e `DATA_LAST_PAGE`, as flags `MEM_INSTR_ON_BUS` e `MEM_DATA_ON_BUS` (de `generate.vhdl` ou da seção `memory`), as constantes das caches da seção `memory`, `PERIPH_COUNT`, `STRICT_PERIPH`, as tabelas `PERIPH_BASES` e `PERIPH_MASKS` e, de cada periférico, `<NOME>_BASE` e `<NOME>_INDEX` |

```yaml
generate:
  specs: {path: runtime/rv-fpga.specs, instr: INSTR, data: DATA, data_limit: stdout}
  boot_ld: {path: runtime/boot_memory.ld}
  runtime: {path: runtime/memory_map.h, data: DATA}
  vhdl:
    path: rtl/map_pkg.vhd
    package: map_pkg
    instr: INSTR
    data: DATA
```

`DATA_STORAGE_BYTES` é a menor potência de dois que cobre o tamanho da memória de dados. `INSTR_STORAGE_BYTES` é a menor potência de dois que cobre da origem do armazenamento ao fim da memória de instruções. A origem depende da base e do tamanho $T$ da memória de instruções, com $P$ a menor potência de dois maior ou igual a $T$:

| Base | Origem |
| :--- | :--- |
| menor que $P$ | 0 |
| maior ou igual a $P$ | o múltiplo de $P$ logo abaixo da base |

Com uma origem diferente de zero, o config ganha `memory.instr_origin` e o generic `INSTR_STORAGE_ORIGIN_KIB` do topo de simulação, e as imagens contam dela. Já `DATA_LAST_PAGE` são os bits 31:12 da última página de 4 KiB da memória de dados.

A seção `specs` e cada entrada de `bank_specs` aceitam duas chaves opcionais.

| Chave | Efeito |
| :--- | :--- |
| `march` | Verdadeira, acrescenta ao arquivo o `-march` e o `-mabi` do núcleo (seção 4.1). Ausente, o arquivo é o mesmo de sempre |
| `default_march` | O `-march` que o GCC da imagem assume sem a opção, `rv32i` quando omitida |

Sem `boot.wait_restart` a memória de boot é a de uma aplicação (seção 4.2). O arquivo de specs deixa de levar o `--defsym=rv32_wait_restart`, e o linker script da memória de boot não fixa nenhum símbolo, com `.text.reset` primeiro e o resto logo depois.

Os limites do pacote VHDL são os genéricos do `core`, em KiB, então um endereço que não é múltiplo de 1 KiB é um erro. O mapa é validado antes de gerar, e um mapa inconsistente não gera nada.

```bash
uv run riscv-tools --root <projeto> generate-memory-map --platform src/platform/platform.yaml
uv run riscv-tools --root <projeto> generate-memory-map --platform src/platform/platform.yaml --check
```

Com `--check` nada é escrito, e o comando sai com status 1 se um arquivo faltar ou estiver diferente do que o mapa geraria. Não precisa de `--config`.

### 2.1. C++ na plataforma

Um programa C++ precisa de duas coisas a mais do que um C no `rv-fpga.specs`.

1. `cxx: true` na seção `specs` (ou numa entrada de `bank_specs`) gera o arquivo com `*startfile: crt0-hosted%O%s crtbegin%O%s` e `*endfile: crtend%O%s`. O `picolibc.specs` deixa os dois objetos de fora, então nada registraria os quadros de desenrolamento e um `throw` falharia. Como o `*startfile` é redefinido, a opção `--crt0=` do `picolibc.specs` deixa de valer, e por isso o arquivo já escolhe o `crt0-hosted`. O arquivo também faz do `picolibcpp.ld` o linker script padrão, por um `*self_spec` que só age quando o comando não traz `-T`. Sem `cxx`, o arquivo é o de C, byte a byte.
2. `syscalls: {path: ...}` escreve o arquivo C com `getentropy`, `read`, `open` e `close`, que a `libstdc++` pede e a picolibc não dá. O arquivo entra em `paths.sources` do projeto, ao lado do `_exit.c` e do `stdio.c`.

```yaml
generate:
  specs: {path: runtime/rv-fpga.specs, instr: INSTR, data: DATA, data_limit: stdout, cxx: true}
  syscalls: {path: runtime/syscalls.c}
```

O `toolchain.cxx` do projeto liga o lado do compilador (veja [`compiler`](compiler.md)). A `libatomic` está fora do escopo: um `std::atomic` de 8 bytes, e qualquer um numa variante sem a extensão A, fica sem definição.

### 2.2. FreeRTOS na plataforma

A chave `generate.freertos` (`memory_map/freertos.py`) escreve, a partir do mapa, os três arquivos de que um programa FreeRTOS precisa, de modo que nenhum tamanho seja digitado à mão.

```yaml
generate:
  freertos:
    ld: runtime/freertos.ld
    crt0: runtime/freertos_crt0.S
    atomics: runtime/freertos_atomics.c
    instr: INSTR
    data: DATA
    data_limit: stdout
    stack_size: 8K
    heap_size: 64K
    tls: true
```

| Chave | Significado |
| :--- | :--- |
| `ld` | Caminho do script de ligação. A memória de instruções guarda `.text`, `.rodata` e a imagem de carga de `.data`; a memória de dados guarda `.data`, `.tdata`, `.tbss`, `.bss`, o heap e, no topo, a pilha. Define os símbolos da picolibc, `__stack_top` e `__stack_bottom`, inclusive os `__bothinit_array_*` que rodam os construtores, e mantém `.eh_frame` e `.gcc_except_table`, de que as exceções de C++ precisam. |
| `crt0` | Caminho do código de partida, que prepara `sp`, `gp`, `tp`, `.data` e `.bss`, guarda o hart em `__boot_hart` e não instala `mtvec`, porque o porte do FreeRTOS o faz quando o escalonador começa. |
| `atomics` | Caminho do arquivo C com as chamadas `__atomic_*` de um núcleo sem a extensão A; cada uma desliga as interrupções em volta do acesso. Os tipos são os das declarações embutidas do GCC, então o arquivo compila com `-Werror`. |
| `instr`, `data` | As regiões do programa, como em `generate.specs`. Os dois são necessários quando `ld` é dado. |
| `data_limit` | A faixa reservada onde a memória de dados termina, como em `generate.specs`. |
| `stack_size`, `heap_size` | Tamanhos, como número ou expressão do tipo `8K`. Sem `stack_size`, a pilha é um dezesseis avos da memória de dados; sem `heap_size`, o heap é o que há entre o fim do `.bss` e a pilha. Um tamanho precisa ser positivo e a pilha não pode ser a memória de dados inteira. |
| `tls` | `false` deixa o ponteiro de thread como está. |

Cada caminho é opcional e só os arquivos nomeados são escritos. Uma chave fora desta tabela é recusada, e uma plataforma sem a seção não escreve nada. O `--check` compara os arquivos como os demais.

A fronteira com a memória de boot é que a `BOOT_MEMORY` (`boot_core.S`) salta para o programa com o hart em `a0` e não define `sp`, `gp`, `tp`, `.data` nem `.bss`; o `crt0` gerado aqui define todos. O `_exit` do projeto, que escreve em `tohost`, é o mesmo em que o `exit` termina.


### 2.3. Nomes das memórias nos arquivos gerados

As constantes e as macros que o Tools escreve usam `INSTR` para a memória de instruções e `DATA` para a de dados, como `INSTR_BASE_KIB` e `DATA_BASE_KIB`.

No topo gerado, as portas e os generics das memórias levam o nome que a entidade instanciada declara, como `o_imem_*`, `o_dmemd_*`, `i_dmemd_*`, `o_dmemi_*` e `i_dmemi_*` nas portas.

## 3. As bancas da memória de instruções

A seção `instr_banks` do `platform.yaml` divide a memória de instruções em bancas, cada uma com uma imagem no formato do [`flash_image`](flash_image.md), para a atualização de programa em campo. A seção é opcional: sem `instr_banks.banks`, o programa é ligado na memória de instruções inteira e o boot salta para `boot.entry`. O `platform apply` liga e desliga as bancas ([`app_api`](app_api.md)).

```yaml
instr_banks:
  region: INSTR
  banks:
    - {name: A, base: 0x1000,  size: 124K}
    - {name: B, base: 0x20000, size: 128K}
generate:
  bank_specs:
    - {path: runtime/bank-b.specs, instr: BANK_B_PAYLOAD, data: DATA, data_limit: stdout}
  banks_h: {path: runtime/instr_banks.h}
```

Cada banca começa por uma página de cabeçalho de 256 bytes, então o programa dela é ligado a partir de `base + 256`. O mapa ganha, para a banca `A`, os símbolos `BANK_A.base|size|end|words` e `BANK_A_PAYLOAD.base|size|end|words` (a parte depois do cabeçalho), que servem de `expect` nos checks e de `instr` nas seções de specs.

| Chave | Arquivo gerado | Conteúdo |
| :--- | :--- | :--- |
| `bank_specs` | Lista de arquivos de specs do GCC, um por entrada | Como `specs`, com `__flash` e `__flash_size` da região escolhida em `instr`, que costuma ser `BANK_<nome>_PAYLOAD` |
| `banks_h` | Cabeçalho (`.h`, também incluído por `.S`) | `RV32_IMAGE_MAGIC`, `RV32_IMAGE_HEADER_SIZE` e, de cada banca, `RV32_BANK_<NOME>_BASE`, `_SIZE` e `_ENTRY` (onde o programa começa) |

O mapa recusa bancas que não estejam alinhadas ao setor da memória de instruções ([app_api.md](app_api.md), seção 3.2), que não deixem espaço para um programa depois do cabeçalho, que saiam da região em `instr_banks.region`, que se sobreponham ou que repitam o nome.

## 4. O núcleo da plataforma

O `platform.yaml` não tem nome de perfil. Ele descreve o núcleo no bloco `core`, e o Tools infere dele o perfil da especificação do Core, que a plataforma localiza em `profiles:`, um caminho relativo ao `platform.yaml` (o `profiles/matrix.yaml` do Core).

```yaml
core:
  xlen: 32          # 32 ou 64 (RV32 ou RV64)
  base: I           # I ou E (32 ou 16 registradores)
  extensions:       # ou `extensions: []`
    - M
    - Zicsr
    - Zicclsm
    - Zicntr
    - Zihpm
    - Zifencei
    - Zimop
    - Zicond
    - Zihintntl
    - Zihintpause
    - Interrupts
    - Sscofpmf
    - AccessFaults
profiles: ../../../Core/profiles/matrix.yaml
```

As chaves são `xlen`, `base` e `extensions`, em minúsculas, e os nomes das extensões não diferenciam maiúsculas. O módulo `riscv_tools.memory_map.core_profile` faz a inferência.

| Regra | Efeito |
| :--- | :--- |
| Extensões da matriz (`M`, `Zmmul`, `Zicsr`, `Zicntr`, `Zihpm`, `Zifencei`, `Zicclsm`, `Zimop`, `Zicond`, `B`, `Zba`, `Zbb`, `Zbs`, `Zbc`, `Zbkb`, `Zbkc`, `Zbkx`, `Zca`, `Zcb`, `Zcmp`, `Zcmt`, `Zcmop`, `Zce`, `Zilsd`, `Zclsd`) | Escolhem o perfil `rv<xlen><base>` com as extensões na ordem canônica do nome, como `rv32im_zicclsm_zicntr_zihpm_zifencei` |
| Extensões que a matriz não lista (`Ztso`, `Zihintntl`, `Zihintpause`, `Interrupts`, `Sscofpmf`, `AccessFaults`, `U`, `Sdext`, `Sdtrig`, `Smrnmi`, `Smepmp`, `C`; também `Zimop` e `Zicond` se a matriz não as lista) | São os extras, ligados por cima do perfil |
| Normalização | `M` implica `Zmmul`; `Zicntr` e `Zihpm` implicam `Zicsr`; `B` implica `Zba`, `Zbb` e `Zbs`; `Zbc` implica `Zbkc`; `C`, `Zcb`, `Zcmp` e `Zcmop` implicam `Zca`; `Zcmt` implica `Zca` e `Zicsr`; `Zce` implica `Zca`, `Zcb`, `Zcmp`, `Zcmt` e `Zicsr`; `Zclsd` implica `Zilsd` e `Zca`. Listar `Zicsr` junto de `Zicntr` ou `Zihpm` é aceito, e o nome inferido não o cita |
| Erro | Extensão desconhecida ou repetida; a extensão `Q`, que o GCC 16.1.0 não suporta; combinação que a matriz recusa (`M` com `Zmmul`); `xlen: 64` sem base `rv64` na matriz; `isa` no lugar de `base` ("a chave se chama base"); `type` no lugar de `xlen`; chave desconhecida ou ausente |
| Migração | `profile:` e `extras:` são recusados, com a mensagem do bloco que os substitui: `profile: rv32em_zicntr` vira `xlen` 32, `base` E e `extensions` M, Zicntr |

Do perfil saem:

| Saída | Conteúdo |
| :--- | :--- |
| Pacote VHDL | `RVE` (verdadeiro no RV32E) e um `ISA_<EXTENSÃO>` booleano por extensão do núcleo (uma constante por linha da [tabela de extensões](extensions.md), como `ISA_M`, `ISA_ZICSR`, `ISA_ZBA`, `PRIV_M_INTERRUPTS` e `PRIV_ACCESS_FAULTS`) |
| `config.yaml` | `isa.base`, que escolhe o `-march` e o `-mabi` dos programas e da memória de boot (`rv32e` com `ilp32e`, os demais com `ilp32`), e o `sim.config_pkg`, o texto do `config_pkg` do perfil que o runner compila no lugar do `config_pkg.vhd` das fontes (a base e as extensões do núcleo são constantes desse pacote, não generics do topo) |

`--profile NOME`, opção global do `riscv-tools`, troca só a parte do perfil da matriz, sem editar a plataforma, para rodar a mesma plataforma sobre vários perfis numa matriz de testes. As extensões que a matriz não lista continuam ligadas. Vale para o `generate-memory-map` (escreve o pacote daquele perfil), para o `platform sync` e para todo comando que lê a configuração. Um nome que a especificação não lista é rejeitado antes de qualquer coisa rodar.

A `Sscofpmf` exige `Zihpm` e `Interrupts`, e a `Sdext`, o modo de depuração do núcleo, exige `Zicsr`; a geração falha sem eles. Toda chave que nem o perfil nem os extras ligam sai `false` no pacote. Uma plataforma sem `profiles:` guarda só o nome do perfil, na ordem da matriz do Core. O `config_pkg` dela liga, mesmo assim, cada extensão que o `core` lista.

```bash
uv run riscv-tools --root <projeto> --profile rv32em_zicsr generate-memory-map --platform src/platform/platform.yaml
```

### 4.1. O `-march`, o `-mabi` e o multilib

O bloco `core` também diz como um programa é compilado para o núcleo. O módulo `riscv_tools.memory_map.march` escreve o `-march` nesta ordem.

1. `rv32i` ou `rv32e` (`rv64i` ou `rv64e` com `xlen: 64`), com um `m` quando o núcleo tem `M` e um `b` quando tem `B` (`Zba`, `Zbb` e `Zbs`).
2. As extensões da matriz, cada uma como `_<nome>`, na ordem da matriz do Core (`Zicclsm`, `Zicsr`, `Zicntr`, `Zihpm`, `Zifencei`, `Zimop`, `Zicond`, `Zmmul`, depois as de manipulação de bits e as comprimidas, com `Zilsd` e `Zclsd` entre `Zcmop` e `Zce`). Uma extensão que outra liga fica fora, e `Zce` toma o lugar de `Zca`, `Zcb`, `Zcmp` e `Zcmt`. `Zicntr`, `Zihpm` e `Zcmt` escrevem também `_zicsr`, que o GCC pede explícito.
3. `Ztso`, `Zihintntl` e `Zihintpause`, que o GCC aceita no `-march`.

A extensão `C` é outro nome do `Zca`, com o mesmo `-march` e o mesmo multilib, e o `Zclsd` usa a variante comprimida.

`Interrupts`, `Sscofpmf` e `AccessFaults` não são ISA e ficam fora do `-march`. O `-mabi` é `ilp32` na base I e `ilp32e` na base E (`lp64` e `lp64e` com `xlen: 64`). Só a base, a multiplicação, as instruções comprimidas e a letra `B` (`Zba`, `Zbb` e `Zbs` juntas) escolhem a biblioteca do picolibc. Sem extensão comprimida e sem `B` há seis multilibs, os da tabela. Com qualquer uma de `Zca`, `Zcb`, `Zcmp`, `Zcmt`, `Zcmop` ou `Zce`, a variante ganha o `c` e o sufixo `_zca` (`rv32ic_zca`, `rv32ic_zmmul_zca`, `rv32imc_zmmul_zca` e as mesmas na base E e em 64 bits). Com `B`, o sufixo `_zba_zbb_zbs` vai no fim (`rv32im_zmmul_zba_zbb_zbs`, `rv32imc_zmmul_zca_zba_zbb_zbs`), então vinte e quatro multilibs cobrem a matriz de uma largura. Um núcleo com só uma ou duas das três extensões de bits usa a biblioteca sem elas, como o compilador escolhe. A imagem não traz biblioteca compilada com `Zcb`, `Zcmp` ou `Zcmt`.

| Base | Sem multiplicação | `Zmmul` | `M` |
| :--- | :--- | :--- | :--- |
| I | `.` | `rv32i_zmmul/ilp32` | `rv32im_zmmul/ilp32` |
| E | `rv32e/ilp32e` | `rv32e_zmmul/ilp32e` | `rv32em_zmmul/ilp32e` |
| I, 64 bits | `rv64i/lp64` | `rv64i_zmmul/lp64` | `rv64im_zmmul/lp64` |
| E, 64 bits | `rv64e/lp64e` | `rv64e_zmmul/lp64e` | `rv64em_zmmul/lp64e` |

No GCC da imagem o padrão é `rv32i`, a variante `rv32i/ilp32` é a raiz de `lib/` e o `-print-multi-directory` a escreve como `.`; a multiplicação `M` usa a variante `rv32im_zmmul`. Com `march: true` na seção `specs` (seção 2), o arquivo de specs ganha a regra abaixo, para o programa compilado sem `-march` pegar o par do núcleo.

```text
*self_spec:
%{march=rv32i:%<march=* %<mabi=* -march=rv32im_zicsr_zicntr -mabi=ilp32}
```

O GCC põe o `-march` padrão na linha de comando antes de ler qualquer spec, e por isso um spec não distingue a opção ausente do padrão. A regra troca o par somente quando o `-march` é o `default_march`, e mantém qualquer outro. Um `-march=rv32i` dado à mão também é o padrão, então recebe o par do núcleo.

### 4.2. O `boot_config.h`

A memória de boot é montada com um fragmento por extensão, e um `.S` escolhe os fragmentos pelo pré-processador. O cabeçalho sai do bloco `core`, então nenhuma chave é escrita duas vezes.

```yaml
generate:
  boot_config_h:
    path: runtime/boot_config.h
```

Uma extensão vale 1 quando está na lista ou quando outra da lista a liga, em qualquer número de passos (`Zce` liga `Zca`, `Zcb`, `Zcmp` e `Zcmt`, e `B` liga `Zba`, `Zbb` e `Zbs`).

| Macro | Vale 1 quando |
| :--- | :--- |
| `RV_ISA_M` | `M` está na lista |
| `RV_ISA_ZMMUL` | `Zmmul` está na lista, ou `M` |
| `RV_ISA_ZICSR` | `Zicsr`, `Zicntr` ou `Zihpm` está na lista |
| `RV_ISA_ZICNTR`, `RV_ISA_ZIHPM`, `RV_ISA_ZIFENCEI`, `RV_ISA_ZICCLSM`, `RV_ISA_ZIMOP`, `RV_ISA_ZICOND` | A extensão está na lista |
| `RV_ISA_ZIHINTNTL`, `RV_ISA_ZIHINTPAUSE`, `RV_PRIV_M_INTERRUPTS`, `RV_ISA_SSCOFPMF`, `RV_PRIV_ACCESS_FAULTS`, `RV_ISA_SDEXT` | O extra está na lista |
| As demais `RV_ISA_<EXTENSÃO>` | A extensão está na lista ou outra da lista a liga |
| `RV_RVE` | A base é E |
| `RV32_TEST_WAIT` | A seção `boot` tem `wait_restart` |

O `RV32_TEST_WAIT` separa os dois builds da memória de boot. Com `boot.wait_restart` ele vale 1, e a memória de boot é a dos testes, que guarda o ponto de espera para onde um teste terminado salta, fixo nesse endereço. Sem a chave ele vale 0, a memória de boot é a de uma aplicação e o ponto de espera não é montado.

### 4.3. Núcleos e memórias de boot que são recusados

Cada regra é um problema da plataforma, achado antes de gerar qualquer arquivo e pelo `check-memory-map`, com o que fazer na mensagem.

| Regra | Condição de rejeição |
| :--- | :--- |
| V-B1 | O tamanho da BOOT_MEMORY (`memory.boot.size`) não é potência de dois |
| V-B2 | `boot.wait_restart` fica a menos de 20 bytes do fim da BOOT_MEMORY, o que o laço de espera ocupa |
| V-I2 | A plataforma tem cache de instruções, memória de instruções no barramento ou uma memória de dados que a busca alcança (`fetch`), e `core.extensions` não tem `Zifencei` |

A extensão `Q` é recusada já na leitura do bloco `core`, porque o GCC 16.1.0 não a suporta. A imagem tem os multilibs de 32 e de 64 bits, então nenhuma largura é recusada pelo toolchain.

`Interrupts`, `AccessFaults`, `U`, `Sdext`, `Sdtrig` e `Smrnmi` exigem `Zicsr`, `Zicntr` ou `Zihpm` em `core.extensions`, e sem um deles a plataforma é recusada antes de qualquer arquivo. O Tools não liga o `Zicsr` por causa delas. Uma variante de `--set` que deixa uma delas sem `ISA_ZICSR` também é recusada. O `--profile` troca a base sem trocar os extras da plataforma, e essa combinação segue o perfil pedido. Nela a exceção da tabela da seção 10.1 vale.

A V-I2 existe porque o `fence.i` é a instrução que faz a busca enxergar o que a BOOT gravou, e ele só tem efeito quando a busca pode guardar uma cópia do código ou ler uma memória que a escrita não alcança de imediato.

| A plataforma tem | `Zifencei` |
| :--- | :--- |
| Cache de instruções (`memory.instructions[].cache`) | Exigida |
| Memória de instruções no barramento (`memory.instructions[].on_bus: true`) | Exigida |
| Memória de dados com `fetch: true` | Exigida |
| Só cache de dados | Não exigida, porque a cache de dados nunca guarda código que a busca lê e o `fence.i` só descarregaria dados |
| Nenhuma das anteriores | Não exigida, porque o `fence.i` não tem efeito |

Uma plataforma que lista `Zifencei` sem precisar dela continua válida. A V-I2 vale para a plataforma e não para as variantes do `config_pkg` (seção 10.4), que uma prova formal pode deixar sem `Zifencei`.

O tamanho da BOOT montada contra o da BOOT_MEMORY é conferido antes do hardware pelo `check-boot-size` (seção 12), e o linker script gerado repete a conferência com o `ASSERT(. <= ORIGIN + LENGTH)` quando alguém liga a BOOT.

O bloco `core` aceita ainda a chave opcional `riscv_profile`, com o nome de um perfil RISC-V da tabela de extensões ([extensions](extensions.md)), `RVI20U32`, `MC100-32` ou `MC200-32` (todos RV32 com a base I). O Tools recusa a plataforma, ou a variante de `--set`, que não liga tudo o que o perfil obriga, com o nome do que falta, e escreve no `config_pkg` a constante `ISA_PROFILE` com os `assert` correspondentes. Sem a chave o pacote não muda.

| Perfil | Extensões exigidas | `PRIV_PMP_ENTRIES` |
| :--- | :--- | :--- |
| `RVI20U32` | nenhuma além da base I, como no perfil ratificado | qualquer |
| `MC100-32` | `M`, `Zca`, `Zicsr`, `Zicntr`, `Zihpm`, `Zifencei`, `Zicclsm`, `Ztso`, `Interrupts` e `AccessFaults` | 16 ou 64 |
| `MC200-32` | as do `MC100-32`, `Zba`, `Zbb`, `Zbs`, `Zcb`, `Zcmp`, `Zcmt` e `U` | 16 ou 64 |

O bloco `core` aceita também a chave opcional `parameters`, que escolhe como uma extensão é feita. Cada nome é o de uma constante de parâmetro da tabela de extensões, e um `--set` do mesmo nome vale sobre a plataforma. O Tools recusa um nome desconhecido, um valor fora da faixa e uma combinação que o `check_config` recusaria.

```yaml
core:
  xlen: 32
  base: I
  extensions: [M]
  parameters: {MUL_IMPL: ASIC_TREE, MUL_RADIX: 4, MUL_STAGES: 3, DIV_RADIX: 4}
```

| Parâmetro | Valores | Padrão |
| :--- | :--- | :--- |
| `MUL_IMPL` | `FPGA_DSP`, `ASIC_ITER`, `ASIC_TREE`, `ASIC_SYNTH` | `FPGA_DSP` |
| `MUL_RADIX` | 2, 4 (4 só com `ASIC_ITER` ou `ASIC_TREE`) | 2 |
| `MUL_STAGES` | 1 a 4 (outro que 2 só com `ASIC_TREE` ou `ASIC_SYNTH`) | 2 |
| `DIV_IMPL` | `ITER` | `ITER` |
| `DIV_RADIX` | 2, 4 | 2 |
| `PRIV_PMP_ENTRIES` | 0, 16, 64 | 0 |
| `DBG_MODULE` | `true`, `false` | `false` |
| `DBG_JTAG` | `NONE`, `PINS`, `VIRTUAL` | `NONE` |
| `DBG_TRIGGERS` | 0 a 8 | 0 |

Os `DBG_TRACE*` descrevem o trace para os decodificadores, e a leitura da plataforma já confere tipo, faixa e dependências deles. A geração do `config_pkg` recusa um parâmetro `planned` fora do padrão.

## 5. As interrupções da plataforma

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

### 5.1. PLIC e fontes de interrupção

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

### 5.2. Temporizadores de uso geral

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

O `kind` é um entre `timer`, `gpio`, `seg_display` e os externos da seção 9.6 (a lista fica num só lugar, `memory_map/kinds.py`). O temporizador precisa de `size`, que um bloco `gpio` ou `seg_display` não pode ter (a janela vem dos grupos). Um `kind` desconhecido (V-P7), uma janela menor que 32 bytes (V-P8), um nome que não é identificador VHDL ou que repete em maiúsculas (V-P9) e uma fonte presa numa linha fixa (V-P10) são erros antes de gerar. O alinhamento e a sobreposição das janelas seguem as regras dos outros periféricos (V-P2, V-P4 e V-P5).

## 6. Os relógios da plataforma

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

## 7. As memórias e as caches da plataforma

A seção `memory` do `platform.yaml` descreve as três memórias do núcleo em blocos de nomes fixos e escolhe, por plataforma, quatro coisas independentes, e das 16 combinações 9 são válidas. O `boot` é um bloco único (`base` 0, `size` e `storage`, que é opcional). `instructions` e `data` são listas de segmentos. `instructions` aceita várias memórias (seção 7.6) e `data` também (seção 7.8). O `boot` e as `instructions` são executáveis e os `data` não, e os nomes das regiões no pacote são fixos (`BOOT_MEMORY`, `INSTR` e `DATA`). O módulo `riscv_tools.memory_map.layout` lê o bloco.

As regiões `INSTR` e `DATA` são o envelope de cada lista, a faixa de endereços que os segmentos dela ocupam. Com um segmento, o envelope repete o `base`, o `size` e o `offset` como foram escritos. Com vários segmentos o envelope vai da menor `base` ao maior fim, sem `offset`, e os buracos entre as memórias ficam dentro dele (seções 7.6 e 7.8). O `riscv_tools.memory_map.segments` o calcula e recusa dois segmentos que se sobrepõem. A plataforma lida guarda as duas listas na chave `_segments`.

```yaml
memory:
  boot:
    base: 0x00000000
    size: 4K
    storage: lut         # opcional: block (padrão) ou lut
  instructions:
    - type: emulated
      base: 0x00001000
      size: 252K
      on_bus: true
      latency:
        first: 24
        next: 4
      sector_bytes: 4096
      cache:
        size_bits: 32768
  data:
    - type: sdram
      base: 0x40000000
      size: 64M
      on_bus: true
      cache:
        size_bits: 32768
```

| Campo do segmento | Tipo | Significado |
| :--- | :--- | :--- |
| `type` | `flash`, `sdram`, `sram`, `onchip` ou `emulated` | O que a memória é: um chip NOR, a SDRAM ou a SRAM da placa, blocos de memória do FPGA, ou blocos do FPGA com a latência de um chip (`emulated`). `instructions` aceita os cinco tipos e `data` aceita todos menos `flash`, que a CPU não escreve por um acesso comum |
| `base`, `size` | endereço e tamanho | Onde o segmento fica. O `size` é obrigatório e a `base` é opcional em todo segmento. A primeira de `instructions` começa onde o `boot` termina, e uma `base` que deixe um buraco ali é recusada; com os bancos A e B vale também o setor de 4 KiB seguinte, que é a base calculada. A primeira de `data`, omitida, começa em `0x40000000` ou, se as instruções passam dele, no próximo MiB depois delas. As demais, omitidas, começam onde a anterior da lista termina; escrita, a `base` põe a memória onde se quiser (seções 7.6 e 7.8) |
| `on_bus` | booleano | `false` é a memória lida direto da porta da CPU, sem passar pelo barramento, e `true` é a memória que a CPU lê pelo barramento (`MEM_INSTR_ON_BUS` e `MEM_DATA_ON_BUS`). `onchip` é `on_bus: false`, e `emulated`, `sdram`, `sram` e `flash` exigem `on_bus: true`. Vale nos dois segmentos ou em nenhum, e sem ele a escolha vem do `--memory` |
| `offset` | bytes, múltiplo de 4096 | Só com `type: sdram` ou `sram`: o byte do chip onde o segmento começa (seção 7.4) |
| `fetch` | booleano | Só em `data` no barramento, uma memória ou, no primeiro de vários segmentos, para o lado todo: a porta de instruções do núcleo também alcança a memória de dados, para executar código dela; o padrão é `false`. A memória `onchip` que é a única memória de dados e o alvo `asic` com uma só memória não a aceitam |
| `latency` | `first` e `next` | Só na memória `emulated`: ciclos do primeiro acesso e dos seguintes |
| `sector_bytes` | potência de dois | Setor de apagamento da memória de instruções emulada |
| `storage` | `block` ou `lut` | Só na memória `emulated` ou `onchip`: onde o FPGA guarda o conteúdo, em blocos de memória de dados (`block`, o padrão) ou em lógica, LUT ou MLAB (`lut`). O `boot` aceita a mesma chave. Os limites de `lut` estão em [top_generator](top_generator.md), seção 2.6 |
| `cache` | `size_bits` e, só em `data`, `write_buffer`, `scratch_kib` e `scratch_base` | Presente: existe a cache do segmento (de instruções em `instructions`, de dados em `data`); `size_bits` é potência de dois de pelo menos 256. `write_buffer` é a fila de escrita em palavras (0 a 16), e `scratch_kib` e `scratch_base` dão o tamanho em KiB e o endereço de uma memória interna da cache de dados, passados ao SoC pelo topo gerado |

As chaves antigas são recusadas com a migração: a lista `regions` (as regiões de boot, de instruções e de dados viram `boot`, `instructions` e `data`, e `kind` e `exec` deixam de existir), `memory.rom` e `memory.ram` (viram os segmentos, com `external` virando `on_bus` e `backend` e `device` virando `type`) e `memory.icache` e `memory.dcache` (viram `cache` do segmento). A `peripherals` em lista também é recusada: ela é um mapa por nome, na ordem dos índices.

Os campos `instr_external` e `data_external` de `generate.vhdl` saem de `on_bus`, e os dois juntos com ele são um erro.

### 7.1. Constantes geradas

O pacote VHDL ganha as constantes abaixo. `MEM_INSTR_ON_BUS` e `MEM_DATA_ON_BUS` dizem que a memória é alcançada pelo barramento, dentro ou fora do chip, e não pela porta direta do núcleo. Uma cache só existe sobre uma memória no barramento.

| Constante | Tipo | Valor |
| :--- | :--- | :--- |
| `MEM_INSTR_ON_BUS` | boolean | `on_bus` de `instructions` |
| `MEM_DATA_ON_BUS` | boolean | `on_bus` de `data` |
| `MEM_L1I` | boolean | `instructions` tem `cache` |
| `MEM_L1D` | boolean | `data` tem `cache` |
| `MEM_L1I_SIZE_BITS` | positive | `cache.size_bits` de `instructions`, ou 256 sem a cache |
| `MEM_L1D_SIZE_BITS` | positive | `cache.size_bits` de `data`, ou 256 sem a cache |
| `MEM_L1I_WINDOW_BITS`, `MEM_L1D_WINDOW_BITS` | natural | Menor largura de 26 a 29 tal que as regiões de instruções e de dados cabem cada uma numa janela alinhada de $2^{\text{largura}}$ bytes (26 é 64 MiB, 27 é 128 MiB), derivada das regiões; as duas valem o mesmo. Com `ADDR_BITS` menor que 26, valem `ADDR_BITS` |

No `config.yaml` os valores chegam como `sim.parameters` com os nomes `INSTR_ON_BUS`, `DATA_ON_BUS`, `MEM_L1I`, `MEM_L1D`, `MEM_L1I_SIZE_BITS` e `MEM_L1D_SIZE_BITS`, e com `CACHE_WINDOW_BITS` só quando passa de 26, e o topo de simulação precisa declarar os genéricos correspondentes. Sem `config.addr_widths` na plataforma, as larguras de endereço vêm da escolha, e saem a `boot_memory` e cada memória interna, já que uma memória externa é um chip dimensionado pelo próprio topo. Com `config.addr_widths` listado, a lista vale.

### 7.2. Validação

| Regra | Condição | Resultado |
| :--- | :--- | :--- |
| V1 | `on_bus` nos dois segmentos ou em nenhum, e nenhuma chave desconhecida | Erro |
| V2 | `size_bits` é potência de dois e vale pelo menos 256 | Erro |
| V3 | Com alguma cache, as regiões de instruções e de dados cabem cada uma numa janela alinhada de até 512 MiB (a tag das caches guarda os bits abaixo da janela) | Erro |
| V9 | Plataforma com periféricos | Nota |
| V10 | Com alguma cache, `reserved.fromhost` existe e está na última página de 4 KiB da memória de dados, a que a cache ignora | Erro |
| V-C1 | Cache em `instructions` sem `on_bus: true` (a cache de instruções exige `MEM_INSTR_ON_BUS`) | Erro |
| V-C2 | Cache em `data` sem `on_bus: true` (a cache de dados exige `MEM_DATA_ON_BUS`) | Erro |

Das 16 combinações de `on_bus` e `cache` nos dois segmentos, 9 são válidas e 7 são recusadas pela V-C1 e pela V-C2. A memória de instruções no barramento sem cache de instruções é válida. A nota sai em `NOTE` no erro padrão do `generate-memory-map`, e os erros impedem a geração.

### 7.3. A opção `--memory`

`--memory`, opção global do `riscv-tools`, troca campos da seção `memory` sem editar a plataforma, para rodar a mesma plataforma sobre as combinações. O valor é uma lista de pares `chave=valor` separados por vírgula.

| Chave | Valores |
| :--- | :--- |
| `instr`, `data` | `int` ou `ext` |
| `icache`, `dcache` | `on`, `off` ou um tamanho em bits, que liga a cache |

Uma chave que não aparece mantém a escolha da plataforma, e uma plataforma sem a seção `memory` exige as quatro chaves. O `on` sem tamanho usa o `size_bits` da plataforma, ou 4096 se ela não tem. Um valor mal formado é rejeitado antes de qualquer coisa rodar.

```bash
uv run riscv-tools --root <projeto> --memory instr=ext,data=int,icache=on,dcache=off generate-memory-map --platform src/platform/platform.yaml
```

### 7.4. Dividir um chip entre instruções e dados

Um chip de SDRAM atende a memória de instruções e a de dados ao mesmo tempo, e quem escolhe o tamanho de cada uma é a plataforma: a divisão de 32 MiB e 32 MiB é um caso, e 48 e 16 MiB, ou 16 e 48 MiB, são outros. O `offset` de cada segmento diz em que byte do chip ele começa, e o módulo `riscv_tools.memory_map.chip_split` deriva o resto.

```yaml
memory:
  instructions:
    - {type: sdram, base: 0x00001000, size: 0x1FFF000, offset: 0x1000, on_bus: true}
  data:
    - {type: sdram, base: 0x40000000, size: 32M, offset: 32M, on_bus: true}
```

O byte do chip de um endereço $A$ do SoC é $\text{offset} + (A - \text{base})$. O topo gerado o obtém sem subtração sempre que o deslocamento é alinhado.

| Grandeza | Definição |
| :--- | :--- |
| `low_bits` ($w$) | Menor $w$ tal que $(\text{base} \bmod 2^w) + \text{size} \le 2^w$, a largura dos bits baixos do endereço do SoC que percorrem a região |
| `delta` | $\text{offset} - (\text{base} \bmod 2^w)$ |
| alinhado | `delta` é múltiplo não negativo de $2^w$, os bits do chip acima de $w$ valem a constante $\text{delta} / 2^w$ e não há lógica |
| não alinhado | O endereço do chip é `delta` somado aos $w$ bits baixos, um somador de constante, e a geração avisa |

Com a memória de instruções em `[0x1000, 32 MiB)` e a de dados em `[0x40000000, +32 MiB)`, a de instruções tem 25 bits baixos e constante 0, e a de dados tem 25 bits baixos e constante 1 (`offset` 32 MiB). Com 48 e 16 MiB a de instruções tem 26 bits baixos e a de dados 24 bits baixos com constante 3. Com 16 e 48 MiB o `offset` da memória de dados, 16 MiB, não é múltiplo de $2^{26}$, e o endereço dela leva o somador.

A validação recusa um `offset` em tipo diferente de `sdram` e `sram`, um `offset` ou um tamanho que não é múltiplo de 4096, duas regiões no mesmo chip sem `offset` nas duas, e duas regiões cujas faixas do chip se sobrepõem. Que `offset` mais tamanho caiba na capacidade do chip é a regra V10 da placa ([board_check](board_check.md)), e a soma das regiões é a V2. Sem o campo `offset` a região mantém o endereço do SoC, como antes.

O pacote de constantes (`config_pkg`) e o cabeçalho `rv32_platform.h` trazem a divisão quando a plataforma declara `offset` (seções 7.5 e 10.1). Um `FLASH_CTRL` entre os periféricos com a memória de instruções na SDRAM ou na SRAM é recusado, porque o núcleo não apaga nem grava esses chips; a memória de instruções na SDRAM só é escrita pela porta de debug ([flash_load](flash_load.md)), e a plataforma não tem a linha do PLIC dela.

### 7.5. Constantes da divisão

| Constante | Valor |
| :--- | :--- |
| `INSTR_WINDOW_KIB` | Tamanho da região de instruções em KiB, a janela que o roteador de regiões cobre |
| `<R>_CHIP_OFFSET` | `offset` da região de instruções ou de dados (`<R>` é `INSTR` ou `DATA`), em bytes |
| `<R>_CHIP_LOW_BITS` | O `low_bits` da região |
| `<R>_CHIP_ALIGNED` | A região é alinhada |
| `<R>_CHIP_HIGH` | A constante dos bits altos, válida quando alinhada |

Estas constantes só entram no `config_pkg` quando a plataforma declara `offset`. O `rv32_platform.h` as traz como `RV_<R>_CHIP_OFFSET`, `RV_<R>_CHIP_LOW_BITS`, `RV_<R>_CHIP_HIGH` e `RV_INSTR_WINDOW_KIB`.

### 7.6. Várias memórias de instrução

`instructions` pode listar várias memórias só de leitura. A primeira fica logo depois do `boot`, e as demais em qualquer endereço acima dela, abaixo da memória de dados. O núcleo, as caches e o SoC continuam vendo uma memória de instruções no barramento, até o fim da mais alta, e o topo gerado põe um decodificador de faixas entre a porta de instruções do SoC e as memórias ([top_generator](top_generator.md)).

```yaml
memory:
  boot: {base: 0x00000000, size: 4K}
  instructions:
    - type: flash          # boot, bancos e cache
      size: 256K
      on_bus: true
      cache: {size_bits: 32768}
    - type: emulated       # base calculada
      size: 64K
      on_bus: true
```

| Limite | Recusa |
| :--- | :--- |
| Tipos | No barramento, só `emulated`, `flash`, `sdram` e `sram`, com no máximo um de cada chip; a memória emulada pode repetir. Só a primeira pode ser `onchip` |
| Barramento | Todas com `on_bus: true`, menos uma primeira `onchip`, com `on_bus: false`; o `--memory instr=int` é recusado |
| Endereços | Sem sobreposição, abaixo da memória de dados e em qualquer ordem depois da primeira; cada base é múltiplo de 1 KiB, cada `size` é múltiplo de 4 KiB e o conjunto cabe numa só janela alinhada de até 512 MiB |
| SDRAM sem `offset` | O chip vê o endereço do mapa, então o segmento precisa terminar dentro da capacidade dele |
| Cache | Só no primeiro segmento do barramento |
| Chaves por tipo | `latency` e `sector_bytes` só em `emulated`, `offset` só em `sdram` e `sram` |
| Bancos A e B | Inteiros dentro do primeiro segmento |
| Alvo | Um alvo `asic` tem uma só memória de instruções |

A cópia dos bits de bloco de cada memória de blocos da FPGA entra separada no cabimento, e a capacidade de cada chip é conferida contra o seu segmento.

Um endereço entre duas memórias está na região de instruções e não tem chip. Ele lê zero, sem falha de acesso, e uma escrita é descartada. Um salto para lá busca a palavra zero, que é uma instrução ilegal; ela só gera exceção num núcleo com CSRs (Zicsr), e sem eles o núcleo a atravessa como se nada fizesse. O arquivo de specs liga o programa só no trecho sem buracos a partir da primeira memória, e o que vai além dele precisa de um linker script próprio.

O boot salta para o começo da primeira memória, e o controlador de FLASH (`FLASH_CTRL`) só comanda a primeira memória do barramento. A configuração derivada traz `memory.instr_first_end`, o primeiro byte depois da primeira memória, que limita a gravação em execução ([instruction_images](instruction_images.md)).

Cada memória é um `Part`, com `index`, `kind`, `extent`, `latency`, `data` e `storage`. O `extent` (`Extent`) reúne `base`, `size` e `offset`, que as propriedades de mesmo nome do `Part` leem.

### 7.7. A primeira memória dentro do núcleo

A primeira memória pode ficar nos blocos da FPGA, lida pela porta direta do núcleo, com as seguintes no barramento.

```yaml
memory:
  boot: {base: 0x00000000, size: 4K}
  instructions:
    - type: onchip         # boot do programa e menu
      size: 60K
      on_bus: false
    - type: sdram          # base calculada: o fim da janela direta
      size: 1M
      on_bus: true
      cache: {size_bits: 32768}
```

O núcleo lê direto o que está abaixo do fim da BOOT_MEMORY do `config_pkg`, que é uma potência de dois. A janela direta vai de zero até a primeira potência de dois que cobre a BOOT_MEMORY e a primeira memória, e as seguintes começam no fim dela ou depois. A primeira ocupa a janela inteira, mesmo com um `size` menor.

$$W = 2^{\lceil \log_2(\text{boot} + \text{primeira}) \rceil}$$

| Quem lê | BOOT_MEMORY | Memória de instruções |
| :--- | :--- | :--- |
| Programa (ligador, cabeçalhos, boot) | O `size` de `boot` | Do fim do boot ao fim da última memória |
| `config_pkg` e SoC | A janela $W$ | De $W$ ao fim da última memória, no barramento |

O pacote do mapa ganha `DIRECT_MEMORY_SIZE_BYTES`, `DIRECT_MEMORY_BITS` e `DIRECT_MEMORY_END_KIB`, só nesse caso. Os blocos da memória direta ocupam $W$ bytes. A memória de dados do programa, a pilha e as constantes seguem as regras de sempre, e um acesso desalinhado dentro da janela direta gera exceção, como na memória de instruções interna.

### 7.8. Várias memórias de dados

`data` pode listar várias memórias, cada uma com a `base` livre, como as instruções e os periféricos. A única regra de endereçamento é que todas as de dados ficam acima de todas as de instruções (o núcleo vê uma zona de instruções e uma de dados). O núcleo, a cache e o SoC continuam vendo uma memória de dados, da menor base ao maior fim, e o topo gerado põe um decodificador de faixas entre as portas da memória de dados do SoC e as memórias ([top_generator](top_generator.md)). O tamanho do conjunto não precisa ser potência de dois.

```yaml
memory:
  data:
    - type: sdram          # base, cache e fetch do lado
      base: 0x40000000
      size: 128M
      on_bus: true
      fetch: true
      cache: {size_bits: 32768}
    - type: sram           # base omitida: segue a SDRAM; de maior endereço, guarda tohost, fromhost, stdout e pilha
      size: 2M
      on_bus: true
reserved:
  tohost: {base: 0x481FFFE8, size: 8}
```

Com a `base` da SRAM mais acima, o que fica entre as duas é um buraco. O exemplo abaixo, para a DE2-115, põe uma SDRAM de dados no byte 0 do chip e a SRAM mais acima, com um buraco de 64 MiB entre elas.

```yaml
memory:
  data:
    - type: sdram
      base: 0x40000000
      size: 64K
      offset: 0
      on_bus: true
      cache: {size_bits: 32768}
    - type: sram
      base: 0x44000000     # buraco de 0x40010000 a 0x44000000
      size: 64K
      on_bus: true
reserved:
  stdout:   {base: 0x4400FBE0, size: 1K+8}
  tohost:   {base: 0x4400FFE8, size: 8}
  fromhost: {base: 0x4400FFF0, size: 8}
```

| Limite | Recusa |
| :--- | :--- |
| Tipos | Só `emulated`, `onchip`, `sdram` e `sram`, com no máximo um `sdram` e um `sram`; `emulated` e `onchip` podem repetir |
| Barramento | Todas com `on_bus: true`, menos a `onchip`, escrita com `on_bus: false`; o `--memory data=int` é recusado |
| Endereços | `base` livre e em qualquer ordem, sem sobreposição, múltipla de 1 KiB; cada `size` é múltiplo de 4 KiB, o conjunto fica acima das instruções e cabe numa só janela alinhada de até 512 MiB (a etiqueta das caches guarda os bits abaixo da janela) |
| `fetch` | Só no primeiro segmento da lista, e vale para o lado todo |
| Cache | Uma para o lado todo, no primeiro segmento da lista que não é `onchip` |
| Chaves por tipo | `latency` só em `emulated`, `offset` só em `sdram` e `sram`, sem `sector_bytes` |
| Palavras do hospedeiro | `reserved.tohost`, `fromhost` e `stdout` na memória de maior endereço, onde também fica a pilha |
| Alvo | Um alvo `asic` tem uma só memória de dados |

A capacidade de cada chip é conferida contra o seu segmento, e o bloco de cada memória emulada entra separado no cabimento. Uma SDRAM dividida com as instruções declara o `offset` nos dois segmentos, como na seção 7.4. Sem `offset`, o byte 0 do chip é o começo da faixa.

Um segmento `onchip` entre várias é um bloco do FPGA atrás do mesmo decodificador, sem ciclos de espera: ele não é lido pela porta direta do núcleo, que só existe quando a memória de dados inteira fica dentro dele. O hospedeiro o alcança pelo editor de memória, como uma memória emulada.

A configuração derivada traz `memory.data_segments`, a faixa e o caminho do hospedeiro até cada memória ([ram_target](ram_target.md)), que o `memory_map/host_map.py` deriva da plataforma.

#### 7.8.1. Buracos

O que fica entre duas memórias de dados, dentro do envelope da região de dados, é um buraco. Um acesso a ele responde sempre e nunca pendura o núcleo, porque o decodificador de faixas espera 3 ciclos (`hole_wait`) e então devolve zero. A escrita é descartada e não chega a nenhuma memória, e não há falha de acesso. Com a cache de dados ligada, a linha lida de um buraco vem zerada e uma escrita nele fica na linha da cache até ela ser trocada, quando o decodificador a descarta; até lá a leitura do mesmo endereço devolve o valor escrito.

O buraco é parte da região `DATA`, então um periférico ou uma palavra `reserved` dentro dele é recusado (V-P5 e a regra das palavras do hospedeiro). O acesso do hospedeiro pela JTAG a uma palavra de buraco é recusado com a mensagem de que nenhuma memória a guarda.

Quando as memórias estão em endereços seguidos e na ordem da lista, o topo gerado, o arquivo de specs e o cabeçalho saem como sempre foram, sem nenhuma chave nova.

#### 7.8.2. Papéis das memórias

Com as memórias soltas, cada papel tem uma regra fixa.

| Papel | Memória |
| :--- | :--- |
| `tohost`, `fromhost`, `stdout` e a pilha | A de maior endereço, que é a última da lista quando elas estão em ordem. A cache ignora a última página de 4 KiB do envelope, então `reserved.fromhost` fica nela |
| Cache de dados | A primeira da lista que não é `onchip` |
| `fetch` | A primeira da lista, para o lado todo |
| Memória de dados do programa (`__ram` e `__ram_size` do specs, `data_limit` incluso) | A corrente de memórias coladas que termina na de maior endereço, onde a pilha fica no topo; sem buracos é a região de dados inteira |
| Memórias fora dessa corrente | Cada uma tem os símbolos `__data<n>` e `__data<n>_size` no specs (`--defsym`) e as macros `RV32_DATA<n>_BASE` e `RV32_DATA<n>_SIZE` no `rv32_platform.h`, com `n` a posição em `memory.data` |

Um programa usa uma memória fora de dados dele pelos símbolos, por exemplo `extern char __data0[];` para pôr o WAD de um jogo numa SDRAM à parte, ou pelo endereço fixo. O linker não coloca seção nela.

#### 7.8.3. Mapa de cada memória no app

O `platform show` traz em `resolved` a lista `memories`, com o lado, a posição, o tipo, a `base`, o `end` e o `size_bytes` de cada memória já calculados, `holes`, os buracos de cada lado, e `data_roles`, a posição em `memory.data` de quem guarda as palavras do hospedeiro e a pilha (`host_words_and_stack`), a cache (`cache`) e o `fetch` ([app_api](app_api.md)).

### 7.9. A SRAM

A SRAM guarda dados, instruções ou os dois, e como memória de instruções serve sozinha ou entre várias. O hospedeiro grava e lê o chip pela JTAG em todos os casos, inclusive quando ele é a única memória de dados. Sem a cache de instruções a busca na SRAM leva um ciclo a mais por palavra.

| Regra | Especificação |
| :--- | :--- |
| Divisão | Com os dois lados na SRAM, cada segmento declara `offset`, o byte do chip onde começa; os dois não se sobrepõem |
| Valores | `offset` e `size` múltiplos de 4 KiB, com o fim dentro do chip da placa |
| Cache | Instruções na SRAM valem com e sem a cache de instruções. Sem ela, como o controlador só troca a palavra lida na borda do avanço, um registro do topo entrega o dado à busca um ciclo depois |
| `fetch` | Com os dados na SRAM, o primeiro segmento de dados pode ligar `fetch` |

```yaml
memory:
  instructions:
    - {type: sram, size: 1M, offset: 0, on_bus: true,
       cache: {size_bits: 32768}}
  data:
    - {type: sram, base: 0x40000000, size: 1M, offset: 1M, on_bus: true,
       cache: {size_bits: 32768}}
```

Com instruções na SRAM, a configuração derivada traz `memory.sram_code` (faixa no mapa, byte do chip e índice da porta), por onde o programa é gravado ([rom_writer](rom_writer.md)), também derivada pelo `memory_map/host_map.py`.

## 8. Ler a configuração do mapa

Um `config.yaml` do projeto declara `memory_map: <caminho do platform.yaml>`, e o carregador de configuração troca as chaves que o mapa fixa pelas dele: `isa.base`, `memory.boot_memory_base`, `boot_memory_words`, `instr_base`, `instr_words`, `data_base`, `data_words`, `tohost_addr`, `fromhost_addr`, `launch_addr` (da palavra `reserved.launch`), `sim.env.TOHOST_ADDR`, `sim.env.STDOUT_ADDR` (o testbench lê o endereço do ambiente) e, para as memórias que a seção `config.addr_widths` do mapa lista, `sim.parameters.<memória>_addr_width`. O que o mapa fixa vale mais que o que o arquivo ou os seus `extends` dizem, então nenhum endereço nem tamanho é escrito duas vezes. Cada fonte de `interrupts.sources` que é de um periférico de instância única (`UART`, `UART_JTAG`, `SWITCHES`, `KEYS` e `FLASH`) vira `sim.parameters.<periférico>_irq_id` (`memory_map/irq_lines.py`), passado só ao toplevel que declara o generic.

O mesmo `memory_map` dá, como padrão, `toolchain.specs` e `paths.boot_memory_linker_script`, lidos do `generate` do mapa: o arquivo `generate.specs.path` ou, quando o config tem `flash_image.bank` (no próprio arquivo ou numa base do `extends`), o `bank_specs` cujo `instr` é `BANK_<banco>_PAYLOAD`, e o `generate.boot_ld.path`. Esses dois valem só quando o config não os escreve, então um caminho escrito à mão continua vencendo.

```yaml
config:
  instr: INSTR
  data: DATA
  addr_widths: [boot_memory, instr, data]
```

O `platform sync` grava os valores já trocados, de modo que Tests e Certification não precisam do `platform.yaml`.

## 9. A largura do endereço físico

### 9.1. O campo `address_bits`

O campo de topo `address_bits` do `platform.yaml` é um inteiro de até `XLEN` (o `xlen` do bloco `core`: 32 ou 64) com a largura do endereço físico, sem mínimo fixo, porque basta o mapa caber em $2^{\text{address\_bits}}$ bytes. Ausente, vale `XLEN`, ou seja, 32 na RV32 e 64 na RV64. Um `xlen: 64` liga o `RV64` do `config_pkg` e aceita até 64 bits, inclusive menos de 64.

```yaml
address_bits: 24      # opcional, XLEN por padrão
core: {xlen: 32, base: I, extensions: [M]}
peripherals:          # base absoluta e size em bytes de registradores
  UART: {base: 0xC00000, size: 16}
```

### 9.2. A janela de cada periférico

O núcleo só conhece a BOOT_MEMORY, a memória de instruções e a de dados, e todo endereço fora delas sai pela porta externa. Quem decodifica os periféricos é o interconector, por uma tabela com uma janela por periférico. A janela é derivada do `size`.

$$ \text{janela} = \max\left(16,\ 2^{\lceil \log_2 \text{size} \rceil}\right), \quad \text{o periférico } i \text{ responde quando } (\text{endereço} \wedge \text{máscara}_i) = \text{base}_i $$

A máscara de um periférico tem os bits do endereço acima da janela, então um periférico de 64 KiB com 32 bits de endereço tem a máscara `0xFFFF0000`. Não há janela fixa de periféricos, teto de quantidade nem identificador de slot, e a posição de cada periférico em `peripherals` é o `<NOME>_INDEX` dele nas tabelas.

### 9.3. Validações

Cada validação é um problema `platform` antes de gerar e no `check-memory-map`, com o nome do campo e a causa na mensagem.

| Regra | Condição de rejeição |
| :--- | :--- |
| V-A1 | `address_bits` não é inteiro ou está fora de 1 a 64 |
| V-A2 | `address_bits` maior que `XLEN` (32 com `xlen: 32`, 64 com `xlen: 64`), mensagem "ADDR_BITS maior que XLEN" |
| V-A3 | Uma região (`base + size`) passa de $2^{\text{address\_bits}}$ bytes |
| V-A4 | A janela de um periférico passa de $2^{\text{address\_bits}}$ bytes |
| V-A5 | `address_bits` abaixo de `xlen` sem `AccessFaults` no núcleo (o acesso acima da janela precisa gerar falha de acesso) |
| V-A6 | `boot.entry` ou `boot.wait_restart` fora de $2^{\text{address\_bits}}$ |
| V-A7 | Com `PRIV_PMP_ENTRIES` maior que 0, `address_bits` acima de 34 em RV32 ou de 56 em RV64 |
| V-M1 | A BOOT_MEMORY (a primeira região) não começa no endereço 0 |
| V-M2 | A BOOT_MEMORY termina depois do começo da memória de instruções |
| V-M3 | A memória de instruções não tem tamanho positivo |
| V-M4 | A memória de instruções termina depois do começo da memória de dados |
| V-M5 | A memória de dados não tem tamanho positivo ou passa de $2^{\text{address\_bits}}$ bytes |

A V-A5 só é conferida quando o perfil é resolvido, o que o `generate-memory-map` e o `check-memory-map` fazem sempre que `address_bits` é menor que `xlen`. As regras V-M valem quando a plataforma nomeia as regiões de instruções e de dados em `generate.vhdl` ou em `config`.

### 9.4. Periféricos por base e tamanho

Cada entrada de `peripherals` dá o endereço absoluto `base` e o `size`, os bytes de registradores do periférico. A `base` precisa ser múltipla da janela.

```yaml
address_bits: 32
peripherals:
  DISPLAY:  {base: 0x80001000, size: 4}
  SWITCHES: {base: 0x80003000, size: 64}
  CLINT:    {base: 0xE0000000, size: 64K}
```

| Campo | Significado |
| :--- | :--- |
| `base` | Endereço absoluto do começo da janela, alinhado ao tamanho dela |
| `size` | Bytes de registradores. O que sobra da janela depois deles segue `strict_periph` |
| `id`, `offset`, `padding` | Recusados com a mensagem de migração: a entrada dá a `base` que o `id` dava (`id: 5` vira `base: 0xD0000000`) e o `size` |

| Regra | Condição de rejeição |
| :--- | :--- |
| V-P1 | A entrada não tem `base` e `size`, o `size` não é positivo, ou traz `id`, `offset` ou `padding` |
| V-P2 | A `base` não é múltipla da janela |
| V-P4 | Duas janelas de periféricos se sobrepõem |
| V-P5 | A janela de um periférico se sobrepõe a uma região |
| V-P6 | O campo de topo `periph_window`, ou o `ext_base` ou o `periph_base` de `generate.vhdl`, que o núcleo não conhece mais |
| V-P7 | O `kind` de um periférico não é um dos do registro (`timer`, `gpio`, `seg_display` e os externos da seção 9.6) |
| V-P8 | Um temporizador tem `size` menor que 32 bytes |
| V-P9 | O nome de um periférico não é identificador VHDL ou repete em maiúsculas |
| V-P10 | Um temporizador está preso numa linha fixa do SoC (1, 2, 3, 4 ou 6) |
| V-S1 | A chave `strict_periph`, quando dada, não é um booleano |

A chave `strict_periph` da plataforma, verdadeira quando ausente, é uma política do interconector. Com ela ligada, um acesso ao que sobra da janela depois do `size` termina com erro, e com `strict_periph: false` esse acesso lê zero e ignora a escrita. Ela sai como `STRICT_PERIPH` no pacote do mapa, e não no `config_pkg`.

Os símbolos dos `checks` de um periférico são `<NOME>.base`, `<NOME>.size`, `<NOME>.window` e `<NOME>.index`. O pacote do mapa ganha, de cada periférico, `<NOME>_BASE` (do tipo `addr_st`) e `<NOME>_INDEX`, e as tabelas abaixo.

| Constante | Tipo | Valor |
| :--- | :--- | :--- |
| `PERIPH_COUNT` | natural | Quantidade de entradas de `peripherals` |
| `STRICT_PERIPH` | boolean | A chave `strict_periph` |
| `periph_addr_array_t` | tipo | `array (natural range <>) of addr_st` |
| `PERIPH_BASES` | `periph_addr_array_t(0 to PERIPH_COUNT - 1)` | A `base` de cada periférico, indexada por `<NOME>_INDEX` |
| `PERIPH_MASKS` | `periph_addr_array_t(0 to PERIPH_COUNT - 1)` | A máscara da janela de cada periférico |

### 9.5. Blocos de GPIO e de display, com grupos

Um periférico com `kind: gpio` ou `kind: seg_display` é um bloco que reúne os pinos de um ou mais papéis da placa em grupos, cada grupo com o seu arquivo de registradores. O `size` não se escreve, porque a janela é derivada dos grupos.

```yaml
peripherals:
  LEDS:
    kind: gpio
    role: leds
    base: 0x80002000
    groups: solo
  KEYS:
    kind: gpio
    role: keys
    base: 0x80004000
    groups: [[0, 1], [2, 3]]
  DISPLAY:
    kind: seg_display
    base: 0x80005000
    groups: [[0, 1, 2, 3], [4, 5]]
```

| Campo | Significado |
| :--- | :--- |
| `kind` | `gpio` ou `seg_display` |
| `role` ou `roles` | Papel dos pinos (`leds`, `switches`, `keys`, `display`, `leds_green`, `gpio`, `ex_io`, `hsmc`); `roles: [a, b]` reúne os pinos de `a` e depois os de `b`. Um `seg_display` mostra só o papel `display`, e um `gpio` com `role: display` tem um pino por segmento (7 por dígito). Os papéis `gpio`, `ex_io` e `hsmc` têm direção livre, e um papel de vários grupos de sinais numera os pinos na ordem da lista (ver [board_schema](board_schema.md)) |
| `base` | Base do bloco, alinhada à janela |
| `groups` | `solo` (um grupo por pino), `all` (um grupo com todos), `pairs` ou `trios` (grupos de 2 ou 3 pinos seguidos, o último pode ser menor) ou uma lista de listas de índices de pino |

Os pinos de um papel são numerados de 0, e um pino que não está em nenhum grupo fica desligado. Cada grupo ocupa 64 bytes, então o bloco tem $64 G$ bytes e a janela é a menor potência de dois que os cobre, com no mínimo 16 bytes. A contagem de pinos e a polaridade de cada papel vêm do `io` do `board.yaml` de cada placa de `boards`, e o `gpio` tem a direção fixa do papel (saída em `leds`, `leds_green` e `display`, entrada em `switches` e `keys`).

| Regra | Condição de rejeição |
| :--- | :--- |
| G-0 | Um atalho que precisa dos pinos (`solo`, `pairs`, `trios`) sem `boards` ou sem o catálogo de placas |
| G-1 | Um índice de pino maior ou igual ao número de pinos dos papéis na placa |
| G-2 | Um pino repetido, em dois grupos ou duas vezes no mesmo |
| G-3 | Um grupo vazio ou com mais de 32 pinos |
| G-4 | A placa não tem um dos papéis do bloco |
| G-5 | `groups` que não é um atalho nem uma lista de listas de inteiros |
| G-6 | As placas de `boards` dão números de grupos diferentes ao mesmo bloco, e a janela diferiria |

Os pinos desligados saem em notas (`NOTE`) do `generate-memory-map`, e um papel `required` em `io` cujos blocos não têm grupo algum sai como aviso. O pacote do mapa ganha `<NOME>_BASE`, `<NOME>_INDEX` e as entradas das tabelas `PERIPH_BASES` e `PERIPH_MASKS` como nos outros periféricos, e o `memory_map.h` ganha `RV32_<NOME>_G<k>_BASE`, a base mais $64k$ bytes.

Os bancos de expansão são os blocos `gpio` cujo `roles` é só `["gpio"]`, listados por `memory_map/board_gpio.py`; o gerador do topo, as verificações da placa e as portas da placa os ligam aos pinos de expansão externos da placa.

A chave `generate.platform_h` escreve o `rv32_platform.h` dos programas de teste a partir da plataforma: `RV_DATA_BASE`, `RV_DATA_END`, `RV32_STDOUT_BASE`, `RV32_TOHOST`, o `RV32_<NOME>_BASE` de cada periférico, os `RV32_<NOME>_G<k>_BASE`, as bancas da memória de instruções, `RV32_TICK_CYCLES` e as macros `RVMODEL_HALT_PASS` e `RVMODEL_HALT_FAIL`.

### 9.6. Periféricos externos de `Peripherals`

Uma entrada de `peripherals` com um dos `kind` externos é um periférico do repositório `Peripherals` que o topo gerado da placa instancia ao lado do SoC e liga aos pinos de um papel da placa (a seção `buses` do `board.yaml`, ver [board_schema](board_schema.md)). O registro de kinds (`memory_map/kinds.py`) é o único lugar que os lista.

```yaml
peripherals:
  KBD:
    kind: ps2
    device: keyboard
    base: 0x80007000
  MOUSE:
    kind: ps2
    device: mouse
    base: 0x80007100
  ADC0:
    kind: adc
    chip: ltc2308
    base: 0x80010000
    instance: 1
  SD:
    kind: sd_spi
    base: 0x80008000
    need: optional
```

| Kind | Entidade | Papel da placa | Janela mínima | Linha do PLIC | Campos próprios |
| :--- | :--- | :--- | ---: | :--- | :--- |
| `ps2` | `ps2_keyboard` ou `ps2_mouse_top` | `ps2` | 16 ou 32 bytes | sim | `device` (`keyboard` ou `mouse`, padrão `keyboard`) e os da seção 9.7 |
| `video` | `video` | `io.video` | 256 KiB | não | nenhum |
| `sd_spi` | `sd_spi` | `sd` | 32 bytes | sim | seção 9.7 |
| `sd_native` | `sd_native` | `sd` | 64 bytes | sim | seção 9.7 |
| `ir` | `ir_receiver` | `ir` | 32 bytes | sim | seção 9.7 |
| `lcd` | `lcd` | `lcd` | 32 bytes | sim | seção 9.7 |
| `usb` | `usb_bridge` | `usb` | 64 bytes | sim | seção 9.7 |
| `i2c` | `i2c_master` | `i2c` | 32 bytes | sim | seção 9.7 |
| `audio` | `audio` | `audio` | 64 bytes | sim | seção 9.7 |
| `eth` | `eth` (MII) ou `eth_rgmii_mac` (RGMII) | `eth` | 256 bytes | sim | `mode` (`mii` ou `rgmii`, padrão `mii`) e os da seção 9.7 |
| `hdmi` | `hdmi_tx` | `hdmi` | 256 KiB | sim | seção 9.7 |
| `hdmi_audio` | `hdmi_audio` | `hdmi_audio` | 64 bytes | sim | seção 9.7 |
| `hdmi_tmds` | `hdmi_tmds_tx` | `hdmi_tmds` | 256 KiB | sim | seção 9.7 |
| `uart` | `uart` | `serial` | 16 bytes | sim | seção 9.7 |
| `tv` | `tv` | `tv` | 64 bytes | sim | seção 9.7 |
| `adc` | `adc128s022`, `ltc2308` ou `max10_adc_shell` | `adc` | 64, 64 ou 128 bytes | sim | `chip` (obrigatório) e os da seção 9.7 |
| `spi` | `spi` | `spi` | 32 bytes | sim | seção 9.7 |
| `adxl345` | `adxl345` | `adxl345` | 32 bytes | sim | seção 9.7 |
| `wifi` | `wifi` | `wifi` | 128 bytes | sim | seção 9.7 |
| `mipi` | `mipi` | `mipi` | 64 bytes | sim | seção 9.7 |

A janela mínima é uma palavra de 4 bytes para cada endereço que a entidade decodifica. Os campos comuns são os seguintes.

| Campo | Significado |
| :--- | :--- |
| `base` | Endereço da janela, alinhado a ela |
| `size` | Bytes de registradores; omitido, vale a janela mínima da entidade |
| `instance` | A cópia do papel da placa que o periférico usa; omitido, cada periférico de um papel toma a menor cópia que nenhum anterior tomou, na ordem de `peripherals` |
| `need` | `required` (padrão) ou `optional`; com `optional`, a placa sem o papel só gera um aviso e o periférico fica fora do topo |

Cada entidade com linha de interrupção ganha uma fonte do PLIC pela mesma regra dos temporizadores da seção 5.2: a fonte escrita em `interrupts.sources` ou o menor número livre a partir de 5, na ordem de `peripherals` contando os temporizadores e os periféricos externos juntos. O `video` não tem linha.

| Regra | Condição de rejeição |
| :--- | :--- |
| V-P11 | O `size` é menor que os registradores da entidade |
| V-P12 | O campo que escolhe a entidade (`device`, `chip`, `mode`) falta ou não é um dos valores do registro |
| V-P13 | Dois periféricos tomam a mesma cópia do mesmo papel |
| V-P10 | Uma fonte do `interrupts.sources` presa numa linha fixa do SoC (1, 2, 3, 4 ou 6) |

Uma chave que o kind não conhece, um campo do tipo errado e um `need` que não é `required` nem `optional` são recusados ao ler a plataforma. A placa que não tem o papel, a cópia ou o chip pedido é tratada pelo `board_check` (V23).

| Saída | Constantes |
| :--- | :--- |
| Pacote VHDL (`vhdl`) | Só com ao menos um periférico externo. `EXT_COUNT`, as tabelas `EXT_INDICES` (o índice de cada um nas tabelas de janelas) e `EXT_IRQ_IDS` (a fonte de cada um, 0 sem linha ou sem PLIC) e `<NOME>_EXT_POS`, a posição de cada um nas duas tabelas |
| Cabeçalho do runtime (`runtime`) | `RV32_<NOME>_BASE` e, para quem tem linha, `RV32_IRQ_<NOME>` |
| Topo da placa (`board generate`) | A instância de cada periférico e os pinos dele, ver [top_generator](top_generator.md) |

#### 9.6.1. Pinos escolhidos pela plataforma

O campo opcional `pins` de um periférico externo diz que sinal do `pins.yaml` liga cada pino da entidade. Ele vale sobre a seção `buses` da placa, pino a pino, e permite usar o periférico numa placa que não tem o papel, como a UART nos conectores de expansão da DE0-CV.

```yaml
peripherals:
  UART2:
    kind: uart
    base: 0x80009000
    pins:
      rx: "GPIO_0[0]"
      tx: "GPIO_0[1]"
```

| Aspecto | Comportamento |
| :--- | :--- |
| Valor | Um sinal; um pino de vários bits aceita um grupo (`GPIO_0[3:0]`) ou uma lista de sinais, do bit 0 em diante |
| Pino não escrito | Vale o da cópia do papel da placa, quando há |
| Cópia do papel | Os periféricos sem `pins` tomam as cópias primeiro |
| Direção | Saída pede sinal `out` ou `inout`, entrada pede `in` ou `inout` e bidirecional pede `inout` |
| Várias placas | Os sinais precisam existir em todas as placas de `boards` |
| `video` | Não aceita `pins`, porque os pinos vêm de `io.video` |

A UART do console com `console: pins` continua nos pinos de `console.uart`. As conferências são as regras V26 a V28 do [board_check](board_check.md).

### 9.7. Campos dos kinds

Cada campo de um kind é o generic de mesmo nome da entidade, e só os campos escritos na plataforma entram no `generic map` do topo; os omitidos ficam com o padrão da entidade. O registro de campos (`memory_map/kind_fields.py`) dá a cada um destes tipos, e a leitura da plataforma recusa o valor que não serve.

| Tipo | Valor aceito | Literal no `generic map` |
| :--- | :--- | :--- |
| `int` | Inteiro de pelo menos o mínimo do campo (0 para `natural`, 1 para `positive`) e de no máximo o limite, quando há | O número |
| `bool` | `true` ou `false` | `true` ou `false` |
| `choice` | Um dos valores do campo | A cadeia entre aspas |
| `hex` | Dígitos hexadecimais, em múltiplo de quatro | A cadeia entre aspas |
| `addr7` | Inteiro de 0 a 127 | A cadeia de 7 bits |

Um campo que só existe numa das entidades de um kind (`rx_fifo_depth` do teclado PS/2, `scan_hz` do `max10_adc_shell`) é recusado quando o `device`, o `chip` ou o `mode` escrito é outro.

| Kind | Campos inteiros | Campos de outro tipo |
| :--- | :--- | :--- |
| `ps2` | `filter_cycles`, `inhibit_cycles` e `timeout_cycles`; `rx_fifo_depth` (só `keyboard`); `init_timeout_cycles` e `packet_timeout_cycles` (só `mouse`) | nenhum |
| `sd_spi` | `init_sclk_hz`, `rx_fifo_depth` e `tx_fifo_depth` | nenhum |
| `sd_native` | `init_clk_hz`, `default_timeout` e `input_sync_stages` | nenhum |
| `ir` | `tolerance_percent`, `glitch_us`, `timeout_us` e `fifo_depth` | `opt_raw` e `active_low` (`bool`) |
| `lcd` | `fifo_depth`, `setup_ns`, `pulse_ns`, `hold_ns`, `power_up_us`, `exec_us`, `exec_long_us` e `busy_timeout_us` | `opt_rw` e `auto_start` (`bool`) |
| `usb` | `setup_cycles`, `pulse_cycles` e `recovery_cycles`, de 0 a 255 | `int_active_low` (`bool`) |
| `i2c` | `scl_hz` | nenhum |
| `audio` | `xck_hz`, `sample_rate`, `slot_bits`, `word_bits`, `tx_fifo_depth`, `rx_fifo_depth`, `tone_hz` e `tone_amp` | `opt_tone` e `auto_start` (`bool`) |
| `eth` | `phy_addr`, `mdc_hz`, `poll_cycles`, `tx_buffer_addr_bits`, `rx_buffer_addr_bits`, `rx_fifo_addr_bits`, `sync_stages` e `reset_cycles` | `shifted_txc` (`bool`, só `rgmii`) |
| `hdmi` | `fb_width`, `fb_height`, `scale`, `h_visible`, `h_front_porch`, `h_sync`, `h_back_porch`, `v_visible`, `v_front_porch`, `v_sync`, `v_back_porch`, `mode_id`, `pixel_clock_khz` e `scl_hz` | `pixel_format` (`choice`, `indexed` ou `direct`); `h_sync_positive`, `v_sync_positive`, `opt_init`, `init_auto_start` e `int_active_low` (`bool`); `init_table` e `audio_init_table` (`hex`); `i2c_dev_addr` (`addr7`) |
| `hdmi_tmds` | `fb_width`, `fb_height`, `scale`, `h_visible`, `h_front_porch`, `h_sync`, `h_back_porch`, `v_visible`, `v_front_porch`, `v_sync`, `v_back_porch`, `mode_id` e `pixel_clock_khz` | `pixel_format` (`choice`, `indexed` ou `direct`); `h_sync_positive` e `v_sync_positive` (`bool`) |
| `hdmi_audio` | `sample_rate`, `mclk_ratio`, `word_bits`, `tx_fifo_depth`, `tone_hz` e `tone_amp` | `opt_tone` e `auto_start` (`bool`) |
| `uart` | `baud_freq`, `baud_limit`, `rx_fifo_depth` e `tx_fifo_depth` | `opt_flow_control` (`bool`) |
| `tv` | `fb_width`, `fb_height`, `src_width`, `src_height` e `present_cycles` | `check_protection` (`bool`) |
| `adc` | `sclk_hz` (`adc128s022` e `ltc2308`); `channel_latency`, de 0 a 1 (`adc128s022` e `ltc2308`); `convst_ns`, `conversion_ns` e `acquisition_ns` (só `ltc2308`); `scan_hz` (só `max10`) | nenhum |
| `spi` | `cs_count`, de 1 a 64; `word_width`, de 1 a 32; `reset_sclk_hz`, `rx_fifo_depth` e `tx_fifo_depth` | nenhum |
| `adxl345` | `sclk_hz`, `sample_hz` e `cs_high_ns` | `three_wire` (`bool`) |
| `wifi` | `reset_pulse_ms`, `spi_reset_sclk_hz`, `spi_rx_fifo_depth`, `spi_tx_fifo_depth`, `uart_baud_freq`, `uart_baud_limit`, `uart_rx_fifo_depth` e `uart_tx_fifo_depth` | `run_at_reset` e `opt_flow_control` (`bool`) |
| `mipi` | `lanes`, de 1 a 4; `fb_line_bytes`, de 4 em diante (a entidade pede múltiplo de quatro); `fb_lines`; `default_dt`, de 0 a 63 | nenhum |

Os generics de largura de dado e de endereço de palavra (`data_width`, `addr_width`) saem do registro e não são campos, e o `master` do `audio` e o `gigabit` do `eth` também não são, porque a ligação do topo é a do `audio` mestre e o `gigabit` é o do MAC do `eth_rgmii_mac`, que o liga sozinho. O `video` não tem campos, porque a temporização dele vem do bloco `io.video`.

O `lanes` da `mipi` é o número de bits do pino `d` do papel `mipi`; omitido, o topo usa a largura do pino, e escrito com outro valor a geração e a regra V24 do `check-boards` o recusam. A câmera tem I2C próprio, mas a entidade `mipi` não tem pinos de I2C, então o barramento da câmera é um periférico `i2c` à parte, que toma a cópia do papel `i2c` ligada a `SCL` e `SDA` da câmera (campo `instance`).

O `hdmi_tmds` não tem os campos do sequenciador do ADV7513 (`init_*`, `i2c_*`, `int_active_low`) nem relógio do núcleo como generic. O canal DDC do conector (`SCL` e `SDA`) também fica fora da entidade, então a leitura da EDID usa um periférico `i2c` à parte, que toma a cópia do papel `i2c` ligada a esses dois pinos (campo `instance`).

Cada campo de uma entrada de `peripherals` é um `FieldSpec`, com `name`, `type`, `generic`, `group`, `choices`, `only` e os `limits` (`Limits`, com `minimum` e `maximum`); as propriedades `minimum` e `maximum` do `FieldSpec` leem os `limits`.

### 9.8. Janelas de trace

Os componentes de trace do `soc` são janelas de `peripherals` com nome fixo, conferidas contra os parâmetros `DBG_TRACE*`.

| Regra | Recusa |
| :--- | :--- |
| V-D1 | `DBG_TRACE` sem `TRACE_ENCODER` ou sem a janela do destino escolhido |
| V-D2 | Uma janela de trace sem `DBG_TRACE` |
| V-D3 | Uma janela de trace menor que 4 KiB |

## 10. O `config_pkg`

### 10.1. Conteúdo

O `config_pkg` é o pacote VHDL de constantes de uma plataforma, escrito a partir do `platform.yaml`. Tem o contrato do pacote padrão do Common-Components (`src/config_pkg.vhd`), com o mesmo nome de unidade, as mesmas constantes, tipos e funções, e só os valores mudam, então a versão gerada ocupa o lugar dele na lista de fontes. Com os valores padrão (RV32I com Zicclsm, 32 bits de endereço, sem periféricos) o texto é idêntico ao do Common-Components, exceto o cabeçalho de geração e a janela das caches. É um pacote de constantes, e não genérico, porque o Quartus Lite recusa o pacote genérico.

| Grupo | Constantes |
| :--- | :--- |
| Base e larguras | `RV64`, `RVE`, `ADDR_BITS`, `XLEN`, `REG_BITS`, `NUM_REGS` e os subtipos `word_st`, `reg_st`, `addr_st` e `map_addr_st` |
| Sistema de memória | `MEM_INSTR_ON_BUS`, `MEM_DATA_ON_BUS`, `MEM_L1I` e `MEM_L1D` |
| Extensões | Uma constante por linha da [tabela de extensões](extensions.md), como `ISA_<EXTENSÃO>` e `PRIV_*` |
| Divisão do chip | `INSTR_WINDOW_KIB` e, por região, `<R>_CHIP_OFFSET`, `<R>_CHIP_LOW_BITS`, `<R>_CHIP_ALIGNED` e `<R>_CHIP_HIGH`, só quando a plataforma declara `offset` (seção 7.5) |
| Memória | `BOOT_MEMORY_BITS`, `BOOT_MEMORY_BASE` e `BOOT_MEMORY_END` (de 0 a $2^{\text{BOOT\_MEMORY\_BITS}}$), `INSTR_BASE`, `INSTR_END`, `DATA_BASE` e `DATA_END` no tipo `map_addr_st`, e `MEM_L1I_WINDOW_BITS` e `MEM_L1D_WINDOW_BITS` |
| Compostas | `CAP_COUNTERS` (`ISA_ZICNTR or ISA_ZIHPM`) e `CAP_B` (`ISA_ZBA and ISA_ZBB and ISA_ZBS`) |
| Funções | `isa_string`, o texto da ISA (`rv32im_zicsr_zicntr`), e `check_config`, que falha na elaboração se uma dependência entre constantes não vale |

O `map_addr_st` é `unsigned(ADDR_BITS downto 0)`, com um bit a mais para representar o fim exclusivo $2^{\text{ADDR\_BITS}}$. Cada endereço sai como `resize(unsigned'(x"..."), ADDR_BITS + 1)`, com os dígitos hexadecimais que `ADDR_BITS` pede (oito com 32 bits), de modo que a largura vale também abaixo e acima de 32 bits. `MEM_INSTR_ON_BUS` e `MEM_DATA_ON_BUS` dizem que a memória é alcançada pelo barramento, e são o `on_bus` de `instructions` e de `data` da plataforma. As duas janelas das caches valem a largura da janela da tag da seção 7.1. O pacote não tem constantes dos periféricos do SoC (UART, display, chaves, botões, controlador da memória de instruções), nem `EXT_BASE`, `PERIPH_BASE` e `STRICT_PERIPH`, que ficam no pacote do mapa.

A `check_config` confere que os contadores, as interrupções e as falhas de acesso têm `Zicsr`, que a `Sscofpmf` tem `Zihpm` e interrupções, que `ADDR_BITS` vai até `XLEN` (o núcleo não tem MMU, então o endereço efetivo nunca passa de `XLEN` bits), que a cache de instruções exige `MEM_INSTR_ON_BUS` e a de dados exige `MEM_DATA_ON_BUS`, e a ordem da BOOT_MEMORY, da memória de instruções e da memória de dados dentro de $2^{\text{ADDR\_BITS}}$. As entidades a chamam uma vez, num `if check_config generate`.

As escolhas que o pacote espelha formam o `Config`, em quatro grupos: `base` (`BaseChoice`, com `is_64`, `is_e` e `address_bits`), `flags`, `bus` (`BusChoice`, com `flash_on_bus`, `ram_on_bus` e `cache_window_bits`) e `memory` (`MemoryChoice`, com `boot_bits`, `addresses`, `windows` e `sizes`).

O `config_pkg` é fiel à ISA: a extensão escolhida liga as que ela contém ou exige, inclusive quando uma variante de `--set` escreve o contrário.

| Escolha | Liga |
| :--- | :--- |
| `ISA_M` | `ISA_ZMMUL` |
| `ISA_ZICNTR` | `ISA_ZICSR` |
| `ISA_ZIHPM` | `ISA_ZICSR` |
| `ISA_B` | `ISA_ZBA`, `ISA_ZBB`, `ISA_ZBS` |
| `ISA_ZBC` | `ISA_ZBKC` |
| `ISA_C`, `ISA_ZCB`, `ISA_ZCMP`, `ISA_ZCMOP` | `ISA_ZCA` |
| `ISA_ZCMT` | `ISA_ZCA`, `ISA_ZICSR` |
| `ISA_ZCE` | `ISA_ZCA`, `ISA_ZCB`, `ISA_ZCMP`, `ISA_ZCMT`, `ISA_ZICSR` |
| `ISA_ZCLSD` | `ISA_ZILSD`, `ISA_ZCA` |

O nome do perfil e o `isa_string` não mudam, e `rv32im` continua `rv32im`. O pacote do mapa leva os mesmos valores, porque o `check-memory-map` compara os dois.

Cada `assert` da `check_config` tem uma recusa no Tools antes de qualquer arquivo, com uma exceção. O `--profile` de uma base sem `Zicsr` sobre uma plataforma que lista `Interrupts` ou `AccessFaults` não é recusado, porque os extras da plataforma sobrevivem à troca do perfil. O pacote sai com `PRIV_M_INTERRUPTS` ou `PRIV_ACCESS_FAULTS` verdadeiro e `ISA_ZICSR` falso, e a `check_config` falha na elaboração se quem o usa não desligar esses extras.

| `assert` da `check_config` | Recusa do Tools |
| :--- | :--- |
| Zicntr e Zihpm exigem Zicsr | Não ocorre, porque o Tools liga o Zicsr |
| Interrupções e falhas de acesso exigem Zicsr | Na leitura da plataforma e nas variantes de `--set` (seção 4.3), com a exceção do `--profile` |
| Sscofpmf exige Zihpm e interrupções | No perfil da plataforma e nas variantes de `--set` |
| Sdext exige Zicsr | No bloco `core` e nas variantes de `--set` |
| `ADDR_BITS` até `XLEN` | V-A1 e V-A2 |
| `ADDR_BITS` dentro do limite do PMP | V-A7 |
| `BOOT_MEMORY_BITS` menor que `ADDR_BITS` | V-A3 com V-M2 e V-M3 |
| BOOT_MEMORY no endereço 0 e antes da memória de instruções | V-M1 e V-M2, com V-B1 para o tamanho em potência de dois |
| Memórias de instruções e de dados em ordem, com tamanho positivo e dentro do espaço | V-M3, V-M4 e V-M5 |
| Cache exige a memória no barramento | V-C1 e V-C2 |

### 10.2. Gerar junto com o mapa

A chave `generate.config_pkg` pede o arquivo, e o `generate-memory-map` o escreve (e o `--check` o compara) com os demais.

```yaml
generate:
  vhdl: {path: rtl/map_pkg.vhd, package: map_pkg, instr: INSTR, data: DATA}
  config_pkg: {path: rtl/config_pkg.vhd}
```

Uma plataforma sem a chave não gera o pacote, e seus arquivos não mudam.

### 10.3. Divisão com o pacote do mapa

O `config_pkg` fica ao lado do pacote do mapa. As constantes que os dois trazem têm de concordar. O `check-memory-map` também compara todas as constantes do arquivo em disco com as que o Tools escreveria e acusa um `config_pkg` velho, com os nomes das que faltam, sobram ou mudaram.

| Constante do `*_map_pkg` | Constante do `config_pkg` |
| :--- | :--- |
| `RVE` | `RVE` |
| `ISA_<EXTENSÃO>`, `MEM_INSTR_ON_BUS`, `MEM_DATA_ON_BUS`, `MEM_L1I`, `MEM_L1D`, `BOOT_MEMORY_BITS`, `MEM_L1I_WINDOW_BITS`, `MEM_L1D_WINDOW_BITS` | A mesma |
| `INSTR_BASE_KIB`, `INSTR_END_KIB`, `DATA_BASE_KIB`, `DATA_END_KIB` | `INSTR_BASE`, `INSTR_END`, `DATA_BASE`, `DATA_END`, em bytes |

Só o pacote do mapa tem `BOOT_MEMORY_SIZE_BYTES`, as `*_STORAGE_BYTES`, `DATA_LAST_PAGE`, os tamanhos das caches, `PERIPH_COUNT`, `STRICT_PERIPH`, as tabelas `PERIPH_BASES` e `PERIPH_MASKS`, `<NOME>_BASE` e `<NOME>_INDEX` de cada periférico e as constantes do CLINT, do PLIC e do clock da SDRAM. Só o `config_pkg` tem a base e as larguras, os tipos, as compostas, as constantes dos periféricos do núcleo e as funções. O pacote do mapa usa `addr_st` e `ADDR_BITS` do `config_pkg`, então o `config_pkg` vem antes dele na ordem de compilação. Um pacote do mapa não escreve um valor em KiB que não cabe num `natural`, nem a última página da memória de dados acima de 32 bits.

Quando a plataforma pede os dois arquivos, o `check-memory-map` lê os dois no disco e falha com `config-pkg` para um arquivo ausente ou para uma constante com valores diferentes nos dois.

### 10.4. Variantes para a prova formal

O `generate-config-pkg` escreve o pacote de uma plataforma ou de uma variante dela, sem precisar de `--config`.

```bash
uv run riscv-tools --root <projeto> generate-config-pkg --platform src/platform/platform.yaml
uv run riscv-tools --root <projeto> generate-config-pkg --platform src/platform/platform.yaml \
    --set RV64=true --set ADDR_BITS=40 --output formal/config_rv64.vhd
```

| Opção | Efeito |
| :--- | :--- |
| `--platform` | O `platform.yaml` de que o pacote sai |
| `--set NOME=VALOR` | Troca `RV64`, `RVE` ou uma constante `ISA_`, `PRIV_` ou `MEM_` (`true` ou `false`) ou `ADDR_BITS` (inteiro). Aceita também um parâmetro do pacote sem a marca `planned` na tabela ([extensions](extensions.md)). A constante é uma das do pacote ([check_names](check_names.md)). |
| `--output` | Arquivo a escrever. Sem ele, o pacote vai para a saída padrão |

A variante é validada como uma plataforma própria, com V-A1 a V-A7 para o `ADDR_BITS` e o `RV64` dela, e os periféricos da metade superior do espaço vão para a metade superior da nova largura, no mesmo slot de 1/16 do espaço e no mesmo deslocamento dentro dele. Um nome que não é constante do pacote é um erro, e uma variante com `MEM_L1I` ou `MEM_L1D` sobre uma memória que não está no barramento também. O cabeçalho do arquivo lista a variante.

### 10.5. Lista de fontes

O `sources` mantém um só `config_pkg.vhd` na lista. Quando o arquivo do Common-Components e o gerado da plataforma aparecem, fica o gerado, na posição do padrão, de modo que toda unidade que o usa vem depois dele (ver [sources](sources.md)).

### 10.6. Plataformas que precisam declarar mais

Algumas plataformas precisam de uma declaração a mais para que o `config_pkg` gerado reflita a escolha delas.

| Caso | O que declarar |
| :--- | :--- |
| Interrupções sem `Zicsr` no perfil padrão (a `check_config` falha na elaboração) | Gerar a variante com `--set ISA_ZICSR=true`, ou ligar o `Zicsr` no perfil |
| Largura de endereço abaixo de 26 bits com caches | As janelas das caches nunca passam de `address_bits`, então a janela da tag é o espaço inteiro |

## 11. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_memory_map.py::test_evaluate_number_notations` | Hex, VHDL, `K`, sufixo `u` e aritmética. |
| `tests/test_memory_map.py::test_evaluate_symbols_and_log2` | Símbolos em expressões, `log2`/`clog2`, e `log2` rejeitando não potências de dois. |
| `tests/test_memory_map.py::test_evaluate_rejects_unknown_symbol_inexact_division_and_code` | Símbolo desconhecido, divisão inexata e código arbitrário são rejeitados. |
| `tests/test_memory_map.py::test_symbols_flattens_regions_reserved_boot_and_peripherals` | A tabela de símbolos. |
| `tests/test_memory_map.py::test_the_reference_platform_is_consistent` | Um mapa consistente não tem problemas. |
| `tests/test_memory_map.py::test_validate_platform_reports_an_inconsistent_map` | Sobreposições, reservado fora da memória de dados, entradas de boot e ids de periférico errados. |
| `tests/test_memory_map.py::test_check_passes_when_every_copy_agrees` | Cinco cópias em cinco formatos concordam. |
| `tests/test_memory_map.py::test_check_fails_when_one_copy_diverges` | Alterar qualquer cópia faz falhar exatamente o seu check. |
| `tests/test_memory_map.py::test_check_reports_every_divergent_match_of_one_pattern` | Cada casamento divergente é reportado. |
| `tests/test_memory_map.py::test_check_fails_when_a_copy_no_longer_matches_the_pattern` | Uma cópia reformatada é notada. |
| `tests/test_memory_map.py::test_check_fails_on_a_missing_file_unless_optional` | Arquivo ausente falha, salvo `optional`. |
| `tests/test_memory_map.py::test_check_stops_at_an_inconsistent_map` | Nenhuma cópia é lida se o próprio mapa é inconsistente. |
| `tests/test_memory_map.py::test_load_platform_rejects_a_non_mapping` | Um arquivo que não é mapeamento é rejeitado. |
| `tests/test_memory_map.py::test_cmd_check_memory_map_exit_status` | O comando imprime OK, ou sai com 1 listando as divergências. |
| `tests/test_memory_map.py::test_cmd_check_memory_map_names_a_skipped_check` | O comando nomeia a verificação pulada, e com `--require-optional-checks` ela falha. |
| `tests/test_groups.py` | Os blocos `gpio` e `seg_display`: o tamanho de 64 bytes por grupo para `solo`, `all`, `pairs`, `trios` e a lista explícita, os pinos desligados, `roles`, as regras G-0 a G-6 contra cada placa, o tamanho que não se escreve, o `RV32_<NOME>_G<k>_BASE` e o `rv32_platform.h` gerado. |
| `tests/test_layout.py` | O bloco `memory` vira as regiões e as quatro escolhas, um chip repetido nos dados é recusado, as chaves antigas (`regions`, `memory.rom`, `kind`, `exec`) são recusadas com a migração, e `on_bus` vem nos dois segmentos ou em nenhum. O `tests/test_peripheral_offsets.py` prova que a ordem dos periféricos no arquivo é a ordem dos índices. |
| `tests/test_chip_split.py` | O `offset` das divisões de 32 e 32, 48 e 16, 16 e 48 MiB, a sobreposição e a falta de `offset` no mesmo chip, `FLASH_CTRL` sobre a memória de instruções na SDRAM, `data` sem `flash` e com os outros tipos, `instructions` com os cinco, o `on_bus` de cada tipo, o `fetch`, as constantes do cabeçalho e a tabela de janelas do hospedeiro |
| `tests/test_core_profile.py` | O bloco `core` e o perfil inferido (ordem da matriz, `Zicsr` junto de `Zicntr`, extras), `--profile` que mantém os extras, cada erro (extensão desconhecida ou repetida, combinação recusada, `xlen: 64` sem base `rv64`, `isa` no lugar de `base`), a recusa de `profile:` e `extras:` com a migração e o nome sem matriz. |
| `tests/test_march.py` | O `-march`, o `-mabi` e o multilib dos 480 perfis da matriz do Core, com e sem `Zihintntl` e `Zihintpause` (960 casos), contra a tabela medida das seis variantes, e, quando o `riscv32-unknown-elf-gcc` está no `PATH`, o compilador aceitando cada par e escolhendo a biblioteca da tabela, com `libc.a` e `crt0-hosted.o`. |
| `tests/test_boot_config.py` | O `boot_config.h` (uma macro por extensão, `RV_RVE`, `RV32_TEST_WAIT`, a leitura por um `.S`), o `march` do arquivo de specs com o GCC da imagem e o specs sem `march` que não muda, a plataforma sem `boot.wait_restart`, a recusa da extensão `Q`, a V-B1, a V-B2 e a V-I2 na geração e no `check-memory-map`, e o `rv64` aceito. |
| `tests/test_peripheral_offsets.py` | A janela derivada do `size`, os símbolos `base`, `size`, `window` e `index`, uma rejeição para cada V-P1 a V-P5, a recusa de `id`, `offset` e `padding` com a mensagem de migração, as tabelas `PERIPH_BASES` e `PERIPH_MASKS`, a V-S1 e a `STRICT_PERIPH` no pacote do mapa. |
| `tests/test_address_bits.py` | O campo `address_bits`, uma rejeição para cada V-A1 a V-A6, a recusa de `periph_window` (V-P6), `resolve` com os perfis `rv64`, o `--profile` e as chaves novas do `config.yaml`. |
| `tests/test_phase1_parameters.py` | As linhas `C`, `Zilsd`, `Zclsd`, `Smepmp`, `Ztso` e `Sdtrig`, os perfis, a V-A7 e as regras dos parâmetros `DBG_*`. |
| `tests/test_config_pkg.py` | O `config_pkg` para 32, 24 e 40 bits, a base E, as variantes e o que elas recusam, as constantes dos periféricos do núcleo, `MEM_INSTR_ON_BUS` e `MEM_DATA_ON_BUS`, a regra de cache (V-C1 e V-C2), a ordem do mapa do núcleo (V-M), a escrita com o mapa e o `--check`, a coerência entre os dois pacotes, o comando e a prova de que o pacote do mapa e o `config_pkg` do DE0-CV não mudam. |
| `tests/test_generate_memory_map.py` | Specs, linker script e pacote VHDL saem do mapa; `--check` pega arquivo ausente ou editado; endereço fora de KiB, janela de periférico sobre uma região e chave removida são rejeitados; o comando escreve e confere. |
| `tests/test_cxx_generate.py` | `cxx: true` troca o `*startfile`, acrescenta o `*endfile` e o `*self_spec`; sem ele o arquivo não muda; `syscalls` escreve as quatro funções e só vale com `cxx`. |
| `tests/test_freertos_generate.py` | Os três arquivos saem do mapa e só os nomeados são escritos; a memória de dados segue o `data_limit`; a pilha é um dezesseis avos da memória de dados, salvo se `stack_size` disser outra coisa, e o heap fica abaixo dela; os símbolos do runtime; o `crt0` define o que a memória de boot não define; `tls: false`; as chamadas atômicas desligam as interrupções; uma chave desconhecida, uma região ausente, um tamanho não positivo, uma pilha do tamanho da memória de dados e um `tls` que não é booleano são recusados; `--check`. |
| `tests/test_freertos_runtime.py` | Um programa ligado com os arquivos gerados roda com e sem a extensão A, um núcleo sem A não liga sem o arquivo `atomics`, a pilha termina no topo da memória de dados e o heap fica entre o `.bss` e a pilha, limitado por `heap_size`. |
| `tests/test_freertos_cxx.py` | Um programa C++ ligado com o `freertos.ld` roda o construtor global e apanha a exceção que lança. |
| `tests/test_interrupts.py` | O pacote traz `PRIV_M_INTERRUPTS`, `CLOCK_HZ`, `MTIME_HZ` e `CLINT_TICK_CYCLES`, o cabeçalho traz os registradores do CLINT e a taxa do `mtime`, e uma seção inconsistente (taxa, CLINT ausente, perfil sem as interrupções) é rejeitada. |
| `tests/test_timers.py` | Zero, um, três e oito temporizadores dão as tabelas, as linhas e o cabeçalho, as fontes dos outros periféricos nunca mudam, o nome `TIMER` continua válido, e um tipo, tamanho, nome, alinhamento, sobreposição ou linha fixa errados é rejeitado. |
| `tests/test_irq_lines.py` | Só as fontes listadas viram `*_irq_id`, e o generic só chega ao SoC ou ao toplevel que o declara. |
| `tests/test_memory_choice.py` | A seção `memory` e a opção `--memory` geram as 9 combinações válidas como 9 pacotes diferentes e recusam as 7 inválidas, as constantes e os parâmetros da simulação saem da escolha, e as regras da seção 7.2 falham com mensagem clara. |
| `tests/test_config_from_platform.py` | As chaves de `memory`, o ambiente do `tohost` e do `stdout` e as larguras de endereço saem do mapa, e o mapa vale mais que o arquivo e os seus `extends`. |

## 12. Uso

```bash
uv run riscv-tools --root <projeto> check-memory-map --platform platforms/internal-mem.yaml
```

Não precisa de `--config`. Status 1 e uma linha `MISMATCH` por divergência quando uma cópia diverge; feito para o CI.

A BOOT montada é medida à parte, com a toolchain (veja [boot_size.md](boot_size.md)).

```bash
uv run riscv-tools --root <projeto> check-boot-size --platform platforms/internal-mem.yaml
```

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

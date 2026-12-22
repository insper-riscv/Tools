# `memory_map`

🌐 [Português](memory_map.md) · [English](../../en/modules/memory_map.md)

Confere que todas as cópias escritas à mão do mapa de memória de uma plataforma concordam. O mapa (bases e tamanhos das regiões, as palavras que a memória de boot reserva no topo da memória de dados, os pontos de entrada do boot, as janelas dos periféricos) é necessário em muitos arquivos: flags do linker, memória de boot, runtime C, VHDL, IPs do Quartus, o `config.yaml` do projeto. Cada cópia só é notada quando diverge na placa. Um arquivo YAML, a plataforma, é a fonte da verdade; este módulo lê cada cópia e reporta toda divergência.

O que saiu deste módulo tem página própria: [`memory_choice`](memory_choice.md) (memórias, caches e bancas), [`core_map`](core_map.md) (núcleo e `-march`), [`interrupt_map`](interrupt_map.md) (PLIC, CLINT e temporizadores), [`sdram_clock`](sdram_clock.md) (relógios), [`runtime_map`](runtime_map.md) (C++ e FreeRTOS) e [`config_package`](config_package.md) (o `config_pkg`).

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
- Antes de ler as cópias, o próprio mapa é validado: nenhum endereço é negativo, todo tamanho de região e de palavra reservada é positivo, regiões e palavras reservadas não se sobrepõem, as reservadas ficam dentro de uma região de dados, `boot.entry` está numa região executável, `boot.wait_restart` está na primeira região, a janela de cada periférico está alinhada, cabe no espaço e não se sobrepõe a outra janela nem a uma região, e a BOOT_MEMORY, a memória de instruções e a memória de dados estão em ordem (ver a seção 4).

## 2. Gerar os arquivos do mapa

O mesmo YAML pode dizer, na seção `generate`, quais arquivos saem dele, de modo que nenhuma cópia do mapa precise ser escrita à mão.

| Chave | Arquivo gerado | Conteúdo |
| :--- | :--- | :--- |
| `specs` | Arquivo de specs do GCC | As flags do linker: `__flash`, `__flash_size`, `__ram`, `__ram_size` e `rv32_wait_restart`. A memória de dados do linker termina onde começa a palavra reservada `data_limit`; com `cxx: true`, o arquivo também liga os objetos de C++ (ver "C++ na plataforma" abaixo) |
| `boot_ld` | Linker script da memória de boot | A memória `boot_memory` na primeira região e o `RESET_RESERVED` de `boot.wait_restart` |
| `runtime` | Cabeçalho do runtime (`.h`, também incluído por `.S`) | `RV_DATA_END` (fim da região `data`), `RV32_TOHOST_ADDR`, `RV32_FROMHOST_ADDR` e `RV32_STDOUT_BASE`, das faixas `reserved` que o mapa tem, `RV32_BOOT_ENTRY` (para onde a memória de boot salta) e `RV32_<NOME>_BASE` de cada periférico; o runtime em C e em assembly (`_exit.c`, `stdio.c`, `boot_memory.S`, `spike_exit.S`) usa esses nomes no lugar de endereços escritos à mão |
| `syscalls` | Arquivo C com as chamadas de sistema da `libstdc++` | `getentropy`, `read`, `open` e `close`, cada uma devolvendo -1 com `errno = ENOSYS`. Só vale com `cxx: true` em algum arquivo de specs, e não colide com o `_exit.c` nem com o `stdio.c` |
| `freertos` | Script de ligação, código de partida e chamadas `__atomic_*` de um programa FreeRTOS | Seção 2.2 |
| `config_pkg` | Pacote VHDL de constantes da plataforma | O `config_pkg` da seção 1 de [`config_package`](config_package.md), ao lado do pacote do mapa |
| `boot_config_h` | Cabeçalho (`.h`, também incluído por `.S`) | Um `RV_ISA_<EXTENSÃO>` por extensão e extra do bloco `core` (0 ou 1), `RV_RVE` e `RV32_TEST_WAIT` (seção 1.2 de [`core_map`](core_map.md)) |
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
| `march` | Verdadeira, acrescenta ao arquivo o `-march` e o `-mabi` do núcleo (seção 1.1 de [`core_map`](core_map.md)). Ausente, o arquivo é o mesmo de sempre |
| `default_march` | O `-march` que o GCC da imagem assume sem a opção, `rv32i` quando omitida |

Sem `boot.wait_restart` a memória de boot é a de uma aplicação (seção 1.2 de [`core_map`](core_map.md)). O arquivo de specs deixa de levar o `--defsym=rv32_wait_restart`, e o linker script da memória de boot não fixa nenhum símbolo, com `.text.reset` primeiro e o resto logo depois.

Os limites do pacote VHDL são os genéricos do `core`, em KiB, então um endereço que não é múltiplo de 1 KiB é um erro. O mapa é validado antes de gerar, e um mapa inconsistente não gera nada.

```bash
uv run riscv-tools --root <projeto> generate-memory-map --platform src/platform/platform.yaml
uv run riscv-tools --root <projeto> generate-memory-map --platform src/platform/platform.yaml --check
```

Com `--check` nada é escrito, e o comando sai com status 1 se um arquivo faltar ou estiver diferente do que o mapa geraria. Não precisa de `--config`.

### 2.1. Nomes das memórias nos arquivos gerados

As constantes e as macros que o Tools escreve usam `INSTR` para a memória de instruções e `DATA` para a de dados, como `INSTR_BASE_KIB` e `DATA_BASE_KIB`.

No topo gerado, as portas e os generics das memórias levam o nome que a entidade instanciada declara, como `o_imem_*`, `o_dmemd_*`, `i_dmemd_*`, `o_dmemi_*` e `i_dmemi_*` nas portas.

## 3. Ler a configuração do mapa

Um `config.yaml` do projeto declara `memory_map: <caminho do platform.yaml>`, e o carregador de configuração troca as chaves que o mapa fixa pelas dele: `isa.base`, `memory.boot_memory_base`, `boot_memory_words`, `instr_base`, `instr_words`, `data_base`, `data_words`, `tohost_addr`, `fromhost_addr`, `launch_addr` (da palavra `reserved.launch`), `sim.env.TOHOST_ADDR`, `sim.env.STDOUT_ADDR` (o testbench lê o endereço do ambiente) e, para as memórias que a seção `config.addr_widths` do mapa lista, `sim.parameters.<memória>_addr_width`. O que o mapa fixa vale mais que o que o arquivo ou os seus `extends` dizem, então nenhum endereço nem tamanho é escrito duas vezes. Cada fonte de `interrupts.sources` que é de um periférico de instância única (`UART`, `UART_JTAG`, `SWITCHES`, `KEYS` e `FLASH`) vira `sim.parameters.<periférico>_irq_id` (`memory_map/irq_lines.py`), passado só ao toplevel que declara o generic.

O mesmo `memory_map` dá, como padrão, `toolchain.specs` e `paths.boot_memory_linker_script`, lidos do `generate` do mapa: o arquivo `generate.specs.path` ou, quando o config tem `flash_image.bank` (no próprio arquivo ou numa base do `extends`), o `bank_specs` cujo `instr` é `BANK_<banco>_PAYLOAD`, e o `generate.boot_ld.path`. Esses dois valem só quando o config não os escreve, então um caminho escrito à mão continua vencendo.

```yaml
config:
  instr: INSTR
  data: DATA
  addr_widths: [boot_memory, instr, data]
```

O `platform sync` grava os valores já trocados, de modo que Tests e Certification não precisam do `platform.yaml`.

## 4. A largura do endereço físico

### 4.1. O campo `address_bits`

O campo de topo `address_bits` do `platform.yaml` é um inteiro de até `XLEN` (o `xlen` do bloco `core`: 32 ou 64) com a largura do endereço físico, sem mínimo fixo, porque basta o mapa caber em $2^{\text{address\_bits}}$ bytes. Ausente, vale `XLEN`, ou seja, 32 na RV32 e 64 na RV64. Um `xlen: 64` liga o `RV64` do `config_pkg` e aceita até 64 bits, inclusive menos de 64.

```yaml
address_bits: 24      # opcional, XLEN por padrão
core: {xlen: 32, base: I, extensions: [M]}
peripherals:          # base absoluta e size em bytes de registradores
  UART: {base: 0xC00000, size: 16}
```

### 4.2. A janela de cada periférico

O núcleo só conhece a BOOT_MEMORY, a memória de instruções e a de dados, e todo endereço fora delas sai pela porta externa. Quem decodifica os periféricos é o interconector, por uma tabela com uma janela por periférico. A janela é derivada do `size`.

$$ \text{janela} = \max\left(16,\ 2^{\lceil \log_2 \text{size} \rceil}\right), \quad \text{o periférico } i \text{ responde quando } (\text{endereço} \wedge \text{máscara}_i) = \text{base}_i $$

A máscara de um periférico tem os bits do endereço acima da janela, então um periférico de 64 KiB com 32 bits de endereço tem a máscara `0xFFFF0000`. Não há janela fixa de periféricos, teto de quantidade nem identificador de slot, e a posição de cada periférico em `peripherals` é o `<NOME>_INDEX` dele nas tabelas.

### 4.3. Validações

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

### 4.4. Periféricos por base e tamanho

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
| V-P7 | O `kind` de um periférico não é um dos do registro (`timer`, `gpio`, `seg_display` e os externos da seção 4.6) |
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

### 4.5. Blocos de GPIO e de display, com grupos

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

### 4.6. Periféricos externos de `Peripherals`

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
| `ps2` | `ps2_keyboard` ou `ps2_mouse_top` | `ps2` | 16 ou 32 bytes | sim | `device` (`keyboard` ou `mouse`, padrão `keyboard`) e os da seção 4.7 |
| `video` | `video` | `io.video` | 256 KiB | não | nenhum |
| `sd_spi` | `sd_spi` | `sd` | 32 bytes | sim | seção 4.7 |
| `sd_native` | `sd_native` | `sd` | 64 bytes | sim | seção 4.7 |
| `ir` | `ir_receiver` | `ir` | 32 bytes | sim | seção 4.7 |
| `lcd` | `lcd` | `lcd` | 32 bytes | sim | seção 4.7 |
| `usb` | `usb_bridge` | `usb` | 64 bytes | sim | seção 4.7 |
| `i2c` | `i2c_master` | `i2c` | 32 bytes | sim | seção 4.7 |
| `audio` | `audio` | `audio` | 64 bytes | sim | seção 4.7 |
| `eth` | `eth` (MII) ou `eth_rgmii_mac` (RGMII) | `eth` | 256 bytes | sim | `mode` (`mii` ou `rgmii`, padrão `mii`) e os da seção 4.7 |
| `hdmi` | `hdmi_tx` | `hdmi` | 256 KiB | sim | seção 4.7 |
| `hdmi_audio` | `hdmi_audio` | `hdmi_audio` | 64 bytes | sim | seção 4.7 |
| `hdmi_tmds` | `hdmi_tmds_tx` | `hdmi_tmds` | 256 KiB | sim | seção 4.7 |
| `uart` | `uart` | `serial` | 16 bytes | sim | seção 4.7 |
| `tv` | `tv` | `tv` | 64 bytes | sim | seção 4.7 |
| `adc` | `adc128s022`, `ltc2308` ou `max10_adc_shell` | `adc` | 64, 64 ou 128 bytes | sim | `chip` (obrigatório) e os da seção 4.7 |
| `spi` | `spi` | `spi` | 32 bytes | sim | seção 4.7 |
| `adxl345` | `adxl345` | `adxl345` | 32 bytes | sim | seção 4.7 |
| `wifi` | `wifi` | `wifi` | 128 bytes | sim | seção 4.7 |
| `mipi` | `mipi` | `mipi` | 64 bytes | sim | seção 4.7 |

A janela mínima é uma palavra de 4 bytes para cada endereço que a entidade decodifica. Os campos comuns são os seguintes.

| Campo | Significado |
| :--- | :--- |
| `base` | Endereço da janela, alinhado a ela |
| `size` | Bytes de registradores; omitido, vale a janela mínima da entidade |
| `instance` | A cópia do papel da placa que o periférico usa; omitido, cada periférico de um papel toma a menor cópia que nenhum anterior tomou, na ordem de `peripherals` |
| `need` | `required` (padrão) ou `optional`; com `optional`, a placa sem o papel só gera um aviso e o periférico fica fora do topo |

Cada entidade com linha de interrupção ganha uma fonte do PLIC pela mesma regra dos temporizadores da seção 1.2 de [`interrupt_map`](interrupt_map.md): a fonte escrita em `interrupts.sources` ou o menor número livre a partir de 5, na ordem de `peripherals` contando os temporizadores e os periféricos externos juntos. O `video` não tem linha.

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

#### 4.6.1. Pinos escolhidos pela plataforma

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

### 4.7. Campos dos kinds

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

### 4.8. Janelas de trace

Os componentes de trace do `soc` são janelas de `peripherals` com nome fixo, conferidas contra os parâmetros `DBG_TRACE*`.

| Regra | Recusa |
| :--- | :--- |
| V-D1 | `DBG_TRACE` sem `TRACE_ENCODER` ou sem a janela do destino escolhido |
| V-D2 | Uma janela de trace sem `DBG_TRACE` |
| V-D3 | Uma janela de trace menor que 4 KiB |

## 5. Testes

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
| `tests/test_peripheral_offsets.py` | A janela derivada do `size`, os símbolos `base`, `size`, `window` e `index`, uma rejeição para cada V-P1 a V-P5, a recusa de `id`, `offset` e `padding` com a mensagem de migração, as tabelas `PERIPH_BASES` e `PERIPH_MASKS`, a V-S1 e a `STRICT_PERIPH` no pacote do mapa. |
| `tests/test_address_bits.py` | O campo `address_bits`, uma rejeição para cada V-A1 a V-A6, a recusa de `periph_window` (V-P6), `resolve` com os perfis `rv64`, o `--profile` e as chaves novas do `config.yaml`. |
| `tests/test_phase1_parameters.py` | As linhas `C`, `Zilsd`, `Zclsd`, `Smepmp`, `Ztso` e `Sdtrig`, os perfis, a V-A7 e as regras dos parâmetros `DBG_*`. |
| `tests/test_generate_memory_map.py` | Specs, linker script e pacote VHDL saem do mapa; `--check` pega arquivo ausente ou editado; endereço fora de KiB, janela de periférico sobre uma região e chave removida são rejeitados; o comando escreve e confere. |
| `tests/test_config_from_platform.py` | As chaves de `memory`, o ambiente do `tohost` e do `stdout` e as larguras de endereço saem do mapa, e o mapa vale mais que o arquivo e os seus `extends`. |
## 6. Uso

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

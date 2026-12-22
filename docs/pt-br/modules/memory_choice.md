# `memory_choice`

🌐 [Português](memory_choice.md) · [English](../../en/modules/memory_choice.md)

Escolhe as memórias e as caches da plataforma e as divide entre instruções e dados, com as bancas da memória de instruções.

## 1. As bancas da memória de instruções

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

## 2. As memórias e as caches da plataforma

A seção `memory` do `platform.yaml` descreve as três memórias do núcleo em blocos de nomes fixos e escolhe, por plataforma, quatro coisas independentes, e das 16 combinações 9 são válidas. O `boot` é um bloco único (`base` 0, `size` e `storage`, que é opcional). `instructions` e `data` são listas de segmentos. `instructions` aceita várias memórias (seção 2.6) e `data` também (seção 2.8). O `boot` e as `instructions` são executáveis e os `data` não, e os nomes das regiões no pacote são fixos (`BOOT_MEMORY`, `INSTR` e `DATA`). O módulo `riscv_tools.memory_map.layout` lê o bloco.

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
| `offset` | bytes, múltiplo de 4096 | Só com `type: sdram` ou `sram`: o byte do chip onde o segmento começa (seção 2.4) |
| `fetch` | booleano | Só em `data` no barramento, uma memória ou, no primeiro de vários segmentos, para o lado todo: a porta de instruções do núcleo também alcança a memória de dados, para executar código dela; o padrão é `false`. A memória `onchip` que é a única memória de dados e o alvo `asic` com uma só memória não a aceitam |
| `latency` | `first` e `next` | Só na memória `emulated`: ciclos do primeiro acesso e dos seguintes |
| `sector_bytes` | potência de dois | Setor de apagamento da memória de instruções emulada |
| `storage` | `block` ou `lut` | Só na memória `emulated` ou `onchip`: onde o FPGA guarda o conteúdo, em blocos de memória de dados (`block`, o padrão) ou em lógica, LUT ou MLAB (`lut`). O `boot` aceita a mesma chave. Os limites de `lut` estão em [top_generator](top_generator.md), seção 2.6 |
| `cache` | `size_bits` e, só em `data`, `write_buffer`, `scratch_kib` e `scratch_base` | Presente: existe a cache do segmento (de instruções em `instructions`, de dados em `data`); `size_bits` é potência de dois de pelo menos 256. `write_buffer` é a fila de escrita em palavras (0 a 16), e `scratch_kib` e `scratch_base` dão o tamanho em KiB e o endereço de uma memória interna da cache de dados, passados ao SoC pelo topo gerado |

As chaves antigas são recusadas com a migração: a lista `regions` (as regiões de boot, de instruções e de dados viram `boot`, `instructions` e `data`, e `kind` e `exec` deixam de existir), `memory.rom` e `memory.ram` (viram os segmentos, com `external` virando `on_bus` e `backend` e `device` virando `type`) e `memory.icache` e `memory.dcache` (viram `cache` do segmento). A `peripherals` em lista também é recusada: ela é um mapa por nome, na ordem dos índices.

Os campos `instr_external` e `data_external` de `generate.vhdl` saem de `on_bus`, e os dois juntos com ele são um erro.

### 2.1. Constantes geradas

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

### 2.2. Validação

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

### 2.3. A opção `--memory`

`--memory`, opção global do `riscv-tools`, troca campos da seção `memory` sem editar a plataforma, para rodar a mesma plataforma sobre as combinações. O valor é uma lista de pares `chave=valor` separados por vírgula.

| Chave | Valores |
| :--- | :--- |
| `instr`, `data` | `int` ou `ext` |
| `icache`, `dcache` | `on`, `off` ou um tamanho em bits, que liga a cache |

Uma chave que não aparece mantém a escolha da plataforma, e uma plataforma sem a seção `memory` exige as quatro chaves. O `on` sem tamanho usa o `size_bits` da plataforma, ou 4096 se ela não tem. Um valor mal formado é rejeitado antes de qualquer coisa rodar.

```bash
uv run riscv-tools --root <projeto> --memory instr=ext,data=int,icache=on,dcache=off generate-memory-map --platform src/platform/platform.yaml
```

### 2.4. Dividir um chip entre instruções e dados

Um chip de SDRAM atende a memória de instruções e a de dados ao mesmo tempo, e quem escolhe o tamanho de cada uma é a plataforma: a divisão de 32 MiB e 32 MiB é um caso, e 48 e 16 MiB, ou 16 e 48 MiB, são outros. O `offset` de cada segmento diz em que byte do chip ele começa, e o módulo `riscv_tools.memory_choice.chip_split` deriva o resto.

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

### 2.5. Constantes da divisão

| Constante | Valor |
| :--- | :--- |
| `INSTR_WINDOW_KIB` | Tamanho da região de instruções em KiB, a janela que o roteador de regiões cobre |
| `<R>_CHIP_OFFSET` | `offset` da região de instruções ou de dados (`<R>` é `INSTR` ou `DATA`), em bytes |
| `<R>_CHIP_LOW_BITS` | O `low_bits` da região |
| `<R>_CHIP_ALIGNED` | A região é alinhada |
| `<R>_CHIP_HIGH` | A constante dos bits altos, válida quando alinhada |

Estas constantes só entram no `config_pkg` quando a plataforma declara `offset`. O `rv32_platform.h` as traz como `RV_<R>_CHIP_OFFSET`, `RV_<R>_CHIP_LOW_BITS`, `RV_<R>_CHIP_HIGH` e `RV_INSTR_WINDOW_KIB`.

### 2.6. Várias memórias de instrução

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

### 2.7. A primeira memória dentro do núcleo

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

### 2.8. Várias memórias de dados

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

A capacidade de cada chip é conferida contra o seu segmento, e o bloco de cada memória emulada entra separado no cabimento. Uma SDRAM dividida com as instruções declara o `offset` nos dois segmentos, como na seção 2.4. Sem `offset`, o byte 0 do chip é o começo da faixa.

Um segmento `onchip` entre várias é um bloco do FPGA atrás do mesmo decodificador, sem ciclos de espera: ele não é lido pela porta direta do núcleo, que só existe quando a memória de dados inteira fica dentro dele. O hospedeiro o alcança pelo editor de memória, como uma memória emulada.

A configuração derivada traz `memory.data_segments`, a faixa e o caminho do hospedeiro até cada memória ([ram_target](ram_target.md)), que o `memory_map/host_map.py` deriva da plataforma.

#### 2.8.1. Buracos

O que fica entre duas memórias de dados, dentro do envelope da região de dados, é um buraco. Um acesso a ele responde sempre e nunca pendura o núcleo, porque o decodificador de faixas espera 3 ciclos (`hole_wait`) e então devolve zero. A escrita é descartada e não chega a nenhuma memória, e não há falha de acesso. Com a cache de dados ligada, a linha lida de um buraco vem zerada e uma escrita nele fica na linha da cache até ela ser trocada, quando o decodificador a descarta; até lá a leitura do mesmo endereço devolve o valor escrito.

O buraco é parte da região `DATA`, então um periférico ou uma palavra `reserved` dentro dele é recusado (V-P5 e a regra das palavras do hospedeiro). O acesso do hospedeiro pela JTAG a uma palavra de buraco é recusado com a mensagem de que nenhuma memória a guarda.

Quando as memórias estão em endereços seguidos e na ordem da lista, o topo gerado, o arquivo de specs e o cabeçalho saem como sempre foram, sem nenhuma chave nova.

#### 2.8.2. Papéis das memórias

Com as memórias soltas, cada papel tem uma regra fixa.

| Papel | Memória |
| :--- | :--- |
| `tohost`, `fromhost`, `stdout` e a pilha | A de maior endereço, que é a última da lista quando elas estão em ordem. A cache ignora a última página de 4 KiB do envelope, então `reserved.fromhost` fica nela |
| Cache de dados | A primeira da lista que não é `onchip` |
| `fetch` | A primeira da lista, para o lado todo |
| Memória de dados do programa (`__ram` e `__ram_size` do specs, `data_limit` incluso) | A corrente de memórias coladas que termina na de maior endereço, onde a pilha fica no topo; sem buracos é a região de dados inteira |
| Memórias fora dessa corrente | Cada uma tem os símbolos `__data<n>` e `__data<n>_size` no specs (`--defsym`) e as macros `RV32_DATA<n>_BASE` e `RV32_DATA<n>_SIZE` no `rv32_platform.h`, com `n` a posição em `memory.data` |

Um programa usa uma memória fora de dados dele pelos símbolos, por exemplo `extern char __data0[];` para pôr o WAD de um jogo numa SDRAM à parte, ou pelo endereço fixo. O linker não coloca seção nela.

#### 2.8.3. Mapa de cada memória no app

O `platform show` traz em `resolved` a lista `memories`, com o lado, a posição, o tipo, a `base`, o `end` e o `size_bytes` de cada memória já calculados, `holes`, os buracos de cada lado, e `data_roles`, a posição em `memory.data` de quem guarda as palavras do hospedeiro e a pilha (`host_words_and_stack`), a cache (`cache`) e o `fetch` ([app_api](app_api.md)).

### 2.9. A SRAM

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

## 3. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_chip_split.py` | O `offset` das divisões de 32 e 32, 48 e 16, 16 e 48 MiB, a sobreposição e a falta de `offset` no mesmo chip, `FLASH_CTRL` sobre a memória de instruções na SDRAM, `data` sem `flash` e com os outros tipos, `instructions` com os cinco, o `on_bus` de cada tipo, o `fetch`, as constantes do cabeçalho e a tabela de janelas do hospedeiro |
| `tests/test_memory_choice.py` | A seção `memory` e a opção `--memory` geram as 9 combinações válidas como 9 pacotes diferentes e recusam as 7 inválidas, as constantes e os parâmetros da simulação saem da escolha, e as regras da seção 2.2 falham com mensagem clara. |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

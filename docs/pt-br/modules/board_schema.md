# `board_schema`

Lê e confere os arquivos do catálogo de placas: o `board.yaml` e o `pins.yaml` de cada placa, a família do dispositivo e o chip de memória. Os campos novos do `platform.yaml` (a placa, o backend das memórias externas, os relógios, o console e os papéis de entrada e saída) passam pelo mesmo leitor. Cada dado mora num arquivo só, e este módulo é o único que sabe o esquema de cada um.

## 1. Onde ficam os arquivos

O catálogo é achado a partir da raiz do projeto. A pasta das placas, `boards/` na tabela abaixo, é `Platform/boards/` quando a raiz monta a base comum `Platform` como pasta, e `boards/` quando não monta. A mesma regra vale para a geração do projeto, para os blocos de GPIO e de display do `platform.yaml`, para a identificação de placas e para o `new-project`.

| Arquivo | Caminho | Esquema |
| :--- | :--- | :--- |
| Placa | `boards/<placa>/board.yaml` | Dispositivo, cadeia JTAG, capacidades, relógios, papéis de E/S, memórias e console |
| Pinos | `boards/<placa>/pins.yaml` | Pino, padrão de E/S, direção e selo de certeza de cada sinal |
| Família | `boards/families/<família>.yaml` | Unidade de lógica, PLL, bloco de memória de dados, Fmax medido por grau e calibração |
| Chip | `Memory/chips/<chip>.yaml` (`Platform/Memory/chips` quando a raiz tem só o Platform), ou `chips/<chip>.yaml` quando a raiz é o próprio Memory | Organização, tempos e teto de relógio |
| Modos de vídeo | `boards/video-modes.yaml` | Temporização e relógio de pixel de cada modo, compartilhados por todas as placas |

O nome dentro do arquivo é o nome do arquivo (ou da pasta, na placa), e um arquivo que diz outro nome é recusado.

## 2. Leitura e tipos

Cada campo é lido com o tipo esperado (texto, inteiro, número, booleano, mapa ou lista), e toda chave que o esquema não define é um erro, de modo que um nome errado de campo não passa em silêncio. O leitor junta todos os problemas de um arquivo antes de falhar, cada um com o caminho pontilhado do campo (`board de0-cv.jtag.chain[0].idcode must be 8 hexadecimal digits`).

O catálogo reaproveita o mecanismo `extends` dos arquivos de configuração. Um chip diz `extends: <chip>` e herda o chip nomeado, que o leitor procura na mesma pasta; os campos do chip que estende vencem os do herdado, com a mesma regra de mistura recursiva que os `config.yaml` usam. Um ciclo de `extends` é recusado. A plataforma também lê o `extends` pelo mesmo leitor de configuração.

Os registros com muitos campos guardam os campos em grupos congelados, e cada campo continua legível pelo nome plano. O `Family` tem `names`, `pll`, `ram`, `features`, `fmax_by_grade` e `calibration` (`family.logic_unit` lê `family.names.logic_unit`). O `Chip` tem `chip`, `kind`, `shape`, `timings`, `sectors` e `source`. O `Board` tem `identity`, `jtag`, `resources`, `clocks`, `offers` e `files`. O `PlatformBoardFields` tem `name`, `targets`, `memories`, `clocks`, `wiring`, `top` e `video`. O `PlatformVideo` tem `mode`, `framebuffer`, `porches`, `channel_bits` e `outside_manual`, e `PlatformVideo.of(width=..., fb_width=..., h_front_porch=...)` o monta pelos nomes planos do `io.video`. A leitura plana é feita pelo `Delegate` de `board_schema.delegate`, um atributo somente de leitura que não é campo do registro, de modo que `==`, `hash` e `repr` seguem os grupos.

## 3. Campos aceitos pela placa

Além dos campos do esquema do documento de arquitetura, o `board.yaml` aceita os campos que o pacote de placas usa.

| Campo | Significado |
| :--- | :--- |
| `target_level` | Nível de suporte alvo, de `N0` a `N4` |
| `console.default` | Console padrão, `jtag` |
| `jtag.cable_name` | Nome que o `jtagconfig` dá ao cabo |
| `jtag.usb[]` | IDs USB `vid:pid` do cabo, com `state` e o selo `confirmed` |
| `jtag.samd21`, `jtag.external_pads` | Descrições livres do cabo emulado e dos pads externos |
| `jtag.chain[].hps` | Dispositivo da cadeia que é o HPS; exatamente um item da cadeia é o FPGA |
| `jtag.chain[].confirmed` | `manual`, `repo`, `inferred` ou `measured` |
| `memories.<tipo>.signals` | Prefixo dos sinais no `pins.yaml`, ou lista de prefixos |

Os sinais de `io.<papel>` seguem a gramática do `pins.yaml`: `LEDR[9:0]` são os bits 0 a 9, e `HEX[5:0][6:0]` são os dígitos 0 a 5 (primeiro intervalo, índice no nome) com os segmentos 0 a 6 (segundo intervalo). Um sinal `NOME[i]` também acha o pino `NOMEi` do arquivo (`HSMC_CLKIN_N[1]` acha `HSMC_CLKIN_N1`).

| Papel | Pinos | Polaridade |
| :--- | :--- | :--- |
| `leds`, `switches`, `keys`, `display`, `video` | Os papéis básicos | `active` é obrigatório (menos no `video`) |
| `leds_green` | LEDs verdes (`LEDG[8:0]`) | `active` obrigatório |
| `gpio` | Cabeçalhos de uso geral (DE2-115 com `GPIO[35:0]`; DE0-CV com `GPIO_0[35:0]` e `GPIO_1[35:0]`) | Sem polaridade |
| `ex_io` | `EX_IO[6:0]` (DE2-115) | Sem polaridade |
| `hsmc` | Os 82 pinos `HSMC_*` (DE2-115) | Sem polaridade |
| `clock_extra` | `CLOCK2_50`, `CLOCK3_50`, `SMA_CLKIN` (entrada) e `SMA_CLKOUT` (saída) | Sem polaridade |

`signals` é um grupo ou uma lista de grupos, e os pinos do papel são numerados na ordem da lista (`GPIO_0` de 0 a 35, `GPIO_1` de 36 a 71). O campo opcional `bidirectional: true` (ou `direction: inout`) pede ao gerador do topo portas `inout`, e nos papéis sem polaridade `active` pode faltar (vale `high` e não é usado). Na plataforma os papéis `gpio`, `ex_io`, `hsmc`, `leds_green` e `clock_extra` só aceitam `need: optional`.


### 3.1. Papel `video` e catálogo de modos

O papel `video` entra nos papéis de E/S e é o único que não tem `active`.

| Campo de `io.video` | Regra |
| :--- | :--- |
| `kind` | `vga` ou `hdmi` |
| `channel_bits` | `4` ou `8`, os bits de cada canal de cor que a placa liga |
| `signals` | Prefixo dos sinais de vídeo no `pins.yaml` (`VGA` cita todo sinal que começa por `VGA_`) |
| `default_mode` | Modo usado quando a plataforma não pede nenhum; tem de constar em `modes` |
| `modes` | Modos que o manual da placa especifica, no formato `<largura>x<altura>@<hertz>` |

O catálogo `boards/video-modes.yaml` tem a chave `modes`, com um mapa do nome do modo para a temporização. O nome repete a área visível, e o leitor recusa um nome que discorda dela.

```yaml
modes:
  640x480:
    pixel_clock_mhz: 25
    source: manual do monitor VESA   # opcional
    horizontal: {visible: 640, front_porch: 16, sync: 96, back_porch: 48, total: 800, polarity: negative}
    vertical:   {visible: 480, front_porch: 10, sync: 2,  back_porch: 33, total: 525, polarity: negative}
```

Em cada eixo, `visible + front_porch + sync + back_porch` tem de ser igual a `total`, e `polarity` é `negative` ou `positive`, a polaridade do pulso de sincronismo. A resolução do modo de uma plataforma está em [board_video](board_video.md).

### 3.2. A seção `buses`

A seção `buses` do `board.yaml` diz, para cada papel de um periférico externo, que sinal do `pins.yaml` liga cada pino do periférico. A chave é o papel (a coluna "Papel da placa" da seção 9.6 de [memory_map](memory_map.md), menos o `video`, que continua em `io.video`) e o valor é um mapa, ou uma lista de mapas quando a placa tem mais de uma cópia do papel (os dois canais PS/2 da DE0-CV).

```yaml
buses:
  ps2:
    - {clk: PS2_CLK, dat: PS2_DAT}
    - {clk: PS2_CLK2, dat: PS2_DAT2}
  sd: {clk: SD_CLK, cmd: SD_CMD, dat: "SD_DAT[3:0]"}
  adc:
    - {chip: ltc2308, convst: ADC_CONVST, sck: ADC_SCK, sdi: ADC_SDI, sdo: ADC_SDO}
```

Um valor é um sinal (`SD_CLK`) ou um barramento (`SD_DAT[3:0]`) do `pins.yaml`. A ordem das cópias é a de `instance` em `peripherals`. A tabela mostra os pinos de cada papel, com a direção vista do topo da placa; o sufixo `?` marca o pino opcional.

| Papel | Pinos (direção) |
| :--- | :--- |
| `ps2` | `clk` e `dat` (inout) |
| `sd` | `clk` (out), `cmd` e `dat` (inout) |
| `ir` | `rxd` (in) |
| `lcd` | `data` (inout), `rs`, `rw`, `en`, `power` e `blon?` (out) |
| `usb` | `addr`, `cs_n`, `rd_n`, `wr_n` e `rst_n` (out), `data` (inout), `int`, `dreq?` (in), `dack?` (out) |
| `i2c` | `scl` e `sda` (inout) |
| `audio` | `xck`, `bclk`, `adclrck`, `daclrck` e `dacdat` (out), `adcdat` (in) |
| `eth` com `mode: mii` | `rx_clk`, `rxd`, `rx_dv`, `rx_er`, `tx_clk` e `int_n?` (in), `txd`, `tx_en`, `tx_er`, `mdc` e `rst_n` (out), `mdio` (inout) |
| `eth` com `mode: rgmii` | `rx_clk`, `rxd` (4 bits), `rx_dv` (RX_CTL) e `int_n?` (in), `gtx_clk`, `txd` (4 bits), `tx_en` (TX_CTL), `mdc` e `rst_n` (out), `mdio` (inout) |
| `hdmi` | `d`, `clk`, `de`, `hs` e `vs` (out), `int` (in), `scl` e `sda` (inout) |
| `hdmi_tmds` | `tmds` (vetor de três linhas) e `clk` (out), `hpd?` (in), a saída TMDS direta sem conversor, como a da Vidor; o `scl` e o `sda` do conector são uma cópia do papel `i2c` |
| `hdmi_audio` | `mclk`, `sclk`, `lrclk` e `i2s0` (out), as quatro linhas I2S do transmissor HDMI |
| `serial` | `rx` e `cts?` (in), `tx` e `rts?` (out) |
| `tv` | `data` e `clk27` (in), `reset_n` (out) |
| `adc` com `chip: adc128s022` | `cs_n`, `sclk` e `saddr` (out), `sdat` (in) |
| `adc` com `chip: ltc2308` | `convst`, `sck` e `sdi` (out), `sdo` (in) |
| `adc` com `chip: max10` | `clk10` (in), o pino `ADC_CLK_10` do PLL do conversor |
| `spi` | `sclk`, `mosi` e `cs_n` (out), `miso` (in) |
| `adxl345` | `cs_n` e `sclk` (out), `mosi` (inout), `miso?` e `int1?` (in) |
| `wifi` | `reset_n` (out), `gpio0` (inout), `ack` (in); o SPI com `sck?`, `copi?` e `cs_n?` (out) e `cipo?` (in); a UART com `rx?` e `cts?` (out) e `tx?` e `rts?` (in), as linhas do módulo NINA-W102 |
| `mipi` | `clk` (in) e `d` (in, um bit por lane), pares LVDS da câmera MIPI CSI-2 |

Um papel desconhecido, um pino que o papel não tem, um pino obrigatório ausente e um `chip` ausente ou fora do registro são problemas do arquivo, e o `check-boards` recusa todo sinal citado que o `pins.yaml` não tem.

### 3.3. A seção `connectors`

Os conectores `MIPI20` e `MICTOR38` entram na placa por uma adaptadora num cabeçalho de expansão. A chave é o conector e o valor é um grupo de sinais, ou uma lista de grupos quando mais de um cabeçalho o recebe. Cada grupo é um cabeçalho físico, e o `check-boards` recusa um sinal que o `pins.yaml` não tem.

```yaml
connectors:
  MIPI20: ["GPIO_0[35:0]", "GPIO_1[35:0]"]
```

## 4. Campos novos do `platform.yaml`

| Campo | Regra |
| :--- | :--- |
| `board`, `boards` | `auto` ou um nome de placa, e a lista de placas em que a plataforma é construída |
| `memory.instructions`, `memory.data` | O segmento de cada memória (`type`, `on_bus`, `latency`, `sector_bytes`, `fetch`), no formato da seção 7 de [memory_map](memory_map.md). `latency` só vale no tipo `emulated`, `sector_bytes` só em `instructions` emulada e `fetch` só em `data` na `sdram` |
| `clocks.core`, `clocks.fetch`, `clocks.mem` | `{mhz, phase_ps}`; o `core` é obrigatório e o `mem` é obrigatório com uma memória `flash`, `sdram` ou `sram`; `phase_ps` é opcional. Só o `mem` aceita também `cas_latency` (2 ou 3; sem o campo vale a 3 do controlador) e `pin_phase_ps` (fase do `DRAM_CLK` que substitui a da placa). A latência 2 exige `tck_cl2_ps` no chip e um período do `mem` não menor que ele |
| `console` | `jtag` (padrão) ou `pins` |
| `io.<papel>` | `{count, need}` com `need` igual a `required` ou `optional` |
| `io.video` | Todos os campos são opcionais. `width` e `height` (juntos), `aspect` (`4:3` ou `16:9`, entre aspas ou não), `refresh_hz`, `channel_bits` (`4` ou `8`), `fb_width` e `fb_height` (juntos), `pixel_format` (`indexed`, o padrão, ou `direct`), `scale`, `scale_y` (razão vertical `NUM/DEN` irredutível, como `12/5`, com `NUM` até 15 e `DEN` até 7), `h_front_porch`, `h_back_porch`, `v_front_porch` e `v_back_porch` (inteiros que trocam os porches do modo; escrito um só, o outro do mesmo eixo recebe o que mantém o total, e uma soma que altera o total é erro) e `outside_manual`. Escrever `io.video` vazio, ou listar o periférico `VIDEO`, pede o modo padrão da placa |
| `debug_pins` | O sinal do `pins.yaml` de cada sinal de depuração e de trace, na seção 4.1 |
| `top` | Componente, ou lista de componentes, cujo fecho de `requires` reúne os `needs` do validador |

Os campos do mapa (memórias, periféricos, núcleo) são lidos e conferidos pelo módulo `memory_map`.

### 4.1. A seção `debug_pins`

```yaml
debug_pins:
  jtag: {tck: "GPIO_0[0]", tms: "GPIO_0[1]", tdi: "GPIO_0[2]", tdo: "GPIO_0[3]"}
  trace: {clk: "GPIO_0[4]", data: "GPIO_0[8:5]"}
```

`jtag` aceita também `trst_n`. `data` vai do bit 0 em diante, como grupo ou lista, e `aux` nomeia até dois sinais para os pinos 18 e 20 do `MIPI20`.

## 5. Conferência do catálogo

O comando `check-boards` lê todo o catálogo e confere cada arquivo contra o esquema e contra os outros. A placa nomeia uma família e chips que existem, e todo sinal que ela cita (relógio, reset, grupos de E/S, UART e prefixos das memórias) existe no `pins.yaml`. Um pino usado por dois sinais precisa estar em `conflicts`.

## 6. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_board_schema.py::test_a_chip_extends_another_by_name` | O chip que estende mantém o que não diz e sobrescreve o resto |
| `tests/test_board_schema.py::test_a_chip_extends_loop_is_refused` | Um ciclo de `extends` falha |
| `tests/test_board_schema.py::test_a_chip_file_must_carry_its_own_name` | O nome do arquivo e o do chip coincidem |
| `tests/test_board_schema_groups.py::test_a_family_answers_to_the_flat_names_of_its_groups` | Cada campo de um grupo da família lê-se pelo nome plano |
| `tests/test_board_schema_groups.py::test_a_delegate_read_from_the_class_is_the_delegate` | O atributo plano não é campo do registro |
| `tests/test_board_schema_groups.py::test_a_video_request_built_from_flat_names_groups_them` | `PlatformVideo.of` põe cada nome plano no seu grupo |
| `tests/test_board_schema.py::test_unknown_names_list_what_exists` | Placa, família e chip ausentes dizem o que existe |
| `tests/test_board_schema.py::test_the_catalog_reads_a_board_with_its_pins` | Placa, família e pinos carregam juntos |
| `tests/test_board_schema.py::test_chip_problems_are_all_reported` | Todos os campos errados do chip aparecem de uma vez |
| `tests/test_board_schema.py::test_an_sdram_chip_needs_its_organization` | Bancos e bits de endereço são obrigatórios na SDRAM |
| `tests/test_board_schema.py::test_family_types_are_checked` | Tipo errado e faixa de VCO invertida são recusados |
| `tests/test_board_schema.py::test_a_board_must_name_exactly_one_fpga` | A cadeia tem exatamente um FPGA |
| `tests/test_board_schema.py::test_a_board_accepts_the_fields_of_the_boards_package` | Os campos do pacote de placas são aceitos |
| `tests/test_board_schema.py::test_a_board_rejects_a_wrong_idcode_and_unknown_key` | IDCODE malformado e chave desconhecida |
| `tests/test_board_schema.py::test_pins_signals_and_conflicts` | O selo de certeza do pino é conferido e `conflicts` é aceito |
| `tests/test_io_roles.py` | Os papéis de uso geral: vários grupos de sinais, `bidirectional` e `direction: inout`, `active` opcional, a contagem por papel, `need: optional` na plataforma, o nome plano de pino e as portas `inout` em ordem de lista. |
| `tests/test_board_schema.py::test_signal_groups_expand_as_the_format_says` | Expansão de barramentos e de barramentos de barramentos |
| `tests/test_board_schema.py::test_platform_fields_are_read_and_typed` | Os campos novos da plataforma carregam |
| `tests/test_board_schema.py::test_platform_field_problems` | Cada uso inválido dos campos novos é um problema tipado |
| `tests/test_board_schema.py::test_platform_extends_is_resolved_by_the_config_reader` | Uma variante de plataforma só diz o que muda |
| `tests/test_board_video.py` | O papel `video`, o catálogo de modos e o pedido de vídeo da plataforma |

## 7. Uso

```bash
uv run riscv-tools --root <Insper-RISC-V> check-boards
```

Não precisa de `--config`.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

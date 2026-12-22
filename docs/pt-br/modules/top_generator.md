# `top_generator`

Gera o topo fino da placa, que só liga o PLL, o SoC, um backend por região e o anel de pinos.

## 1. Função

O topo gerado não tem lógica além do reset. Ele liga, nesta ordem, as portas da placa, o PLL (módulo Verilog, instanciado por componente), a instância da entidade `soc`, a boot memory, os papéis de E/S, o console e um backend por região externa, com o anel de pinos de três estados.

Os backends da memória NOR e da flash ficam em `nor_flash.py`, separados do `core.py`.

## 2. Conteúdo

| Parte | Origem |
| :--- | :--- |
| Generics `HPM_COUNTERS` e `HPM_WIDTH` | Presentes quando o perfil tem Zihpm, repassados ao SoC |
| Reset | Reset do usuário normalizado para ativo em `'1'`, reset do SoC liberado dois ciclos de `core` depois do PLL travar |
| Generics do SoC | Constantes do pacote do mapa (`generate.vhdl.package`), entre elas `periph_count`, `periph_bases` e `periph_masks` (as tabelas `PERIPH_*`), convertidas para o tipo de vetor de endereços do pacote do interconector, `strict_periph` e um `<periférico>_index` (`clint_index`, `plic_index`, `uart_jtag_index`, `flash_ctrl_index` e assim por diante) para cada periférico que a plataforma lista, lido do `<NOME>_INDEX`, de modo que o topo não fixa número de periférico; com temporizadores (`kind: timer`), `timer_indices => TIMER_INDICES` e `timer_irq_ids => TIMER_IRQ_IDS`, uma instância no SoC por linha; um `<periférico>_irq_id => IRQ_<NOME>` (`uart_pins`, `uart_jtag`, `switches`, `keys` e `flash`) para cada fonte que `interrupts.sources` lista, só quando o SoC do projeto declara o generic; com PLIC, `plic_n_sources` recebe o maior identificador com piso de 6, o mínimo do SoC; sem PLIC na plataforma, os generics de PLIC e CLINT levam os valores padrão do SoC, de modo que o topo nunca lê constantes que o pacote não tem; os generics de extensão de ISA não são passados, o SoC os lê do `config_pkg` da plataforma |
| Polaridade | Generics `switches_active_low`, `keys_active_low` e `display_active_low` do SoC; chaves e botões são portas `inout` ligadas direto aos pinos do GPIO ; `soc_switches` e `soc_keys` só são verdadeiros quando a plataforma mapeia `SWITCHES` e `KEYS` como periférico; `switches_width` e `keys_width` levam o número de pinos da placa com ou sem o mapeamento; `soc_display` segue a mesma regra, e sem `DISPLAY` em `peripherals` os segmentos ficam apagados e o nó Virtual JTAG do display não é instanciado |
| Ligações de cada entidade | Um módulo próprio, `wiring`, escreve os sinais locais, o `port map` e o `'Z'` de cada periférico externo |
| Pinos de expansão | O banco `gpio` liga vetores e portas de um bit; um pino só de entrada chega por um sinal local, e o generic `pin_dirs` o fixa como entrada |
| Blocos de LEDs, chaves, botões e display | Um bloco `gpio` com `role` de um papel de E/S, ou um `seg_display`, traz os pinos do papel mesmo sem ele em `io`, e vira uma instância no barramento dos periféricos externos (`gpio` ou `seg_display` do Peripherals). O SoC deixa de dirigir esses pinos, um papel tem um só bloco e o lado Virtual JTAG do `seg_display` fica parado |
| Sinais locais dos periféricos externos | Levam o nome do periférico; quando um deles repetiria o nome de uma porta, sem distinguir maiúsculas, o prefixo ganha `_local` |
| I2C do `hdmi` | O SCL só é dirigido, pois o transmissor não tem a entrada de leitura dele |
| Backend `emulado` da memória de instruções | `flash_chip` (latências de `latency` do segmento `instructions`), `flash` de duas portas, `flash_loader` e `flash_jtag_shell`; o carregador segura o SoC em reset enquanto escreve |
| Atualização de programa | Com o periférico `FLASH_CTRL`, o SoC leva o controlador (`soc_flash_ctrl`) e o backend da memória de instruções acrescenta o `flash_cmd_port` na porta B do armazenamento, que o carregador toma com o núcleo parado, e devolve a região regravada ao SoC para derrubar as linhas das caches |
| Cortes de caminho crítico | O topo liga `registered_irqs`, `fast_mem_l1i_select` (com o relógio de busca definido e cache de instruções), `early_fetch_addr` (quando o relógio de busca tem a frequência e a fase de `core`) e a página do topo da memória de dados fora da cache de dados (`DATA_LAST_PAGE`, só com a cache de dados), os mesmos cortes do topo escrito à mão; sem cache de instruções o `early_fetch_addr` vale para a BOOT_MEMORY |
| Backend `emulado` da memória de dados | `onchip_ram_port` sobre o bloco `ram`, com a latência pedida; com `fetch`, um `ram_port_arbiter` junta as portas de dados e de instruções |
| Instruções dentro do núcleo | Com o segmento `instructions` lido direto (`on_bus: false`), o `flash` de duas portas ligado às portas diretas do SoC, iniciado pelo bitstream, e o `flash_loader` com o `flash_jtag_shell`, que toma a porta de dado com o núcleo parado |
| Dados dentro do núcleo | Com o segmento `data` lido direto (`on_bus: false`), o bloco `ram` ligado à porta da memória de dados do SoC, no relógio do núcleo |
| Backend `dispositivo/sdram` | Um controlador só para as duas regiões (seção 2.1): `sdram_arbiter`, `sdram_dbg_master`, `sdram_jtag_shell`, `sdram_ctrl` e um `tristate_buffer_1bit` por bit do dado em um `generate`; a ponte de dados existe quando a memória de dados está na SDRAM e a ponte de instruções quando a de instruções está, ou quando a de dados tem `fetch`; a largura de 16 ou 32 bits e os bits de linha, coluna e banco vêm do chip e de `memories.sdram.chips` |
| Backend `dispositivo/nor` | `nor_flash_ctrl` de 8 bits com leitura em página e os comandos da atualização de programa, que ficam em zero sem o `FLASH_CTRL`, e o anel de pinos da FLASH NOR |
| Backend `dispositivo/sram` | O subsistema da seção 2.4 |

### 2.1. A SDRAM compartilhada

Com as memórias de instruções e de dados na SDRAM a memória é um chip só, e o topo instancia um `sdram_ctrl`, um `sdram_arbiter` e um conjunto de pinos `DRAM_*`. Os pedidos chegam por três mestres do árbitro.

| Mestre | Origem | Existe quando |
| :--- | :--- | :--- |
| A | Porta de dados do SoC, pela ponte de dados | A memória de dados é `sdram` |
| I | Face da memória de instruções e, com `fetch`, a face de busca da memória de dados, pela ponte de instruções | A memória de instruções é `sdram`, ou a de dados é `sdram` com `fetch` |
| B | Depuração pela JTAG | Sempre |

Com as instruções na SDRAM e o `fetch` ligados, um `flash_arbiter` junta as duas origens antes da ponte de instruções, um pedido por vez e em rodízio. Sem o mestre I o topo o deixa sem pedidos. O endereço de cada origem passa pelo `offset` da região (seção 2.4 de [`memory_choice`](memory_choice.md)) antes de entrar na ponte, por uma constante nos bits altos ou por um somador de constante, e uma região sem `offset` mantém o endereço do SoC. As asserções de elaboração conferem que a região cabe no chip.

Com a memória de instruções na SDRAM o topo também liga a saída `o_core_hold` do `sdram_dbg_master`, leva o nível ao relógio do núcleo por dois flip-flops e o soma ao reset do SoC, para a JTAG escrever nela com o núcleo preso. O reset do controlador depende só do travamento do PLL, e o botão de reset da placa reinicia apenas o núcleo, então o conteúdo da SDRAM sobrevive a ele. Essa plataforma não tem `FLASH_CTRL` nem a linha do PLIC dele, e o topo não instancia `flash_cmd_port`, `flash_loader` nem o armazenamento da memória de instruções emulada.

A memória de instruções é uma escolha da plataforma entre cinco opções que coexistem com a memória de dados em qualquer uma das combinações.

| Opção | `instructions.type` | `on_bus` | Backend |
| :--- | :--- | :--- | :--- |
| a | `onchip` | `false` | Blocos do FPGA lidos direto da porta da CPU |
| b | `emulated` | `true` | `flash_chip` e `flash` com a latência pedida |
| c | `sdram` | `true` | Janela do chip de SDRAM desta seção |
| d | `flash` | `true` | `nor_flash_ctrl`, o chip NOR da placa |
| e | `sram` | `true` | `sram_ctrl` com o carregador da seção 2.4; sem a cache a face entrega o dado um ciclo depois do chip |

### 2.2. Várias memórias de instrução

Com várias memórias em `instructions` (seção 2.6 de [`memory_choice`](memory_choice.md)), a porta de instruções do SoC vai ao `mem_range_decoder` do Memory, com a janela da cache, o começo da primeira memória do barramento, o tamanho de cada uma em KiB e `late_rdata` verdadeiro só na SDRAM com a cache de instruções. Com buracos entre as memórias, fora da ordem dos endereços, ou com a primeira do barramento depois do fim da janela direta, o topo também passa o começo de cada uma em `bases_kib` e atrasa em 3 ciclos a resposta fora de faixa (`hole_wait`), porque as caches copiam a linha nos quatro ciclos seguintes ao avanço e um zero imediato chegaria no meio da cópia. Cada memória do barramento fica numa face própria do decodificador, com o backend abaixo.

| Memória | Backend | Endereço que recebe |
| :--- | :--- | :--- |
| Emulada em primeiro | O da memória de instruções emulada única, com o armazenamento do tamanho dela | O do mapa |
| Emulada depois | `flash_chip` sobre um `block_ram` só de leitura, iniciado por `init_flash<posição>.mif` | O deslocamento dentro dela |
| `flash` (NOR) | `nor_flash_ctrl` | O deslocamento dentro dela; sem `FLASH_CTRL`, ou depois da primeira do barramento, a face de comandos fica em zero |
| `sdram` | O da SDRAM, que também atende a memória de dados quando as duas dividem o chip | O do mapa ou o do `offset` |

O reset do SoC soma o pedido do carregador da memória de instruções emulada e o da depuração da SDRAM. Um chip que a placa não tem como ligar é um erro, porque a faixa dele ficaria sem resposta. O SoC e o núcleo não mudam.

### 2.3. Várias memórias de dados

Com várias memórias em `data` (seção 2.8 de [`memory_choice`](memory_choice.md)), a porta da memória de dados do SoC vai a um `mem_range_decoder` do Memory, com escrita, e a de instruções a outro, só de leitura, que existe com `fetch`. Os dois têm `late_rdata` verdadeiro em todas as faixas e `late_outside`, porque todo chip da memória de dados só troca o dado lido na borda do avanço. Cada memória recebe o endereço menos o começo da própria faixa. Com buracos entre as memórias, ou fora da ordem dos endereços, o topo também passa o começo de cada faixa em `bases_kib` e atrasa em 3 ciclos a resposta fora de faixa (`hole_wait`), como no lado de instruções; o buraco lê zero e descarta a escrita. Sem buracos e em ordem, os dois decodificadores mantêm os generics que sempre tiveram.

| Memória | Ligação aos decodificadores |
| :--- | :--- |
| `sdram` | Uma ponte para os dados e outra para as instruções, no árbitro da SDRAM, que também atende a memória de instruções quando as duas dividem o chip |
| `sram` | O subsistema da seção 2.4 |
| Emulada e `onchip` | `ram_port_arbiter`, `onchip_ram_port` e um `block_ram` próprio; a `onchip` não tem espera |

Sem `fetch`, a porta de instruções da memória de dados fica sem resposta e o árbitro de cada chip de uma porta atende só os dados. O SoC e o núcleo não mudam.

### 2.4. A SRAM com o carregador

Toda SRAM, guarde instruções, dados ou os dois, tem um subsistema próprio no topo, também quando é a única memória de dados.

| Estágio | O que faz |
| :--- | :--- |
| `flash_arbiter` | Junta a busca na memória de instruções e a busca na memória de dados, quando as duas usam o chip |
| `ram_port_arbiter` | Junta os dados e a leitura de instruções |
| `ram_dbg_port` | Põe o hospedeiro na frente do chip |
| `sram_ctrl` | Comanda os pinos |

O hospedeiro usa a casca JTAG e o mestre de depuração da SDRAM, no índice de instância 4 (o da SDRAM é o 3). O controlador, a porta e o mestre só saem do reset com o travamento do PLL, e o pedido de parada do mestre soma-se ao reset do SoC quando o chip guarda instruções. Cada memória emulada de dados entre várias é uma instância do editor de memória, de nome `RM<posição>`.

### 2.5. A primeira memória de instruções dentro do núcleo

Com a primeira memória dentro do núcleo (seção 2.7 de [`memory_choice`](memory_choice.md)), ela não é escrava do decodificador. O topo dá a ela um bloco de duas portas, a de busca no relógio de busca e a de dado no do núcleo, com o carregador da JTAG, e junta a saída dele à do bloco do boot por um seletor registrado na borda do endereço. O SoC recebe os dois como uma só BOOT_MEMORY de $W$ bytes.

Sem a cache de instruções, a ponte de instruções da SDRAM leva `early_rdata`, que mostra a palavra lida já no ciclo do `ready`, onde a busca sem cache a toma.

A busca sem cache toma o dado no ciclo do `ready`. A SRAM, a memória de dados emulada e o decodificador de faixas só trocam o dado na borda do avanço, então, com `fetch` e os dados em várias memórias, na SRAM ou emulada, um registro entre o SoC e a porta de instruções da memória de dados avança a memória e entrega o dado no ciclo seguinte. A face de instruções na SRAM faz o mesmo.

### 2.6. As memórias em lógica

Com `storage: lut` o armazenamento passa a ser a memória em lógica do Memory, que a geração do projeto acrescenta às fontes. Vale na memória `emulated`, que mantém o modelo de latência, o carregador e as ligações, na memória `onchip` dentro do núcleo, de instruções ou de dados, e na BOOT_MEMORY.

| Memória | Armazenamento | Famílias | Conteúdo |
| :--- | :--- | :--- | :--- |
| Primeira de instruções (`emulated` ou `onchip`) | `lut_flash`: duas leituras e escrita pela porta do carregador | Com MLAB (Cyclone V) | Bitstream e JTAG |
| Primeira de instruções, sem MLAB | `lut_flash`: duas ROMs, uma por porta de leitura | Cyclone IV E e MAX 10 | Só o bitstream |
| Outras de instruções | memória de instruções em tabelas de consulta | Todas | Bitstream |
| BOOT_MEMORY | memória de instruções em tabelas de consulta | Todas | Bitstream |
| Dados (`emulated` ou `onchip`) | Uma porta com habilita de byte, em MLAB ou em registradores | Todas | Nasce zerada |

Sem MLAB os registradores não recebem o conteúdo de um arquivo, então a primeira memória são duas ROMs e o carregador da JTAG não a regrava. O programa muda gerando o bitstream de novo, e a V29 avisa. A memória de dados em lógica não é alcançada pela JTAG, então a configuração da plataforma leva `memory.data_storage` e o [ram_target](ram_target.md) recusa o acesso. Em todos os casos a capacidade é pequena, e o limite físico é o do `fit` (V11 e V12).

### 2.7. O topo ASIC

Uma plataforma de alvo `asic` não tem placa, e o topo dela liga só o SoC, a BOOT_MEMORY, a memória de instruções, a memória de dados e os pinos ([asic.md](asic.md)). Os generics do SoC que não dependem de pinos são os mesmos do topo de placa, menos a seleção rápida da cache de instruções, que o ASIC não tem.

### 2.8. Depuração e trace

A porta `i_nmi` do `soc` (`Smrnmi`) fica ligada a `'0'`, porque nenhum papel de placa gera NMI, e a ligação não cria pino na FPGA.

Cada chave de `debug_pins` vira uma porta do topo, ligada ao `soc`. Os sinais de `aux` não têm porta.

| Chave | Porta do topo |
| :--- | :--- |
| `jtag.tck`, `jtag.tms`, `jtag.tdi`, `jtag.tdo` e `jtag.trst_n` | `DBG_TCK`, `DBG_TMS`, `DBG_TDI`, `DBG_TDO` e `DBG_TRST_N` |
| `trace.clk` e `trace.data` | `TRC_CLK` e `TRC_DATA` |

As janelas `TRACE_ENCODER`, `TRACE_FUNNEL`, `TRACE_RAM`, `TRACE_PIB` e `TRACE_ATB` de `peripherals` chegam ao `soc` pelos índices do pacote do mapa.

Com `DBG_JTAG` em `VIRTUAL`, o topo instancia um nó Virtual JTAG de índice 5 para o transporte JTAG do módulo de depuração. Um adaptador do OpenOCD para essa placa usa o mesmo índice.

## 3. O que o topo não liga

Um backend sem entidade (`flash-interna` e `serial`) não gera instância: o topo avisa e deixa a região parada. O SoC não exporta o papel de LEDs: os pinos de LED ficam no nível apagado, menos o primeiro, que, quando a plataforma mapeia o `DISPLAY`, acende com a bandeira de falha que o hospedeiro grava no display (nó Virtual JTAG de índice 2). O texto de cada backend fica em `templates/`, com os nomes e as portas reais das entidades do Memory.

### 3.1. Vídeo

Quando a plataforma pede vídeo, o `TopSpec` carrega o `VideoPlan` e `video_generics` escreve os generics de temporização, de largura de canal e de framebuffer ([board_video](board_video.md)). O topo liga ao periférico `video` (seção 3.2) os generics da entidade (`fb_width`, `fb_height`, `channel_bits`, `pixel_format`, `scale` e a temporização), o plano de relógios ganha a saída `pixel` do PLL e o sinal `clk_pixel`, e o mapa de generics do SoC não recebe os generics do plano.

### 3.2. Periféricos externos

Cada entrada de `peripherals` com um `kind` externo (seção 4.6 de [memory_map](memory_map.md)) vira uma instância da entidade do `Peripherals`, com o rótulo `inst_<nome>`, ligada aos pinos do papel da placa e a um barramento externo do SoC. Sem periférico externo o topo não ganha nada, e um periférico omitido pela placa (`need: optional`) fica com a leitura e a interrupção zeradas.

O contrato com o SoC é o seguinte.

| Item | Conteúdo |
| :--- | :--- |
| Generics | `ext_indices => EXT_INDICES`, `ext_irq_ids => EXT_IRQ_IDS` (as tabelas do pacote do mapa) e `ext_addr_width`, a maior largura de endereço de palavra entre as entidades |
| Portas de saída | `o_ext_addr`, `o_ext_wdata`, `o_ext_byteena`, `o_ext_we` e `o_ext_re`, esta e a anterior com um bit por periférico |
| Portas de entrada | `i_ext_rdata` (32 bits por periférico) e `i_ext_irq` (um bit por periférico) |
| Posição | `<NOME>_EXT_POS`, do pacote do mapa, escolhe a fatia de cada periférico |

A instância liga `i_clk` ao relógio do núcleo e `i_rst` ao reset do SoC, e os generics de frequência recebem o relógio do núcleo em hertz. Os campos do kind (por exemplo `phy_addr`, `cs_count`, `three_wire`, `opt_flow_control`, `sample_rate`) viram generics com o mesmo nome do campo, e só os campos escritos na plataforma entram no `generic map`. Os tipos dos campos e o literal de cada um estão na seção 4.7 de [memory_map](memory_map.md).

| Entidade | Pinos |
| :--- | :--- |
| `ps2_keyboard`, `ps2_mouse_top` | `clk` e `dat` direto nas portas `inout` |
| `sd_spi` | MOSI em `cmd`, MISO em `dat(0)`, CS em `dat(3)`, e os outros bits de `dat` em `'Z'` |
| `sd_native` | `cmd` e cada bit de `dat` saem por `'Z'` com a habilitação da entidade |
| `eth_rgmii_mac` | `i_tx_clk` recebe `clk_eth_tx` e `i_tx_clk_dly` recebe `clk_eth_tx_dly` (ou `clk_eth_tx` com `shifted_txc` falso); `GTX_CLK`, `TXD` e `TX_CTL` saem direto, `RXC`, `RXD` e `RX_CTL` entram direto, e o MDIO sai com habilitação |
| `lcd`, `usb_bridge`, `eth` (MDIO), `hdmi_tx` (I2C), `adxl345` (`mosi`) | Saída com habilitação: `'Z'` quando desabilitada, e um sinal de volta com a leitura do pino |
| `video` | Cores, `HS`, `VS`, `BLANK_N` e `SYNC_N` direto, os dois últimos quando a placa os tem. O pino `clk` do DAC (`VGA_CLK` da DE2-115) recebe o `clk_pixel` invertido, que sobe no meio da janela de cada dado |
| `i2c_master` | Open drain: `'0'` quando a entidade pede baixo, senão `'Z'` |
| `audio` | O FPGA é o mestre dos relógios do codec, e as entradas `i_bclk`, `i_adclrck` e `i_daclrck` ficam em `'0'` |
| `hdmi_audio` | Quatro linhas de saída (`o_mclk`, `o_sclk`, `o_lrclk`, `o_i2s0`), com a entidade como mestre I2S |
| `uart` | `rx` e `tx` direto; sem o pino `cts` a entrada fica em `'0'`, e sem `rts` a saída fica aberta |
| `usb_bridge` | `dreq` e `dack` opcionais: sem eles `i_otg_dreq` fica em `'0'` e `o_otg_dack` aberto |
| `adc128s022`, `ltc2308`, `ir_receiver`, `tv`, `spi` | Direto; o `cs_n` do `spi` é fatiado na largura da porta da placa |
| `wifi` | O `gpio0` sai por `'Z'` com a habilitação da entidade, sem leitura de volta. Os pinos do SPI e da UART são opcionais: sem pino, uma saída fica aberta e uma entrada fica no nível de repouso (`cipo` e `rts` em `'0'`, `tx` em `'1'`) |
| `hdmi_tmds_tx` | `tmds` vai ao `o_tmds_d` (três pares, lado positivo) e `clk` ao `o_tmds_clk`; o lado negativo vem da atribuição de pino diferencial. Sem o pino `hpd` a entrada `i_hpd` fica em `'0'`, monitor ausente. A entidade não tem DDC, e o `scl` e o `sda` do conector são ligados por um periférico `i2c` à parte, na cópia do papel `i2c` que o campo `instance` aponta |
| `mipi` | O topo instancia o registrador DDR de entrada entre os pinos LVDS e a entidade: `clk` vai ao `i_mipi_clk` e ao relógio do registrador, e `d` ao dado dele, que entrega a cada lane o bit mais antigo (`i_mipi_early`) e o mais novo (`i_mipi_late`) do par. O generic `lanes` é a largura do pino `d` |

O `video` e o `hdmi_tx` recebem o `i_pixel_clk` do sinal `clk_pixel`, declarado quando o plano de relógios tem a saída `pixel`; sem ela (nenhuma fonte dá a frequência) a instância fica fora com um aviso. O `hdmi_tmds_tx` recebe também o `i_serial_clk` do sinal `clk_pixel_x5`, o relógio de cinco vezes o de pixel que o plano produz quando um periférico o pede; sem o `pixel_x5` a instância fica fora com um aviso. O `max10_adc_shell` liga `i_adc_clk_10` ao pino `clk10` (`ADC_CLK_10`), e o IP do núcleo entra no projeto pelo [board_generate](board_generate.md). Os generics de tempo do `ps2_keyboard` e do `ps2_mouse_top` (`filter_cycles`, `inhibit_cycles`, `timeout_cycles` e, no mouse, `init_timeout_cycles` e `packet_timeout_cycles`) contam ciclos e têm o padrão de um relógio de 50 MHz, então o topo os reescreve para o relógio do núcleo, arredondando para cima.

## 4. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_board_generate.py` | Conteúdo do topo da DE0-CV, latências, anel de pinos, polaridade e sintaxe aceita pelo GHDL |
| `tests/test_top_generics_and_clocks.py` | A conversão das tabelas de janelas, o piso de 6 fontes do PLIC, chaves e botões só com janela e o nó do relógio fundido do PLL |
| `tests/test_sdram_split_top.py` | Um controlador para as memórias de instruções e de dados nas divisões de 32 e 32, 48 e 16, 16 e 48 MiB, o `hold`, o reset, o `fetch` e as opções a, b, c e d da memória de instruções |
| `tests/test_board_video_generate.py` | Os generics de vídeo chegam ao `TopSpec` sem alterar o topo |
| `tests/test_top_without_cache.py` | Sem cada cache os generics dela saem do topo, o relógio de busca alinhado vale sem a cache e a NOR sem `FLASH_CTRL` tem os comandos em zero |
| `tests/test_flash_storage.py` | O armazenamento da memória de instruções acompanha o tamanho dela, e o topo desconta a origem dos endereços só quando ela existe |
| `tests/test_video_clocks.py` | O relógio de pixel e o relógio invertido no pino do DAC |
| `tests/test_external_top.py` | A instância e os pinos de cada kind externo, o open drain, o `'Z'` e o que fica fora do topo, os pinos de repouso do `wifi`, o registrador DDR e o `lanes` da `mipi`, a saída `hdmi_tmds` com o `hpd`, o relógio serial e o DDC à parte, e as restrições do `.sdc` dos três |
| `tests/test_eth_rgmii.py` | A instância do MAC RGMII, os dois relógios do PLL e o `.sdc` do Ethernet |
| `tests/test_data_memories.py` | Os limites de várias memórias de dados, os dois decodificadores, os árbitros e as pontes no topo, as janelas e a recusa do acesso do hospedeiro |
| `tests/test_data_free_base.py` | A base livre das memórias de dados, a ordem livre, o buraco no decodificador, o specs e o cabeçalho das memórias soltas, o projeto contíguo sem chaves novas e o mapa de `platform show` |
| `tests/test_sram_memories.py` | O subsistema da SRAM, a divisão do chip, o acesso do hospedeiro, a gravação do programa e o `memory_support` |
| `tests/test_instruction_memories.py` | Os limites de várias memórias de instrução, o decodificador e as faces no topo, as janelas, o cabimento e as imagens |
| `tests/test_onchip_first.py` | A primeira memória dentro do núcleo: a janela direta, os pacotes, o topo, o controlador de FLASH e a SDRAM sem cache |
| `tests/test_io_blocks.py` | Os blocos de LEDs, chaves, botões e display chegam aos pinos sem o papel em `io` |
| `tests/test_debug_wiring.py` | O JTAG, o trace e as janelas de trace vão do `platform.yaml` ao topo |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

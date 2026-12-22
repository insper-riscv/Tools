# `board_check`

Confere o que uma plataforma exige contra o que as placas dela oferecem. A plataforma declara o que precisa (regiões, backends, relógios, console, papéis de E/S) e a placa declara o que tem. O módulo deriva os dois lados, compara, e cada diferença é uma mensagem de erro (`E`) ou de aviso (`W`) com um código de regra. Os arquivos que ele lê são os de [board_schema](board_schema.md).

## 1. Onde roda

A conferência roda dentro do `check-memory-map`, junto com a conferência do mapa, e não no `platform sync`. Uma plataforma que não escreve `board` nem `boards` não é conferida, de modo que as plataformas anteriores ao catálogo continuam passando. Com `board: auto` e sem `boards`, a placa só se conhece em tempo de execução e nada é conferido aqui.

Um erro faz o comando sair com status 1, e um aviso é só impresso. A opção `--accept-inferred-pins` libera o uso de um pino que o `pins.yaml` marca como `inferred`.

## 2. De onde vêm `requires` e `provides`

Os dois lados são calculados e nunca escritos. O `requires` reúne o que o `platform.yaml` pede e a união das chaves `needs` dos componentes do fecho do topo. O `provides` vem do `board.yaml`, do chip do catálogo e do `pins.yaml`.

A chave `needs` mora ao lado de `sources` e `requires` no `paths.yaml` do repositório dono do componente, com os tipos `block_ram`, `sdram`, `sram`, `nor`, `onchip_flash`, `serial_flash` e `vjtag`. O `sources` e este módulo percorrem o fecho com o mesmo código, então não existe segundo formato nem segundo grafo; o campo `top` da plataforma escolhe o ponto de partida.

## 3. Regras

| Regra | Nível | O que confere |
| :--- | :--- | :--- |
| V1 | E | A placa, a família e os chips existem e os arquivos seguem o esquema |
| V2 | E | Todo tipo de `needs` está na placa, e a soma das regiões de um dispositivo cabe nele |
| V3 | E | O dispositivo de um backend `dispositivo` existe na placa |
| V4 | E | O console `pins` exige `console.uart` |
| V5 | E | Papel `required` ausente ou com menos unidades |
| V6 | W | Papel `optional` ausente ou com menos unidades; o periférico é omitido |
| V7 | E | Relógio acima da faixa do PLL da família ou do teto do chip |
| V8 | W | Relógio do núcleo acima do Fmax medido da família e do grau |
| V9 | E | Banca da memória de instruções fora do múltiplo do setor, contado a partir do início da região |
| V10 | E | Região maior que a capacidade do dispositivo, ou cujo `offset` mais o tamanho passa do fim do chip |
| V15 | E | Mais saídas de PLL (relógios distintos, inclusive os do Ethernet RGMII e do vídeo, mais o relógio da SDRAM) que o PLL da família tem, ou placa sem PLL |
| V16 | E | Pino `inferred` em uso sem `--accept-inferred-pins` |
| V17 | E | A cadeia JTAG lida do cabo não é a da placa |
| V11 | E ou W | Blocos de memória de dados que as memórias emuladas e as caches pedem, acima da capacidade (E) ou acima de 85 % dela (W) |
| V12 | E | Lógica estimada acima da capacidade, só em família com erro máximo de validação até 10 % |
| V13 | W | Lógica estimada entre 85 % e 100 % da capacidade |
| V18 | W | Família sem arquivo de calibração, ou capacidade `null` na placa, ou coeficiente `null` de um termo do perfil |
| V19 | E | Largura do barramento que o backend não sabe fatiar |
| V20 | E ou W | Pedido de vídeo que a placa não atende (modo ausente do catálogo, proporção que não bate com o tamanho, modo fora de `modes` sem `outside_manual`, mais bits por canal que a placa, framebuffer maior que a área visível, placa sem `io.video`), ou aviso de um modo fora do manual marcado com `outside_manual` |
| V21 | E | Relógio de pixel do modo que o PLL da placa não gera junto com os relógios da plataforma |
| V22 | E | Framebuffer que não cabe nos blocos de memória livres |
| V23 | E ou W | Periférico externo que a placa não atende (papel, cópia ou chip ausente em `buses`); erro se `need` é `required`, aviso e periférico omitido se é `optional` |
| V24 | E | Pino que a entidade pede e o papel da placa não liga (`gtx_clk` do RGMII, `miso` do `adxl345` com `three_wire` falso, `lanes` da `mipi` diferente da largura do pino `d`, ou pino `tmds` do `hdmi_tmds` com largura diferente de três) |
| V25 | E | Sinal da placa que dois periféricos ligam (o par `I2C_SCLK` e `I2C_SDAT` da DE0-Nano na EEPROM e no ADXL345); a plataforma fica com um só |
| V26 | E | Sinal escolhido em `pins` que a placa não tem, cuja direção não serve ao pino ou em número diferente da largura dele |
| V27 | E | Pino do dispositivo escolhido em `pins` e já usado por outro periférico, por um bloco GPIO, pelo relógio, pelo reset, por um papel pedido, pelo console, por uma memória ou pelo vídeo |
| V28 | W | Sinal escolhido em `pins` que a placa liga a um componente dela |
| V29 | W | Memória `storage: lut` na primeira memória de instruções de uma FPGA sem MLAB, que são duas ROMs sem regravação pela JTAG, ou na memória de dados, que a JTAG não alcança |
| V30 | E | `DBG_TRACE_CONNECTOR` sem cabeçalho declarado em `connectors` da placa |
| V31 | E | Sinal de `debug_pins` que falta, que os parâmetros não usam, mal escrito ou em largura diferente de `DBG_TRACE_PIB_WIDTH` |
| V32 | E | Sinal de `debug_pins` que a placa não tem, cuja direção não serve, ou dois no mesmo pino |
| V33 | E | Pino de `debug_pins` já usado pelo relógio, pelo reset, pelo console, por um papel pedido, por um bloco GPIO, por uma memória, pelo vídeo ou por um periférico |
| V34 | E | Sinais do conector fora de um só cabeçalho dele, ou com mais de um padrão de E/S |
| V35 | E | No `MIPI20`, `trst_n` com mais de um bit de trace, ou `trace.aux` com mais de dois |

As regras V11 a V13 rodam o estimador de [fit_estimate](fit_estimate.md) sobre o perfil, as caches, os periféricos e as memórias da plataforma, com a tabela de calibração da família da placa. A região emulada conta uma potência de dois de bytes, porque a largura do endereço decide os blocos. Sem o bloco `core` na plataforma, ou sem a tabela, nada é estimado. A V14 (pinos e PLLs) fica com o relatório do Quartus. As regras V20 a V22, do vídeo, estão em [board_video](board_video.md).

Uma memória de 32 bits (a BOOT_MEMORY, a de dados e a `onchip`) usa 8 de cada 10 bits do bloco M10K, ou de cada 9 do M9K, e é contada assim. Uma memória `storage: lut`, também a `onchip` e a BOOT_MEMORY, não conta bloco. A lógica dela entra na estimativa, e o que passa dos blocos MLAB (V11) ou da lógica da placa (V12) é erro mesmo sem calibração da família.

### 3.1. Detalhes

- Na V9 o setor vem do chip de uma FLASH NOR `dispositivo`, ou do `sector_bytes` de uma memória de instruções `emulado`.
- Na V15 uma saída de PLL é um par de frequência e fase. O projeto gerado tem um só PLL, então os outros PLLs da placa não somam saídas.
- Na V16 os pinos em uso são o do relógio de referência, o do reset, os dos papéis pedidos, os da UART quando o console é `pins`, os dos papéis `buses` que os periféricos externos usam e os que começam pelos prefixos das memórias e do vídeo em uso. Um periférico `gpio` numa plataforma sem `io.gpio` usa os sinais do papel `gpio` da placa. Um dispositivo que várias memórias usam gera um só erro de V2 e de V7.
- Na V17 a verificação é a função `check_chain`, que recebe os IDCODEs lidos do cabo; quem os lê é o comando de identificação pela JTAG.
- Na V19 as larguras aceitas são 8 e 16 para a NOR, 16 e 32 para a SRAM e 16 e 32 para a SDRAM (a largura do chip vezes o número de chips).
- As regras V30 a V35 leem `DBG_JTAG`, `DBG_TRACE_SINK`, `DBG_TRACE_PIB_WIDTH` e `DBG_TRACE_CONNECTOR` de `core.parameters` e a seção `debug_pins` descrita em [board_schema](board_schema.md). `DBG_JTAG PINS` pede `tck`, `tms`, `tdi` e `tdo`, e `DBG_TRACE_SINK PIB` pede `clk` e `data`; com `DBG_TRACE_PIB_WIDTH` 0, o modo serial, pede só `data`, com um sinal. O conector `NONE` aceita quaisquer pinos livres. No `MICTOR38` o cabeçalho e o padrão de E/S são cobrados só dos sinais de trace.
- A V16 conta os sinais de `debug_pins` como pinos em uso.
- Um bit de um sinal se escreve plano (`X1`) ou indexado (`X[1]`). A placa, o `pins.yaml` e o `debug_pins` podem diferir nisso, e a V16, a V27, a V32 e a V33 tratam as duas grafias como um só sinal.
- Um perfil RV64 (`rv64i` ou `rv64e`) é estimado com os termos que a tabela tem. Enquanto falta o termo do núcleo, a V18 o nomeia e a lógica estimada é um limite inferior.
- No relatório do `capacity.json`, um recurso de capacidade zero tem a utilização `null`.

## 4. Testes

| Comportamento verificado |
| :--- |
| A plataforma de base não gera mensagem |
| Sem `board` nada é conferido |
| V1, placa desconhecida |
| V1, família desconhecida |
| V1, chip desconhecido |
| V1, placa fora do esquema |
| V2, soma das regiões acima do dispositivo |
| V2, `needs` do fecho que a placa não oferece |
| V2, topo que nenhum manifesto declara |
| V3 |
| V4 |
| V5 |
| V6 |
| V7, teto do chip |
| V7, faixa do PLL |
| V8 |
| V9, setor da NOR |
| V9, setor emulado |
| V10 |
| V15 |
| V16, com e sem a opção |
| As regras V30 a V35, com cada largura, conector e `DBG_JTAG` |
| V17 |
| V18, família |
| V18, capacidade `null` |
| V19, três larguras |
| V20 a V22 e a conferência do catálogo de modos |
| V11 a V13 com tabela fictícia, V18 de coeficiente `null`, tabela inválida (V1) e o relatório do `capacity.json` |
| Sinal citado que não existe e pino repetido |
| Catálogo consistente passa |
| `check-memory-map` e `check-boards` saem com status 1 |
| Só os componentes do fecho contribuem |
| Um tipo de `needs` desconhecido é recusado |

## 5. Uso

```bash
uv run riscv-tools --root <Platform> check-memory-map --platform src/test/board/de0-cv/platform.yaml
uv run riscv-tools --root <Platform> check-memory-map --platform <plataforma> --accept-inferred-pins
```

Não precisa de `--config`.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

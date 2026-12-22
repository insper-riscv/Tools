# `board_ports`

Monta as portas do topo de uma placa (nome, largura, direção e pino de cada bit) a partir dos papéis.

## 1. Função

Transforma o relógio de referência, o reset, os papéis de E/S, o console por pinos e as memórias de dispositivo em portas. Os geradores de pinos, de `.sdc` e de topo leem as mesmas portas, de modo que nome, largura e pino de cada sinal nascem uma só vez.

A `Port` guarda o `alias`, o `owner` e o `pin` em `link` (`PortLink`), e a `Placement` guarda `pins`, `reason` e `custom` em `wiring` (`PlacementPins`); cada campo segue legível pelo nome plano (`port.owner`, `place.pins`).

O modelo da porta e os auxiliares comuns ficam em `model.py`, e as portas de barramento, de depuração e de vídeo em `buses.py`; `core.py` monta o plano.

## 2. Regras

| Regra | Efeito |
| :--- | :--- |
| Formatos de barramento | `LEDR[3]` e `LEDR3` formam o vetor `LEDR`; um radical com um só membro sem colchetes fica escalar |
| Sinal de um bit com índice | A porta troca os colchetes por um sufixo (`bMKR_D[12]` vira `bMKR_D_12`), pois colchetes não são válidos em VHDL, e o `.qsf` usa o mesmo nome |
| Pino de expansão usado por um periférico externo | A porta do papel `gpio` se divide em portas de um bit, e o pino usado fica fora do topo e do banco, que mantém a numeração; um grupo que o lista é recusado |
| Papel bidirecional | As portas são `inout`, salvo as de pinos que o `pins.yaml` diz serem só de entrada, que ficam `in` |
| Bloco `gpio` ou `seg_display` | Traz as portas do papel mesmo sem o papel em `io` |
| Display | Uma porta `HEX<d>` de 7 bits por dígito, a partir de `HEX[5:0][6:0]` |
| Memória | Os sinais com o prefixo do grupo e `_` (`DRAM_`) formam uma porta por radical; `signals` pode ser uma lista de prefixos |
| Vídeo | Não vira porta de papel: os pinos de vídeo entram junto com o periférico `video` (uma porta por sinal do prefixo, `VGA_R`, `VGA_HS` e assim por diante) |
| Periférico externo | Uma porta por pino do papel `buses` da cópia que o periférico usa, com a direção do registro de kinds, o dono (`owner`) e o pino do papel (`pin`); um barramento (`SD_DAT[3:0]`) vira um vetor. Placa sem o papel é erro com `required` e aviso com `optional`, e o periférico fica fora. O pino que o `pins` do periférico escolhe leva o nome do sinal ou, com vários sinais, `<NOME>_<pino>_pins` |
| Sinal de `debug_pins` | Aceita a grafia plana (`X1`) ou indexada (`X[1]`) do bit, qualquer que seja a do `pins.yaml`, e a porta leva o nome do `pins.yaml` |
| Papel obrigatório ausente | Erro V5 |
| Papel opcional ausente | Aviso V6 e nenhuma porta |
| Console `pins` sem UART | Erro V4 |
| Reset em um bit de outro papel (`KEY[0]`) | Vira apelido (`KEY(0)`) da porta do papel, sem pino próprio, para o pino não ser atribuído duas vezes; sem o papel, vira a porta escalar `KEY_0` |

## 3. Relógio que sai pelo pino

A função `memory_clock_port` acha a porta escalar de saída cujo nome termina em `CLK` dentro de um grupo de memória, o relógio que o `.sdc` constrange.

## 4. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_board_ports.py` | Portas da DE0-CV, nomes planos, apelido de reset, grupos com dois prefixos, SRAM, V4 a V6 e plano de relógios |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

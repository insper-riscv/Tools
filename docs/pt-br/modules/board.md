# `board`

Descobre qual placa está ligada ao host, escolhe a placa certa para uma plataforma, a trava para uso exclusivo e diz qual cabo usar. A leitura do `jtagconfig` é a do módulo [`jtag`](jtag.md) (`read_cables`); este módulo só interpreta o que ela devolve.

## 1. Referência

O módulo implementa o algoritmo de identificação, os nove casos de ambiguidade (seção 6) e a trava por placa (seção 7). As placas conhecidas vêm do catálogo lido pelo módulo `board_schema` (`Catalog`, pacotes `boards/<placa>/board.yaml` do Platform); deste módulo só a parte `jtag` é usada.

```yaml
board: de0-cv
device: 5CEBA4F23C7
jtag:
  cable: usb-blaster      # usb-blaster-ii, samd21-usbblaster, external
  chain: [{name: "5CE(BA4|FA4)", idcode: "02B050DD", fpga: true}]
```

## 2. O que identifica uma placa

A placa é o par (IDCODE da cadeia, caminho estável da porta USB). O IDCODE diz o que a placa pode ser, e a porta diz qual das candidatas é.

| Fonte | Uso |
| :--- | :--- |
| IDCODE sem os 4 bits de versão | Candidatas da cadeia; o `031050DD` não separa `10M50DA` de `10M50DC`, e o módulo avisa |
| `ID_PATH` do udev da porta (`pci-0000:00:14.0-usb-0:2`) | Chave de desambiguação; sem `udevadm`, vale a posição em `/sys/devices` com o prefixo `sys:` |
| Nome do cabo (`USB-Blaster [1-2]`) | Só o argumento `-c` da sessão, nunca chave |
| Número de série USB | Descartado, porque o mesmo valor aparece em vários cabos |

A cadeia de uma candidata é comparada com a do `board.yaml` pela regra V17 do validador (`board_check.check_chain`), a mesma função que confere a plataforma. O cabo `DE-SoC` e o `USB-BlasterII` são do tipo `usb-blaster-ii`, e os demais são `usb-blaster`.

## 3. Inventário do host

O inventário liga a porta USB a uma placa. É lido de `~/.config/riscv-tools/boards.yaml`, ou de `/etc/riscv-tools/boards.yaml`, e o primeiro que existe vale.

```yaml
host: ws
lock_dir: /tmp
boards:
- {id: de0-cv-ws, board: de0-cv, usb_path: "pci-0000:00:14.0-usb-0:2"}
- {id: de2-115-ws, board: de2-115, usb_path: "pci-0000:00:14.0-usb-0:3"}
```

Sem o arquivo, uma placa com uma só candidata ainda é identificada, e o `host` é o nome curto da máquina ou o valor de `RISCV_TOOLS_HOST`. O comando `board scan --save` grava os cabos certos; um cabo com várias candidatas pede `--assign PORTA=PLACA`. Quando o cabo de uma placa muda de porta, o cabo novo toma a porta da única entrada da mesma placa que ficou sem cabo, e o `id` se mantém.

Uma entrada sem `usb_path` não é casada com cabo nenhum: `--board-id` com ela é recusado.

## 4. Subcomandos

| Comando | Efeito |
| :--- | :--- |
| `board scan [--save] [--assign PORTA=PLACA] [--json]` | Lista cada cabo com cadeia, porta, placas possíveis e entrada do inventário |
| `board select [--cable C] [--board-id I] [--board B] [--platform platform.yaml] [--free] [--all] [--json]` | Escolhe a placa e o cabo; `--all` lista todas as presentes |
| `board lock <opções de select> [--wait [S]] (-- comando \| --hold)` | Escolhe, trava e roda o comando sob a trava, ou segura a trava até a entrada padrão fechar |
| `board doctor [--json]` | Verifica cabo, cadeia, processos e as placas especiais, sem alterar nada |

As opções de local são `--boards-dir` (repetível, pasta `boards/` de um catálogo, além de `RISCV_TOOLS_BOARDS` e dos catálogos da raiz, de `<raiz>/hardware` e de `<raiz>/Insper-RISC-V`, cada um em `Platform/boards` ou em `boards`), `--inventory` e `--host`.

A saída de `select` traz `board`, `id`, `cable`, `device` (a identidade `@N: nome (0xIDCODE)` do FPGA na cadeia, no formato de `quartus.jtag_device`), `idcode`, `port`, `lock_file`, `warnings` e `free`. O código de saída é 2 para erro de seleção, com o número do caso, e 3 quando todas as placas estão ocupadas. O `board lock` sai com o código do comando que rodou, e o `board doctor` sai com 1 quando alguma verificação falha.

## 5. Precedência da seleção

Da fonte mais forte para a mais fraca vale `--cable`, `--board-id`, `--board`, o `board:` do `platform.yaml` e `auto`. Os mesmos três primeiros existem como opções globais (`riscv-tools --board X run`) e como variáveis `RISCV_TOOLS_CABLE`, `RISCV_TOOLS_BOARD_ID` e `RISCV_TOOLS_BOARD`. Em `board select` e `lock`, a opção escrita depois do subcomando vale mais que a global e a variável do mesmo nome. `board scan` e `doctor` olham o computador inteiro e ignoram as três.

| Fonte | Efeito |
| :--- | :--- |
| `--cable` | Força o cabo e dispensa o inventário; a cadeia ainda é conferida contra a placa esperada |
| `--board-id` | Escolhe a entrada do inventário e confere o cabo da porta dela |
| `--board` ou `board: <nome>` | Fixa a placa e escolhe entre os cabos que a apresentam |
| `board: auto` | Escolhe entre as placas de `boards:` presentes e livres |

Duas candidatas iguais sem desempate são um erro de caso 2 com a lista dos cabos. A opção `--free` escolhe, entre as iguais, a primeira livre na ordem das portas, e nunca a ordem de listagem do `jtagconfig`.

## 6. Os nove casos

| # | Caso | Resultado |
| :--- | :--- | :--- |
| 1 | Um cabo, uma candidata | Escolhida |
| 2 | Duas placas iguais no mesmo host | Erro com a lista de cabos, ou o inventário (ou `--free`) desempata |
| 3 | Placas iguais em hosts diferentes | Cada host tem o seu inventário e o `id` leva o nome do host |
| 4 | Mesmo IDCODE de dispositivos diferentes | Candidatas são as placas que citam o IDCODE; aviso de variante |
| 5 | Mesmo dispositivo em placas diferentes | O inventário, ou `--board`, desempata |
| 6 | Revisões do mesmo dispositivo | Aviso de que o IDCODE não prova a variante |
| 7 | IDCODE desconhecido | Erro com os IDCODEs procurados e os cabos vistos |
| 8 | Cadeia quebrada | Erro de infraestrutura; só desligar e ligar a placa resolve |
| 9 | Cabo ocupado | A trava recusa e mostra o dono; `--wait` espera |

## 7. Trava por placa

Cada placa tem um arquivo de trava, tomado com `flock` exclusivo durante a sessão inteira. O nome é o identificador da placa sem hífens mais o hostname curto da máquina (`de0cv-D-20003267-LINUX.lock`), que é o nome dos arquivos que o laboratório já usa. Um host com duas placas do mesmo tipo usa o `id` do inventário, e a entrada pode fixar o arquivo com `lock_file`.

O dono grava no arquivo o host, o usuário, o processo, o comando e o instante. Quem encontra a placa ocupada lê esse registro; um `flock` comum não grava nada, e a mensagem diz isso. Sem `--wait`, a trava falha na hora, e `--wait` sozinho espera até 4 horas.

A trava precisa ser um arquivo comum; um link ou um FIFO no lugar dela é recusado, e o dono não é lido através deles. Consultar se a placa está livre (`board select`, `board doctor`) não cria o arquivo. A pasta padrão é a mesma para todos os usuários do computador e não segue o `TMPDIR`.

### 7.1. Rótulo do host na trava

Sem o campo `host`, o nome da trava leva o hostname curto da máquina (`de0cv-<hostname>.lock`), que é o que os arquivos do laboratório usam. O notebook usa o rótulo `laptop`. O campo `host` do inventário substitui o rótulo quando o nome do arquivo precisa ser outro.

| Máquina | Inventário | Arquivo da DE0-CV |
| :--- | :--- | :--- |
| Estação de trabalho | sem `host` (hostname) | `/tmp/de0cv-D-20003267-LINUX.lock` |
| Notebook | `host: laptop` (opcional) | `/tmp/de0cv-laptop.lock` |

```yaml
host: laptop
lock_dir: /tmp
boards:
- {id: de0-cv-laptop, board: de0-cv, usb_path: "pci-0000:00:14.0-usb-0:1"}
```

O rótulo também vem da variável `RISCV_TOOLS_HOST`, quando o inventário não tem `host`. Uma entrada que precisa de um nome de arquivo fora dessa regra o escreve em `lock_file`, e o valor vale por inteiro.

```yaml
boards:
- {id: de0-cv-laptop, board: de0-cv, usb_path: "pci-0000:00:14.0-usb-0:1", lock_file: /tmp/de0cv-laptop.lock}
```

## 8. Placas sem USB-Blaster padrão

A DE10-Nano usa o USB-Blaster II, com o cabo `DE-SoC [USB-1]` e a cadeia de dois dispositivos, o HPS (`4BA00477`) e o FPGA (`02D020DD`). O FPGA é o segundo da cadeia, e a identidade do dispositivo usa a posição `@2`. O `doctor` avisa do firmware ainda não carregado (`09fb:6010`), do cabo que não aparece (`09fb:6810` sem cabo `DE-SoC`) e sugere remover o HPS da cadeia no programador diante do erro 209025, sem aplicar nada.

A MKR Vidor 4000 só tem a USB do SAMD21 (`2341:8056`). O `doctor` diz que falta carregar o sketch `USBBlaster` no SAMD21 pelo modo de bootloader, e as ferramentas não gravam o sketch.

A DE0-Nano-SoC tem o mesmo cabo e o mesmo HPS, e se distingue pelo IDCODE do FPGA (`02D010DD` no lugar de `02D020DD`).

O `board scan` também lista as placas que a USB mostra sem cadeia legível (`usb_only`). A regra lê os IDs de `jtag.usb` de cada pacote, e por isso uma placa nova com cabo próprio não pede código. O ID do USB-Blaster comum (`09fb:6001`) não nomeia placa, uma placa que algum cabo já apresenta não entra, e os IDs que ela divide com outra placa também não (as duas placas DE-SoC).

## 9. Integração com a configuração

`riscv-tools` monta o `JtagLink` pela seleção quando `quartus.jtag_device` não está definido, ou quando `--board` ou `--board-id` é dado. Com `jtag_device` e sem essas opções, o cabo é o que lista o IDCODE dele, ou o que `--cable` força, desde que a cadeia dele liste o IDCODE. Quando nenhum cabo lista o IDCODE e não há `--cable`, fica o cabo do computador se ele for o único; com vários, o comando para com erro, porque o primeiro seria o de outra placa. As chaves `quartus.board` (identificador ou `auto`) e `quartus.boards` (lista que o `auto` pode tomar) são do `config.yaml` do projeto.

O comando que o `board lock` roda recebe o cabo e a placa escolhidos em `RISCV_TOOLS_CABLE` e `RISCV_TOOLS_BOARD`.

## 10. Testes

A observação de cada caso em hardware está em [Identificação da placa no laboratório](../board-identification-lab.md).

Os testes usam fixtures do `jtagconfig` (`tests/fixtures/jtagconfig`), do `lsusb` e de pacotes de placa (`tests/fixtures/boards`), sem placa nem Quartus. Cobrem os casos 1, 2, 4, 5, 6, 7, 8 e 9, a precedência, o registro no inventário, a trava com um `flock` externo, os subcomandos de ponta a ponta e o tratamento da DE10-Nano e da MKR Vidor.

```bash
uv run pytest tests/test_board_scan_select.py tests/test_board_special.py \
  tests/test_board_lock.py tests/test_board_cli.py
```

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

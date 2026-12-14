# `asic`

Entrega e confere o alvo ASIC: uma netlist sintetizada no Yosys, sem biblioteca de processo, em que a BOOT_MEMORY e a memória de instruções são ROMs de máscara, a memória de dados é SRAM e os pinos bidirecionais são células de E/S, todas como caixas-pretas.

## 1. Comandos

```bash
riscv-tools --root . asic generate --platform src/asic/<nome>/platform.yaml
riscv-tools --root . asic check --platform src/asic/<nome>/platform.yaml
```

`--out` escolhe a pasta dos arquivos que não são do projeto (padrão `build/asic/<nome>`). A resposta é o documento JSON de [app_api.md](app_api.md).

| Comando | Escreve |
| :--- | :--- |
| `generate` | O topo `<nome>_asic_top.vhd` na pasta da plataforma e, em `--out`, o `.sdc`, `sources.txt` e `macros.json` |
| `check` | `netlist.v`, `netlist.json`, `yosys.log` e `asic-check.json` em `--out`; uma síntese que falha não deixa netlist |

O `.sdc` declara os dois relógios, o de busca e o do núcleo defasado dele, e o caminho falso do reset. Os atrasos de entrada e saída dependem do que envolve o chip e não são escritos.

## 2. O topo

O topo liga o SoC à `boot_memory`, à `flash` e à `ram` do Memory, analisadas na variante `asic` das fontes ([sources.md](sources.md)). Os dois relógios e o reset são portas, o console é a UART em dois pinos e não há PLL, Virtual JTAG nem primitiva de fabricante.

## 3. A conferência

`check` falha, com código de saída 1 e `error.code` `check_failed`, quando há um achado de severidade `error`.

| Código | Falha quando |
| :--- | :--- |
| `stale_top` | O topo falta ou difere do que a plataforma gera |
| `missing_source` | Um arquivo do projeto não foi gerado |
| `vendor_source` | Uma fonte está numa pasta `altera/`, usa biblioteca de fabricante ou instancia uma megafunção |
| `synthesis` | O Yosys ou o GHDL recusam o projeto, o que inclui um latch no VHDL |
| `latch`, `tristate` | Sobrou um latch ou um driver de três estados na netlist |
| `missing_macro` | Uma macro declarada não está na netlist |
| `unexpected_black_box` | Há uma caixa-preta não declarada, ou com outros generics |
| `port_width` | Uma porta de macro tem largura diferente da que os generics dizem |
| `inferred_memory` | Uma memória de mais de 2048 bits foi feita de lógica |
| `netlist` | O `check` do Yosys achou problemas |

As macros declaradas saem dos tamanhos do mapa e das larguras dos pinos, não da netlist.

O plugin do GHDL cria um módulo só para cada componente sem arquitetura, com as larguras da primeira instância, e o Yosys cortaria as portas das demais. A síntese troca esses módulos por caixas-pretas parametrizadas antes de montar a hierarquia.

## 4. O relatório

| Campo | Conteúdo |
| :--- | :--- |
| `macros`, `black_boxes` | As declaradas e as achadas, com generics e quantidade |
| `cells`, `cell_types`, `flip_flop_bits` | Tamanho da netlist em células do Yosys |
| `init_values` | `reset_covered`, `power_up`, `no_init` e os sinais sem reset (`items`) |
| `multipliers` | Multiplicadores deixados para a biblioteca |
| `inferred_memories` | Memórias feitas de lógica |

Em `init_values`, um bit conta como coberto quando o Yosys reconhece um reset no flip-flop. `power_up` são os bits sem reset com valor inicial no VHDL, que um ASIC ignora, e `no_init` os sem reset e sem valor. Um reset escrito como multiplexador de dado conta como não coberto. O relatório informa e não reprova.

## 5. O que a conferência não diz

A conferência é estrutural. O comportamento se verifica rodando programas no topo, com os modelos das macros, por `riscv-tools sim`, e uma netlist sem essa simulação não é dita verificada. A simulação é do VHDL do topo, não da netlist, e não há medida de frequência nem de área.

## 6. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_asic.py` | O projeto, o topo, os arquivos gerados, a variante das fontes, a leitura da netlist, os achados e a resposta do comando |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

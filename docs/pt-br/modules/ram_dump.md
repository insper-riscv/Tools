# `ram_dump`

Salva o conteúdo da memória de dados num `.mif` por JTAG: a instância inteira de uma memória de dados dentro da FPGA ou, numa memória de dados na SDRAM, só as palavras pedidas. Usado nos testes `RV32_TEST_KIND: memory`, em que só o resultado PASS/FAIL não basta para provar que um teste fez a coisa certa (que ele escreveu os valores certos na memória, e não apenas chegou ao próprio sinal de sucesso): veja o [`mem_validator`](mem_validator.md), que compara o dump resultante com um golden JSON.

## 1. Região na SDRAM

Com `--region INSTR` ou `--region DATA` o comando lê um trecho de uma região que fica na SDRAM, na janela do chip dela ([`sdram_windows`](sdram_windows.md)), em vez da instância da memória de dados no FPGA.

| Opção | Efeito |
| :--- | :--- |
| `--range ENDEREÇO:TAMANHO` | Endereço de byte do SoC e tamanho em bytes do trecho, por exemplo `0x41FFF000:0x1000` |
| `--full` | Lê a região inteira, em rajada quando o bitstream tem uma ([`sdram_debug`](sdram_debug.md), seção 3) |
| `--platform` | `platform.yaml` (relativo a `--root`) que dá as janelas, no lugar de `memory.sdram_windows` |

O arquivo de saída com a extensão `.bin` recebe os bytes, e qualquer outra extensão recebe um `.mif` com uma linha por palavra, numerada a partir do início da região. A leitura vale com o núcleo rodando, porque a cache de dados é write-through e a SDRAM guarda o valor mais recente.

Sem `--region`, uma memória de dados na SDRAM exige `--words N`, o número de palavras a partir de `--start-word` (0 por padrão). Com `--region`, vale exatamente um de `--range` e `--full`.

## 2. Configuração

| Chave | Significado |
| :--- | :--- |
| `quartus.data_mem_name` | Nome (`INSTANCE_NAME` do IP, por exemplo `DATA`) da instância da memória de dados; vale mais que `quartus.data_mem_instance`. |
| `quartus.data_mem_instance` | Índice de instância que o In-System Memory Content Editor do Quartus atribui ao tap de debug da memória de dados. `1` é o caso comum. |

## 3. Pré-requisitos

- O Quartus Prime Lite no `PATH` (`quartus_stp`, `quartus_sh`, `quartus_pgm`, `jtagconfig`), instalado como no `QUARTUS_INSTALL.md` do Infra, e uma placa com um USB-Blaster conectado por JTAG, com a instância da memória de dados que o design do projeto expõe.

## 4. Testes

`tests/test_flash_load.py` cobre a leitura de uma região e a saída em `.bin` e `.mif` contra um modelo da placa. Um runner self-hosted preparado como no `RUNNER_SETUP.md` do Infra roda a suíte de hardware real de um projeto consumidor (`riscv-tools run`), que é o único lugar onde este módulo é exercitado.

## 5. Uso

```bash
uv run riscv-tools --config /path/to/project/config.yaml dump-data <output.mif>
uv run riscv-tools --config /path/to/project/config.yaml dump-data <output.mif> --start-word 0 --words 64
uv run riscv-tools --config /path/to/project/config.yaml dump-data <output.bin> --region DATA --full
```

Também é chamado internamente pelo [`orchestrator`](orchestrator.md) depois de cada teste do tipo `memory`, antes de passar o dump ao [`mem_validator`](mem_validator.md).

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

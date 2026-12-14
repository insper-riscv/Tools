# `ram_zero`

Zera todas as palavras da memória de dados por JTAG, sem reprogramar a placa. O caminho depende do [alvo da memória de dados](ram_target.md).

| Alvo | Como zera |
| :--- | :--- |
| Instância de memória da FPGA | escreve um `.mif` de profundidade completa em zero pelo [`mem_edit.write_full`](mem_edit.md) |
| SDRAM | a própria placa preenche o intervalo com zeros pela [`sdram_debug.fill`](sdram_debug.md) |
| Várias memórias (`memory.data_segments`) | zera cada uma pelo caminho dela; uma memória em lógica não é alcançada e gera um aviso |

## 1. Configuração

| Chave | Significado |
| :--- | :--- |
| `quartus.data_mem_name` | Nome (`INSTANCE_NAME` do IP, por exemplo `DATA`) da instância da memória de dados; vale mais que `quartus.data_mem_instance`. |
| `quartus.data_mem_instance` | Índice de instância que o In-System Memory Content Editor do Quartus atribui ao tap de debug da memória de dados. `1` é o caso comum (a memória de dados instanciada logo depois da de instruções). |
| `memory.data_words` | Profundidade da memória de dados em palavras, específica do projeto. |
| `quartus.data_backend` | `ismce` (padrão) ou `sdram_debug`, o alvo da memória de dados. |

## 2. Pré-requisitos

- O Quartus Prime Lite no `PATH` (`quartus_stp`, `quartus_sh`, `quartus_pgm`, `jtagconfig`), instalado como no `QUARTUS_INSTALL.md` do Infra, e uma placa com um USB-Blaster conectado por JTAG, com a instância da memória de dados que o design do projeto expõe.

## 3. Testes

Três testes chamam `zero_ram`: o `tests/test_sdram_debug.py` confere que a SDRAM é preenchida com zeros por uma única chamada, o `tests/test_flash_load.py` confere que a palavra do alvo com janela volta a zero, e o `tests/test_sram_memories.py` confere que cada memória de uma região de dados em pedaços é zerada. A execução em placa real roda na suíte de hardware: um runner self-hosted preparado como no `RUNNER_SETUP.md` do Infra roda a suíte de um projeto consumidor (`riscv-tools run`).

## 4. Uso

```bash
uv run riscv-tools --config /path/to/project/config.yaml zero-data
```

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

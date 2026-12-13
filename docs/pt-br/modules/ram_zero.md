# `ram_zero`

Zera todas as palavras da RAM por JTAG, sem reprogramar a placa. O caminho depende do [alvo de RAM](ram_target.md).

| Alvo | Como zera |
| :--- | :--- |
| Instância de memória da FPGA | escreve um `.mif` de profundidade completa em zero pelo [`mem_edit.write_full`](mem_edit.md) |
| SDRAM | a própria placa preenche o intervalo com zeros pela [`sdram_debug.fill`](sdram_debug.md) |
| Várias memórias (`memory.ram_segments`) | zera cada uma pelo caminho dela; uma memória em lógica não é alcançada e gera um aviso |

## 1. Configuração

| Chave | Significado |
| :--- | :--- |
| `quartus.ram_mem_name` | Nome (`INSTANCE_NAME` do IP, por exemplo `RAM`) da instância da RAM; vale mais que `quartus.ram_mem_instance`. |
| `quartus.ram_mem_instance` | Índice de instância que o In-System Memory Content Editor do Quartus atribui ao tap de debug da RAM. `1` é o caso comum (RAM instanciada logo depois da ROM). |
| `memory.ram_words` | Profundidade da RAM em palavras, específica do projeto. |
| `quartus.ram_backend` | `ismce` (padrão) ou `sdram_debug`, o alvo de RAM. |

## 2. Pré-requisitos

- O Quartus Prime Lite no `PATH` (`quartus_stp`, `quartus_sh`, `quartus_pgm`, `jtagconfig`), instalado como no `QUARTUS_INSTALL.md` do Infra, e uma placa com um USB-Blaster conectado por JTAG, com a instância de RAM que o design do projeto expõe.

## 3. Testes

Três testes chamam `zero_ram`: o `tests/test_sdram_debug.py` confere que a SDRAM é preenchida com zeros por uma única chamada, o `tests/test_flash_load.py` confere que a palavra do alvo com janela volta a zero, e o `tests/test_sram_memories.py` confere que cada memória de uma RAM em pedaços é zerada. A execução em placa real roda na suíte de hardware: um runner self-hosted preparado como no `RUNNER_SETUP.md` do Infra roda a suíte de um projeto consumidor (`riscv-tools run`).

## 4. Uso

```bash
uv run riscv-tools --config /path/to/project/config.yaml zero-ram
```

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

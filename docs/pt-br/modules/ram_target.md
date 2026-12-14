# `ram_target`

Onde fica a memória de dados de um projeto e como o host a alcança por JTAG. `htif`, `ram_dump` e `ram_zero` recebem um alvo da memória de dados e chamam este módulo, então funcionam com os dois tipos de alvo.

| Alvo | A memória de dados é | Alcançada por |
| :--- | :--- | :--- |
| um `int` | uma instância de memória dentro da FPGA | [`mem_edit`](mem_edit.md), pelo índice da instância |
| `SdramDebugRam` | a SDRAM | [`sdram_debug`](sdram_debug.md) |

O `SdramDebugRam` carrega `chip_words`, a palavra do chip onde a memória de dados começa (o `offset` da janela dela sobre 4, lido de `memory.sdram_windows`), e soma esse valor a todo deslocamento de palavra, então ela funciona também num chip dividido com a memória de instruções.

`target_from_config(cfg, link)` escolhe um a partir de `quartus.data_backend` (`ismce`, o padrão, com `quartus.data_mem_name` ou, sem nome, `quartus.data_mem_instance`, ou `sdram_debug`).

Com `memory.data_segments` (várias memórias de dados, ou os dados na SRAM) o alvo é a lista das memórias, e cada palavra vai à que a guarda: a SDRAM e a SRAM pela porta de depuração, cada uma no seu índice de instância, e a emulada pela instância do editor de memória, pelo nome. Leitura, escrita, zeragem, dump esparso e `load-data` atravessam as fronteiras.

Uma memória de dados em lógica (`memory.data_storage` com `lut`, que vem de `storage: lut` na plataforma) não tem alvo: a função recusa com `ValueError`, e com ela o `htif`, o `ram_load`, o `ram_dump`, o `ram_zero` e os testes na placa.

Uma memória de dados de 64 MB não cabe num dump inteiro por JTAG, e o golden só confere poucas palavras. Para a SDRAM, o `ram_dump` salva um `.mif` esparso com só as palavras que o golden nomeia (`mem_validator.golden_word_offsets`), que o `mem_validator` lê como qualquer outro dump. `riscv-tools dump-data --start-word N --words M` faz o mesmo à mão.

## 1. Testes

`tests/test_sdram_debug.py` e `tests/test_flash_load.py` (o `SdramDebugRam` com a janela da memória de dados) e `tests/test_sram_memories.py` (as memórias por partes).

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

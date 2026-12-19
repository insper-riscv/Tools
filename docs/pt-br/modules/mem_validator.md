# `mem_validator`

Compara um dump da memória de dados (um `.mif`, uma palavra de 32 bits por linha, veja [`ram_dump`](ram_dump.md)) com um golden JSON de valores de byte esperados. Usado nos testes `RV32_TEST_KIND: memory`, em que só o resultado PASS/FAIL não basta para provar que um teste fez a coisa certa: que ele escreveu os valores certos na memória, e não apenas chegou ao próprio sinal de sucesso.

## 1. Formato do golden JSON

Um objeto JSON plano que mapeia endereços de byte relativos à memória de dados, em hexadecimal, para valores de byte esperados (0-255), por exemplo `{"0x00000010": 18, "0x00000011": 52}`. Uma chave sem `0x` também é lida em hexadecimal. Um teste assembly o versiona na própria pasta; o de um teste C é gerado pelo [`golden_generator`](golden_generator.md) a cada compilação.

O dump segue o formato `.mif`: `ADDRESS_RADIX` e `DATA_RADIX` aceitam `BIN`, `OCT`, `DEC`, `UNS` e `HEX` (o padrão), e uma linha `ENDERECO : V0 V1 V2;` preenche endereços consecutivos.

## 2. Configuração

Nenhuma: recebe o caminho do dump e o caminho do golden JSON como argumentos diretos; não tem seção própria no `config.yaml`.

## 3. Testes

O `tests/test_sdram_debug.py` cobre o módulo com a SDRAM: o golden indica as palavras a ler (`golden_word_offsets`), e um dump esparso volta pelo `parse_mif_words` e é comparado com o golden pelo `compare`, que acusa a diferença. A execução em hardware real de um projeto consumidor e o testbench de simulação dele também comparam a memória com goldens usando este módulo.

## 4. Uso

Não é um subcomando próprio da CLI: é chamado internamente pelo [`orchestrator`](orchestrator.md) logo depois do [`ram_dump`](ram_dump.md), para todo teste do tipo `memory` numa suíte.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

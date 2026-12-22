# `instruction_images`

🌐 [Português](instruction_images.md) · [English](../../en/modules/instruction_images.md)

Reparte a imagem do programa entre várias memórias de instrução.

## 1. Função

Com várias memórias de instrução (seção 2.6 de [`memory_choice`](memory_choice.md)), o programa é ligado no conjunto delas e o `.mif` dele tem a palavra 0 no endereço 0 do mapa. Este módulo dá a cada bloco do FPGA o seu arquivo e limita a gravação em execução.

## 2. Imagens do projeto

O `board generate` lê o `init.mif` ao lado do `platform.yaml` e escreve na pasta do projeto os arquivos abaixo. Sem o `init.mif`, eles saem em zeros.

| Arquivo | Memória | Conteúdo |
| :--- | :--- | :--- |
| `init.mif` | A primeira, quando emulada | Do endereço 0 do mapa até o fim dela, na profundidade do armazenamento |
| `init_flash<posição>.mif` | Cada emulada depois da primeira | Só a faixa dela, a partir da palavra 0 |

A FLASH NOR e a SDRAM não têm arquivo no bitstream.

A compilação completa que embute um programa (`program` e `project flash`) reparte o `.mif` dele de novo nos mesmos arquivos, a partir de `memory.instr_emulated` da configuração derivada.

## 3. Gravação em execução

O `write-instr` e o `run` só gravam a primeira memória. Um `.mif` só com zeros depois dela é cortado numa cópia `<nome>.first.mif` e gravado pelo método da plataforma. Um programa com alguma palavra depois da primeira memória é recusado antes de a placa ser tocada.

| Memória depois da primeira | Como recebe o conteúdo |
| :--- | :--- |
| Emulada | Reconstruir o projeto com o `init.mif` do programa |
| FLASH NOR | Gravar o chip por fora |
| SDRAM | `load-instr` com `--address` na faixa dela |

## 4. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_instruction_memories.py::test_the_images_are_split_by_memory` | Cada memória emulada recebe a sua parte da imagem. |
| `tests/test_instruction_memories.py::test_only_the_first_memory_is_written_at_run_time` | A gravação em execução para na primeira memória. |
| `tests/test_instruction_memories.py::test_a_full_compile_splits_the_program_again` | A compilação completa reparte o programa de novo. |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

# `nor_program`

Grava a banca A do chip NOR de uma placa sem carregador JTAG da memória de instruções. A NOR só muda pelos comandos que um programa do núcleo emite ao controlador, então o hospedeiro deixa esse programador na SDRAM e o manda rodar.

## 1. Fluxo

1. O `compile --emit mif` compila o programador (`paths.nor_programmer`, junto com `paths.sources`) para `<build_dir>/nor_programmer/`, em `rv32im_zifencei`/`ilp32`.
2. Na gravação, o hospedeiro escreve pela porta de depuração da SDRAM o programador, a imagem da banca (cabeçalho e payload, tirados do `.mif` a partir de `memory.instr_base`) e o pedido.
3. Escreve na memória de dados a entrada do BOOT_MEMORY, zera o `tohost` e reinicia o núcleo pelo `fromhost`.
4. O programador apaga e grava a banca e escreve o veredito no `tohost` (`1` é sucesso).

| Posição, a partir de `memory.data_base` | Conteúdo |
| :--- | :--- |
| 1 MiB | Programador |
| 2 MiB, até o buffer de stdout | Dados e pilha dele |
| 16 MiB menos 32 bytes | Pedido: magia, destino, tamanho |
| 16 MiB | Imagem da banca |
| Últimos 8 bytes da memória de dados | Magia e endereço de entrada para o BOOT_MEMORY |

A gravação falha se o BOOT_MEMORY não consome a magia em 10 s (núcleo preso: reprograme o bitstream) ou se o programador não termina em 600 s.

## 2. Configuração

| Chave | Significado |
| :--- | :--- |
| `quartus.instr_write_method` | `nor_program` seleciona este módulo no `write-instr` e no `run` |
| `paths.nor_programmer` | Fonte C do programador |
| `toolchain.specs`, `paths.include_dir`, `paths.sources` | Usados na compilação dele |
| `memory.data_base`, `data_words`, `tohost_addr`, `instr_base` | O mapa da gravação |
| `flash_image.bank` | Ausente ou `A`; outra banca é recusada |

O `write-instr` e o `run` procuram o programador em `paths.build_dir` dentro da raiz do projeto (`--root`).

## 3. Pré-requisitos

- A toolchain GCC RISC-V e o Quartus no `PATH`, e uma placa com a porta de depuração da SDRAM.

## 4. Testes

`tests/test_nor_program.py` cobre o mapa da gravação, o recorte da imagem e a espera pela magia, sem placa.

## 5. Uso

```bash
uv run riscv-tools --config /path/to/project/config.yaml compile --emit mif
uv run riscv-tools --config /path/to/project/config.yaml write-instr build/real/<teste>.mif
```

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

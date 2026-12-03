# `nor_program`

Grava a banca A do chip NOR de uma placa sem carregador JTAG da FLASH. A NOR só muda pelos comandos que um programa do núcleo emite ao controlador, então o hospedeiro deixa esse programador na SDRAM e o manda rodar.

## 1. Fluxo

1. O `compile --emit mif` compila o programador (`paths.nor_programmer`, junto com `paths.sources`) para `<build_dir>/nor_programmer/`, em `rv32im_zifencei`/`ilp32`.
2. Na gravação, o hospedeiro escreve pela porta de depuração da SDRAM o programador, a imagem da banca (cabeçalho e payload, tirados do `.mif` a partir de `memory.rom_base`) e o pedido.
3. Escreve a entrada de RAM do BOOT_MEMORY, zera o `tohost` e reinicia o núcleo pelo `fromhost`.
4. O programador apaga e grava a banca e escreve o veredito no `tohost` (`1` é sucesso).

| Posição, a partir de `memory.ram_base` | Conteúdo |
| :--- | :--- |
| 1 MiB | Programador |
| 2 MiB, até o buffer de stdout | Dados e pilha dele |
| 16 MiB menos 32 bytes | Pedido: magia, destino, tamanho |
| 16 MiB | Imagem da banca |
| Últimos 8 bytes da RAM | Magia e endereço de entrada para o BOOT_MEMORY |

A gravação falha se o BOOT_MEMORY não consome a magia em 10 s (núcleo preso: reprograme o bitstream) ou se o programador não termina em 600 s.

## 2. Configuração

| Chave | Significado |
| :--- | :--- |
| `quartus.rom_write_method` | `nor_program` seleciona este módulo no `write-rom` e no `run` |
| `paths.nor_programmer` | Fonte C do programador |
| `toolchain.specs`, `paths.include_dir`, `paths.sources` | Usados na compilação dele |
| `memory.ram_base`, `ram_words`, `tohost_addr`, `rom_base` | O mapa da gravação |
| `flash_image.bank` | Ausente ou `A`; outra banca é recusada |

O programador é procurado em `paths.build_dir` relativo à pasta atual, então rode os comandos a partir da raiz do projeto.

## 3. Pré-requisitos

- A toolchain GCC RISC-V e o Quartus no `PATH`, e uma placa com a porta de depuração da SDRAM.

## 4. Testes

`tests/test_nor_program.py` cobre o mapa da gravação, o recorte da imagem e a espera pela magia, sem placa.

## 5. Uso

```bash
uv run riscv-tools --config /path/to/project/config.yaml compile --emit mif
uv run riscv-tools --config /path/to/project/config.yaml write-rom build/real/<teste>.mif
```

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

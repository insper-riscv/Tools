# `rom_writer`

Carrega uma nova imagem da memória de instruções numa placa já programada por JTAG, sem uma recompilação/reprogramação completa. Faz par com a escrita do `fromhost` do [`htif`](htif.md) para fazer o núcleo voltar ao ponto de entrada e rodar a imagem recém-escrita (veja o `crt0.S` do próprio projeto consumidor).

Um projeto com mais de uma cópia física do mesmo conteúdo da memória de instruções (veja o `instr_mif_target`/`instr_mem_instances` do [`quartus_program`](quartus_program.md)) escreve em todas as instâncias listadas numa só chamada, mantendo todas as cópias em sincronia.

Com `quartus.instr_write_method` igual a `sdram_debug`, a memória de instruções é uma janela da SDRAM e o [`flash_load`](flash_load.md) a grava pela porta de debug, com o núcleo preso e conferido pelo CRC-32 da placa; o núcleo reinicia sozinho e o chamador não escreve o `fromhost`. A janela vem de `memory.sdram_windows`.

Com várias memórias de instrução, só a primeira é gravada, e um programa que passa dela é recusado (veja [`instruction_images`](instruction_images.md)).

Com `quartus.instr_write_method` igual a `jtag_loader`, a imagem vai para a única cópia da memória de instruções pelo [`flash_loader`](flash_loader.md), com o núcleo parado, e o próprio carregador reinicia o núcleo pela BOOT_MEMORY. Nesse método o chamador não escreve o `fromhost`.

Com `memory.sram_code`, as palavras das instruções na SRAM vão pela porta de depuração do chip, com o núcleo preso e conferidas pelo CRC-32 da placa. Com a SRAM como primeira memória é só isso, e o núcleo reinicia sozinho; com ela depois da primeira, o resto do programa segue pelo método da plataforma.

## 1. Configuração

| Chave | Significado |
| :--- | :--- |
| `quartus.instr_write_method` | `mem_edit` (padrão) grava cada instância listada pelo In-System Memory Content Editor; `jtag_loader` usa o carregador JTAG da memória de instruções; [`nor_program`](nor_program.md) grava o chip NOR; `sdram_debug` grava a janela da memória de instruções na SDRAM. |
| `quartus.instr_mem_names` | Nomes (`INSTANCE_NAME` do IP, por exemplo `[INST, INST_MEM]`) das instâncias da memória de instruções; o host os converte nos índices da placa uma vez por sessão. Vale mais que `quartus.instr_mem_instances`. |
| `quartus.instr_mem_instances` | Índice(s) de instância que o In-System Memory Content Editor do Quartus atribui ao(s) tap(s) de debug da memória de instruções, na ordem de declaração no projeto. `[0]` é o caso comum (uma única memória de instruções, instanciada primeiro). |
| `memory.instr_words` | Profundidade da memória de instruções em palavras, específica do projeto. Usada para validar/formatar o `.mif` de um programa antes de escrevê-lo. |

## 2. Pré-requisitos

- O Quartus Prime Lite no `PATH` (`quartus_stp`, `quartus_sh`, `quartus_pgm`, `jtagconfig`), instalado como no `QUARTUS_INSTALL.md` do Infra, e uma placa com um USB-Blaster conectado por JTAG, com as instâncias da memória de instruções que o design do projeto expõe.

## 3. Testes

`tests/test_flash_loader.py` cobre a escolha do método contra um substituto do script. Um runner self-hosted preparado como no `RUNNER_SETUP.md` do Infra roda a suíte de hardware real de um projeto consumidor (`riscv-tools run`), que exercita o módulo na placa.

## 4. Uso

```bash
uv run riscv-tools --config /path/to/project/config.yaml write-instr <path-to.mif>
```

Também é chamado internamente pelo laço de recarga por JTAG por teste do [`orchestrator`](orchestrator.md), o caminho rápido usado em vez de uma recompilação completa entre testes.

Uma lista `quartus.instr_mem_instances` vazia é válida: a memória de instruções de uma só cópia não é instância do editor de conteúdo (só a de dados é). Nesse caso só o método `jtag_loader` grava a memória de instruções, e o `mem_edit` falha com um erro explicando isso.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

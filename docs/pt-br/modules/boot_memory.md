# `boot_memory`

Compila o bootloader fixo e compartilhado (o `boot_memory.S`/`boot_memory.ld` do próprio projeto) num binário plano e o converte em `.hex` (o `program` usa o binário para o `.mif`). É compilado uma vez por execução, e não uma vez por teste: a BOOT_MEMORY não tem fonte de teste, nem par com `crt0`, e não faz parte do manifest de nenhum teste. Quem a compila é o `sim` (sempre que há `paths.boot_memory`, com o `.mif` também quando `sim.image: mif`) e o `program` (com um `.mif` e `quartus.boot_memory_mif_target`, convertendo para `.mif` para embuti-la no bitstream). O `run` e a gravação da memória de instruções por JTAG não a recompilam.

## 1. Configuração

Usa as mesmas configurações `toolchain.gcc`/`toolchain.objcopy` do [`compiler`](compiler.md), mais o `paths.boot_memory`/`paths.boot_memory_linker_script` do próprio projeto (específicos do projeto, sem padrão).

## 2. Pré-requisitos

- A toolchain GCC RISC-V (`riscv32-unknown-elf-gcc`, `-objcopy`, `-nm`) no `PATH`, que a imagem `ci-elf` do [insper-riscv/Infra](https://github.com/insper-riscv/Infra) já traz, ou instalada como no `manual/GCC_SETUP.md` dele.

## 3. Testes

O `tests/test_cli_filters.py` confere que o `sim` recusa um filtro inválido antes de montar a memória de boot, e o `tests/test_boot_size.py` mede, em oito testes, o tamanho dela com os mesmos argumentos do compilador (a base `e` vira `rv32e`, o script do linker é obrigatório e o `check-boot-size` sai com 1 quando ela passa do limite). A compilação em si roda nas suítes de hardware real e de simulação de um projeto consumidor (`riscv-tools program`, `riscv-tools sim`), e o workflow `sim` dele a roda a cada push.

## 4. Uso

Não é um subcomando próprio da CLI: roda uma vez dentro do `sim` e do `program` (ver [`sim_runner`](sim_runner.md) e [`quartus_program`](quartus_program.md)).

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

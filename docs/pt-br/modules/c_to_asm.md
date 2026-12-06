# `c_to_asm`

Compila um único fonte C direto para assembly RISC-V legível (`gcc -S`), para inspecionar ou depurar a geração de código. Um fonte `.S` já é assembly e é copiado sem alterações, em vez de ser reprocessado.

## 1. Configuração

Compartilha as mesmas configurações de toolchain/ISA do [`compiler`](compiler.md) (`toolchain.gcc`, `isa.base`, `isa.canonical_order`), já que é o mesmo compilador e a mesma convenção do cabeçalho `RV32_EXT`, só com outro formato de saída.

## 2. Pré-requisitos

- A toolchain GCC RISC-V (`riscv32-unknown-elf-gcc`, `-objcopy`, `-nm`) no `PATH`, que a imagem `ci-elf` do [insper-riscv/Infra](https://github.com/insper-riscv/Infra) já traz, ou instalada como no `manual/GCC_SETUP.md` dele.

## 3. Testes

Não há teste automatizado neste repositório. O `compile --emit asm` não é coberto por um teste aqui; um projeto pode conferir a saída à mão.

## 4. Uso

```bash
uv run riscv-tools --config /path/to/project/config.yaml compile --emit asm
```

Escreve só um arquivo `.s` por teste descoberto, em `<build_dir>/asm/`, para ser lido e não executado. Não grava `.mif`, `.hex` nem manifest. A compilação usa `-ffreestanding -nostdlib` e `paths.include_dir`, sem `toolchain.specs` nem `toolchain.libc`.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

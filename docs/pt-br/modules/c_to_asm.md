# `c_to_asm`

Compila um único fonte C direto para assembly RISC-V legível (`gcc -S`), para inspecionar ou depurar a geração de código. Um fonte `.S` já é assembly e é copiado sem alterações, em vez de ser reprocessado.

## 1. Configuração

Compartilha as mesmas configurações de toolchain/ISA do [`compiler`](compiler.md) (`toolchain.gcc`, `isa.base`, `isa.canonical_order`), já que é o mesmo compilador e a mesma convenção do cabeçalho `RV32_EXT`, só com outro formato de saída.

## 2. Pré-requisitos

- A toolchain GCC RISC-V (`riscv32-unknown-elf-gcc`, `-objcopy`, `-nm`) no `PATH`, que a imagem `ci-elf` do [insper-riscv/Infra](https://github.com/insper-riscv/Infra) já traz, ou instalada como no `manual/GCC_SETUP.md` dele.

## 3. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_c_to_asm.py::test_an_assembly_source_is_copied_without_the_compiler` | Um `.S` é copiado sem chamar o GCC. |
| `tests/test_c_to_asm.py::test_a_c_source_is_compiled_for_the_march_of_its_header` | O cabeçalho `RV32_EXT` define o `-march` de um `.c`. |

Os testes substituem o GCC; a saída do compilador não é conferida neste repositório.

## 4. Uso

```bash
uv run riscv-tools --config /path/to/project/config.yaml compile --emit asm
```

Escreve só um arquivo `.s` por teste descoberto, em `<build_dir>/asm/`, para ser lido e não executado. Não grava `.mif`, `.hex` nem manifest. A compilação de um `.c` usa `-ffreestanding -nostdlib` e `paths.include_dir`, sem `toolchain.specs` nem `toolchain.libc`. Um teste C++ (`.cc` ou `.cpp`) não passa por este módulo: o [`compiler`](compiler.md) o compila com o `g++` e as mesmas flags do teste, com os cabeçalhos da libc e da `libstdc++`.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

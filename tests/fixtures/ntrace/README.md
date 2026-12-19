# Traces do código de referência da N-Trace

🌐 [Português](README.md) · [English](README.en.md)

Gerados pelo codificador em C do repositório [riscv-nexus-trace](https://github.com/riscv-non-isa/riscv-nexus-trace) (commit `28f6ef9`, pasta `refcode/c`), a partir do exemplo `examples/t1`. O codificador é Copyright 2020 IAR Systems AB, de uso e distribuição livres com este aviso; os exemplos são CC BY 4.0.

## 1. Arquivos

Cada arquivo `.hex` é o trace em hexadecimal, 32 bytes por linha.

| Arquivo | Conteúdo | Opções do codificador |
| :--- | :--- | :--- |
| `pcinfo.txt` | Tipo, tamanho e destino de cada instrução do exemplo | `-conv -objd test-OBJD.txt` |
| `btm.hex` | Trace em `BTM` | `-nobhm` |
| `htm.hex` | Trace em `HTM` | `-cs 0 -rpt 0` |
| `csrpt.hex` | `HTM` com pilha de retorno e histórico repetido | `-cs 8 -rpt 2` |
| `repeat.hex` | Laço de salto indireto com `RepeatBranch`, de um programa de duas rotinas | `-cs 0 -rpt 1` |

Os traces `btm.hex`, `htm.hex` e `csrpt.hex` descrevem a mesma execução, de 164959 instruções.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

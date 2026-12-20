"""Define os padrões da compilação de C direto para assembly RISC-V.

O config.yaml de um projeto os sobrescreve em `toolchain:` / `isa:`
(compartilhados com o módulo `compiler`, mesma toolchain, mesmas regras
de ISA, saída diferente).
"""

DEFAULTS = {
    "toolchain": {
        "gcc": "riscv32-unknown-elf-gcc",
    },
    "isa": {
        "base": "i",
        "canonical_order": "MAFDQLCBJTPVNH",
    },
}

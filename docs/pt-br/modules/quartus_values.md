# `quartus_values`

Confere o que vai para um arquivo ou comando do Quartus antes de ser escrito.

## 1. Função

O `.qsf` e o `.qpf` são Tcl, e o `-o` do `quartus_pgm` tem sintaxe própria. Os valores vêm de manifestos YAML e do catálogo de placas. O módulo recusa o valor, em vez de escapá-lo.

## 2. O que é recusado

| Valor | Recusado |
| :--- | :--- |
| Texto em Tcl (família, padrão de E/S, revisão) | Vazio, caracteres de controle, `[`, `]`, `$`, `{`, `}`, `;`, `\` e `"` |
| Palavra sem aspas (dispositivo, topo, `.sdc`, fontes, pino, papel) | O mesmo, e espaços |
| Sinal de `-to` | O que não é `NOME`, `NOME[3]` ou `NOME[*]` |
| Linha `qsf` da família | O que não é uma única `set_global_assignment` ou `set_instance_assignment` literal, e qualquer atribuição de script |
| Nome de revisão na linha de comando | Vazio ou começado por `-` |
| Caminho do `.sof` no `quartus_pgm -o` | `;`, `@` e quebras de linha |

## 3. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_quartus_values.py` | Cada recusa do `.qsf`, do `.qpf` e dos pinos, e as linhas do catálogo real |
| `tests/test_program_arguments.py` | O `-o` do `quartus_pgm` e o nome da revisão |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

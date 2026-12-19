# `proc`

🌐 [Português](proc.md) · [English](../../en/modules/proc.md)

Roda um programa mostrando a saída conforme ela chega e guardando o texto para quem chamou.

## 1. Garantias

1. A saída padrão e a de erro são lidas juntas, sem esperar o fim de uma linha, então uma não trava a outra.
2. O programa não sobrevive à chamada: é encerrado no tempo esgotado, num erro ou numa interrupção, e morto se não sair.
3. Um código de saída diferente de zero levanta `CalledProcessError` com o texto das duas saídas.

O programa é iniciado por [`process`](process.md), com as mesmas regras. As chamadas ao Quartus usam este módulo.

## 2. Testes

`tests/test_proc.py` cobre a captura, o tempo esgotado e o encerramento do programa.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

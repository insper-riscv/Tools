# `rtl_names`

🌐 [Português](rtl_names.md) · [English](../../en/modules/rtl_names.md)

Lê os generics que as entidades VHDL de um projeto declaram, para que o que o Tools escreve só nomeie o que existe.

## 1. Funcionamento

Os arquivos vêm dos manifestos dos repositórios em volta da pasta informada, que é subida até a raiz do sistema de arquivos. Os comentários são ignorados e os nomes saem em minúsculas. Quando nenhum arquivo declara a entidade, nada é suposto sobre ela.

## 2. Testes

`tests/test_irq_lines.py` e `tests/test_sim_runner_generics.py` leem generics de um projeto por este módulo.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

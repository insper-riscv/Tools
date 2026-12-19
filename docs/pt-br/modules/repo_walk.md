# `repo_walk`

🌐 [Português](repo_walk.md) · [English](../../en/modules/repo_walk.md)

Percorre os arquivos que pertencem a um repositório, para que as checagens concordem sobre o que faz parte dele.

## 1. O que fica de fora

| Pasta | Motivo |
| :--- | :--- |
| Ocultas | Não são fonte. |
| Saídas de compilação (`build`, `sim_build`, `output_files`, `db` e semelhantes) | Geradas. |
| `vendor` | Código de terceiros. |
| Submódulos, pelo `.gitmodules` ou por uma entrada `.git` | Conferidos no próprio repositório. |

O módulo também lê a seção `tree` do `paths.yaml`, os caminhos e endereços dos submódulos e acha a pasta de um módulo num projeto.

## 2. Testes

As checagens que usam o percurso o exercitam em `tests/test_tree_check.py` e `tests/test_vhdl_style.py`.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

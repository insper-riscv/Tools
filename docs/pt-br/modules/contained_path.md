# `contained_path`

Confere que um caminho vindo de uma configuração ou de um repositório fica dentro de uma pasta.

## 1. Função

Resolve os `..` e os links simbólicos e recusa o caminho que é a própria pasta ou fica fora dela. O [`quartus_program`](quartus_program.md) o usa antes de copiar e apagar, e o [`new_project`](new_project.md) antes de remover a pasta de um submódulo. O [`calibration`](calibration.md) o usa antes de apagar a pasta de trabalho e de gravar o registro.

## 2. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_path_containment.py` | Caminhos absolutos, `..`, links que escapam e a própria pasta |
| `tests/test_fetch_safety.py` | O caminho de submódulo de um clone |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

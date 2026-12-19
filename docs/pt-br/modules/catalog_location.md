# `catalog_location`

🌐 [Português](catalog_location.md) · [English](../../en/modules/catalog_location.md)

Localiza a pasta `boards/` do catálogo de placas.

## 1. Regra

O catálogo fica em `boards/` no repositório das plataformas, ou em `Platform/boards/` quando o espaço de trabalho monta a base `Platform` como pasta. A segunda forma vence quando existe.

| Função | O que dá |
| :--- | :--- |
| `boards_folder` | A pasta `boards/` de uma raiz, exista ela ou não. |
| `find_boards_folder` | O catálogo mais próximo acima de um arquivo que tenha a pasta `families`, ou nada. |

## 2. Testes

`tests/test_catalog_location.py` cobre as duas formas do espaço de trabalho.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

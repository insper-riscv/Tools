# `mapping_access`

🌐 [Português](mapping_access.md) · [English](../../en/modules/mapping_access.md)

Lê uma chave de um mapa de YAML como uma tabela.

## 1. Comportamento

1. Um arquivo YAML chega como mapa de valores soltos, e muitas chaves guardam outra tabela.
2. A leitura devolve a tabela da chave e uma tabela vazia quando a chave falta ou está vazia.
3. O código que lê plataformas, placas e configurações usa essa leitura, no lugar de repetir a conversão de tipo em cada ponto.

## 2. Testes

Os testes de cada módulo que lê um YAML exercitam a leitura.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

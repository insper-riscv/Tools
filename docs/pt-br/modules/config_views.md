# `config_views`

🌐 [Português](config_views.md) · [English](../../en/modules/config_views.md)

Lista as chaves que cada comando exige de uma seção do `config.yaml`.

## 1. Comportamento

1. Cada dataclass imutável reúne só as chaves de um uso: a base e o tamanho da memória de dados, a base e a origem da memória de instruções, a pasta de saída, os arquivos da memória de boot, o Spike e outros.
2. Uma chave sem padrão é exigida, e a que falta é nomeada com a seção, como em ``missing config key `data_words` in `memory` ``.
3. Uma chave com o tipo errado é recusada com o nome da seção e da chave.
4. As chaves que a dataclass não lista são ignoradas, de modo que uma plataforma pode acrescentar chaves próprias.
5. O esquema completo e a leitura estão em [`config_schema`](config_schema.md).

## 2. Testes

Os testes de [`config_schema`](config_schema.md) cobrem a chave exigida que falta, o padrão das opcionais e o tipo errado.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

# `config_schema`

🌐 [Português](config_schema.md) · [English](../../en/modules/config_schema.md)

Confere o nome e o tipo de cada chave do `config.yaml` antes de qualquer comando usá-las.

## 1. Comportamento

1. Cada arquivo lido por [`config_files`](config_files.md), com os que ele estende, é conferido antes da mesclagem.
2. As seções `toolchain`, `isa`, `paths`, `memory`, `emulator` e `run_log` têm um esquema, escrito em dataclasses imutáveis com o tipo de cada chave.
3. Uma chave com tipo errado, como `cxx: maybe` onde se espera verdadeiro ou falso, é recusada. Um número verdadeiro ou falso não vale como inteiro.
4. Nas seções `toolchain`, `emulator` e `run_log`, uma chave que o esquema não conhece, como um erro de digitação, também é recusada e o erro lista as chaves válidas. Em `paths`, `memory` e `isa`, outros módulos e a plataforma acrescentam chaves próprias, e só o tipo das chaves do esquema é conferido.
5. O erro nomeia o arquivo, a linha, a chave e o que se esperava, como em `config.yaml:3: `toolchain.cxx` must be bool, got 'maybe'`, e a linha de comando o relata numa linha, sem traceback.
6. Os comandos leem a configuração por dataclasses tipadas que listam só as chaves de que precisam. Uma chave sem padrão é exigida, e a que falta é nomeada com a seção, como em ``missing config key `data_base` in `memory` ``.
7. O compilador, o `c_to_asm`, a memória de boot e as bibliotecas sob demanda recebem as seções `toolchain` e `isa` já tipadas, e não como mapa.

## 2. Testes

Os testes cobrem o tipo errado com arquivo e linha, a chave desconhecida de seção fechada, as seções abertas, o `bool` que não é `int`, o mapa de linhas, a seção tipada e a chave exigida que falta.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

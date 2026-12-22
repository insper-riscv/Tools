# `run_overrides`

🌐 [Português](run_overrides.md) · [English](../../en/modules/run_overrides.md)

Guarda as opções globais da linha de comando que valem para o comando inteiro, num objeto único e imutável.

## 1. Comportamento

1. `--profile`, `--memory`, `--board`, `--board-id` e `--cable` formam um `RunOverrides`, com um campo para cada uma.
2. A linha de comando ativa o objeto no início do comando. Os módulos que decidem a partir dele, o perfil e as memórias do [`memory_map`](memory_map.md) e a escolha da placa, o consultam por `current`.
3. O objeto vive numa `ContextVar`, e não numa lista de um elemento de cada módulo. `scoped` ativa outro objeto durante um bloco e restaura o anterior ao sair, o que isola cada teste.
4. Sem nenhuma opção ativa, `current` devolve um objeto vazio, e cada plataforma segue o próprio perfil e as próprias memórias.

## 2. Testes

`tests/test_run_overrides.py` cobre o objeto vazio, a troca de só um campo e a restauração ao sair do bloco.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

# `run_overrides`

🌐 [Português](run_overrides.md) · [English](../../en/modules/run_overrides.md)

Guarda as opções globais da linha de comando que valem para o comando inteiro, num objeto único e imutável.

## 1. Comportamento

1. `--profile`, `--memory`, `--board`, `--board-id` e `--cable` formam um objeto imutável, com um campo para cada uma.
2. A linha de comando monta o objeto uma vez, no início do comando.
3. Cada plataforma lida pelo [`memory_map`](memory_map.md) carrega as opções que a afetam, e é dela que o perfil e as memórias são decididos. A escolha da placa recebe o objeto como parâmetro.
4. Sem nenhuma opção, o objeto é vazio, e cada plataforma segue o próprio perfil e as próprias memórias.
5. Um bloco pode trocar as opções e restaurar as anteriores ao sair, o que isola cada teste.

## 2. Testes

`tests/test_run_overrides.py` cobre o objeto vazio, a troca de só um campo e a restauração ao sair do bloco.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

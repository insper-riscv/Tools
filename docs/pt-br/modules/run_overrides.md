# `run_overrides`

🌐 [Português](run_overrides.md) · [English](../../en/modules/run_overrides.md)

Guarda as opções globais da linha de comando que valem para o comando inteiro, num objeto único e imutável.

## 1. Comportamento

1. `--profile`, `--memory`, `--board`, `--board-id` e `--cable` formam um objeto imutável, com um campo para cada uma.
2. A linha de comando monta o objeto uma vez, no início do comando, e o entrega a cada subcomando.
3. A leitura da configuração e da plataforma recebe o objeto. A plataforma lida pelo [`memory_map`](memory_map.md) e a configuração carregam as opções que as afetam, e é delas que o perfil, as memórias e a escolha da placa são decididos.
4. Sem nenhuma opção, o objeto é vazio, e cada plataforma segue o próprio perfil e as próprias memórias.
5. Não há estado global: duas leituras com opções diferentes, na mesma execução, não se afetam.

## 2. Testes

Os testes cobrem o objeto vazio, a troca de só um campo e a restauração ao sair do bloco.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

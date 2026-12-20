# `lock_file`

Abre um arquivo de trava que outros usuários do computador alcançam.

## 1. Função

As travas ficam numa pasta compartilhada, onde outra pessoa pode plantar um link ou um FIFO no nome de uma trava. O módulo não segue links e recusa o que não é arquivo comum, sem bloquear num FIFO. Uma trava de outro usuário sem permissão de escrita é aberta só para leitura, o que basta para o `flock`.

O [`board`](board.md) o usa na trava das placas e o [`calibration`](calibration.md) na trava do Quartus.

## 2. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_board_lock.py` | Link e FIFO no lugar da trava e do registro do dono |
| `tests/test_calibration.py` | Link e FIFO no lugar da trava do Quartus |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

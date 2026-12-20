# `lock_file`

Opens a lock file that other users of the computer can reach.

## 1. Purpose

The locks live in a shared folder, where another person can plant a link or a FIFO under the name of a lock. The module follows no link and refuses what is not a regular file, without blocking on a FIFO. A lock of another user that cannot be written is opened read only, which is enough for `flock`.

[`board`](board.md) uses it for the lock of the boards and [`calibration`](calibration.md) for the lock of Quartus.

## 2. Tests

| Test | What it checks |
| :--- | :--- |
| `tests/test_board_lock.py` | A link and a FIFO in place of the lock and of the owner record |
| `tests/test_calibration.py` | A link and a FIFO in place of the Quartus lock |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

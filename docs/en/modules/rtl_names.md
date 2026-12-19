# `rtl_names`

🌐 [Português](../../pt-br/modules/rtl_names.md) · [English](rtl_names.md)

Reads the generics that the VHDL entities of a project declare, so that what the Tools write only names what exists.

## 1. How it works

The files come from the manifests of the repositories around the given folder, which is walked up to the root of the file system. Comments are ignored and the names come in lower case. When no file declares the entity, nothing is assumed about it.

## 2. Tests

`tests/test_irq_lines.py` and `tests/test_sim_runner_generics.py` read the generics of a project through this module.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

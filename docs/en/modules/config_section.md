# `config_section`

🌐 [Português](../../pt-br/modules/config_section.md) · [English](config_section.md)

Gives the merged configuration an error that names the missing key, in place of the bare `KeyError`.

## 1. Behavior

1. Each table of the configuration that [`settings`](settings.md) loads knows the dotted path it sits at (`toolchain`, `sim.run_files`).
2. Asking for a key that does not exist raises an error that says the key and the section, as in ``missing config key `gxx` in `toolchain` ``.
3. The error is both a `KeyError` and a `ValueError`. Code that already handles `KeyError` keeps working, and the command line reports it in one line, with no traceback.
4. Only tables get the path. Lists and plain values pass through as they are, and `get` still returns the default without an error.

## 2. Tests

`tests/test_config_section.py` covers the message at the root and in nested sections, the double inheritance and the full path through `load_config`.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../../LICENSE).

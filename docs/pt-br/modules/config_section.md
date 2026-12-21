# `config_section`

🌐 [Português](config_section.md) · [English](../../en/modules/config_section.md)

Dá à configuração mesclada um erro que nomeia a chave ausente, no lugar do `KeyError` cru.

## 1. Comportamento

1. Cada tabela da configuração carregada por [`settings`](settings.md) sabe o caminho em que está, com pontos (`toolchain`, `sim.run_files`).
2. Pedir uma chave que não existe levanta um erro que diz a chave e a seção, como em ``missing config key `gxx` in `toolchain` ``.
3. O erro é, ao mesmo tempo, um `KeyError` e um `ValueError`. Quem já trata `KeyError` continua tratando, e a linha de comando o relata numa linha, sem traceback.
4. Só as tabelas ganham o caminho. Listas e valores simples passam como estão, e `get` segue devolvendo o padrão sem erro.

## 2. Testes

`tests/test_config_section.py` cobre a mensagem na raiz e nas seções aninhadas, a dupla herança e o caminho completo por `load_config`.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

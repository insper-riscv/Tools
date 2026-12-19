# `settings`

🌐 [Português](settings.md) · [English](../../en/modules/settings.md)

Monta a configuração completa que os comandos usam.

## 1. Ordem da mesclagem

1. Os padrões de cada módulo que tem um `__config__.py`.
2. O `config.yaml` do projeto, lido por [`config_files`](config_files.md), que sempre vence.

Um módulo novo com padrões próprios entra na lista deste módulo. Quem não precisa dos padrões lê o arquivo direto por `config_files`.

## 2. Testes

Os testes dos comandos que leem um `config.yaml` passam por este módulo.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

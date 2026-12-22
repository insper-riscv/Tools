# `settings`

🌐 [Português](settings.md) · [English](../../en/modules/settings.md)

Monta a configuração completa que os comandos usam.

## 1. Ordem da mesclagem

1. Os padrões de cada módulo que tem um arquivo de configuração próprio.
2. O `config.yaml` do projeto, lido por [`config_files`](config_files.md), que sempre vence.

O resultado é entregue como seções de [`config_section`](config_section.md), de modo que uma chave que falta num `cfg["seção"]["chave"]` vira um erro que nomeia a seção e a chave, no lugar de um traceback.

Um módulo novo com padrões próprios entra na lista deste módulo. Quem não precisa dos padrões lê o arquivo direto por `config_files`.

## 2. Testes

Os testes dos comandos que leem um `config.yaml` passam por este módulo.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

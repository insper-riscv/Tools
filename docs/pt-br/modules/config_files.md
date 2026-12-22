# `config_files`

🌐 [Português](config_files.md) · [English](../../en/modules/config_files.md)

Lê os arquivos de configuração e resolve a cadeia `extends:`, sem carregar os padrões dos módulos de domínio.

## 1. Regras de leitura

1. `extends` nomeia o arquivo base, por caminho relativo a quem o escreve.
2. O arquivo é mesclado sobre a base: tabelas se combinam chave a chave e qualquer outro valor substitui o anterior.
3. `memory_map` nomeia o mapa da plataforma, cujos endereços e tamanhos vencem o que os arquivos dizem.
4. Cada arquivo lido é conferido contra o esquema tipado de [`config_schema`](config_schema.md), e o erro nomeia a linha e a chave.
5. Uma cadeia que volta a um arquivo já lido, um YAML inválido ou um documento que não é uma tabela são erros.

O catálogo de chips usa a mesma mesclagem com uma regra própria para nomear a base.

## 2. Testes

`tests/test_config_from_platform.py` e `tests/test_config_paths_from_platform.py` leem configurações que nomeiam uma plataforma.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

# `cli`

A linha de comando do `riscv-tools`: monta o analisador de argumentos, registra cada subcomando e chama o tratador do que a pessoa digitou.

## 1. Organização

| Peça | Papel |
| :--- | :--- |
| `parser.py` | A função `main`, as opções globais e a lista de subcomandos que rodam sem `--config`. |
| `parser_*.py` | Uma função `add_*_commands` para cada grupo de subcomandos (tabela da seção 3), que os registra com `add_command` de `parser_util.py`. |
| `*_cmd.py` | O tratador `cmd_*` de cada subcomando, que recebe os argumentos já lidos. |
| `common.py`, `project.py`, `toolchain.py`, `discovery.py` | O que os tratadores compartilham, como a leitura da configuração, a toolchain e a descoberta dos testes. |

## 2. Opções globais

| Opção | Significado |
| :--- | :--- |
| `--config` | O `config.yaml` do projeto consumidor. Obrigatório, exceto nos subcomandos da seção 4. |
| `--root` | A raiz do projeto; a pasta atual por padrão. |
| `--profile` | Um perfil de núcleo no lugar do que o bloco `core` da plataforma representa. |
| `--memory` | Memórias e caches no lugar das da plataforma. |
| `--board`, `--board-id`, `--cable` | A placa, a entrada do inventário do hospedeiro e o cabo JTAG a usar (lidos também de `RISCV_TOOLS_BOARD`, `RISCV_TOOLS_BOARD_ID` e `RISCV_TOOLS_CABLE`). |
| `-V`, `--version` | Mostra a versão instalada e sai. |

Uma opção que o analisador não conhece é um erro, e um nome abreviado até um prefixo também.

Uma falha do projeto, de um arquivo ou de uma ferramenta (configuração inválida, programa ausente, tempo esgotado, comando que termina com erro) sai como uma linha `riscv-tools <subcomando>: <mensagem>` no `stderr`, com o código 1. Só um defeito do próprio pacote imprime o rastreamento do Python.

## 3. Grupos de subcomandos

| Arquivo | Subcomandos |
| :--- | :--- |
| `parser_build.py` | `compile`, `generate-header`, `generate-golden` |
| `parser_run.py` | `run`, `spike-run`, `sim`, `certify`, `certify-board` |
| `parser_board.py` | `write-instr`, `zero-data`, `dump-data`, `load-data`, `load-instr`, `console`, `display`, `program`, `htif` |
| `parser_board_id.py`, `parser_board_group.py` | `board scan`, `select`, `lock`, `doctor` e `generate` |
| `parser_tools.py` | `profiles`, `vhdl-sort`, `check-memory-map`, `check-boot-size`, `generate-memory-map`, `generate-config-pkg`, `check-paths`, `check-tree`, `sources`, `check-vhdl-style`, `trace-compare`, `check-guides`, `vsg-config`, `vsg-rules`, `vhdl-files`, `flash-image`, `timing-paths`, `check-names` |
| `parser_extensions.py` | `extensions` |
| `parser_debug.py` | `debug`, `debug-semihosting` |
| `parser_trace.py` | `trace` |
| `parser_multilib.py`, `parser_build_libs.py` | `check-multilib`, `build-libs` |
| `parser_request.py` | As opções `--march`, `--mabi`, `--platform`, `--gcc` e `--readelf` que os dois dividem |
| `parser_catalog.py` | `check-boards` |
| `parser_fit.py` | `calibrate`, `check-fit` |
| `parser_ipxact.py` | `ipxact extract`, `generate`, `check` |
| `parser_asic.py` | `asic generate`, `check` |
| `parser_app.py` | `describe`, `base`, `platform` |
| `parser_new_project.py`, `parser_project.py` | `new-project`, `project` |

O `riscv-tools --help` lista todos, e o `riscv-tools <subcomando> --help` dá as opções de cada um.

## 4. Subcomandos sem `--config`

Os subcomandos de `_COMMANDS_WITHOUT_CONFIG` rodam sem ele, porque leem só arquivos dados na linha de comando ou o YAML da plataforma. Qualquer outro subcomando sem `--config` é um erro de uso. O `flash-image send` é o da lista que ainda precisa dele.

## 5. Testes

| Teste | O que verifica |
| :--- | :--- |
| `tests/test_cli_options.py` | O `board generate` aceita a placa dos dois lados, um prefixo de opção é recusado e a ajuda lista os subcomandos que dispensam a configuração. |
| `tests/test_cli_filters.py` | Os filtros `--only` e `--exclude` das suítes. |
| `tests/test_cli_compile.py` | Os tratadores de `compile`, `spike-run` e afins. |
| `tests/test_error_boundaries.py` | Uma falha conhecida sai numa linha, sem rastreamento. |

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

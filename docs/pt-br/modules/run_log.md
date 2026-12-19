# `run_log`

Rotaciona e replica (tee) toda a saída de console de uma execução num histórico de logs persistente por tipo. `run`, `sim`, `spike-run`, `certify` e `certify-board` (veja [`orchestrator`](orchestrator.md), [`sim_runner`](sim_runner.md), [`spike_run`](spike_run.md), [`certify`](certify.md)) imprimem muita saída de progresso que, de outro modo, some assim que o terminal rola ou a sessão termina; este módulo escreve tudo também em `<root>/<run_log.logs_dir>/<kind>/latest.log`, com `<kind>` igual a `real`, `sim`, `spike`, `certification` ou `certification-board`, de modo que sempre há um alvo de `tail -f` para a execução em andamento, mais um histórico rotacionado de toda execução anterior.

Um `latest.log` antigo de uma execução anterior é arquivado sob o próprio timestamp de início registrado, antes de um novo começar, em vez de ser sobrescrito em silêncio.

No fim do processo a saída volta ao destino original e o módulo espera até 10 segundos o `tee` terminar o arquivo.

## 1. Configuração

| Chave | Significado |
| :--- | :--- |
| `run_log.logs_dir` | Onde o histórico de logs é mantido, relativo à raiz do projeto (padrão `"logs"`). De propósito não fica em `paths.build_dir`, já que o `compile` pode apagar e regenerar o diretório de build à vontade, enquanto o histórico de logs de uma execução vale ser mantido independentemente disso. |

## 2. Pré-requisitos

- `tee` (GNU coreutils).

## 3. Testes

O `tests/test_run_log.py` roda o módulo num processo à parte e confere que o log chega à última linha. O `tests/test_cli_compile.py`, o `tests/test_cli_filters.py` e o `tests/test_platform_runtime.py` o substituem por uma função vazia, porque ele redireciona a saída padrão do processo, e a captura do próprio pytest não consegue compartilhá-la.

## 4. Uso

Não é um subcomando próprio da CLI: é automático em toda invocação desses cinco subcomandos. Nada a configurar para tê-lo; só o `run_log.logs_dir` vale ser sobrescrito, e só se um projeto quiser o histórico de logs em outro lugar que não o padrão.

---

Copyright 2026 Insper. Licenciado sob a [Apache License, Version 2.0](../../../LICENSE).

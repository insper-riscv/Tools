"""Padrões do histórico persistente de logs por tipo de execução.

Substituídos em `run_log:` no config.yaml de um projeto.
"""

from typing import Any

DEFAULTS: dict[str, dict[str, Any]] = {
    "run_log": {
        # Relativo à raiz do projeto; um projeto que precise de outra
        # coisa (por exemplo, um irmão de build_dir) pode substituir,
        # mas o padrão de propósito NÃO fica dentro de paths.build_dir:
        # build/ é algo que o `compile` pode apagar e gerar de novo à
        # vontade, enquanto o histórico de logs de uma execução vale a
        # pena manter independentemente disso.
        "logs_dir": "logs",
    },
}

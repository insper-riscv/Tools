"""Define os padrões da orquestração de uma execução no hardware real.

O config.yaml de um projeto os substitui em `quartus:`.
"""

DEFAULTS = {
    "quartus": {
        # Quanto esperar depois de um full_reconfigure (só no caminho de
        # recurso; o caminho de recarga por JTAG consulta o tohost, ver
        # o módulo htif) antes de ler o tohost.
        "program_wait_seconds": 15,
        # Tempo limite padrão por teste, se o teste não definir o
        # próprio cabeçalho RV32_TIMEOUT_S (ver compiler.headers).
        "default_timeout_seconds": 15,
    },
}

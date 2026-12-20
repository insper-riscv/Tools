"""Define os valores padrão do protocolo HTIF de tohost e fromhost.

Veja o crt0.S e o rv32_test.h do projeto consumidor. São substituídos em
`memory:` / `quartus:` no config.yaml de um projeto.
"""

from typing import Any

DEFAULTS: dict[str, dict[str, Any]] = {
    "quartus": {
        "data_mem_instance": 1,
        "poll_interval_seconds": 0.5,
    },
    "memory": {
        # Os endereços dependem da profundidade da memória de dados de
        # cada projeto, por isso não há padrão razoável e todo projeto
        # tem de defini-los.
        "data_base": None,
        # HTIF: tohost (64 bits) e fromhost (os 8 bytes acima dele).
        "tohost_addr": None,
        "fromhost_addr": None,
    },
}

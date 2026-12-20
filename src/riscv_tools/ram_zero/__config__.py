"""Padrões para zerar a memória de dados por JTAG."""

from typing import Any

DEFAULTS: dict[str, dict[str, Any]] = {
    "quartus": {
        # Índice da instância que o In-System Memory Content Editor do
        # Quartus atribui ao acesso de depuração da RAM. 1 é o caso
        # comum (memória de dados instanciada logo depois da de
        # instruções).
        "data_mem_instance": 1,
    },
    "memory": {
        # profundidade da memória de dados (em palavras), específica do
        # projeto.
        "data_words": None,
    },
}

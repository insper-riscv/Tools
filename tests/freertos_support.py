"""O que os testes dos arquivos do FreeRTOS compartilham."""

from typing import Any

from support import MAP_REGIONS, MAP_RESERVED

SECTION: dict[str, Any] = {
    "ld": "out/freertos.ld",
    "crt0": "out/crt0.S",
    "atomics": "out/atomics.c",
    "instr": "INSTR",
    "data": "DATA",
    "data_limit": "stdout",
}


def freertos_platform(**section: Any) -> dict[str, Any]:
    """Cria uma plataforma com uma seção `generate.freertos`.

    Parameters
    ----------
    **section : Any
        As chaves que substituem as de `SECTION`; um valor None remove a
        sua chave.

    Returns
    -------
    dict of {str: Any}
        A plataforma do mapa de memória dos testes.
    """
    merged = {**SECTION, **section}
    return {
        "regions": MAP_REGIONS,
        "reserved": MAP_RESERVED,
        "boot": {"entry": "0x800", "wait_restart": "0x100"},
        "generate": {
            "freertos": {
                key: value
                for key, value in merged.items()
                if value is not None
            }
        },
    }

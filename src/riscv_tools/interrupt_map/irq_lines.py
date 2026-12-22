"""Os generics de linha do PLIC que o SoC e o topo de simulação têm.

Cada periférico de instância única do SoC tem um generic `*_irq_id` com
um valor padrão. Só a linha que o `platform.yaml` lista em
`interrupts.sources` é passada, e as demais ficam no padrão do RTL. Os
temporizadores e os periféricos externos usam as tabelas do pacote do
mapa e não entram aqui.
"""

from typing import Any

from riscv_tools.interrupt_map.interrupts import has_plic
from riscv_tools.memory_map.core import platform_dict

# O generic do SoC e o nome da fonte em `interrupts.sources`.
IRQ_GENERICS = {
    "uart_pins_irq_id": "UART",
    "uart_jtag_irq_id": "UART_JTAG",
    "switches_irq_id": "SWITCHES",
    "keys_irq_id": "KEYS",
    "flash_ctrl_irq_id": "FLASH",
}


def listed_lines(platform: dict[str, Any]) -> dict[str, int]:
    """Dá a linha de cada generic `*_irq_id` que a plataforma nomeia.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    dict of {str: int}
        Por generic, o id da fonte no PLIC, só para as fontes que a
        plataforma lista; vazio sem PLIC.
    """
    if not has_plic(platform):
        return {}
    listed: list[dict[str, Any]] = (
        platform_dict(platform, "interrupts").get("sources") or []
    )
    sources = {
        str(s["name"]).upper(): int(s["id"]) for s in listed if "id" in s
    }
    return {
        generic: sources[name]
        for generic, name in IRQ_GENERICS.items()
        if name in sources
    }

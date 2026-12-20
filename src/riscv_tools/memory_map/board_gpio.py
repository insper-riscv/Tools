"""Os blocos de grupos que o topo de placa liga aos pinos da placa."""

from typing import Any

from riscv_tools.memory_map.core import peripheral_list


def board_gpio_list(platform: dict[str, Any]) -> list[dict[str, Any]]:
    """Devolve os bancos de expansão e preserva os papéis SW/KEY."""
    return [
        item
        for item in peripheral_list(platform)
        if item.get("kind") == "gpio" and item.get("roles") == ["gpio"]
    ]


def block_roles(item: dict[str, Any]) -> list[str]:
    """Dá os papéis da placa que um bloco de grupos usa.

    Parameters
    ----------
    item : dict of {str: Any}
        Um periférico `gpio` ou `seg_display` já lido.

    Returns
    -------
    list of str
        `display` para um `seg_display`, senão os `roles`.
    """
    if item.get("kind") == "seg_display":
        return ["display"]
    return [str(role) for role in item.get("roles", [])]


def io_block_list(platform: dict[str, Any]) -> list[dict[str, Any]]:
    """Lista os blocos dos papéis de E/S da placa.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.

    Returns
    -------
    list of dict of {str: Any}
        Os blocos `gpio` de `leds`, `switches`, `keys` e afins e os
        `seg_display`. Os de expansão (só o papel `gpio`) são os do
        `board_gpio_list`.
    """
    return [
        item
        for item in peripheral_list(platform)
        if item.get("kind") in ("gpio", "seg_display")
        and item.get("roles") != ["gpio"]
    ]

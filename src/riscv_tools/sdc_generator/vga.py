"""Escreve as restrições da saída VGA com DAC que tem relógio próprio.

O pino de relógio do DAC leva o relógio de pixel invertido: os dados
saem do registrador na subida do relógio de pixel e o DAC os amostra na
subida do pino, meio período depois. Os atrasos de saída são os tempos
de setup e hold do ADV7123, o único DAC com relógio do catálogo. HS e VS
vão direto ao conector, sem passar pelo DAC, e SYNC_N é constante.
"""

from riscv_tools.board_ports import Port

# Setup e hold de dados e controle do ADV7123, em nanossegundos
# (datasheet rev. A, os maiores entre as revisões).
DAC_SETUP_NS = 1.5
DAC_HOLD_NS = 2.5
# Pinos do papel que o DAC amostra e que mudam durante a varredura.
DAC_PINS = frozenset({"r", "g", "b", "blank_n"})


def vga_section(ports: tuple[Port, ...], pixel_node: str) -> list[str]:
    """Escreve o relógio do pino do DAC e os atrasos de saída.

    Parameters
    ----------
    ports : tuple of Port
        As portas do topo.
    pixel_node : str
        Nó do relógio de pixel no PLL.

    Returns
    -------
    list of str
        As linhas; vazia numa saída de vídeo sem pino `clk`.
    """
    video = [p for p in ports if p.role == "video"]
    clock = next((p for p in video if p.pin == "clk"), None)
    if clock is None:
        return []
    name = f"{clock.name}_pin"
    data = " ".join(
        f"{p.name}[*]" if p.vector else p.name
        for p in video
        if p.pin in DAC_PINS
    )
    return [
        "",
        "# O DAC de vídeo amostra na subida do pino de relógio, que leva o",
        "# relógio de pixel invertido; os atrasos são o setup e o hold dele.",
        f"create_generated_clock -name {name} -source "
        f"[get_pins {{{pixel_node}}}] -invert [get_ports {clock.name}]",
        f"set_output_delay -clock {name} -max {DAC_SETUP_NS:g} "
        f"[get_ports {{{data}}}]",
        f"set_output_delay -clock {name} -min -{DAC_HOLD_NS:g} "
        f"[get_ports {{{data}}}]",
    ]

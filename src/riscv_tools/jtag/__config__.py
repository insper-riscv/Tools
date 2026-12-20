"""Define os padrões dos assuntos da ligação JTAG.

O config.yaml de um projeto os sobrescreve na sua própria seção
`quartus:` (ver riscv_tools.settings).
"""

from typing import Any

DEFAULTS: dict[str, dict[str, Any]] = {
    "quartus": {
        # A string de IDCODE JTAG do próprio FPGA; ao contrário do nome
        # de cabo "USB-Blaster [<bus>-<port>]" (detectado ao vivo, ver
        # hardware.py), ela não muda entre reinicializações e
        # renumerações do hub.
        # Só para um projeto que ainda nomeia seu chip. Um projeto sem
        # ela escolhe a placa por JTAG (riscv_tools.board): `board` é um
        # identificador de placa ou "auto" (o `board:` da plataforma),
        # `boards` é a lista que "auto" pode usar.
        "jtag_device": None,
        "board": None,
        "boards": None,
        # Índice da instância Virtual JTAG da porta de depuração da
        # SDRAM (sld_instance_index no top da plataforma). O padrão, 0,
        # é a única instância de uma plataforma sem o carregador da
        # memória de instruções; uma plataforma com os dois dá outro
        # índice à porta de depuração.
        "sdram_debug_instance": 0,
        "display_digits": 6,
    },
}

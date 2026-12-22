"""Os backends da memória NOR e da flash do topo gerado."""

import math
import re
from typing import Any

from riscv_tools.memory_map.flash_storage import (
    FlashStorage,
    storage_of,
)
from riscv_tools.top_generator import (
    backends,
    lut,
    offsets,
)
from riscv_tools.top_generator.spec import (
    TopSpec,
    flash_ctrl_index,
    role_ports,
)

_NOR_PIN_MAP = {
    "addr": "o_fl_addr",
    "ce_n": "o_fl_ce_n",
    "oe_n": "o_fl_oe_n",
    "we_n": "o_fl_we_n",
    "rst_n": "o_fl_rst_n",
    "wp_n": "o_fl_wp_n",
    "ry": "i_fl_ry",
}


# Margem somada a cada tempo do chip NOR para o atraso de pino e de
# placa, em ns.
_NOR_MARGIN_NS = 5


# Largura do barramento de dados da FLASH NOR que o controlador atende.
_NOR_DQ_WIDTH = 8


def _nor_key(name: str) -> str:
    """Classifica uma porta da FLASH NOR pelo sufixo do nome.

    Parameters
    ----------
    name : str
        Nome da porta (`FL_CE_N`).

    Returns
    -------
    str
        `addr`, `dq`, `ce_n` e assim por diante.
    """
    return re.sub(r"^fl_?", "", name.lower())


def nor_backend(spec: TopSpec, notes: list[str]) -> tuple[list[str], str]:
    """Escreve o backend de dispositivo da FLASH NOR de 8 bits.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    notes : list of str
        Recebe os avisos.

    Returns
    -------
    tuple of (list of str, str)
        Os sinais e o corpo; vazios quando a placa não tem o chip.
    """
    pin_map = {_nor_key(p.name): p for p in role_ports(spec, "nor")}
    missing = [key for key in (*_NOR_PIN_MAP, "dq") if key not in pin_map]
    if missing or pin_map["dq"].width != _NOR_DQ_WIDTH:
        notes.append(
            f"W nor pins {missing or 'dq width'} missing or not 8 bits; "
            "no NOR backend was instantiated"
        )
        return [], ""
    core = spec.plan.get("core")
    period = math.floor(float(core.period_ns)) if core else 20
    pins = ",\n".join(
        f"\t\t\t{formal} => {pin_map[key].name}"
        for key, formal in _NOR_PIN_MAP.items()
    )
    fields = {
        "period_ns": period,
        "margin_ns": _NOR_MARGIN_NS,
        "chip": spec.chip_packages.get("nor", ""),
        "pins": pins,
        "dq_name": pin_map["dq"].name,
    }
    body = backends.template("nor_body").format(**fields)
    if flash_ctrl_index(spec) is None:
        # Sem o controlador de FLASH o SoC não liga os comandos, e uma
        # entrada sem driver trava o controlador na simulação.
        body = backends.template("nor_idle") + "\n" + body
    return backends.template("nor_signals").rstrip().split("\n"), body


def flash_backend(
    spec: TopSpec,
    fields: dict[str, Any],
    latency: dict[str, Any],
    sized: FlashStorage | None = None,
) -> tuple[list[str], str]:
    """Escreve o backend emulado da memória de instruções.

    Com o periférico `FLASH_CTRL`, acrescenta o chip de comandos
    (apagar, gravar, proteger) na porta B do armazenamento, que o
    carregador da JTAG toma enquanto o núcleo está parado.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    fields : dict of {str: Any}
        O `memory.rom` da plataforma.
    latency : dict of {str: Any}
        A latência da memória de instruções emulada.
    sized : FlashStorage, optional
        O armazenamento; sem ele, o da região da memória de instruções.

    Returns
    -------
    tuple of (list of str, str)
        Sinais e corpo.
    """
    updatable = flash_ctrl_index(spec) is not None
    storage = sized or storage_of(spec.platform)
    # As leituras chegam ao chip também pelo alias das caches, que só
    # guarda os bits baixos; os comandos chegam no endereço do mapa.
    chip = offsets.offset("fl_addr", "fl_chip_addr", storage.chip_offset)
    cmd = offsets.offset("fcmd_addr", "fcmd_chip_addr", storage.origin)
    names = ("st_address_b", "st_wren_b", "st_data_b")
    plain = ("ld_address_b", "ld_wren_b", "ld_data_b")
    addr, wren, data = names if updatable else plain
    body = backends.template("flash_body").format(
        first=latency.get("first", 24),
        nxt=latency.get("next", 4),
        addr_b=addr,
        wren_b=wren,
        data_b=data,
        chip_addr=chip.name,
    )
    if fields.get("storage") == "lut":
        body = lut.swap(
            body,
            "flash_store_inst",
            "lut_flash_store",
            style=lut.ram_style(spec.has_mlab),
            addr_b=addr,
            wren_b=wren,
            data_b=data,
        )
    signals = backends.template("flash_signals").rstrip().split("\n")
    if updatable:
        body += "\n" + backends.template("flash_cmd_body").format(
            sector=int(fields.get("sector_bytes", 4096)),
            cmd_addr=cmd.name,
            base_addr=cmd.base,
        )
        signals += backends.template("flash_cmd_signals").rstrip().split("\n")
        signals += cmd.signals
        body = cmd.body + body
    return signals + chip.signals, chip.body + body

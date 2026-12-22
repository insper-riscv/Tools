"""Monta o dict de configuração que as funções recebem como `cfg`.

Cada módulo é dono dos próprios padrões (o dict DEFAULTS do seu
`__config__.py`). Este módulo só faz a mesclagem profunda de todos e põe
por cima o config.yaml do projeto consumidor, que sempre vence. Para
ligar um módulo novo, acrescente os DEFAULTS dele a _MODULE_DEFAULTS.
"""

from pathlib import Path
from typing import Any

from riscv_tools.c_to_asm.__config__ import DEFAULTS as _C_TO_ASM_DEFAULTS
from riscv_tools.certify.__config__ import DEFAULTS as _CERTIFY_DEFAULTS
from riscv_tools.compiler.__config__ import DEFAULTS as _COMPILER_DEFAULTS
from riscv_tools.config_files import deep_merge, read_project_config
from riscv_tools.config_section import as_section
from riscv_tools.golden_generator.__config__ import (
    DEFAULTS as _GOLDEN_GENERATOR_DEFAULTS,
)
from riscv_tools.htif.__config__ import DEFAULTS as _HTIF_DEFAULTS
from riscv_tools.jtag.__config__ import DEFAULTS as _JTAG_DEFAULTS
from riscv_tools.orchestrator.__config__ import (
    DEFAULTS as _ORCHESTRATOR_DEFAULTS,
)
from riscv_tools.quartus_program.__config__ import (
    DEFAULTS as _QUARTUS_PROGRAM_DEFAULTS,
)
from riscv_tools.ram_dump.__config__ import DEFAULTS as _RAM_DUMP_DEFAULTS
from riscv_tools.ram_zero.__config__ import DEFAULTS as _RAM_ZERO_DEFAULTS
from riscv_tools.rom_writer.__config__ import DEFAULTS as _ROM_WRITER_DEFAULTS
from riscv_tools.run_log.__config__ import DEFAULTS as _RUN_LOG_DEFAULTS
from riscv_tools.run_overrides import NO_OVERRIDES, RunOverrides
from riscv_tools.sim_runner.__config__ import DEFAULTS as _SIM_RUNNER_DEFAULTS

_MODULE_DEFAULTS = [
    _COMPILER_DEFAULTS,
    _C_TO_ASM_DEFAULTS,
    _JTAG_DEFAULTS,
    _ROM_WRITER_DEFAULTS,
    _RAM_ZERO_DEFAULTS,
    _RAM_DUMP_DEFAULTS,
    _HTIF_DEFAULTS,
    _GOLDEN_GENERATOR_DEFAULTS,
    _QUARTUS_PROGRAM_DEFAULTS,
    _ORCHESTRATOR_DEFAULTS,
    _SIM_RUNNER_DEFAULTS,
    _CERTIFY_DEFAULTS,
    _RUN_LOG_DEFAULTS,
]


def load_config(
    project_config_path: Path, overrides: RunOverrides = NO_OVERRIDES
) -> dict[str, Any]:
    """Mescla os DEFAULTS dos módulos e o config.yaml do projeto.

    Parameters
    ----------
    project_config_path : Path
        Caminho do config.yaml do projeto consumidor (mapa de memória,
        caminhos do projeto Quartus, toolchain etc.).
    overrides : RunOverrides, optional
        As opções globais da linha de comando, que a configuração e as
        plataformas que ela nomeia passam a carregar.

    Returns
    -------
    dict of {str: Any}
        O dict de configuração totalmente mesclado, no mesmo formato
        aninhado que as funções de cada módulo esperam como `cfg`
        (chaves de topo como "toolchain", "isa", "paths", "quartus",
        "memory", "emulator"). Cada seção nomeia a chave que falta num
        `cfg["seção"]["chave"]`, com um erro que a linha de comando
        relata sem traceback.
    """
    cfg: dict[str, Any] = {}

    for defaults in _MODULE_DEFAULTS:
        cfg = deep_merge(cfg, defaults)

    project = read_project_config(
        Path(project_config_path), (), overrides=overrides
    )
    section = as_section(deep_merge(cfg, project))
    section.overrides = overrides
    return section

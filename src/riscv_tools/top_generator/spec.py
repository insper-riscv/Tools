"""Descrição do topo da placa e consultas à plataforma dele."""

from dataclasses import dataclass, field
from typing import Any, cast

from riscv_tools.board_clocks import ClockPlan
from riscv_tools.board_ports import Port
from riscv_tools.board_video import VideoPlan
from riscv_tools.mapping_access import subdict
from riscv_tools.memory_map.board_gpio import block_roles, io_block_list
from riscv_tools.rtl_names import RtlNames


@dataclass(frozen=True)
class _TopBase:
    """O que o topo precisa além das portas, sem o vídeo e a MLAB.

    Attributes
    ----------
    platform : dict of {str: Any}
        O `platform.yaml`.
    plan : ClockPlan
        Os relógios.
    ports : tuple of Port
        As portas do topo.
    pll_module : str
        Nome do módulo do PLL.
    entity : str
        Nome da entidade do topo.
    chip_packages : dict of {str: str}
        Nome do pacote de tempos por tipo de memória.
    """

    platform: dict[str, Any]
    plan: ClockPlan
    ports: tuple[Port, ...]
    pll_module: str
    entity: str
    chip_packages: dict[str, str]


@dataclass(frozen=True)
class TopSpec(_TopBase):
    """O que o topo precisa além das portas.

    Além dos campos de `_TopBase` (plataforma, relógios, portas, módulo
    do PLL, entidade e pacotes dos chips), traz o vídeo e a MLAB.

    Attributes
    ----------
    video : VideoPlan or None
        O vídeo resolvido; `None` quando a plataforma não pede vídeo.
    has_mlab : bool
        A FPGA tem MLAB, o que a memória `storage: lut` com escrita usa.
    rtl : RtlNames
        Os nomes que as entidades do projeto declaram.
    """

    video: VideoPlan | None = None
    has_mlab: bool = True
    rtl: RtlNames = field(default_factory=RtlNames)


@dataclass(frozen=True)
class RenderedTop:
    """O topo escrito e os avisos achados.

    Attributes
    ----------
    text : str
        O arquivo `.vhd`.
    warnings : list of str
        Backends e papéis que o topo não pôde ligar.
    """

    text: str
    warnings: list[str] = field(default_factory=list[str])


def role_ports(spec: TopSpec, role: str) -> list[Port]:
    """Filtra as portas de um papel.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    role : str
        O papel.

    Returns
    -------
    list of Port
        As portas.
    """
    return [p for p in spec.ports if p.role == role]


def soc_role_ports(spec: TopSpec, role: str) -> list[Port]:
    """Filtra as portas de um papel que o SoC, e não um bloco, dirige.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    role : str
        O papel.

    Returns
    -------
    list of Port
        As portas do papel; vazia quando um bloco `gpio` ou
        `seg_display` da plataforma é o dono dos pinos.
    """
    owned = {
        name
        for item in io_block_list(spec.platform)
        for name in block_roles(item)
    }
    return [] if role in owned else role_ports(spec, role)


def mapped_ports(spec: TopSpec, role: str) -> list[Port]:
    """Filtra as portas de um papel que a plataforma mapeia.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    role : str
        O papel, que é também o nome do periférico em minúsculas.

    Returns
    -------
    list of Port
        As portas do papel; vazia quando o `platform.yaml` não lista o
        periférico, pois sem janela o SoC rejeita o índice.
    """
    if builtin_index(spec.platform, role.upper()) is None:
        return []
    return role_ports(spec, role)


def external(spec: TopSpec) -> dict[str, tuple[str, str]]:
    """Lista as regiões externas e seus backends.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    dict of {str: tuple of (str, str)}
        Para `rom` e `ram`: o backend e o dispositivo.
    """
    memory = subdict(spec.platform, "memory")
    out: dict[str, tuple[str, str]] = {}
    for key in ("instr", "data"):
        fields = memory.get(key)
        if isinstance(fields, dict):
            f = cast(dict[str, Any], fields)
            if f.get("external"):
                out[key] = (str(f.get("backend")), str(f.get("device", "")))
    return out


def peripheral_index(platform: dict[str, Any], name: str) -> int | None:
    """Dá a posição de um periférico nas tabelas do SoC.

    Parameters
    ----------
    platform : dict of {str: Any}
        O `platform.yaml`.
    name : str
        O periférico.

    Returns
    -------
    int or None
        A posição do periférico em `peripherals`, que é o `<NOME>_INDEX`
        do pacote do mapa; `None` quando a plataforma não o lista.
    """
    for index, entry in enumerate(
        cast(list[dict[str, Any]], platform.get("peripherals") or [])
    ):
        if entry.get("name") == name:
            return index
    return None


def builtin_index(platform: dict[str, Any], name: str) -> int | None:
    """Dá a posição de um periférico de dentro do SoC.

    Parameters
    ----------
    platform : dict of {str: Any}
        O `platform.yaml`.
    name : str
        O periférico.

    Returns
    -------
    int or None
        A posição, como em `peripheral_index`; `None` também quando a
        entrada tem `kind`, porque então é um bloco de fora do SoC que
        só tem o mesmo nome.
    """
    index = peripheral_index(platform, name)
    if index is None or "kind" in platform["peripherals"][index]:
        return None
    return index


def flash_ctrl_index(spec: TopSpec) -> int | None:
    """Dá o índice do controlador de FLASH da atualização de programa.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    int or None
        O `index` do `FLASH_CTRL` quando a memória de instruções é
        emulada e a plataforma o declara; senão `None`.
    """
    backend, device = external(spec).get("instr", ("", ""))
    if backend != "emulado" and device != "nor":
        return None
    return peripheral_index(spec.platform, "FLASH_CTRL")


def console(spec: TopSpec) -> str:
    """Lê o console da plataforma.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    str
        `jtag` ou `pins`.
    """
    return str(spec.platform.get("console", "jtag"))

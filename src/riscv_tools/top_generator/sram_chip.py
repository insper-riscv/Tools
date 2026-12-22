"""Escreve o subsistema da SRAM, com o acesso do hospedeiro.

A SRAM tem uma porta só e é usada por até três faces: a de dados do SoC
(`sxd_`), a da busca de instrução na memória de dados (`sxi_`) e a da
memória de instruções (`sxc_`), todas já com o endereço dentro do chip.
As duas de leitura dividem um `flash_arbiter`, o `ram_port_arbiter` as
junta aos dados e o `ram_dbg_port` põe o hospedeiro na frente do
`sram_ctrl`. O hospedeiro usa o mestre de depuração e a casca JTAG da
SDRAM, no índice de instância próprio, e o pedido de parada dele prende
o núcleo quando o chip guarda instruções. O controlador, o bloco e o
mestre só saem do reset com o travamento do PLL, para o programa ser
carregado com o núcleo preso.
"""

from riscv_tools.board_inputs import InputError
from riscv_tools.memory_choice import sram_split
from riscv_tools.memory_map.host_map import SRAM_INSTANCE
from riscv_tools.top_generator import backends
from riscv_tools.top_generator.address import minus
from riscv_tools.top_generator.spec import TopSpec
from riscv_tools.top_generator.sram import chip_fields

# Índice do nó Virtual JTAG do carregador da SRAM; o 3 é o da SDRAM.
SRAM_JTAG_INSTANCE = SRAM_INSTANCE
# O sinal que prende o núcleo enquanto o hospedeiro grava o programa.
HALT = "sx_halt"
_RAM_FACE = ("addr", "rden", "wren", "wdata", "be", "line", "wdx", "adv")


def _fetches(spec: TopSpec) -> bool:
    """Diz se a busca de instrução alcança a memória de dados."""
    return bool(spec.platform["memory"]["data"].get("fetch"))


def _read_face(name: str, source: str, delta: int, index: str = "") -> str:
    """Liga uma face de leitura a um mestre com os sinais `source_`."""
    rden, adv = f"{source}_rden{index}", f"{source}_adv{index}"
    return (
        f"\t{name}_addr <= {minus(f'{source}_addr', delta)};\n"
        f"\t{name}_rden <= {rden};\n"
        f"\t{name}_line <= {source}_line;\n"
        f"\t{name}_adv <= {adv};\n"
    )


def code_glue(source: str, delta: int, cached: bool = True) -> str:
    """Liga a face de instruções do SoC, ou do decodificador, à SRAM.

    Parameters
    ----------
    source : str
        O prefixo da face (`fl` ou `sr`).
    delta : int
        O endereço do SoC menos o byte do chip.
    cached : bool, optional
        A busca passa pela cache de instruções; sem ela um registro
        entrega o dado no ciclo seguinte ao do chip.

    Returns
    -------
    str
        As atribuições.
    """
    if not cached:
        template = backends.template("sram_code_late")
        address = minus(f"{source}_addr", delta)
        return template.format(source=source, address=address)
    return (
        f"\t-- Instruções na SRAM: a face {source} entra no subsistema do "
        "chip.\n"
        + _read_face("sxc", source, delta)
        + f"\t{source}_ready <= sxc_ready;\n"
        + f"\t{source}_rdata <= sxc_rdata;\n"
        + f"\t{source}_rdx <= sxc_rdx;\n"
        + f"\t{source}_busy <= {source}_rden and not sxc_ready;\n"
    )


def data_glue(spec: TopSpec, delta: int) -> str:
    """Liga as portas de dados do SoC à SRAM que divide o chip.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    delta : int
        O endereço do SoC menos o byte do chip.

    Returns
    -------
    str
        As atribuições; sem `fetch`, a porta de instruções de memória de
        dados fica sem resposta.
    """
    text = (
        "\t-- Dados na SRAM: as portas de memória de dados do SoC entram no "
        "subsistema "
        "do chip.\n"
        f"\tsxd_addr <= {minus('rd_addr', delta)};\n"
        + "".join(f"\tsxd_{name} <= rd_{name};\n" for name in _RAM_FACE[1:])
        + "\trd_ready <= sxd_ready;\n"
        "\trd_rdata <= sxd_rdata;\n"
        "\trd_rdx <= sxd_rdx;\n"
    )
    if not _fetches(spec):
        return text + backends.template("sram_instr_tie")
    return (
        text + _read_face("sxi", "ri", delta) + "\tri_ready <= sxi_ready;\n"
        "\tri_rdata <= sxi_rdata;\n"
        "\tri_rdx <= sxi_rdx;\n"
    )


def _faces(has_data: bool, fetch: bool, code: bool) -> list[str]:
    """Declara as faces que o subsistema tem."""
    names = [
        name
        for name, wanted in (
            ("sram_data", has_data),
            ("sram_fetch", fetch),
            ("sram_code", code),
        )
        if wanted
    ]
    return [
        line
        for name in names
        for line in backends.template(f"{name}_face").rstrip().split("\n")
    ]


def _readers(fetch: bool, code: bool) -> str:
    """Junta as faces de leitura no mestre `sxb_`."""
    if fetch and code:
        return backends.template("sram_readers")
    source = "sxc" if code else "sxi"
    return (
        "".join(
            f"\tsxb_{name} <= {source}_{name};\n"
            for name in ("addr", "rden", "line", "adv")
        )
        + f"\t{source}_ready <= sxb_ready;\n"
        f"\t{source}_rdata <= sxb_rdata;\n"
        f"\t{source}_rdx <= sxb_rdx;\n"
    )


def _master(has_data: bool, readers: bool) -> str:
    """Junta os dados e a leitura no mestre do chip `sxm_`."""
    if has_data and readers:
        return backends.template("sram_arbiter")
    if has_data:
        return backends.template("sram_data_only")
    return backends.template("sram_read_only")


def system(spec: TopSpec, notes: list[str]) -> tuple[list[str], str]:
    """Escreve o subsistema da SRAM.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    notes : list of str
        Recebe os avisos.

    Returns
    -------
    tuple of (list of str, str)
        Os sinais e o corpo; vazios quando a plataforma não o usa.

    Raises
    ------
    InputError
        Se a placa não tem os pinos do chip.
    """
    uses = sram_split.uses(spec.platform)
    if not uses:
        return [], ""
    fields = chip_fields(spec, notes)
    if not fields:
        raise InputError(f"E sram: {notes[-1]}")
    has_data, code = "data" in uses, "instr" in uses
    fetch = has_data and _fetches(spec)
    readers = fetch or code
    signals = backends.template("sram_chip_signals").rstrip().split("\n")
    signals += _faces(has_data, fetch, code)
    if code:
        signals.append(f"\tsignal {HALT} : std_logic;")
    if readers:
        signals += (
            backends.template("sram_reader_signals").rstrip().split("\n")
        )
    body = _readers(fetch, code) if readers else ""
    body += _master(has_data, readers)
    fields["instance"] = SRAM_JTAG_INSTANCE
    fields["hold"] = HALT if code else "open"
    body += backends.template("sram_chip_body").format(**fields)
    return signals, body

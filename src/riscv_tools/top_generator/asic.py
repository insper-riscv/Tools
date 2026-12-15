"""Escreve o topo ASIC: só liga o SoC, as memórias e os pinos.

O topo não tem PLL, Virtual JTAG nem primitiva de fabricante: os dois
relógios (o do núcleo e o da busca de instrução, defasados) e o reset
entram por portas, e o console é a UART em dois pinos. As memórias são
as entidades do Memory que a BOOT_MEMORY, a memória de instruções e a
memória de dados da FPGA usam; a variante `asic` das fontes as monta
sobre macros.

A arquitetura chama o barramento da memória de dados interna de `ram_*`,
que é o que o testbench de programas observa na simulação.
"""

from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from riscv_tools.board_clocks import ClockPlan, ClockRole
from riscv_tools.memory_map.flash_storage import storage_of
from riscv_tools.rtl_names import RtlNames
from riscv_tools.top_generator.generics import (
    core_generics,
    fetch_aligned,
    irq_generics,
)
from riscv_tools.top_generator.internal import FETCH_PORTS, RAM_PORTS
from riscv_tools.top_generator.spec import TopSpec, peripheral_index


@dataclass(frozen=True)
class AsicPins:
    """As larguras dos papéis de E/S do topo; 0 omite o papel.

    Attributes
    ----------
    switches : int
        Pinos das chaves.
    keys : int
        Pinos dos botões.
    display : int
        Dígitos do display de sete segmentos.
    """

    switches: int = 0
    keys: int = 0
    display: int = 0


@dataclass(frozen=True)
class AsicTop:
    """O que o topo ASIC precisa da plataforma.

    Attributes
    ----------
    platform : dict of {str: Any}
        O `platform.yaml` carregado.
    entity : str
        Nome da entidade.
    package : str
        Pacote do mapa.
    pins : AsicPins
        As larguras dos papéis de E/S.
    folder : Path or None
        A pasta da plataforma, de onde o RTL do projeto é procurado.
    """

    platform: dict[str, Any]
    entity: str
    package: str
    pins: AsicPins
    folder: Path | None = None


def entity_name(slug: str) -> str:
    """Nomeia a entidade do topo de uma plataforma.

    Parameters
    ----------
    slug : str
        Nome da pasta da plataforma.

    Returns
    -------
    str
        `<nome>_asic_top` com `_` no lugar de `-`.
    """
    return f"{slug.replace('-', '_')}_asic_top"


def clock_plan(platform: dict[str, Any]) -> ClockPlan:
    """Lê os relógios `core` e `fetch` da plataforma ASIC.

    Parameters
    ----------
    platform : dict of {str: Any}
        O `platform.yaml` carregado.

    Returns
    -------
    ClockPlan
        Os dois relógios, sem referência de PLL.

    Raises
    ------
    ValueError
        Se falta um relógio, se as frequências diferem ou se a busca não
        está defasada do núcleo, o que o SoC publicado exige.
    """
    clocks: dict[str, Any] = platform.get("clocks") or {}
    roles: list[ClockRole] = []
    for name in ("core", "fetch"):
        entry: dict[str, Any] = clocks.get(name) or {}
        if "mhz" not in entry:
            raise ValueError(f"an asic platform needs clocks.{name}.mhz")
        roles.append(
            ClockRole(
                name,
                Fraction(str(entry["mhz"])),
                int(entry.get("phase_ps", 0)),
            )
        )
    plan = ClockPlan("", Fraction(0), tuple(roles))
    if roles[0].mhz != roles[1].mhz or fetch_aligned(plan):
        raise ValueError(
            "clocks.core and clocks.fetch must have the same frequency and "
            "different phase_ps"
        )
    return plan


def _spec(top: AsicTop) -> TopSpec:
    """Monta o `TopSpec` sem portas de placa para os generics comuns."""
    return TopSpec(
        top.platform, clock_plan(top.platform), (), "", top.entity, {}
    )


def _role_generics(top: AsicTop) -> list[str]:
    """Escreve os generics de E/S, do console e dos índices."""
    pins = top.pins
    out: list[str] = []
    for role, width in (("switches", pins.switches), ("keys", pins.keys)):
        # Largura zero num papel ausente: o SoC não pode ficar com um
        # `inout` solto de largura padrão, que o Yosys recusa.
        out += [
            f"soc_{role} => {str(width > 0).lower()}",
            f"{role}_width => {width}",
        ]
    out.append(f"soc_display => {str(pins.display > 0).lower()}")
    if pins.display:
        out.append(f"display_digits => {pins.display}")
    out += ["soc_uart_jtag => false", "soc_uart_pins => true"]
    spec = _spec(top)
    for prefix, name in (
        ("switches", "SWITCHES"),
        ("keys", "KEYS"),
        ("display", "DISPLAY"),
        ("uart_pins", "UART"),
    ):
        if peripheral_index(spec.platform, name) is not None:
            out.append(f"{prefix}_index => {name}_INDEX")
    return out


def _ports(top: AsicTop) -> list[tuple[str, str, str, str]]:
    """Lista as portas: nome, direção, tipo e comentário."""
    found = [
        ("i_clk_core", "in", "std_logic", "Relógio do núcleo e dos dados."),
        (
            "i_clk_fetch",
            "in",
            "std_logic",
            "Relógio da busca de instrução, defasado do do núcleo.",
        ),
        ("i_rst", "in", "std_logic", "Reset assíncrono, ativo em '1'."),
        ("i_uart_rx", "in", "std_logic", "Recepção da UART do console."),
        ("o_uart_tx", "out", "std_logic", "Transmissão da UART do console."),
    ]
    pins = top.pins
    for name, width, what in (
        ("io_switches", pins.switches, "Pinos das chaves."),
        ("io_keys", pins.keys, "Pinos dos botões."),
    ):
        if width:
            vector = f"std_logic_vector({width - 1} downto 0)"
            found.append((name, "inout", vector, what))
    if pins.display:
        vector = f"std_logic_vector({7 * pins.display - 1} downto 0)"
        found.append(
            ("o_display_hex", "out", vector, "Segmentos dos displays.")
        )
    return found


def _entity(top: AsicTop) -> list[str]:
    """Escreve a entidade."""
    lines = [f"entity {top.entity} is"]
    if "zihpm" in str(top.platform.get("profile", "")).lower():
        lines += [
            "\tgeneric (",
            "\t\t-- Quantidade de contadores de eventos do Zihpm.",
            "\t\tHPM_COUNTERS : natural range 0 to 29 := 29;",
            "\t\t-- Largura, em bits, de cada contador de eventos.",
            "\t\tHPM_WIDTH    : natural range 0 to 64 := 64",
            "\t);",
        ]
    ports = _ports(top)
    width = max(len(name) for name, *_ in ports)
    body = ";\n".join(
        f"\t\t-- {comment}\n\t\t{name.ljust(width)} : {mode.ljust(5)} {kind}"
        for name, mode, kind, comment in ports
    )
    return [*lines, "\tport (", body, "\t);", f"end entity {top.entity};", ""]


# Sinais entre o SoC e as memórias: nome, tipo e comentário.
_SIGNALS = (
    ("rst_sr", "std_logic_vector(1 downto 0)", "Sincronizador do reset."),
    ("soc_rst", "std_logic", "Reset com a saída síncrona ao núcleo."),
    (
        "if_addr",
        "std_logic_vector(ADDR_BITS - 3 downto 0)",
        "Palavra buscada.",
    ),
    ("if_rden", "std_logic", "Habilita a busca."),
    ("boot_data", "word_st", "Instrução da BOOT_MEMORY."),
    ("instr_data", "word_st", "Instrução da memória de instruções."),
    (
        "instr_addr2",
        "std_logic_vector(ADDR_BITS - 3 downto 0)",
        "Palavra da memória de instruções lida como dado.",
    ),
    (
        "instr_rden2",
        "std_logic",
        "Habilita a leitura de dado da memória de instruções.",
    ),
    ("instr_data2", "word_st", "Dado lido da memória de instruções."),
    ("data_en", "std_logic", "Habilitação geral da memória de dados."),
    ("data_wren", "std_logic", "Escrita na memória de dados."),
    ("data_rden", "std_logic", "Leitura da memória de dados."),
    ("data_addr", "addr_st", "Endereço de byte do acesso à memória de dados."),
    ("data_wdata", "word_st", "Dado a escrever na memória de dados."),
    ("data_byteena", "std_logic_vector(3 downto 0)", "Bytes da escrita."),
    ("data_rdata", "word_st", "Dado lido da memória de dados."),
    ("data_we_gated", "std_logic", "Escrita efetiva na memória de dados."),
    ("data_re_gated", "std_logic", "Leitura efetiva na memória de dados."),
)


def _declarations() -> list[str]:
    """Escreve os sinais da arquitetura."""
    lines: list[str] = []
    for name, kind, comment in _SIGNALS:
        lines += [f"\t-- {comment}", f"\tsignal {name} : {kind};"]
    return lines


def _soc_ports(top: AsicTop) -> list[str]:
    """Monta as ligações do SoC."""
    maps = [
        "i_clk_core => i_clk_core",
        "i_clk_fetch => i_clk_fetch",
        "i_rst => soc_rst",
        "o_if_addr => if_addr",
        "o_if_rden => if_rden",
        "i_boot_data => boot_data",
        *FETCH_PORTS,
        *RAM_PORTS,
        "i_uart_rx => i_uart_rx",
        "o_uart_tx => o_uart_tx",
    ]
    if top.pins.switches:
        maps.append("io_switches => io_switches")
    if top.pins.keys:
        maps.append("io_keys => io_keys")
    if top.pins.display:
        maps.append("o_display_hex => o_display_hex")
    return maps


_MEMORIES = """\
\tinst_boot_memory : entity work.boot_memory
\t\tgeneric map (size_bytes => BOOT_MEMORY_SIZE_BYTES)
\t\tport map (
\t\t\ti_address => if_addr(log2_exact(BOOT_MEMORY_SIZE_BYTES) - 3 downto 0),
\t\t\ti_clk     => i_clk_fetch,
\t\t\ti_rden    => if_rden,
\t\t\ti_wren    => '0',
\t\t\ti_data    => (others => '0'),
\t\t\to_q       => boot_data
\t\t);

\t-- A memória de instruções é de máscara: a porta de escrita fica desligada.
\tinst_flash : entity work.flash
\t\tgeneric map (size_bytes => INSTR_STORAGE_BYTES)
\t\tport map (
\t\t\ti_clk_a     => i_clk_fetch,
\t\t\ti_address_a => if_addr(log2_exact(INSTR_STORAGE_BYTES) - 3 downto 0),
\t\t\ti_rden_a    => if_rden,
\t\t\to_q_a       => instr_data,
\t\t\ti_clk_b     => i_clk_core,
\t\t\ti_address_b => instr_addr2(log2_exact(INSTR_STORAGE_BYTES) - 3 downto 0),
\t\t\ti_rden_b    => instr_rden2,
\t\t\ti_wren_b    => '0',
\t\t\ti_data_b    => (others => '0'),
\t\t\to_q_b       => instr_data2
\t\t);

\tram_we_gated <= data_wren and data_en;
\tram_re_gated <= data_rden and data_en;

\tinst_ram : entity work.ram
\t\tgeneric map (
\t\t\tsize_bytes => DATA_STORAGE_BYTES,
\t\t\tword_count => DATA_STORAGE_BYTES / 4
\t\t)
\t\tport map (
\t\t\ti_address => data_addr(log2_exact(DATA_STORAGE_BYTES) - 1 downto 2),
\t\t\ti_byteena => data_byteena,
\t\t\ti_clk     => i_clk_core,
\t\t\ti_data    => data_wdata,
\t\t\ti_rden    => data_re_gated,
\t\t\ti_wren    => data_we_gated,
\t\t\to_q       => data_rdata
\t\t);
"""

_RESET = """\
\t-- O reset assenta na hora e sai dois ciclos depois, no relógio do núcleo.
\tproc_reset : process (i_clk_core, i_rst) is
\tbegin

\t\tif i_rst = '1' then
\t\t\trst_sr <= (others => '1');
\t\telsif rising_edge(i_clk_core) then
\t\t\trst_sr <= rst_sr(0) & '0';
\t\tend if;

\tend process proc_reset;

\tsoc_rst <= rst_sr(1);
"""


def _memories(top: AsicTop) -> str:
    """Escreve a BOOT_MEMORY e as duas memórias do topo.

    Parameters
    ----------
    top : AsicTop
        A plataforma, o nome e os pinos.

    Returns
    -------
    str
        As instâncias; com a origem do armazenamento da memória de
        instruções dentro dele, os endereços de palavra dela saem
        descontados.
    """
    shift = storage_of(top.platform).index_offset // 4
    text = _MEMORIES
    if not shift:
        return text
    for name in ("if_addr", "instr_addr2"):
        index = f"{name}(log2_exact(INSTR_STORAGE_BYTES) - 3 downto 0)"
        moved = (
            f"std_logic_vector(unsigned({name}(log2_exact("
            "INSTR_STORAGE_BYTES) - 3 downto 0)) - "
            f"to_unsigned({shift} mod (INSTR_STORAGE_BYTES / 4), "
            "log2_exact(INSTR_STORAGE_BYTES) - 2))"
        )
        head, flash = text.split("inst_flash :")
        text = f"{head}inst_flash :{flash.replace(index, moved)}"
    return text


def render_asic_top(top: AsicTop) -> str:
    """Escreve o topo ASIC.

    Parameters
    ----------
    top : AsicTop
        A plataforma, o nome e os pinos.

    Returns
    -------
    str
        O texto do arquivo `.vhd`.

    Raises
    ------
    ValueError
        Se os relógios da plataforma não servem ao SoC.
    """
    # A seleção rápida pelo endereço registrado é da cache de
    # instruções, que o ASIC não tem.
    common = [
        g
        for g in core_generics(_spec(top))
        if not g.startswith("fast_icache_select")
    ]
    written = [
        *common,
        *_role_generics(top),
        *irq_generics(_spec(top), RtlNames(top.folder)),
    ]
    generics = ",\n".join(f"\t\t\t{g}" for g in written)
    ports = ",\n".join(f"\t\t\t{m}" for m in _soc_ports(top))
    lines = [
        "-- " + "=" * 77,
        f"-- Topo ASIC {top.entity} (arquivo gerado, não edite)",
        "--",
        "-- Só liga o SoC, a BOOT_MEMORY, a memória de instruções, a memória "
        "de dados e os pinos. Os",
        "-- relógios e o reset vêm de fora.",
        "-- " + "=" * 77,
        "",
        "library ieee;",
        "use ieee.std_logic_1164.all;",
        "use ieee.numeric_std.all;",
        "use work.config_pkg.ADDR_BITS;",
        "use work.config_pkg.addr_st;",
        "use work.config_pkg.word_st;",
        "use work.utils_pkg.all;",
        f"use work.{top.package}.all;",
        "",
        *_entity(top),
        f"architecture structural of {top.entity} is",
        "",
        *_declarations(),
        "",
        "begin",
        "",
        _RESET,
        "\tinst_soc : entity work.soc",
        f"\t\tgeneric map (\n{generics}\n\t\t)",
        f"\t\tport map (\n{ports}\n\t\t);",
        "",
        _memories(top),
        "end architecture structural;",
        "",
    ]
    return "\n".join(lines)

"""Escreve o topo da placa: só liga PLL, SoC, backends e pinos.

O topo instancia a entidade `soc` do Insper-RISC-V, com os generics
lidos do pacote do mapa da plataforma (o pacote que o
`generate-memory-map` escreve), e um backend por região externa, feito
das entidades do Memory (ver `backends`). Os nomes e as portas são os
reais dessas entidades.

Ligação dos papéis ao SoC.

- `switches` e `keys`: pinos de GPIO, portas `inout` ligadas direto a
  `io_switches` e `io_keys`, com a polaridade no generic `*_active_low`.
- `display`: `o_display_hex` fatiado em uma porta de 7 bits por dígito,
  na polaridade `display_active_low`, e nó `virtual_jtag` de índice 2
  nas portas `i_display_*`, pelo qual o hospedeiro grava o registrador.
- `leds`: o SoC não exporta LEDs; os pinos ficam no nível apagado, menos
  o primeiro, que acende com a bandeira de falha do display.
- console `jtag`: nó `virtual_jtag` de índice 1 nas portas `i_uart_*`.
- console `pinos`: portas `rx` e `tx` da placa em `i_uart_rx` e
  `o_uart_tx`.
"""

import math
import re
from typing import Any, cast

from riscv_tools.board_clocks import PLL_INSTANCE
from riscv_tools.board_inputs import InputError
from riscv_tools.memory_map import memory as memory_choice
from riscv_tools.memory_map import sram_split
from riscv_tools.memory_map.flash_storage import (
    FlashStorage,
    flash_storage,
    storage_of,
)
from riscv_tools.memory_map.parts import (
    Part,
    data_parts,
    data_sdram_part,
    direct_window,
    parts,
    sdram_part,
)
from riscv_tools.top_generator import (
    backends,
    data_segments,
    internal,
    late_fetch,
    lut,
    offsets,
    segments,
    sram_chip,
)
from riscv_tools.top_generator.external import ExternalTop, external_top
from riscv_tools.top_generator.generics import soc_generics
from riscv_tools.top_generator.sdram import sdram_backend
from riscv_tools.top_generator.spec import (
    RenderedTop,
    TopSpec,
    console,
    external,
    flash_ctrl_index,
    role_ports,
)

SOC_ENTITY = "soc"
# Índice do nó Virtual JTAG da UART; o 0 é o carregador da FLASH e o 3
# a depuração da SDRAM.
UART_JTAG_INSTANCE = 1
# Índice do nó Virtual JTAG do display, pelo qual o hospedeiro lê e
# escreve o registrador e a bandeira de falha.
DISPLAY_JTAG_INSTANCE = 2
# Valores do SoC sem interrupções, que o pacote do mapa não traz.


def top_name(platform: str, board: str) -> str:
    """Dá o nome da entidade do topo.

    Parameters
    ----------
    platform : str
        Nome da plataforma.
    board : str
        Nome da placa.

    Returns
    -------
    str
        `<plataforma>_<placa>_top` com `_` no lugar de `-`.
    """
    return re.sub(r"[^a-z0-9]+", "_", f"{platform}_{board}_top".lower())


def _vtype(width: int, vector: bool) -> str:
    """Escreve o tipo VHDL de um sinal.

    Parameters
    ----------
    width : int
        Largura em bits.
    vector : bool
        Se é vetor.

    Returns
    -------
    str
        `std_logic` ou `std_logic_vector(w-1 downto 0)`.
    """
    if not vector:
        return "std_logic"
    return f"std_logic_vector({width - 1} downto 0)"


def _package(platform: dict[str, Any]) -> str:
    """Lê o nome do pacote do mapa da plataforma.

    Parameters
    ----------
    platform : dict of {str: Any}
        O `platform.yaml`.

    Returns
    -------
    str
        `generate.vhdl.package`.

    Raises
    ------
    ValueError
        Se a plataforma não declara o pacote.
    """
    generate = cast(dict[str, Any], platform.get("generate") or {})
    vhdl = cast(dict[str, Any], generate.get("vhdl") or {})
    if "package" not in vhdl:
        raise ValueError("platform: generate.vhdl.package is required")
    return str(vhdl["package"])


def _entity(spec: TopSpec) -> list[str]:
    """Escreve a entidade.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    list of str
        As linhas.
    """
    profile = str(spec.platform.get("profile", "")).lower()
    lines = [f"entity {spec.entity} is"]
    if "zihpm" in profile:
        lines += [
            "\tgeneric (",
            "\t\t-- Quantidade de contadores de eventos do Zihpm (de 0 a 29).",
            "\t\tHPM_COUNTERS : natural range 0 to 29 := 29;",
            "\t\t-- Largura, em bits, de cada contador de eventos do Zihpm.",
            "\t\tHPM_WIDTH    : natural range 0 to 64 := 64",
            "\t);",
        ]
    lines.append("\tport (")
    body: list[str] = []
    for port in (p for p in spec.ports if not p.alias):
        # Chaves e botões são pinos de GPIO: o SoC os liga como inout.
        gpio = port.role in ("switches", "keys")
        mode = {"in": "in   ", "out": "out  ", "inout": "inout"}[
            "inout" if gpio else port.direction
        ]
        body.append(
            f"\t\t-- Porta {port.role} da placa.\n"
            f"\t\t{port.name} : {mode} {_vtype(port.width, port.vector)}"
        )
    return [*lines, ";\n".join(body), "\t);", "end entity;", ""]


def _extra_clocks(spec: TopSpec) -> list[str]:
    """Declara os relógios do PLL que não são os quatro fixos.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    list of str
        Uma declaração com os sinais `clk_<papel>` dos demais relógios;
        vazia quando o plano só tem os fixos.
    """
    fixed = ("core", "fetch", "mem", "mem_pin")
    names = [f"clk_{c.role}" for c in spec.plan.roles if c.role not in fixed]
    if not names:
        return []
    return [f"\tsignal {', '.join(names)} : std_logic;"]


def _declarations(spec: TopSpec) -> list[str]:
    """Escreve os sinais comuns da arquitetura.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    list of str
        As linhas.
    """
    outs = "".join(
        f"\t\t\toutclk_{i} : out std_logic;\n"
        for i in range(len(spec.plan.roles))
    )
    lines = [
        "\t-- O PLL é um módulo Verilog, instanciado por componente.",
        f"\tcomponent {spec.pll_module} is",
        "\t\tport (",
        "\t\t\trefclk : in std_logic;",
        "\t\t\trst    : in std_logic;",
        outs + "\t\t\tlocked : out std_logic",
        "\t\t);",
        "\tend component;",
        "",
        "\t-- Relógios por papel (K7) e travamento do PLL.",
        "\tsignal clk_core, clk_fetch, clk_mem, clk_mem_pin : std_logic;",
        *_extra_clocks(spec),
        "\tsignal pll_locked : std_logic;",
        "\t-- Reset do usuário ativo em '1' e reset do SoC.",
        "\tsignal reset_active, rst_async, soc_rst : std_logic;",
        '\tsignal rst_sr : std_logic_vector(1 downto 0) := "11";',
        "\t-- Faces do SoC.",
        "\tsignal if_addr : std_logic_vector(29 downto 0);",
        "\tsignal if_rden : std_logic;",
        "\tsignal boot_data : std_logic_vector(31 downto 0);",
    ]
    digits = role_ports(spec, "display")
    if digits:
        lines += [
            f"\tsignal display_hex : {_vtype(7 * len(digits), True)};",
            "\tsignal display_tck, display_tdi, display_tdo : std_logic;",
            "\tsignal display_ir_in : std_logic_vector(1 downto 0);",
            "\tsignal display_cdr, display_sdr, display_udr, display_uir"
            " : std_logic;",
            "\tsignal display_fail : std_logic;",
        ]
    if role_ports(spec, "uart") == [] and console(spec) == "jtag":
        lines += [
            "\tsignal uart_tck, uart_tdi, uart_tdo : std_logic;",
            "\tsignal uart_ir_in : std_logic_vector(1 downto 0);",
            "\tsignal uart_cdr, uart_sdr, uart_udr, uart_uir : std_logic;",
        ]
    return lines


def _pll_and_reset(spec: TopSpec, halts: list[str]) -> list[str]:
    """Escreve a instância do PLL e a lógica de reset.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    halts : list of str
        Os sinais dos carregadores que seguram o núcleo em reset.

    Returns
    -------
    list of str
        As linhas.
    """
    reset = role_ports(spec, "reset")[0]
    reference = role_ports(spec, "clock")[0]
    source = reset.alias or reset.name
    expr = "not " + source if reset.active == "low" else source
    maps = [f"refclk => {reference.name}", "rst => reset_active"]
    maps += [
        f"outclk_{i} => clk_{c.role}" for i, c in enumerate(spec.plan.roles)
    ]
    maps.append("locked => pll_locked")
    aliases = [
        f"\tclk_{role} <= clk_core;"
        for role in ("fetch", "mem")
        if spec.plan.get(role) is None
    ]
    halt = "".join(f" or {name}" for name in halts)
    return [
        f"\treset_active <= {expr};",
        *aliases,
        f"\t{PLL_INSTANCE} : {spec.pll_module}",
        "\t\tport map (" + ", ".join(maps) + ");",
        "",
        "\t-- O SoC sai do reset dois ciclos de core depois do PLL travar.",
        "\trst_async <= (not pll_locked) or reset_active;",
        "\tprocess (clk_core, rst_async)",
        "\tbegin",
        "\t\tif rst_async = '1' then",
        '\t\t\trst_sr <= "11";',
        "\t\telsif rising_edge(clk_core) then",
        "\t\t\trst_sr <= rst_sr(0) & '0';",
        "\t\tend if;",
        "\tend process;",
        f"\tsoc_rst <= rst_sr(1){halt};",
        "",
    ]


def _soc_ports(spec: TopSpec) -> list[str]:
    """Monta as portas do SoC.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    list of str
        As associações de porta.
    """
    regions = external(spec)
    maps = [
        "i_clk_core => clk_core",
        "i_clk_fetch => clk_fetch",
        "i_rst => soc_rst",
        "o_if_addr => if_addr",
        "o_if_rden => if_rden",
        "i_boot_data => boot_data",
    ]
    if "rom" in regions:
        # Com a FLASH NOR o prefixo é `fx_`, porque `FL_ADDR` e `FL_DQ`
        # são portas da placa e o VHDL não distingue maiúsculas. Com
        # várias memórias o SoC fala com o decodificador de faixas.
        fl = "fx" if regions["rom"][1] == "nor" else "fl"
        if parts(spec.platform):
            fl = "fm"
        maps += [
            f"o_flash_addr => {fl}_addr",
            f"o_flash_rden => {fl}_rden",
            f"o_flash_line => {fl}_line",
            f"o_flash_advance => {fl}_adv",
            f"i_flash_ready => {fl}_ready",
            f"i_flash_busy => {fl}_busy",
            f"i_flash_rdata => {fl}_rdata",
            f"i_flash_rdata_x => {fl}_rdx",
        ]
        if flash_ctrl_index(spec) is not None:
            maps += [
                "o_flash_cmd_valid => fcmd_valid",
                "o_flash_cmd_op => fcmd_op",
                "o_flash_cmd_addr => fcmd_addr",
                "i_flash_cmd_busy => fcmd_busy",
                "i_flash_cmd_wel => fcmd_wel",
                "i_flash_cmd_refused => fcmd_refused",
                "i_flash_buf_idx => fcmd_buf_idx",
                "o_flash_buf_data => fcmd_buf_data",
                "i_inval_valid => fcmd_inval_valid",
                "i_inval_first => fcmd_inval_first",
                "i_inval_last => fcmd_inval_last",
            ]
    if "ram" in regions:
        ri = late_fetch.soc_face(spec)
        maps += [
            "o_ramd_addr => rd_addr",
            "o_ramd_wdata => rd_wdata",
            "o_ramd_byteena => rd_be",
            "o_ramd_rden => rd_rden",
            "o_ramd_wren => rd_wren",
            "o_ramd_line => rd_line",
            "o_ramd_advance => rd_adv",
            "o_ramd_wdata_x => rd_wdx",
            "i_ramd_ready => rd_ready",
            "i_ramd_rdata => rd_rdata",
            "i_ramd_rdata_x => rd_rdx",
            f"o_rami_addr => {ri}_addr",
            f"o_rami_rden => {ri}_rden",
            f"o_rami_line => {ri}_line",
            f"o_rami_advance => {ri}_adv",
            f"i_rami_ready => {ri}_ready",
            f"i_rami_rdata => {ri}_rdata",
            f"i_rami_rdata_x => {ri}_rdx",
        ]
    return maps + internal.soc_ports(spec) + _role_ports(spec)


def _role_ports(spec: TopSpec) -> list[str]:
    """Monta as portas do SoC dos papéis de E/S e do console.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    list of str
        As associações de porta.
    """
    maps = [
        f"io_{port.role} => {port.name}"
        for port in role_ports(spec, "switches") + role_ports(spec, "keys")
    ]
    if role_ports(spec, "display"):
        maps += [
            "o_display_hex => display_hex",
            "i_display_tck => display_tck",
            "i_display_tdi => display_tdi",
            "o_display_tdo => display_tdo",
            "i_display_ir_in => display_ir_in",
            "i_display_state_cdr => display_cdr",
            "i_display_state_sdr => display_sdr",
            "i_display_state_udr => display_udr",
            "i_display_state_uir => display_uir",
            "o_display_fail => display_fail",
        ]
    if console(spec) == "jtag":
        maps += [
            "i_uart_tck => uart_tck",
            "i_uart_tdi => uart_tdi",
            "o_uart_tdo => uart_tdo",
            "i_uart_ir_in => uart_ir_in",
            "i_uart_state_cdr => uart_cdr",
            "i_uart_state_sdr => uart_sdr",
            "i_uart_state_udr => uart_udr",
            "i_uart_state_uir => uart_uir",
        ]
    else:
        uart = role_ports(spec, "uart")
        maps += [
            f"i_uart_rx => {uart[0].name}",
            f"o_uart_tx => {uart[1].name}",
        ]
    return maps


def _soc_instance(spec: TopSpec, ext: ExternalTop) -> list[str]:
    """Escreve a instância do SoC.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    list of str
        As linhas.
    """
    generics = ",\n".join(
        f"\t\t\t{g}" for g in [*soc_generics(spec), *ext.generics]
    )
    ports = ",\n".join(f"\t\t\t{m}" for m in [*_soc_ports(spec), *ext.ports])
    return [
        f"\tsoc_inst : entity work.{SOC_ENTITY}",
        f"\t\tgeneric map (\n{generics}\n\t\t)",
        f"\t\tport map (\n{ports}\n\t\t);",
        "",
    ]


def _display_and_led_lines(spec: TopSpec) -> list[str]:
    """Liga os displays ao registrador e os LEDs ao sinal de falha.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    list of str
        As atribuições.
    """
    lines: list[str] = []
    for i, port in enumerate(role_ports(spec, "display")):
        lines.append(
            f"\t{port.name} <= display_hex({7 * i + 6} downto {7 * i});"
        )
    has_display = bool(role_ports(spec, "display"))
    for port in role_ports(spec, "leds"):
        off = "'1'" if port.active == "low" else "'0'"
        fail = "not display_fail" if port.active == "low" else "display_fail"
        if has_display:
            lines.append(f"\t{port.name} <= (0 => {fail}, others => {off});")
        else:
            lines.append(f"\t{port.name} <= (others => {off});")
    return lines


def _io_wiring(spec: TopSpec) -> list[str]:
    """Liga os pinos dos papéis de E/S e do console aos sinais do SoC.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    list of str
        As linhas.
    """
    lines = _display_and_led_lines(spec)
    has_display = bool(role_ports(spec, "display"))
    if has_display:
        lines += [
            "",
            "\t-- Display pela JTAG: nó Virtual JTAG do registrador.",
            "\tdisplay_vjtag : entity work.virtual_jtag",
            f"\t\tgeneric map (instance_index => {DISPLAY_JTAG_INSTANCE}, "
            'auto_instance_index => "NO", ir_width => 2)',
            "\t\tport map (o_tck => display_tck, o_tdi => display_tdi, "
            "i_tdo => display_tdo, o_ir_in => display_ir_in,",
            "\t\t\to_state_cdr => display_cdr, o_state_sdr => display_sdr, "
            "o_state_udr => display_udr, o_state_uir => display_uir);",
        ]
    if console(spec) == "jtag":
        lines += [
            "",
            "\t-- Console pela JTAG: nó Virtual JTAG da UART.",
            "\tuart_vjtag : entity work.virtual_jtag",
            f"\t\tgeneric map (instance_index => {UART_JTAG_INSTANCE}, "
            'auto_instance_index => "NO", ir_width => 2)',
            "\t\tport map (o_tck => uart_tck, o_tdi => uart_tdi, "
            "i_tdo => uart_tdo, o_ir_in => uart_ir_in,",
            "\t\t\to_state_cdr => uart_cdr, o_state_sdr => uart_sdr, "
            "o_state_udr => uart_udr, o_state_uir => uart_uir);",
        ]
    return [*lines, ""]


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


def _nor_backend(spec: TopSpec, notes: list[str]) -> tuple[list[str], str]:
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


def _flash_backend(
    spec: TopSpec,
    fields: dict[str, Any],
    latency: dict[str, Any],
    sized: FlashStorage | None = None,
) -> tuple[list[str], str]:
    """Escreve o backend emulado da FLASH.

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
        A latência da FLASH emulada.
    sized : FlashStorage, optional
        O armazenamento; sem ele, o da região da FLASH.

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


def _sram_code(spec: TopSpec, face: str, delta: int) -> tuple[list[str], str]:
    """Declara a face de leitura de instruções e a liga à SRAM.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    face : str
        `fl` com uma memória de instruções, `sr` entre várias.
    delta : int
        O endereço do SoC menos o byte do chip.

    Returns
    -------
    tuple of (list of str, str)
        Os sinais e o corpo.
    """
    signals = backends.template("code_face_signals").format(face=face)
    declared = signals.rstrip().split("\n")
    cached = _cached(spec)
    if not cached:
        declared.append("\tsignal sxc_served : std_logic;")
    return declared, sram_chip.code_glue(face, delta, cached)


def _cached(spec: TopSpec) -> bool:
    """Diz se a busca passa pela cache de instruções."""
    choice = memory_choice.resolve(spec.platform)
    return choice is None or choice.has_icache


def _sram_side(spec: TopSpec, region: str) -> tuple[list[str], str]:
    """Liga um lado de uma memória só que está na SRAM compartilhada."""
    use = sram_split.uses(spec.platform)[region]
    if region == "rom":
        return _sram_code(spec, "fl", use.base - use.offset)
    signals = backends.template("soc_ram_signals").rstrip().split("\n")
    return signals, sram_chip.data_glue(spec, use.base - use.offset)


def _part_block(spec: TopSpec, part: Part, notes: list[str]) -> segments.Block:
    """Escreve o backend de uma das várias memórias de instrução.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    part : Part
        A memória.
    notes : list of str
        Recebe os avisos.

    Returns
    -------
    segments.Block
        Os sinais e o corpo, com os nomes da face da memória.

    Raises
    ------
    InputError
        Se a placa não tem como ligar o chip, porque a faixa dele
        ficaria sem resposta.
    """
    if part.direct:
        return internal.first_of_several()
    if part.device is None and part.index:
        return segments.emulated(part)
    if part.device == "sram":
        use = sram_split.uses(spec.platform)["rom"]
        found = _sram_code(spec, "sr", part.base - use.offset)
        return segments.Block(*found)
    if part.device is None:
        fields = cast(dict[str, Any], spec.platform["memory"]["rom"])
        sized = flash_storage(part.base, part.size)
        found = _flash_backend(spec, fields, part.latency, sized)
        return segments.first_emulated(segments.Block(*found), part)
    maker = sdram_backend if part.device == "sdram" else _nor_backend
    signals, body = maker(spec, notes)
    if not body:
        raise InputError(f"E instruction memory {part.index}: {notes[-1]}")
    block = segments.Block(signals, body)
    if part.device == "sdram":
        return segments.sdram(block)
    return segments.nor(
        block,
        part,
        flash_ctrl_index(spec) is not None,
        _first_on_bus(spec),
    )


def _first_on_bus(spec: TopSpec) -> int:
    """Dá a posição da primeira memória de instruções no barramento."""
    return 0 if direct_window(spec.platform) is None else 1


def _commanded(spec: TopSpec, several: list[Part]) -> bool:
    """Diz se o barramento atende o controlador de FLASH."""
    first = several[_first_on_bus(spec)]
    return first.device == "nor"


def _instruction_memories(
    spec: TopSpec, notes: list[str]
) -> tuple[list[str], str]:
    """Escreve várias memórias de instrução e o decodificador delas.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    notes : list of str
        Recebe os avisos.

    Returns
    -------
    tuple of (list of str, str)
        Os sinais e o corpo.
    """
    several = parts(spec.platform)
    blocks = [_part_block(spec, part, notes) for part in several]
    notes += segments.notes_of(several)
    found = segments.compose(spec, blocks)
    idle = internal.no_flash_chip(spec, _commanded(spec, several))
    return [*found.signals, *idle.signals], f"{found.body}{idle.body}"


def _region_backend(
    spec: TopSpec, region: str, notes: list[str]
) -> tuple[list[str], str]:
    """Escreve o backend de uma região externa.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    region : str
        `rom` ou `ram`.
    notes : list of str
        Recebe os avisos.

    Returns
    -------
    tuple of (list of str, str)
        Sinais e corpo; vazios quando não há entidade para o backend.
    """
    backend, device = external(spec)[region]
    fields = cast(dict[str, Any], spec.platform["memory"][region])
    latency = cast(dict[str, Any], fields.get("latency") or {})
    if region == "rom" and backend == "emulado":
        return _flash_backend(spec, fields, latency)
    if region == "ram" and backend == "emulado":
        body = backends.template("ram_body").format(
            latency=latency.get("first", 0)
        )
        if fields.get("storage") == "lut":
            body = lut.swap(
                body,
                "ram_store_inst",
                "lut_ram_store",
                style=lut.ram_style(spec.has_mlab),
            )
        return backends.template("ram_signals").rstrip().split("\n"), body
    rom_device = external(spec).get("rom", ("", ""))[1]
    if (region, device) == ("ram", "sdram") and rom_device == "sdram":
        # A FLASH e a RAM dividem um só controlador, o da FLASH.
        return [], ""
    maker = {
        ("rom", "sdram"): sdram_backend,
        ("ram", "sdram"): sdram_backend,
        ("rom", "nor"): _nor_backend,
    }.get((region, device))
    if maker is not None:
        return maker(spec, notes)
    notes.append(
        f"W region {region}: backend {backend} {device} has no entity yet "
        "(M.5); the region was left idle"
    )
    return [], ""


def _data_memories(spec: TopSpec, notes: list[str]) -> tuple[list[str], str]:
    """Escreve várias memórias de dados e os decodificadores delas.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    notes : list of str
        Recebe os avisos.

    Returns
    -------
    tuple of (list of str, str)
        Os sinais e o corpo.

    Raises
    ------
    InputError
        Se a placa não tem como ligar a SDRAM.
    """
    controller = segments.Block([], "")
    rom_device = external(spec).get("rom", ("", ""))[1]
    # Com a FLASH na SDRAM, o lado de instruções já escreveu o
    # controlador, com as faces dos dados.
    written = rom_device == "sdram" or sdram_part(spec.platform) is not None
    if data_sdram_part(spec.platform) is not None and not written:
        signals, body = sdram_backend(spec, notes)
        if not body:
            raise InputError(f"E data memory: {notes[-1]}")
        controller = segments.Block(signals, body)
    found = data_segments.compose(spec, controller)
    return found.signals, found.body


def _side_backend(
    spec: TopSpec, region: str, notes: list[str]
) -> tuple[list[str], str]:
    """Escreve o backend de um lado, de uma ou de várias memórias.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    region : str
        `rom` ou `ram`.
    notes : list of str
        Recebe os avisos.

    Returns
    -------
    tuple of (list of str, str)
        Sinais e corpo; vazios na RAM da SDRAM que já saiu com as
        memórias de instrução.
    """
    if region == "rom" and parts(spec.platform):
        return _instruction_memories(spec, notes)
    if region == "ram" and data_parts(spec.platform):
        return _data_memories(spec, notes)
    if region in sram_split.uses(spec.platform):
        return _sram_side(spec, region)
    shared = sdram_part(spec.platform) is not None
    if region == "ram" and external(spec)[region][1] == "sdram" and shared:
        return [], ""
    return _region_backend(spec, region, notes)


def _memory_backends(
    spec: TopSpec, notes: list[str]
) -> tuple[list[str], list[str]]:
    """Escreve o backend de cada lado e o subsistema da SRAM.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    notes : list of str
        Recebe os avisos.

    Returns
    -------
    tuple of (list of str, list of str)
        Os sinais e os corpos.
    """
    signals: list[str] = []
    bodies: list[str] = []
    for region in external(spec):
        sigs, body = _side_backend(spec, region, notes)
        signals += sigs
        bodies.append(body)
    sram_signals, sram_body = sram_chip.system(spec, notes)
    # Um corpo vazio poria uma linha em branco no topo de quem não usa.
    if sram_body:
        bodies.append(sram_body)
    return signals + sram_signals, bodies


def render_top(spec: TopSpec) -> RenderedTop:
    """Escreve o topo da placa.

    Parameters
    ----------
    spec : TopSpec
        As portas, os relógios e a plataforma.

    Returns
    -------
    RenderedTop
        O texto do arquivo `.vhd` e os avisos.
    """
    notes: list[str] = []
    ext = external_top(spec)
    signals, bodies = _memory_backends(spec, notes)
    aligned = late_fetch.block(spec)
    signals += aligned.signals
    if aligned.body:
        bodies.append(aligned.body)
    inside = internal.blocks(spec)
    signals += inside.signals
    if inside.body:
        bodies.append(inside.body)
    declared = "\n".join(signals)
    halts = [n for n in ("flash_halt", sram_chip.HALT) if n in declared]
    # Com a primeira memória dentro do núcleo, o bloco do boot só
    # entrega o dado à escolha entre os dois.
    boot_q = "boot_data" if direct_window(spec.platform) is None else "boot_q"
    package = _package(spec.platform)
    header = [
        "-- " + "=" * 77,
        f"-- Topo da placa {spec.entity} (arquivo gerado, não edite)",
        "--",
        "-- Só liga o PLL, o SoC, um backend por região e o anel de pinos.",
        "-- " + "=" * 77,
        "",
        "library ieee;",
        "use ieee.std_logic_1164.all;",
        "use ieee.numeric_std.all;",
        "use work.utils_pkg.all;",
        f"use work.{package}.all;",
        "",
    ]
    arch = [
        f"architecture structural of {spec.entity} is",
        *_declarations(spec),
        *signals,
        *ext.signals,
        "begin",
        "",
        *_pll_and_reset(spec, halts),
        *_soc_instance(spec, ext),
        "\t-- Boot memory: bloco do FPGA lido pela busca de instrução.",
        "\tboot_inst : entity work.boot_memory",
        "\t\tgeneric map (size_bytes => BOOT_MEMORY_SIZE_BYTES)",
        "\t\tport map (",
        "\t\t\ti_address => if_addr(log2_exact(BOOT_MEMORY_SIZE_BYTES) - 3 "
        "downto 0), i_clk => clk_fetch,",
        "\t\t\ti_rden => if_rden, i_wren => '0', "
        f"i_data => (others => '0'), o_q => {boot_q}",
        "\t\t);",
        "",
        *_io_wiring(spec),
        *bodies,
        *ext.body,
        "end architecture;",
        "",
    ]
    text = "\n".join([*header, *_entity(spec), *arch])
    return RenderedTop(text, [*notes, *ext.notes])

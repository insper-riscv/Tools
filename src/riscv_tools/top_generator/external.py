"""Instancia no topo os periféricos externos da plataforma.

Cada entrada de `peripherals` com um `kind` externo (ver
`riscv_tools.memory_map.kinds`) vira uma instância de uma entidade do
`Peripherals`, ligada aos pinos do papel da placa e a um barramento
externo do SoC.

O barramento externo é o contrato com o SoC. Os generics `ext_indices`
e `ext_irq_ids` recebem as tabelas `EXT_INDICES` e `EXT_IRQ_IDS` do
pacote do mapa, e `ext_addr_width` a largura do endereço de palavra.
As portas do SoC são `o_ext_addr`, `o_ext_wdata`, `o_ext_byteena`,
`o_ext_we` e `o_ext_re` (um bit por periférico, na ordem das tabelas),
`i_ext_rdata` (32 bits por periférico) e `i_ext_irq`. O periférico de
posição `<NOME>_EXT_POS` lê e escreve as fatias dele.

Os pinos bidirecionais (`inout`) saem por `'Z'` com a habilitação da
entidade, e o open drain do I2C leva o `'0'` ou solta o pino.
"""

from dataclasses import dataclass, field
from typing import Any

from riscv_tools.board_inputs import InputError
from riscv_tools.board_ports import Port
from riscv_tools.memory_map.board_gpio import (
    board_gpio_list,
    io_block_list,
)
from riscv_tools.memory_map.external import external_list
from riscv_tools.memory_map.kind_fields import FieldSpec
from riscv_tools.memory_map.kinds import (
    EXTERNAL,
    MISSING_ENTITIES,
    PIXEL_ENTITIES,
    SERIAL_ENTITIES,
    Variant,
)
from riscv_tools.top_generator.board_gpio import gpio_address_bits, gpio_lines
from riscv_tools.top_generator.io_blocks import io_block_bits, io_block_lines
from riscv_tools.top_generator.spec import TopSpec
from riscv_tools.top_generator.wiring import Wiring, wire

# Entidades sem o sinal `i_read` e as que têm `i_byteena` e relógio de
# pixel.
NO_READ = frozenset(
    {"video", "hdmi_tx", "hdmi_tmds_tx", "adc128s022", "ltc2308", "adxl345"}
)
WITH_PIXEL = PIXEL_ENTITIES
_WORD = 32
_HZ = 1_000_000_000
# Os generics de tempo do PS/2 contam ciclos, e os valores padrão da
# entidade valem para um relógio de 50 MHz (160 ns de filtro, 120 us de
# inibição, 20 ms de limite do quadro, 2 s de inicialização do mouse e
# 100 ms de limite do pacote). Cada um é refeito para o relógio do
# núcleo.
_PS2_BASE_HZ = 50_000_000
_PS2_CYCLES = {
    "filter_cycles": 8,
    "inhibit_cycles": 6000,
    "timeout_cycles": 1_000_000,
}
_PS2_MOUSE_CYCLES = {
    "init_timeout_cycles": 100_000_000,
    "packet_timeout_cycles": 5_000_000,
}
_PS2_TABLES = {
    "ps2_keyboard": _PS2_CYCLES,
    "ps2_mouse_top": {**_PS2_CYCLES, **_PS2_MOUSE_CYCLES},
}


@dataclass
class ExternalTop:
    """O que os periféricos externos acrescentam ao topo.

    Attributes
    ----------
    generics : list of str
        Generics do SoC.
    ports : list of str
        Associações das portas do barramento externo do SoC.
    signals : list of str
        Declarações da arquitetura.
    body : list of str
        As instâncias e as atribuições.
    notes : list of str
        Avisos dos periféricos que ficaram fora.
    """

    generics: list[str] = field(default_factory=list[str])
    ports: list[str] = field(default_factory=list[str])
    signals: list[str] = field(default_factory=list[str])
    body: list[str] = field(default_factory=list[str])
    notes: list[str] = field(default_factory=list[str])


def _hz(spec: TopSpec) -> int:
    """Dá a frequência do relógio do núcleo, em hertz."""
    core = spec.plan.get("core")
    return round(_HZ / float(core.period_ns)) if core else 50_000_000


def _literal(field_spec: FieldSpec, value: Any) -> str:
    """Escreve o valor de um campo como literal VHDL.

    Parameters
    ----------
    field_spec : FieldSpec
        O campo, cujo tipo diz a forma do literal.
    value : Any
        O valor lido da plataforma, já validado pelo tipo.

    Returns
    -------
    str
        `true` ou `false` para booleano, o número para inteiro, a cadeia
        entre aspas para `choice` e `hex`, e a cadeia de 7 bits para o
        endereço I2C.
    """
    if field_spec.type == "bool":
        return str(value).lower()
    if field_spec.type == "addr7":
        return f'"{int(value):07b}"'
    if field_spec.type in ("choice", "hex"):
        return f'"{value}"'
    return str(value)


def instance_generics(
    spec: TopSpec, item: dict[str, Any], variant: Variant, kind: Any
) -> list[str]:
    """Escreve os generics de uma entidade.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    item : dict of {str: Any}
        A entrada de `peripherals`.
    variant : Variant
        A entidade.
    kind : ExternalKind
        O kind, com os campos que viram generics.

    Returns
    -------
    list of str
        As associações: o relógio, os campos do kind e, no `spi`, o
        número de selecionadores.
    """
    out: list[str] = []
    if variant.clock_generic:
        out.append(f"{variant.clock_generic} => {_hz(spec)}")
    for field_spec in kind.fields:
        if field_spec.name not in item:
            continue
        value = item[field_spec.name]
        text = _literal(field_spec, value)
        out.append(f"{field_spec.generic} => {text}")
    if spec.video is not None and variant.entity == "video":
        out += spec.video.entity_generics()
    for name, at_base in _PS2_TABLES.get(variant.entity, {}).items():
        if name in item:
            continue
        out.append(f"{name} => {-(-at_base * _hz(spec) // _PS2_BASE_HZ)}")
    return out


def _bus_maps(variant: Variant, name: str, bits: int) -> list[str]:
    """Escreve a parte do `port map` que liga o barramento externo."""
    pos = f"{name.upper()}_EXT_POS"
    maps = [
        "i_clk => clk_core",
        "i_rst => soc_rst",
        f"i_write => ext_we({pos})",
        f"i_address => ext_addr({bits - 1} downto 0)",
        "i_data_in => ext_wdata",
        f"o_data_out => ext_rdata({_WORD} * {pos} + {_WORD - 1} downto "
        f"{_WORD} * {pos})",
    ]
    if variant.entity not in NO_READ:
        maps.append(f"i_read => ext_re({pos})")
    if variant.entity in WITH_PIXEL:
        maps.append("i_byteena => ext_byteena")
    return maps


def _lanes_generic(item: dict[str, Any], width: int) -> list[str]:
    """Dá o generic `lanes` da câmera, que segue a largura do pino `d`.

    Parameters
    ----------
    item : dict of {str: Any}
        A entrada de `peripherals`.
    width : int
        Os bits do pino `d` da placa, um por lane.

    Returns
    -------
    list of str
        A associação, vazia quando a entrada já a escreveu (o gerador
        de generics a emitiu).

    Raises
    ------
    InputError
        Se `lanes` da entrada difere da largura do pino.
    """
    written = item.get("lanes")
    if written is None:
        return [f"lanes => {width}"]
    if int(written) != width:
        raise InputError(
            f"E peripheral {item['name']}: lanes {written} differs from "
            f"the {width} lanes of the board pin d"
        )
    return []


def _missing_clock(spec: TopSpec, variant: Variant) -> str:
    """Diz qual relógio de vídeo a entidade pede e o plano não tem.

    Parameters
    ----------
    spec : TopSpec
        O topo, com o plano de relógios.
    variant : Variant
        A entidade.

    Returns
    -------
    str
        `a pixel clock` ou `the serial clock (pixel_x5)`; vazio quando o
        plano tem o que a entidade pede.
    """
    if variant.entity in WITH_PIXEL and spec.plan.get("pixel") is None:
        return "a pixel clock"
    if variant.entity in SERIAL_ENTITIES and spec.plan.get("pixel_x5") is None:
        return "the serial clock (pixel_x5)"
    return ""


def _instance(
    spec: TopSpec,
    item: dict[str, Any],
    pins: dict[str, Port],
    notes: list[str],
) -> Wiring | None:
    """Escreve a instância de um periférico externo.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    item : dict of {str: Any}
        A entrada de `peripherals`.
    pins : dict of {str: Port}
        As portas da placa do periférico, por pino do papel.
    notes : list of str
        Recebe o aviso de quem fica fora.

    Returns
    -------
    Wiring or None
        As linhas; `None` quando o periférico fica fora.
    """
    name = str(item["name"])
    kind = EXTERNAL[str(item["kind"])]
    variant = kind.variant(item)
    if variant is None:
        return None
    pixel = spec.plan.get("pixel")
    missing = _missing_clock(spec, variant)
    if missing:
        notes.append(
            f"W peripheral {name}: {kind.name} needs {missing} and the "
            "clock plan has none; left out"
        )
        return None
    taken = frozenset(port.name.lower() for port in spec.ports)
    wired = wire(variant, item, pins, taken)
    generics = instance_generics(spec, item, variant, kind)
    if variant.entity == "mipi":
        generics += _lanes_generic(item, pins["d"].width)
    maps = _bus_maps(variant, name, variant.addr_bits) + wired.maps
    if kind.irq:
        maps.append(f"o_irq => ext_irq({name.upper()}_EXT_POS)")
    if pixel is not None and variant.entity in WITH_PIXEL:
        maps.append("i_pixel_clk => clk_pixel")
    if variant.entity in SERIAL_ENTITIES:
        maps.append("i_serial_clk => clk_pixel_x5")
    text = [
        f"\tinst_{name.lower()} : entity work.{variant.entity}",
    ]
    if generics:
        text.append("\t\tgeneric map (" + ", ".join(generics) + ")")
    text.append(
        "\t\tport map (\n"
        + ",\n".join(f"\t\t\t{m}" for m in maps)
        + "\n\t\t);"
    )
    wired.body = [*text, *(f"\t{line}" for line in wired.body)]
    return wired


def external_top(spec: TopSpec) -> ExternalTop:
    """Monta o que os periféricos externos acrescentam ao topo.

    Parameters
    ----------
    spec : TopSpec
        O topo, com as portas que o `board_ports` montou.

    Returns
    -------
    ExternalTop
        Vazio sem periférico externo na plataforma.
    """
    gpios = board_gpio_list(spec.platform)
    blocks = io_block_list(spec.platform)
    items = external_list(spec.platform) + gpios + blocks
    result = ExternalTop()
    if not items:
        return result
    bits = max(
        (
            v.addr_bits
            for i in items
            if i.get("kind") not in ("gpio", "seg_display")
            and (v := EXTERNAL[str(i["kind"])].variant(i))
        ),
        default=1,
    )
    bits = max(bits, gpio_address_bits(spec, gpios))
    bits = max(bits, io_block_bits(spec, blocks))
    count = len(items)
    result.generics = [
        "ext_indices => EXT_INDICES",
        "ext_irq_ids => EXT_IRQ_IDS",
        f"ext_addr_width => {bits}",
    ]
    result.ports = [
        "o_ext_addr => ext_addr",
        "o_ext_wdata => ext_wdata",
        "o_ext_byteena => ext_byteena",
        "o_ext_we => ext_we",
        "o_ext_re => ext_re",
        "i_ext_rdata => ext_rdata",
        "i_ext_irq => ext_irq",
    ]
    result.signals = [
        "\t-- Periféricos externos: sinais.",
        f"\tsignal ext_addr : std_logic_vector({bits - 1} downto 0);",
        f"\tsignal ext_wdata : std_logic_vector({_WORD - 1} downto 0);",
        "\tsignal ext_byteena : std_logic_vector(3 downto 0);",
        f"\tsignal ext_we, ext_re, ext_irq : "
        f"std_logic_vector({count} - 1 downto 0);",
        "\tsignal ext_rdata : "
        f"std_logic_vector({_WORD * count - 1} downto 0);",
    ]
    result.body.append("\t-- Periféricos externos: instâncias.")
    for item in items:
        _place(spec, item, result)
    result.body.append("\t-- Periféricos externos: fim.")
    return result


def _silence(name: str, result: ExternalTop) -> None:
    """Zera o que um periférico fora do topo deixa no barramento."""
    pos = f"{name.upper()}_EXT_POS"
    result.body += [
        f"\text_rdata({_WORD} * {pos} + {_WORD - 1} downto "
        f"{_WORD} * {pos}) <= (others => '0');",
        f"\text_irq({pos}) <= '0';",
        "",
    ]


def _place_gpio(
    spec: TopSpec, item: dict[str, Any], result: ExternalTop
) -> None:
    """Instancia um banco de GPIO de expansão."""
    lines, local = gpio_lines(spec, item)
    result.signals += [f"\t{s}" for s in local if s.startswith("signal ")]
    result.body += [f"\t{s}" for s in local if "<=" in s]
    result.body += lines


def _place(spec: TopSpec, item: dict[str, Any], result: ExternalTop) -> None:
    """Instancia um periférico ou zera o que ele deixa no barramento."""
    name = str(item["name"])
    if item in io_block_list(spec.platform):
        lines, signals = io_block_lines(spec, item)
        result.signals += [f"\t{s}" for s in signals]
        result.body += lines
        return
    if item.get("kind") == "gpio":
        _place_gpio(spec, item, result)
        return
    pins = {p.pin: p for p in spec.ports if p.owner == name}
    variant = EXTERNAL[str(item["kind"])].variant(item)
    wired = None
    if variant is not None and variant.entity in MISSING_ENTITIES:
        raise InputError(
            f"E peripheral {name}: {item['kind']} cannot be generated, "
            f"{MISSING_ENTITIES[variant.entity]}"
        )
    if pins:
        wired = _instance(spec, item, pins, result.notes)
    if wired is None:
        _silence(name, result)
        return
    result.signals += [f"\t{s}" for s in wired.signals]
    result.body += [*wired.body, ""]
    if not EXTERNAL[str(item["kind"])].irq:
        result.body.append(f"\text_irq({name.upper()}_EXT_POS) <= '0';")

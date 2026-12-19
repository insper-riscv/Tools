"""Liga os blocos `gpio` e `seg_display` aos pinos dos papéis da placa.

São os blocos de `leds`, `switches`, `keys` e `display` que o
`new-project` pede. Cada um é uma instância no barramento de periféricos
externos do SoC. Os de expansão (só o papel `gpio`) ficam no
`board_gpio`.
"""

from typing import Any, NamedTuple

from riscv_tools.board_inputs import InputError
from riscv_tools.board_ports import Port
from riscv_tools.memory_map.board_gpio import block_roles, io_block_list
from riscv_tools.memory_map.groups import expand, problems
from riscv_tools.top_generator.spec import TopSpec, role_ports

_WORD = 32
_GROUP_WORD_BITS = 4
_DISPLAY_BITS = 8
_MAX_PINS = 255
_MAX_DIGITS = 8
_SEGMENTS_WITH_DOT = 8
_DIRECTIONS = {"in": "01", "out": "10", "inout": "00"}


def _ports(spec: TopSpec, item: dict[str, Any]) -> list[Port]:
    """Dá as portas de um bloco, na ordem em que os pinos se numeram.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    item : dict of {str: Any}
        O bloco.

    Returns
    -------
    list of Port
        As portas dos papéis do bloco.

    Raises
    ------
    InputError
        Se o bloco não tem pinos na placa ou outro bloco usa o mesmo
        papel.
    """
    name = str(item["name"])
    roles = block_roles(item)
    others = [
        other
        for other in io_block_list(spec.platform)
        if str(other["name"]) != name
    ]
    shared = sorted(
        {r for other in others for r in block_roles(other)} & set(roles)
    )
    if shared:
        raise InputError(
            f"peripheral {name}: another block already uses the role "
            f"{', '.join(shared)}"
        )
    ports = [port for role in roles for port in role_ports(spec, role)]
    if not ports:
        raise InputError(f"peripheral {name}: the top has no pins for it")
    return ports


def _groups(item: dict[str, Any], count: int) -> list[list[int]]:
    """Confere os grupos do bloco contra os pinos ou dígitos."""
    name = str(item["name"])
    try:
        groups = expand(item["groups"], count)
    except ValueError as error:
        raise InputError(f"peripheral {name}: {error}") from error
    found = problems(name, groups, count)
    if found or not groups:
        raise InputError(f"peripheral {name}: invalid groups: {found}")
    return groups


def io_block_bits(spec: TopSpec, items: list[dict[str, Any]]) -> int:
    """Dá a largura de endereço que os blocos pedem.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    items : list of dict of {str: Any}
        Os blocos.

    Returns
    -------
    int
        1 sem blocos; 8 com um `seg_display`, senão os bits da palavra
        e do grupo do maior bloco de GPIO.
    """
    bits = 1
    for item in items:
        if item["kind"] == "seg_display":
            bits = max(bits, _DISPLAY_BITS)
            continue
        count = sum(p.width for p in _ports(spec, item))
        last = len(_groups(item, count)) - 1
        bits = max(bits, _GROUP_WORD_BITS + last.bit_length())
    return bits


def _vector(width: int) -> str:
    """Escreve o tipo de um sinal de `width` bits."""
    return f"std_logic_vector({width - 1} downto 0)"


def _fields(groups: list[list[int]]) -> tuple[str, str, int]:
    """Escreve os generics `group_sizes` e `group_members`."""
    members = [pin for group in groups for pin in group]
    sizes = "".join(f"{len(g):02x}" for g in reversed(groups))
    listed = "".join(f"{pin:02x}" for pin in reversed(members))
    return sizes, listed, len(members)


def _bus(name: str) -> list[str]:
    """Liga o bloco ao barramento dos periféricos externos."""
    pos = f"{name.upper()}_EXT_POS"
    return [
        "i_clk => clk_core",
        "i_rst => soc_rst",
        "i_data_in => ext_wdata",
        f"i_write => ext_we({pos})",
    ]


def _instance(
    name: str, entity: str, generics: list[str], maps: list[str]
) -> list[str]:
    """Escreve a instância de um bloco e a sua linha de interrupção."""
    return [
        f"\t{name.lower()}_inst : entity work.{entity}",
        "\t\tgeneric map (",
        ",\n".join(f"\t\t\t{g}" for g in generics),
        "\t\t)",
        "\t\tport map (",
        ",\n".join(f"\t\t\t{m}" for m in maps),
        "\t\t);",
        f"\text_irq({name.upper()}_EXT_POS) <= '0';",
        "",
    ]


class _Pins(NamedTuple):
    """A ligação dos pinos de um banco às portas da placa."""

    signals: list[str]
    body: list[str]
    maps: list[str]
    directions: list[str]
    low: list[str]


def _slice(first: int, port: Port) -> str:
    """Escreve os pinos do banco que uma porta ocupa."""
    if not port.vector:
        return f"({first})"
    return f"({first + port.width - 1} downto {first})"


def _pins(name: str, ports: list[Port]) -> _Pins:
    """Liga as portas, na ordem dos pinos do banco.

    O formal é `inout`: uma porta `in` ou `out` passa por um sinal
    local, que o banco lê ou dirige.

    Parameters
    ----------
    name : str
        O nome do bloco.
    ports : list of Port
        As portas do bloco.

    Returns
    -------
    _Pins
        Os sinais locais, as atribuições, o `port map` e, para cada
        pino, a direção e a polaridade.
    """
    wired = _Pins([], [], [], [], [])
    for port in ports:
        pins = _slice(len(wired.low), port)
        wired.directions.extend([_DIRECTIONS[port.direction]] * port.width)
        wired.low.extend(["1" if port.active == "low" else "0"] * port.width)
        if port.direction == "inout":
            wired.maps.append(f"io_gpio_pins{pins} => {port.name}")
            continue
        pad = f"{name.lower()}_{port.name.lower()}_pad"
        kind = _vector(port.width) if port.vector else "std_logic"
        wired.signals.append(f"signal {pad} : {kind};")
        read = port.direction == "in"
        target, value = (pad, port.name) if read else (port.name, pad)
        wired.body.append(f"\t{target} <= {value};")
        wired.maps.append(f"io_gpio_pins{pins} => {pad}")
    return wired


def _gpio_lines(
    spec: TopSpec, item: dict[str, Any]
) -> tuple[list[str], list[str]]:
    """Instancia o banco de GPIO de um papel e liga os pinos."""
    name = str(item["name"])
    ports = _ports(spec, item)
    count = sum(p.width for p in ports)
    if count > _MAX_PINS:
        raise InputError(f"peripheral {name}: at most {_MAX_PINS} pins")
    groups = _groups(item, count)
    sizes, members, total = _fields(groups)
    pos = f"{name.upper()}_EXT_POS"
    wired = _pins(name, ports)
    bits = _GROUP_WORD_BITS + (len(groups) - 1).bit_length()
    generics = [
        f"pin_count => {count}, group_count => {len(groups)}",
        f"member_count => {total}",
        f'group_sizes => x"{sizes}"',
        f'group_members => x"{members}"',
        f'pin_dirs => "{"".join(reversed(wired.directions))}"',
        f'pin_active_low => "{"".join(reversed(wired.low))}"',
    ]
    wiring = [
        *_bus(name),
        f"i_address => ext_addr({bits - 1} downto 0)",
        f"i_read => ext_re({pos})",
        f"o_data_out => ext_rdata({_WORD} * {pos} + {_WORD - 1} downto "
        f"{_WORD} * {pos})",
        "o_irq => open",
        *wired.maps,
    ]
    wired.body.extend(_instance(name, "gpio", generics, wiring))
    return wired.body, wired.signals


def _idle_jtag(name: str, pad: str) -> list[str]:
    """Liga o `seg_display` ao barramento, com o Virtual JTAG parado.

    O hospedeiro não lê os dígitos de um bloco.
    """
    pos = f"{name.upper()}_EXT_POS"
    return [
        *_bus(name),
        f"i_address => ext_addr({_DISPLAY_BITS - 1} downto 0)",
        f"o_rdata => ext_rdata({_WORD} * {pos} + {_WORD - 1} downto "
        f"{_WORD} * {pos})",
        "i_tck => '0'",
        "i_tdi => '0'",
        "o_tdo => open",
        'i_ir_in => "00"',
        "i_state_cdr => '0'",
        "i_state_sdr => '0'",
        "i_state_udr => '0'",
        "i_state_uir => '0'",
        "o_value => open",
        "o_fail => open",
        f"o_hex => {pad}",
        "o_dp => open",
    ]


def _display_lines(
    spec: TopSpec, item: dict[str, Any]
) -> tuple[list[str], list[str]]:
    """Instancia o registrador dos displays de sete segmentos."""
    name, ports = str(item["name"]), _ports(spec, item)
    digits = len(ports)
    if digits > _MAX_DIGITS:
        raise InputError(f"peripheral {name}: at most {_MAX_DIGITS} digits")
    groups = _groups(item, digits)
    sizes, members, total = _fields(groups)
    width = ports[0].width
    pad = f"{name.lower()}_segments"
    generics = [
        f"digits => {digits}",
        f"active_low => {str(ports[0].active == 'low').lower()}",
        f"group_count => {len(groups)}",
        f"member_count => {total}",
        f'group_sizes => x"{sizes}"',
        f'group_members => x"{members}"',
        f"opt_dp => {str(width == _SEGMENTS_WITH_DOT).lower()}",
    ]
    body = [
        f"\t{port.name} <= {pad}({width * (i + 1) - 1} downto {width * i});"
        for i, port in enumerate(ports)
    ]
    body += _instance(name, "seg_display", generics, _idle_jtag(name, pad))
    return body, [f"signal {pad} : {_vector(width * digits)};"]


def io_block_lines(
    spec: TopSpec, item: dict[str, Any]
) -> tuple[list[str], list[str]]:
    """Instancia um bloco de um papel de E/S.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    item : dict of {str: Any}
        Um bloco de `io_block_list`.

    Returns
    -------
    tuple of (list of str, list of str)
        As linhas do corpo e as declarações de sinais.
    """
    if item["kind"] == "seg_display":
        return _display_lines(spec, item)
    return _gpio_lines(spec, item)

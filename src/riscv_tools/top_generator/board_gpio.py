"""Liga um banco de GPIO adaptável aos pinos numerados de expansão."""

from typing import Any

from riscv_tools.board_inputs import InputError
from riscv_tools.board_ports import Port
from riscv_tools.memory_map.groups import expand, problems
from riscv_tools.top_generator.spec import TopSpec, role_ports

_MAX_FIELDS = 255
_GROUP_WORD_BITS = 4


def gpio_groups(spec: TopSpec, item: dict[str, Any]) -> list[list[int]]:
    """Valida os membros dos grupos contra as portas físicas da placa."""
    count = sum(p.width for p in role_ports(spec, "gpio"))
    if not 1 <= count <= _MAX_FIELDS:
        raise InputError(
            f"GPIO {item['name']}: board needs 1..255 expansion pins"
        )
    groups = expand(item["groups"], count)
    found = problems(str(item["name"]), groups, count)
    if (
        found
        or not groups
        or len(groups) > _MAX_FIELDS
        or sum(map(len, groups)) > _MAX_FIELDS
    ):
        raise InputError(f"GPIO {item['name']}: invalid groups: {found}")
    return groups


def gpio_address_bits(spec: TopSpec, items: list[dict[str, Any]]) -> int:
    """Valida bancos disjuntos e devolve a largura de endereço deles."""
    claimed: set[int] = set()
    bits = 1
    for item in items:
        groups = gpio_groups(spec, item)
        pins = {pin for group in groups for pin in group}
        if claimed & pins:
            raise InputError(
                "Expansion GPIO blocks claim the same physical pin"
            )
        claimed |= pins
        bits = max(bits, _GROUP_WORD_BITS + (len(groups) - 1).bit_length())
    return bits


def _read_only(port: Port) -> bool:
    """Diz se o banco não pode dirigir os pinos de uma porta."""
    return port.direction == "in" or bool(port.alias)


def _port_wiring(name: str, port: Port, offset: int) -> tuple[str, list[str]]:
    """Liga uma porta da placa aos pinos do banco a partir de `offset`.

    Parameters
    ----------
    name : str
        O nome do bloco, em minúsculas.
    port : Port
        A porta da placa.
    offset : int
        O número do primeiro pino dela no banco.

    Returns
    -------
    tuple of (str, list of str)
        A associação do `port map` e, numa porta só de entrada, as
        linhas do sinal local.

    Raises
    ------
    InputError
        Se a porta é só de saída ou ativa em nível baixo.
    """
    if port.direction == "out" or port.active != "high":
        raise InputError(
            f"GPIO {name.upper()}: expected active-high inout or input "
            "expansion pins"
        )
    pins = (
        f"({offset + port.width - 1} downto {offset})"
        if port.vector
        else f"({offset})"
    )
    if not _read_only(port):
        return f"io_gpio_pins{pins} => {port.name}", []
    # Uma porta `in` não liga num formal `inout`: o banco lê um sinal
    # local, que ele nunca dirige. O pino que um periférico usa também
    # vira um sinal local, sem ligação.
    pad = f"{name}_{port.name.lower()}_pad"
    kind = (
        f"std_logic_vector({port.width - 1} downto 0)"
        if port.vector
        else "std_logic"
    )
    feed = [] if port.alias else [f"{pad} <= {port.name};"]
    return f"io_gpio_pins{pins} => {pad}", [f"signal {pad} : {kind};", *feed]


def _pin_wiring(
    name: str, ports: list[Port]
) -> tuple[list[str], list[str], list[bool]]:
    """Liga os pinos do banco às portas da placa.

    Parameters
    ----------
    name : str
        O nome do bloco, em minúsculas.
    ports : list of Port
        As portas do papel `gpio`, na ordem em que os pinos são
        numerados.

    Returns
    -------
    tuple of (list of str, list of str, list of bool)
        As associações do `port map`, as linhas que levam as portas só
        de entrada a um sinal local e, para cada pino, se ele é só de
        entrada.
    """
    maps: list[str] = []
    local: list[str] = []
    inputs: list[bool] = []
    for port in ports:
        line, extra = _port_wiring(name, port, len(inputs))
        maps.append(line)
        local += extra
        inputs += [_read_only(port)] * port.width
    return maps, local, inputs


def _pin_dirs(inputs: list[bool]) -> str:
    """Escreve o generic de direção fixa dos pinos (2 bits por pino).

    Parameters
    ----------
    inputs : list of bool
        Para cada pino, se ele é só de entrada.

    Returns
    -------
    str
        O agregado de zeros (pinos livres) ou o vetor com `01` nos
        pinos só de entrada.
    """
    if not any(inputs):
        return f"({2 * len(inputs) - 1} downto 0 => '0')"
    bits = "".join("01" if only else "00" for only in reversed(inputs))
    return f'"{bits}"'


def _refuse_taken(name: str, ports: list[Port], members: list[int]) -> None:
    """Recusa um grupo com um pino que um periférico externo usa.

    Parameters
    ----------
    name : str
        O nome do bloco.
    ports : list of Port
        As portas do papel `gpio`.
    members : list of int
        Os pinos listados nos grupos do bloco.

    Raises
    ------
    InputError
        Se um grupo lista um pino em uso.
    """
    taken = [bool(port.alias) for port in ports for _ in port.signals]
    used = sorted(pin for pin in members if taken[pin])
    if used:
        raise InputError(
            f"GPIO {name}: pins {used} are used by an external peripheral"
        )


def gpio_lines(
    spec: TopSpec, item: dict[str, Any]
) -> tuple[list[str], list[str]]:
    """Instancia o banco de registradores e liga as portas físicas.

    Returns
    -------
    tuple of (list of str, list of str)
        As linhas do corpo e as declarações e atribuições dos sinais
        locais dos pinos só de entrada.
    """
    ports = role_ports(spec, "gpio")
    count = sum(p.width for p in ports)
    groups = gpio_groups(spec, item)
    members = [pin for group in groups for pin in group]
    sizes_hex = "".join(f"{len(g):02x}" for g in reversed(groups))
    members_hex = "".join(f"{pin:02x}" for pin in reversed(members))
    bits = _GROUP_WORD_BITS + (len(groups) - 1).bit_length()
    name = str(item["name"])
    pos = f"{name.upper()}_EXT_POS"
    maps = [
        "i_clk => clk_core",
        "i_rst => soc_rst",
        "i_data_in => ext_wdata",
        f"i_address => ext_addr({bits - 1} downto 0)",
        f"i_write => ext_we({pos})",
        f"i_read => ext_re({pos})",
        f"o_data_out => ext_rdata(32 * {pos} + 31 downto 32 * {pos})",
        # O GPIO de expansão ainda não declara fonte de interrupção.
        "o_irq => open",
    ]
    _refuse_taken(name, ports, members)
    pin_maps, local, inputs = _pin_wiring(name.lower(), ports)
    maps += pin_maps
    return [
        f"\t{name.lower()}_gpio_inst : entity work.gpio",
        "\t\tgeneric map (",
        f"\t\t\tpin_count => {count}, group_count => {len(groups)},",
        f"\t\t\tmember_count => {len(members)},",
        f'\t\t\tgroup_sizes => x"{sizes_hex}",',
        f'\t\t\tgroup_members => x"{members_hex}",',
        f"\t\t\tpin_dirs => {_pin_dirs(inputs)},",
        f"\t\t\tpin_active_low => ({count - 1} downto 0 => '0')",
        "\t\t)",
        "\t\tport map (",
        ",\n".join(f"\t\t\t{m}" for m in maps),
        "\t\t);",
        f"\text_irq({pos}) <= '0';",
        "",
    ], local

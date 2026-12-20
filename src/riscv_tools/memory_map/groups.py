"""Os grupos dos blocos de GPIO e de display de sete segmentos.

Um periférico de `kind: gpio` (ou `seg_display`) é um bloco que junta os
pinos de um ou mais papéis da placa (`leds`, `switches`, `keys`,
`display`) em grupos, e cada grupo tem o seu próprio banco de
registradores:

```yaml
peripherals:
  LEDS:
    kind: gpio
    role: leds
    base: 0x80002000
    groups: solo             # um grupo por pino
  KEYS:
    kind: gpio
    role: keys
    base: 0x80004000
    groups: [[0, 1], [2, 3]] # dois grupos de dois pinos
  DISPLAY:
    kind: seg_display
    base: 0x80005000
    groups: [[0, 1, 2, 3], [4, 5]]
```

`groups` é uma lista de listas de índices de pinos ou um de `solo` (um
grupo por pino), `all` (um grupo com todos os pinos), `pairs` e `trios`
(grupos de 2 ou 3 pinos consecutivos, o último pode ser menor). Um pino
que não está em nenhum grupo fica desligado. Os pinos de um papel são
numerados a partir de 0, e com `roles: [a, b]` os pinos de `b` seguem os
de `a`. Um grupo tem no máximo 32 pinos, um bloco ocupa 64 bytes por
grupo e `size` não é escrito, porque a janela é derivada do número de
grupos.

O número de pinos de cada papel e a polaridade deles vêm do `board.yaml`
de cada placa em `boards`, então a plataforma é conferida contra cada
placa que ela lista (regras G-1 a G-7).
"""

import re
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools.catalog_location import find_boards_folder
from riscv_tools.memory_map.kinds import is_group_block

ROLES = (
    "leds",
    "switches",
    "keys",
    "display",
    "leds_green",
    "gpio",
    "ex_io",
    "hsmc",
)
SHORTCUTS = ("solo", "all", "pairs", "trios")
GROUP_BYTES = 64
MAX_GROUP_PINS = 32
SEGMENTS = 7
_STEP = {"pairs": 2, "trios": 3}
_BUS = re.compile(r"\[(\d+):(\d+)\]")
# Direção fixa do pino por papel: 2 saída, 1 entrada, 0 livre.
_DIRECTION = {
    "leds": 2,
    "leds_green": 2,
    "display": 2,
    "switches": 1,
    "keys": 1,
    "gpio": 0,
    "ex_io": 0,
    "hsmc": 0,
}


def block_size(group_count: int) -> int:
    """Dá os bytes de registradores de um bloco de grupos.

    Parameters
    ----------
    group_count : int
        O número de grupos.

    Returns
    -------
    int
        64 bytes para cada grupo.
    """
    return GROUP_BYTES * group_count


def _shortcut(spec: str, count: int) -> list[list[int]] | None:
    """Escreve os grupos de um atalho.

    Parameters
    ----------
    spec : str
        `solo`, `all`, `pairs` ou `trios`.
    count : int
        O número de pinos.

    Returns
    -------
    list of list of int or None
        Os grupos; None quando `spec` não é um atalho.
    """
    if spec == "solo":
        return [[pin] for pin in range(count)]
    if spec == "all":
        return [list(range(count))] if count else []
    if spec not in _STEP:
        return None
    step = _STEP[spec]
    return [
        list(range(i, min(i + step, count))) for i in range(0, count, step)
    ]


def _is_pin_lists(spec: Any) -> bool:
    """Diz se um valor é uma lista de listas de índices de pinos.

    Parameters
    ----------
    spec : Any
        O valor.

    Returns
    -------
    bool
        True para uma lista cujos itens são listas de inteiros.
    """
    if not isinstance(spec, list):
        return False
    return all(
        isinstance(group, list)
        and all(
            isinstance(pin, int) and not isinstance(pin, bool)
            for pin in cast("list[Any]", group)
        )
        for group in cast("list[Any]", spec)
    )


def expand(spec: Any, count: int) -> list[list[int]]:
    """Escreve os grupos que um valor de `groups` representa.

    Parameters
    ----------
    spec : Any
        Um atalho ou uma lista de listas de índices de pinos.
    count : int
        O número de pinos dos papéis do bloco.

    Returns
    -------
    list of list of int
        Os grupos, em ordem.

    Raises
    ------
    ValueError
        Se o valor não for um atalho nem uma lista de listas de
        inteiros.
    """
    if isinstance(spec, str):
        shortcut = _shortcut(spec, count)
        if shortcut is not None:
            return shortcut
    elif _is_pin_lists(spec):
        return [list(cast("list[int]", g)) for g in cast("list[Any]", spec)]
    raise ValueError(
        f"groups must be one of {list(SHORTCUTS)} or a list of lists of "
        "pin indexes"
    )


def _size_problems(name: str, groups: list[list[int]]) -> list[str]:
    """Relata os grupos vazios ou grandes demais (G-3)."""
    return [
        f"G-3 peripheral {name} group {index} has {len(group)} pins, "
        f"from 1 to {MAX_GROUP_PINS} are allowed"
        for index, group in enumerate(groups)
        if not group or len(group) > MAX_GROUP_PINS
    ]


def _range_problems(name: str, pins: list[int], count: int) -> list[str]:
    """Relata os pinos no número de pinos ou acima dele (G-1)."""
    return [
        f"G-1 peripheral {name} pin {pin} is out of range: the board "
        f"has {count} pins in the roles"
        for pin in pins
        if pin < 0 or pin >= count
    ]


def _repeat_problems(name: str, pins: list[int]) -> list[str]:
    """Relata os pinos listados mais de uma vez (G-2)."""
    return [
        f"G-2 peripheral {name} repeats pin {pin}"
        for pin in sorted({p for p in pins if pins.count(p) > 1})
    ]


def problems(name: str, groups: list[list[int]], count: int) -> list[str]:
    """Confere os grupos de um bloco contra os pinos de uma placa.

    Parameters
    ----------
    name : str
        O periférico, para as mensagens.
    groups : list of list of int
        Os grupos.
    count : int
        O número de pinos que a placa dá aos papéis do bloco.

    Returns
    -------
    list of str
        G-1 (um índice em `count` ou acima), G-2 (um pino repetido), G-3
        (um grupo vazio ou com mais de 32 pinos).
    """
    pins = [pin for group in groups for pin in group]
    return (
        _size_problems(name, groups)
        + _range_problems(name, pins, count)
        + _repeat_problems(name, pins)
    )


def off_pins(groups: list[list[int]], count: int) -> list[int]:
    """Lista os pinos que nenhum grupo tem.

    Parameters
    ----------
    groups : list of list of int
        Os grupos.
    count : int
        O número de pinos.

    Returns
    -------
    list of int
        Os pinos desligados, em ordem.
    """
    used = {pin for group in groups for pin in group}
    return [pin for pin in range(count) if pin not in used]


def _span_count(spec: str) -> int:
    """Conta as unidades de um grupo de sinais.

    Parameters
    ----------
    spec : str
        Um sinal (`CLOCK_50`) ou um barramento (`LEDR[9:0]`).

    Returns
    -------
    int
        A largura do primeiro índice; 1 para um sinal só.
    """
    found = _BUS.search(spec)
    return abs(int(found[1]) - int(found[2])) + 1 if found else 1


def role_pins(catalog: Path, board: str) -> dict[str, tuple[int, str]]:
    """Lê os pinos de cada papel de uma placa.

    Parameters
    ----------
    catalog : Path
        A pasta `boards/`.
    board : str
        A placa.

    Returns
    -------
    dict of {str: tuple of (int, str)}
        Para cada papel do `io` do `board.yaml`, o número de pinos (para
        `display`, o número de dígitos) e a polaridade, `high` ou `low`.

    Raises
    ------
    ValueError
        Se faltar o arquivo da placa.
    """
    path = catalog / board / "board.yaml"
    if not path.is_file():
        raise ValueError(f"board {board!r} has no board.yaml in {catalog}")
    data = cast("dict[str, Any]", yaml.safe_load(path.read_text()) or {})
    out: dict[str, tuple[int, str]] = {}
    for role, entry in cast("dict[str, Any]", data.get("io") or {}).items():
        fields = cast("dict[str, Any]", entry)
        specs = fields.get("signals", "")
        listed = cast(
            "list[Any]", specs if isinstance(specs, list) else [specs]
        )
        count = sum(_span_count(str(spec)) for spec in listed)
        out[str(role)] = (count, str(fields.get("active", "high")))
    return out


def _role_list(entry: dict[str, Any]) -> list[str]:
    """Nomeia os papéis que um bloco junta.

    Parameters
    ----------
    entry : dict of {str: Any}
        Um periférico na forma interna.

    Returns
    -------
    list of str
        `roles`, ou `display` para um `seg_display`.
    """
    if entry["kind"] == "seg_display":
        return ["display"]
    return [str(role) for role in entry.get("roles", [])]


def _pins(
    entry: dict[str, Any], io: dict[str, tuple[int, str]], board: str
) -> tuple[list[tuple[int, bool]], list[str]]:
    """Lista os pinos dos papéis de um bloco em uma placa.

    Parameters
    ----------
    entry : dict of {str: Any}
        Um periférico na forma interna.
    io : dict of {str: tuple of (int, str)}
        Os pinos de cada papel da placa.
    board : str
        A placa, para as mensagens.

    Returns
    -------
    tuple of (list of tuple of (int, bool), list of str)
        Para cada pino o código de direção (`1` entrada, `2` saída) e se
        ele é ativo em nível baixo, depois os problemas (G-4, a placa
        não tem um papel).
    """
    pins: list[tuple[int, bool]] = []
    found: list[str] = []
    for role in _role_list(entry):
        if role not in io:
            found.append(
                f"G-4 peripheral {entry['name']}: board {board} has no "
                f"role {role}"
            )
            continue
        count, active = io[role]
        if role == "display" and entry["kind"] == "gpio":
            count *= SEGMENTS
        pins += [(_DIRECTION[role], active == "low")] * count
    return pins, found


def _plan(
    entry: dict[str, Any], io: dict[str, tuple[int, str]], board: str
) -> tuple[dict[str, Any] | None, list[str]]:
    """Calcula os grupos e os atributos dos pinos de um bloco.

    Parameters
    ----------
    entry : dict of {str: Any}
        Um periférico na forma interna.
    io : dict of {str: tuple of (int, str)}
        Os pinos de cada papel da placa.
    board : str
        A placa.

    Returns
    -------
    tuple of (dict or None, list of str)
        O plano (`groups`, `off`, `dirs`, `active_low`; para um
        `seg_display` os pinos são os dígitos), ou None quando a placa
        não tem um papel ou os grupos não valem, e os problemas.
    """
    pins, found = _pins(entry, io, board)
    if found:
        return None, found
    try:
        groups = expand(entry["groups"], len(pins))
    except ValueError as error:
        return None, [f"G-5 peripheral {entry['name']}: {error}"]
    found = problems(str(entry["name"]), groups, len(pins))
    if found:
        return None, found
    plan = {
        "groups": groups,
        "off": off_pins(groups, len(pins)),
        "dirs": [direction for direction, _ in pins],
        "active_low": [low for _, low in pins],
        "pins": len(pins),
    }
    return plan, []


def _sized(entry: dict[str, Any], plans: dict[str, Any]) -> list[str]:
    """Deriva o `size` de um bloco a partir dos planos dele.

    Parameters
    ----------
    entry : dict of {str: Any}
        Um periférico na forma interna, alterado no lugar.
    plans : dict of {str: Any}
        O plano de cada placa.

    Returns
    -------
    list of str
        G-6 quando as placas dão um número diferente de grupos.
    """
    counts = {len(plan["groups"]) for plan in plans.values()}
    if len(counts) > 1:
        return [
            f"G-6 peripheral {entry['name']} has a different number of "
            f"groups on each board ({sorted(counts)}), so its window "
            "would differ"
        ]
    if counts:
        entry["size"] = block_size(counts.pop())
    return []


def _fallback(entry: dict[str, Any]) -> list[str]:
    """Dimensiona um bloco sem placa, só com os grupos escritos.

    Parameters
    ----------
    entry : dict of {str: Any}
        Um periférico na forma interna, alterado no lugar.

    Returns
    -------
    list of str
        G-0 quando o número de grupos precisa dos pinos de uma placa.
    """
    spec = entry["groups"]
    if isinstance(spec, list):
        entry["size"] = block_size(len(cast("list[Any]", spec)))
        return []
    entry["size"] = block_size(1)
    if spec == "all":
        return []
    return [
        f"G-0 peripheral {entry['name']}: `groups: {spec}` needs the pins "
        "of the board, so `boards` and the catalog of boards are needed"
    ]


def _required(
    data: dict[str, Any], entries: list[dict[str, Any]], board: str
) -> list[str]:
    """Avisa de um papel obrigatório com todos os pinos desligados.

    Parameters
    ----------
    data : dict of {str: Any}
        A plataforma, cujo `io` dá o `need` de cada papel.
    entries : list of dict of {str: Any}
        Os blocos, com os planos.
    board : str
        A placa.

    Returns
    -------
    list of str
        Um aviso por papel obrigatório que nenhum bloco usa na placa.
    """
    io = cast("dict[str, Any]", data.get("io") or {})
    used = {
        role
        for entry in entries
        if board in entry.get("plan", {})
        and len(entry["plan"][board]["groups"]) > 0
        for role in _role_list(entry)
    }
    return [
        f"warning: role {role} is required by `io` but every pin of it "
        f"is off on board {board}"
        for role, fields in io.items()
        if isinstance(fields, dict)
        and cast("dict[str, Any]", fields).get("need") == "required"
        and entries
        and role not in used
        and any(role in _role_list(entry) for entry in entries)
    ]


def _on_boards(
    data: dict[str, Any],
    entries: list[dict[str, Any]],
    boards: list[str],
    catalog: Path,
) -> tuple[list[str], list[str]]:
    """Planeja os blocos em cada placa da plataforma.

    Parameters
    ----------
    data : dict of {str: Any}
        A plataforma.
    entries : list of dict of {str: Any}
        Os blocos, alterados no lugar (`plan` e `size`).
    boards : list of str
        As placas da plataforma.
    catalog : Path
        A pasta `boards/`.

    Returns
    -------
    tuple of (list of str, list of str)
        Os problemas e as notas.
    """
    found: list[str] = []
    notes: list[str] = []
    for board in boards:
        io = role_pins(catalog, board)
        for entry in entries:
            plan, bad = _plan(entry, io, board)
            found += bad
            if plan is not None:
                entry["plan"][board] = plan
                notes += _off_notes(entry, plan, board)
        notes += _required(data, entries, board)
    for entry in entries:
        found += _sized(entry, entry["plan"])
        entry.setdefault("size", block_size(1))
    return found, notes


def _blocks(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Lista os periféricos que são blocos de grupos.

    Parameters
    ----------
    data : dict of {str: Any}
        A plataforma.

    Returns
    -------
    list of dict of {str: Any}
        Os periféricos com um `kind`, em ordem.
    """
    items = cast("list[dict[str, Any]]", data.get("peripherals") or [])
    return [item for item in items if is_group_block(item)]


def _unplanned(entries: list[dict[str, Any]]) -> list[str]:
    """Dimensiona os blocos sem placa e reúne os problemas.

    Parameters
    ----------
    entries : list of dict of {str: Any}
        Os blocos, alterados no lugar.

    Returns
    -------
    list of str
        Os problemas G-0.
    """
    return [text for entry in entries for text in _fallback(entry)]


def resolve(data: dict[str, Any], platform_file: Path) -> None:
    """Resolve os grupos dos blocos contra as placas.

    Parameters
    ----------
    data : dict of {str: Any}
        A plataforma com `peripherals` na forma interna; cada bloco
        ganha o seu `size` e o seu `plan` (por placa), e a plataforma
        ganha `_group_problems` e `_group_notes`.
    platform_file : Path
        O YAML da plataforma, que localiza o catálogo de placas.
    """
    entries = _blocks(data)
    if not entries:
        return
    boards = [str(b) for b in cast("list[Any]", data.get("boards") or [])]
    catalog = find_boards_folder(platform_file)
    for entry in entries:
        entry["plan"] = dict[str, Any]()
    if boards and catalog is not None:
        found, notes = _on_boards(data, entries, boards, catalog)
    else:
        found, notes = _unplanned(entries), list[str]()
    data["_group_problems"] = found
    data["_group_notes"] = notes


def _off_notes(
    entry: dict[str, Any], plan: dict[str, Any], board: str
) -> list[str]:
    """Diz quais pinos de um bloco estão desligados em uma placa.

    Parameters
    ----------
    entry : dict of {str: Any}
        O bloco.
    plan : dict of {str: Any}
        O plano dele na placa.
    board : str
        A placa.

    Returns
    -------
    list of str
        Uma nota quando algum pino não está em nenhum grupo; senão
        vazio.
    """
    if not plan["off"]:
        return []
    return [
        f"peripheral {entry['name']}: pins {plan['off']} are off on "
        f"board {board}"
    ]

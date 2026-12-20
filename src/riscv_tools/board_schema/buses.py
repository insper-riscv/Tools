"""Lê a seção `buses`, os pinos dos periféricos externos.

Cada chave de `buses` é um papel do registro de tipos
(`riscv_tools.memory_map.kinds`) e tem um mapeamento, ou uma lista deles
quando a placa tem várias cópias do papel (os dois canais PS/2 da
DE0-CV). Um mapeamento dá, para cada pino do papel, o sinal do arquivo de
pinos, que pode ser um barramento:

```yaml
buses:
  ps2:
    - {clk: PS2_CLK, dat: PS2_DAT}
    - {clk: PS2_CLK2, dat: PS2_DAT2}
  sd: {clk: SD_CLK, cmd: SD_CMD, dat: "SD_DAT[3:0]"}
  adc: {chip: ltc2308, convst: ADC_CONVST, sck: ADC_SCK,
        sdi: ADC_SDI, sdo: ADC_SDO}
```

Os pinos de que um papel precisa dependem da entidade (ver
`kinds.EXTERNAL`). Um pino que não está no registro, ou um obrigatório
ausente, é um problema do arquivo.
"""

from typing import Any, cast

from riscv_tools.board_schema.fields import Section
from riscv_tools.board_schema.model import BusInstance
from riscv_tools.board_schema.pins import expand_group
from riscv_tools.memory_map import kinds


def role_variants(role: str, chip: str = "") -> list[kinds.Variant]:
    """Lista as entidades que podem usar um papel da placa.

    Parameters
    ----------
    role : str
        O papel (`sd`, `adc`).
    chip : str, optional
        O chip que uma cópia do papel liga; limita a lista quando o papel
        tem uma entidade para cada chip.

    Returns
    -------
    list of Variant
        As entidades de cada tipo externo do papel.
    """
    found: list[kinds.Variant] = []
    for kind in kinds.EXTERNAL.values():
        if kind.role != role:
            continue
        for key, variant in kind.variants.items():
            if kind.variant_field == "chip" and chip and key != chip:
                continue
            found.append(variant)
    return found


def _requires(variant: kinds.Variant, name: str) -> bool:
    """Diz se uma entidade tem um pino e o exige."""
    return any(p.name == name and p.required for p in variant.pins)


def role_pins(role: str, chip: str = "") -> dict[str, bool]:
    """Lista os pinos que uma cópia de um papel pode nomear.

    Parameters
    ----------
    role : str
        O papel.
    chip : str, optional
        O chip, para os papéis que têm um.

    Returns
    -------
    dict of {str: bool}
        Cada pino e se a cópia tem de nomeá-lo. Isso vale quando toda
        entidade do papel o tem e o exige. Um pino que só algumas
        entidades têm, como o `gtx_clk` da RGMII, é opcional aqui, e a
        entidade que precisa dele o confere na cópia.
    """
    variants = role_variants(role, chip)
    names = dict.fromkeys(p.name for v in variants for p in v.pins)
    return {name: all(_requires(v, name) for v in variants) for name in names}


def _chip_choices(role: str) -> tuple[str, ...]:
    """Lista os chips que o registro conhece para um papel, se houver."""
    return tuple(
        key
        for kind in kinds.EXTERNAL.values()
        if kind.role == role and kind.variant_field == "chip"
        for key in kind.variants
    )


def _instance(entry: Section, role: str) -> BusInstance:
    """Lê uma cópia de um papel.

    Parameters
    ----------
    entry : Section
        O mapeamento da cópia.
    role : str
        O papel, que diz os pinos e os chips permitidos.

    Returns
    -------
    BusInstance
        A cópia; um problema é relatado, e não levantado.
    """
    chips = _chip_choices(role)
    chip = entry.text("chip", required=bool(chips), choices=chips) or ""
    allowed = role_pins(role, chip)
    pins: list[tuple[str, str]] = []
    for pin, required in allowed.items():
        signal = entry.text(pin, required=required)
        if signal:
            pins.append((pin, signal))
    entry.done()
    return BusInstance(tuple(pins), chip)


def _role(section: Section, role: str) -> tuple[BusInstance, ...]:
    """Lê as cópias de um papel.

    Parameters
    ----------
    section : Section
        A seção `buses`.
    role : str
        O papel.

    Returns
    -------
    tuple of BusInstance
        As cópias, em ordem.
    """
    raw: Any = section.get(role)
    listed = cast("list[Any]", raw) if isinstance(raw, list) else [raw]
    return tuple(
        _instance(
            Section(f"{section.label}.{role}[{i}]", item, section.problems),
            role,
        )
        for i, item in enumerate(listed)
    )


def parse_buses(top: Section) -> dict[str, tuple[BusInstance, ...]]:
    """Lê a seção `buses` de uma placa.

    Parameters
    ----------
    top : Section
        A placa.

    Returns
    -------
    dict of str to tuple of BusInstance
        As cópias de cada papel; vazio sem a seção.
    """
    section = top.section("buses", required=False)
    found: dict[str, tuple[BusInstance, ...]] = {}
    if section is None:
        return found
    for role in section.names():
        if role not in kinds.BUS_ROLES:
            section.fail(
                role, f"is not a bus role ({', '.join(kinds.BUS_ROLES)})"
            )
            continue
        found[role] = _role(section, role)
    return found


def bus_signals(instance: BusInstance) -> list[str]:
    """Lista os sinais do arquivo de pinos que uma cópia cita.

    Parameters
    ----------
    instance : BusInstance
        A cópia.

    Returns
    -------
    list of str
        Os sinais, barramento após barramento, como `expand_group` os
        lista.
    """
    return [name for _, spec in instance.pins for name in expand_group(spec)]

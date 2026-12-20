"""Lê uma entrada de `peripherals` cujo `kind` é um tipo externo.

Fica fora de `external` para que `layout`, que `core` carrega, possa ler
as entradas sem importar `core` de volta.
"""

import re
from typing import Any, cast

from riscv_tools.memory_map import kinds
from riscv_tools.memory_map.kind_fields import ADDR7_MAX, HEX_GROUP, FieldSpec

NEEDS = ("required", "optional")
_COMMON = {"kind", "base", "size", "instance", "need", "pins"}
_HEX = re.compile(r"[0-9A-Fa-f]*")
# Chaves que não são mais lidas, e a chave que toma o lugar de cada uma.
_RENAMED = {
    "auto_init": "auto_start",
    "autostart": "auto_start",
    "i2c_freq": "scl_hz",
    "init_enable": "opt_init",
    "int_active_high": "int_active_low",
    "mdc_freq_hz": "mdc_hz",
    "raw_enable": "opt_raw",
    "scan_freq": "scan_hz",
    "scl_freq": "scl_hz",
    "tone_freq": "tone_hz",
    "xck_freq": "xck_hz",
}


def _is_int(value: Any) -> bool:
    """Diz se um valor é um inteiro e não um booleano."""
    return isinstance(value, int) and not isinstance(value, bool)


def _int_error(spec: FieldSpec, value: Any) -> str:
    """Diz o que há de errado com um valor `int`, se houver."""
    if not _is_int(value):
        return "must be of type int"
    if value < spec.minimum:
        return f"must be at least {spec.minimum}"
    if spec.maximum and value > spec.maximum:
        return f"must be at most {spec.maximum}"
    return ""


def _bool_error(_spec: FieldSpec, value: Any) -> str:
    """Diz o que há de errado com um valor `bool`, se houver."""
    return "" if isinstance(value, bool) else "must be of type bool"


def _addr7_error(_spec: FieldSpec, value: Any) -> str:
    """Diz o que há de errado com um valor `addr7`, se houver."""
    if _is_int(value) and 0 <= value <= ADDR7_MAX:
        return ""
    return f"must be an integer from 0 to {ADDR7_MAX}"


def _choice_error(spec: FieldSpec, value: Any) -> str:
    """Diz o que há de errado com um valor `choice`, se houver."""
    if isinstance(value, str) and value in spec.choices:
        return ""
    return f"must be one of {list(spec.choices)}"


def _hex_error(_spec: FieldSpec, value: Any) -> str:
    """Diz o que há de errado com um valor `hex`, se houver."""
    ok = isinstance(value, str) and _HEX.fullmatch(value)
    if ok and len(value) % HEX_GROUP == 0:
        return ""
    return f"must be hexadecimal, {HEX_GROUP} digits per entry"


_CHECKS = {
    "int": _int_error,
    "bool": _bool_error,
    "addr7": _addr7_error,
    "choice": _choice_error,
    "hex": _hex_error,
}


def _value_error(where: str, spec: FieldSpec, value: Any) -> str:
    """Diz o que há de errado com o valor de um campo, se houver.

    Parameters
    ----------
    where : str
        O caminho da entrada.
    spec : FieldSpec
        O campo.
    value : Any
        O valor escrito.

    Returns
    -------
    str
        A mensagem; vazia quando o valor serve ao tipo do campo.
    """
    text = _CHECKS[spec.type](spec, value)
    return f"{where}.{spec.name} {text}" if text else ""


def _renamed_message(where: str, key: str, value: Any) -> str:
    """Diz qual chave toma o lugar de uma renomeada.

    `int_active_low` tem a polaridade de `int_active_high` invertida,
    então a mensagem também dá o valor a escrever.
    """
    new = _RENAMED[key]
    text = f"{where}.{key} was renamed {new}"
    if key == "int_active_high" and isinstance(value, bool):
        written = str(not value).lower()
        return f"{text}, with the opposite meaning; write {new}: {written}"
    return text


def _check_keys(
    where: str, kind: kinds.ExternalKind, value: dict[str, Any]
) -> None:
    """Confere as chaves de uma entrada, `base` e `need` inclusive."""
    allowed = _COMMON | {f.name for f in kind.fields}
    if kind.variant_field:
        allowed.add(kind.variant_field)
    extra = sorted(set(value) - allowed)
    for key in extra:
        if _RENAMED.get(key) in allowed:
            raise ValueError(_renamed_message(where, key, value[key]))
    if extra:
        raise ValueError(f"{where} has unknown keys {extra}")
    if "base" not in value:
        raise ValueError(f"{where}.base is required")
    if value.get("need", "required") not in NEEDS:
        raise ValueError(f"{where}.need must be one of {list(NEEDS)}")


def _check_fields(
    where: str, kind: kinds.ExternalKind, value: dict[str, Any]
) -> None:
    """Confere o tipo e a entidade dos campos que o tipo acrescenta."""
    chosen = str(value.get(kind.variant_field, kind.default_variant))
    for spec in kind.fields:
        if spec.name not in value:
            continue
        if spec.only and chosen in kind.variants and chosen not in spec.only:
            raise ValueError(
                f"{where}.{spec.name} does not apply to "
                f"{kind.variant_field} {chosen}, only to {list(spec.only)}"
            )
        text = _value_error(where, spec, value[spec.name])
        if text:
            raise ValueError(text)


def _is_signals(value: Any) -> bool:
    """Diz se um valor nomeia um sinal, um grupo ou uma lista."""
    items = cast("list[Any]", value) if isinstance(value, list) else [value]
    return bool(items) and all(isinstance(i, str) and i for i in items)


def _check_pins(
    where: str, kind: kinds.ExternalKind, value: dict[str, Any]
) -> None:
    """Confere `pins`, os sinais da placa escolhidos para a entidade."""
    if "pins" not in value:
        return
    if kind.role == "video":
        raise ValueError(
            f"{where}.pins does not apply to kind {kind.name}, whose pins "
            "come from io.video of the board"
        )
    chosen = value["pins"]
    if not isinstance(chosen, dict):
        raise ValueError(f"{where}.pins must map a pin to a board signal")
    variant = kind.variant(value)
    known = [pin.name for pin in variant.pins] if variant else []
    for pin, signals in cast("dict[Any, Any]", chosen).items():
        if variant and pin not in known:
            raise ValueError(
                f"{where}.pins has unknown pin {pin!r}; {variant.entity} "
                f"has {known}"
            )
        if not _is_signals(signals):
            raise ValueError(
                f"{where}.pins.{pin} must be a board signal or a list of "
                "signals"
            )


def entry(name: str, value: dict[str, Any]) -> dict[str, Any]:
    """Lê uma entrada de um tipo externo.

    Parameters
    ----------
    name : str
        A chave da entrada.
    value : dict of {str: Any}
        A entrada.

    Returns
    -------
    dict of {str: Any}
        A entrada com o `name`; `size` são os registradores da entidade
        quando não é escrito.

    Raises
    ------
    ValueError
        Se a entrada tiver uma chave que o tipo não conhece, não tiver
        `base` ou um campo tiver o tipo errado.
    """
    where = f"peripherals.{name}"
    kind = kinds.EXTERNAL[str(value["kind"])]
    _check_keys(where, kind, value)
    _check_fields(where, kind, value)
    _check_pins(where, kind, value)
    found = {"name": name, **value}
    if "size" not in found:
        variant = kind.variant(found)
        found["size"] = variant.window if variant else 16
    return found

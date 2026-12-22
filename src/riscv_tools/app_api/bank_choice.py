"""Liga e desliga os bancos A e B da memória de instruções.

Uma plataforma tem bancos enquanto `instr_banks.banks` os lista. Tudo o
mais que distingue os dois casos decorre dessa única seção.
"""

import re
from pathlib import PurePosixPath
from typing import Any, cast

from ruamel.yaml.comments import CommentedMap

from riscv_tools.app_api.envelope import ApiError
from riscv_tools.app_api.yaml_doc import to_json, to_yaml
from riscv_tools.memory_choice.banks import bank_step
from riscv_tools.memory_map import evaluate
from riscv_tools.memory_map.segments import instructions_start
from riscv_tools.new_project.layout import instr_banks, size_text
from riscv_tools.new_project.spec import ASIC, SIMULATION

AUTO_BANKS = "auto"
_REGION = "INSTR"
_BANK_SPECS = re.compile(r"-bank-[ab]\.specs$")
_BANKS_INCLUDE = '#include "instr_banks.h"\n'
_CONFIG_INCLUDE = '#include "boot_config.h"\n'


def has_banks(document: dict[str, Any]) -> bool:
    """Diz se uma plataforma divide as instruções em bancos."""
    flash = cast("dict[str, Any]", document.get("instr_banks") or {})
    return bool(flash.get("banks"))


def _flow(values: dict[str, Any]) -> CommentedMap:
    """Cria um mapeamento escrito em uma linha."""
    made: Any = to_yaml(values)
    made.fa.set_flow_style()
    return cast("CommentedMap", made)


def default_base(document: dict[str, Any]) -> int | None:
    """Dá o início da primeira memória de instruções sem base.

    Parameters
    ----------
    document : dict of {str: Any}
        A plataforma, como JSON.

    Returns
    -------
    int or None
        O fim da memória de boot ou, com bancos, o setor de flash
        seguinte; None sem memória de boot.
    """
    memory = cast("dict[str, Any]", document.get("memory") or {})
    boot = cast("dict[str, Any]", memory.get("boot") or {})
    if "base" not in boot or "size" not in boot:
        return None
    end = int(evaluate(boot["base"])) + int(evaluate(boot["size"]))
    return instructions_start(end, has_banks(document))


def _instructions(document: dict[str, Any]) -> tuple[int, int, int]:
    """Dá base, tamanho e setor da primeira memória de instruções.

    Uma base omitida é onde o `memory_map.segments` a coloca.
    """
    memory = cast("dict[str, Any]", document.get("memory") or {})
    listed = cast("list[dict[str, Any]]", memory.get("instructions") or [{}])
    first = listed[0]
    base = first.get("base", default_base(document))
    if base is None or "size" not in first:
        raise ApiError(
            "invalid_request",
            "instr_banks.banks: auto needs memory.instructions with base and "
            "size",
        )
    return (
        int(evaluate(base)),
        int(evaluate(first["size"])),
        bank_step(first),
    )


def place_banks(document: CommentedMap) -> None:
    """Troca `instr_banks.banks: auto` pelos bancos A e B.

    Parameters
    ----------
    document : CommentedMap
        O documento com as mudanças do pedido.

    Raises
    ------
    ApiError
        `invalid_request` para uma plataforma sem placa ou sem memória
        de instruções para dividir.
    """
    found = cast("dict[str, Any]", to_json(document))
    flash = cast("dict[str, Any]", found.get("instr_banks") or {})
    if flash.get("banks") != AUTO_BANKS:
        return
    if found.get("target") in (SIMULATION, ASIC):
        raise ApiError(
            "invalid_request",
            "only a platform of a board has banks of the instruction memory",
        )
    section: Any = document["instr_banks"]
    if "region" not in section:
        # A seção que o pedido criou vai para onde o `new-project` a
        # escreve, depois de `boot`.
        keys = [str(key) for key in document]
        position = keys.index("boot") + 1 if "boot" in keys else len(keys)
        document.pop("instr_banks")
        document.insert(position, "instr_banks", section)
        section.insert(0, "region", _REGION)
    section["banks"] = [
        _flow(
            {
                "name": bank.name,
                "base": f"0x{bank.base:08X}",
                "size": size_text(bank.size),
            }
        )
        for bank in instr_banks(*_instructions(found))
    ]


def entry_address(document: dict[str, Any]) -> str:
    """Dá o endereço para onde o boot salta sem bancos, INSTR_BASE."""
    return f"0x{_instructions(document)[0]:08X}"


def generated_entries(specs: dict[str, Any]) -> dict[str, Any]:
    """Dá as entradas de `generate` que os bancos acrescentam.

    Parameters
    ----------
    specs : dict of {str: Any}
        A entrada `generate.specs`, cuja pasta e cujas opções os
        arquivos dos bancos compartilham.

    Returns
    -------
    dict of {str: Any}
        `bank_specs` e `banks_h`.
    """
    path = PurePosixPath(str(specs["path"]))
    listed = [
        _flow(
            {
                **specs,
                "path": str(path.with_name(f"{path.stem}-bank-{name}.specs")),
                "instr": f"BANK_{name.upper()}_PAYLOAD",
            }
        )
        for name in ("a", "b")
    ]
    header = str(path.with_name("instr_banks.h"))
    return {"bank_specs": listed, "banks_h": _flow({"path": header})}


def _bank_a_specs(document: dict[str, Any]) -> str | None:
    """Acha o arquivo specs que liga um programa para o banco A."""
    generate = cast("dict[str, Any]", document.get("generate") or {})
    listed = cast("list[dict[str, Any]]", generate.get("bank_specs") or [])
    for entry in listed:
        if entry.get("instr") == "BANK_A_PAYLOAD":
            return str(entry["path"])
    return None


def follow_config(config: CommentedMap, document: dict[str, Any]) -> None:
    """Aponta um `config.yaml` para um banco ou para toda a memória.

    Parameters
    ----------
    config : CommentedMap
        A configuração, alterada no lugar quando os bancos da
        plataforma acabam de ser ligados ou desligados.
    document : dict of {str: Any}
        A plataforma, como JSON.
    """
    generate = cast("dict[str, Any]", document.get("generate") or {})
    plain = cast("dict[str, Any]", generate.get("specs") or {}).get("path")
    toolchain: Any = config.get("toolchain") or {}
    current = str(toolchain.get("specs", ""))
    if not has_banks(document):
        config.pop("flash_image", None)
        if plain is not None and _BANK_SPECS.search(current):
            toolchain["specs"] = str(plain)
        return
    banked = _bank_a_specs(document)
    if banked is None or current != str(plain):
        return
    toolchain["specs"] = banked
    if "flash_image" not in config:
        position = list(config).index("toolchain") + 1
        image = _flow({"bank": "A", "version": 1})
        config.insert(position, "flash_image", image)


def follow_boot_memory(text: str, banks: bool) -> str:
    """Inclui o cabeçalho dos bancos só enquanto há bancos.

    O carregador comum escolhe entre os bancos quando esse cabeçalho é
    incluído e salta para `boot.entry` sem ele. Por isso um cabeçalho
    que sobrou não pode ser incluído.

    Parameters
    ----------
    text : str
        O `boot_memory.S` da plataforma.
    banks : bool
        Se a plataforma tem bancos.

    Returns
    -------
    str
        O novo texto.
    """
    if not banks:
        return text.replace(_BANKS_INCLUDE, "")
    if _BANKS_INCLUDE in text:
        return text
    return text.replace(_CONFIG_INCLUDE, _BANKS_INCLUDE + _CONFIG_INCLUDE)

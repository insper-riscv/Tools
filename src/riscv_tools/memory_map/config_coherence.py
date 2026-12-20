"""Confere se o `config_pkg` e o pacote do mapa concordam.

A primeira etapa da migração escreve nos dois arquivos as constantes que
ambos os pacotes levam (as extensões, os caches, a memória no barramento e
o mapa de memória). O `check-memory-map` lê os dois arquivos de uma
plataforma que pede ambos (`generate.vhdl` e `generate.config_pkg`) e
falha quando uma constante tem outro valor em cada um.
"""

import re
from pathlib import Path
from typing import Any, cast

from riscv_tools.memory_map.config_pkg import render_variant
from riscv_tools.memory_map.core import Mismatch, platform_dict
from riscv_tools.memory_map.profile import SWITCHES

# Pares do pacote do mapa e deste, com o fator do mapa em bytes.
COHERENT_PAIRS = (
    ("RVE", "RVE", 1),
    ("MEM_L1I", "MEM_L1I", 1),
    ("MEM_L1D", "MEM_L1D", 1),
    ("MEM_INSTR_ON_BUS", "MEM_INSTR_ON_BUS", 1),
    ("MEM_DATA_ON_BUS", "MEM_DATA_ON_BUS", 1),
    ("BOOT_MEMORY_BITS", "BOOT_MEMORY_BITS", 1),
    ("MEM_L1I_WINDOW_BITS", "MEM_L1I_WINDOW_BITS", 1),
    ("MEM_L1D_WINDOW_BITS", "MEM_L1D_WINDOW_BITS", 1),
    ("INSTR_BASE_KIB", "INSTR_BASE", 1024),
    ("INSTR_END_KIB", "INSTR_END", 1024),
    ("DATA_BASE_KIB", "DATA_BASE", 1024),
    ("DATA_END_KIB", "DATA_END", 1024),
    *((key.upper(), key.upper(), 1) for key in SWITCHES),
)


_CONSTANT = re.compile(r"constant\s+(\w+)\s*:[^;=]*:=\s*([^;]*);", re.I)
_BIT_STRING = re.compile(r'x"([0-9A-F]+)"', re.I)


def _constants(text: str) -> dict[str, str]:
    """Lê o texto do valor de cada constante de um arquivo VHDL."""
    code = re.sub(r"--[^\n]*", "", text)
    return {
        name.upper(): value.strip() for name, value in _CONSTANT.findall(code)
    }


def _number(value: str) -> int | bool | None:
    """Lê o valor de uma constante que este módulo escreve.

    Parameters
    ----------
    value : str
        O texto depois de `:=`.

    Returns
    -------
    int or bool or None
        Um booleano, um natural, um literal de endereço em hexadecimal ou
        uma cadeia de bits de slots; None quando o texto não é nenhum
        deles.
    """
    # O VHDL não distingue maiúsculas.
    if value.lower() in ("true", "false"):
        return value.lower() == "true"
    if value.isdecimal():
        return int(value)
    found = _BIT_STRING.search(value)
    if found:
        return int(found.group(1), 16)
    if re.fullmatch(r'"[01]+"', value):
        return int(value.strip('"'), 2)
    return None


def _disagrees(
    old: dict[str, str], new: dict[str, str]
) -> list[tuple[str, str, int | bool, int | bool]]:
    """Lista as constantes que os dois arquivos levam com outros valores.

    Parameters
    ----------
    old : dict of {str: str}
        As constantes do pacote do mapa.
    new : dict of {str: str}
        As constantes do `config_pkg`.

    Returns
    -------
    list of tuple of (str, str, int or bool, int or bool)
        O nome no pacote do mapa, o nome no `config_pkg`, o valor do
        primeiro (em bytes onde era em KiB) e o valor do segundo. Uma
        constante que falta em um dos arquivos, ou é de outro tipo, não é
        comparada.
    """
    found: list[tuple[str, str, int | bool, int | bool]] = []
    # Com a janela direta, o config_pkg traz a visão do hardware: a
    # janela como BOOT_MEMORY e a memória de instruções a partir do fim
    # dela.
    if "DIRECT_MEMORY_BITS" in old:
        old = old | {
            "BOOT_MEMORY_BITS": old["DIRECT_MEMORY_BITS"],
            "INSTR_BASE_KIB": old.get("DIRECT_MEMORY_END_KIB", ""),
        }
    for old_name, new_name, factor in COHERENT_PAIRS:
        a = _number(old.get(old_name, ""))
        b = _number(new.get(new_name, ""))
        if (
            a is None
            or b is None
            or isinstance(a, bool) != isinstance(b, bool)
        ):
            continue
        scaled = a if isinstance(a, bool) else a * factor
        if scaled != b:
            found.append((old_name, new_name, scaled, b))
    return found


def coherence_problems(platform: dict[str, Any], root: Path) -> list[Mismatch]:
    """Compara o `config_pkg` em disco com o pacote do mapa.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada. `generate.vhdl` e `generate.config_pkg`
        dão os dois arquivos.
    root : Path
        A raiz do projeto a que os caminhos são relativos.

    Returns
    -------
    list of Mismatch
        Um arquivo que falta, ou uma constante que tem outro valor no
        outro arquivo. Vazio quando a plataforma não pede os dois
        arquivos.
    """
    wanted = platform_dict(platform, "generate")
    map_spec = cast(dict[str, Any], wanted.get("vhdl") or {})
    config_spec = cast(dict[str, Any], wanted.get("config_pkg") or {})
    if "path" not in map_spec or "path" not in config_spec:
        return []
    map_path, config_path = str(map_spec["path"]), str(config_spec["path"])
    missing = [
        Mismatch("config-pkg", path, "file not found")
        for path in (map_path, config_path)
        if not (root / path).is_file()
    ]
    if missing:
        return missing
    old, new = (
        _constants((root / path).read_text(encoding="utf-8"))
        for path in (map_path, config_path)
    )
    return [
        Mismatch(
            "config-pkg",
            config_path,
            f"{new_name} is {b!r} but {old_name} of {map_path} says {a!r}",
        )
        for old_name, new_name, a, b in _disagrees(old, new)
    ]


def stale_problems(
    platform: dict[str, Any], platform_path: Path, root: Path
) -> list[Mismatch]:
    """Compara o `config_pkg` em disco com o que os Tools escrevem.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada; `generate.config_pkg` nomeia o arquivo.
    platform_path : Path
        O YAML da plataforma.
    root : Path
        A raiz do projeto a que o caminho é relativo.

    Returns
    -------
    list of Mismatch
        Uma entrada que nomeia as constantes que faltam, sobram ou têm
        outro valor. Vazio quando a plataforma não pede um `config_pkg`
        ou o arquivo não existe.
    """
    wanted_files = platform_dict(platform, "generate")
    spec = cast(dict[str, Any], wanted_files.get("config_pkg") or {})
    name = str(spec.get("path") or "")
    if not name or not (root / name).is_file():
        return []
    try:
        wanted = render_variant(platform, platform_path, root)
    except ValueError as error:
        return [Mismatch("config-pkg", name, str(error))]
    old, new = (
        {key: " ".join(value.split()).lower() for key, value in found.items()}
        for found in (
            _constants((root / name).read_text(encoding="utf-8")),
            _constants(wanted),
        )
    )
    stale = sorted(k for k in old.keys() | new if old.get(k) != new.get(k))
    if not stale:
        return []
    listed = ", ".join(stale)
    return [
        Mismatch(
            "config-pkg",
            name,
            f"out of date (run generate-memory-map): {listed}",
        )
    ]

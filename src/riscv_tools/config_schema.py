"""Esquema tipado do `config.yaml` e a validação dele na fronteira.

Cada seção que os módulos declaram em `__config__.py` tem aqui uma ou
mais dataclasses com o tipo de cada chave. O arquivo lido é conferido
contra elas antes da mesclagem, e o erro diz o arquivo, a linha, a chave
e o que era esperado.
"""

import dataclasses
import types
import typing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools.config_section import ConfigKeyError


@dataclass(frozen=True)
class Compilers:
    """As chaves de `toolchain` que nomeiam os programas."""

    gcc: str = "riscv32-unknown-elf-gcc"
    objcopy: str = "riscv32-unknown-elf-objcopy"
    nm: str = "riscv32-unknown-elf-nm"
    gxx: str | None = None
    specs: str | None = None
    libc: str = "none"
    threads: str | None = None


@dataclass(frozen=True)
class CxxBuild:
    """As chaves de `toolchain` da compilação C++ e das bibliotecas."""

    cxx: bool = False
    cxx_options: list[str] = field(default_factory=list[str])
    cflags: list[str] = field(default_factory=list[str])
    libs_cache: str | None = None
    libs_build: str | None = None


@dataclass(frozen=True)
class IsaSection:
    """A seção `isa`, a base e a ordem canônica das extensões."""

    base: str = "i"
    canonical_order: str = "MAFDQLCBJTPVNH"
    xlen: int | None = None


@dataclass(frozen=True)
class SourcePaths:
    """As chaves de `paths` que dizem onde estão as fontes."""

    include_dir: str | None = None
    include_dirs: list[str] = field(default_factory=list[str])
    sources: list[str] = field(default_factory=list[str])
    c_dir: str | None = None
    asm_dir: str | None = None


@dataclass(frozen=True)
class LinkPaths:
    """As chaves de `paths` do crt0, do linker script e da saída."""

    crt0: str | None = None
    linker_script: str | None = None
    build_dir: str | None = None


@dataclass(frozen=True)
class MemorySection:
    """A seção `memory`, os tamanhos e endereços da plataforma."""

    instr_words: int | None = None
    data_words: int | None = None
    data_base: int | None = None
    tohost_addr: int | None = None
    fromhost_addr: int | None = None


@dataclass(frozen=True)
class EmulatorSection:
    """A seção `emulator`, o Spike que gera a referência."""

    spike_bin: str = "spike"
    tohost_symbol: str = "tohost"
    entry_symbol: str = "_start"
    timeout_s: int | float = 60
    sources: list[str] = field(default_factory=list[str])
    gcc_flags: list[str] = field(default_factory=list[str])


@dataclass(frozen=True)
class RunLogSection:
    """A seção `run_log`, a pasta dos registros de execução."""

    logs_dir: str = "logs"


SECTIONS: dict[str, tuple[type, ...]] = {
    "toolchain": (Compilers, CxxBuild),
    "isa": (IsaSection,),
    "paths": (SourcePaths, LinkPaths),
    "memory": (MemorySection,),
    "emulator": (EmulatorSection,),
    "run_log": (RunLogSection,),
}

# As seções em que outros módulos e a plataforma acrescentam chaves
# próprias: só o tipo das chaves do esquema é conferido.
OPEN_SECTIONS = frozenset({"paths", "memory", "isa"})


class ConfigValueError(ValueError):
    """Uma chave do `config.yaml` com nome ou tipo recusado."""


def _list_of(value: object, item: object) -> bool:
    """Diz se o valor é uma lista cujos itens têm o tipo dado."""
    return isinstance(value, list) and all(
        _matches(entry, item) for entry in cast("list[object]", value)
    )


def _matches(value: object, expected: object) -> bool:
    """Diz se o valor tem o tipo declarado.

    Um `bool` não vale como `int`.

    Parameters
    ----------
    value : object
        O valor lido.
    expected : object
        O tipo declarado na dataclass.

    Returns
    -------
    bool
        Verdadeiro quando o valor serve.
    """
    origin = typing.get_origin(expected)
    args = typing.get_args(expected)
    checks = {
        typing.Union: lambda: any(_matches(value, a) for a in args),
        types.UnionType: lambda: any(_matches(value, a) for a in args),
        list: lambda: _list_of(value, args[0]),
        dict: lambda: isinstance(value, dict),
    }
    if origin in checks:
        return checks[origin]()
    if expected is types.NoneType:
        return value is None
    if expected is int:
        return isinstance(value, int) and not isinstance(value, bool)
    return isinstance(value, cast("type", expected))


def _describe(expected: object) -> str:
    """Escreve o tipo esperado como o usuário o lê no YAML.

    Parameters
    ----------
    expected : object
        O tipo declarado.

    Returns
    -------
    str
        O texto do tipo.
    """
    text = str(expected).replace("typing.", "")
    text = text.replace("<class '", "").replace("'>", "")
    return text.replace("NoneType", "null")


def _walk(node: object, prefix: str, lines: dict[str, int]) -> None:
    """Anota a linha de cada chave de um nó mapa do YAML.

    Parameters
    ----------
    node : object
        O nó do YAML.
    prefix : str
        O caminho do nó, com pontos.
    lines : dict of {str: int}
        Onde as linhas são anotadas.
    """
    if not isinstance(node, yaml.MappingNode):
        return
    for key, value in cast("list[tuple[Any, Any]]", node.value):
        if isinstance(key, yaml.ScalarNode):
            path = f"{prefix}.{key.value}" if prefix else str(key.value)
            lines[path] = int(key.start_mark.line) + 1
            _walk(value, path, lines)


def key_lines(text: str) -> dict[str, int]:
    """Mapeia o caminho de cada chave do YAML para a linha dela.

    Parameters
    ----------
    text : str
        O conteúdo do arquivo.

    Returns
    -------
    dict of {str: int}
        Do caminho com pontos (`toolchain.gcc`) para a linha, de 1 em
        diante.

    Raises
    ------
    yaml.YAMLError
        O texto não é um YAML válido.
    """
    lines: dict[str, int] = {}
    _walk(yaml.SafeLoader(text).get_single_node(), "", lines)
    return lines


def _fail(
    source: Path | str, lines: dict[str, int], path: str, what: str
) -> ConfigValueError:
    """Monta o erro com o arquivo e a linha da chave."""
    line = lines.get(path)
    place = f"{source}:{line}" if line else str(source)
    return ConfigValueError(f"{place}: `{path}` {what}")


def _hints_of(name: str) -> dict[str, object]:
    """Reúne o tipo de cada chave conhecida de uma seção."""
    hints: dict[str, object] = {}
    for schema in SECTIONS[name]:
        hints.update(typing.get_type_hints(schema))
    return hints


def _check_key(
    path: str,
    value: object,
    hints: dict[str, object],
    closed: bool,
) -> str | None:
    """Diz o que há de errado numa chave, ou None se ela serve."""
    key = path.split(".", 1)[1]
    if key not in hints:
        if closed:
            return f"is not a known key (known: {', '.join(sorted(hints))})"
        return None
    if _matches(value, hints[key]):
        return None
    return f"must be {_describe(hints[key])}, got {value!r}"


def _check_section(
    name: str,
    section: dict[str, Any],
    source: Path | str,
    lines: dict[str, int],
) -> None:
    """Confere as chaves de uma seção contra o esquema dela."""
    hints = _hints_of(name)
    closed = name not in OPEN_SECTIONS
    for key, value in section.items():
        path = f"{name}.{key}"
        what = _check_key(path, value, hints, closed)
        if what is not None:
            raise _fail(source, lines, path, what)


def validate_config(
    data: dict[str, Any],
    source: Path | str,
    lines: dict[str, int] | None = None,
) -> None:
    """Confere as seções tipadas de um arquivo de configuração.

    Parameters
    ----------
    data : dict of {str: Any}
        O conteúdo do arquivo.
    source : Path or str
        O nome do arquivo, para a mensagem.
    lines : dict of {str: int}, optional
        As linhas das chaves, de `key_lines`.

    Raises
    ------
    ConfigValueError
        Uma chave de seção tipada não existe no esquema ou tem tipo
        errado; a mensagem diz o arquivo, a linha e a chave.
    """
    where = lines or {}
    for name in SECTIONS:
        section = data.get(name)
        if section is None:
            continue
        if not isinstance(section, dict):
            raise _fail(source, where, name, "must be a mapping")
        _check_section(name, cast("dict[str, Any]", section), source, where)


def typed_section(cfg: dict[str, Any], name: str, schema: type) -> Any:
    """Devolve parte de uma seção da configuração mesclada tipada.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada.
    name : str
        O nome da seção (`toolchain`, `isa`, `paths`, `memory`,
        `emulator` ou `run_log`).
    schema : type
        A dataclass de `SECTIONS[name]` que lê a parte pedida.

    Returns
    -------
    Any
        A dataclass, com os padrões onde o arquivo calou.

    Raises
    ------
    ConfigValueError
        A seção não existe no esquema ou a dataclass não é dela.
    """
    if schema not in SECTIONS.get(name, ()):
        raise ConfigValueError(f"`{name}` is not a typed config section")
    values = cast("dict[str, Any]", cfg.get(name) or {})
    names = {entry.name for entry in dataclasses.fields(schema)}
    return schema(**{k: v for k, v in values.items() if k in names})


def view(cfg: dict[str, Any], name: str, schema: type) -> Any:
    """Lê as chaves que um comando exige de uma seção, tipadas.

    Uma chave sem padrão na dataclass é exigida: se falta, o erro nomeia
    a chave e a seção, como o de `config_section`. Chaves que a
    dataclass não declara são ignoradas.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada.
    name : str
        A seção (`memory`, `paths`, `toolchain`, ...).
    schema : type
        A dataclass com as chaves exigidas.

    Returns
    -------
    Any
        A dataclass preenchida.

    Raises
    ------
    ConfigKeyError
        Falta uma chave sem padrão.
    ConfigValueError
        Uma chave tem o tipo errado.
    """
    values = cast("dict[str, Any]", cfg.get(name) or {})
    hints = typing.get_type_hints(schema)
    found: dict[str, Any] = {}
    for entry in dataclasses.fields(cast("Any", schema)):
        if entry.name in values:
            found[entry.name] = values[entry.name]
        elif (
            entry.default is dataclasses.MISSING
            and entry.default_factory is dataclasses.MISSING
        ):
            raise ConfigKeyError(
                f"missing config key `{entry.name}` in `{name}`"
            )
    for key, value in found.items():
        if not _matches(value, hints[key]):
            raise ConfigValueError(
                f"`{name}.{key}` must be {_describe(hints[key])}, "
                f"got {value!r}"
            )
    return schema(**found)


def raw_section(cfg: dict[str, Any], name: str) -> dict[str, Any]:
    """Devolve uma seção como mapa, para as funções que ainda a recebem.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada.
    name : str
        A seção.

    Returns
    -------
    dict of {str: Any}
        A seção, vazia quando o arquivo não a escreve.
    """
    return cast("dict[str, Any]", cfg.get(name) or {})

"""Lê a tabela de extensões (`table.yaml`) e responde o que ela diz."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple, cast

import yaml

from riscv_tools.extensions.parameters import (
    Parameter,
    ParameterRule,
    load_parameter_rules,
    load_parameters,
)

TABLE_FILE = Path(__file__).resolve().parent / "table.yaml"
SECTIONS = (
    "memory",
    "base",
    "misa",
    "bitmanip",
    "compressed",
    "control",
    "hint",
)


class Extension(NamedTuple):
    """Uma linha da tabela.

    Parameters
    ----------
    name : str
        Nome da extensão, como `Zicond`.
    constant : str
        Constante do `config_pkg`, como `ISA_ZICOND`.
    section : str
        Grupo da declaração no `config_pkg`, um de `SECTIONS`.
    comment : str
        Comentário da declaração; `{Nome}` vira a constante dessa linha.
    rank : int
        Posição no nome de um perfil e no `-march`.
    map_rank : int
        Posição no pacote do mapa gerado.
    generated_comment : str
        Comentário no `config_pkg` que o Tools gera, quando difere.
    switch : str
        Chave do Tools (`isa_zicond`); em uma extensão nova é o nome da
        constante em minúsculas.
    planned : bool
        A extensão ainda não tem hardware; o Tools não a oferece.
    group : bool
        A linha é o nome do conjunto de `implies`: com todas ligadas,
        o nome do perfil é o do grupo.
    misa : str
        Letra do bit do `misa` que a linha liga sem entrar no nome.
    derived : str
        Constante do `config_pkg` que vale o conjunto ligado, usada no
        `misa` e no `isa_string` no lugar de `constant`.
    """

    name: str
    constant: str
    section: str
    comment: str
    rank: int
    switch: str
    map_rank: int = 0
    generated_comment: str = ""
    default: bool = False
    matrix: bool = False
    march: bool = False
    optional: bool = False
    isa: bool = True
    letter: str = ""
    hidden_by: str = ""
    implies: tuple[str, ...] = ()
    folder: str = ""
    uses: tuple[str, ...] = ()
    boot: int = 0
    planned: bool = False
    group: bool = False
    misa: str = ""
    derived: str = ""


@dataclass(frozen=True)
class Rule:
    """Uma dependência: com algum de `when`, todos de `requires`."""

    when: tuple[str, ...]
    requires: tuple[str, ...]
    message: str
    generated: bool = True


@dataclass(frozen=True)
class RiscvProfile:
    """O que um perfil RISC-V obriga."""

    name: str
    xlen: int
    base: str
    requires: tuple[str, ...]
    # Os valores que um parâmetro pode ter neste perfil.
    parameters: tuple[tuple[str, tuple[str, ...]], ...] = ()


@dataclass(frozen=True)
class Table:
    """As extensões e as regras, na ordem do arquivo."""

    extensions: tuple[Extension, ...]
    rules: tuple[Rule, ...] = field(default=())
    riscv_profiles: tuple[RiscvProfile, ...] = field(default=())
    parameters: tuple[Parameter, ...] = field(default=())
    parameter_rules: tuple[ParameterRule, ...] = field(default=())
    # Por pasta sem linha, as pastas de extensão que ela exige.
    shared_folders: tuple[tuple[str, tuple[str, ...]], ...] = ()

    def riscv_profile(self, name: str) -> RiscvProfile:
        """Devolve um perfil RISC-V pelo nome, em qualquer caixa.

        Parameters
        ----------
        name : str
            O nome, como `RVI20U32`.

        Returns
        -------
        RiscvProfile
            O perfil.

        Raises
        ------
        ValueError
            Quando a tabela não tem o perfil.
        """
        for profile in self.riscv_profiles:
            if profile.name.lower() == name.lower():
                return profile
        known = ", ".join(p.name for p in self.riscv_profiles)
        raise ValueError(f"unknown RISC-V profile {name!r}; known: {known}")

    def check_riscv_profile(
        self,
        name: str,
        xlen: int,
        base: str,
        enabled: set[str],
        chosen: Mapping[str, str] | None = None,
    ) -> str:
        """Recusa a configuração que não liga o que o perfil obriga.

        Parameters
        ----------
        name : str
            O perfil.
        xlen : int
            32 ou 64.
        base : str
            `I` ou `E`.
        enabled : set of str
            As extensões ligadas, pelos nomes da tabela.
        chosen : mapping of {str: str}, optional
            Os parâmetros que não estão no padrão.

        Returns
        -------
        str
            O nome do perfil como a tabela o escreve.

        Raises
        ------
        ValueError
            Com o nome de tudo o que falta.
        """
        profile = self.riscv_profile(name)
        missing = [f"XLEN {profile.xlen}"] if xlen != profile.xlen else []
        if base.upper() != profile.base:
            missing.append(f"base {profile.base}")
        missing += [n for n in profile.requires if n not in enabled]
        values = {p.name: p.default for p in self.parameters}
        values.update(chosen or {})
        missing += [
            f"{key} {' or '.join(allowed)}"
            for key, allowed in profile.parameters
            if values.get(key) not in allowed
        ]
        if missing:
            raise ValueError(f"{profile.name} needs {', '.join(missing)}")
        return profile.name

    def get(self, name: str) -> Extension:
        """Devolve a linha de uma extensão pelo nome.

        Parameters
        ----------
        name : str
            O nome, como `Zicond`.

        Returns
        -------
        Extension
            A linha.

        Raises
        ------
        ValueError
            Quando a tabela não tem o nome.
        """
        for extension in self.extensions:
            if extension.name == name:
                return extension
        raise ValueError(f"extension table: unknown extension {name}")

    def ranked(self) -> tuple[Extension, ...]:
        """Ordena as linhas pela posição no nome de um perfil.

        Returns
        -------
        tuple of Extension
            As linhas em ordem de `rank`.
        """
        return tuple(sorted(self.extensions, key=lambda e: e.rank))

    def matrix_names(self) -> tuple[str, ...]:
        """Lista as extensões com hardware da matriz de perfis do Core.

        Returns
        -------
        tuple of str
            Os nomes, na ordem de um perfil.
        """
        return tuple(
            e.name for e in self.ranked() if e.matrix and not e.planned
        )

    def extra_names(self) -> tuple[str, ...]:
        """Lista as extensões que a matriz de perfis não tem.

        Returns
        -------
        tuple of str
            Os nomes, na ordem de um perfil.
        """
        return tuple(
            e.name for e in self.ranked() if not e.matrix and not e.planned
        )

    def implications(self) -> tuple[tuple[str, str], ...]:
        """Lista os pares (extensão, extensão que ela liga).

        Returns
        -------
        tuple of (str, str)
            Os pares, na ordem de um perfil.
        """
        return tuple(
            (e.name, implied) for e in self.ranked() for implied in e.implies
        )

    def needing(self, required: str) -> tuple[str, ...]:
        """Lista as extensões fora da matriz que exigem `required`.

        Parameters
        ----------
        required : str
            O nome exigido.

        Returns
        -------
        tuple of str
            Os nomes, na ordem de um perfil.
        """
        asking = {
            name
            for rule in self.rules
            if required in rule.requires
            for name in rule.when
        }
        return tuple(n for n in self.extra_names() if n in asking)


def _strings(entry: dict[str, Any], key: str) -> tuple[str, ...]:
    """Lê uma lista opcional de textos de uma linha."""
    return tuple(str(i) for i in cast("list[Any]", entry.get(key) or []))


def _extension(entry: dict[str, Any]) -> Extension:
    """Monta uma linha da tabela."""
    constant = str(entry["constant"])
    section = str(entry["section"])
    if section not in SECTIONS:
        raise ValueError(f"extension table: unknown section {section}")
    return Extension(
        name=str(entry["name"]),
        constant=constant,
        section=section,
        comment=str(entry["comment"]),
        generated_comment=str(entry.get("generated_comment") or ""),
        rank=int(entry["rank"]),
        map_rank=int(entry.get("map_rank", 1000 + int(entry["rank"]))),
        switch=str(entry.get("switch") or constant.lower()),
        default=bool(entry.get("default", False)),
        matrix=bool(entry.get("matrix", False)),
        march=bool(entry.get("march", False)),
        optional=bool(entry.get("optional", False)),
        isa=bool(entry.get("isa", True)),
        letter=str(entry.get("letter") or ""),
        hidden_by=str(entry.get("hidden_by") or ""),
        implies=_strings(entry, "implies"),
        folder=str(entry.get("folder") or ""),
        uses=_strings(entry, "uses"),
        boot=int(entry.get("boot", 0)),
        planned=bool(entry.get("planned", False)),
        group=bool(entry.get("group", False)),
        misa=str(entry.get("misa") or ""),
        derived=str(entry.get("derived") or ""),
    )


def _refuse_repeated(table: Table) -> None:
    """Recusa linhas com nome, constante, chave ou posição iguais."""
    for key in ("name", "constant", "switch", "rank"):
        values = [getattr(e, key) for e in table.extensions]
        if len(set(values)) != len(values):
            raise ValueError(f"extension table: repeated {key}")


def _refuse_unknown_requirements(table: Table) -> None:
    """Recusa um perfil que pede uma extensão que a tabela não tem."""
    for profile in table.riscv_profiles:
        for name in profile.requires:
            table.get(name)


def _refuse_planned_dependency(table: Table) -> None:
    """Recusa uma extensão com hardware que liga uma sem hardware."""
    for extension in table.extensions:
        for name in extension.implies:
            if not extension.planned and table.get(name).planned:
                raise ValueError(
                    f"extension table: {extension.name} implies the planned"
                    f" {name}"
                )


def _refuse_unknown_folders(table: Table) -> None:
    """Recusa uma pasta compartilhada que exige uma pasta sem linha."""
    folders = {e.folder for e in table.extensions if e.folder}
    for shared, needed in table.shared_folders:
        unknown = sorted(set(needed) - folders)
        if unknown:
            raise ValueError(
                f"extension table: {shared} needs unknown folders {unknown}"
            )


def _checked(table: Table) -> Table:
    """Recusa nomes repetidos e referências a nomes que não existem."""
    _refuse_repeated(table)
    for extension in table.extensions:
        for name in (*extension.implies, extension.hidden_by):
            if name:
                table.get(name)
    for rule in table.rules:
        for name in (*rule.when, *rule.requires):
            table.get(name)
    _refuse_unknown_requirements(table)
    _refuse_unknown_folders(table)
    _refuse_planned_dependency(table)
    return table


def _riscv_profile(entry: dict[str, Any]) -> RiscvProfile:
    """Monta um perfil RISC-V da tabela."""
    return RiscvProfile(
        name=str(entry["name"]),
        xlen=int(entry["xlen"]),
        base=str(entry["base"]),
        requires=_strings(entry, "requires"),
        parameters=tuple(
            (str(key), tuple(str(v) for v in cast("list[Any]", allowed)))
            for key, allowed in cast(
                "dict[str, Any]", entry.get("parameters") or {}
            ).items()
        ),
    )


def _shared_folders(
    raw: dict[str, Any],
) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """Lê as pastas sem linha e o que cada uma exige."""
    shared = cast("dict[str, Any]", raw.get("shared_folders") or {})
    return tuple((str(name), _strings(shared, name)) for name in shared)


def load_table(path: Path = TABLE_FILE) -> Table:
    """Lê uma tabela de extensões.

    Parameters
    ----------
    path : Path, optional
        O YAML; por padrão a tabela do pacote.

    Returns
    -------
    Table
        As extensões e as regras.

    Raises
    ------
    ValueError
        Quando a tabela tem um nome repetido ou desconhecido.
    """
    raw = cast("dict[str, Any]", yaml.safe_load(path.read_text("utf-8")))
    rules = tuple(
        Rule(
            when=_strings(r, "when"),
            requires=_strings(r, "requires"),
            message=str(r["message"]),
            generated=bool(r.get("generated", True)),
        )
        for r in cast("list[dict[str, Any]]", raw.get("rules") or [])
    )
    entries = cast("list[dict[str, Any]]", raw["extensions"])
    profiles = cast("list[dict[str, Any]]", raw.get("riscv_profiles") or [])
    parameters = load_parameters(raw)
    return _checked(
        Table(
            tuple(_extension(e) for e in entries),
            rules,
            tuple(_riscv_profile(p) for p in profiles),
            parameters,
            load_parameter_rules(raw, parameters),
            _shared_folders(raw),
        )
    )


TABLE = load_table()

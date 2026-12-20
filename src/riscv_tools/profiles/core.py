r"""Expande uma especificação de perfis em combinações válidas.

Um perfil de núcleo é um conjunto de extensões opcionais sobre uma ISA
base. Uma especificação declara as extensões e as regras entre elas (por
exemplo, M exclui Zmmul), e este módulo a expande nas combinações que
obedecem a todas as regras.

```yaml
base: rv32                   # nome do perfil sem nenhuma letra
extensions:                  # a ordem é a dos tokens no nome
  - {name: I,      base_letter: i}                  # rv32+i = rv32i
  - {name: E,      config_key: RVE, base_letter: e}
  - {name: Zicsr,  config_key: ISA_ZICSR}
  - {name: Zicntr, config_key: ISA_ZICNTR,
                   implies: [ISA_ZICSR]}
  - {name: M,      config_key: ISA_M, base_letter: m}
mutually_exclusive:          # no máximo uma extensão de cada grupo
  - [I, E]
  - [M, Zmmul]
requires_any:                # ao menos uma de cada grupo (opcional)
  - [I, E]
```

A letra da base também pode vir das bases:

```yaml
bases:                       # nome do perfil sem nenhuma extensão
  - {name: rv32i, config: {RVE: false}}
  - {name: rv32e, config: {RVE: true}}
```

Uma especificação com uma única base pode escrever `base: rv32i` no
lugar de `bases`. Cada base é combinada com todo conjunto válido de
extensões, e as constantes de `config` da base entram no perfil antes
das das extensões. Uma extensão com `base_letter` pode omitir
`config_key`, como faz a extensão I, que só dá a sua letra ao nome.

Um perfil é nomeado pelas suas extensões: `base_letter` entra no nome da
base e cada uma das outras extensões acrescenta `_<nome em minúsculas>`.
Uma extensão com `implies` também liga as constantes listadas, então o
nome nunca cita a extensão implicada. Uma extensão com `absent_token`
vem ligada por padrão: o nome dela fica de fora enquanto está presente,
e o token é acrescentado quando ela falta.
"""

from __future__ import annotations

import itertools
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import yaml


@dataclass(frozen=True)
class Extension:
    """Uma extensão opcional, como aparece no núcleo e no nome."""

    name: str
    config_key: str | None = None
    base_letter: str | None = None
    absent_token: str | None = None
    implies: tuple[str, ...] = ()
    group: bool = False


@dataclass(frozen=True)
class Base:
    """Uma ISA base, com as constantes config_pkg que a selecionam."""

    name: str
    config: Mapping[str, bool | int] = field(
        default_factory=dict[str, bool | int]
    )


@dataclass(frozen=True)
class Spec:
    """As bases e extensões de um núcleo e as regras entre elas."""

    bases: tuple[Base, ...]
    extensions: tuple[Extension, ...]
    mutually_exclusive: tuple[tuple[str, ...], ...]
    requires_any: tuple[tuple[str, ...], ...]


@dataclass(frozen=True)
class Profile:
    """Uma combinação válida de extensões."""

    name: str
    extensions: tuple[str, ...]
    generics: Mapping[str, bool | int]
    base: str = ""


def _optional(entry: dict[str, Any], key: str) -> str | None:
    value = entry.get(key)
    return None if value is None else str(value)


def _extension(path: Path, entry: dict[str, Any]) -> Extension:
    """Lê uma extensão, que precisa de config_key ou de letra base."""
    extension = Extension(
        name=str(entry["name"]),
        config_key=_optional(entry, "config_key"),
        base_letter=_optional(entry, "base_letter"),
        absent_token=_optional(entry, "absent_token"),
        implies=tuple(
            str(g) for g in cast("list[object]", entry.get("implies") or [])
        ),
        group=bool(entry.get("group", False)),
    )
    if "generic" in entry:
        raise ValueError(
            f"{path}: extension {extension.name} uses `config_key`, not"
            " `generic`"
        )
    if extension.config_key is None and extension.base_letter is None:
        raise ValueError(
            f"{path}: extension {extension.name} needs a `config_key` or a"
            " `base_letter`"
        )
    return extension


def _groups(
    raw: dict[str, Any], key: str, known: set[str]
) -> tuple[tuple[str, ...], ...]:
    groups: list[tuple[str, ...]] = []
    for group in cast("list[list[Any]]", raw.get(key) or []):
        names = tuple(str(n) for n in group)
        unknown = [n for n in names if n not in known]
        if unknown:
            raise ValueError(
                f"{key}: unknown extension(s) {', '.join(unknown)}"
            )
        groups.append(names)
    return tuple(groups)


def _bases(path: Path, raw: dict[str, Any]) -> tuple[Base, ...]:
    """Lê a entrada `base` ou `bases` de uma especificação."""
    if "base" in raw and "bases" not in raw:
        return (Base(name=str(raw["base"])),)
    entries = cast("list[dict[str, Any]]", raw.get("bases") or [])
    if not entries or "base" in raw:
        raise ValueError(
            f"{path}: needs either `base` or a non-empty `bases` list"
        )
    if any("generics" in e for e in entries):
        raise ValueError(f"{path}: a base lists `config`, not `generics`")
    bases = tuple(
        Base(
            name=str(e["name"]),
            config=cast("dict[str, bool | int]", e.get("config") or {}),
        )
        for e in entries
    )
    if len({b.name for b in bases}) != len(bases):
        raise ValueError(f"{path}: a base name is repeated")
    return bases


def load_spec(path: Path) -> Spec:
    """Lê uma especificação de perfis de um arquivo YAML.

    Parameters
    ----------
    path : Path
        O arquivo YAML.

    Returns
    -------
    Spec
        As extensões e regras do arquivo.

    Raises
    ------
    ValueError
        Se falta ao arquivo a base ou uma extensão, se ele repete um
        nome, tem uma extensão sem `config_key` nem `base_letter`, ou
        uma regra cita uma extensão não listada.
    """
    loaded: Any = yaml.safe_load(path.read_text())
    raw: dict[str, Any] = {}
    if isinstance(loaded, dict):
        raw = cast(dict[str, Any], loaded)
    if not raw.get("extensions"):
        raise ValueError(f"{path}: needs a non-empty `extensions` list")
    bases = _bases(path, raw)
    extensions = tuple(
        _extension(path, e)
        for e in cast(list[dict[str, Any]], raw["extensions"])
    )
    names = [e.name for e in extensions]
    if len(set(names)) != len(names):
        raise ValueError(f"{path}: an extension name is repeated")
    known = set(names)
    return Spec(
        bases=bases,
        extensions=extensions,
        mutually_exclusive=_groups(raw, "mutually_exclusive", known),
        requires_any=_groups(raw, "requires_any", known),
    )


def _generics(
    present: frozenset[str], base: Base, spec: Spec
) -> dict[str, bool | int]:
    """Dá os generics da base e das extensões ligadas."""
    generics: dict[str, bool | int] = dict(base.config)
    generics.update(
        {
            e.config_key: e.name in present
            for e in spec.extensions
            if e.config_key is not None
        }
    )
    for e in spec.extensions:
        if e.name in present:
            for implied in e.implies:
                generics[implied] = True
    return generics


def _missing_group(present: frozenset[str], spec: Spec) -> bool:
    """Diz se há um grupo completo, mas não citado pelo próprio nome."""
    on: set[str] = set()
    for e in spec.extensions:
        if e.name in present:
            on.update(e.implies)
            on.update([e.config_key] if e.config_key else [])
    return any(
        e.group and e.name not in present and set(e.implies) <= on
        for e in spec.extensions
    )


def _valid(present: frozenset[str], spec: Spec) -> bool:
    if any(
        len(present.intersection(group)) > 1
        for group in spec.mutually_exclusive
    ):
        return False
    if _missing_group(present, spec):
        return False
    return all(present.intersection(group) for group in spec.requires_any)


def _name(present: frozenset[str], base_name: str, spec: Spec) -> str:
    base = base_name + "".join(
        e.base_letter
        for e in spec.extensions
        if e.name in present and e.base_letter
    )
    tokens: list[str] = []
    for e in spec.extensions:
        if e.name in present and not e.base_letter and not e.absent_token:
            tokens.append(e.name.lower())
        elif e.name not in present and e.absent_token:
            tokens.append(e.absent_token)
    return "_".join([base, *tokens])


def profile_of(
    spec: Spec, base: Base, present: frozenset[str]
) -> Profile | None:
    """Verifica uma combinação contra as regras, sem expandir.

    Parameters
    ----------
    spec : Spec
        As bases, extensões e regras.
    base : Base
        A base da combinação.
    present : frozenset of str
        Os nomes das extensões ligadas.

    Returns
    -------
    Profile or None
        O perfil, ou None quando uma regra recusa a combinação ou um
        nome não está na especificação.
    """
    names = [e.name for e in spec.extensions]
    if not present <= set(names) or not _valid(present, spec):
        return None
    return Profile(
        name=_name(present, base.name, spec),
        extensions=tuple(n for n in names if n in present),
        generics=_generics(present, base, spec),
        base=base.name,
    )


def _of_base(base: Base, names: Sequence[str], spec: Spec) -> list[Profile]:
    """Lista as combinações válidas das extensões sobre uma base."""
    profiles: list[Profile] = []
    for flags in itertools.product([False, True], repeat=len(names)):
        present = frozenset(
            n for n, on in zip(names, flags, strict=True) if on
        )
        found = profile_of(spec, base, present)
        if found is not None:
            profiles.append(found)
    return profiles


def expand(spec: Spec) -> list[Profile]:
    """Lista toda combinação das extensões que obedece às regras.

    Parameters
    ----------
    spec : Spec
        As bases, extensões e regras.

    Returns
    -------
    list[Profile]
        Os perfis válidos, ordenados pela base (na ordem da
        especificação), depois pela quantidade de extensões e depois
        pela ordem das extensões na especificação.
    """
    names: Sequence[str] = [e.name for e in spec.extensions]
    profiles = [p for b in spec.bases for p in _of_base(b, names, spec)]
    order = [b.name for b in spec.bases]
    return sorted(
        profiles,
        key=lambda p: (
            order.index(p.base),
            len(p.extensions),
            tuple(names.index(n) for n in p.extensions),
        ),
    )

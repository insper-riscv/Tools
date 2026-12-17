r"""Expand a profile specification into valid extension combinations.

A core profile is a set of optional extensions on top of a base ISA. A
specification states the extensions and the rules between them (for
example M excludes Zmmul), and this module expands it into the
combinations that obey every rule.

```yaml
base: rv32                   # name of the profile with no letter
extensions:                  # order = order of the tokens in the name
  - {name: I,      base_letter: i}                  # rv32+i = rv32i
  - {name: E,      config_key: RVE, base_letter: e}
  - {name: Zicsr,  config_key: ISA_ZICSR}
  - {name: Zicntr, config_key: ISA_ZICNTR,
                   implies: [ISA_ZICSR]}
  - {name: M,      config_key: ISA_M, base_letter: m}
mutually_exclusive:          # at most one extension of each group
  - [I, E]
  - [M, Zmmul]
requires_any:                # at least one of each group (optional)
  - [I, E]
```

The base letter may also come from the bases:

```yaml
bases:                       # name of the profile with no extension
  - {name: rv32i, config: {RVE: false}}
  - {name: rv32e, config: {RVE: true}}
```

A specification with a single base may write `base: rv32i` instead of
`bases`. Every base is combined with every valid set of extensions, and
the `config` constants of the base go into the profile before the
extension ones. An extension with `base_letter` may omit
`config_key`, as the extension I does: it only gives its letter to the
name.

A profile is named after its extensions: `base_letter` goes into the
base name and every other extension adds `_<name in lowercase>`. An
extension with `implies` also turns on the listed constants, so its name
never cites the implied extension. An extension with `absent_token` is
on by default: its name stays out while present, and the token is added
when it is missing.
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
    """One optional extension, as shown in the core and in the name."""

    name: str
    config_key: str | None = None
    base_letter: str | None = None
    absent_token: str | None = None
    implies: tuple[str, ...] = ()
    group: bool = False


@dataclass(frozen=True)
class Base:
    """One base ISA, with the config_pkg constants that select it."""

    name: str
    config: Mapping[str, bool | int] = field(
        default_factory=dict[str, bool | int]
    )


@dataclass(frozen=True)
class Spec:
    """The bases and extensions of a core and the rules between them."""

    bases: tuple[Base, ...]
    extensions: tuple[Extension, ...]
    mutually_exclusive: tuple[tuple[str, ...], ...]
    requires_any: tuple[tuple[str, ...], ...]


@dataclass(frozen=True)
class Profile:
    """One valid combination of extensions."""

    name: str
    extensions: tuple[str, ...]
    generics: Mapping[str, bool | int]
    base: str = ""


def _optional(entry: dict[str, Any], key: str) -> str | None:
    value = entry.get(key)
    return None if value is None else str(value)


def _extension(path: Path, entry: dict[str, Any]) -> Extension:
    """Read one extension, which needs a config_key or a base letter."""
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
    """Read the `base` or the `bases` entry of a specification."""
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
    """Read a profile specification from a YAML file.

    Parameters
    ----------
    path : Path
        The YAML file.

    Returns
    -------
    Spec
        The extensions and rules of the file.

    Raises
    ------
    ValueError
        If the file lacks the base or an extension, repeats a name, has
        an extension with neither `config_key` nor `base_letter`, or a
        rule mentions an extension that is not listed.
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
    """Give the generics of the base and of the extensions on."""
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
    """Say whether a group is complete but not named by its own name."""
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
    """Check one combination against the rules, without expanding.

    Parameters
    ----------
    spec : Spec
        The bases, extensions and rules.
    base : Base
        The base of the combination.
    present : frozenset of str
        The names of the extensions on.

    Returns
    -------
    Profile or None
        The profile, or None when a rule refuses the combination or a
        name is not in the specification.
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
    """List the valid combinations of the extensions over one base."""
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
    """List every combination of the extensions that obeys the rules.

    Parameters
    ----------
    spec : Spec
        The bases, extensions and rules.

    Returns
    -------
    list[Profile]
        The valid profiles, ordered by base (in the order of the
        specification), then by how many extensions they have and then
        by the order of the extensions in the specification.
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

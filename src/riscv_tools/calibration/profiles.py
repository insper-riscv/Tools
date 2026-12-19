"""The list of profiles to measure, read from a data file.

``boards/calibration/profiles/<family>.yaml`` names the profiles of
section 7.6 of the plan: for each one, what to change in the
``platform.yaml`` of the project and which generics to pass to the
compile command. The profile name is the one of the Core's matrix
(``rv32im_zicntr_zifencei``), and the base and the extensions are read
from it.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools.fit_estimate import (
    CacheSpec,
    HpmSpec,
    IsaSpec,
    ProfileSpec,
)
from riscv_tools.memory_map.core_profile import LETTERS, NAME_ORDER

DEFAULT_HPM_COUNTERS = 29
DEFAULT_HPM_WIDTH = 64
KNOWN_EXTENSIONS = NAME_ORDER
BASES = ("rv32i", "rv32e", "rv64i", "rv64e")
GENERIC_HPM_COUNTERS = "HPM_COUNTERS"
GENERIC_HPM_WIDTH = "HPM_WIDTH"
# O id vira o nome de uma pasta de trabalho e do arquivo do registro.
_ID = re.compile(r"(?!.*\.\.)[A-Za-z0-9_][A-Za-z0-9_.-]*")


@dataclass(frozen=True)
class CacheSizes:
    """The caches of a profile.

    Parameters
    ----------
    icache_kbit : int
        Instruction cache in kbit.
    dcache_kbit : int
        Data cache in kbit.
    """

    icache_kbit: int = 32
    dcache_kbit: int = 32


@dataclass(frozen=True)
class Role:
    """What a profile is for in the fit.

    Parameters
    ----------
    holdout : bool
        Left out of the fit, to validate it.
    outside : bool
        Measured but outside the linear domain of the model (for
        instance a cache the synthesis turns into registers): neither
        fitted nor counted in the errors.
    """

    holdout: bool = False
    outside: bool = False


@dataclass(frozen=True)
class ProfileDef:
    """One profile to measure.

    The properties ``icache_kbit``, ``dcache_kbit``, ``holdout`` and
    ``outside`` read the groups ``caches`` and ``role``.

    Parameters
    ----------
    id : str
        Name of the record (``p4_hpm_4x40``).
    group : int
        Row of the table of section 7.6 of the plan (1 to 9).
    profile : str
        Name of the profile of the Core's matrix.
    extras : tuple of str
        ``extras`` of the platform for this run.
    caches : CacheSizes
        Instruction and data caches in kbit.
    generics : dict of {str: int}
        Generics of the top passed to the compile command.
    role : Role
        Whether the profile is held out of the fit or outside the model.
    """

    id: str
    group: int
    profile: str
    extras: tuple[str, ...] = ()
    caches: CacheSizes = CacheSizes()
    generics: dict[str, int] = field(default_factory=dict[str, int])
    role: Role = Role()

    @property
    def icache_kbit(self) -> int:
        """Give the instruction cache in kbit."""
        return self.caches.icache_kbit

    @property
    def dcache_kbit(self) -> int:
        """Give the data cache in kbit."""
        return self.caches.dcache_kbit

    @property
    def holdout(self) -> bool:
        """Tell whether the profile is left out of the fit."""
        return self.role.holdout

    @property
    def outside(self) -> bool:
        """Tell whether the profile is outside the linear domain."""
        return self.role.outside


@dataclass(frozen=True)
class ProjectFiles:
    """What the project measured is made of.

    Parameters
    ----------
    platform : str
        Platform YAML of the project, relative to its root.
    synth : str
        Compile script of the project, relative to its root; empty when
        the project is written by ``board generate`` (``board`` is set).
    qsf : str
        Quartus settings file, relative to its root; empty with
        ``board``.
    board : str
        Board of ``boards/``; when set the harness writes the project
        with ``board generate`` and compiles it with the single compile
        script of ``program`` instead of the hand-written script.
    targets : tuple of str
        Components whose source closure ``board generate`` lists in the
        project (``--target``), plus the package of the memory map.
    """

    platform: str
    synth: str = ""
    qsf: str = ""
    board: str = ""
    targets: tuple[str, ...] = ()


@dataclass(frozen=True)
class ModelTerms:
    """What the model of the family is fitted with.

    Parameters
    ----------
    bits_per_block : int
        Bits of a block of RAM of the family.
    reference_kbit : int
        Cache size that the base term already contains.
    fixed : dict of {str: float}
        Terms held at a value (the ones the fixed top absorbs).
    known_fit : dict of {str: Any}
        ``profile`` and ``alms`` (a range) known after the fit.
    """

    bits_per_block: int
    reference_kbit: int
    fixed: dict[str, float]
    known_fit: dict[str, Any]


@dataclass(frozen=True)
class ProfileList:
    """The measurement plan of one family.

    The properties ``platform``, ``synth``, ``qsf``, ``board``,
    ``targets``, ``bits_per_block``, ``reference_kbit``, ``fixed`` and
    ``known_fit`` read the groups ``project`` and ``model``.

    Parameters
    ----------
    family : str
        Identifier of the family.
    unit : str
        ``"alm"`` or ``"le"``.
    seed : int
        Seed of the placement passed to the script.
    project : ProjectFiles
        The platform, the scripts and the board of the project.
    model : ModelTerms
        The terms of the model: block size, reference cache, fixed
        terms and the fit already known.
    profiles : tuple of ProfileDef
        The profiles.
    """

    family: str
    unit: str
    seed: int
    project: ProjectFiles
    model: ModelTerms
    profiles: tuple[ProfileDef, ...]

    @property
    def platform(self) -> str:
        """Give the platform YAML of the project."""
        return self.project.platform

    @property
    def synth(self) -> str:
        """Give the compile script of the project."""
        return self.project.synth

    @property
    def qsf(self) -> str:
        """Give the Quartus settings file."""
        return self.project.qsf

    @property
    def board(self) -> str:
        """Give the board the project is generated for."""
        return self.project.board

    @property
    def targets(self) -> tuple[str, ...]:
        """Give the components ``board generate`` lists."""
        return self.project.targets

    @property
    def bits_per_block(self) -> int:
        """Give the bits of a block of RAM of the family."""
        return self.model.bits_per_block

    @property
    def reference_kbit(self) -> int:
        """Give the cache size that the base term already contains."""
        return self.model.reference_kbit

    @property
    def fixed(self) -> dict[str, float]:
        """Give the terms held at a value."""
        return self.model.fixed

    @property
    def known_fit(self) -> dict[str, Any]:
        """Give the fit known after the fit."""
        return self.model.known_fit


def parse_profile_name(name: str) -> tuple[str, frozenset[str]]:
    """Split a profile name into the base and the extensions.

    Parameters
    ----------
    name : str
        ``rv32i``, ``rv32im``, ``rv32im_zicntr_zifencei``, ...

    Returns
    -------
    tuple
        One of ``BASES`` and the set of extensions (``M`` and the names
        of the Z extensions).

    Raises
    ------
    ValueError
        On an unknown base or extension.
    """
    head, *rest = name.split("_")
    base = head[:5]
    if base not in BASES:
        msg = f"unknown base in profile '{name}'"
        raise ValueError(msg)
    letters = head[5:]
    by_letter = dict(LETTERS)
    if set(letters) - set(by_letter):
        msg = f"unknown letter '{letters}' in profile '{name}'"
        raise ValueError(msg)
    found = {by_letter[letter] for letter in letters}
    by_lower = {item.lower(): item for item in KNOWN_EXTENSIONS}
    for token in rest:
        if token not in by_lower:
            msg = f"unknown extension '{token}' in profile '{name}'"
            raise ValueError(msg)
        found.add(by_lower[token])
    return base, frozenset(found)


def spec_of(definition: ProfileDef) -> ProfileSpec:
    """Build the estimator's view of a profile.

    Parameters
    ----------
    definition : ProfileDef
        The profile.

    Returns
    -------
    ProfileSpec
        Base, extensions, extras, Zihpm size and caches. Peripherals,
        backends and memories stay empty: the fixed top of the project
        carries them in every measurement.
    """
    base, extensions = parse_profile_name(definition.profile)
    return ProfileSpec(
        isa=IsaSpec(base, extensions, frozenset(definition.extras)),
        hpm=HpmSpec(
            definition.generics.get(
                GENERIC_HPM_COUNTERS, DEFAULT_HPM_COUNTERS
            ),
            definition.generics.get(GENERIC_HPM_WIDTH, DEFAULT_HPM_WIDTH),
        ),
        caches=CacheSpec(
            float(definition.icache_kbit), float(definition.dcache_kbit)
        ),
    )


def _profile_id(value: str) -> str:
    """Check that an id is a plain name, not a path."""
    if _ID.fullmatch(value) is None:
        msg = f"profile id {value!r}: only letters, digits, '_', '.' and '-'"
        raise ValueError(msg)
    return value


def _profile(entry: Mapping[str, Any]) -> ProfileDef:
    """Read one entry of the ``profiles`` list."""
    generics = cast("Mapping[str, int]", entry.get("generics") or {})
    return ProfileDef(
        id=_profile_id(str(entry["id"])),
        group=int(entry["group"]),
        profile=str(entry["profile"]),
        extras=tuple(str(item) for item in entry.get("extras") or ()),
        caches=CacheSizes(
            int(entry.get("icache_kbit", 32)),
            int(entry.get("dcache_kbit", 32)),
        ),
        generics={str(k): int(v) for k, v in generics.items()},
        role=Role(
            bool(entry.get("holdout", False)),
            bool(entry.get("outside", False)),
        ),
    )


def _floats(node: Any) -> dict[str, float]:
    """Read a mapping of numbers, empty for a missing section."""
    items = cast("Mapping[str, Any]", node or {})
    return {str(key): float(value) for key, value in items.items()}


def load_profile_list(path: Path) -> ProfileList:
    """Read the measurement plan of a family.

    Parameters
    ----------
    path : Path
        ``boards/calibration/profiles/<family>.yaml``.

    Returns
    -------
    ProfileList
        The plan.

    Raises
    ------
    ValueError
        On a missing field, a repeated id, an id that is not a plain
        name or a profile name the matrix cannot make.
    """
    data = cast(
        "Mapping[str, Any]", yaml.safe_load(path.read_text(encoding="utf-8"))
    )
    try:
        project = cast("Mapping[str, Any]", data["project"])
        profiles = tuple(_profile(entry) for entry in data["profiles"])
        plan = ProfileList(
            family=str(data["family"]),
            unit=str(data["unit"]),
            seed=int(project.get("seed", 5)),
            project=ProjectFiles(
                platform=str(project["platform"]),
                synth=str(project.get("synth", "")),
                qsf=str(project.get("qsf", "")),
                board=str(project.get("board", "")),
                targets=tuple(
                    str(item) for item in project.get("targets") or ()
                ),
            ),
            model=ModelTerms(
                bits_per_block=int(data["bits_per_block"]),
                reference_kbit=int(data.get("reference_kbit", 0)),
                fixed=_floats(data.get("fixed")),
                known_fit=dict(
                    cast("Mapping[str, Any]", data.get("known_fit") or {})
                ),
            ),
            profiles=profiles,
        )
        if not plan.board and not (plan.synth and plan.qsf):
            msg = "the project names neither a board nor synth and qsf"
            raise KeyError(msg)
    except (KeyError, TypeError) as error:
        msg = f"{path}: incomplete profile list ({error!r})"
        raise ValueError(msg) from error
    ids = [item.id for item in profiles]
    if len(set(ids)) != len(ids):
        msg = f"{path}: repeated profile id"
        raise ValueError(msg)
    for item in profiles:
        parse_profile_name(item.profile)
    return plan

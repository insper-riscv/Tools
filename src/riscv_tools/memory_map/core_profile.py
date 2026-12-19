"""The `core` block of a platform and the profile it stands for.

The platform YAML does not name a profile. It describes the core in a
`core` block, and this module infers from it the profile of the
specification of the Core (`profiles/matrix.yaml`) and the extras.

```yaml
core:
  xlen: 32          # 32 or 64 (RV32 or RV64)
  base: I           # I or E (32 or 16 registers)
  extensions:       # or `extensions: []`
    - M
    - Zicsr
    - Zihintpause
    - Interrupts
```

The keys are lower case and the names of the extensions are not case
sensitive. The extensions of the specification (`M`, `Zmmul`, `Zicsr`,
`Zicntr`, `Zihpm`, `Zifencei`, `Zicclsm`, `Zimop` and `Zicond` in the
matrix of the Core) choose the profile, in the canonical order of its
name. The ones the specification does not list (`Zihintntl`,
`Zihintpause`, `Interrupts`, `Sscofpmf` and `AccessFaults`; also
`Zimop` and `Zicond` when the specification lacks them) are the extras,
which `--profile NAME` does not replace.

`Zicntr` and `Zihpm` imply `Zicsr` and `M` implies `Zmmul`, so listing
`Zicsr` beside `Zicntr` or `Zihpm` is accepted and the inferred name
does not cite it. An unknown or repeated extension, a combination that
the specification refuses (`M` with `Zmmul`), the extension `Q` (no
compiler of the image supports it) and a `xlen: 64` without an `rv64`
base in the specification are errors. So is `Interrupts` or
`AccessFaults` without `Zicsr`, `Zicntr` or `Zihpm`; `--profile`
replaces the base under the extras of the platform, and that case is
left to the profile it names.

`profile:` and `extras:` are refused with the block that replaces them.
"""

from pathlib import Path
from typing import Any, cast

from riscv_tools import profiles
from riscv_tools.extensions import TABLE
from riscv_tools.extensions.combine import canonical, closure
from riscv_tools.extensions.trace import trace_problem

EXTRAS = TABLE.extra_names()
OPTIONAL = tuple(e.name for e in TABLE.ranked() if e.optional)
KNOWN = TABLE.matrix_names()
# Extensões que a tabela declara e o núcleo ainda não implementa.
PLANNED = tuple(e.name for e in TABLE.ranked() if e.planned)
# Ordem das extensões da matriz do Core no nome de um perfil.
NAME_ORDER = tuple(e.name for e in TABLE.ranked() if e.matrix and not e.letter)
# Letras que entram no nome da base, na ordem de um perfil.
LETTERS = tuple((e.letter, e.name) for e in TABLE.ranked() if e.letter)
IMPLYING_ZICSR = tuple(
    name for name, implied in TABLE.implications() if implied == "Zicsr"
)
# Os extras que o núcleo só tem com o Zicsr. Ele nunca é ligado por
# causa deles: falta dele é erro.
NEEDS_ZICSR = TABLE.needing("Zicsr")
# Extensão que o GCC da imagem recusa no `-march` (lower case).
UNSUPPORTED = "q"
KEYS = ("xlen", "base", "extensions")
# Chaves que o bloco pode ter além das três.
PROFILE_KEY = "riscv_profile"
PARAMETERS_KEY = "parameters"
# Onde a plataforma lida guarda os parâmetros de circuito do bloco.
CORE_PARAMETERS = "core_parameters"
RV32 = 32
TYPES = (RV32, 64)


def _canonical(names: tuple[str, ...]) -> dict[str, str]:
    """Map the lower-case spelling of each name to its canonical one."""
    return {name.lower(): name for name in names}


def legacy_to_core(profile: str, extras: list[str]) -> dict[str, Any]:
    """Write the `core` block that a profile name and extras stand for.

    Parameters
    ----------
    profile : str
        The name of the profile, such as `rv32im_zicntr_zihpm`.
    extras : list of str
        The extras that went beside it.

    Returns
    -------
    dict of {str: Any}
        `xlen`, `base` and `extensions`: each letter of the head of the
        name after the base is its extension (`m` is `M`), each token is
        an extension and the extras follow.

    Raises
    ------
    ValueError
        If the name does not start with `rv32i`, `rv32e`, `rv64i` or
        `rv64e`.
    """
    name = profile.lower()
    head, *tokens = name.split("_")
    if head[:4] not in ("rv32", "rv64") or head[4:5] not in ("i", "e"):
        raise ValueError(
            f"profile {profile!r} must start with rv32i, rv32e, rv64i or rv64e"
        )
    letters = head[5:]
    unknown = sorted(set(letters) - {letter for letter, _ in LETTERS})
    if unknown:
        raise ValueError(
            f"profile {profile!r} has unknown letters {''.join(unknown)}"
        )
    known = _canonical(KNOWN + PLANNED + EXTRAS)
    found = [name for letter, name in LETTERS if letter in letters]
    # Um token `no<nome>` diz que a extensão falta, não é outra.
    found += [
        known.get(token, token.capitalize())
        for token in tokens
        if not (token.startswith("no") and token[2:] in known)
    ]
    return {
        "xlen": int(head[2:4]),
        "base": head[4].upper(),
        "extensions": found + [str(extra) for extra in extras],
    }


def _migration(data: dict[str, Any]) -> str:
    """Name the block that replaces `profile` and `extras`."""
    profile = str(data.get("profile", "rv32i"))
    extras = [str(e) for e in cast("list[Any]", data.get("extras") or [])]
    try:
        core = legacy_to_core(profile, extras)
    except ValueError:
        return "give a `core` block with `xlen`, `base` and `extensions`"
    listed = ", ".join(core["extensions"]) or "none"
    return (
        f"`profile: {profile}` becomes `core` with xlen {core['xlen']}, "
        f"base {core['base']} and extensions {listed}"
    )


def _keys(core: Any) -> dict[str, Any]:
    """Check that the block is a mapping with exactly the three keys.

    Parameters
    ----------
    core : Any
        The value of `core`.

    Returns
    -------
    dict of {str: Any}
        The block.

    Raises
    ------
    ValueError
        If it is not a mapping, has `isa` (renamed `base`) or `type`
        (renamed `xlen`), another unknown key, or lacks one of the
        three.
    """
    if not isinstance(core, dict):
        raise ValueError("core must be a mapping with xlen, base, extensions")
    block = cast("dict[str, Any]", core)
    if "isa" in block:
        raise ValueError("core.isa: the key is called base")
    if "type" in block:
        raise ValueError("core.type: the key is called xlen")
    optional = (PROFILE_KEY, PARAMETERS_KEY)
    unknown = sorted(
        str(key) for key in block if key not in (*KEYS, *optional)
    )
    if unknown:
        raise ValueError(f"core has unknown keys {unknown}; use {list(KEYS)}")
    missing = [key for key in KEYS if key not in block]
    if missing:
        raise ValueError(f"core.{missing[0]} is required")
    return block


def _read(core: Any, known: dict[str, str]) -> tuple[int, str, list[str]]:
    """Check the `core` block and read its three keys.

    Parameters
    ----------
    core : Any
        The value of `core`.
    known : dict of {str: str}
        The extensions that may be listed, by lower-case name.

    Returns
    -------
    tuple of (int, str, list of str)
        The width, the base letter (`i` or `e`) and the extensions in
        the canonical spelling, without the `Zicsr` that `Zicntr` or
        `Zihpm` already imply.

    Raises
    ------
    ValueError
        If the block is not well formed.
    """
    block = _keys(core)
    kind, base = block["xlen"], str(block["base"]).lower()
    if isinstance(kind, bool) or kind not in TYPES:
        raise ValueError(f"core.xlen must be 32 or 64, not {kind!r}")
    if base not in ("i", "e"):
        raise ValueError(f"core.base must be I or E, not {block['base']!r}")
    return kind, base, _extensions(block["extensions"], known)


def _one(item: Any, known: dict[str, str], found: list[str]) -> str:
    """Read one extension of the list.

    Parameters
    ----------
    item : Any
        The entry as written.
    known : dict of {str: str}
        The extensions that may be listed, by lower-case name.
    found : list of str
        The ones read before it.

    Returns
    -------
    str
        The canonical spelling.

    Raises
    ------
    ValueError
        If the extension is `Q`, unknown or already listed.
    """
    name = known.get(str(item).lower())
    planned = _canonical(PLANNED).get(str(item).lower())
    if name is None and planned is not None:
        raise ValueError(
            f"core.extensions: {planned} has no hardware in the core"
        )
    if str(item).lower() == UNSUPPORTED:
        raise ValueError(
            "core.extensions: Q is refused, because GCC 16.1.0 does not "
            "support the extension (-march with q is an error, even for "
            "assembly); remove Q from the list"
        )
    if name is None:
        raise ValueError(
            f"core.extensions: unknown extension {item!r}; "
            f"known: {', '.join(known.values())}"
        )
    if name in found:
        raise ValueError(f"core.extensions: {name} is listed twice")
    return name


def _extensions(raw: Any, known: dict[str, str]) -> list[str]:
    """Read the list of extensions of the block.

    Parameters
    ----------
    raw : Any
        The value of `core.extensions`.
    known : dict of {str: str}
        The extensions that may be listed, by lower-case name.

    Returns
    -------
    list of str
        The extensions, canonical, in the order written; one that
        another turns on leaves (`Zicsr` beside `Zicntr`) and a complete
        group becomes its name.

    Raises
    ------
    ValueError
        If the value is not a list, or an extension is unknown or
        repeated.
    """
    if not isinstance(raw, list):
        raise ValueError("core.extensions must be a list (or [])")
    found: list[str] = []
    for item in cast("list[Any]", raw):
        found.append(_one(item, known, found))
    return canonical(found)


def _require_zicsr(found: list[str]) -> None:
    """Refuse the extras that need `Zicsr` in a block without it."""
    alone = [name for name in NEEDS_ZICSR if name in found]
    if alone and not {"Zicsr", *IMPLYING_ZICSR} & set(found):
        raise ValueError(
            f"core.extensions: {' and '.join(alone)} "
            f"need{'s' if len(alone) == 1 else ''} Zicsr; add Zicsr (or "
            "Zicntr or Zihpm, which carry it) or remove the extension"
        )


def _require_rules(found: list[str]) -> None:
    """Refuse an extension without what a rule of the table asks."""
    have = closure(found)
    for rule in TABLE.rules:
        # Exigências só de extensões da matriz cabem ao perfil.
        if all(TABLE.get(n).matrix for n in rule.requires):
            continue
        missing = [n for n in rule.requires if n not in have]
        asking = [n for n in rule.when if n in found]
        if asking and missing:
            raise ValueError(
                f"core.extensions: {' and '.join(asking)} "
                f"need{'s' if len(asking) == 1 else ''} "
                f"{' and '.join(missing)}; add it or remove the extension"
            )


def _profile(
    kind: int, base: str, wanted: list[str], spec: profiles.Spec
) -> str:
    """Find the profile of the specification for a base and extensions.

    Parameters
    ----------
    kind : int
        32 or 64.
    base : str
        `i` or `e`.
    wanted : list of str
        The extensions the specification lists.
    spec : profiles.Spec
        The specification.

    Returns
    -------
    str
        The name of the profile.

    Raises
    ------
    ValueError
        If the specification has no such base or refuses the
        combination.
    """
    prefix = f"rv{kind}{base}"
    bases = [b.name for b in spec.bases]
    if prefix not in bases:
        what = f"base {base.upper()}" if kind == RV32 else f"type {kind}"
        raise ValueError(
            f"core: {what} needs a base {prefix} in the profile "
            f"specification (it has {', '.join(bases)})"
        )
    chosen = next(b for b in spec.bases if b.name == prefix)
    found = profiles.profile_of(spec, chosen, frozenset(wanted))
    if found is None:
        raise ValueError(
            f"core: the specification refuses {prefix} with "
            f"{', '.join(wanted) or 'no extension'}"
        )
    return found.name


def _plain_name(kind: int, base: str, wanted: list[str], named: bool) -> str:
    """Name the profile of a platform that has no specification.

    Parameters
    ----------
    kind : int
        32 or 64.
    base : str
        `i` or `e`.
    wanted : list of str
        The extensions of the specification of the Core.
    named : bool
        False when `--profile` replaces the name, which is then only
        the base.

    Returns
    -------
    str
        The base, the letters of the extensions that have one (`m` for
        `M`) and the other extensions in the order of the matrix of the
        Core.
    """
    head = f"rv{kind}{base}"
    if not named:
        return head
    head += "".join(letter for letter, name in LETTERS if name in wanted)
    return "_".join([head, *(n.lower() for n in NAME_ORDER if n in wanted)])


def _split(
    found: list[str], listed: tuple[str, ...]
) -> tuple[list[str], list[str]]:
    """Split the extensions into the ones of the matrix and the extras.

    Parameters
    ----------
    found : list of str
        The extensions of the block.
    listed : tuple of str
        The extensions the specification lists.

    Returns
    -------
    tuple of (list of str, list of str)
        The extensions the specification lists, which choose the
        profile, and the extras.

    Raises
    ------
    ValueError
        If an extension is in neither group.
    """
    inside = {name.lower() for name in listed}
    wanted = [name for name in found if name.lower() in inside]
    extras = [
        name
        for name in EXTRAS + OPTIONAL
        if name in found and name not in wanted
    ]
    lost = [n for n in found if n not in wanted and n not in extras]
    if lost:
        raise ValueError(
            f"core.extensions: {lost[0]} is not in the specification "
            "of the profiles"
        )
    return wanted, extras


def infer(
    core: Any,
    spec_path: Path | None,
    *,
    check_profile: bool = True,
) -> tuple[str, list[str]]:
    """Infer the profile and the extras from a `core` block.

    Parameters
    ----------
    core : Any
        The `core` block.
    spec_path : Path or None
        The specification of the profiles; None when the platform has
        no `profiles`, and the name then follows the order of the matrix
        of the Core.
    check_profile : bool, optional
        False when `--profile` replaces the profile, so the extensions
        of the block need not form a profile of the specification.

    Returns
    -------
    tuple of (str, list of str)
        The name of the profile and the extras, in the order of
        `EXTRAS`.

    Raises
    ------
    ValueError
        If the block is not valid (see the module).
    """
    spec = None if spec_path is None else profiles.load_spec(spec_path)
    listed = tuple(e.name for e in spec.extensions) if spec else KNOWN
    known = _canonical(listed + KNOWN + EXTRAS)
    kind, base, found = _read(core, known)
    if check_profile:
        _require_zicsr(found)
        _require_rules(found)
    wanted, extras = _split(found, listed)
    if spec is None:
        return _plain_name(kind, base, wanted, check_profile), extras
    if not check_profile:
        return f"rv{kind}{base}", extras
    return _profile(kind, base, wanted, spec), extras


def _check_trace(chosen: dict[str, str], target: str) -> None:
    """Confere os `DBG_TRACE*` já na leitura da plataforma.

    Os decodificadores de trace leem essas chaves sem gerar o
    `config_pkg`, então tipo, faixa e dependências valem aqui.
    """
    bad = trace_problem(chosen, target)
    if bad:
        raise ValueError(f"core.{PARAMETERS_KEY}: {bad}")


def _parameters(value: Any, target: str) -> dict[str, str]:
    """Read `core.parameters`, the circuit parameters of the core.

    Parameters
    ----------
    value : Any
        The value as written.
    target : str
        The `target` of the platform.

    Returns
    -------
    dict of {str: str}
        The value of each parameter, as text.

    Raises
    ------
    ValueError
        If it is not a mapping, names a parameter that does not exist or
        breaks a rule of the trace parameters.
    """
    if not isinstance(value, dict):
        raise ValueError(f"core.{PARAMETERS_KEY} must be a mapping")
    # Um parâmetro sem hardware é lido; o `config_pkg` é que o recusa.
    known = [p.name for p in TABLE.parameters]
    chosen = {
        str(name): str(text)
        for name, text in cast("dict[Any, Any]", value).items()
    }
    unknown = sorted(set(chosen) - set(known))
    if unknown:
        raise ValueError(
            f"core.{PARAMETERS_KEY} has unknown names {unknown}; use {known}"
        )
    _check_trace(chosen, target)
    return chosen


def normalize(
    data: dict[str, Any], platform_file: Path, *, replaced: bool = False
) -> None:
    """Derive `profile` and `extras` from the `core` block.

    The rest of the Tools reads `profile` and `extras`, so a platform
    that has the block gets those two keys derived from it. A platform
    that still writes `profile` or `extras` is refused.

    Parameters
    ----------
    data : dict of {str: Any}
        The platform as read, changed in place.
    platform_file : Path
        The platform YAML, which `profiles` is relative to.
    replaced : bool, optional
        True when `--profile` replaces the profile.

    Raises
    ------
    ValueError
        If the platform has `profile` or `extras`, or the block is not
        valid.
    """
    old = [key for key in ("profile", "extras") if key in data]
    if old:
        raise ValueError(
            f"{' and '.join(old)} no longer accepted: {_migration(data)}"
        )
    if "core" not in data:
        return
    ref = data.get("profiles")
    spec = None if ref is None else platform_file.parent / str(ref)
    data["profile"], data["extras"] = infer(
        data["core"], spec, check_profile=not replaced
    )
    block = cast("dict[str, Any]", data["core"])
    if PROFILE_KEY in block:
        data[PROFILE_KEY] = TABLE.riscv_profile(str(block[PROFILE_KEY])).name
    if PARAMETERS_KEY in block:
        data[CORE_PARAMETERS] = _parameters(
            block[PARAMETERS_KEY], str(data.get("target") or "")
        )

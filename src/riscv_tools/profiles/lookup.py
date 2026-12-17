"""Find and sample profiles by the rules, without expanding them all.

The number of profiles doubles with each extension, so a name is checked
against the rules of the specification and a test builds a sample.
"""

import itertools
from collections.abc import Collection, Sequence

from riscv_tools.profiles.core import Base, Profile, Spec, profile_of

# Multiplicador ímpar de 64 bits que espalha os índices da amostra.
_SPREAD = 0x9E3779B97F4A7C15
_WORD = 64
# Tentativas por perfil pedido; várias combinações repetem o nome.
_ATTEMPTS = 40


def _letters(spec: Spec, letters: str) -> set[str] | None:
    """Read the extensions that the letters of a name stand for."""
    by_letter = {
        e.base_letter: e.name for e in spec.extensions if e.base_letter
    }
    if not set(letters) <= set(by_letter):
        return None
    return {by_letter[letter] for letter in letters}


def _tokens(spec: Spec, tokens: list[str]) -> set[str] | None:
    """Read the extensions that the `_` tokens of a name stand for."""
    plain = {
        e.name.lower(): e.name
        for e in spec.extensions
        if not e.base_letter and not e.absent_token
    }
    absent = {e.absent_token for e in spec.extensions if e.absent_token}
    if not set(tokens) <= set(plain) | absent:
        return None
    by_default = {
        e.name
        for e in spec.extensions
        if e.absent_token and e.absent_token not in tokens
    }
    return by_default | {plain[t] for t in tokens if t in plain}


def _of_base(spec: Spec, base: Base, name: str) -> Profile | None:
    """Read a name as a profile of one base."""
    head, *tokens = name.split("_")
    if not head.startswith(base.name):
        return None
    lettered = _letters(spec, head.removeprefix(base.name))
    named = _tokens(spec, tokens)
    if lettered is None or named is None:
        return None
    found = profile_of(spec, base, frozenset(lettered | named))
    # O nome tem de ser o canônico, com os tokens na ordem certa.
    return found if found is not None and found.name == name else None


def find(spec: Spec, name: str) -> Profile | None:
    """Find a profile by its name.

    Parameters
    ----------
    spec : Spec
        The bases, extensions and rules.
    name : str
        The name of the profile.

    Returns
    -------
    Profile or None
        The profile, or None when the specification has no such name.
    """
    for base in spec.bases:
        found = _of_base(spec, base, name)
        if found is not None:
            return found
    return None


def _reduced(spec: Spec, present: set[str]) -> frozenset[str]:
    """Drop the implied extensions and name the complete groups."""
    for group in (e for e in spec.extensions if e.group):
        on = {
            k for e in spec.extensions if e.name in present for k in e.implies
        }
        on |= {e.config_key for e in spec.extensions if e.name in present}
        if set(group.implies) <= on:
            present = present | {group.name}
    implied = {
        k for e in spec.extensions if e.name in present for k in e.implies
    }
    return frozenset(
        e.name
        for e in spec.extensions
        if e.name in present and e.config_key not in implied
    )


def _candidates(spec: Spec, count: int) -> list[set[str]]:
    """List the sets to try: none, each alone, then spread ones."""
    names = [e.name for e in spec.extensions]
    found: list[set[str]] = [set()]
    found += [{n} for n in names]
    found.append(set(names))
    for index in range(1, count * _ATTEMPTS):
        mask = (index * _SPREAD) % (1 << _WORD) >> (_WORD - len(names))
        found.append({n for bit, n in enumerate(names) if mask >> bit & 1})
    return found


def sample(spec: Spec, count: int) -> list[Profile]:
    """Pick up to `count` valid profiles, always the same ones.

    Each base alone and each extension alone come first, then
    combinations spread over the space.

    Parameters
    ----------
    spec : Spec
        The bases, extensions and rules.
    count : int
        The most profiles to return.

    Returns
    -------
    list of Profile
        Valid profiles with distinct names.
    """
    found: dict[str, Profile] = {}
    for names in _candidates(spec, count):
        present = _reduced(spec, names)
        for base in spec.bases:
            profile = profile_of(spec, base, present)
            if profile is not None:
                found.setdefault(profile.name, profile)
        if len(found) >= count:
            break
    return list(found.values())[:count]


def _chosen(groups: Sequence[set[str]], flags: Sequence[bool]) -> set[str]:
    """Join the groups whose flag is on."""
    on = [group for group, flag in zip(groups, flags, strict=True) if flag]
    joined: set[str] = set()
    for group in on:
        joined |= group
    return joined


def combinations(
    spec: Spec, groups: Sequence[Collection[str]]
) -> list[Profile]:
    """List the valid profiles that turn groups of extensions on or off.

    Every other extension stays off, so the result has at most
    `2 ** len(groups)` profiles per base however large the matrix is.

    Parameters
    ----------
    spec : Spec
        The bases, extensions and rules.
    groups : sequence of collection of str
        The names that go on and off together, as `("Zba", "Zbb",
        "Zbs")`. A group with a name the specification lacks is
        skipped.

    Returns
    -------
    list of Profile
        The valid profiles, with distinct names.
    """
    known = {e.name for e in spec.extensions}
    kept = [set(g) for g in groups if set(g) <= known]
    found: dict[str, Profile] = {}
    for flags in itertools.product([False, True], repeat=len(kept)):
        present = _reduced(spec, _chosen(kept, flags))
        for base in spec.bases:
            profile = profile_of(spec, base, present)
            if profile is not None:
                found.setdefault(profile.name, profile)
    return list(found.values())
